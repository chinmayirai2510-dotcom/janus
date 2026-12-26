"""Passcode hashing (scrypt), lockout tracking, signed face tokens, and Twilio signature checks."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlencode

FaceLiteral = Literal["stranger", "owner", "demo"]

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32


def hash_passcode(passcode: str) -> str:
    """Hash a passcode using stdlib scrypt with a random 16-byte salt."""
    if not passcode:
        raise ValueError("Passcode must not be empty")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        passcode.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    salt_b64 = base64.urlsafe_b64encode(salt).decode("ascii")
    digest_b64 = base64.urlsafe_b64encode(digest).decode("ascii")
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt_b64}${digest_b64}"


def verify_passcode(passcode: str, stored_hash: str) -> bool:
    """Constant-time verification of a passcode against a stored scrypt hash."""
    if not passcode or not stored_hash:
        return False
    try:
        scheme, n_s, r_s, p_s, salt_b64, digest_b64 = stored_hash.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.urlsafe_b64decode(salt_b64.encode("ascii"))
        expected = base64.urlsafe_b64decode(digest_b64.encode("ascii"))
        actual = hashlib.scrypt(
            passcode.encode("utf-8"),
            salt=salt,
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode((text + padding).encode("ascii"))


@dataclass(frozen=True)
class FaceTokenPayload:
    call_sid: str
    face: FaceLiteral
    exp: int
    caller_number: str = ""
    workspace_id: str = ""


def sign_face_token(
    *,
    secret: str,
    call_sid: str,
    face: FaceLiteral,
    ttl_seconds: int = 120,
    caller_number: str = "",
    workspace_id: str = "",
    now: int | None = None,
) -> str:
    """Create a short-lived HMAC-SHA256 signed token binding face to callSid and expiry."""
    if face not in ("stranger", "owner", "demo"):
        raise ValueError(f"Invalid face: {face}")
    issued_at = int(time.time()) if now is None else int(now)
    payload = {
        "call_sid": call_sid,
        "face": face,
        "exp": issued_at + ttl_seconds,
        "caller_number": caller_number,
        "workspace_id": workspace_id,
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = _b64url_encode(payload_bytes)
    sig = hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest()
    return f"{payload_b64}.{_b64url_encode(sig)}"


def verify_face_token(
    *,
    secret: str,
    token: str,
    expected_call_sid: str | None = None,
    now: int | None = None,
) -> FaceTokenPayload:
    """Verify HMAC signature, expiry, and optionally callSid binding. Raises ValueError if invalid."""
    if not token or "." not in token:
        raise ValueError("Malformed face token")
    parts = token.split(".")
    if len(parts) != 2:
        raise ValueError("Malformed face token")
    payload_b64, sig_b64 = parts
    expected_sig = hmac.new(
        secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256
    ).digest()
    if not hmac.compare_digest(_b64url_encode(expected_sig), sig_b64):
        raise ValueError("Invalid face token signature")
    try:
        data = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise ValueError("Invalid face token payload") from exc

    face = data.get("face")
    call_sid = data.get("call_sid")
    exp = data.get("exp")
    caller_number = str(data.get("caller_number", ""))
    workspace_id = str(data.get("workspace_id", ""))

    if face not in ("stranger", "owner", "demo"):
        raise ValueError("Invalid face in token")
    if not isinstance(call_sid, str) or not call_sid:
        raise ValueError("Missing call_sid in token")
    if not isinstance(exp, int):
        raise ValueError("Missing exp in token")

    current = int(time.time()) if now is None else int(now)
    if current > exp:
        raise ValueError("Face token expired")
    if expected_call_sid is not None and call_sid != expected_call_sid:
        raise ValueError("Face token call_sid mismatch")

    return FaceTokenPayload(
        call_sid=call_sid,
        face=face,
        exp=exp,
        caller_number=caller_number,
        workspace_id=workspace_id,
    )


def compute_twilio_signature(auth_token: str, url: str, params: dict[str, str] | None = None) -> str:
    """Compute Twilio X-Twilio-Signature (HMAC-SHA1 base64)."""
    data = url
    if params:
        for key in sorted(params.keys()):
            data += key + str(params[key])
    digest = hmac.new(auth_token.encode("utf-8"), data.encode("utf-8"), hashlib.sha1).digest()
    return base64.b64encode(digest).decode("ascii")


def validate_twilio_signature(
    *,
    auth_token: str,
    signature_header: str | None,
    url: str,
    params: dict[str, str] | None = None,
) -> bool:
    """Validate Twilio X-Twilio-Signature header using constant-time comparison."""
    if not auth_token or not signature_header:
        return False
    expected = compute_twilio_signature(auth_token, url, params)
    return hmac.compare_digest(expected, signature_header.strip())


def format_query_for_sig(url: str, params: dict[str, str]) -> str:
    return f"{url}?{urlencode(sorted(params.items()))}" if params else url


class AuthService:
    """Server-side passcode verification with per-call attempts and per-number lockout."""

    def __init__(
        self,
        *,
        db,
        owner_passcode_hash: str = "",
        demo_passcode_hash: str = "",
        dev_owner_passcode: str = "",
        dev_demo_passcode: str = "",
        env: str = "development",
        max_attempts: int = 3,
        lockout_seconds: int = 900,
    ) -> None:
        self.db = db
        self.max_attempts = max_attempts
        self.lockout_seconds = lockout_seconds
        self._owner_hash = owner_passcode_hash
        self._demo_hash = demo_passcode_hash

        # In development only, derive hashes from dev plaintext overrides if no hash is configured.
        if env == "development":
            if not self._owner_hash and dev_owner_passcode:
                self._owner_hash = hash_passcode(dev_owner_passcode)
            if not self._demo_hash and dev_demo_passcode:
                self._demo_hash = hash_passcode(dev_demo_passcode)

    def is_locked_out(self, caller_number: str, now: int | None = None) -> bool:
        if not caller_number:
            return False
        current = int(time.time()) if now is None else int(now)
        window_start = current - self.lockout_seconds
        failures = self.db.count_recent_auth_failures(caller_number, since_ts=window_start)
        return failures >= self.max_attempts

    def verify_digit_passcode_with_workspace(
        self,
        *,
        call_sid: str,
        caller_number: str,
        digits: str,
        now: int | None = None,
    ) -> tuple[FaceLiteral, str, str]:
        """Verify DTMF passcode against owner, demo, and user-created workspaces.

        Returns (face, reason, workspace_id). NEVER logs or returns the passcode itself.
        """
        current = int(time.time()) if now is None else int(now)
        if not digits:
            return "stranger", "empty", ""

        if self.is_locked_out(caller_number, now=current):
            self.db.record_auth_attempt(
                call_sid=call_sid,
                caller_number=caller_number or "unknown",
                success=False,
                matched_face="locked_out",
                ts=current,
            )
            return "stranger", "locked_out", ""

        call_failures = self.db.count_call_auth_failures(call_sid)
        if call_failures >= self.max_attempts:
            return "stranger", "max_call_attempts", ""

        if self._owner_hash and verify_passcode(digits, self._owner_hash):
            self.db.record_auth_attempt(
                call_sid=call_sid,
                caller_number=caller_number or "unknown",
                success=True,
                matched_face="owner",
                ts=current,
            )
            return "owner", "owner_ok", ""

        if self._demo_hash and verify_passcode(digits, self._demo_hash):
            self.db.record_auth_attempt(
                call_sid=call_sid,
                caller_number=caller_number or "unknown",
                success=True,
                matched_face="demo",
                ts=current,
            )
            return "demo", "demo_ok", ""

        # Check multi-tenant user-created workspaces
        for ws in self.db.list_workspaces(include_secrets=True):
            if verify_passcode(digits, ws.get("passcode_hash", "")):
                self.db.record_auth_attempt(
                    call_sid=call_sid,
                    caller_number=caller_number or "unknown",
                    success=True,
                    matched_face="owner",
                    ts=current,
                )
                return "owner", "workspace_ok", str(ws["id"])

        self.db.record_auth_attempt(
            call_sid=call_sid,
            caller_number=caller_number or "unknown",
            success=False,
            matched_face="none",
            ts=current,
        )
        return "stranger", "invalid", ""

    def verify_digit_passcode(
        self,
        *,
        call_sid: str,
        caller_number: str,
        digits: str,
        now: int | None = None,
    ) -> tuple[FaceLiteral, str]:
        """Backwards-compatible wrapper returning (face, reason)."""
        face, reason, _ = self.verify_digit_passcode_with_workspace(
            call_sid=call_sid,
            caller_number=caller_number,
            digits=digits,
            now=now,
        )
        return face, reason
