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

DEFAULT_EXTERNAL_DIR = Path.home() / ".janus"
DEFAULT_CREDENTIALS_PATH = DEFAULT_EXTERNAL_DIR / "credentials.json"
DEFAULT_TOKEN_PATH = DEFAULT_EXTERNAL_DIR / "google_token.json"


def resolve_google_paths(credentials_path: str = "", token_path: str = "") -> tuple[Path, Path]:
    creds = Path(credentials_path).expanduser() if credentials_path else DEFAULT_CREDENTIALS_PATH
    token = Path(token_path).expanduser() if token_path else DEFAULT_TOKEN_PATH
    return creds, token


def load_google_credentials(*, credentials_path: str = "", token_path: str = ""):
    """Load and refresh stored OAuth2 user credentials without opening a browser."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    _, tok_path = resolve_google_paths(credentials_path, token_path)
    if not tok_path.exists():
        raise FileNotFoundError(
            f"Google OAuth token not found at {tok_path}. Run: uv run python scripts/google_oauth.py"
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
