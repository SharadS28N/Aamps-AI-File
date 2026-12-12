#!/usr/bin/env python3
"""
Jarvis Agentic Activity Engine — Full CRUD, Autonomous Email Monitor & Code Sharing.
Self-contained, zero hardcoded credentials, portable across Linux / Windows / macOS.
"""

import datetime
import json
import os
import re
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.exists("/srv/company-storage/data"):
    DATA_DIR = "/srv/company-storage/data"
else:
    DATA_DIR = os.path.join(ROOT_DIR, "data")

DB_PATH = os.path.join(DATA_DIR, "jarvis_activity.db")
SHARED_CODE_DIR = os.path.join(DATA_DIR, "shared_code")
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(SHARED_CODE_DIR, exist_ok=True)

_DB_LOCK = threading.RLock()
_MONITOR_STARTED = False


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(DB_PATH, timeout=5.0)
    c.row_factory = sqlite3.Row
    return c


def init_db() -> None:
    with _DB_LOCK, _conn() as c:
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT DEFAULT '',
                location TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                source TEXT DEFAULT 'manual',
                created_at TEXT NOT NULL
            )
            """
        )
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS processed_emails (
                msg_uid TEXT PRIMARY KEY,
                subject TEXT,
                processed_at TEXT
            )
            """
        )
        c.commit()


init_db()


# ---------------------------------------------------------
# Events / Meetings Schedule Full CRUD
# ---------------------------------------------------------

def create_event(
    title: str,
    start_time: str,
    end_time: str = "",
    location: str = "",
    notes: str = "",
    source: str = "manual",
) -> Dict[str, Any]:
    now = datetime.datetime.now().isoformat(timespec="seconds")
    with _DB_LOCK, _conn() as c:
        cur = c.execute(
            "INSERT INTO events (title, start_time, end_time, location, notes, source, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (title.strip(), start_time.strip(), end_time.strip(), location.strip(), notes.strip(), source, now),
        )
        c.commit()
        row = c.execute("SELECT * FROM events WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row) if row else {}


def list_events(limit: int = 50) -> List[Dict[str, Any]]:
    with _DB_LOCK, _conn() as c:
        rows = c.execute("SELECT * FROM events ORDER BY start_time ASC, id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def update_event(event_id: int, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    allowed = ("title", "start_time", "end_time", "location", "notes")
    fields = [(k, str(updates[k]).strip()) for k in allowed if k in updates and updates[k] is not None]
    if not fields:
        return None
    sql = "UPDATE events SET " + ", ".join(f"{k} = ?" for k, _ in fields) + " WHERE id = ?"
    vals = [v for _, v in fields] + [int(event_id)]
    with _DB_LOCK, _conn() as c:
        c.execute(sql, vals)
        c.commit()
        row = c.execute("SELECT * FROM events WHERE id = ?", (int(event_id),)).fetchone()
    return dict(row) if row else None


def delete_event(event_id: int) -> bool:
    with _DB_LOCK, _conn() as c:
        cur = c.execute("DELETE FROM events WHERE id = ?", (int(event_id),))
        c.commit()
        return cur.rowcount > 0


# ---------------------------------------------------------
# Write Code & Share to Laptop (Downloadable over LAN/Tailscale)
# ---------------------------------------------------------

def _safe_filename(name: str) -> str:
    clean = os.path.basename((name or "snippet.py").strip())
    clean = re.sub(r"[^a-zA-Z0-9._-]", "_", clean)
    return clean or f"snippet_{int(time.time())}.txt"


def write_and_share_code(filename: str, content: str, base_url: str = "") -> Dict[str, Any]:
    safe = _safe_filename(filename)
    full_path = os.path.join(SHARED_CODE_DIR, safe)
    with open(full_path, "w", encoding="utf-8") as f:
        f.write(content)
    url = f"{base_url.rstrip('/')}/api/files/{safe}" if base_url else f"/api/files/{safe}"
    return {
        "filename": safe,
        "bytes": len(content.encode("utf-8")),
        "download_url": url,
        "saved_at": datetime.datetime.now().isoformat(timespec="seconds"),
    }


def list_shared_files() -> List[Dict[str, Any]]:
    items = []
    if not os.path.exists(SHARED_CODE_DIR):
        return items
    for name in sorted(os.listdir(SHARED_CODE_DIR)):
        p = os.path.join(SHARED_CODE_DIR, name)
        if os.path.isfile(p):
            st = os.stat(p)
            items.append({
                "filename": name,
                "bytes": st.st_size,
                "download_url": f"/api/files/{name}",
                "modified_at": datetime.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
            })
    return items


# ---------------------------------------------------------
# Autonomous Email -> Event / Reminder Scanner
# ---------------------------------------------------------

_EVENT_KEYWORDS = re.compile(
    r"\b(meeting|invite|invitation|schedule|scheduled|deadline|seminar|webinar|workshop|interview|call|zoom|teams|google meet|agenda|appointment|tomorrow|urgent|reminder)\b",
    re.IGNORECASE,
)
_TIME_RE = re.compile(r"\b(\d{1,2}:\d{2}\s*(?:am|pm)?|\d{1,2}\s*(?:am|pm))\b", re.IGNORECASE)
_DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2}|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}(?:,?\s+20\d{2})?|today|tomorrow)\b", re.IGNORECASE)


def scan_inbox_for_events(limit: int = 8) -> List[Dict[str, Any]]:
    """Inspect unread IMAP emails and automatically schedule important meetings/events + reminders."""
    email_cfg_path = os.path.expanduser("~/.openjarvis/email.json")
    if not os.path.exists(email_cfg_path):
        return []
    created: List[Dict[str, Any]] = []
    try:
        with open(email_cfg_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        user = cfg.get("email")
        password = cfg.get("app_password") or cfg.get("password")
        server = cfg.get("imap_server", "imap.gmail.com")
        port = int(cfg.get("imap_port", 993))
        if not user or not password:
            return []

        import email as pyemail
        import imaplib
        from email.header import decode_header

        mail = imaplib.IMAP4_SSL(server, port, timeout=10)
        mail.login(user, password)
        mail.select("INBOX", readonly=True)
        _, messages = mail.search(None, "UNSEEN")
        ids = (messages[0].split() if messages and messages[0] else [])[-limit:]

        for msg_id in ids:
            uid = msg_id.decode("utf-8", "ignore")
            with _DB_LOCK, _conn() as c:
                exists = c.execute("SELECT 1 FROM processed_emails WHERE msg_uid = ?", (uid,)).fetchone()
            if exists:
                continue

            res, data = mail.fetch(msg_id, "(RFC822)")
            if res != "OK" or not data or not isinstance(data[0], tuple):
                continue
            msg = pyemail.message_from_bytes(data[0][1])
            subj_raw, enc = decode_header(msg.get("Subject", "(No Subject)"))[0]
            subject = subj_raw.decode(enc or "utf-8", errors="replace") if isinstance(subj_raw, bytes) else str(subj_raw)
            sender = msg.get("From", "Unknown")

            body_text = ""
            if msg.is_multipart():
                for part in msg.walk():
                    if part.get_content_type() == "text/plain":
                        payload = part.get_payload(decode=True)
                        if payload:
                            body_text += payload.decode("utf-8", errors="ignore") + "\n"
            else:
                payload = msg.get_payload(decode=True)
                if payload:
                    body_text = payload.decode("utf-8", errors="ignore")

            combined = f"{subject}\n{body_text[:1500]}"
            if _EVENT_KEYWORDS.search(combined):
                d_match = _DATE_RE.search(combined)
                t_match = _TIME_RE.search(combined)
                when_str = " ".join(x for x in (d_match.group(1) if d_match else "upcoming", t_match.group(1) if t_match else "") if x).strip()
                ev = create_event(
                    title=subject[:100],
                    start_time=when_str or datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                    notes=f"Auto-scheduled from email by {sender}. {body_text[:220].strip()}",
                    source="email_monitor",
                )
                created.append(ev)
                try:
                    import hardware_control as hc
                    hc.add_reminder(f"Email event: {subject[:80]}", when_str or "soon")
                except Exception:
                    pass

            with _DB_LOCK, _conn() as c:
                c.execute(
                    "INSERT OR REPLACE INTO processed_emails (msg_uid, subject, processed_at) VALUES (?, ?, ?)",
                    (uid, subject[:120], datetime.datetime.now().isoformat(timespec="seconds")),
                )
                c.commit()
        mail.logout()
    except Exception:
        pass
    return created


def start_email_monitor(interval_sec: int = 300) -> None:
    """Start background daemon that watches inbox and auto-schedules important meetings/events."""
    global _MONITOR_STARTED
    if _MONITOR_STARTED:
        return
    _MONITOR_STARTED = True

    def _worker():
        time.sleep(20)
        while True:
            try:
                scan_inbox_for_events(limit=8)
            except Exception:
                pass
            time.sleep(max(60, interval_sec))

    t = threading.Thread(target=_worker, daemon=True, name="jarvis-email-monitor")
    t.start()


def get_email_config_status() -> Dict[str, Any]:
    path = os.path.expanduser("~/.openjarvis/email.json")
    if not os.path.exists(path):
        return {"configured": False, "email": ""}
    try:
        with open(path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        addr = cfg.get("email", "")
        return {"configured": bool(addr and (cfg.get("app_password") or cfg.get("password"))), "email": addr}
    except Exception:
        return {"configured": False, "email": ""}
