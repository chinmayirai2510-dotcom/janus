"""Call log & 'while you were away' digest tools (owner-only)."""

from __future__ import annotations

from typing import Any

from tools.base import ToolContext, ToolSpec


def build_owner_call_log_tools(ctx: ToolContext) -> list[ToolSpec]:
    def get_while_you_were_away(mark_read: bool = False) -> dict[str, Any]:
        unread = ctx.db.list_messages(unread_only=True, limit=10)
        bookings = ctx.db.list_bookings(limit=5)
        recent_calls = ctx.db.get_recent_calls(limit=5)
        if mark_read and unread:
            ctx.db.mark_messages_read()
        return {
            "ok": True,
            "unread_messages": unread,
            "recent_bookings": bookings,
            "recent_calls": recent_calls,
        }

    return [
        ToolSpec(
            name="get_while_you_were_away",
            description="Summarize who called, tentative bookings made, and unread messages left while the owner was away.",
            parameters={
                "type": "object",
                "properties": {"mark_read": {"type": "boolean"}},
            },
            handler=get_while_you_were_away,
            filler_phrase="Pulling up your recent calls.",
        )
    ]
