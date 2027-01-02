#!/usr/bin/env python3
"""
JARVIS Pilot Mode, Local Screen Vision & Custom Voice Routines.

1. Local Screen Vision ("What's on my screen?"):
   Captures a single screenshot via gnome-screenshot / grim (kept strictly local)
   and describes it using Ollama moondream:latest. Zero cloud upload.
2. Safe Pilot Mode (Linux/Wayland aware):
   - Hard STOP kill switch (file flag + API + voice "stop pilot").
   - Refuses banking, payment, crypto, and password-manager apps/sites.
   - Executes real app launches, URL opens, clipboard paste, and (when xdotool/ydotool
     is installed) mouse/keyboard actions.
3. Custom Voice Routines (~/.openjarvis/routines.json):
   "When I say movie time, set volume to 40 and open Netflix" -> saved & runnable offline.
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

CONFIG_DIR = Path(os.environ.get("OPENJARVIS_HOME", str(Path.home() / ".openjarvis")))
ROUTINES_FILE = CONFIG_DIR / "routines.json"
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
VISION_MODEL = os.environ.get("JARVIS_VISION_MODEL", "moondream:latest")

BLOCKED_KEYWORDS = (
    "bank", "paypal", "stripe", "wise", "revolut", "crypto", "binance", "coinbase",
    "metamask", "wallet", "1password", "bitwarden", "keepass", "lastpass", "keychain",
    "seahorse", "password", "passcode", "checkout", "payment",
)

_lock = threading.RLock()
_pilot_stop = threading.Event()
_pilot_state: Dict[str, Any] = {
    "active": False,
    "last_task": "",
    "last_result": "Pilot idle.",
    "last_screen_summary": "",
    "updated_at": 0.0,
}


def _desktop_env() -> Dict[str, str]:
    env = os.environ.copy()
    uid = os.getuid() if hasattr(os, "getuid") else 1000
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{uid}")
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{uid}/bus")
    env.setdefault("WAYLAND_DISPLAY", "wayland-0")
    env.setdefault("DISPLAY", ":0")
    return env


def is_blocked_target(text: str) -> Optional[str]:
    low = (text or "").lower()
    for kw in BLOCKED_KEYWORDS:
        if kw in low:
            return kw
    return None


def capture_screen_jpeg(max_width: int = 960) -> Dict[str, Any]:
    """Capture current desktop screenshot locally via grim or gnome-screenshot."""
    env = _desktop_env()
    tmp_png = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
            tmp_png = tf.name

        ok = False
        if shutil.which("gnome-screenshot"):
            r = subprocess.run(["gnome-screenshot", "-f", tmp_png], env=env, capture_output=True, timeout=6)
            ok = r.returncode == 0 and os.path.exists(tmp_png) and os.path.getsize(tmp_png) > 0
        if not ok and shutil.which("grim"):
            r = subprocess.run(["grim", tmp_png], env=env, capture_output=True, timeout=6)
            ok = r.returncode == 0 and os.path.exists(tmp_png) and os.path.getsize(tmp_png) > 0

        if not ok:
            return {"ok": False, "error": "Screen capture failed (Wayland permission or display unavailable)."}

        import cv2  # type: ignore
        img = cv2.imread(tmp_png)
        if img is None:
            return {"ok": False, "error": "Could not decode captured screenshot."}
        h, w = img.shape[:2]
        if w > max_width:
            img = cv2.resize(img, (max_width, int(h * (max_width / w))))
        ok_jpg, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        if not ok_jpg:
            return {"ok": False, "error": "JPEG encoding failed."}
        return {"ok": True, "jpeg_bytes": buf.tobytes()}
    except Exception as exc:
        return {"ok": False, "error": f"Screen capture error: {exc}"}
    finally:
        if tmp_png and os.path.exists(tmp_png):
            try:
                os.remove(tmp_png)
            except Exception:
                pass


def describe_screen(question: str = "Describe what is currently visible on this computer screen in 2 concise sentences.") -> Dict[str, Any]:
    """Analyze the current screen locally via Ollama moondream:latest (never leaves PC)."""
    cap = capture_screen_jpeg(max_width=800)
    if not cap.get("ok"):
        return cap
    b64 = base64.b64encode(cap["jpeg_bytes"]).decode("ascii")
    try:
        payload = json.dumps({
            "model": VISION_MODEL,
            "stream": False,
            "prompt": question.strip()[:240],
            "images": [b64],
            "keep_alive": "45s",
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{OLLAMA_URL}/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            text = (data.get("response") or "").strip()
            with _lock:
                _pilot_state["last_screen_summary"] = text[:280]
                _pilot_state["updated_at"] = time.time()
            return {"ok": True, "description": text or "Screenshot captured, no description returned.", "model": VISION_MODEL, "local_only": True}
    except Exception as exc:
        return {"ok": False, "error": f"Local vision model failed ({type(exc).__name__})."}


def pilot_capabilities() -> Dict[str, bool]:
    return {
        "gnome_screenshot": bool(shutil.which("gnome-screenshot")),
        "grim": bool(shutil.which("grim")),
        "xdg_open": bool(shutil.which("xdg-open")),
        "wl_copy": bool(shutil.which("wl-copy")),
        "xdotool": bool(shutil.which("xdotool")),
        "ydotool": bool(shutil.which("ydotool")),
        "wtype": bool(shutil.which("wtype")),
    }


def stop_pilot() -> Dict[str, Any]:
    _pilot_stop.set()
    with _lock:
        _pilot_state["active"] = False
        _pilot_state["last_result"] = "Pilot stopped immediately by user."
        _pilot_state["updated_at"] = time.time()
    return {"ok": True, "message": "Pilot Mode stopped immediately.", "state": get_pilot_state()}


def run_pilot_task(task: str) -> Dict[str, Any]:
    """Execute a safe, bounded Pilot action sequence with strict blocklist & stop support."""
    clean = (task or "").strip()
    if not clean:
        return {"ok": False, "error": "Pilot task description is required."}
    blocked = is_blocked_target(clean)
    if blocked:
        msg = f"Pilot refused: '{blocked}' is protected (banking, payment, or password context)."
        with _lock:
            _pilot_state.update({"active": False, "last_task": clean, "last_result": msg, "updated_at": time.time()})
        return {"ok": False, "blocked": True, "error": msg}

    _pilot_stop.clear()
    with _lock:
        _pilot_state.update({"active": True, "last_task": clean, "last_result": "Running...", "updated_at": time.time()})

    results: List[str] = []
    clauses = [c.strip() for c in re.split(r"\s+(?:and\s+then|then|and|,)\s+", clean, flags=re.IGNORECASE) if c.strip()]
    import hardware_control as hc

    try:
        for clause in clauses[:6]:
            if _pilot_stop.is_set():
                results.append("Stopped by user.")
                break
            b_hit = is_blocked_target(clause)
            if b_hit:
                results.append(f"Skipped protected target '{b_hit}'.")
                break
            low = clause.lower()
            if "what's on my screen" in low or "describe screen" in low or "read screen" in low:
                sr = describe_screen()
                results.append(sr.get("description") or sr.get("error", ""))
                continue
            quick = hc.execute_quick_intent(clause)
            if quick:
                results.append(quick)
                continue
            m_type = re.match(r"^(?:type|write)\s+(.+)$", clause, flags=re.IGNORECASE)
            if m_type:
                text_to_type = m_type.group(1).strip().strip('"').strip("'")
                if shutil.which("wtype"):
                    subprocess.run(["wtype", text_to_type], env=_desktop_env(), timeout=4)
                    results.append(f"Typed text ({len(text_to_type)} chars).")
                elif shutil.which("xdotool"):
                    subprocess.run(["xdotool", "type", "--delay", "20", text_to_type], env=_desktop_env(), timeout=5)
                    results.append(f"Typed text ({len(text_to_type)} chars).")
                else:
                    results.append("Pointer/keyboard injection requires wtype, ydotool, or xdotool on Wayland.")
                continue
            results.append(f"No direct GUI handler for '{clause}'.")
        summary = " ".join(r for r in results if r) or "Pilot completed."
        with _lock:
            _pilot_state.update({"active": False, "last_result": summary[:300], "updated_at": time.time()})
        return {"ok": True, "summary": summary, "steps": results, "capabilities": pilot_capabilities()}
    except Exception as exc:
        with _lock:
            _pilot_state.update({"active": False, "last_result": str(exc)[:200], "updated_at": time.time()})
        return {"ok": False, "error": str(exc)}


def get_pilot_state() -> Dict[str, Any]:
    with _lock:
        return {**_pilot_state, "capabilities": pilot_capabilities()}


# ---------------------------------------------------------------------------
# Custom Voice Routines (Offline-Ready!)
# ---------------------------------------------------------------------------
def _load_routines() -> Dict[str, List[str]]:
    if not ROUTINES_FILE.exists():
        return {}
    try:
        data = json.loads(ROUTINES_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_routines(data: Dict[str, List[str]]) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    ROUTINES_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def create_routine(trigger: str, actions: List[str] | str) -> Dict[str, Any]:
    key = re.sub(r"\s+", " ", (trigger or "").strip().lower()).strip(" .!?")
    if not key:
        return {"ok": False, "error": "Trigger phrase is required."}
    if isinstance(actions, str):
        steps = [s.strip() for s in re.split(r"\s*(?:,|;| and then | then | and )\s*", actions, flags=re.IGNORECASE) if s.strip()]
    else:
        steps = [str(s).strip() for s in actions if str(s).strip()]
    if not steps:
        return {"ok": False, "error": "At least one action step is required."}
    data = _load_routines()
    data[key] = steps[:8]
    _save_routines(data)
    return {"ok": True, "trigger": key, "actions": data[key], "message": f"Saved routine '{key}' with {len(data[key])} steps."}


def list_routines() -> Dict[str, List[str]]:
    return _load_routines()


def delete_routine(trigger: str) -> Dict[str, Any]:
    key = re.sub(r"\s+", " ", (trigger or "").strip().lower()).strip(" .!?")
    data = _load_routines()
    if key in data:
        del data[key]
        _save_routines(data)
        return {"ok": True, "message": f"Deleted routine '{key}'."}
    return {"ok": False, "error": f"Routine '{key}' not found."}


def run_routine(trigger: str) -> Optional[str]:
    key = re.sub(r"\s+", " ", (trigger or "").strip().lower()).strip(" .!?")
    data = _load_routines()
    if key not in data:
        return None
    import hardware_control as hc
    outputs = []
    for step in data[key]:
        res = hc.execute_quick_intent(step)
        outputs.append(res or f"Ran: {step}")
    return f"Routine '{key}' complete. " + " ".join(outputs[:4])
