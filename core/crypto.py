"""Symmetric encryption helpers for storing per-user OAuth tokens at rest."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

from cryptography.fernet import Fernet


def _fernet_from_secret(secret: str) -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode("utf-8")).digest())
    return Fernet(key)


def encrypt_secret(plaintext: str, secret: str) -> str:
    if not plaintext:
        return ""
    return _fernet_from_secret(secret).encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(ciphertext: str, secret: str) -> str:
    if not ciphertext:
        return ""
    return _fernet_from_secret(secret).decrypt(ciphertext.encode("ascii")).decode("utf-8")


def sign_oauth_state(*, secret: str, workspace_id: str, ttl_seconds: int = 600) -> str:
    payload = {"workspace_id": workspace_id, "exp": int(time.time()) + ttl_seconds}
    raw = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).rstrip(b"=").decode("ascii")
    sig = base64.urlsafe_b64encode(
        hmac.new(secret.encode("utf-8"), raw.encode("ascii"), hashlib.sha256).digest()
    ).rstrip(b"=").decode("ascii")
    return f"{raw}.{sig}"


def verify_oauth_state(*, secret: str, state: str) -> str:
    """Verify HMAC signature and expiry; returns workspace_id or raises ValueError."""
    if not state or "." not in state:
        raise ValueError("Invalid OAuth state")
    raw, sig = state.split(".", 1)
    expected = base64.urlsafe_b64encode(
        hmac.new(secret.encode("utf-8"), raw.encode("ascii"), hashlib.sha256).digest()
    ).rstrip(b"=").decode("ascii")
    if not hmac.compare_digest(expected, sig):
        raise ValueError("Invalid OAuth state signature")
    pad = "=" * (-len(raw) % 4)
    data = json.loads(base64.urlsafe_b64decode((raw + pad).encode("ascii")).decode("utf-8"))
    if int(time.time()) > int(data.get("exp", 0)):
        raise ValueError("OAuth state expired")
    ws_id = str(data.get("workspace_id", ""))
    if not ws_id:
        raise ValueError("Missing workspace_id in OAuth state")
    return ws_id
