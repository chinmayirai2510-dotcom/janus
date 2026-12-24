"""Twilio ConversationRelay WebSocket transport implementation."""

from __future__ import annotations

import json
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

from voice.base import TransportEvent, VoiceTransport


class TwilioConversationRelayTransport(VoiceTransport):
    """Speaks the official Twilio ConversationRelay WebSocket JSON protocol."""

    def __init__(self, websocket: WebSocket) -> None:
        self.ws = websocket

    async def receive_event(self) -> TransportEvent:
        try:
            raw_text = await self.ws.receive_text()
        except WebSocketDisconnect:
            return TransportEvent(type="close")
        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError:
            return TransportEvent(type="error", raw={"error": "invalid_json"})

        msg_type = str(data.get("type", "")).lower()
        return TransportEvent(
            type=msg_type,
            call_sid=str(data.get("callSid", "")),
            from_number=str(data.get("from", "")),
            to_number=str(data.get("to", "")),
            voice_prompt=str(data.get("voicePrompt", "")),
            utterance_until_interrupt=str(data.get("utteranceUntilInterrupt", "")),
            digit=str(data.get("digit", "")),
            custom_parameters=dict(data.get("customParameters") or {}),
            raw=data,
        )

    async def send_text(self, token: str, *, last: bool = True) -> None:
        await self.ws.send_text(
            json.dumps({"type": "text", "token": token, "last": bool(last)})
        )

    async def send_end(self, handoff_data: dict[str, Any] | None = None) -> None:
        payload: dict[str, Any] = {"type": "end"}
        if handoff_data is not None:
            payload["handoffData"] = json.dumps(handoff_data)
        await self.ws.send_text(json.dumps(payload))
