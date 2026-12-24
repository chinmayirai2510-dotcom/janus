# JANUS — Architecture & Design Decisions

## 2026-12-24 — Initial Decisions

1. **Voice Transport: Twilio ConversationRelay (behind `VoiceTransport` ABC)**
   - **Why:** ConversationRelay is officially recommended for Track 1, works on trial/free Twilio accounts, handles STT/TTS and barge-in (`interrupt` + `utteranceUntilInterrupt`) out of the box, supports DTMF (`dtmf` / `digit`), and validates `X-Twilio-Signature` on the WebSocket handshake.
   - **Alternative considered:** Twilio Agent Connect — newer orchestration layer; keeping `VoiceTransport` abstract allows swapping later if needed.

2. **Python Version & Package Manager**
   - **Found on laptop:** Windows NT 10.0.26300, Python 3.14.6, `uv` 0.14.0, Node v24.18.1, git 2.55.0. `cloudflared` and `ngrok` are not installed yet (will only be needed in Phase 4).
   - **Choice:** Use `uv` with a project-local `.venv` and `requires-python = ">=3.12"`.

3. **LLM Provider Abstraction (`core/llm.py`)**
   - **Primary:** Google Gemini free tier via `google-genai` SDK (`gemini-3.5-flash-lite` default for low voice latency; `gemini-helium` available via `GEMINI_MODEL` env var).
   - **Secondary:** Groq free tier via OpenAI-compatible HTTP API (`httpx`) for easy swap if latency spikes.
   - **Dev/CI Fallback:** Deterministic `MockProvider` (also selectable with `LLM_PROVIDER=mock`) so the simulator, tests, and scenario runner execute end-to-end with zero API keys.

4. **Security-First Tool Isolation**
   - `STRANGER` face is physically given only `get_free_slots`, `book_tentative_event`, `take_message`.
   - `OWNER` and `DEMO` faces get full chief-of-staff tools, with `DEMO` wired to a completely separate SQLite database (`data/janus_demo.db`) so judges can never touch owner data.
   - All side-effecting owner tools (`send_email`, `create_event`, `move_event`, `delete_event`) pass through a server-side `ConfirmationGate` state machine: the first call stores a pending action and returns `needs_confirmation`. Execution only happens when the server verifies the caller's latest utterance matches an affirmative phrase.

5. **Auth & Face Switching**
   - Passcodes hashed with stdlib `hashlib.scrypt` + per-hash random salt (zero C-extension build headaches on Windows Python 3.14).
   - Max 3 attempts per call, temporary lockout per caller number stored in `auth_attempts`.
   - Face selection carried over WebSocket via short-lived HMAC-SHA256 signed token bound to `callSid`, `face`, and `exp`. Client cannot self-select a face.

6. **Memory Search**
   - SQLite FTS5 (`memories_fts`) with triggers to keep the index synced. Zero paid embedding APIs.
