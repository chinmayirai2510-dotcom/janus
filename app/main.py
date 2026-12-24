"""FastAPI application hosting /sim, /ws/sim, /ws (Twilio ConversationRelay), and /health."""

from __future__ import annotations

import secrets
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse

from core.auth import AuthService, validate_twilio_signature, verify_face_token
from core.config import get_settings
from core.llm import build_llm_provider
from core.orchestrator import CallOrchestrator
from db.database import JanusDB
from voice.simulator import SimulatorTransport
from voice.twilio_relay import TwilioConversationRelayTransport

SIM_HTML = Path(__file__).resolve().parent.parent / "sim" / "index.html"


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
        return JSONResponse(
            {
                "status": "ok",
                "owner_name": settings.owner_name,
                "llm_provider": llm.name,
                "use_real_google": settings.use_real_google,
            }
        )

    @app.get("/sim")
    async def sim_page():
        return FileResponse(SIM_HTML)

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
                    await transport.send_text(out["reply"], last=True)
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
