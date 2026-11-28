"""Per-guild ER:LC polling loop with backoff, rate-limit handling and status tracking.

The documented API has no push feed for 911 calls besides the (payload-undocumented)
event webhook, so the authoritative path is polling GET /v2/server?EmergencyCalls=true.
A verified webhook simply wakes the loop for an immediate poll.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Callable, Optional

import aiohttp

from core import events as ev
from core.events import EventBus
from database.connection import Database
from database.models import iso_now
from security.secrets import SecretStore

from .authentication import resolve_global_key, resolve_server_key
from .client import ERLCClient, ERLCError
from .errors import explain
from .models import ServerSnapshot

log = logging.getLogger(__name__)

# Consecutive temporary failures before a problem is reported to staff (a single timeout is not news).
TRANSIENT_GRACE = 3


class GuildSync:
    def __init__(self, guild_id: int):
        self.guild_id = guild_id
        self.task: Optional[asyncio.Task] = None
        self.wake = asyncio.Event()
        self.client: Optional[ERLCClient] = None
        self.client_key: Optional[str] = None
        self.last_snapshot: Optional[ServerSnapshot] = None
        # starting | connected | retrying | server_empty | error | not_configured | disabled | rate_limited
        self.status: str = "starting"
        self.detail: str = ""
        self.source: str = ""              # erlc | network | hive (who produced the last problem)
        self.kind: str = ""                # erlc.errors.Explanation.kind
        self.recent_calls: list[dict] = []


class SyncManager:
    def __init__(self, db: Database, bus: EventBus, secrets: SecretStore, session_factory: Callable[[], aiohttp.ClientSession],
                 intake_factory, *, base_url: str, env_server_key: str, env_global_key: str, env_guild_id: int,
                 poll_seconds: int):
        self.db = db
        self.bus = bus
        self.secrets = secrets
        self.session_factory = session_factory
        self.intake_factory = intake_factory  # -> CallIntake
        self.base_url = base_url
        self.env_server_key = env_server_key
        self.env_global_key = env_global_key
        self.env_guild_id = env_guild_id
        self.poll_seconds = poll_seconds
        self.guilds: dict[int, GuildSync] = {}
        self._stopping = False
        self.live = None  # erlc.live.ErlcLive (v5.0), set by the bot

    # ------------------------------------------------------------------ lifecycle
    def start_guild(self, guild_id: int) -> None:
        gs = self.guilds.get(guild_id)
        if gs and gs.task and not gs.task.done():
            return
        gs = gs or GuildSync(guild_id)
        self.guilds[guild_id] = gs
        gs.task = asyncio.create_task(self._loop(gs), name=f"erlc-sync-{guild_id}")

    async def stop(self) -> None:
        self._stopping = True
        for gs in self.guilds.values():
            if gs.task:
                gs.task.cancel()
        await asyncio.gather(*(gs.task for gs in self.guilds.values() if gs.task), return_exceptions=True)

    def trigger(self, guild_id: int) -> None:
        gs = self.guilds.get(guild_id)
        if gs:
            gs.wake.set()

    def state(self, guild_id: int) -> GuildSync:
        return self.guilds.get(guild_id) or GuildSync(guild_id)

    async def reset_client(self, guild_id: int) -> None:
        gs = self.guilds.get(guild_id)
        if gs:
            gs.client = None
            gs.client_key = None
            gs.wake.set()

    # ------------------------------------------------------------------ helpers
    async def _client_for(self, gs: GuildSync) -> Optional[ERLCClient]:
        key = await resolve_server_key(self.secrets, gs.guild_id, self.env_server_key, self.env_guild_id)
        if not key:
            return None
        if gs.client is None or gs.client_key != key:
            gk = await resolve_global_key(self.secrets, gs.guild_id, self.env_global_key)
            gs.client = ERLCClient(key, self.session_factory(), base_url=self.base_url, global_key=gk)
            gs.client_key = key
        return gs.client

    async def _set_status(self, gs: GuildSync, status: str, detail: str = "", *, source: str = "", kind: str = "") -> None:
        changed = (status, detail) != (gs.status, gs.detail)
        gs.status, gs.detail, gs.source, gs.kind = status, detail, source, kind
        if changed:
            await self.bus.publish(ev.ERLC_STATUS, gs.guild_id, status=status, detail=detail, source=source, kind=kind)

    async def _ensure_state_row(self, guild_id: int) -> None:
        await self.db.execute("INSERT OR IGNORE INTO api_sync_state(guild_id) VALUES (?)", (guild_id,))

    async def _sleep(self, gs: GuildSync, seconds: float) -> None:
        gs.wake.clear()
        try:
            await asyncio.wait_for(gs.wake.wait(), timeout=max(0.5, seconds))
        except asyncio.TimeoutError:
            pass

    # ------------------------------------------------------------------ test
    async def test_connection(self, guild_id: int, key: Optional[str] = None) -> tuple[bool, str, Optional[ServerSnapshot]]:
        if key is None:
            key = await resolve_server_key(self.secrets, guild_id, self.env_server_key, self.env_guild_id)
        if not key:
            return False, "No ER:LC server key configured.", None
        gk = await resolve_global_key(self.secrets, guild_id, self.env_global_key)
        client = ERLCClient(key, self.session_factory(), base_url=self.base_url, global_key=gk)
        try:
            snap = await client.get_server(players=True, emergency_calls=True)
        except ERLCError as e:
            if e.server_empty:
                # 422 / code 3002 comes after authentication, so the key itself was accepted.
                return True, "Key accepted by ER:LC. Your private server is empty right now, so there's no live data yet.", None
            x = explain(e)
            return False, x.one_line(), None
        calls = "EmergencyCalls field returned" if snap.emergency_calls_present else "EmergencyCalls field NOT returned"
        return True, (f"Connected to '{snap.name}' — {snap.current_players}/{snap.max_players} players, "
                      f"{len(snap.emergency_calls)} active 911 call(s), {calls}. Latency {client.last_latency_ms} ms."), snap

    # ------------------------------------------------------------------ main loop
    async def _loop(self, gs: GuildSync) -> None:
        await self._ensure_state_row(gs.guild_id)
        failures = 0
        while not self._stopping:
            try:
                enabled = await self.db.get_config(gs.guild_id, "erlc_monitoring_enabled", True)
                if not enabled:
                    await self._set_status(gs, "disabled", "Monitoring disabled by an administrator")
                    await self._sleep(gs, 30)
                    continue
                client = await self._client_for(gs)
                if client is None:
                    await self._set_status(gs, "not_configured", "No ER:LC server key configured")
                    await self._sleep(gs, 30)
                    continue
                state = await self.db.fetchone("SELECT last_success_at FROM api_sync_state WHERE guild_id = ?", (gs.guild_id,))
                bootstrap = state is None or state["last_success_at"] is None
                await self.db.execute("UPDATE api_sync_state SET last_attempt_at = ? WHERE guild_id = ?", (iso_now(), gs.guild_id))
                flags = await self.live.extra_flags(gs.guild_id) if self.live else {}
                try:
                    snapshot = await client.get_server(players=True, emergency_calls=True, **flags)
                except ERLCError as e:
                    # The extra live sections must never break 911 polling: drop them and retry once without.
                    if not flags or e.fatal or e.rate_limited or e.server_empty:
                        raise
                    self.live.extras_failed(gs.guild_id, e.friendly())
                    snapshot = await client.get_server(players=True, emergency_calls=True)
                gs.last_snapshot = snapshot
                await self.db.execute(
                    "UPDATE api_sync_state SET connected = 1, last_success_at = ?, consecutive_failures = 0, server_name = ?, "
                    "current_players = ?, max_players = ?, join_key = ?, rate_limit_remaining = ?, rate_limit_reset = ? WHERE guild_id = ?",
                    (iso_now(), snapshot.name, snapshot.current_players, snapshot.max_players, snapshot.join_key,
                     client.rate.remaining, int(client.rate.reset) if client.rate.reset else None, gs.guild_id))
                failures = 0
                detail = "" if snapshot.emergency_calls_present else "API response did not include EmergencyCalls"
                await self._set_status(gs, "connected", detail)
                stale = int((await self.db.get_config(gs.guild_id, "dispatch_settings", {}) or {}).get("stale_call_s", 900))
                result = await self.intake_factory().process_snapshot(gs.guild_id, snapshot, bootstrap=bootstrap, stale_after_s=stale)
                if self.live is not None:
                    try:
                        await self.live.process(gs.guild_id, snapshot)
                    except Exception:
                        log.exception("ER:LC live processing failed for guild %s", gs.guild_id)
                gs.recent_calls = [
                    {"number": c.call_number, "started_at": c.started_at, "team": c.team,
                     "location": c.position_descriptor, "description": c.description}
                    for c in snapshot.emergency_calls[-5:]
                ]
                if result.new_incidents or result.updated_incidents or result.ended_calls:
                    log.info("Guild %s: %s new, %s updated, %s ended in-game calls", gs.guild_id, len(result.new_incidents),
                             len(result.updated_incidents), result.ended_calls)
                await self.bus.publish(ev.ERLC_STATUS, gs.guild_id, status="connected", poll=True)
                await self._sleep(gs, self._interval(client))
            except asyncio.CancelledError:
                raise
            except ERLCError as e:
                x = explain(e)
                if e.server_empty:
                    # Not an error: ER:LC only answers while someone is in the private server.
                    failures = 0
                    await self._record_empty(gs)
                    if self.live is not None:
                        try:
                            await self.live.server_offline(gs.guild_id)
                        except Exception:
                            log.exception("ER:LC live offline handling failed")
                    await self._set_status(gs, "server_empty", x.detail, source="erlc", kind=x.kind)
                    await self._sleep(gs, max(10.0, self.poll_seconds * 2))
                    continue
                failures += 1
                await self._record_error(gs, e, failures)
                # Short blips (one timeout, one 500) fix themselves: only report a problem that persists.
                persistent = failures >= TRANSIENT_GRACE or not x.retryable
                if e.rate_limited:
                    status = "rate_limited" if persistent else "retrying"
                    await self._set_status(gs, status, x.one_line() if persistent else "Rate limited — waiting as ER:LC asked",
                                           source="erlc", kind=x.kind)
                    await self._sleep(gs, (e.retry_after or 5) + 0.5)
                elif e.fatal:
                    await self._set_status(gs, "error", x.one_line(), source=x.source, kind=x.kind)
                    await self._sleep(gs, 300)  # do not hammer the API with a bad key; config change wakes us
                else:
                    if persistent:
                        await self._set_status(gs, "error", x.one_line(), source=x.source, kind=x.kind)
                    else:
                        await self._set_status(gs, "retrying", f"{x.title} — retrying ({failures}/{TRANSIENT_GRACE})",
                                               source=x.source, kind=x.kind)
                    await self._sleep(gs, min(120, self.poll_seconds * (2 ** min(failures, 5))))
            except Exception as e:  # pragma: no cover - defensive
                failures += 1
                log.exception("Unexpected ER:LC sync error for guild %s", gs.guild_id)
                await self._set_status(gs, "error", f"Hive Dispatch internal error while reading ER:LC data ({e.__class__.__name__}). "
                                       "It was written to the bot's log.", source="hive", kind="internal")
                await self._sleep(gs, min(120, self.poll_seconds * (2 ** min(failures, 5))))

    # ------------------------------------------------------------------ v5.0 live management
    async def run_command(self, guild_id: int, command: str) -> dict:
        """Run an in-game command as Virtual Server Management. Raises ERLCError (with a friendly message)."""
        client = await self._client_for(self.state(guild_id))
        if client is None:
            raise ERLCError("No ER:LC server key configured.", None, 2000, source="hive")
        out = await client.run_command(command)
        self.trigger(guild_id)  # refresh the player list soon after
        return out

    async def get_bans(self, guild_id: int) -> dict[str, str]:
        client = await self._client_for(self.state(guild_id))
        if client is None:
            raise ERLCError("No ER:LC server key configured.", None, 2000, source="hive")
        return await client.get_bans()

    def _interval(self, client: ERLCClient) -> float:
        interval = float(self.poll_seconds)
        r = client.rate
        if r.remaining is not None and r.reset:
            left = max(1.0, r.reset - time.time())
            if r.remaining <= 1:
                interval = max(interval, left + 0.5)
            elif r.remaining < 3:
                interval = max(interval, left / max(1, r.remaining))
        return interval

    async def _record_empty(self, gs: GuildSync) -> None:
        await self.db.execute("UPDATE api_sync_state SET connected = 1, current_players = 0, last_attempt_at = ? WHERE guild_id = ?",
                              (iso_now(), gs.guild_id))

    async def _record_error(self, gs: GuildSync, e: ERLCError, failures: int) -> None:
        log.log(logging.WARNING if failures >= TRANSIENT_GRACE else logging.INFO,
                "ER:LC sync failed for guild %s (%s consecutive, source=%s): %s", gs.guild_id, failures, e.source, e.friendly())
        await self.db.execute(
            "UPDATE api_sync_state SET connected = 0, last_error_at = ?, last_error = ?, consecutive_failures = ? WHERE guild_id = ?",
            (iso_now(), e.friendly()[:300], failures, gs.guild_id))

    # ------------------------------------------------------------------ webhook bridge
    async def resolve_webhook_token(self, token: str) -> Optional[int]:
        if not token:
            return None
        rows = await self.db.fetchall("SELECT guild_id, value FROM guild_config WHERE key = 'erlc_webhook_token'")
        import json
        for r in rows:
            try:
                if json.loads(r["value"]) == token:
                    return int(r["guild_id"])
            except ValueError:
                continue
        return None

    async def on_webhook(self, guild_id: int, raw: bytes) -> None:
        await self.db.execute("INSERT OR IGNORE INTO api_sync_state(guild_id) VALUES (?)", (guild_id,))
        await self.db.execute("UPDATE api_sync_state SET webhook_last_at = ?, webhook_last_status = 'verified' WHERE guild_id = ?",
                              (iso_now(), guild_id))
        log.info("Verified ER:LC webhook for guild %s (%d bytes) - triggering immediate poll", guild_id, len(raw))
        self.trigger(guild_id)
