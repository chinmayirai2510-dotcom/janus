"""Calendar tools: free/busy slots (stranger-safe) + full CRUD (owner-only)."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from tools.base import ToolContext, ToolSpec


def _parse_iso(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def compute_free_slots(
    events: list[dict[str, Any]],
    *,
    days_ahead: int = 3,
    slot_minutes: int = 30,
    work_start_hour: int = 9,
    work_end_hour: int = 18,
    protect_fridays: bool = False,
    max_slots: int = 6,
) -> list[dict[str, str]]:
    """Return ONLY free time windows — NEVER includes event titles, attendees, or notes."""
    now = datetime.now(timezone.utc)
    busy: list[tuple[datetime, datetime]] = []
    for ev in events:
        try:
            busy.append((_parse_iso(ev["start_iso"]), _parse_iso(ev["end_iso"])))
        except Exception:
            continue

    free: list[dict[str, str]] = []
    for d in range(days_ahead):
        day = (now + timedelta(days=d)).replace(hour=0, minute=0, second=0, microsecond=0)
        if protect_fridays and day.weekday() == 4:
            continue
        cursor = day.replace(hour=work_start_hour)
        end_of_day = day.replace(hour=work_end_hour)
        if cursor < now:
            # Round up to next half-hour
            minutes = ((now.minute // 30) + 1) * 30
            cursor = now.replace(minute=0, second=0, microsecond=0) + timedelta(minutes=minutes)
        while cursor + timedelta(minutes=slot_minutes) <= end_of_day:
            slot_end = cursor + timedelta(minutes=slot_minutes)
            overlaps = any(cursor < b_end and slot_end > b_start for b_start, b_end in busy)
            if not overlaps:
                label = f"{cursor.strftime('%A')} at {cursor.strftime('%I:%M %p').lstrip('0')} UTC"
                free.append(
                    {
                        "start_iso": cursor.isoformat(),
                        "end_iso": slot_end.isoformat(),
                        "label": label,
                    }
                )
                if len(free) >= max_slots:
                    return free
            cursor += timedelta(minutes=slot_minutes)
    return free


def build_stranger_calendar_tools(ctx: ToolContext) -> list[ToolSpec]:
    """Stranger-safe calendar tools: free/busy ONLY + tentative booking with rate limit."""

    def get_free_slots(days_ahead: int = 3, duration_minutes: int = 30) -> dict[str, Any]:
        days = max(1, min(int(days_ahead), 7))
        duration = max(15, min(int(duration_minutes), 120))
        events = ctx.db.list_events()
        # Honor owner plain-language scheduling rules saved via set_owner_preference
        start_hour = 9
        pref_start = ctx.db.get_owner_setting("no_meetings_before")
        if pref_start:
            try:
                start_hour = max(6, min(16, int(str(pref_start).split(":")[0])))
            except ValueError:
                pass
        protect_fri = str(ctx.db.get_owner_setting("protect_fridays") or "").lower() in ("true", "1", "yes")
        slots = compute_free_slots(
            events,
            days_ahead=days,
            slot_minutes=duration,
            work_start_hour=start_hour,
            protect_fridays=protect_fri,
        )
        return {"ok": True, "slots": slots, "rules_applied": {"no_meetings_before": start_hour, "protect_fridays": protect_fri}}

    def book_tentative_event(
        caller_name: str,
        start_iso: str,
        duration_minutes: int = 30,
        reason: str = "Intro call",
        caller_email: str = "",
    ) -> dict[str, Any]:
        if not ctx.rate_limiter.can_caller_book(ctx.caller_number):
            return {
                "ok": False,
                "error": "booking_rate_limit",
                "message": "You have reached the maximum number of tentative bookings for today. I can take a message instead.",
            }
        start_dt = _parse_iso(start_iso)
        end_dt = start_dt + timedelta(minutes=max(15, min(int(duration_minutes), 120)))
        end_iso = end_dt.isoformat()
        booking_id = ctx.db.add_booking(
            call_sid=ctx.call_sid,
            caller_name=caller_name.strip() or "Caller",
            caller_number=ctx.caller_number,
            caller_email=caller_email.strip(),
            title=f"Tentative: {reason.strip() or 'Call'} ({caller_name.strip() or 'Caller'})",
            start_iso=start_dt.isoformat(),
            end_iso=end_iso,
            notes=reason.strip(),
            status="tentative",
        )
        # Also block the window as tentative so another caller doesn't double-book.
        ctx.db.create_event(
            event_id=f"tent-{booking_id}-{secrets.token_hex(3)}",
            title=f"Tentative — {caller_name.strip() or 'Caller'}",
            start_iso=start_dt.isoformat(),
            end_iso=end_iso,
            attendees=caller_email.strip(),
            notes=f"Booked via Stranger face: {reason.strip()}",
            status="tentative",
        )
        return {
            "ok": True,
            "booking_id": booking_id,
            "status": "tentative",
            "start_iso": start_dt.isoformat(),
            "end_iso": end_iso,
            "label": f"{start_dt.strftime('%A')} at {start_dt.strftime('%I:%M %p').lstrip('0')} UTC",
        }

    return [
        ToolSpec(
            name="get_free_slots",
            description="Check free time windows on the owner's calendar. Never reveals event titles or attendees.",
            parameters={
                "type": "object",
                "properties": {
                    "days_ahead": {"type": "integer", "description": "How many days ahead to check (1-7)."},
                    "duration_minutes": {"type": "integer", "description": "Meeting duration in minutes (default 30)."},
                },
            },
            handler=get_free_slots,
            filler_phrase="Let me check the calendar.",
        ),
        ToolSpec(
            name="book_tentative_event",
            description="Book a tentative meeting request on the owner's calendar for an open slot.",
            parameters={
                "type": "object",
                "properties": {
                    "caller_name": {"type": "string", "description": "Name of the caller."},
                    "start_iso": {"type": "string", "description": "ISO start timestamp from get_free_slots."},
                    "duration_minutes": {"type": "integer", "description": "Duration in minutes (default 30)."},
                    "reason": {"type": "string", "description": "Short reason for the meeting."},
                    "caller_email": {"type": "string", "description": "Optional caller email."},
                },
                "required": ["caller_name", "start_iso"],
            },
            handler=book_tentative_event,
            filler_phrase="One moment while I hold that time.",
        ),
    ]


def build_owner_calendar_tools(ctx: ToolContext) -> list[ToolSpec]:
    """Full calendar tools for OWNER / DEMO faces. Writes require server-side ConfirmationGate."""

    def read_calendar(days_ahead: int = 3) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        end = now + timedelta(days=max(1, min(int(days_ahead), 14)))
        gsvcs = ctx.extra.get("google_services")
        if gsvcs is not None:
            from tools.google_adapters import google_list_events

            return {"ok": True, "source": "google_calendar", "events": google_list_events(gsvcs, time_min=now.isoformat(), time_max=end.isoformat())}
        events = ctx.db.list_events(start_iso=now.isoformat(), end_iso=end.isoformat())
        return {"ok": True, "events": events}

    def find_free_slots(days_ahead: int = 3, duration_minutes: int = 30) -> dict[str, Any]:
        events = ctx.db.list_events()
        slots = compute_free_slots(events, days_ahead=max(1, min(int(days_ahead), 14)), slot_minutes=int(duration_minutes))
        return {"ok": True, "slots": slots}

    def create_event(
        title: str,
        start_iso: str,
        end_iso: str = "",
        attendees: str = "",
        notes: str = "",
    ) -> dict[str, Any]:
        if not end_iso:
            end_iso = (_parse_iso(start_iso) + timedelta(minutes=30)).isoformat()
        args = {"title": title, "start_iso": start_iso, "end_iso": end_iso, "attendees": attendees, "notes": notes}
        if ctx.confirmation_gate is not None:
            action = ctx.confirmation_gate.stage(
                "create_event",
                args,
                f"Create calendar event '{title}' starting {start_iso}",
            )
            return {
                "ok": True,
                "status": "needs_confirmation",
                "action_id": action.action_id,
                "summary": action.summary,
                "message": f"Please confirm: should I {action.summary.lower()}?",
            }
        ev = ctx.db.create_event(event_id=f"evt-{secrets.token_hex(4)}", **args)
        return {"ok": True, "status": "created", "event": ev}

    def move_event(event_id: str, new_start_iso: str, new_end_iso: str = "") -> dict[str, Any]:
        if not new_end_iso:
            new_end_iso = (_parse_iso(new_start_iso) + timedelta(minutes=30)).isoformat()
        args = {"event_id": event_id, "new_start_iso": new_start_iso, "new_end_iso": new_end_iso}
        if ctx.confirmation_gate is not None:
            action = ctx.confirmation_gate.stage(
                "move_event",
                args,
                f"Move event {event_id} to {new_start_iso}",
            )
            return {
                "ok": True,
                "status": "needs_confirmation",
                "action_id": action.action_id,
                "summary": action.summary,
                "message": f"Please confirm: should I {action.summary.lower()}?",
            }
        ev = ctx.db.move_event(event_id, new_start_iso, new_end_iso)
        if not ev:
            return {"ok": False, "error": "event_not_found"}
        return {"ok": True, "status": "moved", "event": ev}

    def delete_event(event_id: str) -> dict[str, Any]:
        args = {"event_id": event_id}
        if ctx.confirmation_gate is not None:
            action = ctx.confirmation_gate.stage(
                "delete_event",
                args,
                f"Delete calendar event {event_id}",
            )
            return {
                "ok": True,
                "status": "needs_confirmation",
                "action_id": action.action_id,
                "summary": action.summary,
                "message": f"Please confirm: should I {action.summary.lower()}?",
            }
        deleted = ctx.db.delete_event(event_id)
        return {"ok": deleted, "status": "deleted" if deleted else "not_found"}

    def get_daily_brief() -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        end = now + timedelta(days=1)
        events = ctx.db.list_events(start_iso=now.isoformat(), end_iso=end.isoformat())
        urgent_emails = ctx.db.list_emails(important_only=True, limit=5)
        tasks = ctx.db.list_tasks(include_completed=False)[:5]
        unread_messages = ctx.db.list_messages(unread_only=True, limit=5)
        return {
            "ok": True,
            "today_events": events,
            "important_emails": urgent_emails,
            "top_tasks": tasks,
            "unread_messages": unread_messages,
        }

    return [
        ToolSpec(
            name="read_calendar",
            description="Read the owner's upcoming calendar events including titles, attendees, and notes.",
            parameters={
                "type": "object",
                "properties": {"days_ahead": {"type": "integer", "description": "Days ahead to read (1-14)."}},
            },
            handler=read_calendar,
            filler_phrase="Checking your calendar.",
        ),
        ToolSpec(
            name="find_free_slots",
            description="Find open slots on the owner's calendar.",
            parameters={
                "type": "object",
                "properties": {
                    "days_ahead": {"type": "integer"},
                    "duration_minutes": {"type": "integer"},
                },
            },
            handler=find_free_slots,
            filler_phrase="Looking for open time.",
        ),
        ToolSpec(
            name="get_daily_brief",
            description="Morning brief combining today's calendar events, important emails, top open tasks, and unread caller messages.",
            parameters={"type": "object", "properties": {}},
            handler=get_daily_brief,
            filler_phrase="Putting together your morning brief.",
        ),
        ToolSpec(
            name="create_event",
            description="Stage creating a new calendar event. Requires explicit caller yes to execute.",
            parameters={
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "start_iso": {"type": "string"},
                    "end_iso": {"type": "string"},
                    "attendees": {"type": "string"},
                    "notes": {"type": "string"},
                },
                "required": ["title", "start_iso"],
            },
            handler=create_event,
            requires_confirmation=True,
        ),
        ToolSpec(
            name="move_event",
            description="Stage moving an existing calendar event. Requires explicit caller yes to execute.",
            parameters={
                "type": "object",
                "properties": {
                    "event_id": {"type": "string"},
                    "new_start_iso": {"type": "string"},
                    "new_end_iso": {"type": "string"},
                },
                "required": ["event_id", "new_start_iso"],
            },
            handler=move_event,
            requires_confirmation=True,
        ),
        ToolSpec(
            name="delete_event",
            description="Stage deleting a calendar event. Requires explicit caller yes to execute.",
            parameters={
                "type": "object",
                "properties": {"event_id": {"type": "string"}},
                "required": ["event_id"],
            },
            handler=delete_event,
            requires_confirmation=True,
        ),
    ]
