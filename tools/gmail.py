"""Gmail tools (owner-only). Uses fake SQLite adapter unless USE_REAL_GOOGLE=true."""

from __future__ import annotations

import secrets
from typing import Any

from tools.base import ToolContext, ToolSpec


def build_owner_gmail_tools(ctx: ToolContext) -> list[ToolSpec]:
    def read_emails(important_only: bool = True, limit: int = 5) -> dict[str, Any]:
        emails = ctx.db.list_emails(important_only=bool(important_only), limit=max(1, min(int(limit), 10)))
        return {"ok": True, "emails": emails}

    def draft_email(recipient: str, subject: str, body: str) -> dict[str, Any]:
        email_id = f"draft-{secrets.token_hex(4)}"
        saved = ctx.db.save_email(
            email_id=email_id,
            sender=ctx.owner_email,
            recipient=recipient,
            subject=subject,
            body=body,
            is_draft=True,
            is_sent=False,
        )
        return {"ok": True, "status": "draft_saved", "draft": saved}

    def send_email(recipient: str, subject: str, body: str) -> dict[str, Any]:
        args = {"recipient": recipient, "subject": subject, "body": body}
        if ctx.confirmation_gate is not None:
            action = ctx.confirmation_gate.stage(
                "send_email",
                args,
                f"Send an email to {recipient} with subject '{subject}'",
            )
            return {
                "ok": True,
                "status": "needs_confirmation",
                "action_id": action.action_id,
                "summary": action.summary,
                "message": f"Please confirm: should I send an email to {recipient} with subject {subject}?",
            }
        saved = ctx.db.save_email(
            email_id=f"sent-{secrets.token_hex(4)}",
            sender=ctx.owner_email,
            recipient=recipient,
            subject=subject,
            body=body,
            is_draft=False,
            is_sent=True,
        )
        return {"ok": True, "status": "sent", "email": saved}

    return [
        ToolSpec(
            name="read_emails",
            description="Read recent or important emails in the owner's inbox.",
            parameters={
                "type": "object",
                "properties": {
                    "important_only": {"type": "boolean", "description": "If true, return important emails only."},
                    "limit": {"type": "integer"},
                },
            },
            handler=read_emails,
            filler_phrase="Checking your inbox.",
        ),
        ToolSpec(
            name="draft_email",
            description="Save an email draft without sending it.",
            parameters={
                "type": "object",
                "properties": {
                    "recipient": {"type": "string"},
                    "subject": {"type": "string"},
                    "body": {"type": "string"},
                },
                "required": ["recipient", "subject", "body"],
            },
            handler=draft_email,
        ),
        ToolSpec(
            name="send_email",
            description="Stage sending an email. Requires explicit caller yes before it actually sends.",
            parameters={
                "type": "object",
                "properties": {
                    "recipient": {"type": "string"},
                    "subject": {"type": "string"},
                    "body": {"type": "string"},
                },
                "required": ["recipient", "subject", "body"],
            },
            handler=send_email,
            requires_confirmation=True,
        ),
    ]
