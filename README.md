# JANUS — One Number. Two Faces.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Track](https://img.shields.io/badge/Twilio_Voice_AI_Hackathon-Track_1-F22F46.svg)](https://twilio.devpost.com)

A real-time Voice AI agent built for the **Twilio Voice AI Hackathon (Track 1: The Voice AI Agent)**.

One phone number. Two completely isolated faces:
- **STRANGER face (default, no passcode):** Polite public receptionist. Physically given **only 3 tools** (`get_free_slots`, `book_tentative_event`, `take_message`). Sees free/busy windows only — never event titles, attendees, emails, tasks, or private notes. Even a fully jailbroken LLM has nothing dangerous to call.
- **OWNER face (DTMF passcode):** Private chief of staff with **28 tools** — morning brief, "while you were away" digest, calendar CRUD, Gmail read/search/draft/reply/send, Tasks, SQLite FTS5 long-term memory, scheduling rules, and end-of-day debrief.
- **DEMO face (second passcode):** Opens the full owner face on a **completely isolated synthetic workspace** (`janus_demo.db`) so judges can safely test both faces from the same phone number.

## Security Architecture

- **Hard server-side tool isolation:** Stranger session physically holds 3 tools; Owner/Demo holds 28.
- **Signed face tokens:** Short-lived HMAC-SHA256 tokens bound to `callSid` and expiry. Clients cannot pick their own face.
- **Passcode protection:** `scrypt` hashing with random salt, max 3 attempts per call, per-number lockout.
- **Confirmation gate:** State-machine confirmation for side effects (`send_email`, `reply_email`, `create_event`, `move_event`, `delete_event`, `confirm_booking`, `cancel_booking`). The LLM cannot self-approve.
- **Twilio webhook validation:** Constant-time `X-Twilio-Signature` validation.
- **Abuse limits & safety:** Max call duration, token budget, booking rate limits, block list, emergency-services redirect, spam/priority scoring.

See [docs/architecture.md](docs/architecture.md) for the Mermaid diagram.

## How Judges Can Test It

- **Live phone number:** *(added in Phase 4 once Twilio credits land)*
  - Call without a passcode to talk to the **STRANGER** face (try asking for free slots, leaving a message, or attempting a prompt injection!).
  - Hang up, call again, and enter the **DEMO passcode** during the greeting to experience the **OWNER** face on the synthetic workspace.
- **Local browser simulator (zero Twilio needed):**
  ```powershell
  uv sync --extra dev
  uv run uvicorn app.main:app --reload
  ```
  Open `http://127.0.0.1:8000/sim` in Chrome or Edge.
  - Default dev passcodes: Owner `1234#` · Demo `9999#` · Clear `*`
  - Includes hands-free **Live Call Mode**, 12-key DTMF keypad, barge-in (`interrupt` + `utteranceUntilInterrupt`), live transcript, and a real-time **Tool Isolation Boundary** inspector.

## Tests & Verification

```powershell
uv run pytest -v
uv run python scripts/run_scenarios.py
uv run python scripts/secrets_scan.py
```

## License

MIT — see [LICENSE](LICENSE).
