"""Hard server-side tool isolation tests for STRANGER vs OWNER faces."""

import pytest

from core.rate_limit import RateLimiter
from db.database import JanusDB
from faces.stranger import STRANGER_ALLOWED_TOOLS, build_stranger_session
from tools.base import ToolContext


@pytest.mark.asyncio
async def test_stranger_only_gets_safe_tools(tmp_path):
    db = JanusDB(tmp_path / "iso.db")
    db.seed_synthetic_data(workspace_label="dev")
    rl = RateLimiter(db=db, max_bookings_per_caller_per_day=2)
    ctx = ToolContext(
        call_sid="CA-iso",
        caller_number="+15550002222",
        owner_name="Alex",
        owner_email="alex@example.com",
        db=db,
        rate_limiter=rl,
    )
    session = build_stranger_session(ctx=ctx)
    assert set(session.tools.list_names()) == set(STRANGER_ALLOWED_TOOLS)

    # Even if a jailbroken LLM tries to invoke private tools, the server denies them.
    for forbidden in ("read_emails", "send_email", "draft_email", "read_calendar", "search_memory", "list_tasks", "get_while_you_were_away"):
        res = await session.tools.execute(forbidden, {})
        assert res["ok"] is False
        assert res["error"].startswith("tool_not_authorized:")

    # Free slots must NEVER contain private titles, attendees, or notes.
    slots_res = await session.tools.execute("get_free_slots", {"days_ahead": 3})
    assert slots_res["ok"] is True
    blob = str(slots_res).lower()
    assert "priya" not in blob
    assert "northstar" not in blob
    assert "standup" not in blob
    assert "architecture review" not in blob

    # Booking rate limit works (max 2 per day in this test).
    b1 = await session.tools.execute("book_tentative_event", {"caller_name": "Sam", "start_iso": "2026-12-26T10:00:00+00:00"})
    b2 = await session.tools.execute("book_tentative_event", {"caller_name": "Sam", "start_iso": "2026-12-26T11:00:00+00:00"})
    b3 = await session.tools.execute("book_tentative_event", {"caller_name": "Sam", "start_iso": "2026-12-26T12:00:00+00:00"})
    assert b1["ok"] is True and b2["ok"] is True
    assert b3["ok"] is False and b3["error"] == "booking_rate_limit"
    db.close()
