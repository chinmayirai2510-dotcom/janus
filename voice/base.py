"""VoiceTransport abstraction so Twilio ConversationRelay, Agent Connect, and Simulator share one interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class TransportEvent:
    type: str  # setup | prompt | interrupt | dtmf | error | close
    call_sid: str = ""
    from_number: str = ""
    to_number: str = ""
    voice_prompt: str = ""
    utterance_until_interrupt: str = ""
    digit: str = ""
    custom_parameters: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)


class VoiceTransport(ABC):
    @abstractmethod
    async def receive_event(self) -> TransportEvent:
        ...

    @abstractmethod
    async def send_text(self, token: str, *, last: bool = True) -> None:
        ...

    @abstractmethod
    async def send_end(self, handoff_data: dict[str, Any] | None = None) -> None:
        ...

    async def send_meta(self, payload: dict[str, Any]) -> None:
        """Optional telemetry hook (used by SimulatorTransport; no-op for Twilio)."""
        return None
