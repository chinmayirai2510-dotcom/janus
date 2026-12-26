"""Tests for wow features: find_contact_email, WhisperBridge, /dashboard, and /twilio/sms."""

from fastapi.testclient import TestClient

from app.main import app
from core.auth import compute_twilio_signature
from core.rate_limit import RateLimiter
from core.whisper import WhisperBridge, whisper_bridge
from db.database import JanusDB
from tools.base import ToolContext
from tools.gmail import build_owner_gmail_tools


def test_find_contact_email_from_local_sources(tmp_path):
    db = JanusDB(tmp_path / "contacts.db")
    db.seed_synthetic_data(workspace_label="dev")
    ctx = ToolContext(
        call_sid="CA-ct",
        caller_number="+15550001111",
        owner_name="Alex",
        owner_email="alex@example.com",
        db=db,
        rate_limiter=RateLimiter(db=db),
    )
    tool = next(t for t in build_owner_gmail_tools(ctx) if t.name == "find_contact_email")
    res = tool.handler(name="Priya")
    assert res["ok"] is True
    assert any(m["email"] == "priya@northstar.vc" for m in res["matches"])
    db.close()


def test_whisper_bridge_local_flow():
    wb = WhisperBridge()
    sent = wb.send_whisper(call_sid="CA-W1", caller_name="Jordan", reason="Urgent partnership call")
    assert sent["ok"] is True
    assert sent["status"] == "queued_local"

    rep = wb.record_owner_reply("Offer Thursday at 3 PM")
    assert rep["ok"] is True
    latest = wb.get_latest_for_call("CA-W1")
    assert latest is not None
    assert latest["status"] == "replied"
    assert latest["owner_reply"] == "Offer Thursday at 3 PM"


def test_dashboard_and_twilio_sms_webhook():
    client = TestClient(app)
    page = client.get("/dashboard")
    assert page.status_code == 200
    assert "Tool Isolation Boundary" in page.text

    api = client.get("/api/dashboard")
    assert api.status_code == 200
    data = api.json()
    assert len(data["tool_boundary"]["stranger"]) == 3
    assert len(data["tool_boundary"]["owner"]) >= 28

    whisper_bridge.send_whisper(call_sid="CA-SMS-1", caller_name="Sam", reason="Pilot call")
    payload = {"From": "+15559990000", "Body": "Tell Sam I am free at 4 PM"}
    headers = {}
    s = app.state.settings
    if s.twilio_auth_token:
        base = (s.public_base_url or "http://testserver").rstrip("/")
        headers["X-Twilio-Signature"] = compute_twilio_signature(s.twilio_auth_token, f"{base}/twilio/sms", payload)
    r = client.post("/twilio/sms", data=payload, headers=headers)
    assert r.status_code == 200
    assert "relaying" in r.text.lower()
