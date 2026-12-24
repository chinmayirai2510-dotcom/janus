# JANUS Architecture

```mermaid
flowchart TD
    Caller["Phone Caller / /sim Browser"] -->|"Twilio Webhook + DTMF"| Auth["AuthService (scrypt + lockout + HMAC token)"]
    Auth -->|"Signed faceToken (callSid + exp)"| WS["VoiceTransport WebSocket\n(TwilioConversationRelay / Simulator)"]
    WS --> Orch["CallOrchestrator\n(barge-in trim, rate limits, emergency redirect)"]

    Orch -->|"Default / no passcode"| Stranger["STRANGER Face\n(3 isolated tools ONLY)"]
    Orch -->|"Owner passcode"| Owner["OWNER Face\n(26 tools + ConfirmationGate)"]
    Orch -->|"Demo passcode"| Demo["DEMO Face\n(26 tools on isolated synthetic DB)"]

    Stranger --> STools["get_free_slots\nbook_tentative_event\ntake_message"]
    Owner --> Gate["Server-Side ConfirmationGate\n(needs_confirmation -> yes/no)"]
    Demo --> Gate
    Gate --> OTools["Calendar · Gmail · Tasks · FTS5 Memory\nCall Log · Bookings · Preferences"]

    Orch --> LLM["LLMProvider Interface\n(Gemini primary · Groq fallback · Mock CI)"]
    STools --> DB[("SQLite + FTS5\njanus.db")]
    OTools --> DB
    Demo --> DemoDB[("Isolated SQLite\njanus_demo.db")]
```
