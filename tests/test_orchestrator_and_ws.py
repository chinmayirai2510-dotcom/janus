"""WebSocket protocol, /sim, /health, barge-in trimming, and headless scenarios."""

import json

from fastapi.testclient import TestClient

from app.main import app
from scripts.run_scenarios import run_all_scenarios


def test_health_and_sim_page():
    client = TestClient(app)
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    sim = client.get("/sim")
    assert sim.status_code == 200
    assert "JANUS" in sim.text
    assert "DTMF Keypad" in sim.text


def test_ws_sim_full_flow_and_interrupt(monkeypatch):
    from core.llm import MockLLMProvider

    monkeypatch.setattr(app.state, "llm", MockLLMProvider())
    client = TestClient(app)
    with client.websocket_connect("/ws/sim") as ws:
        ws.send_text(json.dumps({"type": "setup", "callSid": "SIM-TEST-1", "from": "+15550008888"}))
        meta = json.loads(ws.receive_text())
        greet = json.loads(ws.receive_text())
        assert meta["type"] == "meta" and meta["face"] == "stranger"
        assert greet["type"] == "text" and greet["last"] is True

        # Interrupt (barge-in) trims assistant history
        ws.send_text(json.dumps({"type": "interrupt", "utteranceUntilInterrupt": "Hi, this is Janus"}))
        int_meta = json.loads(ws.receive_text())
        assert int_meta["type"] == "meta" and int_meta["trimmed"] is True

        # Ask for free slots as stranger
        ws.send_text(json.dumps({"type": "prompt", "voicePrompt": "What slots are free?"}))
        slot_frames = [json.loads(ws.receive_text())]
        # Drain until meta + final text arrive
        while not (any(f["type"] == "meta" for f in slot_frames) and any(f["type"] == "text" and f.get("last") for f in slot_frames)):
            slot_frames.append(json.loads(ws.receive_text()))
        final_text = [f for f in slot_frames if f["type"] == "text" and f.get("last")][-1]["token"]
        assert "openings" in final_text.lower()

        # Switch to demo face via DTMF 9999#
        for d in "9999#":
            ws.send_text(json.dumps({"type": "dtmf", "digit": d}))
            _ = json.loads(ws.receive_text())
        # Last frame is the greeting text for demo face
        demo_greet = json.loads(ws.receive_text())
        assert demo_greet["type"] == "text"
        assert "demo workspace" in demo_greet["token"].lower()


def test_ws_twilio_rejects_missing_face_token():
    client = TestClient(app)
    with client.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({"type": "setup", "callSid": "CA-NO-TOK", "customParameters": {}}))
        end_msg = json.loads(ws.receive_text())
        assert end_msg["type"] == "end"


async def test_headless_scenarios_pass():
    results = await run_all_scenarios()
    assert results
    for name, ok, detail in results:
        assert ok, f"Scenario {name} failed: {detail}"
