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
- [x] **Phase 3: Real Google Integration** (Calendar, Gmail, Tasks OAuth)
  - [x] Minimum-scope OAuth2 adapter module (`tools/google_adapters.py`) storing tokens outside repo (`~/.janus/google_token.json`)
  - [x] One-time browser OAuth helper (`scripts/google_oauth.py`)
  - [x] Click-by-click Google Cloud Console + "In production" checklist in `USER_TODO.md`
  - [x] Fake adapters remain default (`USE_REAL_GOOGLE=false`)
- [x] **Live Call Mode & Expanded Toolbox**
  - [x] Upgraded `GeminiProvider` with proper `function_call`/`function_response` pairing and `automatic_function_calling` disabled (server enforces isolation + confirmation gate)
  - [x] Expanded Owner/Demo toolbox to **26 tools** (Stranger remains strictly isolated to **3 tools**)
  - [x] Hands-free Live Call Mode in `/sim` (continuous STT, live interim caption, silence endpointing, auto-listen after TTS, distinct natural voices, pulsing orb, `AI: MOCK` warning banner)
  - [x] Mermaid architecture diagram (`docs/architecture.md`)
  - [x] **15/15 pytest tests** and **4/4 CLI scenarios** passing
- [x] **Phase 4: Twilio Plug-in** (`/twilio/voice`, `/twilio/route`, `/twilio/sms`, signed `faceToken`, `X-Twilio-Signature`, real phone calls verified!)
- [x] **Phase 5: Speed, Voice & Wow Features**
  - [x] Groq primary (`qwen/qwen3.8-27b`, ~309ms; `openai/gpt-oss-120b` fallback) + Gemini backup (`gemini-3.8-flash` → `gemini-3.7-flash` → `gemini-3.6-flash` → `gemini-3.5-flash`)
  - [x] Google **Chirp3-HD** voices (`en-US-Chirp3-HD-Aoede` / `en-US-Chirp3-HD-Charon`)
  - [x] Sentence-by-sentence streaming over ConversationRelay + `<Gather timeout="3">`
  - [x] Real Google Calendar, Gmail, Tasks reads/writes wired to OWNER face only (`USE_REAL_GOOGLE=true`)
  - [x] `find_contact_email`, Live SMS Whisper Bridge (`core/whisper.py`), Live `/dashboard`, spam scoring, scheduling-rule enforcement
- [x] **Phase 6: Free Hosting Prep (No Credit Card)**
  - [x] `render.yaml`, `requirements.txt`, `GOOGLE_TOKEN_JSON` env-var support
- [x] **Phase 7: Submission Kit** (`README.md`, `docs/architecture.md`, `docs/DEVPOST_SUBMISSION.md`, `scripts/secrets_scan.py`)

## Current Status
Phases 0, 1, and 2 are complete and verified (`13 passed`, `4/4 scenarios passed`).
Run the simulator anytime with:
`uv run uvicorn app.main:app --reload` → open `http://127.0.0.1:8000/sim`
