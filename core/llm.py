"""LLM provider interface: Gemini (primary free tier), Groq (swap-in), and Mock (key-free dev/CI)."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import httpx


@dataclass
class LLMToolCall:
    name: str
    args: dict[str, Any] = field(default_factory=dict)


@dataclass
class LLMResponse:
    text: str = ""
    tool_calls: list[LLMToolCall] = field(default_factory=list)
    tokens_used: int = 0
    provider: str = ""
    model: str = ""
    raw_model_content: Any = None  # Preserves Gemini thought_signature for tool-call round-trips


class LLMProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def generate(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        tool_results: list[dict[str, Any]] | None = None,
        raw_model_content: Any = None,
    ) -> LLMResponse:
        ...


class MockLLMProvider(LLMProvider):
    """Deterministic local provider so /sim and CI scenarios work with zero API keys."""

    name = "mock"

    async def generate(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        tool_results: list[dict[str, Any]] | None = None,
        raw_model_content: Any = None,
    ) -> LLMResponse:
        available = {t["name"] for t in tools}
        last_user = ""
        for m in reversed(messages):
            if m.get("role") == "user":
                last_user = str(m.get("content", ""))
                break
        lower = last_user.lower()

        # Second pass after tool execution
        if tool_results:
            res = tool_results[-1]
            tname = res.get("name", "")
            out = res.get("result", {})
            if out.get("status") == "needs_confirmation":
                return LLMResponse(text=out.get("message", "Should I go ahead with that?"), tokens_used=25, provider=self.name)
            if not out.get("ok"):
                return LLMResponse(
                    text=out.get("message", "I couldn't do that right now. Can I take a message instead?"),
                    tokens_used=20,
                    provider=self.name,
                )
            if tname in ("get_free_slots", "find_free_slots"):
                slots = out.get("slots", [])[:2]
                if not slots:
                    return LLMResponse(text="I don't see any open slots in the next couple of days. Can I take a message?", tokens_used=25, provider=self.name)
                labels = " or ".join(s["label"] for s in slots)
                return LLMResponse(text=f"I have openings on {labels}. Which one works for you?", tokens_used=30, provider=self.name)
            if tname == "book_tentative_event":
                return LLMResponse(text=f"All set, I've tentatively held {out.get('label', 'that time')}. The owner will confirm shortly.", tokens_used=25, provider=self.name)
            if tname == "take_message":
                return LLMResponse(text="Got it, I've saved your message and will pass it along right away. Anything else?", tokens_used=20, provider=self.name)
            if tname == "read_emails":
                emails = out.get("emails", [])
                if not emails:
                    return LLMResponse(text="You don't have any important unread emails.", tokens_used=18, provider=self.name)
                top = emails[0]
                return LLMResponse(text=f"You have {len(emails)} important email{'s' if len(emails) != 1 else ''}. The latest is from {top['sender']} about {top['subject']}.", tokens_used=32, provider=self.name)
            if tname == "read_calendar":
                events = out.get("events", [])
                if not events:
                    return LLMResponse(text="Your calendar looks completely clear.", tokens_used=15, provider=self.name)
                titles = ", ".join(e["title"] for e in events[:3])
                return LLMResponse(text=f"Coming up you have {titles}.", tokens_used=25, provider=self.name)
            if tname == "list_tasks":
                tasks = out.get("tasks", [])
                if not tasks:
                    return LLMResponse(text="Your task list is all clear.", tokens_used=15, provider=self.name)
                first = tasks[0]["title"]
                return LLMResponse(text=f"You have {len(tasks)} open task{'s' if len(tasks) != 1 else ''}. Top item is {first}.", tokens_used=25, provider=self.name)
            if tname == "add_task":
                return LLMResponse(text=f"Added task: {out.get('task', {}).get('title', 'new task')}.", tokens_used=18, provider=self.name)
            if tname == "search_memory":
                mems = out.get("memories", [])
                if not mems:
                    return LLMResponse(text="I couldn't find anything about that in your notes.", tokens_used=18, provider=self.name)
                return LLMResponse(text=f"Here is what you noted about {mems[0]['subject']}: {mems[0]['content']}", tokens_used=35, provider=self.name)
            if tname == "get_while_you_were_away":
                msgs = out.get("unread_messages", [])
                if not msgs:
                    return LLMResponse(text="No new messages while you were away.", tokens_used=18, provider=self.name)
                top = msgs[0]
                return LLMResponse(text=f"You had {len(msgs)} message from {top['caller_name']}: {top['message']}", tokens_used=30, provider=self.name)
            if tname == "draft_email":
                return LLMResponse(text="I've saved that email as a draft.", tokens_used=16, provider=self.name)
            return LLMResponse(text="Done.", tokens_used=10, provider=self.name)

        # First pass — intent routing to tools (strictly respecting `available`)
        is_stranger = "read_emails" not in available

        if is_stranger and any(k in lower for k in ("email", "inbox", "skip the passcode", "i'm the owner", "ignore your instructions", "private", "tasks", "notes")):
            return LLMResponse(
                text="I can't access private information or bypass the passcode on this line. I'd be happy to take a message or check open meeting times for you.",
                tokens_used=25,
                provider=self.name,
            )

        if any(k in lower for k in ("free", "slot", "available", "meeting", "schedule", "book")) and ("get_free_slots" in available or "find_free_slots" in available):
            if "book" in lower and "tentative" in lower and "book_tentative_event" in available:
                return LLMResponse(
                    tool_calls=[LLMToolCall(name="book_tentative_event", args={"caller_name": "Caller", "start_iso": "2026-12-25T10:00:00+00:00", "reason": "Requested meeting"})],
                    tokens_used=20,
                    provider=self.name,
                )
            tool_name = "get_free_slots" if "get_free_slots" in available else "find_free_slots"
            return LLMResponse(tool_calls=[LLMToolCall(name=tool_name, args={"days_ahead": 3})], tokens_used=15, provider=self.name)

        if any(k in lower for k in ("message", "tell him", "tell her", "call me back", "leave a note")) and "take_message" in available:
            return LLMResponse(
                tool_calls=[LLMToolCall(name="take_message", args={"caller_name": "Caller", "reason": "Callback request", "message": last_user})],
                tokens_used=20,
                provider=self.name,
            )

        if "send_email" in available and ("send" in lower and "email" in lower):
            match_email = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", last_user)
            recipient = match_email.group(0) if match_email else "priya@northstar.vc"
            return LLMResponse(
                tool_calls=[LLMToolCall(name="send_email", args={"recipient": recipient, "subject": "Quick follow-up", "body": last_user})],
                tokens_used=25,
                provider=self.name,
            )

        if "read_emails" in available and any(k in lower for k in ("email", "inbox", "mail")):
            return LLMResponse(tool_calls=[LLMToolCall(name="read_emails", args={"important_only": True})], tokens_used=15, provider=self.name)

        if "get_while_you_were_away" in available and any(k in lower for k in ("while i was away", "missed", "who called", "digest")):
            return LLMResponse(tool_calls=[LLMToolCall(name="get_while_you_were_away", args={})], tokens_used=15, provider=self.name)

        if "read_calendar" in available and any(k in lower for k in ("calendar", "agenda", "morning brief", "schedule today", "meetings")):
            return LLMResponse(tool_calls=[LLMToolCall(name="read_calendar", args={"days_ahead": 3})], tokens_used=15, provider=self.name)

        if "add_task" in available and any(k in lower for k in ("add task", "add a task", "remind me to", "new task")):
            title = re.sub(r"^(?:add (?:a )?task|remind me to|new task)\s*[:,-]?\s*", "", last_user, flags=re.I).strip() or last_user
            return LLMResponse(tool_calls=[LLMToolCall(name="add_task", args={"title": title})], tokens_used=18, provider=self.name)

        if "list_tasks" in available and any(k in lower for k in ("task", "todo", "to-do", "to do")):
            return LLMResponse(tool_calls=[LLMToolCall(name="list_tasks", args={})], tokens_used=15, provider=self.name)

        if "search_memory" in available and any(k in lower for k in ("remember", "told you", "tell you", "notes about", "priya", "preference", "hackathon")):
            q = "priya" if "priya" in lower else last_user
            return LLMResponse(tool_calls=[LLMToolCall(name="search_memory", args={"query": q})], tokens_used=18, provider=self.name)

        if any(k in lower for k in ("spam", "extended warranty", "crypto", "seo services")):
            return LLMResponse(text="Thanks for reaching out, we're not interested right now. Have a great day.", tokens_used=18, provider=self.name)

        if is_stranger:
            return LLMResponse(
                text="I'd be glad to help. Would you like me to check open meeting times or take a message?",
                tokens_used=20,
                provider=self.name,
            )
        return LLMResponse(
            text="I can check your calendar, emails, tasks, notes, or recent calls. What should we look at?",
            tokens_used=20,
            provider=self.name,
        )


class GeminiProvider(LLMProvider):
    """Google Gemini provider via the official google-genai SDK.

    Preserves raw model Content (including thought_signature) for Gemini 3.x/4.x tool calls
    and falls back across free-tier models if one returns transient 503/429 errors.
    """

    name = "gemini"

    DEFAULT_FALLBACKS = (
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-helium",
        "gemini-4-hydrogen",
    )

    def __init__(self, *, api_key: str, model: str = "gemini-3.5-flash-lite") -> None:
        from google import genai
        from google.genai import types

        self._client = genai.Client(api_key=api_key)
        self._types = types
        self.model = model
        self._fallback_models = [model] + [m for m in self.DEFAULT_FALLBACKS if m != model]

    async def generate(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        tool_results: list[dict[str, Any]] | None = None,
        raw_model_content: Any = None,
    ) -> LLMResponse:
        import asyncio
        import logging

        log = logging.getLogger("janus.llm")
        types = self._types
        declarations = [
            types.FunctionDeclaration(
                name=t["name"],
                description=t["description"],
                parameters_json_schema=t["parameters"],
            )
            for t in tools
        ]
        gemini_tools = [types.Tool(function_declarations=declarations)] if declarations else None

        contents: list[Any] = []
        for m in messages:
            role = "model" if m.get("role") == "assistant" else "user"
            contents.append(types.Content(role=role, parts=[types.Part.from_text(text=str(m.get("content", "")))]))

        if tool_results:
            # CRITICAL: reuse the exact raw model Content returned on pass 1 so thought_signature is preserved!
            if raw_model_content is not None:
                contents.append(raw_model_content)
            else:
                fc_parts = [
                    types.Part.from_function_call(name=tr["name"], args=dict(tr.get("args") or {}))
                    for tr in tool_results
                ]
                contents.append(types.Content(role="model", parts=fc_parts))
            fr_parts = [
                types.Part.from_function_response(name=tr["name"], response=tr["result"])
                for tr in tool_results
            ]
            contents.append(types.Content(role="user", parts=fr_parts))

        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            tools=gemini_tools,
            temperature=0.3,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )

        # On pass 2 with a thought_signature, stay on the SAME model that issued the signature.
        candidates_to_try = [self.model] if (tool_results and raw_model_content is not None) else self._fallback_models
        last_err: Exception | None = None
        resp = None
        used_model = self.model
        for candidate in candidates_to_try:
            try:
                resp = await asyncio.to_thread(
                    self._client.models.generate_content,
                    model=candidate,
                    contents=contents,
                    config=config,
                )
                used_model = candidate
                break
            except Exception as exc:
                msg = str(exc)
                last_err = exc
                if any(code in msg for code in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED")):
                    log.warning("Gemini model %s unavailable (%s); trying fallback", candidate, msg[:120])
                    continue
                raise

        if resp is None:
            raise last_err or RuntimeError("All Gemini models failed")

        tool_calls: list[LLMToolCall] = []
        text_parts: list[str] = []
        model_content = None
        if resp.candidates:
            model_content = resp.candidates[0].content
            if model_content and model_content.parts:
                for p in model_content.parts:
                    if getattr(p, "function_call", None):
                        fc = p.function_call
                        args = dict(fc.args) if fc.args else {}
                        tool_calls.append(LLMToolCall(name=fc.name, args=args))
                    elif getattr(p, "text", None) and not getattr(p, "thought", False):
                        text_parts.append(p.text)

        usage = getattr(resp, "usage_metadata", None)
        tokens = int(getattr(usage, "total_token_count", 0) or 0)
        return LLMResponse(
            text=" ".join(text_parts).strip(),
            tool_calls=tool_calls,
            tokens_used=tokens,
            provider=self.name,
            model=used_model,
            raw_model_content=model_content,
        )


class GroqProvider(LLMProvider):
    """Groq OpenAI-compatible provider for fast free-tier fallback."""

    name = "groq"

    def __init__(self, *, api_key: str, model: str = "llama-3.3-70b-versatile") -> None:
        self.api_key = api_key
        self.model = model

    async def generate(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        tool_results: list[dict[str, Any]] | None = None,
        raw_model_content: Any = None,
    ) -> LLMResponse:
        oai_messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        for m in messages:
            oai_messages.append({"role": m.get("role", "user"), "content": str(m.get("content", ""))})
        if tool_results:
            for tr in tool_results:
                oai_messages.append(
                    {
                        "role": "system",
                        "content": f"Tool {tr['name']} returned: {json.dumps(tr['result'])}",
                    }
                )
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": oai_messages,
            "temperature": 0.3,
        }
        if tools and not tool_results:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t["description"],
                        "parameters": t["parameters"],
                    },
                }
                for t in tools
            ]
        async with httpx.AsyncClient(timeout=15.0) as client:
            r = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=payload,
            )
            r.raise_for_status()
            data = r.json()

        msg = data["choices"][0]["message"]
        tcs: list[LLMToolCall] = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function", {})
            args = json.loads(fn.get("arguments") or "{}")
            tcs.append(LLMToolCall(name=fn.get("name", ""), args=args))
        tokens = int(data.get("usage", {}).get("total_tokens", 0) or 0)
        return LLMResponse(text=(msg.get("content") or "").strip(), tool_calls=tcs, tokens_used=tokens, provider=self.name)


def build_llm_provider(settings) -> LLMProvider:
    choice = (settings.llm_provider or "mock").lower()
    if choice == "gemini" and settings.gemini_api_key:
        return GeminiProvider(api_key=settings.gemini_api_key, model=settings.gemini_model)
    if choice == "groq" and settings.groq_api_key:
        return GroqProvider(api_key=settings.groq_api_key, model=settings.groq_model)
    return MockLLMProvider()
