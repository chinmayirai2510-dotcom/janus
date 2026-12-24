"""Abuse limits: max call duration, token budget, booking rate limit, block list."""

from __future__ import annotations

import time


class RateLimiter:
    def __init__(
        self,
        *,
        db,
        max_call_seconds: int = 300,
        max_tokens_per_call: int = 8000,
        max_bookings_per_caller_per_day: int = 3,
        blocked_numbers: set[str] | None = None,
    ) -> None:
        self.db = db
        self.max_call_seconds = max_call_seconds
        self.max_tokens_per_call = max_tokens_per_call
        self.max_bookings_per_caller_per_day = max_bookings_per_caller_per_day
        self.blocked_numbers = blocked_numbers or set()

    def is_blocked(self, caller_number: str) -> bool:
        return bool(caller_number and caller_number.strip() in self.blocked_numbers)

    def is_call_expired(self, started_at: float, now: float | None = None) -> bool:
        current = time.time() if now is None else now
        return (current - started_at) >= self.max_call_seconds

    def can_spend_tokens(self, tokens_used: int) -> bool:
        return tokens_used < self.max_tokens_per_call

    def can_caller_book(self, caller_number: str, now: int | None = None) -> bool:
        if not caller_number:
            return True
        current = int(time.time()) if now is None else int(now)
        day_ago = current - 86400
        count = self.db.count_recent_bookings(caller_number, since_ts=day_ago)
        return count < self.max_bookings_per_caller_per_day
