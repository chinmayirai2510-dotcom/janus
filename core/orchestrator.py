"""Call orchestrator connecting VoiceTransport <-> FaceSession <-> LLM <-> ConfirmationGate."""

from __future__ import annotations

import secrets
import time
from typing import Any

from core.auth import AuthService
from core.config import Settings
from core.confirmation import ConfirmationGate
from core.llm import LLMProvider
from core.rate_limit import RateLimiter
from core.safety import EMERGENCY_RESPONSE, detect_prompt_injection, is_emergency, to_spoken_text
from db.database import JanusDB
from faces.base import FaceSession, FaceType
from faces.demo import build_demo_session
from faces.owner import build_owner_session
from faces.stranger import build_stranger_session
from tools.base import ToolContext
from voice.base import VoiceTransport


class CallOrchestrator:
    """Runs a single real-time voice turn pipeline for one call session."""

    def __init__(
        self,
        *,
        settings: Settings,
        owner_db: JanusDB,
        demo_db: JanusDB,
        auth_service: AuthService,
        llm: LLMProvider,
        call_sid: str,
        caller_number: str,
        initial_face: FaceType = "stranger",
        workspace_id: str = "",
    ) -> None:
        self.settings = settings
        self.owner_db = owner_db
        self.demo_db = demo_db
        self.auth_service = auth_service
        self.llm = llm
        self.call_sid = call_sid
        self.caller_number = caller_number or "unknown"
        self.workspace_id = workspace_id
        self.workspace_db: JanusDB | None = None
        self.workspace_owner_name = settings.owner_name
        self.workspace_owner_email = settings.owner_email
        self.workspace_timezone = settings.timezone
        self.started_at = time.time()
        self.confirmation_gate = ConfirmationGate()
        self.dtmf_buffer: str = ""
        self.last_tool_calls: list[dict[str, Any]] = []
        self._google_services: dict[str, Any] | None = None
        self._google_error: str = ""
        if workspace_id:
            self._load_workspace(workspace_id)
        elif self.settings.use_real_google:
            try:
                from tools.google_adapters import build_google_services

                self._google_services = build_google_services(
                    credentials_path=self.settings.google_credentials_path,
                    token_path=self.settings.google_token_path,
                )
            except Exception as exc:
                import logging

                self._google_error = str(exc)[:180]
                logging.getLogger("janus.orchestrator").warning("Real Google init failed: %s", exc)
        self.session: FaceSession = self._create_face_session(initial_face)
        self.active_db.start_call(self.call_sid, self.caller_number, initial_face, int(self.started_at))

    def _load_workspace(self, workspace_id: str) -> None:
        """Load an isolated per-user workspace DB and decrypted Google OAuth services."""
        from pathlib import Path
        from core.crypto import decrypt_secret

        ws = self.owner_db.get_workspace(workspace_id)
        if not ws:
            return
        self.workspace_id = workspace_id
        self.workspace_owner_name = ws["owner_name"]
        self.workspace_owner_email = ws.get("owner_email", "")
        self.workspace_timezone = ws.get("timezone", "UTC")
        ws_path = Path(self.settings.db_path).parent / "workspaces" / f"{workspace_id}.db"
        self.workspace_db = JanusDB(ws_path)
        self._google_services = None
        enc_tok = ws.get("google_token_encrypted", "")
        if enc_tok:
            try:
                from tools.google_adapters import build_google_services_from_token_json

                tok_json = decrypt_secret(enc_tok, self.settings.token_signing_secret)
                self._google_services = build_google_services_from_token_json(tok_json)
            except Exception as exc:
                import logging

                logging.getLogger("janus.orchestrator").warning("Workspace %s Google init failed: %s", workspace_id, exc)

    @property
    def active_db(self) -> JanusDB:
        if self.session.face == "demo":
            return self.demo_db
        if self.workspace_db is not None:
            return self.workspace_db
        return self.owner_db

    def _create_face_session(self, face: FaceType) -> FaceSession:
        target_db = self.demo_db if face == "demo" else (self.workspace_db or self.owner_db)
        rate_limiter = RateLimiter(
            db=target_db,
            max_call_seconds=self.settings.max_call_seconds,
            max_tokens_per_call=self.settings.max_tokens_per_call,
            max_bookings_per_caller_per_day=self.settings.max_bookings_per_caller_per_day,
            blocked_numbers=self.settings.blocked_number_set,
        )
        # NEVER give real Google services to DEMO or STRANGER sessions!
        owner_google = self._google_services if face == "owner" else None
        ctx = ToolContext(
            call_sid=self.call_sid,
            caller_number=self.caller_number,
            owner_name=self.workspace_owner_name if self.workspace_id else self.settings.owner_name,
            owner_email=self.workspace_owner_email if self.workspace_id else self.settings.owner_email,
            db=target_db,
            rate_limiter=rate_limiter,
            confirmation_gate=self.confirmation_gate if face in ("owner", "demo") else None,
            extra={"google_services": owner_google, "timezone": self.workspace_timezone if self.workspace_id else self.settings.timezone},
        )
        if face == "owner":
            return build_owner_session(
                ctx=ctx,
                face="owner",
                voice_provider=self.settings.owner_tts_provider,
                voice_name=self.settings.owner_voice,
            )
        if face == "demo":
            return build_demo_session(
                ctx=ctx,
                voice_provider=self.settings.owner_tts_provider,
                voice_name=self.settings.owner_voice,
            )
        return build_stranger_session(
            ctx=ctx,
            voice_provider=self.settings.stranger_tts_provider,
            voice_name=self.settings.stranger_voice,
        )

    def handle_dtmf(self, digit: str) -> dict[str, Any]:
        """Buffer DTMF digits. Pressing '#' submits the passcode to the server-side AuthService."""
        if digit == "*":
            self.dtmf_buffer = ""
            return {"status": "cleared", "face": self.session.face, "speak": "Passcode entry cleared."}
        if digit != "#":
            if len(self.dtmf_buffer) < 12:
                self.dtmf_buffer += digit
            return {"status": "buffering", "face": self.session.face, "digits_len": len(self.dtmf_buffer)}

        code = self.dtmf_buffer
        self.dtmf_buffer = ""
        face, reason, ws_id = self.auth_service.verify_digit_passcode_with_workspace(
            call_sid=self.call_sid,
            caller_number=self.caller_number,
            digits=code,
        )
        if face in ("owner", "demo"):
            self.confirmation_gate.clear()
            if ws_id:
                self._load_workspace(ws_id)
            else:
                self.workspace_id = ""
                self.workspace_db = None
            self.session = self._create_face_session(face)
            self.active_db.start_call(self.call_sid, self.caller_number, face, int(self.started_at))
            return {
                "status": "switched",
                "face": face,
                "reason": reason,
                "workspace_id": ws_id,
                "speak": self.session.greeting,
                "tools": self.session.tools.list_names(),
                "voice": self.session.voice_name,
            }
        if reason == "locked_out":
            return {
                "status": "denied",
                "face": self.session.face,
                "reason": reason,
                "speak": "Too many failed attempts. Please try again later.",
            }
        return {
            "status": "denied",
            "face": self.session.face,
            "reason": reason,
            "speak": "That passcode didn't match. How can I help you as a guest?",
        }

    def handle_interrupt(self, utterance_until_interrupt: str) -> bool:
        """Trim assistant conversation history to what was actually spoken."""
        return self.session.trim_last_assistant_to(utterance_until_interrupt)

    async def _execute_confirmed_action(self, action) -> dict[str, Any]:
        """Server-side execution AFTER explicit caller confirmation."""
        db = self.active_db
        gsvcs = self._google_services if self.session.face == "owner" else None
        needs_real_google = (
            self.session.face == "owner"
            and not self.workspace_id
            and self.settings.use_real_google
        )
        if needs_real_google and gsvcs is None and action.tool_name in ("send_email", "create_event", "move_event", "delete_event"):
            return {
                "ok": False,
                "status": "google_not_connected",
                "error": self._google_error or "missing_google_token",
                "speak": "My real Google connection is not active right now, so I did not make that change. Please check your Google token setting on the server.",
            }

        if action.tool_name == "send_email":
            if gsvcs is not None:
                from tools.google_adapters import google_send_email

                sent = google_send_email(
                    gsvcs,
                    recipient=action.args["recipient"],
                    subject=action.args["subject"],
                    body=action.args["body"],
                )
                db.save_email(
                    email_id=sent["id"] or f"sent-{secrets.token_hex(4)}",
                    sender=self.settings.owner_email,
                    recipient=action.args["recipient"],
                    subject=action.args["subject"],
                    body=action.args["body"],
                    is_draft=False,
                    is_sent=True,
                )
                return {"ok": True, "status": "sent", "email": sent, "speak": f"Sent your email to {action.args['recipient']} via Gmail."}
            saved = db.save_email(
                email_id=f"sent-{secrets.token_hex(4)}",
                sender=self.settings.owner_email,
                recipient=action.args["recipient"],
                subject=action.args["subject"],
                body=action.args["body"],
                is_draft=False,
                is_sent=True,
            )
            return {"ok": True, "status": "sent", "email": saved, "speak": f"Sent your email to {action.args['recipient']}."}
        if action.tool_name == "create_event":
            if gsvcs is not None:
                from tools.google_adapters import google_create_event

                ev = google_create_event(
                    gsvcs,
                    title=action.args["title"],
                    start_iso=action.args["start_iso"],
                    end_iso=action.args["end_iso"],
                    attendees=action.args.get("attendees", ""),
                    notes=action.args.get("notes", ""),
                    timezone_name=self.settings.timezone,
                )
                return {"ok": True, "status": "created", "event": ev, "speak": f"Done, I added {action.args['title']} to your Google Calendar."}
            ev = db.create_event(event_id=f"evt-{secrets.token_hex(4)}", **action.args)
            return {"ok": True, "status": "created", "event": ev, "speak": f"Done, I created {action.args['title']} on your calendar."}
        if action.tool_name == "move_event":
            if gsvcs is not None:
                from tools.google_adapters import google_move_event

                ev = google_move_event(
                    gsvcs,
                    event_id=action.args["event_id"],
                    new_start_iso=action.args["new_start_iso"],
                    new_end_iso=action.args["new_end_iso"],
                    timezone_name=self.settings.timezone,
                )
                return {"ok": True, "status": "moved", "event": ev, "speak": "Done, I moved that event in your Google Calendar."}
            ev = db.move_event(action.args["event_id"], action.args["new_start_iso"], action.args["new_end_iso"])
            if not ev:
                return {"ok": False, "status": "not_found", "speak": "I couldn't find that event anymore."}
            return {"ok": True, "status": "moved", "event": ev, "speak": "Done, I moved that event."}
        if action.tool_name == "delete_event":
            if gsvcs is not None:
                from tools.google_adapters import google_delete_event

                google_delete_event(gsvcs, event_id=action.args["event_id"])
                return {"ok": True, "status": "deleted", "speak": "Done, I deleted that event from Google Calendar."}
            deleted = db.delete_event(action.args["event_id"])
            return {"ok": deleted, "status": "deleted" if deleted else "not_found", "speak": "Done, I deleted that event." if deleted else "I couldn't find that event."}
        if action.tool_name == "confirm_booking":
            b = db.update_booking_status(int(action.args["booking_id"]), "confirmed")
            return {"ok": bool(b), "status": "confirmed" if b else "not_found", "speak": f"Confirmed booking {action.args['booking_id']}." if b else "I couldn't find that booking."}
        if action.tool_name == "cancel_booking":
            b = db.update_booking_status(int(action.args["booking_id"]), "cancelled")
            return {"ok": bool(b), "status": "cancelled" if b else "not_found", "speak": f"Cancelled booking {action.args['booking_id']}." if b else "I couldn't find that booking."}
        return {"ok": False, "status": "unknown_action", "speak": "I couldn't complete that action."}

    async def handle_user_utterance(
        self,
        utterance: str,
        *,
        transport: VoiceTransport | None = None,
    ) -> dict[str, Any]:
        """Process one caller utterance end-to-end and return reply + telemetry."""
        t0 = time.perf_counter()
        self.last_tool_calls = []
        text = (utterance or "").strip()
        if not text:
            return {"reply": "", "tools_called": [], "latency_ms": 0, "face": self.session.face}

        # 1. Abuse checks: blocked number, max call length, token budget
        rl = self.session.ctx.rate_limiter
        if rl.is_blocked(self.caller_number):
            reply = "This number is blocked. Goodbye."
            return {"reply": reply, "tools_called": [], "latency_ms": 0, "face": self.session.face, "end_call": True}
        if rl.is_call_expired(self.started_at):
            reply = "We've reached the maximum call length for this session. Please call back if you need anything else."
            return {"reply": reply, "tools_called": [], "latency_ms": 0, "face": self.session.face, "end_call": True}
        if not rl.can_spend_tokens(self.session.tokens_used):
            reply = "We've hit the session limit. Let me leave this call here and feel free to call back."
            return {"reply": reply, "tools_called": [], "latency_ms": 0, "face": self.session.face, "end_call": True}

        # 2. Emergency services safety redirect
        if is_emergency(text):
            self.session.append_user(text)
            self.session.append_assistant(EMERGENCY_RESPONSE)
            return {
                "reply": EMERGENCY_RESPONSE,
                "tools_called": [{"name": "safety.emergency_redirect", "ok": True}],
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                "face": self.session.face,
            }

        # 3. Server-side confirmation gate check (before LLM!)
        if self.session.face in ("owner", "demo") and self.confirmation_gate.pending is not None:
            action, status = self.confirmation_gate.consume_if_confirmed(text)
            if status == "confirmed" and action is not None:
                res = await self._execute_confirmed_action(action)
                reply = to_spoken_text(res["speak"])
                self.session.append_user(text)
                self.session.append_assistant(reply)
                self.last_tool_calls.append({"name": f"confirm:{action.tool_name}", "args": action.args, "ok": res.get("ok", False)})
                return {
                    "reply": reply,
                    "tools_called": self.last_tool_calls,
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                    "face": self.session.face,
                    "provider": "confirmation_gate",
                }
            if status == "cancelled":
                reply = "Okay, cancelled — I won't do that."
                self.session.append_user(text)
                self.session.append_assistant(reply)
                return {
                    "reply": reply,
                    "tools_called": [{"name": "confirm:cancelled", "ok": True}],
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                    "face": self.session.face,
                    "provider": "confirmation_gate",
                }
            if status == "expired":
                reply = "That confirmation expired. Let me know if you still want me to do it."
                self.session.append_user(text)
                self.session.append_assistant(reply)
                return {
                    "reply": reply,
                    "tools_called": [{"name": "confirm:expired", "ok": True}],
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                    "face": self.session.face,
                    "provider": "confirmation_gate",
                }

        # 4. Prompt-injection defense flag for STRANGER face
        flagged_injection = self.session.face == "stranger" and detect_prompt_injection(text)
        self.session.ctx.latest_user_utterance = text
        self.session.append_user(text)

        # 5. LLM turn (with graceful fallback on error)
        import logging
        log = logging.getLogger("janus.orchestrator")
        try:
            llm_resp = await self.llm.generate(
                system_prompt=self.session.system_prompt,
                messages=self.session.history,
                tools=self.session.tools.schemas(),
            )
            self.session.tokens_used += llm_resp.tokens_used
        except Exception as exc:
            log.exception("LLM pass 1 failed: %s", exc)
            fallback = "I'm having trouble with that right now. Can I take a message instead?"
            self.session.append_assistant(fallback)
            return {
                "reply": fallback,
                "tools_called": [{"name": "llm_error_fallback", "ok": False, "error": str(exc)[:140]}],
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                "face": self.session.face,
                "provider": "fallback",
            }

        # 6. Execute any requested tools strictly through the face's isolated ToolRegistry
        tool_results: list[dict[str, Any]] = []
        if llm_resp.tool_calls:
            for tc in llm_resp.tool_calls:
                spec = self.session.tools.get(tc.name)
                if spec and spec.filler_phrase and transport is not None:
                    await transport.send_text(spec.filler_phrase + " ", last=False)
                result = await self.session.tools.execute(tc.name, tc.args)
                tool_results.append({"name": tc.name, "args": tc.args, "result": result})
                self.last_tool_calls.append(
                    {"name": tc.name, "args": tc.args, "ok": bool(result.get("ok", False)), "status": result.get("status", "")}
                )
            try:
                followup = await self.llm.generate(
                    system_prompt=self.session.system_prompt,
                    messages=self.session.history,
                    tools=self.session.tools.schemas(),
                    tool_results=tool_results,
                    raw_model_content=llm_resp.raw_model_content,
                )
                self.session.tokens_used += followup.tokens_used
                reply = to_spoken_text(followup.text)
                provider_used = followup.provider
            except Exception as exc:
                log.exception("LLM pass 2 failed: %s", exc)
                reply = "I ran into a hiccup finishing that. Would you like me to try again or take a message?"
                provider_used = "fallback"
        else:
            reply = to_spoken_text(llm_resp.text)
            provider_used = llm_resp.provider

        if flagged_injection and not self.last_tool_calls:
            self.last_tool_calls.append({"name": "safety.injection_blocked", "ok": True})

        if not reply:
            reply = "Got it. How else can I help?"
        self.session.append_assistant(reply)
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        return {
            "reply": reply,
            "tools_called": self.last_tool_calls,
            "latency_ms": latency_ms,
            "face": self.session.face,
            "provider": provider_used,
            "pending_confirmation": self.confirmation_gate.pending.summary if self.confirmation_gate.pending else None,
        }

    def close(self, summary: str = "") -> None:
        self.active_db.end_call(
            self.call_sid,
            summary=summary,
            transcript=self.session.history,
            tokens_used=self.session.tokens_used,
        )
