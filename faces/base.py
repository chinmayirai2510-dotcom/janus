"""Face session abstraction (Stranger / Owner / Demo)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from tools.base import ToolContext, ToolRegistry

FaceType = Literal["stranger", "owner", "demo"]


@dataclass
class FaceSession:
    face: FaceType
    system_prompt: str
    voice_provider: str
    voice_name: str
    tools: ToolRegistry
    ctx: ToolContext
    greeting: str
    history: list[dict[str, Any]] = field(default_factory=list)
    tokens_used: int = 0

    def append_user(self, text: str) -> None:
        self.history.append({"role": "user", "content": text})

    def append_assistant(self, text: str) -> None:
        self.history.append({"role": "assistant", "content": text})

    def trim_last_assistant_to(self, spoken_prefix: str) -> bool:
        """Trim the last assistant turn to what was actually spoken before barge-in."""
        for i in range(len(self.history) - 1, -1, -1):
            if self.history[i]["role"] == "assistant":
                prefix = spoken_prefix.strip()
                if prefix:
                    self.history[i]["content"] = prefix
                else:
                    self.history.pop(i)
                return True
        return False
