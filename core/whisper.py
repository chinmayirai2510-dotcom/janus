"""Live SMS Whisper Bridge: lets Janus quietly text the owner during a stranger call."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

log = logging.getLogger("janus.whisper")


@dataclass
class WhisperRequest:
    request_id: str
    call_sid: str
    caller_name: str
    reason: str
    created_at: float = field(default_factory=time.time)
    owner_reply: str = ""
    status: str = "pending"  # pending | replied | sent_error


class WhisperBridge:
    """In-memory + Twilio REST SMS bridge for human-in-the-loop stranger approval."""

    def __init__(self) -> None:
        self._requests: dict[str, WhisperRequest] = {}
        self._latest_pending_id: str | None = None

    def send_whisper(
        self,
        *,
        call_sid: str,
        caller_name: str,
        reason: str,
        twilio_account_sid: str = "",
        twilio_auth_token: str = "",
        twilio_from_number: str = "",
        owner_phone: str = "",
    ) -> dict[str, Any]:
        import secrets

        req_id = secrets.token_hex(3).upper()
        req = WhisperRequest(
            request_id=req_id,
            call_sid=call_sid,
            caller_name=caller_name.strip() or "Unknown caller",
            reason=reason.strip() or "Wants to speak or book time",
        )
        self._requests[req_id] = req
        self._latest_pending_id = req_id

        body = (
            f"JANUS Whisper [{req_id}]: {req.caller_name} is on the line — "
            f"{req.reason}. Reply with instructions (e.g. 'Offer Thursday 3 PM' or 'Take a message')."
        )

        # Send real SMS only when all Twilio + owner phone credentials are configured
        if twilio_account_sid and twilio_auth_token and twilio_from_number and owner_phone:
            try:
                r = httpx.post(
                    f"https://api.twilio.com/2010-04-01/Accounts/{twilio_account_sid}/Messages.json",
                    auth=(twilio_account_sid, twilio_auth_token),
                    data={"From": twilio_from_number, "To": owner_phone, "Body": body},
                    timeout=8.0,
                )
                if r.status_code in (200, 201):
                    return {"ok": True, "status": "sms_sent", "request_id": req_id, "message": body}
                log.warning("Whisper SMS failed (%s): %s", r.status_code, r.text[:160])
                req.status = "sent_error"
                return {"ok": False, "status": "sms_failed", "request_id": req_id, "message": "Couldn't reach the owner right now."}
            except Exception as exc:
                log.warning("Whisper SMS exception: %s", exc)
                req.status = "sent_error"
                return {"ok": False, "status": "sms_failed", "request_id": req_id, "message": "Couldn't reach the owner right now."}

        # Dev/simulator mode: keep queued locally so dashboard and tests can simulate owner reply
        return {"ok": True, "status": "queued_local", "request_id": req_id, "message": body}

    def record_owner_reply(self, reply_text: str, request_id: str | None = None) -> dict[str, Any]:
        target_id = (request_id or self._latest_pending_id or "").strip().upper()
        req = self._requests.get(target_id)
        if req is None:
            return {"ok": False, "error": "no_pending_whisper"}
        req.owner_reply = reply_text.strip()
        req.status = "replied"
        return {"ok": True, "request_id": target_id, "owner_reply": req.owner_reply, "call_sid": req.call_sid}

    def get_latest_for_call(self, call_sid: str) -> dict[str, Any] | None:
        for req in reversed(list(self._requests.values())):
            if req.call_sid == call_sid:
                return {
                    "request_id": req.request_id,
                    "caller_name": req.caller_name,
                    "reason": req.reason,
                    "status": req.status,
                    "owner_reply": req.owner_reply,
                }
        return None

    def list_recent(self, limit: int = 10) -> list[dict[str, Any]]:
        items = list(self._requests.values())[-limit:]
        return [
            {
                "request_id": r.request_id,
                "call_sid": r.call_sid,
                "caller_name": r.caller_name,
                "reason": r.reason,
                "status": r.status,
                "owner_reply": r.owner_reply,
                "created_at": int(r.created_at),
            }
            for r in reversed(items)
        ]


whisper_bridge = WhisperBridge()
