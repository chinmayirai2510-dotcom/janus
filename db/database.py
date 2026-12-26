"""SQLite database wrapper with FTS5 memory search and synthetic workspace seeding."""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class JanusDB:
    def __init__(self, db_path: str | Path = "data/janus.db") -> None:
        self.db_path = Path(db_path)
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self.init_schema()

    def close(self) -> None:
        self._conn.close()

    def init_schema(self) -> None:
        sql = SCHEMA_PATH.read_text(encoding="utf-8")
        self._conn.executescript(sql)
        self._conn.commit()

    def seed_synthetic_data(self, *, workspace_label: str = "dev") -> None:
        """Seed realistic week of meetings, emails, tasks, memories, and a prior call if empty."""
        cur = self._conn.execute("SELECT COUNT(*) FROM calendar_events")
        if cur.fetchone()[0] > 0:
            return

        now = _utc_now()
        base_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        ts = int(time.time())

        def slot(day_offset: int, hour: int, minute: int = 0) -> str:
            return (base_day + timedelta(days=day_offset, hours=hour, minutes=minute)).isoformat()

        if workspace_label == "demo":
            events = [
                ("evt-demo-1", "Board Prep Sync", slot(0, 10, 0), slot(0, 11, 0), "maya@acme.demo,ravi@acme.demo", "Zoom", "Review Q1 runway slide"),
                ("evt-demo-2", "Dentist Appointment", slot(0, 14, 0), slot(0, 15, 0), "", "Downtown Dental", "Routine checkup"),
                ("evt-demo-3", "Design Critique", slot(1, 11, 0), slot(1, 12, 0), "leo@acme.demo", "Room B", "Voice UX flows"),
                ("evt-demo-4", "Investor Coffee — Priya", slot(1, 15, 0), slot(1, 16, 0), "priya@northstar.vc", "Blue Bottle", "Discuss seed extension"),
                ("evt-demo-5", "Team All-Hands", slot(2, 13, 0), slot(2, 14, 0), "all@acme.demo", "Main Hall", "Demo Day preview"),
                ("evt-demo-6", "Focus Block — Deep Work", slot(3, 9, 30), slot(3, 12, 0), "", "Home", "Protect morning"),
            ]
            emails = [
                ("em-demo-1", "priya@northstar.vc", "owner@demo.local", "Follow-up on seed extension deck", "Thanks for sending the metrics. Can we move Thursday's call to Friday morning or confirm our coffee tomorrow at 3 PM?", ts - 3600 * 3, 1, 0, 0),
                ("em-demo-2", "maya@acme.demo", "owner@demo.local", "Q1 Board Deck v3 ready", "Updated the ARR projection and hiring plan. Please review before today's sync.", ts - 3600 * 6, 1, 0, 0),
                ("em-demo-3", "billing@cloudhost.example", "owner@demo.local", "Monthly invoice available", "Your invoice for $0.00 free tier is ready.", ts - 3600 * 24, 0, 0, 0),
            ]
            tasks = [
                ("Send updated board deck to Maya", slot(0, 18, 0), "Include the latency benchmark chart", 0, ts - 7200),
                ("Book flight for San Francisco demo day", slot(2, 17, 0), "Prefer morning departure", 0, ts - 10800),
                ("Draft thank-you note to Priya", slot(1, 19, 0), "Mention customer retention numbers", 0, ts - 3600),
                ("Renew domain name", slot(5, 12, 0), "janusvoice.dev", 1, ts - 86400),
            ]
            memories = [
                ("Priya", "Priya Nair is a partner at Northstar Ventures. She loves developer tools with real-time security stories. She prefers concise 2-slide updates and hates buzzwords. Her daughter's birthday is in January.", "investor,vc,priya,funding", ts - 86400 * 10),
                ("Scheduling rules", "No meetings before 10 AM. Try to keep Friday afternoons clear for deep work. Standard intro calls are 30 minutes.", "calendar,preferences,rules", ts - 86400 * 7),
                ("Q1 hiring plan", "Plan to hire one founding audio engineer and one developer advocate after the seed extension closes.", "hiring,team,q1", ts - 86400 * 4),
                ("Product pitch", "Janus tagline: One number, two faces. Key differentiator is hard server-side tool isolation between stranger and owner.", "janus,pitch,hackathon", ts - 86400 * 2),
            ]
        else:
            events = [
                ("evt-1", "Morning Standup", slot(0, 9, 30), slot(0, 10, 0), "team@example.com", "Meet", "Daily check-in"),
                ("evt-2", "Architecture Review", slot(0, 13, 0), slot(0, 14, 0), "sam@example.com", "Room 2", "Twilio relay latency"),
                ("evt-3", "Product Sync", slot(1, 10, 0), slot(1, 11, 0), "maya@example.com", "Zoom", "Q1 roadmap"),
                ("evt-4", "1:1 with Priya", slot(1, 15, 0), slot(1, 15, 30), "priya@northstar.vc", "Cafe", "Seed extension"),
                ("evt-5", "Sprint Planning", slot(2, 11, 0), slot(2, 12, 30), "team@example.com", "Meet", "Jan 15 milestone"),
                ("evt-6", "Deep Work Block", slot(3, 14, 0), slot(3, 16, 0), "", "Home", "No calls"),
            ]
            emails = [
                ("em-1", "priya@northstar.vc", "alex@example.com", "Re: Twilio Voice AI demo", "Loved the one-number-two-faces concept! Can we chat tomorrow about piloting it with our portfolio founders?", ts - 5400, 1, 0, 0),
                ("em-2", "devpost@twilio.example", "alex@example.com", "Hackathon submission reminder", "Submissions close January 25, 2027 at 5 PM PST. Make sure judges can dial your number.", ts - 18000, 1, 0, 0),
                ("em-3", "sam@example.com", "alex@example.com", "Lunch next week?", "Free Wednesday after 1 PM if you want to grab tacos.", ts - 40000, 0, 0, 0),
            ]
            tasks = [
                ("Finalize Gemini streaming prompt", slot(0, 20, 0), "Keep replies under 2 sentences", 0, ts - 7200),
                ("Record 3-minute YouTube demo", slot(4, 17, 0), "Show live call in first 10 seconds", 0, ts - 10800),
                ("Review Priya's pilot questions", slot(1, 12, 0), "Check tool isolation slide", 0, ts - 3600),
            ]
            memories = [
                ("Priya", "Priya is a partner at Northstar Ventures. She cares deeply about security boundaries and wants to pilot Janus with three portfolio founders. Prefers short bulletless summaries.", "investor,priya,pilot", ts - 86400 * 5),
                ("Travel preference", "Always prefer aisle seats and morning flights when booking travel.", "travel,preferences", ts - 86400 * 14),
                ("Hackathon deadline", "Twilio Voice AI Hackathon deadline is January 25, 2027 at 5 PM PST. Feature-complete target is January 15.", "hackathon,deadline,twilio", ts - 86400 * 3),
                ("Voice style", "Keep owner briefings crisp and spoken-style: lead with urgent items, then booked meetings, then open tasks.", "voice,style,briefing", ts - 86400 * 1),
            ]

        self._conn.executemany(
            "INSERT INTO calendar_events (id, title, start_iso, end_iso, attendees, location, notes) VALUES (?, ?, ?, ?, ?, ?, ?)",
            events,
        )
        self._conn.executemany(
            "INSERT INTO emails (id, sender, recipient, subject, body, received_at, is_important, is_draft, is_sent) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            emails,
        )
        self._conn.executemany(
            "INSERT INTO tasks (title, due_iso, notes, completed, created_at) VALUES (?, ?, ?, ?, ?)",
            tasks,
        )
        self._conn.executemany(
            "INSERT INTO memories (subject, content, tags, created_at) VALUES (?, ?, ?, ?)",
            memories,
        )
        # Seed one unread stranger message so "while you were away" shines immediately.
        self._conn.execute(
            """INSERT INTO messages (call_sid, caller_name, caller_number, reason, message, urgency, created_at, read_by_owner)
               VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
            (
                "CA-seed-001",
                "Jordan Lee",
                "+14155550199",
                "Partnership inquiry",
                "Jordan from Acme Robotics called about integrating Janus into their front-desk line and asked for a callback this week.",
                "high",
                ts - 1800,
            ),
        )
        self._conn.execute(
            """INSERT INTO calls (call_sid, caller_number, face, started_at, ended_at, summary, status)
               VALUES (?, ?, 'stranger', ?, ?, ?, 'completed')""",
            (
                "CA-seed-001",
                "+14155550199",
                ts - 1900,
                ts - 1780,
                "Jordan Lee left a high-priority message about a partnership inquiry.",
            ),
        )
        self._conn.commit()

    # --- Calls ---
    def start_call(self, call_sid: str, caller_number: str, face: str, started_at: int | None = None) -> None:
        ts = int(time.time()) if started_at is None else started_at
        self._conn.execute(
            """INSERT OR IGNORE INTO calls (call_sid, caller_number, face, started_at, status)
               VALUES (?, ?, ?, ?, 'active')""",
            (call_sid, caller_number or "unknown", face, ts),
        )
        self._conn.commit()

    def end_call(
        self,
        call_sid: str,
        *,
        summary: str = "",
        transcript: list[dict[str, Any]] | None = None,
        tokens_used: int = 0,
    ) -> None:
        ts = int(time.time())
        self._conn.execute(
            """UPDATE calls SET ended_at = ?, summary = ?, transcript_json = ?, tokens_used = ?, status = 'completed'
               WHERE call_sid = ?""",
            (ts, summary, json.dumps(transcript or []), tokens_used, call_sid),
        )
        self._conn.commit()

    def get_recent_calls(self, limit: int = 10) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM calls ORDER BY started_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

    # --- Auth attempts ---
    def record_auth_attempt(
        self, *, call_sid: str, caller_number: str, success: bool, matched_face: str, ts: int | None = None
    ) -> None:
        now_ts = int(time.time()) if ts is None else ts
        self._conn.execute(
            "INSERT INTO auth_attempts (call_sid, caller_number, success, matched_face, ts) VALUES (?, ?, ?, ?, ?)",
            (call_sid, caller_number or "unknown", 1 if success else 0, matched_face, now_ts),
        )
        self._conn.commit()

    def count_recent_auth_failures(self, caller_number: str, since_ts: int) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) FROM auth_attempts WHERE caller_number = ? AND success = 0 AND ts >= ?",
            (caller_number, since_ts),
        ).fetchone()
        return int(row[0]) if row else 0

    def count_call_auth_failures(self, call_sid: str) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) FROM auth_attempts WHERE call_sid = ? AND success = 0",
            (call_sid,),
        ).fetchone()
        return int(row[0]) if row else 0

    # --- Messages ---
    def add_message(
        self,
        *,
        call_sid: str,
        caller_name: str,
        caller_number: str,
        reason: str,
        message: str,
        urgency: str = "normal",
    ) -> int:
        urg = urgency if urgency in ("low", "normal", "high") else "normal"
        cur = self._conn.execute(
            """INSERT INTO messages (call_sid, caller_name, caller_number, reason, message, urgency, created_at, read_by_owner)
               VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
            (call_sid, caller_name, caller_number or "unknown", reason, message, urg, int(time.time())),
        )
        self._conn.commit()
        return int(cur.lastrowid)

    def list_messages(self, *, unread_only: bool = False, limit: int = 10) -> list[dict[str, Any]]:
        if unread_only:
            rows = self._conn.execute(
                "SELECT * FROM messages WHERE read_by_owner = 0 ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM messages ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def mark_messages_read(self) -> None:
        self._conn.execute("UPDATE messages SET read_by_owner = 1 WHERE read_by_owner = 0")
        self._conn.commit()

    # --- Bookings ---
    def add_booking(
        self,
        *,
        call_sid: str,
        caller_name: str,
        caller_number: str,
        caller_email: str,
        title: str,
        start_iso: str,
        end_iso: str,
        notes: str = "",
        status: str = "tentative",
    ) -> int:
        st = status if status in ("tentative", "confirmed", "cancelled") else "tentative"
        cur = self._conn.execute(
            """INSERT INTO bookings (call_sid, caller_name, caller_number, caller_email, title, start_iso, end_iso, notes, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (call_sid, caller_name, caller_number or "unknown", caller_email, title, start_iso, end_iso, notes, st, int(time.time())),
        )
        self._conn.commit()
        return int(cur.lastrowid)

    def count_recent_bookings(self, caller_number: str, since_ts: int) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) FROM bookings WHERE caller_number = ? AND created_at >= ? AND status != 'cancelled'",
            (caller_number, since_ts),
        ).fetchone()
        return int(row[0]) if row else 0

    def list_bookings(self, limit: int = 10) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM bookings ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

    # --- Calendar ---
    def list_events(self, *, start_iso: str | None = None, end_iso: str | None = None) -> list[dict[str, Any]]:
        query = "SELECT * FROM calendar_events WHERE status != 'cancelled'"
        params: list[Any] = []
        if start_iso:
            query += " AND end_iso > ?"
            params.append(start_iso)
        if end_iso:
            query += " AND start_iso < ?"
            params.append(end_iso)
        query += " ORDER BY start_iso ASC"
        rows = self._conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]

    def create_event(
        self,
        *,
        event_id: str,
        title: str,
        start_iso: str,
        end_iso: str,
        attendees: str = "",
        location: str = "",
        notes: str = "",
        status: str = "confirmed",
    ) -> dict[str, Any]:
        self._conn.execute(
            """INSERT INTO calendar_events (id, title, start_iso, end_iso, attendees, location, notes, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (event_id, title, start_iso, end_iso, attendees, location, notes, status),
        )
        self._conn.commit()
        return {"id": event_id, "title": title, "start_iso": start_iso, "end_iso": end_iso, "attendees": attendees, "location": location, "notes": notes, "status": status}

    def move_event(self, event_id: str, new_start_iso: str, new_end_iso: str) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT * FROM calendar_events WHERE id = ?", (event_id,)).fetchone()
        if not row:
            return None
        self._conn.execute(
            "UPDATE calendar_events SET start_iso = ?, end_iso = ? WHERE id = ?",
            (new_start_iso, new_end_iso, event_id),
        )
        self._conn.commit()
        updated = dict(row)
        updated["start_iso"] = new_start_iso
        updated["end_iso"] = new_end_iso
        return updated

    def delete_event(self, event_id: str) -> bool:
        cur = self._conn.execute("DELETE FROM calendar_events WHERE id = ?", (event_id,))
        self._conn.commit()
        return cur.rowcount > 0

    def get_event_by_id(self, event_id: str) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT * FROM calendar_events WHERE id = ?", (event_id,)).fetchone()
        return dict(row) if row else None

    def update_booking_status(self, booking_id: int, status: str) -> dict[str, Any] | None:
        if status not in ("tentative", "confirmed", "cancelled"):
            return None
        row = self._conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
        if not row:
            return None
        self._conn.execute("UPDATE bookings SET status = ? WHERE id = ?", (status, booking_id))
        self._conn.commit()
        out = dict(row)
        out["status"] = status
        return out

    # --- Emails ---
    def list_emails(self, *, important_only: bool = False, limit: int = 10) -> list[dict[str, Any]]:
        if important_only:
            rows = self._conn.execute(
                "SELECT * FROM emails WHERE is_important = 1 AND is_sent = 0 ORDER BY received_at DESC LIMIT ?", (limit,)
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM emails WHERE is_sent = 0 ORDER BY received_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def search_emails(self, query: str, limit: int = 8) -> list[dict[str, Any]]:
        pattern = f"%{query.strip()}%"
        rows = self._conn.execute(
            """SELECT * FROM emails
               WHERE (sender LIKE ? OR subject LIKE ? OR body LIKE ?)
               ORDER BY received_at DESC LIMIT ?""",
            (pattern, pattern, pattern, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_email_by_id(self, email_id: str) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT * FROM emails WHERE id = ?", (email_id,)).fetchone()
        return dict(row) if row else None

    def save_email(
        self,
        *,
        email_id: str,
        sender: str,
        recipient: str,
        subject: str,
        body: str,
        is_draft: bool = False,
        is_sent: bool = False,
    ) -> dict[str, Any]:
        ts = int(time.time())
        self._conn.execute(
            """INSERT OR REPLACE INTO emails (id, sender, recipient, subject, body, received_at, is_important, is_draft, is_sent)
               VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)""",
            (email_id, sender, recipient, subject, body, ts, 1 if is_draft else 0, 1 if is_sent else 0),
        )
        self._conn.commit()
        return {"id": email_id, "sender": sender, "recipient": recipient, "subject": subject, "body": body, "is_draft": is_draft, "is_sent": is_sent}

    # --- Tasks ---
    def list_tasks(self, *, include_completed: bool = False) -> list[dict[str, Any]]:
        if include_completed:
            rows = self._conn.execute("SELECT * FROM tasks ORDER BY completed ASC, id DESC").fetchall()
        else:
            rows = self._conn.execute("SELECT * FROM tasks WHERE completed = 0 ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]

    def add_task(self, title: str, due_iso: str = "", notes: str = "") -> dict[str, Any]:
        ts = int(time.time())
        cur = self._conn.execute(
            "INSERT INTO tasks (title, due_iso, notes, completed, created_at) VALUES (?, ?, ?, 0, ?)",
            (title, due_iso, notes, ts),
        )
        self._conn.commit()
        return {"id": int(cur.lastrowid), "title": title, "due_iso": due_iso, "notes": notes, "completed": 0}

    def complete_task(self, task_id: int) -> bool:
        cur = self._conn.execute("UPDATE tasks SET completed = 1 WHERE id = ?", (task_id,))
        self._conn.commit()
        return cur.rowcount > 0

    def delete_task(self, task_id: int) -> bool:
        cur = self._conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        self._conn.commit()
        return cur.rowcount > 0

    # --- Memories (FTS5) ---
    def add_memory(self, subject: str, content: str, tags: str = "") -> int:
        cur = self._conn.execute(
            "INSERT INTO memories (subject, content, tags, created_at) VALUES (?, ?, ?, ?)",
            (subject, content, tags, int(time.time())),
        )
        self._conn.commit()
        return int(cur.lastrowid)

    def list_memories(self, limit: int = 10) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT id, subject, content, tags, created_at FROM memories ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    def delete_memory(self, memory_id: int) -> bool:
        cur = self._conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        self._conn.commit()
        return cur.rowcount > 0

    # --- Owner Settings / Scheduling Rules ---
    def set_owner_setting(self, key: str, value: str) -> dict[str, Any]:
        ts = int(time.time())
        self._conn.execute(
            """INSERT INTO owner_settings (key, value, updated_at) VALUES (?, ?, ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at""",
            (key.strip().lower(), value.strip(), ts),
        )
        self._conn.commit()
        return {"key": key.strip().lower(), "value": value.strip(), "updated_at": ts}

    def get_owner_setting(self, key: str) -> str | None:
        row = self._conn.execute(
            "SELECT value FROM owner_settings WHERE key = ?", (key.strip().lower(),)
        ).fetchone()
        return str(row[0]) if row else None

    def list_owner_settings(self) -> list[dict[str, Any]]:
        rows = self._conn.execute("SELECT key, value, updated_at FROM owner_settings ORDER BY key ASC").fetchall()
        return [dict(r) for r in rows]

    # --- Multi-tenant Workspaces ---
    def create_workspace(
        self,
        *,
        workspace_id: str,
        owner_name: str,
        owner_email: str,
        timezone_name: str,
        passcode_hash: str,
    ) -> dict[str, Any]:
        ts = int(time.time())
        self._conn.execute(
            """INSERT INTO workspaces (id, owner_name, owner_email, timezone, passcode_hash, google_token_encrypted, created_at)
               VALUES (?, ?, ?, ?, ?, '', ?)""",
            (workspace_id, owner_name.strip(), owner_email.strip(), timezone_name.strip() or "UTC", passcode_hash, ts),
        )
        self._conn.commit()
        return {
            "id": workspace_id,
            "owner_name": owner_name.strip(),
            "owner_email": owner_email.strip(),
            "timezone": timezone_name.strip() or "UTC",
            "google_connected": False,
            "created_at": ts,
        }

    def get_workspace(self, workspace_id: str) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT * FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
        return dict(row) if row else None

    def list_workspaces(self, *, include_secrets: bool = False) -> list[dict[str, Any]]:
        rows = self._conn.execute("SELECT * FROM workspaces ORDER BY created_at DESC").fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            if include_secrets:
                out.append(d)
            else:
                out.append(
                    {
                        "id": d["id"],
                        "owner_name": d["owner_name"],
                        "owner_email": d["owner_email"],
                        "timezone": d["timezone"],
                        "google_connected": bool(d.get("google_token_encrypted")),
                        "created_at": d["created_at"],
                    }
                )
        return out

    def set_workspace_google_token(self, workspace_id: str, encrypted_token: str) -> bool:
        cur = self._conn.execute(
            "UPDATE workspaces SET google_token_encrypted = ? WHERE id = ?",
            (encrypted_token, workspace_id),
        )
        self._conn.commit()
        return cur.rowcount > 0

    def search_memories(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        tokens = [t for t in "".join(ch if ch.isalnum() else " " for ch in query).split() if t]
        if not tokens:
            rows = self._conn.execute(
                "SELECT id, subject, content, tags, created_at FROM memories ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]
        fts_query = " OR ".join(tokens)
        rows = self._conn.execute(
            """SELECT m.id, m.subject, m.content, m.tags, m.created_at
               FROM memories_fts f
               JOIN memories m ON m.id = f.rowid
               WHERE memories_fts MATCH ?
               ORDER BY rank
               LIMIT ?""",
            (fts_query, limit),
        ).fetchall()
        return [dict(r) for r in rows]
