"""Gmail tools (owner-only). Uses fake SQLite adapter unless USE_REAL_GOOGLE=true."""

from __future__ import annotations

import secrets
from typing import Any

from tools.base import ToolContext, ToolSpec


def build_owner_gmail_tools(ctx: ToolContext) -> list[ToolSpec]:
    def read_emails(important_only: bool = True, limit: int = 5) -> dict[str, Any]:
        gsvcs = ctx.extra.get("google_services")
        if gsvcs is not None:
            from tools.google_adapters import google_list_emails

            q = "is:important" if important_only else "in:inbox"
            return {"ok": True, "source": "gmail", "emails": google_list_emails(gsvcs, query=q, limit=limit)}
        emails = ctx.db.list_emails(important_only=bool(important_only), limit=max(1, min(int(limit), 10)))
        return {"ok": True, "emails": emails}

    def draft_email(recipient: str, subject: str, body: str) -> dict[str, Any]:
        gsvcs = ctx.extra.get("google_services")
        if gsvcs is not None:
            from tools.google_adapters import google_draft_email

            saved = google_draft_email(gsvcs, recipient=recipient, subject=subject, body=body)
            return {"ok": True, "status": "draft_saved", "source": "gmail", "draft": saved}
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

    def search_emails(query: str, limit: int = 5) -> dict[str, Any]:
        gsvcs = ctx.extra.get("google_services")
        if gsvcs is not None:
            from tools.google_adapters import google_list_emails

            return {"ok": True, "source": "gmail", "emails": google_list_emails(gsvcs, query=query, limit=limit)}
        emails = ctx.db.search_emails(query=query, limit=max(1, min(int(limit), 10)))
        return {"ok": True, "emails": emails}

    def find_contact_email(name: str) -> dict[str, Any]:
        """Search Gmail history, memories, and recent bookings to find a person's email address."""
        import re

        q = name.strip()
        matches: list[dict[str, str]] = []
        seen: set[str] = set()
        email_rx = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")

        def _add(source: str, label: str, addr: str) -> None:
            key = addr.lower()
            if key not in seen:
                seen.add(key)
                matches.append({"email": addr, "label": label, "source": source})

        gsvcs = ctx.extra.get("google_services")
        if gsvcs is not None:
            from tools.google_adapters import google_list_emails

            for em in google_list_emails(gsvcs, query=q, limit=6):
                sender = em.get("sender", "")
                for addr in email_rx.findall(sender):
                    _add("gmail", sender, addr)

        for em in ctx.db.search_emails(query=q, limit=5):
            for field_name in ("sender", "recipient"):
                val = str(em.get(field_name, ""))
                for addr in email_rx.findall(val):
                    _add("local_emails", val, addr)

        for b in ctx.db.list_bookings(limit=10):
            if q.lower() in str(b.get("caller_name", "")).lower() and b.get("caller_email"):
                _add("bookings", b["caller_name"], b["caller_email"])

        for m in ctx.db.search_memories(query=q, limit=5):
            for addr in email_rx.findall(str(m.get("content", ""))):
                _add("memories", m["subject"], addr)

        return {"ok": True, "query": q, "matches": matches[:5]}

    def reply_email(email_id: str, body: str) -> dict[str, Any]:
        original = ctx.db.get_email_by_id(email_id)
        if not original:
            return {"ok": False, "error": "email_not_found", "message": "I couldn't find that email."}
        subject = original["subject"] if original["subject"].lower().startswith("re:") else f"Re: {original['subject']}"
        return send_email(recipient=original["sender"], subject=subject, body=body)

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
            name="search_emails",
            description="Search emails by sender, subject, or body text.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "limit": {"type": "integer"},
                },
                "required": ["query"],
            },
            handler=search_emails,
            filler_phrase="Searching your email.",
        ),
        ToolSpec(
            name="find_contact_email",
            description="Look up a person's saved email address across Gmail history, memories, and recent bookings before asking the owner to spell it.",
            parameters={
                "type": "object",
                "properties": {"name": {"type": "string", "description": "Person's first or full name."}},
                "required": ["name"],
            },
            handler=find_contact_email,
            filler_phrase="Looking up that email address.",
        ),
        ToolSpec(
            name="reply_email",
            description="Stage a reply to an existing email by ID. Requires explicit caller yes before sending.",
            parameters={
                "type": "object",
                "properties": {
                    "email_id": {"type": "string"},
                    "body": {"type": "string"},
                },
                "required": ["email_id", "body"],
            },
            handler=reply_email,
            requires_confirmation=True,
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
