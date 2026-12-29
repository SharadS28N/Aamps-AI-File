#!/usr/bin/env python3
"""
OpenUltron Capabilities Module for JARVIS.

Integrates the high-value autonomous capabilities inspired by OpenUltron in a lean,
privacy-respecting, SQLite-backed module tailored for Debian Linux / Windows portability:
  1. Proactive Approval Queue (trivial / low / medium / high tiers + remembered decisions)
  2. Morning Digest / Daily Briefing (email + calendar + reminders + weather + news, zero hallucination)
  3. Notebook / Notes Manager (local Markdown notes in ~/jarvis_notes + search/CRUD)
  4. Owner Voice ID Hook (optional WeSpeaker ResNet34 ONNX via existing onnxruntime)
  5. PC Care & Self-Maintenance (disk/temp cache audit, safe cleanup, startup apps, top processes, apt update check)
  6. Audio Input/Output Device Switcher (PipeWire wpctl / pactl)
  7. Clipboard Read / Write (wl-paste/wl-copy/xclip)
  8. Phone Link Pairing Key (0600 ~/.openjarvis/phone.key + QR payload)
  9. Directory / Project Builder & Share Helpers
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

CONFIG_DIR = Path(os.environ.get("OPENJARVIS_HOME", str(Path.home() / ".openjarvis")))
APPROVAL_DB = CONFIG_DIR / "jarvis_approvals.db"
PHONE_KEY_FILE = CONFIG_DIR / "phone.key"
NOTES_DIR = Path(os.environ.get("JARVIS_NOTES_DIR", str(Path.home() / "jarvis_notes")))
SHARED_DIR = Path(os.environ.get("JARVIS_SHARED_DIR", str(Path.home() / "jarvis_shared")))
VOICE_ID_DIR = CONFIG_DIR / "voiceid"
VOICE_ID_MODEL = VOICE_ID_DIR / "voxceleb_resnet34_LM.onnx"
VOICE_ID_PRINT = VOICE_ID_DIR / "owner.npy"


def _db() -> sqlite3.Connection:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(APPROVAL_DB))
    conn.row_factory = sqlite3.Row
    conn.execute(
        """CREATE TABLE IF NOT EXISTS pending_actions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action_type TEXT NOT NULL,
            description TEXT NOT NULL,
            payload_json TEXT DEFAULT '{}',
            permission_key TEXT DEFAULT '',
            tier TEXT DEFAULT 'medium',
            status TEXT DEFAULT 'pending',
            created_at REAL NOT NULL,
            decided_at REAL
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS permission_rules (
            permission_key TEXT PRIMARY KEY,
            decision TEXT NOT NULL,
            updated_at REAL NOT NULL
        )"""
    )
    conn.commit()
    return conn


# ---------------------------------------------------------------------------
# 1. Proactive Approval Queue
# ---------------------------------------------------------------------------
def queue_action(action_type: str, description: str, payload: Optional[Dict[str, Any]] = None,
                 permission_key: str = "", tier: str = "medium") -> Dict[str, Any]:
    tier = tier if tier in ("trivial", "low", "medium", "high") else "medium"
    now = time.time()
    with _db() as conn:
        auto_status = "approved" if tier == "trivial" else "pending"
        if permission_key:
            row = conn.execute("SELECT decision FROM permission_rules WHERE permission_key=?", (permission_key,)).fetchone()
            if row:
                if row["decision"] == "always_approve":
                    auto_status = "approved"
                elif row["decision"] == "always_deny":
                    auto_status = "denied"
        cur = conn.execute(
            "INSERT INTO pending_actions (action_type, description, payload_json, permission_key, tier, status, created_at, decided_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (action_type, description[:260], json.dumps(payload or {}), permission_key[:140], tier, auto_status, now, now if auto_status != "pending" else None),
        )
        aid = cur.lastrowid
        conn.commit()
    return {"id": aid, "status": auto_status, "tier": tier, "description": description}


def list_pending_actions(status: str = "pending", limit: int = 20) -> List[Dict[str, Any]]:
    with _db() as conn:
        rows = conn.execute(
            "SELECT * FROM pending_actions WHERE status=? ORDER BY id DESC LIMIT ?",
            (status, max(1, min(100, int(limit)))),
        ).fetchall()
    return [dict(r) for r in rows]


def decide_action(action_id: int, decision: str, remember: bool = False) -> Dict[str, Any]:
    dec = (decision or "").strip().lower()
    if dec not in ("approve", "approved", "yes", "deny", "denied", "no"):
        return {"ok": False, "error": "Decision must be approve/yes or deny/no."}
    new_status = "approved" if dec in ("approve", "approved", "yes") else "denied"
    now = time.time()
    with _db() as conn:
        row = conn.execute("SELECT * FROM pending_actions WHERE id=?", (int(action_id),)).fetchone()
        if not row:
            return {"ok": False, "error": f"Action #{action_id} not found."}
        conn.execute("UPDATE pending_actions SET status=?, decided_at=? WHERE id=?", (new_status, now, int(action_id)))
        if remember and row["permission_key"]:
            rule = "always_approve" if new_status == "approved" else "always_deny"
            conn.execute(
                "INSERT INTO permission_rules (permission_key, decision, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(permission_key) DO UPDATE SET decision=excluded.decision, updated_at=excluded.updated_at",
                (row["permission_key"], rule, now),
            )
        conn.commit()
    return {"ok": True, "id": int(action_id), "status": new_status, "remembered": bool(remember and row["permission_key"])}


# ---------------------------------------------------------------------------
# 2. Morning Digest / Daily Briefing (Zero Hallucination)
# ---------------------------------------------------------------------------
def build_morning_digest() -> Dict[str, Any]:
    sections: List[str] = []
    now_str = time.strftime("%A, %B %d, %Y at %I:%M %p")
    sections.append(f"Briefing for {now_str}.")

    try:
        import hardware_control as hc
        w = hc.get_weather()
        if w:
            sections.append(f"Weather: {w}")
    except Exception:
        pass

    try:
        import agentic_engine as ae
        ev = ae.list_events(limit=5)
        if ev:
            lines = [f"{e.get('title')} ({e.get('when_text') or e.get('status')})" for e in ev[:4]]
            sections.append("Upcoming events: " + "; ".join(lines) + ".")
    except Exception:
        pass

    try:
        import hardware_control as hc
        rems = hc.get_reminders() if hasattr(hc, "get_reminders") else ""
        if rems and "no reminders" not in rems.lower():
            sections.append(rems)
    except Exception:
        pass

    try:
        import hardware_control as hc
        news = hc.get_latest_news("tech")
        if news:
            sections.append("Top headline: " + news.splitlines()[0][:180])
    except Exception:
        pass

    try:
        import hardware_control as hc
        mail_info = hc.check_email(limit=3) if hasattr(hc, "check_email") else ""
        if mail_info and "not configured" not in mail_info.lower() and "no unread" not in mail_info.lower():
            sections.append("Inbox: " + mail_info[:220])
    except Exception:
        pass

    text = " ".join(s.strip() for s in sections if s and s.strip())
    return {"ok": True, "generated_at": time.time(), "briefing": text}


# ---------------------------------------------------------------------------
# 3. Notebook / Notes Manager (Markdown files in ~/jarvis_notes)
# ---------------------------------------------------------------------------
def _safe_note_slug(title: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", (title or "").strip()).strip("_").lower()
    return (slug or f"note_{int(time.time())}")[:60]


def create_note(title: str, content: str) -> Dict[str, Any]:
    NOTES_DIR.mkdir(parents=True, exist_ok=True)
    slug = _safe_note_slug(title)
    path = NOTES_DIR / f"{slug}.md"
    stamp = time.strftime("%Y-%m-%d %H:%M")
    body = f"# {title.strip() or slug}\n\n_Created: {stamp}_\n\n{content.strip()}\n"
    path.write_text(body, encoding="utf-8")
    return {"ok": True, "title": title.strip() or slug, "file": path.name, "path": str(path)}


def list_notes(query: str = "", limit: int = 20) -> List[Dict[str, Any]]:
    NOTES_DIR.mkdir(parents=True, exist_ok=True)
    q = (query or "").strip().lower()
    out = []
    for p in sorted(NOTES_DIR.glob("*.md"), key=lambda x: x.stat().st_mtime, reverse=True):
        txt = p.read_text(encoding="utf-8", errors="ignore")
        if q and q not in p.name.lower() and q not in txt.lower():
            continue
        first_line = next((ln.lstrip("# ").strip() for ln in txt.splitlines() if ln.strip()), p.stem)
        out.append({"file": p.name, "title": first_line, "preview": txt[:180].replace("\n", " "), "mtime": p.stat().st_mtime})
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------------------
# 4. Owner Voice ID Status Hook (Optional, Uses Existing onnxruntime)
# ---------------------------------------------------------------------------
def get_voice_id_status() -> Dict[str, Any]:
    return {
        "model_installed": VOICE_ID_MODEL.exists(),
        "owner_enrolled": VOICE_ID_PRINT.exists(),
        "active": VOICE_ID_MODEL.exists() and VOICE_ID_PRINT.exists(),
        "model_path": str(VOICE_ID_MODEL),
        "threshold": float(os.environ.get("JARVIS_VOICE_ID_THRESHOLD", "0.32")),
        "note": "Optional WeSpeaker ResNet34 speaker verification. Off by default until enrolled.",
    }


# ---------------------------------------------------------------------------
# 5. PC Care & Self-Maintenance
# ---------------------------------------------------------------------------
def pc_care_report() -> Dict[str, Any]:
    report: Dict[str, Any] = {"ok": True, "timestamp": time.time()}
    try:
        du = shutil.disk_usage("/")
        report["disk_root_free_gb"] = round(du.free / (1024 ** 3), 1)
        report["disk_root_used_pct"] = round((du.used / du.total) * 100.0, 1)
    except Exception:
        pass

    cache_dir = Path.home() / ".cache"
    cache_mb = 0.0
    if cache_dir.exists():
        try:
            r = subprocess.run(["du", "-sm", str(cache_dir)], capture_output=True, text=True, timeout=5)
            if r.returncode == 0 and r.stdout.strip():
                cache_mb = float(r.stdout.split()[0])
        except Exception:
            pass
    report["user_cache_mb"] = cache_mb

    autostart_dir = Path.home() / ".config" / "autostart"
    report["startup_apps"] = sorted(p.name for p in autostart_dir.glob("*.desktop")) if autostart_dir.exists() else []

    try:
        r = subprocess.run(
            ["ps", "-eo", "comm,%cpu,%mem", "--sort=-%mem"],
            capture_output=True, text=True, timeout=3,
        )
        if r.returncode == 0:
            report["top_processes"] = [ln.strip() for ln in r.stdout.splitlines()[1:6]]
    except Exception:
        pass
    return report


def check_system_updates() -> Dict[str, Any]:
    """Read-only check for available OS package updates (never auto-upgrades silently)."""
    if shutil.which("apt"):
        try:
            r = subprocess.run(["apt", "list", "--upgradable"], capture_output=True, text=True, timeout=15)
            lines = [ln for ln in r.stdout.splitlines() if ln and not ln.startswith("Listing")]
            return {"ok": True, "manager": "apt", "upgradable_count": len(lines), "sample": lines[:12]}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    return {"ok": False, "error": "Unsupported package manager on this host."}


def clean_temp_cache(confirm: bool = False) -> Dict[str, Any]:
    """Preview or clear stale JARVIS TTS/temp files (safe scoped cleanup)."""
    targets = [
        Path.home() / ".cache" / "thumbnails",
        Path("/srv/company-storage/openjarvis/src/scripts/tts_cache"),
    ]
    reclaim_bytes = 0
    files_found = 0
    for t in targets:
        if t.exists():
            for p in t.rglob("*"):
                if p.is_file():
                    files_found += 1
                    try:
                        reclaim_bytes += p.stat().st_size
                        if confirm:
                            p.unlink(missing_ok=True)
                    except Exception:
                        pass
    return {
        "ok": True,
        "confirmed": confirm,
        "files_count": files_found,
        "mb": round(reclaim_bytes / (1024 * 1024), 2),
        "message": ("Cleaned" if confirm else "Previewed") + f" {files_found} cache files ({reclaim_bytes / (1024 * 1024):.2f} MB).",
    }


# ---------------------------------------------------------------------------
# 6. Audio Device Switcher (PipeWire wpctl)
# ---------------------------------------------------------------------------
def list_audio_devices() -> Dict[str, Any]:
    if not shutil.which("wpctl"):
        return {"ok": False, "error": "wpctl (PipeWire) not found."}
    try:
        r = subprocess.run(["wpctl", "status"], capture_output=True, text=True, timeout=3)
        return {"ok": True, "raw": r.stdout[:1800]}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def switch_audio_sink(query: str) -> Dict[str, Any]:
    if not shutil.which("wpctl"):
        return {"ok": False, "error": "wpctl (PipeWire) not found."}
    q = (query or "").strip().lower()
    r = subprocess.run(["wpctl", "status"], capture_output=True, text=True, timeout=3)
    in_sinks = False
    for line in r.stdout.splitlines():
        if "Sinks:" in line:
            in_sinks = True
            continue
        if in_sinks and ("Sources:" in line or "Filters:" in line or "Streams:" in line):
            break
        if in_sinks and q in line.lower():
            m = re.search(r"(\d+)\.\s+", line)
            if m:
                sid = m.group(1)
                subprocess.run(["wpctl", "set-default", sid], capture_output=True, timeout=3)
                return {"ok": True, "sink_id": sid, "matched": line.strip()}
    return {"ok": False, "error": f"No audio output sink matched '{query}'."}


# ---------------------------------------------------------------------------
# 7. Clipboard Read / Write
# ---------------------------------------------------------------------------
def read_clipboard() -> str:
    for cmd in (["wl-paste", "--no-newline"], ["xclip", "-o", "-selection", "clipboard"]):
        if shutil.which(cmd[0]):
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=2)
                if r.returncode == 0:
                    return r.stdout[:2000]
            except Exception:
                pass
    return ""


def write_clipboard(text: str) -> bool:
    for cmd in (["wl-copy"], ["xclip", "-i", "-selection", "clipboard"]):
        if shutil.which(cmd[0]):
            try:
                r = subprocess.run(cmd, input=text, text=True, capture_output=True, timeout=2)
                if r.returncode == 0:
                    return True
            except Exception:
                pass
    return False


# ---------------------------------------------------------------------------
# 8. Phone Link Pairing Key (OpenUltron-style)
# ---------------------------------------------------------------------------
def ensure_phone_pair_key(rotate: bool = False) -> Dict[str, Any]:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if rotate or not PHONE_KEY_FILE.exists():
        key = secrets.token_urlsafe(24)
        PHONE_KEY_FILE.write_text(key, encoding="utf-8")
        try:
            os.chmod(PHONE_KEY_FILE, 0o600)
        except Exception:
            pass
    key = PHONE_KEY_FILE.read_text(encoding="utf-8").strip()
    return {
        "ok": True,
        "paired": True,
        "key_file": str(PHONE_KEY_FILE),
        "key_fingerprint": key[:6] + "..." + key[-4:],
    }


def verify_phone_key(candidate: str) -> bool:
    if not candidate or not PHONE_KEY_FILE.exists():
        return False
    stored = PHONE_KEY_FILE.read_text(encoding="utf-8").strip()
    return secrets.compare_digest(candidate.strip(), stored)


# ---------------------------------------------------------------------------
# 9. Safe Directory Creation & Shared File Helper
# ---------------------------------------------------------------------------
def create_directory(path_str: str) -> Dict[str, Any]:
    raw = (path_str or "").strip()
    if not raw:
        return {"ok": False, "error": "Directory name/path is required."}
    target = Path(raw).expanduser()
    if not target.is_absolute():
        target = Path.home() / raw
    resolved = target.resolve()
    home_res = Path.home().resolve()
    allowed_roots = (home_res, Path("/srv/company-storage").resolve())
    if not any(str(resolved).startswith(str(root)) for root in allowed_roots):
        return {"ok": False, "error": "Directory must be inside your home directory or /srv/company-storage."}
    resolved.mkdir(parents=True, exist_ok=True)
    return {"ok": True, "path": str(resolved), "message": f"Created directory {resolved}."}
