"""Google Gemini provider (Generative Language REST API, free tier compatible)."""
from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Optional

import aiohttp

from .providers.base import AIProvider, AIResponse, ProviderError

API_BASE = "https://generativelanguage.googleapis.com/v1beta"
log = logging.getLogger(__name__)

# Free-tier Gemini models tried (in order) when the configured one answers 503 "high demand".
# Gemini 2.5 models were shut down on 16 Oct 2026, so only the 3.x line is listed.
OVERLOAD_FALLBACKS = ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemini-3.6-flash", "gemini-3.8-flash"]


# Models that rejected a thinkingLevel setting (older/odd models): sent without it from then on.
_NO_THINKING_LEVEL: set[str] = set()


def _thinking_level(model: str) -> str:
    """Least thinking each Gemini 3 model allows. Dispatch needs a short answer NOW, not deep reasoning;
    this is the single biggest Gemini speed-up (often several seconds per reply)."""
    return "low" if "pro" in model and "flash" not in model else "minimal"


def _text_of(cand: dict) -> str:
    parts = (cand or {}).get("content", {}).get("parts", []) or []
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))


class GeminiProvider(AIProvider):
    name = "gemini"
    label = "Google Gemini"

    def __init__(self, api_key: str, default_model: str, session_factory):
        super().__init__(default_model)
        self.api_key = api_key
        self._session_factory = session_factory

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def ready_with(self, api_key: Optional[str], account_id: Optional[str] = None, base_url: Optional[str] = None) -> bool:
        return bool(api_key or self.api_key)

    def _headers(self, api_key: Optional[str] = None) -> dict:
        return {"x-goog-api-key": api_key or self.api_key, "Content-Type": "application/json"}

    @staticmethod
    def _body(system: str, prompt: str, model: str, json_mode: bool, max_tokens: int, temperature: float) -> dict:
        gen_cfg: dict = {"temperature": temperature, "maxOutputTokens": max_tokens}
        if json_mode:
            gen_cfg["responseMimeType"] = "application/json"
        if model.startswith("gemini-2.5-flash"):
            # Disable "thinking" on 2.5 Flash: faster replies, far fewer free-tier tokens.
            gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}
        elif model.startswith("gemini-3"):
            if model not in _NO_THINKING_LEVEL:
                gen_cfg["thinkingConfig"] = {"thinkingLevel": _thinking_level(model)}
                gen_cfg["maxOutputTokens"] = max(max_tokens, 256)
            else:
                gen_cfg["maxOutputTokens"] = max(max_tokens, 512)  # leave room for thinking before the answer
        return {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": gen_cfg}

    async def _call(self, model: str, body: dict, api_key: Optional[str], timeout: float) -> dict:
        try:
            return await self._post(model, body, api_key, timeout)
        except ProviderError as e:
            cfg = body.get("generationConfig", {})
            if e.status == 400 and "thinkingConfig" in cfg and "think" in e.message.lower():
                # This model does not accept a thinking level: remember that and send the request without it.
                _NO_THINKING_LEVEL.add(model)
                cfg.pop("thinkingConfig", None)
                cfg["maxOutputTokens"] = max(int(cfg.get("maxOutputTokens") or 0), 512)
                return await self._post(model, body, api_key, timeout)
            raise

    async def _post(self, model: str, body: dict, api_key: Optional[str], timeout: float) -> dict:
        url = f"{API_BASE}/models/{model}:generateContent"
        session: aiohttp.ClientSession = self._session_factory()
        try:
            async with session.post(url, json=body, headers=self._headers(api_key),
                                    timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
                data = await resp.json(content_type=None)
                if resp.status != 200:
                    raise _error_from(resp.status, data)
                return data
        except asyncio.TimeoutError as e:
            raise ProviderError("Gemini request timed out", kind="timeout") from e
        except aiohttp.ClientError as e:
            raise ProviderError(f"Network error: {e.__class__.__name__}", kind="unavailable") from e

    async def generate(self, *, system: str, prompt: str, model: Optional[str] = None, json_mode: bool = False,
                       max_tokens: int = 600, temperature: float = 0.3, timeout: float = 20.0,
                       api_key: Optional[str] = None, **_: object) -> AIResponse:
        if not (api_key or self.configured):
            raise ProviderError("No Gemini API key is set", kind="auth")
        model = (model or self.default_model).removeprefix("models/")
        started = time.monotonic()
        # Google often answers 503 "high demand" for one model while others are fine: try other free models first.
        candidates = [model] + [m for m in OVERLOAD_FALLBACKS if m != model][:2]
        last_error: Optional[ProviderError] = None
        data = None
        for attempt, use in enumerate(candidates):
            if attempt and time.monotonic() - started > timeout * 0.8:
                break
            body = self._body(system, prompt, use, json_mode, max_tokens, temperature)
            try:
                data = await self._call(use, body, api_key, max(2.0, timeout - (time.monotonic() - started)))
                cand = (data.get("candidates") or [{}])[0]
                if cand.get("finishReason") == "MAX_TOKENS" and not _text_of(cand).strip():
                    # Gemini 3 models "think" first: give the answer room and retry once.
                    body["generationConfig"]["maxOutputTokens"] = max(max_tokens * 4, 2048)
                    data = await self._call(use, body, api_key, max(2.0, timeout - (time.monotonic() - started)))
                model = use
                break
            except ProviderError as e:
                last_error = e
                if attempt == 0 and not (e.kind == "unavailable" or e.status == 503):
                    raise
                if attempt and e.kind not in {"unavailable", "model", "quota"} and e.status != 503:
                    raise
                if attempt:
                    log.info("Gemini fallback model %s also unavailable: %s", use, e.message[:120])
                else:
                    log.info("Gemini model %s overloaded; trying another free Gemini model", use)
                data = None
        if data is None:
            raise last_error or ProviderError("Gemini unavailable", kind="unavailable")
        latency = int((time.monotonic() - started) * 1000)
        try:
            cand = data["candidates"][0]
            text = _text_of(cand)
        except (KeyError, IndexError, TypeError):
            block = (data or {}).get("promptFeedback", {}).get("blockReason")
            raise ProviderError(f"Gemini returned no candidates{f' (blocked: {block})' if block else ''}", kind="bad_response")
        if not text.strip():
            raise ProviderError(f"Gemini returned an empty reply (finishReason={cand.get('finishReason')})", kind="bad_response")
        usage = data.get("usageMetadata", {})
        return AIResponse(text=text, provider=self.name, model=model, tokens_in=usage.get("promptTokenCount"),
                          tokens_out=usage.get("candidatesTokenCount"), latency_ms=latency)

    async def list_models(self, api_key: Optional[str] = None, **_: object) -> list[str]:
        if not (api_key or self.configured):
            return [self.default_model]
        session: aiohttp.ClientSession = self._session_factory()
        try:
            async with session.get(f"{API_BASE}/models", params={"pageSize": "100"}, headers=self._headers(api_key),
                                   timeout=aiohttp.ClientTimeout(total=15)) as resp:
                data = await resp.json(content_type=None)
                if resp.status != 200:
                    raise _error_from(resp.status, data)
        except (asyncio.TimeoutError, aiohttp.ClientError) as e:
            raise ProviderError(f"Could not list Gemini models: {e.__class__.__name__}", kind="unavailable") from e
        names = []
        for m in data.get("models", []):
            if "generateContent" in m.get("supportedGenerationMethods", []):
                n = m.get("name", "").removeprefix("models/")
                if n.startswith("gemini") and "embedding" not in n and "tts" not in n and "image" not in n:
                    names.append(n)
        return sorted(set(names)) or [self.default_model]


def _error_from(status: int, data) -> ProviderError:
    err = (data or {}).get("error", {}) if isinstance(data, dict) else {}
    msg = err.get("message") or f"HTTP {status}"
    retry = None
    for d in err.get("details", []) or []:
        delay = d.get("retryDelay") if isinstance(d, dict) else None
        if delay:
            m = re.match(r"([\d.]+)s", str(delay))
            if m:
                retry = float(m.group(1))
    low = msg.lower()
    if status == 404 or err.get("status") == "NOT_FOUND" or "no longer available" in low or "is not found for api version" in low:
        return ProviderError(msg[:300], kind="model", status=status)
    if status == 429 or err.get("status") == "RESOURCE_EXHAUSTED":
        return ProviderError(msg[:300], kind="quota", retry_after=retry or 60.0, status=status)
    if status in (401, 403) or err.get("status") in {"PERMISSION_DENIED", "UNAUTHENTICATED"}:
        return ProviderError(msg[:300], kind="auth", status=status)
    if status == 400 and "API key" in msg:
        return ProviderError(msg[:300], kind="auth", status=status)
    if status >= 500:
        return ProviderError(msg[:300], kind="unavailable", retry_after=30.0, status=status)
    return ProviderError(msg[:300], kind="error", status=status)
