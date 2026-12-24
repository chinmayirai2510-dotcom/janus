# JANUS — Progress Tracker

**Hackathon:** Twilio Voice AI Hackathon (`twilio.devpost.com`) — Track 1: The Voice AI Agent
**Deadline:** Jan 25, 2027, 5:00 PM PST
**Targets:** Feature-complete Jan 15, 2027 · Submission kit Jan 20, 2027

## Phase Checklist

- [x] **Phase 0: Recon & Scaffold**
  - [x] Inspect OS, Python (3.14.6), uv (0.14.0), Node (24.18.1), git (2.55.0); noted `cloudflared` and `ngrok` not installed
  - [x] Verify Twilio Voice AI Hackathon rules & Track 1 requirements
  - [x] Verify Twilio ConversationRelay TwiML attributes & WebSocket protocol (`setup`, `prompt`, `interrupt`, `utteranceUntilInterrupt`, `dtmf`, `text`, `end`)
  - [x] Verify Gemini API free-tier model names (`gemini-helium`, `gemini-3.5-flash-lite`)
  - [x] Initialize git repo, MIT `LICENSE`, `.gitignore`, `.env.example`, `pyproject.toml`, tracking docs
- [x] **Phase 1: Core, DB, Auth, Tools, LLM**
  - [x] SQLite schema (`calls`, `messages`, `bookings`, `calendar_events`, `emails`, `tasks`, `memories` + FTS5, `owner_settings`, `auth_attempts`) with seeded synthetic data for both `owner` and `demo` DBs
  - [x] Config loader (`core/config.py`)
  - [x] Auth: scrypt passcode hashing, per-number lockout, signed HMAC face tokens, Twilio `X-Twilio-Signature` check (`core/auth.py`)
  - [x] Server-side confirmation gate state machine (`core/confirmation.py`)
  - [x] Rate limiter & safety guards (`core/rate_limit.py`, `core/safety.py`)
  - [x] Tool registries & fake adapters (Calendar, Gmail, Tasks, Memory FTS5, CallLog, Messages)
  - [x] Face classes (`stranger`, `owner`, `demo`) with hard server-side tool isolation
  - [x] LLM provider interface (`GeminiProvider`, `GroqProvider`, `MockLLMProvider` for key-free dev/CI)
  - [x] Unit tests (13/13 passed: auth, lockout, confirmation gate, tool isolation, prompt injection, FTS5 memory, WebSocket, scenarios)
- [x] **Phase 2: Simulator & Headless Scenario Runner**
  - [x] `VoiceTransport` interface + `TwilioConversationRelayTransport` + `SimulatorTransport`
  - [x] FastAPI server (`app/main.py`) serving `/sim`, `/ws/sim`, `/ws`, `/health`
  - [x] Browser simulator (`sim/index.html`) with 12-key DTMF keypad, mic STT, TTS, barge-in button, transcript, active face, tool calls, latency panel
  - [x] Headless CLI scenario runner (`scripts/run_scenarios.py` — 4/4 passed)
- [ ] **Phase 3: Real Google Integration** (Calendar, Gmail, Tasks OAuth)
- [ ] **Phase 4: Twilio Plug-in** (BLOCKED until user says "Twilio is ready")
- [ ] **Phase 5: Latency/Naturalness & Stretch Features**
- [ ] **Phase 6: Always-On Hosting**
- [ ] **Phase 7: Submission Kit**

## Current Status
Phases 0, 1, and 2 are complete and verified (`13 passed`, `4/4 scenarios passed`).
Run the simulator anytime with:
`uv run uvicorn app.main:app --reload` → open `http://127.0.0.1:8000/sim`
