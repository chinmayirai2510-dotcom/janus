"""Tool abstractions and per-face ToolRegistry enforcing hard server-side isolation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Awaitable


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema object
    handler: Callable[..., Awaitable[dict[str, Any]] | dict[str, Any]]
    filler_phrase: str = ""
    requires_confirmation: bool = False


class ToolRegistry:
    """Physically holds ONLY the tools registered for a specific face session."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def list_names(self) -> list[str]:
        return sorted(self._tools.keys())

    def has(self, name: str) -> bool:
        return name in self._tools

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def schemas(self) -> list[dict[str, Any]]:
        return [
            {
                "name": s.name,
                "description": s.description,
                "parameters": s.parameters,
            }
            for s in self._tools.values()
        ]

    async def execute(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        spec = self._tools.get(name)
        if spec is None:
            # Hard server-side denial even if an LLM hallucinates or is jailbroken.
            return {
                "ok": False,
                "error": f"tool_not_authorized:{name}",
                "message": "That action is not available on this line.",
            }
        import inspect

        result = spec.handler(**(args or {}))
        if inspect.isawaitable(result):
            return await result
        return result


@dataclass
class ToolContext:
    call_sid: str
    caller_number: str
    owner_name: str
    owner_email: str
    db: Any
    rate_limiter: Any
    confirmation_gate: Any | None = None
    latest_user_utterance: str = ""
    extra: dict[str, Any] = field(default_factory=dict)
