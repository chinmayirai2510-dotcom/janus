"""FastAPI application hosting /sim, /ws/sim, /ws (Twilio ConversationRelay), and /health."""

from __future__ import annotations

import secrets
from pathlib import Path

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response

from core.auth import AuthService, sign_face_token, validate_twilio_signature, verify_face_token
from core.config import get_settings
from core.llm import build_llm_provider
from core.orchestrator import CallOrchestrator
from db.database import JanusDB
from voice.simulator import SimulatorTransport
from voice.twilio_relay import TwilioConversationRelayTransport

SIM_HTML = Path(__file__).resolve().parent.parent / "sim" / "index.html"
DASHBOARD_HTML = Path(__file__).resolve().parent.parent / "dashboard" / "index.html"


def create_app() -> FastAPI:
    settings = get_settings()
    settings.ensure_data_dirs()

    owner_db = JanusDB(settings.db_path)
    owner_db.seed_synthetic_data(workspace_label="dev")

    demo_db = JanusDB(settings.demo_db_path)
    demo_db.seed_synthetic_data(workspace_label="demo")

    auth_service = AuthService(
        db=owner_db,
        owner_passcode_hash=settings.owner_passcode_hash,
        demo_passcode_hash=settings.demo_passcode_hash,
        dev_owner_passcode=settings.dev_owner_passcode,
        dev_demo_passcode=settings.dev_demo_passcode,
        env=settings.env,
        max_attempts=settings.max_auth_attempts,
        lockout_seconds=settings.auth_lockout_seconds,
    )
    llm = build_llm_provider(settings)

    app = FastAPI(title="JANUS — One number. Two faces.", version="0.1.0")
    app.state.settings = settings
    app.state.owner_db = owner_db
    app.state.demo_db = demo_db
    app.state.auth_service = auth_service
    app.state.llm = llm

    @app.get("/health")
    async def health():
        import os
        from tools.google_adapters import load_google_credentials, resolve_google_paths

        _, tok_path = resolve_google_paths(settings.google_credentials_path, settings.google_token_path)
        env_set = bool(os.environ.get("GOOGLE_TOKEN_JSON", "").strip())
        google_live_ok = False
        google_error = ""
        if settings.use_real_google:
            try:
                load_google_credentials(
                    credentials_path=settings.google_credentials_path,
                    token_path=settings.google_token_path,
                )
                google_live_ok = True
            except Exception as exc:
                google_error = f"{type(exc).__name__}: {str(exc)[:140]}"
        return JSONResponse(
            {
                "status": "ok",
                "owner_name": settings.owner_name,
                "llm_provider": app.state.llm.name,
                "use_real_google": settings.use_real_google,
                "google_token_env_set": env_set,
                "google_token_file_exists": tok_path.exists(),
                "google_live_ok": google_live_ok,
                "google_error": google_error,
            }
        )

    @app.get("/sim")
    async def sim_page():
        return FileResponse(SIM_HTML)

    @app.get("/dashboard")
    async def dashboard_page():
        return FileResponse(DASHBOARD_HTML)

    @app.get("/api/dashboard")
    async def dashboard_data():
        from core.rate_limit import RateLimiter
        from core.whisper import whisper_bridge
        from faces.owner import build_owner_session
        from faces.stranger import STRANGER_ALLOWED_TOOLS
        from tools.base import ToolContext

        calls = owner_db.get_recent_calls(limit=12)
        msgs = owner_db.list_messages(unread_only=False, limit=12)
        unread = owner_db.list_messages(unread_only=True, limit=50)
        bookings = owner_db.list_bookings(limit=12)
        dummy_ctx = ToolContext(
            call_sid="DASH",
            caller_number="",
            owner_name=settings.owner_name,
            owner_email=settings.owner_email,
            db=owner_db,
            rate_limiter=RateLimiter(db=owner_db),
        )
        owner_tools = build_owner_session(ctx=dummy_ctx).tools.list_names()
        return JSONResponse(
            {
                "llm_provider": app.state.llm.name,
                "llm_model": getattr(app.state.llm, "model", ""),
                "counts": {
                    "calls": len(calls),
                    "unread_messages": len(unread),
                    "bookings": len(bookings),
                },
                "tool_boundary": {
                    "stranger": sorted(STRANGER_ALLOWED_TOOLS),
                    "owner": owner_tools,
                },
                "calls": calls,
                "messages": msgs,
                "bookings": bookings,
                "whispers": whisper_bridge.list_recent(limit=10),
            }
        )

    @app.get("/api/workspaces")
    async def list_workspaces_api():
        return JSONResponse({"workspaces": owner_db.list_workspaces(include_secrets=False)})

    @app.post("/api/workspaces")
    async def create_workspace_api(request: Request):
        from core.auth import hash_passcode

        body = await request.json()
        owner_name = str(body.get("owner_name", "")).strip()
        owner_email = str(body.get("owner_email", "")).strip()
        tz = str(body.get("timezone", "UTC")).strip() or "UTC"
        passcode = str(body.get("passcode", "")).strip()

        if not owner_name:
            return JSONResponse({"ok": False, "error": "Name is required."}, status_code=400)
        if not passcode.isdigit() or not (4 <= len(passcode) <= 6):
            return JSONResponse({"ok": False, "error": "Passcode must be 4 to 6 digits."}, status_code=400)

        ws_id = f"ws-{secrets.token_hex(4)}"
        ws = owner_db.create_workspace(
            workspace_id=ws_id,
            owner_name=owner_name,
            owner_email=owner_email,
            timezone_name=tz,
            passcode_hash=hash_passcode(passcode),
        )
        # Initialize the isolated workspace SQLite DB immediately
        ws_db_path = Path(settings.db_path).parent / "workspaces" / f"{ws_id}.db"
        JanusDB(ws_db_path).close()
        return JSONResponse({"ok": True, "workspace": ws, "connect_google_url": f"/auth/google/start?workspace_id={ws_id}"})

    def _load_web_client_config() -> dict | None:
        import json
        import os
        from tools.google_adapters import resolve_google_paths

        env_creds = os.environ.get("GOOGLE_CREDENTIALS_JSON", "").strip()
        if env_creds:
            return json.loads(env_creds)
        creds_path, _ = resolve_google_paths(settings.google_credentials_path, settings.google_token_path)
        if creds_path.exists():
            return json.loads(creds_path.read_text(encoding="utf-8"))
        return None

    @app.get("/auth/google/start")
    async def google_oauth_start(request: Request, workspace_id: str):
        from fastapi.responses import RedirectResponse
        from core.crypto import sign_oauth_state
        from tools.google_adapters import GOOGLE_WEB_SCOPES

        ws = owner_db.get_workspace(workspace_id)
        if not ws:
            return JSONResponse({"ok": False, "error": "Workspace not found"}, status_code=404)
        client_config = _load_web_client_config()
        if not client_config:
            return JSONResponse(
                {"ok": False, "error": "Server missing Google OAuth client config (credentials.json or GOOGLE_CREDENTIALS_JSON)."},
                status_code=500,
            )
        from google_auth_oauthlib.flow import Flow

        base = (settings.public_base_url or str(request.base_url)).rstrip("/")
        redirect_uri = f"{base}/auth/google/callback"
        flow = Flow.from_client_config(client_config, scopes=GOOGLE_WEB_SCOPES, redirect_uri=redirect_uri)
        state = sign_oauth_state(secret=settings.token_signing_secret, workspace_id=workspace_id)
        auth_url, _ = flow.authorization_url(
            access_type="offline",
            include_granted_scopes="true",
            prompt="consent",
            state=state,
        )
        return RedirectResponse(url=auth_url)

    @app.get("/auth/google/callback")
    async def google_oauth_callback(request: Request, state: str = "", code: str = "", error: str = ""):
        from fastapi.responses import RedirectResponse
        from core.crypto import encrypt_secret, verify_oauth_state
        from tools.google_adapters import GOOGLE_WEB_SCOPES

        if error or not code or not state:
            return RedirectResponse(url="/dashboard?google_error=" + (error or "missing_params"))
        try:
            workspace_id = verify_oauth_state(secret=settings.token_signing_secret, state=state)
        except ValueError:
            return RedirectResponse(url="/dashboard?google_error=invalid_state")
        client_config = _load_web_client_config()
        if not client_config:
            return RedirectResponse(url="/dashboard?google_error=missing_server_config")

        from google_auth_oauthlib.flow import Flow

        base = (settings.public_base_url or str(request.base_url)).rstrip("/")
        redirect_uri = f"{base}/auth/google/callback"
        flow = Flow.from_client_config(client_config, scopes=GOOGLE_WEB_SCOPES, redirect_uri=redirect_uri)
        flow.fetch_token(code=code)
        enc_tok = encrypt_secret(flow.credentials.to_json(), settings.token_signing_secret)
        owner_db.set_workspace_google_token(workspace_id, enc_tok)
        return RedirectResponse(url=f"/dashboard?google_connected={workspace_id}")

    @app.post("/twilio/sms")
    async def twilio_sms(request: Request):
        from html import escape
        from core.whisper import whisper_bridge

        params = await _parse_twilio_form(request)
        if not await _check_twilio_webhook_sig(request, params):
            return Response(content="Invalid Twilio signature", status_code=403)

        body = params.get("Body", "").strip()
        res = whisper_bridge.record_owner_reply(body)
        msg = (
            f"Got it — relaying to {res.get('call_sid', 'the caller')}: {body}"
            if res.get("ok")
            else "No active whisper request waiting right now."
        )
        return _xml(f'<?xml version="1.0" encoding="UTF-8"?><Response><Message>{escape(msg)}</Message></Response>')

    def _public_ws_url(request: Request) -> str:
        from urllib.parse import urlparse

        base = (settings.public_base_url or str(request.base_url)).rstrip("/")
        if base.startswith("https://"):
            return "wss://" + base[len("https://"):] + "/ws"
        if base.startswith("http://"):
            return "ws://" + base[len("http://"):] + "/ws"
        parsed = urlparse(base)
        return f"wss://{parsed.netloc}/ws" if parsed.netloc else base + "/ws"

    def _xml(body: str, status_code: int = 200) -> Response:
        return Response(content=body, media_type="application/xml", status_code=status_code)

    async def _check_twilio_webhook_sig(request: Request, params: dict[str, str]) -> bool:
        if not settings.twilio_validate_signature or not settings.twilio_auth_token:
            return True
        sig = request.headers.get("x-twilio-signature")
        base = (settings.public_base_url or str(request.base_url)).rstrip("/")
        url = f"{base}{request.url.path}"
        if request.url.query:
            url += f"?{request.url.query}"
        if validate_twilio_signature(
            auth_token=settings.twilio_auth_token,
            signature_header=sig,
            url=url,
            params=params,
        ):
            return True
        # Also allow root-relative or trailing-slash variant just in case proxy rewrites URL
        alt_url = str(request.url)
        return validate_twilio_signature(
            auth_token=settings.twilio_auth_token,
            signature_header=sig,
            url=alt_url,
            params=params,
        )

    async def _parse_twilio_form(request: Request) -> dict[str, str]:
        from urllib.parse import parse_qs

        raw_body = (await request.body()).decode("utf-8", errors="ignore")
        parsed = parse_qs(raw_body, keep_blank_values=True)
        return {k: (v[0] if v else "") for k, v in parsed.items()}

    @app.post("/twilio/voice")
    async def twilio_voice(request: Request):
        from html import escape

        params = await _parse_twilio_form(request)
        if not await _check_twilio_webhook_sig(request, params):
            return Response(content="Invalid Twilio signature", status_code=403)

        greeting = escape(
            f"Hi, this is Janus, an AI assistant for {settings.owner_name}. "
            "This call may be logged. If you have a passcode, enter it now followed by pound. "
            "Otherwise, stay on the line."
        )
        base = (settings.public_base_url or str(request.base_url)).rstrip("/")
        route_url = escape(f"{base}/twilio/route", quote=True)
        twiml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<Response>"
            f'<Gather input="dtmf" numDigits="6" finishOnKey="#" timeout="3" action="{route_url}" method="POST">'
            f"<Say>{greeting}</Say>"
            "</Gather>"
            f'<Redirect method="POST">{route_url}</Redirect>'
            "</Response>"
        )
        return _xml(twiml)

    @app.post("/twilio/route")
    async def twilio_route(request: Request):
        from html import escape

        params = await _parse_twilio_form(request)
        if not await _check_twilio_webhook_sig(request, params):
            return Response(content="Invalid Twilio signature", status_code=403)

        call_sid = params.get("CallSid", f"CA-{secrets.token_hex(6)}")
        caller_number = params.get("From", "unknown")
        digits = params.get("Digits", "").strip()

        face = "stranger"
        reason = "empty"
        workspace_id = ""
        if digits:
            face, reason, workspace_id = auth_service.verify_digit_passcode_with_workspace(
                call_sid=call_sid,
                caller_number=caller_number,
                digits=digits,
            )

        token = sign_face_token(
            secret=settings.token_signing_secret,
            call_sid=call_sid,
            face=face,
            ttl_seconds=120,
            caller_number=caller_number,
            workspace_id=workspace_id,
        )
        ws_url = escape(_public_ws_url(request), quote=True)

        greet_name = settings.owner_name
        if workspace_id:
            ws_row = owner_db.get_workspace(workspace_id)
            if ws_row:
                greet_name = ws_row["owner_name"]

        if face == "owner":
            tts_provider = settings.owner_tts_provider
            voice = settings.owner_voice
            welcome = f"Welcome back, {greet_name}. Checking what happened while you were away."
        elif face == "demo":
            tts_provider = settings.owner_tts_provider
            voice = settings.owner_voice
            welcome = f"Demo workspace ready. Welcome back, {settings.owner_name}."
        else:
            tts_provider = settings.stranger_tts_provider
            voice = settings.stranger_voice
            if reason == "locked_out":
                welcome = "Too many failed attempts. Please try again later, or leave a message."
            elif reason == "invalid":
                welcome = "That passcode didn't match. How can I help you as a guest?"
            else:
                welcome = "Who is calling, and how can I help you today?"

        # Normalize Twilio ConversationRelay provider casing
        provider_map = {"google": "Google", "elevenlabs": "ElevenLabs", "amazon": "Amazon"}
        tts_provider_norm = provider_map.get(tts_provider.lower(), tts_provider)

        twiml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<Response>"
            "<Connect>"
            f'<ConversationRelay url="{ws_url}" '
            f'welcomeGreeting="{escape(welcome, quote=True)}" '
            f'ttsProvider="{escape(tts_provider_norm, quote=True)}" '
            f'voice="{escape(voice, quote=True)}" '
            'interruptible="any" '
            'dtmfDetection="true">'
            f'<Parameter name="faceToken" value="{escape(token, quote=True)}" />'
            "</ConversationRelay>"
            "</Connect>"
            "</Response>"
        )
        return _xml(twiml)

    @app.websocket("/ws/sim")
    async def ws_simulator(websocket: WebSocket):
        await websocket.accept()
        transport = SimulatorTransport(websocket)
        orchestrator: CallOrchestrator | None = None

        try:
            while True:
                event = await transport.receive_event()
                if event.type == "close":
                    break

                if event.type == "setup":
                    call_sid = event.call_sid or f"SIM-{secrets.token_hex(6)}"
                    caller_number = event.from_number or "+15550001111"
                    orchestrator = CallOrchestrator(
                        settings=settings,
                        owner_db=owner_db,
                        demo_db=demo_db,
                        auth_service=auth_service,
                        llm=app.state.llm,
                        call_sid=call_sid,
                        caller_number=caller_number,
                        initial_face="stranger",
                    )
                    await transport.send_meta(
                        {
                            "face": orchestrator.session.face,
                            "voice": orchestrator.session.voice_name,
                            "tools": orchestrator.session.tools.list_names(),
                            "provider": app.state.llm.name,
                            "model": getattr(app.state.llm, "model", "mock"),
                            "call_sid": call_sid,
                        }
                    )
                    await transport.send_text(orchestrator.session.greeting, last=True)
                    orchestrator.session.append_assistant(orchestrator.session.greeting)
                    continue

                if orchestrator is None:
                    await transport.send_text("Session not initialized.", last=True)
                    continue

                if event.type == "dtmf":
                    res = orchestrator.handle_dtmf(event.digit)
                    await transport.send_meta(
                        {
                            "face": orchestrator.session.face,
                            "voice": orchestrator.session.voice_name,
                            "tools": orchestrator.session.tools.list_names(),
                            "provider": llm.name,
                            "dtmf_status": res["status"],
                            "dtmf_digits_len": res.get("digits_len", 0),
                        }
                    )
                    if res.get("speak"):
                        await transport.send_text(res["speak"], last=True)
                        orchestrator.session.append_assistant(res["speak"])
                    continue

                if event.type == "interrupt":
                    trimmed = orchestrator.handle_interrupt(event.utterance_until_interrupt)
                    await transport.send_meta({"event": "interrupt_handled", "trimmed": trimmed})
                    continue

                if event.type == "prompt":
                    out = await orchestrator.handle_user_utterance(event.voice_prompt, transport=transport)
                    await transport.send_meta(
                        {
                            "face": out["face"],
                            "voice": orchestrator.session.voice_name,
                            "tools": orchestrator.session.tools.list_names(),
                            "tools_called": out["tools_called"],
                            "latency_ms": out["latency_ms"],
                            "provider": out.get("provider", llm.name),
                            "pending_confirmation": out.get("pending_confirmation"),
                        }
                    )
                    await transport.send_text(out["reply"], last=True)
                    if out.get("end_call"):
                        await transport.send_end({"reason": "limit_reached"})
                        break
        except WebSocketDisconnect:
            pass
        finally:
            if orchestrator is not None:
                orchestrator.close(summary=f"Simulator session ended in {orchestrator.session.face} face.")

    @app.websocket("/ws")
    async def ws_twilio_relay(websocket: WebSocket):
        # Validate Twilio handshake signature when enabled and token is configured
        if settings.twilio_validate_signature and settings.twilio_auth_token:
            sig = websocket.headers.get("x-twilio-signature")
            url = str(websocket.url)
            if not validate_twilio_signature(
                auth_token=settings.twilio_auth_token,
                signature_header=sig,
                url=url,
            ):
                await websocket.close(code=1008)
                return

        await websocket.accept()
        transport = TwilioConversationRelayTransport(websocket)
        orchestrator: CallOrchestrator | None = None

        try:
            while True:
                event = await transport.receive_event()
                if event.type == "close":
                    break

                if event.type == "setup":
                    token = str(event.custom_parameters.get("faceToken", ""))
                    if not token:
                        # Server-side default only if no token is provided; never trust a raw 'face' param.
                        await transport.send_end({"reason": "missing_face_token"})
                        await websocket.close(code=1008)
                        return
                    try:
                        verified = verify_face_token(
                            secret=settings.token_signing_secret,
                            token=token,
                            expected_call_sid=event.call_sid or None,
                        )
                    except ValueError:
                        await transport.send_end({"reason": "invalid_face_token"})
                        await websocket.close(code=1008)
                        return

                    orchestrator = CallOrchestrator(
                        settings=settings,
                        owner_db=owner_db,
                        demo_db=demo_db,
                        auth_service=auth_service,
                        llm=llm,
                        call_sid=verified.call_sid,
                        caller_number=verified.caller_number or event.from_number,
                        initial_face=verified.face,
                        workspace_id=verified.workspace_id,
                    )
                    orchestrator.session.append_assistant(orchestrator.session.greeting)
                    continue

                if orchestrator is None:
                    await transport.send_end({"reason": "not_initialized"})
                    break

                if event.type == "dtmf":
                    res = orchestrator.handle_dtmf(event.digit)
                    if res.get("speak"):
                        await transport.send_text(res["speak"], last=True)
                    continue

                if event.type == "interrupt":
                    orchestrator.handle_interrupt(event.utterance_until_interrupt)
                    continue

                if event.type == "prompt":
                    out = await orchestrator.handle_user_utterance(event.voice_prompt, transport=transport)
                    import re

                    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", out["reply"].strip()) if s.strip()]
                    if not sentences:
                        await transport.send_text(out["reply"], last=True)
                    else:
                        for idx, chunk in enumerate(sentences):
                            is_last = idx == len(sentences) - 1
                            await transport.send_text(chunk if is_last else chunk + " ", last=is_last)
                    if out.get("end_call"):
                        await transport.send_end({"reason": "limit_reached"})
                        break
        except WebSocketDisconnect:
            pass
        finally:
            if orchestrator is not None:
                orchestrator.close(summary=f"Twilio session ended in {orchestrator.session.face} face.")

    return app


app = create_app()
