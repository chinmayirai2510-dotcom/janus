"""Phase 3: Real Google Workspace adapters (Calendar, Gmail, Tasks) with minimum OAuth scopes.

Disabled by default (`USE_REAL_GOOGLE=false`). Token files are stored outside the repo
(`~/.janus/google_token.json` unless overridden via GOOGLE_TOKEN_PATH).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

# Minimum scopes required for Calendar, Gmail (read + compose + send), and Tasks
GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/tasks",
]

# Web multi-tenant OAuth scopes (adds Google Contacts read-only)
GOOGLE_WEB_SCOPES = GOOGLE_SCOPES + [
    "https://www.googleapis.com/auth/contacts.readonly",
]

DEFAULT_EXTERNAL_DIR = Path.home() / ".janus"
DEFAULT_CREDENTIALS_PATH = DEFAULT_EXTERNAL_DIR / "credentials.json"
DEFAULT_TOKEN_PATH = DEFAULT_EXTERNAL_DIR / "google_token.json"


def resolve_google_paths(credentials_path: str = "", token_path: str = "") -> tuple[Path, Path]:
    creds = Path(credentials_path).expanduser() if credentials_path else DEFAULT_CREDENTIALS_PATH
    token = Path(token_path).expanduser() if token_path else DEFAULT_TOKEN_PATH
    return creds, token


def load_google_credentials(*, credentials_path: str = "", token_path: str = ""):
    """Load and refresh stored OAuth2 user credentials without opening a browser.

    Supports:
    1. `GOOGLE_TOKEN_JSON` env var (recommended for cloud hosts like Render).
    2. Raw JSON pasted into `GOOGLE_TOKEN_PATH` (defensive fallback).
    3. File path on disk (`token_path` or `~/.janus/google_token.json`).
    """
    import json
    import os
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    env_token = os.environ.get("GOOGLE_TOKEN_JSON", "").strip()
    if not env_token and token_path and token_path.strip().startswith("{"):
        env_token = token_path.strip()

    if env_token:
        creds = Credentials.from_authorized_user_info(json.loads(env_token), GOOGLE_SCOPES)
        if not creds.valid and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        return creds

    _, tok_path = resolve_google_paths(credentials_path, token_path)
    if not tok_path.exists():
        raise FileNotFoundError(
            "Google OAuth token not found. Set GOOGLE_TOKEN_JSON on Render or run: uv run python scripts/google_oauth.py"
        )
    creds = Credentials.from_authorized_user_file(str(tok_path), GOOGLE_SCOPES)
    if not creds.valid:
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            tok_path.parent.mkdir(parents=True, exist_ok=True)
            tok_path.write_text(creds.to_json(), encoding="utf-8")
        else:
            raise RuntimeError("Google OAuth token is invalid. Re-run scripts/google_oauth.py.")
    return creds


def build_google_services(*, credentials_path: str = "", token_path: str = "") -> dict[str, Any]:
    """Return initialized Calendar, Gmail, and Tasks discovery clients."""
    from googleapiclient.discovery import build

    creds = load_google_credentials(credentials_path=credentials_path, token_path=token_path)
    return {
        "calendar": build("calendar", "v3", credentials=creds, cache_discovery=False),
        "gmail": build("gmail", "v1", credentials=creds, cache_discovery=False),
        "tasks": build("tasks", "v1", credentials=creds, cache_discovery=False),
    }


def build_google_services_from_token_json(token_json: str) -> dict[str, Any]:
    """Build per-workspace Calendar, Gmail, Tasks, and Contacts clients from a decrypted token JSON string."""
    import json
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    creds = Credentials.from_authorized_user_info(json.loads(token_json))
    if not creds.valid and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    return {
        "calendar": build("calendar", "v3", credentials=creds, cache_discovery=False),
        "gmail": build("gmail", "v1", credentials=creds, cache_discovery=False),
        "tasks": build("tasks", "v1", credentials=creds, cache_discovery=False),
        "people": build("people", "v1", credentials=creds, cache_discovery=False),
    }


def google_integration_status(*, use_real_google: bool, credentials_path: str = "", token_path: str = "") -> dict[str, Any]:
    creds_path, tok_path = resolve_google_paths(credentials_path, token_path)
    return {
        "use_real_google": bool(use_real_google),
        "credentials_present": creds_path.exists(),
        "token_present": tok_path.exists(),
        "credentials_path": str(creds_path),
        "token_path": str(tok_path),
        "scopes": GOOGLE_SCOPES,
    }


def _rfc2822_base64(*, recipient: str, subject: str, body: str) -> str:
    import base64
    from email.message import EmailMessage

    msg = EmailMessage()
    msg["To"] = recipient
    msg["Subject"] = subject
    msg.set_content(body)
    return base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")


def google_send_email(svcs: dict[str, Any], *, recipient: str, subject: str, body: str) -> dict[str, Any]:
    raw = _rfc2822_base64(recipient=recipient, subject=subject, body=body)
    sent = svcs["gmail"].users().messages().send(userId="me", body={"raw": raw}).execute()
    return {"id": sent.get("id", ""), "recipient": recipient, "subject": subject, "body": body, "is_sent": True}


def google_draft_email(svcs: dict[str, Any], *, recipient: str, subject: str, body: str) -> dict[str, Any]:
    raw = _rfc2822_base64(recipient=recipient, subject=subject, body=body)
    draft = svcs["gmail"].users().drafts().create(userId="me", body={"message": {"raw": raw}}).execute()
    return {"id": draft.get("id", ""), "recipient": recipient, "subject": subject, "body": body, "is_draft": True}


def google_list_emails(svcs: dict[str, Any], *, query: str = "", limit: int = 5) -> list[dict[str, Any]]:
    res = svcs["gmail"].users().messages().list(userId="me", q=query, maxResults=max(1, min(int(limit), 10))).execute()
    items: list[dict[str, Any]] = []
    for ref in res.get("messages") or []:
        m = (
            svcs["gmail"]
            .users()
            .messages()
            .get(userId="me", id=ref["id"], format="metadata", metadataHeaders=["From", "Subject"])
            .execute()
        )
        headers = {h["name"].lower(): h["value"] for h in m.get("payload", {}).get("headers", [])}
        items.append(
            {
                "id": m.get("id", ""),
                "sender": headers.get("from", ""),
                "subject": headers.get("subject", "(no subject)"),
                "body": m.get("snippet", ""),
            }
        )
    return items


def google_list_events(svcs: dict[str, Any], *, time_min: str, time_max: str, max_results: int = 15) -> list[dict[str, Any]]:
    res = (
        svcs["calendar"]
        .events()
        .list(
            calendarId="primary",
            timeMin=time_min,
            timeMax=time_max,
            singleEvents=True,
            orderBy="startTime",
            maxResults=max_results,
        )
        .execute()
    )
    out: list[dict[str, Any]] = []
    for ev in res.get("items") or []:
        start = ev.get("start", {})
        end = ev.get("end", {})
        out.append(
            {
                "id": ev.get("id", ""),
                "title": ev.get("summary", "(busy)"),
                "start_iso": start.get("dateTime") or start.get("date", ""),
                "end_iso": end.get("dateTime") or end.get("date", ""),
                "attendees": ", ".join(a.get("email", "") for a in ev.get("attendees") or []),
                "location": ev.get("location", ""),
                "notes": ev.get("description", ""),
            }
        )
    return out


def google_create_event(
    svcs: dict[str, Any],
    *,
    title: str,
    start_iso: str,
    end_iso: str,
    attendees: str = "",
    notes: str = "",
    timezone_name: str = "UTC",
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "summary": title,
        "description": notes,
        "start": {"dateTime": start_iso, "timeZone": timezone_name},
        "end": {"dateTime": end_iso, "timeZone": timezone_name},
    }
    att_list = [{"email": e.strip()} for e in attendees.split(",") if e.strip()]
    if att_list:
        body["attendees"] = att_list
    created = svcs["calendar"].events().insert(calendarId="primary", body=body).execute()
    return {
        "id": created.get("id", ""),
        "title": created.get("summary", title),
        "start_iso": created.get("start", {}).get("dateTime", start_iso),
        "end_iso": created.get("end", {}).get("dateTime", end_iso),
        "html_link": created.get("htmlLink", ""),
    }


def google_delete_event(svcs: dict[str, Any], *, event_id: str) -> bool:
    svcs["calendar"].events().delete(calendarId="primary", eventId=event_id).execute()
    return True


def google_move_event(
    svcs: dict[str, Any],
    *,
    event_id: str,
    new_start_iso: str,
    new_end_iso: str,
    timezone_name: str = "UTC",
) -> dict[str, Any]:
    body = {
        "start": {"dateTime": new_start_iso, "timeZone": timezone_name},
        "end": {"dateTime": new_end_iso, "timeZone": timezone_name},
    }
    updated = svcs["calendar"].events().patch(calendarId="primary", eventId=event_id, body=body).execute()
    return {
        "id": updated.get("id", event_id),
        "title": updated.get("summary", ""),
        "start_iso": updated.get("start", {}).get("dateTime", new_start_iso),
        "end_iso": updated.get("end", {}).get("dateTime", new_end_iso),
    }


def google_complete_task(svcs: dict[str, Any], *, task_id: str) -> dict[str, Any]:
    updated = svcs["tasks"].tasks().patch(tasklist="@default", task=task_id, body={"status": "completed"}).execute()
    return {"id": updated.get("id", task_id), "status": updated.get("status", "completed")}


def google_list_tasks(svcs: dict[str, Any], *, include_completed: bool = False) -> list[dict[str, Any]]:
    res = svcs["tasks"].tasks().list(tasklist="@default", showCompleted=bool(include_completed), maxResults=20).execute()
    return [
        {
            "id": t.get("id", ""),
            "title": t.get("title", ""),
            "due_iso": t.get("due", ""),
            "notes": t.get("notes", ""),
            "completed": t.get("status") == "completed",
        }
        for t in res.get("items") or []
    ]


def google_add_task(svcs: dict[str, Any], *, title: str, due_iso: str = "", notes: str = "") -> dict[str, Any]:
    body: dict[str, Any] = {"title": title, "notes": notes}
    if due_iso:
        body["due"] = due_iso
    t = svcs["tasks"].tasks().insert(tasklist="@default", body=body).execute()
    return {"id": t.get("id", ""), "title": t.get("title", title), "due_iso": t.get("due", ""), "completed": False}
