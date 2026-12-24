"""Pre-publish secrets scanner for git-tracked files.

Usage:
    uv run python scripts/secrets_scan.py
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

PATTERNS = [
    ("google_api_key", re.compile(r"AIza[0-9A-Za-z\-_]{30,}")),
    ("google_aq_key", re.compile(r"AQ\.[0-9A-Za-z\-_]{30,}")),
    ("twilio_sid", re.compile(r"\bAC[0-9a-fA-F]{32}\b")),
    ("groq_key", re.compile(r"\bgsk_[0-9A-Za-z]{25,}\b")),
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
]


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    out = subprocess.check_output(["git", "ls-files"], cwd=root, text=True)
    files = [f.strip() for f in out.splitlines() if f.strip()]
    findings: list[str] = []

    for rel in files:
        if rel == ".env" or rel.endswith(".pem") or rel.endswith(".key") or rel.endswith("google_token.json"):
            findings.append(f"[FORBIDDEN FILE TRACKED] {rel}")
            continue
        p = root / rel
        if not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for label, rx in PATTERNS:
            if rx.search(text):
                findings.append(f"[SECRET PATTERN: {label}] {rel}")

    if findings:
        print("SECRETS SCAN FAILED:")
        for f in findings:
            print("  " + f)
        return 1
    print(f"[OK] Secrets scan passed across {len(files)} tracked files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
