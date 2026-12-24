"""Server-side pending-action confirmation gate for owner side-effect tools.

The LLM cannot self-approve. The first call stores a pending action and returns
status='needs_confirmation'. Execution happens ONLY via confirm_pending_action()
after the server verifies the caller's latest utterance matches an affirmative.
"""

from __future__ import annotations

import re
import secrets
import time
from dataclasses import dataclass, field
from typing import Any

AFFIRMATIVE_PATTERN = re.compile(
    r"^\s*(?:"
    r"yes[,.\s]+(?:please|go ahead|send it|do it|book it|create it|delete it|move it|confirm)|"
    r"yes|yeah|yep|yup|sure|ok|okay|confirm|confirmed|go ahead|do it|send it|"
    r"please do|sounds good|approved?|proceed|that's right|thats right|affirmative"
    r")[.!,\s]*$",
    re.IGNORECASE,
)

NEGATIVE_PATTERN = re.compile(
    r"^\s*(?:"
    r"no[,.\s]+(?:thanks|thank you|cancel|stop|never ?mind|don't|dont)|"
    r"nope[,.\s]+(?:cancel|stop|never ?mind|don't|dont)|"
    r"no|nope|nah|cancel|stop|never ?mind|don't|dont|abort|wait|hold on"
    r")[.!,\s]*$",
    re.IGNORECASE,
)


def is_affirmative(utterance: str) -> bool:
    if not utterance:
        return False
    return bool(AFFIRMATIVE_PATTERN.match(utterance.strip()))


def is_negative(utterance: str) -> bool:
    if not utterance:
        return False
    return bool(NEGATIVE_PATTERN.match(utterance.strip()))


@dataclass
class PendingAction:
    action_id: str
    tool_name: str
    args: dict[str, Any]
    summary: str
    created_at: float = field(default_factory=time.time)
    expires_in_seconds: float = 120.0

    def is_expired(self, now: float | None = None) -> bool:
        current = time.time() if now is None else now
        return current > self.created_at + self.expires_in_seconds


class ConfirmationGate:
    """Per-session state machine enforcing explicit caller confirmation."""

    def __init__(self, ttl_seconds: float = 120.0) -> None:
        self.ttl_seconds = ttl_seconds
        self._pending: PendingAction | None = None

    @property
    def pending(self) -> PendingAction | None:
        if self._pending and self._pending.is_expired():
            self._pending = None
        return self._pending

    def stage(self, tool_name: str, args: dict[str, Any], summary: str) -> PendingAction:
        action = PendingAction(
            action_id=secrets.token_hex(6),
            tool_name=tool_name,
            args=dict(args),
            summary=summary,
            created_at=time.time(),
            expires_in_seconds=self.ttl_seconds,
        )
        self._pending = action
        return action

    def consume_if_confirmed(
        self, latest_user_utterance: str, now: float | None = None
    ) -> tuple[PendingAction | None, str]:
        """Attempt to consume the pending action based strictly on the caller's latest utterance.

        Returns (action_or_none, status):
        - (action, 'confirmed') if pending exists, not expired, and utterance is affirmative.
        - (None, 'cancelled') if pending exists and utterance is negative (clears pending).
        - (None, 'expired') if pending existed but expired (clears pending).
        - (None, 'not_confirmed') if pending exists but utterance is neither yes nor no.
        - (None, 'none') if no pending action exists.
        """
        if self._pending is None:
            return None, "none"
        if self._pending.is_expired(now=now):
            self._pending = None
            return None, "expired"
        if is_negative(latest_user_utterance):
            self._pending = None
            return None, "cancelled"
        if is_affirmative(latest_user_utterance):
            action = self._pending
            self._pending = None
            return action, "confirmed"
        return None, "not_confirmed"

    def clear(self) -> None:
        self._pending = None
