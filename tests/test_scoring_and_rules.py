"""Tests for stranger spam/priority scoring and owner scheduling-rule enforcement."""

import pytest

from core.rate_limit import RateLimiter
from core.scoring import score_stranger_utterance
from db.database import JanusDB
from tools.base import ToolContext
from tools.calendar import build_stranger_calendar_tools
from tools.messages import build_stranger_message_tools


def test_spam_and_priority_scoring():
    spam = score_stranger_utterance("Hi, calling about your car extended warranty and SEO services.")
    assert spam["is_spam"] is True
    assert spam["label"] == "spam"

    vip = score_stranger_utterance(
        "Hi Alex, this is Priya from Northstar Ventures calling about an urgent investor partnership pilot today."
    )
    assert vip["is_spam"] is False
    assert vip["label"] == "high"
    assert vip["score"] >= 75


@pytest.mark.asyncio
async def test_stranger_respects_owner_scheduling_rules(tmp_path):
    db = JanusDB(tmp_path / "rules.db")
    db.seed_synthetic_data(workspace_label="dev")
    db.set_owner_setting("no_meetings_before", "11:00")
    db.set_owner_setting("protect_fridays", "true")

    ctx = ToolContext(
        call_sid="CA-rules",
        caller_number="+15550004444",
        owner_name="Alex",
        owner_email="alex@example.com",
        db=db,
        rate_limiter=RateLimiter(db=db),
    )
    get_slots = build_stranger_calendar_tools(ctx)[0].handler
    res = get_slots(days_ahead=5, duration_minutes=30)
    assert res["ok"] is True
    assert res["rules_applied"]["no_meetings_before"] == 11
    assert res["rules_applied"]["protect_fridays"] is True
    for s in res["slots"]:
        assert "Friday" not in s["label"]

    take_msg = build_stranger_message_tools(ctx)[0].handler
    saved = take_msg(caller_name="SpamBot", message="Limited time offer for SEO services", reason="Sales")
    assert saved["ok"] is True
    assert saved["priority_label"] == "spam"
    db.close()
