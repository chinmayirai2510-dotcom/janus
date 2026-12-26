"""Tests for multi-tenant workspaces, Fernet token encryption, and isolated routing."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from core.auth import AuthService, hash_passcode, sign_face_token, verify_face_token
from core.config import Settings
from core.crypto import decrypt_secret, encrypt_secret, sign_oauth_state, verify_oauth_state
from core.llm import MockLLMProvider
from core.orchestrator import CallOrchestrator
from db.database import JanusDB


def test_fernet_crypto_and_oauth_state():
    secret = "test-master-secret-for-fernet"
    raw = '{"refresh_token":"1//fake-token"}'
    enc = encrypt_secret(raw, secret)
    assert enc != raw
    assert "fake-token" not in enc
    assert decrypt_secret(enc, secret) == raw

    state = sign_oauth_state(secret=secret, workspace_id="ws-abc123", ttl_seconds=60)
    assert verify_oauth_state(secret=secret, state=state) == "ws-abc123"
    with pytest.raises(ValueError):
        verify_oauth_state(secret="wrong-secret", state=state)


def test_workspace_auth_and_isolation(tmp_path):
    owner_db = JanusDB(tmp_path / "owner.db")
    owner_db.seed_synthetic_data(workspace_label="dev")
    demo_db = JanusDB(tmp_path / "demo.db")
    demo_db.seed_synthetic_data(workspace_label="demo")

    ws = owner_db.create_workspace(
        workspace_id="ws-sam01",
        owner_name="Sam",
        owner_email="sam@example.com",
        timezone_name="America/New_York",
        passcode_hash=hash_passcode("7788"),
    )
    assert ws["google_connected"] is False

    # Passcode hash must never appear in public list
    pub_list = owner_db.list_workspaces(include_secrets=False)
    assert len(pub_list) == 1
    assert "passcode_hash" not in pub_list[0]
    assert "google_token_encrypted" not in pub_list[0]

    auth = AuthService(db=owner_db, dev_owner_passcode="1234", dev_demo_passcode="9999", env="development")
    face, reason, ws_id = auth.verify_digit_passcode_with_workspace(
        call_sid="CA-ws", caller_number="+15551234567", digits="7788"
    )
    assert face == "owner"
    assert reason == "workspace_ok"
    assert ws_id == "ws-sam01"

    # Signed face token preserves workspace_id
    tok = sign_face_token(secret="sec", call_sid="CA-ws", face="owner", workspace_id="ws-sam01")
    payload = verify_face_token(secret="sec", token=tok, expected_call_sid="CA-ws")
    assert payload.workspace_id == "ws-sam01"

    # Orchestrator isolates Sam's DB from primary owner's DB
    s = Settings(db_path=str(tmp_path / "owner.db"), demo_db_path=str(tmp_path / "demo.db"), use_real_google=False)
    orch = CallOrchestrator(
        settings=s,
        owner_db=owner_db,
        demo_db=demo_db,
        auth_service=auth,
        llm=MockLLMProvider(),
        call_sid="CA-ws-2",
        caller_number="+15551234567",
        initial_face="owner",
        workspace_id="ws-sam01",
    )
    assert orch.session.ctx.owner_name == "Sam"
    assert orch.active_db.list_emails() == []  # Does NOT see primary owner's emails!
    orch.close()
    owner_db.close()
    demo_db.close()


def test_workspace_api_validation_and_creation():
    client = TestClient(app)
    bad = client.post("/api/workspaces", json={"owner_name": "Test", "passcode": "abc"})
    assert bad.status_code == 400

    good = client.post(
        "/api/workspaces",
        json={"owner_name": "Maya Test", "owner_email": "maya@test.local", "timezone": "UTC", "passcode": "6543"},
    )
    assert good.status_code == 200
    data = good.json()
    assert data["ok"] is True
    assert data["workspace"]["owner_name"] == "Maya Test"
    assert "/auth/google/start?workspace_id=" in data["connect_google_url"]

    listed = client.get("/api/workspaces").json()["workspaces"]
    assert any(w["id"] == data["workspace"]["id"] for w in listed)
    for w in listed:
        assert "passcode_hash" not in w
        assert "google_token_encrypted" not in w
