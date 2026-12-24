"""Tests for the expanded 26-tool Owner toolbox and Phase 3 Google adapter status."""

import pytest

from core.confirmation import ConfirmationGate
from core.rate_limit import RateLimiter
from db.database import JanusDB
from faces.owner import build_owner_session
from tools.base import ToolContext
from tools.google_adapters import google_integration_status


@pytest.mark.asyncio
async def test_owner_has_expanded_toolbox_and_tools_work(tmp_path):
    db = JanusDB(tmp_path / "owner_tools.db")
    db.seed_synthetic_data(workspace_label="dev")
    gate = ConfirmationGate()
    rl = RateLimiter(db=db)
    ctx = ToolContext(
        call_sid="CA-own",
        caller_number="+15550003333",
        owner_name="Alex",
        owner_email="alex@example.com",
        db=db,
        rate_limiter=rl,
        confirmation_gate=gate,
    )
    session = build_owner_session(ctx=ctx)
    names = set(session.tools.list_names())
    assert len(names) >= 24, f"Expected >=24 owner tools, got {len(names)}: {sorted(names)}"

    brief = await session.tools.execute("get_daily_brief", {})
    assert brief["ok"] is True and "today_events" in brief

    debrief = await session.tools.execute("end_of_day_debrief", {})
    assert debrief["ok"] is True and "open_tasks" in debrief

    emails = await session.tools.execute("search_emails", {"query": "Priya"})
    assert emails["ok"] is True and len(emails["emails"]) >= 1

    pref = await session.tools.execute("set_owner_preference", {"key": "protect_fridays", "value": "true"})
    assert pref["ok"] is True
    prefs = await session.tools.execute("get_owner_preferences", {})
    assert any(p["key"] == "protect_fridays" for p in prefs["preferences"])

    mems = await session.tools.execute("list_memories", {"limit": 5})
    assert mems["ok"] is True and len(mems["memories"]) >= 1

    db.close()


def test_google_integration_status_defaults_off():
    status = google_integration_status(use_real_google=False)
    assert status["use_real_google"] is False
    assert "calendar" in " ".join(status["scopes"])
    assert "gmail" in " ".join(status["scopes"])
    assert "tasks" in " ".join(status["scopes"])
