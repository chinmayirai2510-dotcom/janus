"""Simulator transport speaking the exact same ConversationRelay JSON protocol plus telemetry frames."""

from __future__ import annotations

import json
from typing import Any

from fastapi import WebSocket

from voice.twilio_relay import TwilioConversationRelayTransport


class SimulatorTransport(TwilioConversationRelayTransport):
    """Extends ConversationRelay transport with optional `meta` frames for the /sim UI."""

    def __init__(self, websocket: WebSocket) -> None:
        super().__init__(websocket)

    async def send_meta(self, payload: dict[str, Any]) -> None:
        await self.ws.send_text(json.dumps({"type": "meta", **payload}))
