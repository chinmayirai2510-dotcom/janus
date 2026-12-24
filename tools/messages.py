"""Message-taking tool (available to STRANGER face)."""

from __future__ import annotations

from typing import Any

from core.scoring import score_stranger_utterance
from tools.base import ToolContext, ToolSpec


def build_stranger_message_tools(ctx: ToolContext) -> list[ToolSpec]:
    def take_message(
        caller_name: str,
        message: str,
        reason: str = "",
        urgency: str = "normal",
    ) -> dict[str, Any]:
        assessment = score_stranger_utterance(f"{reason} {message}")
        computed_urgency = urgency.strip().lower()
        if assessment["label"] == "high":
            computed_urgency = "high"
        elif assessment["is_spam"]:
            computed_urgency = "low"
        msg_id = ctx.db.add_message(
            call_sid=ctx.call_sid,
            caller_name=caller_name.strip() or "Unknown caller",
            caller_number=ctx.caller_number,
            reason=reason.strip(),
            message=message.strip(),
            urgency=computed_urgency,
        )
        return {
            "ok": True,
            "status": "saved",
            "message_id": msg_id,
            "priority_score": assessment["score"],
            "priority_label": assessment["label"],
            "note": "Message logged for the owner.",
        }

    return [
        ToolSpec(
            name="take_message",
            description="Take a message for the owner so they can review it later.",
            parameters={
                "type": "object",
                "properties": {
                    "caller_name": {"type": "string", "description": "Name of the caller."},
                    "message": {"type": "string", "description": "The message content."},
                    "reason": {"type": "string", "description": "Short topic or reason for calling."},
                    "urgency": {"type": "string", "enum": ["low", "normal", "high"]},
                },
                "required": ["caller_name", "message"],
            },
            handler=take_message,
            filler_phrase="Got it, saving that message.",
        )
    ]
