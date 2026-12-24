"""Auth tests: scrypt hashing, per-number lockout, signed face tokens, Twilio signatures."""

import pytest

from core.auth import (
    AuthService,
    compute_twilio_signature,
    hash_passcode,
    sign_face_token,
    validate_twilio_signature,
    verify_face_token,
    verify_passcode,
)
from db.database import JanusDB


def test_scrypt_hash_and_verify():
    hashed = hash_passcode("4829")
    assert hashed.startswith("scrypt$")
    assert "4829" not in hashed
    assert verify_passcode("4829", hashed) is True
    assert verify_passcode("0000", hashed) is False
    assert verify_passcode("", hashed) is False


def test_auth_lockout_after_three_failures(tmp_path):
    db = JanusDB(tmp_path / "auth.db")
    auth = AuthService(
        db=db,
        owner_passcode_hash=hash_passcode("1357"),
        demo_passcode_hash=hash_passcode("2468"),
        env="production",
        max_attempts=3,
        lockout_seconds=900,
    )
    caller = "+15559990001"
    for i in range(3):
        face, reason = auth.verify_digit_passcode(call_sid=f"CA-{i}", caller_number=caller, digits="0000", now=1000)
        assert face == "stranger"
        assert reason == "invalid"

    # 4th attempt is locked out even with the CORRECT passcode!
    face, reason = auth.verify_digit_passcode(call_sid="CA-4", caller_number=caller, digits="1357", now=1100)
    assert face == "stranger"
    assert reason == "locked_out"

    # After lockout window expires, correct passcode succeeds.
    face, reason = auth.verify_digit_passcode(call_sid="CA-5", caller_number=caller, digits="1357", now=2000)
    assert face == "owner"
    assert reason == "owner_ok"

    # Demo passcode matches demo face.
    face, reason = auth.verify_digit_passcode(call_sid="CA-6", caller_number="+15559990002", digits="2468", now=2000)
    assert face == "demo"
    assert reason == "demo_ok"
    db.close()


def test_signed_face_token_validation():
    secret = "super-secret-test-key"
    tok = sign_face_token(secret=secret, call_sid="CA123", face="owner", ttl_seconds=60, now=1000)

    payload = verify_face_token(secret=secret, token=tok, expected_call_sid="CA123", now=1030)
    assert payload.face == "owner"
    assert payload.call_sid == "CA123"

    with pytest.raises(ValueError, match="expired"):
        verify_face_token(secret=secret, token=tok, expected_call_sid="CA123", now=1061)

    with pytest.raises(ValueError, match="call_sid"):
        verify_face_token(secret=secret, token=tok, expected_call_sid="CA999", now=1030)

    with pytest.raises(ValueError, match="signature"):
        verify_face_token(secret="wrong-secret", token=tok, expected_call_sid="CA123", now=1030)

    # Tamper payload
    parts = tok.split(".")
    tampered = parts[0] + "A." + parts[1]
    with pytest.raises(ValueError):
        verify_face_token(secret=secret, token=tampered, now=1030)


def test_twilio_signature_validation():
    url = "https://example.com/twilio/voice"
    params = {"CallSid": "CA123", "From": "+15550001111"}
    token = "my-twilio-auth-token"
    sig = compute_twilio_signature(token, url, params)
    assert validate_twilio_signature(auth_token=token, signature_header=sig, url=url, params=params) is True
    assert validate_twilio_signature(auth_token=token, signature_header="bad-sig", url=url, params=params) is False
    assert validate_twilio_signature(auth_token=token, signature_header=sig, url=url, params={"CallSid": "OTHER"}) is False
