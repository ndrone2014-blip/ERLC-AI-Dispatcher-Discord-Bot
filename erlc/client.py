"""HTTP client for the official ER:LC Private Server API (https://apidocs.erlc.gg/).

Documented facts this client relies on:
  * Base URL https://api.erlc.gg, v2 data via GET /v2/server with boolean query flags.
  * Commands via POST /v2/server/command with a JSON body {"command": ":h Hello"}; 200 = accepted,
    400 = bad command, 403 = unauthorized, 422 = the private server has no players, 500 = Roblox problem.
    Failed command responses carry a `commandId` for ER:LC support.
  * Auth header `server-key` (required); optional `Authorization` global key for public apps.
  * Rate limits are per *bucket* (X-RateLimit-Bucket/Limit/Remaining/Reset). Commands use their own `command`
    bucket, documented as 1 request per 5 seconds; HTTP 429 carries Retry-After.
  * Error bodies carry a numeric `code` (see ERROR_CODES).

v6.0: rate limits are tracked per bucket, so a command no longer waits behind (or blocks) the 911 poll, and two
commands sent close together (e.g. ":pm" then ":kick") wait for the command window instead of being refused.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any, Optional

import aiohttp

from .models import ServerSnapshot

log = logging.getLogger(__name__)

ERROR_CODES = {
    0: "Unknown error",
    1001: "Error communicating with Roblox / the in-game private server",
    1002: "Internal ER:LC API system error",
    2000: "No server-key provided",
    2001: "Incorrectly formatted server-key",
    2002: "Invalid or expired server-key",
    2003: "Invalid global API key",
    2004: "Server-key is banned from the API",
    2005: "Unauthenticated requests on behalf of multiple servers (a global API key is required)",
    3001: "No valid command in request body",
    3002: "Private server is offline (no players)",
    4000: "Not authorized for this action on this server",
    4001: "Rate limited or temporarily blocked",
    4002: "Command restricted",
    4003: "Message prohibited",
    9998: "Resource restricted",
    9999: "In-game module out of date (kick all players and retry)",
}

# Codes that will not fix themselves by retrying with the same key.
FATAL_CODES = {2000, 2001, 2002, 2003, 2004, 2005}
# Documented: POST /command is limited to 1 request per 5 seconds (subject to change; headers win when present).
COMMAND_SPACING_S = 5.0
# A command waits this long at most for its rate-limit window before giving up with a clear message.
COMMAND_MAX_WAIT_S = 12.0


class ERLCError(Exception):
    """An ER:LC API problem.

    `source` says who produced the error so it can be reported honestly:
      * "erlc"    - the ER:LC API answered and refused / failed the request
      * "network" - the API could not be reached (timeout, DNS, connection reset, Cloudflare)
      * "hive"    - Hive Dispatch itself (no key configured, invalid input, internal error)
    """

    def __init__(self, message: str, status: Optional[int] = None, code: Optional[int] = None, retry_after: Optional[float] = None,
                 *, source: Optional[str] = None, command_id: Optional[str] = None, api_message: Optional[str] = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.retry_after = retry_after
        self.source = source or ("erlc" if status is not None or code is not None else "network")
        self.command_id = command_id
        self.api_message = api_message

    @property
    def fatal(self) -> bool:
        return self.code in FATAL_CODES or self.status == 403 and self.code is None

    @property
    def rate_limited(self) -> bool:
        return self.status == 429 or self.code == 4001

    @property
    def server_empty(self) -> bool:
        """ER:LC only answers for a private server that has at least one player in it."""
        return self.code == 3002 or self.status == 422

    def friendly(self) -> str:
        base = ERROR_CODES.get(self.code if self.code is not None else -1)
        if base and self.api_message and self.api_message.lower() not in base.lower():
            base = f"{base}: {self.api_message}"
        parts = [p for p in [f"HTTP {self.status}" if self.status else None, f"code {self.code}" if self.code is not None else None] if p]
        detail = f" ({', '.join(parts)})" if parts else ""
        return f"{base or str(self)}{detail}"


@dataclass
class RateLimitState:
    bucket: Optional[str] = None
    limit: Optional[int] = None
    remaining: Optional[int] = None
    reset: Optional[float] = None
    blocked_until: float = 0.0

    def wait_s(self, now: Optional[float] = None) -> float:
        now = time.time() if now is None else now
        if self.blocked_until > now:
            return self.blocked_until - now
        if self.remaining == 0 and self.reset and self.reset > now:
            return min(self.reset - now, 30.0)
        return 0.0


@dataclass
class CommandResult:
    ok: bool
    message: str
    latency_ms: Optional[int] = None
    waited_s: float = 0.0


class ERLCClient:
    def __init__(
        self,
        server_key: str,
        session: aiohttp.ClientSession,
        base_url: str = "https://api.erlc.gg",
        global_key: str = "",
        timeout: float = 10.0,
    ):
        self.server_key = server_key
        self.global_key = global_key
        self.base_url = base_url.rstrip("/")
        self.session = session
        self.timeout = aiohttp.ClientTimeout(total=timeout)
        # Rate-limit state per route group. "read" = GET /v2/server (+ v1 reads), "command" = POST /command.
        self.buckets: dict[str, RateLimitState] = {"read": RateLimitState(), "command": RateLimitState(bucket="command")}
        self._locks: dict[str, asyncio.Lock] = {"read": asyncio.Lock(), "command": asyncio.Lock()}
        self._last_command_at = 0.0
        self.last_latency_ms: Optional[int] = None

    @property
    def rate(self) -> RateLimitState:
        """Rate-limit state of the read routes (what the 911 poll uses)."""
        return self.buckets["read"]

    def _headers(self) -> dict[str, str]:
        headers = {"server-key": self.server_key, "Accept": "application/json", "User-Agent": "HiveDispatch-ERLC/6.0"}
        if self.global_key:
            headers["Authorization"] = self.global_key
        return headers

    @staticmethod
    def _group(method: str, path: str) -> str:
        return "command" if method == "POST" and path.endswith("/command") else "read"

    def _update_rate(self, state: RateLimitState, resp: aiohttp.ClientResponse) -> None:
        h = resp.headers
        try:
            if "X-RateLimit-Bucket" in h:
                state.bucket = h["X-RateLimit-Bucket"]
            if "X-RateLimit-Limit" in h:
                state.limit = int(h["X-RateLimit-Limit"])
            if "X-RateLimit-Remaining" in h:
                state.remaining = int(h["X-RateLimit-Remaining"])
            if "X-RateLimit-Reset" in h:
                state.reset = float(h["X-RateLimit-Reset"])
        except ValueError:
            pass

    async def _request(self, method: str, path: str, *, params: Optional[dict] = None, json: Any = None,
                       max_wait: Optional[float] = None) -> Any:
        group = self._group(method, path)
        state = self.buckets[group]
        async with self._locks[group]:
            wait = state.wait_s()
            if group == "command":
                wait = max(wait, self._last_command_at + COMMAND_SPACING_S - time.time() if not state.limit else 0.0)
            if max_wait is not None and wait > max_wait:
                raise ERLCError(f"ER:LC only accepts one command every few seconds; try again in {int(wait) + 1} s.",
                                429, 4001, wait, source="erlc")
            if wait > 0:
                await asyncio.sleep(wait)
            url = f"{self.base_url}{path}"
            started = time.monotonic()
            try:
                async with self.session.request(
                    method, url, params=params, json=json, headers=self._headers(), timeout=self.timeout
                ) as resp:
                    self.last_latency_ms = int((time.monotonic() - started) * 1000)
                    self._update_rate(state, resp)
                    if group == "command":
                        self._last_command_at = time.time()
                    try:
                        body = await resp.json(content_type=None)
                    except (aiohttp.ContentTypeError, ValueError):
                        body = None
                    if resp.status == 429:
                        retry = _retry_after(resp, body)
                        state.blocked_until = time.time() + retry
                        raise ERLCError("Rate limited by the ER:LC API", 429, _code(body) or 4001, retry, source="erlc",
                                        api_message=_message(body))
                    if resp.status >= 400:
                        msg = _message(body)
                        code = _code(body)
                        if resp.status == 422 and code is None:
                            code = 3002  # documented: "The private server has no players in it"
                        raise ERLCError(msg or f"ER:LC API returned HTTP {resp.status}", resp.status, code, source="erlc",
                                        command_id=_command_id(body), api_message=msg)
                    return body
            except asyncio.TimeoutError as e:
                raise ERLCError("ER:LC API request timed out", source="network") from e
            except aiohttp.ClientError as e:
                raise ERLCError(f"Network error contacting ER:LC API: {e.__class__.__name__}", source="network") from e

    async def get_server(self, *, players: bool = True, emergency_calls: bool = True, **flags: bool) -> ServerSnapshot:
        params: dict[str, str] = {}
        if players:
            params["Players"] = "true"
        if emergency_calls:
            params["EmergencyCalls"] = "true"
        for k, v in flags.items():
            if v:
                params[k] = "true"
        data = await self._request("GET", "/v2/server", params=params)
        if not isinstance(data, dict):
            raise ERLCError("Unexpected response shape from /v2/server", source="erlc")
        return ServerSnapshot.parse(data)

    async def run_command(self, command: str, *, max_wait: float = COMMAND_MAX_WAIT_S) -> dict:
        """POST /v2/server/command. Returns the API body ({"message": "Success"}) or raises ERLCError."""
        started = time.monotonic()
        body = await self._request("POST", "/v2/server/command", json={"command": command}, max_wait=max_wait)
        out = dict(body) if isinstance(body, dict) else {}
        out.setdefault("message", "Success")
        out["_elapsed_ms"] = int((time.monotonic() - started) * 1000)
        out["_latency_ms"] = self.last_latency_ms
        return out

    async def get_bans(self) -> dict[str, str]:
        """Documented v1 endpoint: {"RobloxId": "Username", ...}. Raises ERLCError if unavailable."""
        data = await self._request("GET", "/v1/server/bans")
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}


def _code(body: Any) -> Optional[int]:
    if isinstance(body, dict):
        try:
            return int(body.get("code")) if body.get("code") is not None else None
        except (TypeError, ValueError):
            return None
    return None


def _message(body: Any) -> Optional[str]:
    if isinstance(body, dict):
        m = body.get("message") or body.get("error")
        return str(m)[:300] if m else None
    return None


def _command_id(body: Any) -> Optional[str]:
    if isinstance(body, dict) and body.get("commandId"):
        return str(body["commandId"])[:80]
    return None


def _retry_after(resp: aiohttp.ClientResponse, body: Any) -> float:
    for candidate in (resp.headers.get("Retry-After"), (body or {}).get("retry_after") if isinstance(body, dict) else None):
        try:
            if candidate is not None:
                return max(1.0, float(candidate))
        except (TypeError, ValueError):
            continue
    return 5.0
