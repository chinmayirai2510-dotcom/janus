"""OWNER face — private chief of staff with full toolbox and confirmation gate."""

from __future__ import annotations

from faces.base import FaceSession, FaceType
from tools.base import ToolContext, ToolRegistry
from tools.call_log import build_owner_call_log_tools
from tools.calendar import build_owner_calendar_tools
from tools.gmail import build_owner_gmail_tools
from tools.memory import build_owner_memory_tools
from tools.preferences import build_owner_preference_tools
from tools.tasks import build_owner_task_tools


def build_owner_session(
    *,
    ctx: ToolContext,
    face: FaceType = "owner",
    voice_provider: str = "google",
    voice_name: str = "en-US-Neural2-D",
) -> FaceSession:
    registry = ToolRegistry()
    all_specs = (
        build_owner_call_log_tools(ctx)
        + build_owner_calendar_tools(ctx)
        + build_owner_gmail_tools(ctx)
        + build_owner_task_tools(ctx)
        + build_owner_memory_tools(ctx)
        + build_owner_preference_tools(ctx)
    )
    for spec in all_specs:
        registry.register(spec)

    # Build a crisp "while you were away" opening digest directly from the DB.
    unread = ctx.db.list_messages(unread_only=True, limit=3)
    bookings = ctx.db.list_bookings(limit=3)
    if unread:
        top = unread[0]
        digest = (
            f"While you were away, you got {len(unread)} new message"
            f"{'s' if len(unread) != 1 else ''}. "
            f"Most urgent is from {top['caller_name']} about {top['reason'] or 'a callback'}."
        )
    elif bookings:
        digest = f"While you were away, {len(bookings)} tentative meeting request came in."
    else:
        digest = "While you were away, things were quiet — no new messages or bookings."

    label = "Demo workspace ready. " if face == "demo" else ""
    greeting = f"{label}Welcome back, {ctx.owner_name}. {digest} What would you like to tackle?"

    system_prompt = (
        f"You are Janus, the private AI chief of staff for {ctx.owner_name}. "
        f"{'You are currently running in DEMO mode on a synthetic workspace. ' if face == 'demo' else ''}"
        "You are speaking on a live phone call. Never claim to be human. "
        "Keep every reply concise, crisp, and spoken-style (no markdown, no numbered lists, read dates naturally). "
        "Use your tools for calendar, emails, tasks, long-term memory, and recent call digests. "
        "For sending emails or creating, moving, or deleting calendar events, call the tool once to stage it — "
        "the server enforces a confirmation gate and returns needs_confirmation. Ask the owner clearly for a yes or no. "
        "When they ask 'what did I tell you about...', always call search_memory. "
        "If the caller describes an emergency, tell them to hang up and dial local emergency services."
    )
    return FaceSession(
        face=face,
        system_prompt=system_prompt,
        voice_provider=voice_provider,
        voice_name=voice_name,
        tools=registry,
        ctx=ctx,
        greeting=greeting,
    )
