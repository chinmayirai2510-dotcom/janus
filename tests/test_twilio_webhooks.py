"""Tests for Phase 4 Twilio TwiML webhooks (/twilio/voice and /twilio/route)."""

import re

from fastapi.testclient import TestClient

from app.main import app
from core.auth import compute_twilio_signature, verify_face_token


def _sig_headers(path: str, data: dict[str, str]) -> dict[str, str]:
    s = app.state.settings
    if not s.twilio_auth_token:
        return {}
    base = (s.public_base_url or "http://testserver").rstrip("/")
    sig = compute_twilio_signature(s.twilio_auth_token, f"{base}{path}", data)
    return {"X-Twilio-Signature": sig}


def test_twilio_voice_returns_gather_twiml():
    client = TestClient(app)
    data = {"CallSid": "CA100", "From": "+15551112222"}
    r = client.post("/twilio/voice", data=data, headers=_sig_headers("/twilio/voice", data))
    assert r.status_code == 200
    assert "application/xml" in r.headers["content-type"]
    assert "<Gather" in r.text
    assert "/twilio/route" in r.text
    assert "AI assistant" in r.text


def test_twilio_route_assigns_signed_face_token():
    client = TestClient(app)
    # 1. No passcode -> stranger face
    d1 = {"CallSid": "CA101", "From": "+15551112223"}
    r1 = client.post("/twilio/route", data=d1, headers=_sig_headers("/twilio/route", d1))
    assert r1.status_code == 200
    assert "<ConversationRelay" in r1.text
    m1 = re.search(r'<Parameter name="faceToken" value="([^"]+)"', r1.text)
    assert m1 is not None
    p1 = verify_face_token(
        secret=app.state.settings.token_signing_secret,
        token=m1.group(1),
        expected_call_sid="CA101",
    )
    assert p1.face == "stranger"

    # 2. Demo passcode (9999) -> demo face
    d2 = {"CallSid": "CA102", "From": "+15551112224", "Digits": "9999"}
    r2 = client.post("/twilio/route", data=d2, headers=_sig_headers("/twilio/route", d2))
    assert r2.status_code == 200
    m2 = re.search(r'<Parameter name="faceToken" value="([^"]+)"', r2.text)
    assert m2 is not None
    p2 = verify_face_token(
        secret=app.state.settings.token_signing_secret,
        token=m2.group(1),
        expected_call_sid="CA102",
    )
    assert p2.face == "demo"
    assert "Demo workspace" in r2.text
