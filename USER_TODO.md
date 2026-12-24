# JANUS — Manual Steps for You (`USER_TODO.md`)

Everything that can run locally works with **zero external accounts** right now (Phase 1 & 2 simulator uses fake data and a local fallback LLM if no Gemini key is set). Here are the manual steps you'll need as we move forward:

## Optional right now (makes `/sim` use real Gemini AI)
1. Go to [Google AI Studio](https://aistudio.google.com/apikey) and sign in with your Google account.
2. Click **Create API key** → copy the key.
3. Copy `.env.example` to `.env` inside `d:\Documents\antigravity\janus`.
4. Set `GEMINI_API_KEY=<your key>` in `.env`.
   - Keep `GEMINI_MODEL=gemini-3.5-flash-lite` (fast, free tier) or try `gemini-helium`.
5. Keep `USE_REAL_GOOGLE=false` until Phase 3 is ready.

## Later — Phase 3 (Real Google Calendar, Gmail, Tasks)
- Detailed click-by-click instructions will be added here when we build Phase 3.

## Later — Phase 4 (When Twilio credits land)
- Say **"Twilio is ready"** and we will start Phase 4.
- We will also install `cloudflared` (free Cloudflare Tunnel) only after you approve installing it.
