"""One-time Google OAuth2 authorization helper for JANUS (Phase 3).

Stores credentials and refresh token outside the repo in ~/.janus/ by default.
Usage:
    uv sync --extra google
    uv run python scripts/google_oauth.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.config import get_settings
from tools.google_adapters import GOOGLE_SCOPES, resolve_google_paths


def main() -> int:
    settings = get_settings()
    creds_path, token_path = resolve_google_paths(
        settings.google_credentials_path, settings.google_token_path
    )
    if not creds_path.exists():
        print(f"[ERROR] Missing OAuth client file: {creds_path}")
        print("Follow the Phase 3 steps in USER_TODO.md to download credentials.json there.")
        return 1

    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        print("[ERROR] Google packages not installed. Run: uv sync --extra google")
        return 1

    flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), GOOGLE_SCOPES)
    creds = flow.run_local_server(port=0)
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(creds.to_json(), encoding="utf-8")
    print(f"[OK] Saved Google OAuth token outside repo at: {token_path}")
    print("Set USE_REAL_GOOGLE=true in .env when you are ready to switch from fake adapters.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
