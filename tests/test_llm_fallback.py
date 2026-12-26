"""Tests for FallbackLLMProvider ordering (Groq primary -> Gemini 3.8/3.7/3.6/3.5 backup)."""

import pytest

from core.llm import FallbackLLMProvider, GeminiProvider, LLMProvider, LLMResponse


class _FailingProvider(LLMProvider):
    name = "groq"
    model = "qwen/qwen3.8-27b"

    def __init__(self):
        self.called = 0

    async def generate(self, **kwargs) -> LLMResponse:
        self.called += 1
        raise RuntimeError("429 rate limited")


class _SuccessProvider(LLMProvider):
    name = "gemini"
    model = "gemini-3.8-flash"

    def __init__(self):
        self.called = 0

    async def generate(self, **kwargs) -> LLMResponse:
        self.called += 1
        return LLMResponse(text="Backup replied.", provider="gemini", model="gemini-3.8-flash")


@pytest.mark.asyncio
async def test_fallback_chain_order_and_gemini_fallbacks():
    assert GeminiProvider.DEFAULT_FALLBACKS == (
        "gemini-3.8-flash",
        "gemini-3.7-flash",
        "gemini-3.6-flash",
        "gemini-3.5-flash",
    )

    primary = _FailingProvider()
    backup = _SuccessProvider()
    chain = FallbackLLMProvider(primary, [backup])
    resp = await chain.generate(system_prompt="sys", messages=[{"role": "user", "content": "hi"}], tools=[])
    assert primary.called == 1
    assert backup.called == 1
    assert resp.provider == "gemini"
    assert resp.text == "Backup replied."


@pytest.mark.asyncio
async def test_pass2_groq_429_falls_back_to_gemini():
    primary = _FailingProvider()
    backup = _SuccessProvider()
    chain = FallbackLLMProvider(primary, [backup])
    resp = await chain.generate(
        system_prompt="sys",
        messages=[{"role": "user", "content": "check my email"}],
        tools=[],
        tool_results=[{"name": "read_emails", "args": {}, "result": {"ok": True, "emails": []}}],
        raw_model_content={"role": "assistant", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "read_emails", "arguments": "{}"}}]},
    )
    assert primary.called == 1
    assert backup.called == 1
    assert resp.provider == "gemini"
    assert resp.text == "Backup replied."
