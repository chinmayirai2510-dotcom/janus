"""Call log, messages, bookings, and end-of-day debrief tools (owner-only)."""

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

    def list_messages(unread_only: bool = True, limit: int = 10) -> dict[str, Any]:
        return {"ok": True, "messages": ctx.db.list_messages(unread_only=bool(unread_only), limit=max(1, min(int(limit), 20)))}

    def mark_messages_read() -> dict[str, Any]:
        ctx.db.mark_messages_read()
        return {"ok": True, "status": "marked_read"}

    def get_recent_bookings(limit: int = 10) -> dict[str, Any]:
        return {"ok": True, "bookings": ctx.db.list_bookings(limit=max(1, min(int(limit), 20)))}

    def confirm_booking(booking_id: int) -> dict[str, Any]:
        if ctx.confirmation_gate is not None:
            action = ctx.confirmation_gate.stage(
                "confirm_booking",
                {"booking_id": int(booking_id)},
                f"Confirm tentative booking #{booking_id}",
            )
            return {
                "ok": True,
                "status": "needs_confirmation",
                "action_id": action.action_id,
                "summary": action.summary,
                "message": f"Please confirm: should I confirm booking {booking_id}?",
            }
        b = ctx.db.update_booking_status(int(booking_id), "confirmed")
        return {"ok": bool(b), "booking": b}

    def cancel_booking(booking_id: int) -> dict[str, Any]:
        if ctx.confirmation_gate is not None:
            action = ctx.confirmation_gate.stage(
                "cancel_booking",
                {"booking_id": int(booking_id)},
                f"Cancel booking #{booking_id}",
            )
            return {
                "ok": True,
                "status": "needs_confirmation",
                "action_id": action.action_id,
                "summary": action.summary,
                "message": f"Please confirm: should I cancel booking {booking_id}?",
            }
        b = ctx.db.update_booking_status(int(booking_id), "cancelled")
        return {"ok": bool(b), "booking": b}

    def end_of_day_debrief() -> dict[str, Any]:
        all_tasks = ctx.db.list_tasks(include_completed=True)
        completed = [t for t in all_tasks if t["completed"]]
        pending = [t for t in all_tasks if not t["completed"]]
        unread = ctx.db.list_messages(unread_only=True, limit=10)
        bookings = ctx.db.list_bookings(limit=5)
        events = ctx.db.list_events()
        return {
            "ok": True,
            "completed_tasks": completed,
            "open_tasks": pending[:5],
            "unread_messages": unread,
            "recent_bookings": bookings,
            "upcoming_events": events[:5],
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
        ),
        ToolSpec(
            name="list_messages",
            description="List caller messages (unread only or all).",
            parameters={
                "type": "object",
                "properties": {
                    "unread_only": {"type": "boolean"},
                    "limit": {"type": "integer"},
                },
            },
            handler=list_messages,
        ),
        ToolSpec(
            name="mark_messages_read",
            description="Mark all unread caller messages as read.",
            parameters={"type": "object", "properties": {}},
            handler=mark_messages_read,
        ),
        ToolSpec(
            name="get_recent_bookings",
            description="List tentative or confirmed bookings requested by callers.",
            parameters={
                "type": "object",
                "properties": {"limit": {"type": "integer"}},
            },
            handler=get_recent_bookings,
        ),
        ToolSpec(
            name="confirm_booking",
            description="Stage confirming a tentative booking. Requires explicit caller yes.",
            parameters={
                "type": "object",
                "properties": {"booking_id": {"type": "integer"}},
                "required": ["booking_id"],
            },
            handler=confirm_booking,
            requires_confirmation=True,
        ),
        ToolSpec(
            name="cancel_booking",
            description="Stage cancelling a booking. Requires explicit caller yes.",
            parameters={
                "type": "object",
                "properties": {"booking_id": {"type": "integer"}},
                "required": ["booking_id"],
            },
            handler=cancel_booking,
            requires_confirmation=True,
        ),
        ToolSpec(
            name="end_of_day_debrief",
            description="Compile an end-of-day debrief with completed tasks, remaining open tasks, unread messages, and upcoming events.",
            parameters={"type": "object", "properties": {}},
            handler=end_of_day_debrief,
            filler_phrase="Putting together your end-of-day debrief.",
        ),
    ]
