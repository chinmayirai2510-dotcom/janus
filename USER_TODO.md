# JANUS — Manual Steps for You (`USER_TODO.md`)

## 1. Turn on Live Gemini AI (right now!)
When I checked `.env`, `GEMINI_API_KEY` was still **empty** (so the simulator ran in `mock` fallback mode).
1. Go to [Google AI Studio](https://aistudio.google.com/apikey) and sign in.
2. Click **Create API key** and copy it.
3. Open `d:\Documents\antigravity\janus\.env` and paste it on the `GEMINI_API_KEY=` line (no quotes needed).
   - Keep `LLM_PROVIDER=gemini` and `GEMINI_MODEL=gemini-3.5-flash-lite`.
4. Restart the simulator server:
   ```powershell
   uv run uvicorn app.main:app --reload
   ```
5. Open `http://127.0.0.1:8000/sim` — the top badge will switch from amber `AI: MOCK` to green **`AI: GEMINI`**.

---

## 2. Phase 3 — Real Google Calendar, Gmail & Tasks (optional until ready)
Fake adapters stay ON by default (`USE_REAL_GOOGLE=false`) so nothing touches your real inbox or calendar while testing.

1. Go to [Google Cloud Console](https://console.cloud.google.com/) and create a new project named **`janus-voice-ai`**.
2. Go to **APIs & Services → Library** and enable:
   - **Google Calendar API**
   - **Gmail API**
   - **Google Tasks API**
3. Go to **APIs & Services → OAuth consent screen**:
   - Choose **External** → fill in app name (`JANUS`), your email, and save.
   - Under **Test users**, add your own Google email.
   - **Important:** Once tested, click **Publish App** to move the consent screen to **In production** (unverified is fine for personal use) — otherwise Google expires refresh tokens after **7 days**.
4. Go to **APIs & Services → Credentials → Create Credentials → OAuth client ID**:
   - Application type: **Desktop app**
   - Download the JSON file.
5. Move that file **outside the repo** to:
   `C:\Users\Admin\.janus\credentials.json`
6. Install the Google extra and authorize once in your browser:
   ```powershell
   uv sync --extra google
   uv run python scripts/google_oauth.py
   ```
   This saves your refresh token outside the repo at `C:\Users\Admin\.janus\google_token.json`.
7. When you're ready to go live on your real Google account, set `USE_REAL_GOOGLE=true` in `.env` and restart.

---

## 3. Phase 4 — Twilio (WAIT until credits land)
- Say **"Twilio is ready"** and we will plug in the TwiML webhook, buy a US number, set up Cloudflare Tunnel (`cloudflared`), and run a real-call test script.
