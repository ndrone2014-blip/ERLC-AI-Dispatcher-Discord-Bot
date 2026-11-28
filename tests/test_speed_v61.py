"""v6.1 "Speed" update: hedged AI requests, one time limit per request, faster Gemini, non-blocking voice."""
import asyncio
import time

import pytest

from ai.gemini import GeminiProvider
from ai.manager import AIManager, AIUnavailable
from ai.providers.base import AIProvider, AIResponse, ProviderError
from core.events import EventBus
from tests.conftest import GUILD


class Timed(AIProvider):
    def __init__(self, name, delay, error=None):
        super().__init__("m")
        self.name = self.label = name
        self.delay, self.error, self.calls = delay, error, 0

    @property
    def configured(self):
        return True

    async def generate(self, *, system, prompt, model=None, json_mode=False, max_tokens=600, temperature=0.3, timeout=20.0):
        self.calls += 1
        await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return AIResponse(text=self.name, provider=self.name, model="m", latency_ms=int(self.delay * 1000))


@pytest.mark.asyncio
async def test_slow_primary_is_raced_by_next_provider(db):
    slow, fast = Timed("gemini", 3.0), Timed("groq", 0.05)
    mgr = AIManager(db, EventBus(), [slow, fast])
    t0 = time.monotonic()
    r = await mgr.generate(GUILD, purpose="intent", system="s", prompt="p")
    took = time.monotonic() - t0
    assert r.provider == "groq" and took < 1.5, took     # did not wait out the slow provider
    assert slow.calls == 1 and fast.calls == 1


@pytest.mark.asyncio
async def test_whole_request_has_one_time_limit(db):
    hung = [Timed(n, 30.0) for n in ("gemini", "groq", "openrouter")]
    mgr = AIManager(db, EventBus(), hung)
    t0 = time.monotonic()
    with pytest.raises(AIUnavailable):
        await mgr.generate(GUILD, purpose="intent", system="s", prompt="p", timeout=1.0)
    assert time.monotonic() - t0 < 1.5                   # not 3 x the limit


@pytest.mark.asyncio
async def test_failed_provider_fails_over_instantly(db):
    bad = Timed("gemini", 0.0, error=ProviderError("down", kind="unavailable"))
    good = Timed("groq", 0.0)
    mgr = AIManager(db, EventBus(), [bad, good])
    t0 = time.monotonic()
    r = await mgr.generate(GUILD, purpose="intent", system="s", prompt="p")
    assert r.provider == "groq" and time.monotonic() - t0 < 0.5
    r = await mgr.generate(GUILD, purpose="intent", system="s", prompt="p2")
    assert r.provider == "groq" and bad.calls == 1        # cooling down, skipped straight away


@pytest.mark.asyncio
async def test_no_hedging_when_failover_off(db):
    slow, fast = Timed("gemini", 0.3), Timed("groq", 0.0)
    mgr = AIManager(db, EventBus(), [slow, fast])
    await mgr.update_ai_settings(GUILD, failover=False)
    r = await mgr.generate(GUILD, purpose="intent", system="s", prompt="p")
    assert r.provider == "gemini" and fast.calls == 0


def test_gemini3_uses_minimal_thinking():
    body = GeminiProvider._body("s", "p", "gemini-3.1-flash-lite", False, 200, 0.3)
    assert body["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "minimal"}
    body = GeminiProvider._body("s", "p", "gemini-3-pro", False, 200, 0.3)
    assert body["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "low"}
