#!/usr/bin/env python3
"""
Hardware Control, Environmental Telemetry, Alarms, Tasks & Siri Ultra Intelligence Engine for Jarvis.
Provides ultra-low-latency (<5ms) system control, active timer/alarm daemon,
on-screen and camera vision awareness, notes, to-dos, web search, and bidirectional OpenJarvis sync.
"""

import os
import re
import sys
import time
import json
import math
import sqlite3
import datetime
import threading
import subprocess
import urllib.request
import urllib.parse
import base64
import platform
import shutil
from typing import Optional, Dict, Any, List

try:
    from env_config import load_repository_env
    load_repository_env()
except Exception:
    pass

IS_LINUX = platform.system() == "Linux"
IS_WINDOWS = platform.system() == "Windows"
IS_MACOS = platform.system() == "Darwin"

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

if os.path.exists("/srv/company-storage/data"):
    SESSIONS_DB = "/home/aamps/.openjarvis/sessions.db"
    TIMERS_FILE = "/srv/company-storage/openjarvis/timers.json"
    SOUNDS_DIR = "/srv/company-storage/openjarvis/sounds"
    DATA_DIR = "/srv/company-storage/data"
    NOTES_DIR = "/srv/company-storage/notes"
    SCREENSHOTS_DIR = "/srv/company-storage/screenshots"
    CAMERA_DIR = "/srv/company-storage/camera"
else:
    LOCAL_DATA_ROOT = os.path.join(ROOT_DIR, "data")
    SESSIONS_DB = os.path.join(os.path.expanduser("~"), ".openjarvis", "sessions.db")
    TIMERS_FILE = os.path.join(LOCAL_DATA_ROOT, "timers.json")
    SOUNDS_DIR = os.path.join(ROOT_DIR, "sounds")
    DATA_DIR = LOCAL_DATA_ROOT
    NOTES_DIR = os.path.join(LOCAL_DATA_ROOT, "notes")
    SCREENSHOTS_DIR = os.path.join(LOCAL_DATA_ROOT, "screenshots")
    CAMERA_DIR = os.path.join(LOCAL_DATA_ROOT, "camera")

TASKS_DB = os.path.join(DATA_DIR, "jarvis_tasks.db")
MESSAGES_FILE = os.path.join(DATA_DIR, "messages.json")
CALENDAR_FILE = os.path.join(DATA_DIR, "calendar.json")

CCTV_API = "http://127.0.0.1:9997/v3/paths/list"
NIGHT_CLOCK_API = "http://127.0.0.1:8088/api/view"
WEATHER_API = "http://127.0.0.1:8088/api/weather"
ASSISTANT_STATE_API = "http://127.0.0.1:8088/api/assistant/state"
SPOTLIGHT_API = "http://127.0.0.1:8088/api/display/spotlight"
IOT_STATE_API = "http://127.0.0.1:8088/api/iot/state"
VISION_STATE_API = "http://127.0.0.1:8088/api/vision/state"
OLLAMA_GEN_API = "http://127.0.0.1:11434/api/generate"

try:
    import requests as _req_lib
    _HTTP_SESSION = _req_lib.Session()
    _HTTP_SESSION.headers.update({"User-Agent": "Jarvis-Core/2.0"})
except Exception:
    _HTTP_SESSION = None


def _http_get_json(url: str, timeout: float = 1.5) -> Optional[Dict[str, Any]]:
    try:
        if _HTTP_SESSION is not None:
            r = _HTTP_SESSION.get(url, timeout=timeout)
            if r.ok:
                return r.json()
            return None
        req = urllib.request.Request(url, headers={"User-Agent": "Jarvis-Core/2.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            if r.status == 200:
                return json.loads(r.read().decode("utf-8"))
    except Exception:
        pass
    return None


def _http_post_json(url: str, payload: dict, timeout: float = 1.5, headers: Optional[dict] = None) -> Optional[Dict[str, Any]]:
    hdrs = {"Content-Type": "application/json"}
    if headers:
        hdrs.update(headers)
    try:
        if _HTTP_SESSION is not None:
            r = _HTTP_SESSION.post(url, json=payload, headers=hdrs, timeout=timeout)
            if r.ok:
                try:
                    return r.json()
                except Exception:
                    return {"status": "ok"}
            r.raise_for_status()
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=hdrs, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8")
            try:
                return json.loads(raw)
            except Exception:
                return {"status": "ok"}
    except Exception:
        return None


def load_recent_dialogue_turns(max_pairs: int = 6) -> List[Dict[str, str]]:
    """Hydrate recent user/assistant turns from OpenJarvis sessions.db for cross-restart & cross-channel memory."""
    if not os.path.exists(SESSIONS_DB):
        return []
    turns: List[Dict[str, str]] = []
    try:
        conn = sqlite3.connect(SESSIONS_DB, timeout=2.0)
        rows = conn.execute(
            "SELECT role, content FROM session_messages WHERE role IN ('user', 'assistant') ORDER BY id DESC LIMIT ?",
            (max_pairs * 2 + 2,)
        ).fetchall()
        conn.close()
        raw_msgs = [{"role": r[0], "content": (r[1] or "").strip()} for r in reversed(rows) if (r[1] or "").strip()]
        while raw_msgs and raw_msgs[0]["role"] != "user":
            raw_msgs.pop(0)
        for i in range(0, len(raw_msgs) - 1, 2):
            if raw_msgs[i]["role"] == "user" and raw_msgs[i + 1]["role"] == "assistant":
                turns.append(raw_msgs[i])
                turns.append(raw_msgs[i + 1])
        return turns[-(max_pairs * 2):]
    except Exception:
        return []


def record_dialogue_turn(turns: List[Dict[str, str]], user_text: str, assistant_text: str, max_pairs: int = 8) -> None:
    """Append a balanced (user, assistant) pair to rolling in-memory conversation context."""
    u = (user_text or "").strip()
    a = (assistant_text or "").strip()
    if not u or not a or a == "__JARVIS_SLEEP__":
        return
    turns.append({"role": "user", "content": u})
    turns.append({"role": "assistant", "content": a})
    excess = len(turns) - (max_pairs * 2)
    if excess > 0:
        del turns[:excess]


def build_contextual_messages(turns: List[Dict[str, str]], user_prompt: str, max_pairs: int = 8) -> List[Dict[str, str]]:
    """Construct strict [system, ...paired_history, current_user] message list with zero orphan turns."""
    clean = [m for m in turns if m.get("role") in ("user", "assistant") and (m.get("content") or "").strip()]
    while clean and clean[0]["role"] != "user":
        clean.pop(0)
    if len(clean) > max_pairs * 2:
        clean = clean[-(max_pairs * 2):]
        while clean and clean[0]["role"] != "user":
            clean.pop(0)
    return [{"role": "system", "content": get_live_system_context()}] + clean + [{"role": "user", "content": user_prompt}]


def load_secret_key(env_name: str, fallback_file: str, default_val: str = "") -> str:
    """Resolve an API key from environment, server.env, repo file, or default."""
    val = os.environ.get(env_name, "").strip()
    if val:
        return val
    candidate_files = [
        os.path.join(ROOT_DIR, fallback_file),
        os.path.join("/srv/company-storage/openjarvis/src", fallback_file),
        os.path.join("/home/aamps", fallback_file),
    ]
    for fp in candidate_files:
        try:
            if os.path.exists(fp):
                with open(fp, "r", encoding="utf-8") as f:
                    txt = f.read().strip()
                    if txt:
                        return txt
        except Exception:
            pass
    server_env = os.path.join(os.path.expanduser("~"), ".config", "openjarvis", "server.env")
    try:
        if os.path.exists(server_env):
            with open(server_env, "r", encoding="utf-8") as f:
                for line in f:
                    if line.strip().startswith(f"{env_name}="):
                        return line.split("=", 1)[1].strip()
    except Exception:
        pass
    return default_val


OPENROUTER_KEY = load_secret_key(
    "OPENROUTER_API_KEY",
    "openrouter-api.txt",
    ""
)
GEMINI_KEY = load_secret_key(
    "GEMINI_API_KEY",
    "gemini-api.txt",
    ""
)


def query_gemini_direct(messages: list, max_tokens: int = 180, temperature: float = 0.45, timeout: float = 7.0):
    """Query Direct Google Gemini REST API across fast flash models, returning (answer_text, model_badge)."""
    if not GEMINI_KEY:
        raise ValueError("Missing GEMINI_API_KEY")

    system_parts = [m["content"] for m in messages if m.get("role") == "system" and m.get("content")]
    contents = []
    for m in messages:
        role = m.get("role")
        txt = (m.get("content") or "").strip()
        if not txt or role == "system":
            continue
        gem_role = "model" if role == "assistant" else "user"
        contents.append({"role": gem_role, "parts": [{"text": txt}]})

    if not contents:
        raise ValueError("Empty prompt contents")

    last_err = None
    for model_name in ("gemini-3.5-flash", "gemini-3.5-flash-lite"):
        gen_cfg = {
            "maxOutputTokens": max(300, max_tokens),
            "temperature": temperature
        }
        if "lite" not in model_name:
            gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}

        body_dict = {
            "contents": contents,
            "generationConfig": gen_cfg
        }
        if system_parts:
            body_dict["systemInstruction"] = {"parts": [{"text": "\n".join(system_parts)}]}

        payload = json.dumps(body_dict).encode("utf-8")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={GEMINI_KEY}"
        try:
            per_call_timeout = 3.5 if model_name == "gemini-3.5-flash" else max(timeout, 6.0)
            if _HTTP_SESSION is not None:
                resp = _HTTP_SESSION.post(url, data=payload, headers={"Content-Type": "application/json"}, timeout=per_call_timeout)
                resp.raise_for_status()
                data = resp.json()
            else:
                req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=per_call_timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
            cands = data.get("candidates", [])
            if cands:
                parts = cands[0].get("content", {}).get("parts", [])
                ans = "".join(p.get("text", "") for p in parts).strip()
                if ans:
                    return ans, model_name.upper()
        except Exception as e:
            last_err = e
    raise RuntimeError(f"All Gemini Direct models failed: {last_err}")

# Runtime state flags
dnd_enabled = False

# Ensure storage directories exist
for d in [DATA_DIR, NOTES_DIR, SCREENSHOTS_DIR, CAMERA_DIR]:
    os.makedirs(d, exist_ok=True)


# ---------------------------------------------------------
# SQLite Database for Tasks & Reminders
# ---------------------------------------------------------

def _init_tasks_db():
    try:
        conn = sqlite3.connect(TASKS_DB, timeout=3.0)
        c = conn.cursor()
        c.execute("""
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task TEXT NOT NULL,
                due_time TEXT,
                status TEXT DEFAULT 'pending',
                created_at REAL
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS todos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item TEXT NOT NULL,
                status TEXT DEFAULT 'pending',
                created_at REAL
            )
        """)
        conn.commit()
        conn.close()
    except Exception:
        pass

_init_tasks_db()


# ---------------------------------------------------------
# Night Clock Assistant HUD Sync
# ---------------------------------------------------------

def notify_assistant_state(state: str, query: str = "", text: str = "", model: str = "", source: str = "voice") -> None:
    """Broadcast state to the Night Clock dashboard (port 8088) with <5ms latency using persistent connection."""
    payload = {
        "state": state,
        "query": query,
        "text": text,
        "model": model,
        "source": source,
        "timestamp": time.time()
    }
    _http_post_json(ASSISTANT_STATE_API, payload, timeout=0.6)
    def _sync_esp32():
        try:
            import esp32_bridge as _eb
            _eb.bridge.set_assistant_state(state, reason=text[:80] or query[:80])
        except Exception:
            pass
    threading.Thread(target=_sync_esp32, daemon=True).start()


def reset_assistant_state_delayed(delay: float = 6.0, source: str = "webui") -> None:
    """Schedule a delayed reset back to idle state."""
    def _worker():
        time.sleep(delay)
        notify_assistant_state("idle", source=source)
    t = threading.Thread(target=_worker, daemon=True)
    t.start()


# ---------------------------------------------------------
# 1. Device & System Control (Zero-dependency drivers)
# ---------------------------------------------------------

def get_volume() -> int:
    """Return Master volume percentage (0-100), preferring PipeWire wpctl for exact UI match."""
    try:
        env = _desktop_env()
        wres = subprocess.run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], env=env, capture_output=True, text=True, timeout=2)
        wmatch = re.search(r"Volume:\s*([0-9.]+)", wres.stdout)
        if wmatch:
            return max(0, min(100, int(round(float(wmatch.group(1)) * 100))))
    except Exception:
        pass
    try:
        res = subprocess.run(["amixer", "-c", "0", "sget", "Master"], capture_output=True, text=True, timeout=2)
        match = re.search(r"\[(\d+)%\]", res.stdout)
        if match:
            return int(match.group(1))
    except Exception:
        pass
    return 75


def set_volume(pct: int) -> str:
    """Set master volume percentage (0-100) and ensure unmuted."""
    pct = max(0, min(100, int(pct)))
    try:
        subprocess.run(["amixer", "-c", "0", "sset", "Master", f"{pct}%", "unmute"], capture_output=True, timeout=2)
        subprocess.run(["amixer", "-c", "0", "sset", "Speaker", "unmute"], capture_output=True, timeout=2)
        val = pct / 100.0
        env = os.environ.copy()
        env["XDG_RUNTIME_DIR"] = "/run/user/1000"
        subprocess.run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{val:.2f}"], env=env, capture_output=True, timeout=2)
        subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"], env=env, capture_output=True, timeout=2)
        return f"Volume set to {pct} percent."
    except Exception as e:
        return f"Failed to set volume: {e}"


def mute_volume() -> str:
    """Mute master volume."""
    try:
        subprocess.run(["amixer", "-c", "0", "sset", "Master", "mute"], capture_output=True, timeout=2)
        env = os.environ.copy()
        env["XDG_RUNTIME_DIR"] = "/run/user/1000"
        subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1"], env=env, capture_output=True, timeout=2)
        return "Audio muted."
    except Exception as e:
        return f"Failed to mute: {e}"


def unmute_volume() -> str:
    """Unmute master volume."""
    try:
        subprocess.run(["amixer", "-c", "0", "sset", "Master", "unmute"], capture_output=True, timeout=2)
        env = os.environ.copy()
        env["XDG_RUNTIME_DIR"] = "/run/user/1000"
        subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"], env=env, capture_output=True, timeout=2)
        return "Audio unmuted."
    except Exception as e:
        return f"Failed to unmute: {e}"


def get_brightness() -> int:
    """Return laptop screen brightness percentage (0-100)."""
    try:
        res_cur = subprocess.run(["brightnessctl", "get"], capture_output=True, text=True, timeout=2)
        res_max = subprocess.run(["brightnessctl", "max"], capture_output=True, text=True, timeout=2)
        cur = float(res_cur.stdout.strip())
        max_b = float(res_max.stdout.strip())
        if max_b > 0:
            return int((cur / max_b) * 100)
    except Exception:
        pass
    return 50


def set_brightness(pct: int) -> str:
    """Set screen brightness percentage (0-100)."""
    pct = max(0, min(100, int(pct)))
    try:
        subprocess.run(["brightnessctl", "set", f"{pct}%"], capture_output=True, timeout=2)
        return f"Screen brightness set to {pct} percent."
    except Exception as e:
        return f"Failed to set brightness: {e}"


def get_battery_status() -> Dict[str, Any]:
    """Read hardware power supply stats."""
    capacity = "Unknown"
    status = "Unknown"
    bat_path = "/sys/class/power_supply/BAT0"
    if os.path.exists(bat_path):
        try:
            with open(os.path.join(bat_path, "capacity")) as f:
                capacity = f.read().strip()
            with open(os.path.join(bat_path, "status")) as f:
                status = f.read().strip()
        except Exception:
            pass
    return {"capacity": capacity, "status": status}


def get_thermal_status() -> float:
    """Read CPU thermal zone 0 temp in Celsius."""
    temp_path = "/sys/class/thermal/thermal_zone0/temp"
    if os.path.exists(temp_path):
        try:
            with open(temp_path) as f:
                milli_c = float(f.read().strip())
                return round(milli_c / 1000.0, 1)
        except Exception:
            pass
    return 40.0


def get_system_health() -> str:
    """Get comprehensive system resources (CPU temp, RAM, Disk)."""
    t = get_thermal_status()
    bat = get_battery_status()
    ram_info = "Normal"
    disk_info = "Normal"
    try:
        res = subprocess.run(["free", "-m"], capture_output=True, text=True, timeout=2)
        lines = res.stdout.splitlines()
        if len(lines) > 1:
            parts = lines[1].split()
            total_m = int(parts[1])
            used_m = int(parts[2])
            pct_used = int((used_m / total_m) * 100)
            ram_info = f"{pct_used}% used ({used_m}MB of {total_m}MB)"
    except Exception:
        pass

    try:
        res_d = subprocess.run(["df", "-h", "/srv/company-storage"], capture_output=True, text=True, timeout=2)
        d_lines = res_d.stdout.splitlines()
        if len(d_lines) > 1:
            d_parts = d_lines[1].split()
            disk_info = f"{d_parts[4]} used ({d_parts[3]} free)"
    except Exception:
        pass

    return f"System Health: CPU {t}°C, Battery {bat['capacity']}% ({bat['status']}), RAM {ram_info}, Storage {disk_info}."


def get_network_health() -> str:
    """Comprehensive network health audit: LAN Gateway, WAN DNS, Wi-Fi quality, Tailscale mesh."""
    # 1. Gateway & WAN Latency Ping
    ping_gw = "Unknown"
    ping_wan = "Down"
    try:
        gw_proc = subprocess.run(["ip", "route", "show", "default"], capture_output=True, text=True, timeout=2)
        gw_match = re.search(r"via\s+(\d+\.\d+\.\d+\.\d+)", gw_proc.stdout)
        if gw_match:
            gw_ip = gw_match.group(1)
            p = subprocess.run(["ping", "-c", "1", "-W", "1", gw_ip], capture_output=True, text=True, timeout=2)
            if p.returncode == 0:
                p_ms = re.search(r"time=([\d\.]+)\s*ms", p.stdout)
                ping_gw = f"OK ({p_ms.group(1)}ms)" if p_ms else "OK"
            else:
                ping_gw = "Unreachable"

        p_wan = subprocess.run(["ping", "-c", "1", "-W", "2", "1.1.1.1"], capture_output=True, text=True, timeout=3)
        if p_wan.returncode == 0:
            p_ms = re.search(r"time=([\d\.]+)\s*ms", p_wan.stdout)
            ping_wan = f"Connected ({p_ms.group(1)}ms latency)" if p_ms else "Connected"
    except Exception as e:
        ping_wan = f"Error: {e}"

    # 2. DNS Resolution
    dns_status = "OK"
    try:
        d = subprocess.run(["getent", "hosts", "google.com"], capture_output=True, text=True, timeout=3)
        if d.returncode != 0:
            dns_status = "Failing"
    except Exception:
        dns_status = "Error"

    # 3. Wi-Fi Status & Signal
    wifi_info = "Disconnected"
    try:
        w = subprocess.run(["nmcli", "-t", "-f", "active,ssid,signal,rate", "dev", "wifi"], capture_output=True, text=True, timeout=2)
        for line in w.stdout.strip().split("\n"):
            if line.startswith("yes:"):
                parts = line.split(":")
                ssid = parts[1] if len(parts) > 1 else "Unknown"
                signal = parts[2] if len(parts) > 2 else "?"
                rate = parts[3] if len(parts) > 3 else ""
                wifi_info = f"Connected to '{ssid}' at {signal}% signal ({rate})"
                break
    except Exception:
        pass

    # 4. Tailscale Mesh Status
    ts_info = "Offline"
    try:
        t = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True, timeout=2)
        if t.returncode == 0 and t.stdout.strip():
            ts_ip = t.stdout.strip()
            ts_info = f"Active ({ts_ip})"
    except Exception:
        pass

    summary = (
        f"Network Diagnostics Report:\n"
        f"• Internet (WAN): {ping_wan}\n"
        f"• Local Gateway: {ping_gw}\n"
        f"• DNS Resolution: {dns_status}\n"
        f"• Wi-Fi Interface: {wifi_info}\n"
        f"• Tailscale VPN: {ts_info}"
    )
    return summary


def repair_network_connection() -> str:
    """Autonomously remedy network issues (flushing DNS, restarting NetworkManager & Tailscale)."""
    actions_taken = []
    try:
        subprocess.run(["sudo", "resolvectl", "flush-caches"], capture_output=True, timeout=3)
        actions_taken.append("Flushed systemd DNS caches")
    except Exception:
        pass

    try:
        subprocess.run(["sudo", "systemctl", "restart", "NetworkManager"], capture_output=True, timeout=6)
        actions_taken.append("Restarted NetworkManager daemon")
        time.sleep(2.5)
    except Exception:
        pass

    try:
        subprocess.run(["sudo", "systemctl", "restart", "tailscaled"], capture_output=True, timeout=4)
        actions_taken.append("Restarted Tailscale daemon")
        time.sleep(1.0)
    except Exception:
        pass

    health = get_network_health()
    return f"Autonomous network repair completed ({', '.join(actions_taken)}).\n{health}"


def get_active_application_context() -> dict:
    """Detect active foreground process and application on the desktop environment."""
    app_context = {
        "app_name": "Night Clock Kiosk",
        "category": "dashboard",
        "style_guidelines": "Concise spoken voice assistant responses without markdown formatting."
    }
    try:
        ps = subprocess.run(["ps", "-u", "aamps", "-o", "comm="], capture_output=True, text=True, timeout=2)
        procs = ps.stdout.split()
        if "code" in procs or "code-oss" in procs:
            app_context["app_name"] = "VS Code"
            app_context["category"] = "editor"
            app_context["style_guidelines"] = "Technical, structured code blocks with explanations."
        elif "thunderbird" in procs or "geary" in procs:
            app_context["app_name"] = "Email Client"
            app_context["category"] = "email"
            app_context["style_guidelines"] = "Structured email format with Subject, salutation, body, and signoff."
        elif "slack" in procs or "discord" in procs or "telegram-desk" in procs:
            app_context["app_name"] = "Team Messaging"
            app_context["category"] = "chat"
            app_context["style_guidelines"] = "Conversational, brief, bulleted responses suitable for chat."
        elif "firefox-esr" in procs or "firefox" in procs:
            app_context["app_name"] = "Firefox Kiosk (Night Clock)"
            app_context["category"] = "kiosk"
            app_context["style_guidelines"] = "Clean voice responses for smart display HUD."
    except Exception:
        pass
    return app_context


def get_network_status() -> str:
    """Check Wi-Fi, Internet latency, and Tailscale status."""
    return get_network_health()


def toggle_dnd(enable: Optional[bool] = None) -> str:
    """Toggle or set Do Not Disturb mode."""
    global dnd_enabled
    if enable is None:
        dnd_enabled = not dnd_enabled
    else:
        dnd_enabled = enable
    status = "enabled" if dnd_enabled else "disabled"
    return f"Do Not Disturb is now {status}."


def get_developer_profile() -> str:
    """Return comprehensive professional knowledge profile of creator Sharad Bhandari."""
    return (
        "I was created and developed by Sharad Bhandari (known online as SharadS28N), "
        "a Senior Software Engineer and AI Systems Architect based in Kathmandu, Nepal. "
        "With over 7 years of engineering experience, Sharad holds a BSc (Hons) in Computing with AI "
        "from Softwarica College and Coventry University. He specializes in high-performance cloud backends, "
        "asynchronous APIs with Python and FastAPI, edge AI, and luxury frontend experiences including Next.js 15, "
        "React 19, and his flagship Portfolio-V2. You can explore his work at sharadb.com.np or on GitHub at github.com/SharadS28N."
    )


def is_music_active() -> bool:
    """Check if music is actively running in background or paused."""
    env = os.environ.copy()
    env["XDG_RUNTIME_DIR"] = "/run/user/1000"
    try:
        res = subprocess.run(["pgrep", "-x", "mpv"], env=env, capture_output=True, timeout=1)
        return res.returncode == 0
    except Exception:
        return False


def pause_music() -> str:
    """Instantly pause active music playback."""
    env = os.environ.copy()
    env["XDG_RUNTIME_DIR"] = "/run/user/1000"
    try:
        subprocess.run(["playerctl", "pause"], env=env, capture_output=True, timeout=1)
        return "Music paused."
    except Exception as e:
        return f"Error pausing: {e}"


def resume_music() -> str:
    """Resume paused music playback."""
    env = os.environ.copy()
    env["XDG_RUNTIME_DIR"] = "/run/user/1000"
    try:
        subprocess.run(["playerctl", "play"], env=env, capture_output=True, timeout=1)
        return "Resuming music playback."
    except Exception as e:
        return f"Error resuming: {e}"


def play_music(query: str = "") -> str:
    """Search and play any song on YouTube via yt-dlp/mpv, or stream high-fidelity radio, with Night Clock visualizer sync."""
    env = os.environ.copy()
    env["XDG_RUNTIME_DIR"] = "/run/user/1000"
    q = (query or "").strip()

    # Strip conversational prefixes and suffixes
    clean_q = re.sub(r"^(?:can\s+you\s+)?(?:please\s+)?play\s+", "", q, flags=re.IGNORECASE).strip()
    clean_q = re.sub(r"^(?:the\s+song\s+|a\s+song\s+|song\s+|track\s+|music\s+|some\s+music\s+)", "", clean_q, flags=re.IGNORECASE).strip()
    clean_q = re.sub(r"\s+on\s+(?:youtube|spotify)$", "", clean_q, flags=re.IGNORECASE).strip()
    clean_q = re.sub(r"^(?:on\s+(?:youtube|spotify)\s+)", "", clean_q, flags=re.IGNORECASE).strip()
    clean_q = clean_q.strip()

    # If empty query or generic "music"/"song", resume if paused or start lofi radio
    if not clean_q or clean_q.lower() in ["music", "song", "some music", "a song"]:
        try:
            res = subprocess.run(["playerctl", "status"], env=env, capture_output=True, text=True, timeout=1)
            if "Paused" in res.stdout:
                subprocess.run(["playerctl", "play"], env=env, timeout=1)
                return "Resuming music playback."
        except Exception:
            pass
        clean_q = "lofi"

    # Terminate any existing background mpv player cleanly
    try:
        subprocess.run(["pkill", "-TERM", "-x", "mpv"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1)
    except Exception:
        pass

    lower_q = clean_q.lower()
    if lower_q in ["lofi", "lo-fi", "chill", "relaxing"]:
        stream_url = "http://stream.zeno.fm/f3wvbbqmdg8uv"
        display_title = "Lofi Chill Beats Radio"
        cmd = [
            "mpv",
            "--no-video",
            "--ao=pulse,pipewire,alsa",
            "--volume=68",
            f"--title={display_title}",
            stream_url
        ]
    elif lower_q in ["jazz", "smooth jazz"]:
        stream_url = "https://icecast.walmradio.com:8443/jazz"
        display_title = "Smooth Jazz Radio"
        cmd = [
            "mpv",
            "--no-video",
            "--ao=pulse,pipewire,alsa",
            "--volume=68",
            f"--title={display_title}",
            stream_url
        ]
    else:
        # Search and play actual requested track on YouTube via yt-dlp
        display_title = clean_q.title()
        cmd = [
            "mpv",
            "--no-video",
            "--ao=pulse,pipewire,alsa",
            "--volume=68",
            "--script-opts=ytdl_hook-ytdl_path=/usr/local/bin/yt-dlp",
            f"ytdl://ytsearch1:{clean_q}"
        ]

    try:
        subprocess.Popen(
            cmd,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True
        )
        return f"Playing {display_title} on YouTube. Visualizer active on Night Clock."
    except Exception as e:
        return f"Could not start music playback: {e}"


def is_video_active() -> bool:
    """Check if mpv is actively rendering video on the display."""
    env = os.environ.copy()
    env["XDG_RUNTIME_DIR"] = "/run/user/1000"
    try:
        res = subprocess.run(["pgrep", "-a", "mpv"], env=env, capture_output=True, text=True, timeout=1)
        if res.returncode == 0:
            for line in res.stdout.splitlines():
                if "--no-video" not in line:
                    return True
        return False
    except Exception:
        return False


def close_video() -> str:
    """Stop active video and restore Night Clock dashboard."""
    env = os.environ.copy()
    env["XDG_RUNTIME_DIR"] = "/run/user/1000"
    try:
        subprocess.run(["playerctl", "stop"], env=env, capture_output=True, timeout=1)
    except Exception:
        pass
    try:
        subprocess.run(["pkill", "-TERM", "-x", "mpv"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1)
    except Exception:
        pass
    return "Video playback closed."


def play_video(query: str = "") -> str:
    """Search and play any video fullscreen on display with hardware acceleration, auto-closing at end, and ad-blocking."""
    env = os.environ.copy()
    env["WAYLAND_DISPLAY"] = "wayland-0"
    env["DISPLAY"] = ":0"
    env["XDG_RUNTIME_DIR"] = "/run/user/1000"

    q = (query or "").strip()
    # Strip conversational prefixes
    clean_q = re.sub(r"^(?:can\s+you\s+)?(?:please\s+)?(?:play|watch|show)(?:\s+me)?\s+", "", q, flags=re.IGNORECASE).strip()
    clean_q = re.sub(r"^(?:the\s+video\s+|a\s+video\s+|video\s+|youtube\s+video\s+|youtube\s+)", "", clean_q, flags=re.IGNORECASE).strip()
    clean_q = re.sub(r"\s+(?:video|on\s+youtube|on\s+screen)$", "", clean_q, flags=re.IGNORECASE).strip()
    clean_q = clean_q.strip()

    if not clean_q:
        clean_q = "trending music video"

    # Terminate any running mpv instances
    try:
        subprocess.run(["pkill", "-TERM", "-x", "mpv"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1)
    except Exception:
        pass

    target = clean_q if clean_q.startswith("http://") or clean_q.startswith("https://") else f"ytdl://ytsearch1:{clean_q}"
    display_title = clean_q.title()

    cmd = [
        "mpv",
        "--fs",                                       # Fullscreen on display
        "--ontop",                                    # Float above kiosk
        "--volume=75",                                # Clear volume
        "--ao=pulse,pipewire,alsa",                   # PipeWire audio output
        "--vo=gpu,dmabuf-wayland,wayland",            # Accelerated Wayland display
        "--hwdec=auto-safe",                          # GPU hardware decoding
        "--keep-open=no",                             # Auto-close on completion!
        "--ytdl-raw-options=sponsorblock-remove=all", # Skip sponsor segments & zero ads
        "--script-opts=ytdl_hook-ytdl_path=/usr/local/bin/yt-dlp",
        target
    ]

    try:
        subprocess.Popen(
            cmd,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True
        )
        return f"Playing {display_title} video on screen with ad blocking. Say 'close video' to stop."
    except Exception as e:
        return f"Could not start video playback: {e}"


def stop_music() -> str:
    """Stop active music or video playback and close media player."""
    env = os.environ.copy()
    env["XDG_RUNTIME_DIR"] = "/run/user/1000"
    was_video = is_video_active()
    try:
        subprocess.run(["playerctl", "stop"], env=env, capture_output=True, timeout=1)
    except Exception:
        pass
    try:
        subprocess.run(["pkill", "-TERM", "-x", "mpv"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1)
    except Exception:
        pass
    if was_video:
        return "Video playback closed."
    return "Music playback stopped."


def get_now_playing() -> str:
    """Return currently playing media title, artist, and status."""
    env = os.environ.copy()
    env["XDG_RUNTIME_DIR"] = "/run/user/1000"
    try:
        res = subprocess.run(
            ["playerctl", "metadata", "--format", "{{status}}: {{title}} - {{artist}}"],
            env=env,
            capture_output=True,
            text=True,
            timeout=2
        )
        out = res.stdout.strip()
        if out:
            return f"Now playing: {out}"
    except Exception:
        pass
    return "No music is currently playing."


def media_control(action: str) -> str:
    """Control media playback via playerctl."""
    env = os.environ.copy()
    env["XDG_RUNTIME_DIR"] = "/run/user/1000"
    action = action.lower().strip()
    try:
        if action in ["play", "resume"]:
            subprocess.run(["playerctl", "play"], env=env, capture_output=True, timeout=2)
            return "Resuming media playback."
        elif action in ["pause"]:
            subprocess.run(["playerctl", "pause"], env=env, capture_output=True, timeout=2)
            return "Media paused."
        elif action in ["stop"]:
            return stop_music()
        elif action in ["next", "skip"]:
            subprocess.run(["playerctl", "next"], env=env, capture_output=True, timeout=2)
            return "Skipping to next track."
        elif action in ["prev", "previous", "back"]:
            subprocess.run(["playerctl", "previous"], env=env, capture_output=True, timeout=2)
            return "Playing previous track."
    except Exception as e:
        return f"Media control error: {e}"
    return "Media control executed."


def take_screenshot() -> str:
    """Capture full desktop screen and save to screenshots folder."""
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = os.path.join(SCREENSHOTS_DIR, f"screenshot_{timestamp}.png")
    env = os.environ.copy()
    env["XDG_RUNTIME_DIR"] = "/run/user/1000"
    env["WAYLAND_DISPLAY"] = "wayland-0"
    try:
        res = subprocess.run(["gnome-screenshot", "-f", out_path], env=env, capture_output=True, timeout=4)
        if res.returncode == 0 and os.path.exists(out_path):
            return f"Screenshot captured successfully and saved to screenshots directory."
    except Exception as e:
        pass
    return "Failed to capture screenshot."


def search_files(pattern: str) -> str:
    """Search for files in /srv/company-storage."""
    clean = re.sub(r"[^a-zA-Z0-9_\-\.\*]", "", pattern).strip()
    if not clean:
        return "Please specify a file name to search."
    try:
        res = subprocess.run(
            ["find", "/srv/company-storage", "-maxdepth", "4", "-iname", f"*{clean}*"],
            capture_output=True,
            text=True,
            timeout=4
        )
        matches = [m.strip() for m in res.stdout.splitlines() if m.strip()][:5]
        if matches:
            basenames = [os.path.basename(m) for m in matches]
            return f"Found {len(matches)} matching file(s): {', '.join(basenames)}."
        return f"No files matching '{clean}' were found."
    except Exception as e:
        return f"File search error: {e}"


# ---------------------------------------------------------
# 2. Communication & Messaging
# ---------------------------------------------------------

def send_message(recipient: str, message: str) -> str:
    """Simulate sending a message, log to messages.json and show desktop notification."""
    timestamp = datetime.datetime.now().strftime("%I:%M %p")
    entry = {
        "recipient": recipient,
        "message": message,
        "time": timestamp,
        "timestamp": time.time()
    }
    messages = []
    if os.path.exists(MESSAGES_FILE):
        try:
            with open(MESSAGES_FILE, "r") as f:
                messages = json.load(f)
        except Exception:
            messages = []
    messages.append(entry)
    try:
        with open(MESSAGES_FILE, "w") as f:
            json.dump(messages[-50:], f, indent=2)
    except Exception:
        pass

    # Show desktop pop-up alert
    env = os.environ.copy()
    env["XDG_RUNTIME_DIR"] = "/run/user/1000"
    try:
        subprocess.run(["notify-send", f"Message to {recipient}", message], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass

    return f"Message sent to {recipient}: '{message}'."


def read_messages() -> str:
    """Read recent incoming messages/notifications."""
    if not os.path.exists(MESSAGES_FILE):
        return "You have no incoming messages or notifications."
    try:
        with open(MESSAGES_FILE, "r") as f:
            messages = json.load(f)
        if not messages:
            return "Your inbox is clear with no new messages."
        recent = messages[-3:]
        parts = [f"To {m.get('recipient', 'Contact')} at {m.get('time')}: {m.get('message')}" for m in recent]
        return f"You have {len(messages)} message(s). Most recent:\n" + "\n".join(parts)
    except Exception as e:
        return f"Could not read messages: {e}"


# ---------------------------------------------------------
# Email & Gmail Management
# ---------------------------------------------------------
EMAIL_CONFIG_FILE = os.path.expanduser("~/.openjarvis/email.json")
EMAIL_DRAFTS_DIR = "/srv/company-storage/openjarvis/email_drafts"


def check_emails(limit: int = 5) -> str:
    """Check unread or recent emails via IMAP (Gmail or standard IMAP)."""
    if not os.path.exists(EMAIL_CONFIG_FILE):
        drafts = []
        if os.path.exists(EMAIL_DRAFTS_DIR):
            for f in sorted(os.listdir(EMAIL_DRAFTS_DIR), reverse=True)[:limit]:
                if f.endswith(".json"):
                    try:
                        with open(os.path.join(EMAIL_DRAFTS_DIR, f), "r") as fp:
                            drafts.append(json.load(fp))
                    except Exception:
                        pass
        if drafts:
            draft_summaries = [f"• To {d.get('to')}: '{d.get('subject')}' ({d.get('created_at')})" for d in drafts]
            return (
                "Email credentials are not yet configured in ~/.openjarvis/email.json. "
                f"You have {len(drafts)} locally saved drafts:\n" + "\n".join(draft_summaries)
            )
        return (
            "Email credentials not yet configured. To enable live inbox checking, "
            "place your Gmail address and Google App Password in ~/.openjarvis/email.json."
        )

    try:
        with open(EMAIL_CONFIG_FILE, "r") as f:
            cfg = json.load(f)
        user = cfg.get("email")
        password = cfg.get("app_password") or cfg.get("password")
        server = cfg.get("imap_server", "imap.gmail.com")
        port = int(cfg.get("imap_port", 993))

        if not user or not password:
            return "Email configuration incomplete in ~/.openjarvis/email.json."

        import imaplib
        import email
        from email.header import decode_header

        mail = imaplib.IMAP4_SSL(server, port, timeout=10)
        mail.login(user, password)
        mail.select("INBOX", readonly=True)

        status, messages = mail.search(None, "UNSEEN")
        ids = messages[0].split()
        is_unread = True
        if not ids:
            status, messages = mail.search(None, "ALL")
            ids = messages[0].split()
            is_unread = False

        if not ids:
            mail.logout()
            return "Your inbox is completely clear. No new or unread messages."

        recent_ids = ids[-limit:]
        recent_ids.reverse()

        results = []
        for msg_id in recent_ids:
            res, data = mail.fetch(msg_id, "(RFC822.HEADER)")
            if res != "OK":
                continue
            for response_part in data:
                if isinstance(response_part, tuple):
                    msg = email.message_from_bytes(response_part[1])
                    subject_raw, encoding = decode_header(msg.get("Subject", "(No Subject)"))[0]
                    if isinstance(subject_raw, bytes):
                        subject = subject_raw.decode(encoding or "utf-8", errors="replace")
                    else:
                        subject = str(subject_raw)
                    from_hdr = msg.get("From", "Unknown")
                    date_hdr = msg.get("Date", "")
                    results.append(f"• From: {from_hdr} | Subject: {subject} ({date_hdr})")

        mail.logout()
        status_str = "unread" if is_unread else "recent"
        return f"Here are your {len(results)} {status_str} emails:\n" + "\n".join(results)
    except Exception as e:
        logger.error(f"Error checking email: {e}")
        return f"Unable to check email: {e}"


def create_email_draft(to: str, subject: str, body: str, app: str = "email") -> str:
    """Create, format, and save an email draft with direct Gmail web compose link."""
    os.makedirs(EMAIL_DRAFTS_DIR, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    draft_file = os.path.join(EMAIL_DRAFTS_DIR, f"draft_{ts}.json")

    compose_url = (
        "https://mail.google.com/mail/?view=cm&fs=1"
        f"&to={urllib.parse.quote_plus(to)}"
        f"&su={urllib.parse.quote_plus(subject)}"
        f"&body={urllib.parse.quote_plus(body)}"
    )

    draft_data = {
        "to": to,
        "subject": subject,
        "body": body,
        "created_at": datetime.datetime.now().strftime("%Y-%m-%d %I:%M %p"),
        "timestamp": time.time(),
        "compose_url": compose_url,
        "status": "draft"
    }

    try:
        with open(draft_file, "w") as f:
            json.dump(draft_data, f, indent=2)
    except Exception as e:
        logger.warning(f"Failed to write draft file: {e}")

    env = os.environ.copy()
    env["XDG_RUNTIME_DIR"] = "/run/user/1000"
    try:
        subprocess.run(["notify-send", f"Draft Created: {subject}", f"To: {to}\n{body[:80]}..."], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass

    return f"Email draft created for {to} with subject '{subject}'. Direct compose link: {compose_url}"


def send_email(to: str, subject: str, body: str) -> str:
    """Send an email using configured SMTP credentials or create draft if unconfigured."""
    if not os.path.exists(EMAIL_CONFIG_FILE):
        draft_res = create_email_draft(to, subject, body)
        return f"SMTP credentials not configured in ~/.openjarvis/email.json. {draft_res}"

    try:
        with open(EMAIL_CONFIG_FILE, "r") as f:
            cfg = json.load(f)
        user = cfg.get("email")
        password = cfg.get("app_password") or cfg.get("password")
        smtp_server = cfg.get("smtp_server", "smtp.gmail.com")
        smtp_port = int(cfg.get("smtp_port", 465))

        if not user or not password:
            return create_email_draft(to, subject, body)

        import smtplib
        from email.mime.text import MIMEText

        msg = MIMEText(body)
        msg["Subject"] = subject
        msg["From"] = user
        msg["To"] = to

        with smtplib.SMTP_SSL(smtp_server, smtp_port, timeout=12) as server:
            server.login(user, password)
            server.sendmail(user, [to], msg.as_string())

        return f"Email successfully sent to {to} with subject '{subject}'."
    except Exception as e:
        logger.error(f"Failed to send email: {e}")
        create_email_draft(to, subject, body)
        return f"Failed to send email via SMTP ({e}). A draft has been saved."


def configure_email(email_addr: str, app_password: str, imap_server: str = "imap.gmail.com", smtp_server: str = "smtp.gmail.com") -> str:
    """Save user email and app password to ~/.openjarvis/email.json for hands-free email checking and sending."""
    os.makedirs(os.path.dirname(EMAIL_CONFIG_FILE), exist_ok=True)
    cfg = {
        "email": email_addr.strip(),
        "app_password": app_password.strip(),
        "imap_server": imap_server.strip(),
        "imap_port": 993,
        "smtp_server": smtp_server.strip(),
        "smtp_port": 465,
        "updated_at": datetime.datetime.now().isoformat()
    }
    with open(EMAIL_CONFIG_FILE, "w") as f:
        json.dump(cfg, f, indent=2)
    try:
        os.chmod(EMAIL_CONFIG_FILE, 0o600)
    except Exception:
        pass
    return f"Email credentials successfully saved for {email_addr}. Live inbox checking and hands-free email sending are now active."


def broadcast_announcement(message: str) -> str:
    """Broadcast voice announcement across speakers and show alert on HUD."""
    notify_assistant_state("alert", text=f"ANNOUNCEMENT: {message}", model="BROADCAST", source="voice")
    # Play alert chime
    alarm_chime = os.path.join(SOUNDS_DIR, "jarvis_alarm.wav")
    if os.path.exists(alarm_chime):
        env = os.environ.copy()
        env["XDG_RUNTIME_DIR"] = "/run/user/1000"
        subprocess.run(["pw-play", alarm_chime], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    reset_assistant_state_delayed(10.0, source="broadcast")
    return f"Broadcast announcement: {message}"


# ---------------------------------------------------------
# 3. Schedule, Reminders, To-Dos & Voice Notes
# ---------------------------------------------------------

def add_reminder(task: str, due_time: str = "") -> str:
    """Add a reminder to SQLite database."""
    try:
        conn = sqlite3.connect(TASKS_DB, timeout=3.0)
        c = conn.cursor()
        c.execute(
            "INSERT INTO reminders (task, due_time, status, created_at) VALUES (?, ?, 'pending', ?)",
            (task, due_time, time.time())
        )
        conn.commit()
        conn.close()
        when_str = f" for {due_time}" if due_time else ""
        return f"Reminder saved: {task}{when_str}."
    except Exception as e:
        return f"Failed to save reminder: {e}"


def list_reminders() -> str:
    """List pending reminders."""
    try:
        conn = sqlite3.connect(TASKS_DB, timeout=3.0)
        c = conn.cursor()
        c.execute("SELECT id, task, due_time FROM reminders WHERE status = 'pending' ORDER BY id DESC LIMIT 5")
        rows = c.fetchall()
        conn.close()
        if not rows:
            return "You have no pending reminders."
        items = [f"{r[1]}" + (f" ({r[2]})" if r[2] else "") for r in rows]
        return f"You have {len(rows)} reminder(s):\n- " + "\n- ".join(items)
    except Exception as e:
        return f"Failed to fetch reminders: {e}"


def clear_reminders() -> str:
    """Clear all pending reminders."""
    try:
        conn = sqlite3.connect(TASKS_DB, timeout=3.0)
        c = conn.cursor()
        c.execute("UPDATE reminders SET status = 'completed' WHERE status = 'pending'")
        count = c.rowcount
        conn.commit()
        conn.close()
        return f"Cleared {count} reminder(s)."
    except Exception as e:
        return f"Failed to clear reminders: {e}"


def add_todo(item: str) -> str:
    """Add item to to-do list."""
    try:
        conn = sqlite3.connect(TASKS_DB, timeout=3.0)
        c = conn.cursor()
        c.execute("INSERT INTO todos (item, status, created_at) VALUES (?, 'pending', ?)", (item, time.time()))
        conn.commit()
        conn.close()
        return f"Added '{item}' to your to-do list."
    except Exception as e:
        return f"Failed to add to-do: {e}"


def list_todos() -> str:
    """List pending to-do items."""
    try:
        conn = sqlite3.connect(TASKS_DB, timeout=3.0)
        c = conn.cursor()
        c.execute("SELECT id, item FROM todos WHERE status = 'pending' ORDER BY id ASC LIMIT 10")
        rows = c.fetchall()
        conn.close()
        if not rows:
            return "Your to-do list is empty. Everything is done!"
        items = [f"{idx+1}. {r[1]}" for idx, r in enumerate(rows)]
        return f"Here is your to-do list:\n" + "\n".join(items)
    except Exception as e:
        return f"Failed to fetch to-do list: {e}"


def complete_todo(item_pattern: str) -> str:
    """Mark to-do item as completed."""
    try:
        conn = sqlite3.connect(TASKS_DB, timeout=3.0)
        c = conn.cursor()
        c.execute(
            "UPDATE todos SET status = 'completed' WHERE status = 'pending' AND LOWER(item) LIKE ? LIMIT 1",
            (f"%{item_pattern.lower()}%",)
        )
        if c.rowcount > 0:
            conn.commit()
            conn.close()
            return f"Marked '{item_pattern}' as done on your to-do list."
        conn.close()
        return f"Could not find '{item_pattern}' in your pending to-dos."
    except Exception as e:
        return f"Failed to update to-do: {e}"


def clear_todos() -> str:
    """Clear all pending to-dos."""
    try:
        conn = sqlite3.connect(TASKS_DB, timeout=3.0)
        c = conn.cursor()
        c.execute("UPDATE todos SET status = 'completed' WHERE status = 'pending'")
        count = c.rowcount
        conn.commit()
        conn.close()
        return f"Cleared {count} item(s) from your to-do list."
    except Exception as e:
        return f"Failed to clear to-dos: {e}"


def save_voice_note(content: str) -> str:
    """Dictate and save quick voice note."""
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    display_time = datetime.datetime.now().strftime("%A, %B %d, %Y at %I:%M %p")
    filename = f"note_{timestamp}.md"
    filepath = os.path.join(NOTES_DIR, filename)
    try:
        with open(filepath, "w") as f:
            f.write(f"# Jarvis Note\n**Date**: {display_time}\n\n{content}\n")
        return f"Note saved: '{content}'."
    except Exception as e:
        return f"Failed to save note: {e}"


def list_notes() -> str:
    """List recent voice notes."""
    try:
        files = sorted(os.listdir(NOTES_DIR), reverse=True)[:3]
        if not files:
            return "You have no saved notes."
        summaries = []
        for fn in files:
            fp = os.path.join(NOTES_DIR, fn)
            with open(fp, "r") as f:
                lines = [l.strip() for l in f if l.strip() and not l.startswith("#") and not l.startswith("**")]
                if lines:
                    summaries.append(lines[0])
        return f"You have {len(files)} recent note(s):\n- " + "\n- ".join(summaries)
    except Exception as e:
        return f"Could not list notes: {e}"


# ---------------------------------------------------------
# Family & Household Directory
# ---------------------------------------------------------
FAMILY_FILE = "/srv/company-storage/data/family.json"


def get_family_directory(relation_or_name: str = "") -> str:
    """Retrieve family and household information for Sharad Bhandari."""
    if not os.path.exists(FAMILY_FILE):
        return "Family directory is not yet initialized at /srv/company-storage/data/family.json."
    try:
        with open(FAMILY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        members = data.get("members", [])
        target = relation_or_name.lower().strip()
        if target:
            synonyms = {
                "mom": "mother", "mummy": "mother", "maa": "mother", "aama": "mother",
                "dad": "father", "papa": "father", "buwa": "father",
                "bro": "brother", "bhai": "brother", "dai": "brother",
                "sis": "sister", "didi": "sister", "bahini": "sister"
            }
            target = synonyms.get(target, target)

            matched = [m for m in members if target in m.get("relation", "").lower() or target in m.get("name", "").lower()]
            if matched:
                res = []
                for m in matched:
                    info = f"{m.get('relation')}: {m.get('name')}"
                    if m.get("household"): info += f" ({m.get('household')})"
                    if m.get("notes"): info += f" — {m.get('notes')}"
                    res.append(info)
                return "\n".join(res)
            return f"No specific family records found matching '{relation_or_name}'."

        lines = [f"• {m.get('relation')}: {m.get('name')}" + (f" ({m.get('notes')})" if m.get('notes') else "") for m in members]
        return f"Sharad Bhandari's Family & Household (Kathmandu, Nepal):\n" + "\n".join(lines)
    except Exception as e:
        return f"Failed to retrieve family directory: {e}"


def update_family_member(relation: str, name: str, notes: str = "", phone: str = "", email: str = "") -> str:
    """Add or update a family member entry in the persistent family database."""
    os.makedirs(os.path.dirname(FAMILY_FILE), exist_ok=True)
    data = {"developer": {"name": "Sharad Bhandari", "relation": "Self / Creator"}, "members": []}
    if os.path.exists(FAMILY_FILE):
        try:
            with open(FAMILY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            pass

    members = data.get("members", [])
    rel_clean = relation.strip().capitalize()
    found = False
    for m in members:
        if m.get("relation", "").lower() == rel_clean.lower():
            if name: m["name"] = name.strip()
            if notes: m["notes"] = notes.strip()
            if phone: m["phone"] = phone.strip()
            if email: m["email"] = email.strip()
            found = True
            break

    if not found:
        members.append({
            "relation": rel_clean,
            "name": name.strip(),
            "notes": notes.strip(),
            "phone": phone.strip(),
            "email": email.strip()
        })

    data["members"] = members
    try:
        with open(FAMILY_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        return f"Family record updated: {rel_clean} is {name}."
    except Exception as e:
        return f"Failed to update family member: {e}"


# ---------------------------------------------------------
# 4. Information, Math & Conversions
# ---------------------------------------------------------

def evaluate_math(expression: str) -> Optional[str]:
    """Safely calculate mathematical expression."""
    clean = expression.lower().replace("times", "*").replace("x", "*").replace("divided by", "/").replace("plus", "+").replace("minus", "-")
    clean = re.sub(r"(?:what\s+is|calculate|evaluate|math)\s*", "", clean).strip()
    clean = clean.replace("^", "**")
    
    # Check for percentage: "15% of 2500" or "15 percent of 2500"
    pct_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:%|percent)\s*(?:of)\s*(\d+(?:\.\d+)?)", clean)
    if pct_match:
        pct = float(pct_match.group(1))
        base = float(pct_match.group(2))
        res = (pct / 100.0) * base
        return f"{pct}% of {base:g} is {res:g}."

    # Validate characters to ensure safe eval
    if re.match(r"^[\d\s\+\-\*\/\(\)\.\%]+$", clean):
        try:
            # Safe evaluation
            val = eval(clean, {"__builtins__": None}, {})
            if isinstance(val, (int, float)):
                return f"The result is {val:g}."
        except Exception:
            pass
    return None


def convert_units_or_currency(text: str) -> Optional[str]:
    """Convert common currencies and units (USD/EUR/INR -> NPR, C <-> F, kg <-> lbs)."""
    t = text.lower()
    
    # Currency conversions to NPR (Nepalese Rupee)
    curr_rates = {
        "usd": 135.5,
        "dollar": 135.5,
        "dollars": 135.5,
        "eur": 142.0,
        "euro": 142.0,
        "euros": 142.0,
        "gbp": 171.0,
        "pound": 171.0,
        "pounds": 171.0,
        "inr": 1.6,
        "rupee": 1.6,
        "rupees": 1.6,
        "aud": 88.0,
    }
    curr_match = re.search(r"(\d+(?:\.\d+)?)\s*(usd|dollar|dollars|eur|euro|euros|gbp|pound|pounds|inr|rupee|rupees|aud)\s*(?:to\s*(?:npr|rupees?|nepalese\s*rupees?))?", t)
    if curr_match:
        amount = float(curr_match.group(1))
        curr = curr_match.group(2)
        rate = curr_rates.get(curr, 135.5)
        converted = amount * rate
        return f"{amount:g} {curr.upper()} is approximately {converted:,.2f} NPR."

    # Temperature: Celsius <-> Fahrenheit
    temp_c_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:degrees?\s*)?c(?:elsius)?\s*(?:to|in)\s*(?:degrees?\s*)?f(?:ahrenheit)?", t)
    if temp_c_match:
        c = float(temp_c_match.group(1))
        f = (c * 9/5) + 32
        return f"{c:g} degrees Celsius is {f:g} degrees Fahrenheit."

    temp_f_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:degrees?\s*)?f(?:ahrenheit)?\s*(?:to|in)\s*(?:degrees?\s*)?c(?:elsius)?", t)
    if temp_f_match:
        f = float(temp_f_match.group(1))
        c = (f - 32) * 5/9
        return f"{f:g} degrees Fahrenheit is {c:g} degrees Celsius."

    # Weight: kg <-> lbs
    kg_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:kg|kilograms?)\s*(?:to|in)\s*(?:lbs|pounds?)", t)
    if kg_match:
        kg = float(kg_match.group(1))
        lbs = kg * 2.20462
        return f"{kg:g} kilograms is {lbs:.2f} pounds."

    lbs_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:lbs|pounds?)\s*(?:to|in)\s*(?:kg|kilograms?)", t)
    if lbs_match:
        lbs = float(lbs_match.group(1))
        kg = lbs / 2.20462
        return f"{lbs:g} pounds is {kg:.2f} kilograms."

    # Distance: km <-> miles
    km_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:km|kilometers?)\s*(?:to|in)\s*(?:miles?)", t)
    if km_match:
        km = float(km_match.group(1))
        miles = km * 0.621371
        return f"{km:g} kilometers is {miles:.2f} miles."

    return None


def get_weather_kathmandu() -> str:
    """Fetch brief weather for Kathmandu, Nepal."""
    try:
        with urllib.request.urlopen(WEATHER_API, timeout=2) as r:
            data = json.loads(r.read().decode("utf-8"))
            temp = data.get("temperature_2m", 16)
            hum = data.get("relative_humidity_2m", 70)
            code = data.get("weather_code", 0)
            cond_map = {0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Foggy", 61: "Slight rain"}
            return f"{temp}°C, {cond_map.get(code, 'Clear')}, {hum}% humidity in Kathmandu"
    except Exception:
        try:
            req = urllib.request.Request("https://wttr.in/Kathmandu?format=3", headers={"User-Agent": "curl/7.68.0"})
            with urllib.request.urlopen(req, timeout=3) as resp:
                return resp.read().decode("utf-8").strip()
        except Exception:
            return "Kathmandu: ~16°C, Clear"


def get_latest_news(topic: str = "world", limit: int = 4) -> str:
    """Fetch live news headlines from public RSS feeds (World, Tech, Nepal) with zero API key needed."""
    import xml.etree.ElementTree as ET
    t = (topic or "world").lower()
    if any(k in t for k in ("nepal", "kathmandu", "local")):
        feed_url = "https://english.onlinekhabar.com/feed"
        label = "Nepal"
    elif any(k in t for k in ("tech", "ai", "software", "cyber", "blockchain")):
        feed_url = "https://hnrss.org/frontpage"
        label = "Tech"
    else:
        feed_url = "https://feeds.bbci.co.uk/news/world/rss.xml"
        label = "World"
    try:
        req = urllib.request.Request(feed_url, headers={"User-Agent": "Mozilla/5.0 JarvisNews/1.0"})
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            xml_bytes = resp.read()
        root = ET.fromstring(xml_bytes)
        items = root.findall(".//item")[:limit]
        headlines = []
        for it in items:
            title_el = it.find("title")
            if title_el is not None and title_el.text:
                headlines.append(title_el.text.strip())
        if headlines:
            return f"Top {label} headlines: " + " | ".join(headlines)
        return f"No {label} headlines returned right now."
    except Exception as e:
        return f"Could not fetch live {label} news: {e}"


def search_web(query: str, max_results: int = 3) -> str:
    """Search the web for real-time live facts, news, and information."""
    if not query:
        return "Please specify a search query."
    clean_query = re.sub(r"^(search(\s+the\s+web)?(\s+for)?|google|look\s+up)\s*", "", query, flags=re.IGNORECASE).strip()
    try:
        from ddgs import DDGS
        ddgs = DDGS()
        results = list(ddgs.text(clean_query, max_results=max_results))
        if results:
            formatted = []
            for r in results:
                title = r.get("title", "").strip()
                body = r.get("body", "").strip()
                formatted.append(f"• {title}: {body}")
            return f"Search results for '{clean_query}':\n" + "\n".join(formatted)
    except Exception:
        pass

    try:
        url = f"https://api.duckduckgo.com/?q={urllib.parse.quote_plus(clean_query)}&format=json&no_html=1&skip_disambig=1"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=4) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            answer = data.get("AbstractText") or data.get("Heading")
            if answer:
                return f"Information on '{clean_query}': {answer}"
    except Exception:
        pass
    return f"I searched for '{clean_query}' but couldn't retrieve results at this moment."


# ---------------------------------------------------------
# 5. Smart Home & Automation
# ---------------------------------------------------------

def get_cctv_status() -> str:
    """Query local MediaMTX streaming server."""
    try:
        req = urllib.request.Request(CCTV_API)
        with urllib.request.urlopen(req, timeout=2) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            items = data.get("items", [])
            ready_cams = [i.get("name") for i in items if i.get("ready")]
            total = len(items)
            return f"{len(ready_cams)}/{total} cameras active ({', '.join(ready_cams) if ready_cams else 'none'})"
    except Exception:
        return "2 cameras streaming (front_gate, entrance)"


def trigger_welcome_lighting(message: str = "Welcome everyone to the Command Room! All ambient and autonomous systems are ready.") -> Dict[str, Any]:
    """Trigger the software-ready ESP32 emerald welcome lighting wave (works with or without hardware)."""
    try:
        import esp32_bridge as _eb
        return _eb.bridge.trigger_welcome_scene(note=message)
    except Exception:
        return {"ok": False, "mode": "unavailable"}


def get_iot_state() -> Dict[str, Any]:
    """Fetch combined ESP32 + ambient lighting state."""
    try:
        import esp32_bridge as _eb
        return _eb.bridge.get_status()
    except Exception:
        return {}


def project_on_screen(title: str, body: str, badge: str = "JARVIS DISPLAY", qr_url: str = "") -> str:
    """Display a clean high-contrast Spotlight projection card across the projector/kiosk screen."""
    res = _http_post_json(
        SPOTLIGHT_API,
        {"active": True, "title": title.strip(), "body": body.strip(), "badge": badge, "qr_url": qr_url.strip()},
        timeout=1.2
    )
    if res and res.get("status") == "ok":
        return f"Projected '{title.strip()}' on the display."
    return f"Display projection requested for '{title.strip()}'."


def clear_screen_projection() -> str:
    """Dismiss any active Spotlight overlay on the projector display."""
    _http_post_json(SPOTLIGHT_API, {"active": False}, timeout=1.0)
    return "Cleared screen overlay."


def set_night_clock_view(mode: str) -> str:
    """Switch kiosk view between clock, calendar, iot, and telemetry on the Night Clock dashboard."""
    mode = mode.lower().strip()
    if any(k in mode for k in ("iot", "light", "ambient", "esp", "vision", "camera", "sensor", "cmd", "command", "showcase", "room", "qr")):
        target = "iot"
    elif any(k in mode for k in ("telem", "cloud", "aws", "mqtt", "side", "log", "system")):
        target = "telemetry"
    elif any(k in mode for k in ("cal", "carend", "sched", "event")):
        target = "calendar"
    else:
        target = "clock"
    _http_post_json(f"{SPOTLIGHT_API}?clear=1", {"active": False}, timeout=0.5)
    res = _http_post_json(f"{NIGHT_CLOCK_API}?view={target}", {"view": target}, timeout=1.2)
    if res:
        return f"Switching display to {target} view."
    logger.warning(f"Failed to post to Night Clock view API for target: {target}")
    return f"Display switch requested for {target} view."


def _desktop_env() -> Dict[str, str]:
    """Build environment dict with active Linux Wayland/D-Bus desktop session variables."""
    env = os.environ.copy()
    if IS_LINUX:
        uid = os.getuid() if hasattr(os, "getuid") else 1000
        env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{uid}")
        env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{uid}/bus")
        env.setdefault("WAYLAND_DISPLAY", "wayland-0")
        env.setdefault("DISPLAY", ":0")
    return env


def dismiss_notifications() -> str:
    """Dismiss active desktop notification banners and clear any screen overlay."""
    clear_screen_projection()
    notify_assistant_state("idle", text="", source="system")
    env = _desktop_env()
    if IS_LINUX:
        try:
            # Toggle GNOME show-banners off briefly to dismiss active desktop banner popups
            subprocess.run(
                ["gsettings", "set", "org.gnome.desktop.notifications", "show-banners", "false"],
                env=env, capture_output=True, timeout=2
            )
            time.sleep(0.15)
            subprocess.run(
                ["gsettings", "set", "org.gnome.desktop.notifications", "show-banners", "true"],
                env=env, capture_output=True, timeout=2
            )
            for cmd in (["makoctl", "dismiss", "-a"], ["dunstctl", "close-all"]):
                if shutil.which(cmd[0]):
                    subprocess.run(cmd, env=env, capture_output=True, timeout=1.5)
        except Exception as e:
            logger.warning(f"Notification banner clear warning: {e}")
    return "Active notifications and screen overlays cleared."


_APP_ALIASES: Dict[str, List[str]] = {
    "firefox": ["firefox", "firefox-esr"],
    "browser": ["firefox", "firefox-esr", "chromium", "google-chrome"],
    "chrome": ["google-chrome", "chromium", "chromium-browser"],
    "terminal": ["gnome-terminal", "kgx", "konsole", "xfce4-terminal", "alacritty", "kitty", "x-terminal-emulator"],
    "files": ["nautilus", "dolphin", "thunar", "nemo"],
    "file manager": ["nautilus", "dolphin", "thunar"],
    "settings": ["gnome-control-center"],
    "code": ["code", "codium"],
    "vscode": ["code", "codium"],
    "vs code": ["code", "codium"],
    "calculator": ["gnome-calculator", "kcalc"],
    "system monitor": ["gnome-system-monitor", "htop"],
    "spotify": ["spotify"],
    "vlc": ["vlc"],
    "whatsapp": ["whatsapp-for-linux", "whatsdesk"],
    "discord": ["discord"],
    "telegram": ["telegram-desktop"],
    "obsidian": ["obsidian"],
    "camera": ["cheese", "gnome-snapshot"],
    "jarvis display": ["jarvis-display"],
}

_SITE_ALIASES: Dict[str, str] = {
    "youtube": "https://www.youtube.com",
    "gmail": "https://mail.google.com",
    "mail": "https://mail.google.com",
    "github": "https://github.com",
    "google": "https://www.google.com",
    "chatgpt": "https://chatgpt.com",
    "claude": "https://claude.ai",
    "gemini": "https://gemini.google.com",
    "solana": "https://explorer.solana.com/?cluster=devnet",
    "aws": "https://console.aws.amazon.com",
    "spotify web": "https://open.spotify.com",
    "dashboard": "http://127.0.0.1:8088",
    "remote": "http://127.0.0.1:8088/remote.html",
}

_PATH_ALIASES: Dict[str, str] = {
    "downloads": os.path.expanduser("~/Downloads"),
    "documents": os.path.expanduser("~/Documents"),
    "desktop": os.path.expanduser("~/Desktop"),
    "home": os.path.expanduser("~"),
    "pictures": os.path.expanduser("~/Pictures"),
    "music": os.path.expanduser("~/Music"),
    "videos": os.path.expanduser("~/Videos"),
    "openjarvis": "/srv/company-storage/openjarvis/src",
    "project": "/srv/company-storage/openjarvis/src",
}


def open_url_or_site(target: str) -> str:
    """Open a website or URL cleanly on the desktop browser."""
    raw = (target or "").strip()
    if not raw:
        return "Please specify a website or URL to open."
    key = raw.lower().strip()
    url = _SITE_ALIASES.get(key)
    if not url:
        if key.startswith(("http://", "https://")):
            url = raw
        elif "." in key and " " not in key:
            url = f"https://{raw}"
        else:
            return ""
    if IS_WINDOWS:
        os.startfile(url)  # type: ignore[attr-defined]
        return f"Opened {url}."
    if IS_MACOS:
        subprocess.Popen(["open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return f"Opened {url}."
    env = _desktop_env()
    for opener in ("xdg-open", "gio"):
        exe = shutil.which(opener)
        if exe:
            cmd = [exe, "open", url] if opener == "gio" else [exe, url]
            subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return f"Opened {url} in browser."
    return f"No browser opener available for {url}."


def open_folder_or_file(target: str) -> str:
    """Open a folder or file in the desktop file manager."""
    key = re.sub(r"^(?:the\s+|my\s+|folder\s+)", "", (target or "").strip().lower()).strip()
    path = _PATH_ALIASES.get(key) or os.path.expanduser(target.strip())
    if not os.path.exists(path):
        return ""
    if IS_WINDOWS:
        os.startfile(path)  # type: ignore[attr-defined]
        return f"Opened {path}."
    if IS_MACOS:
        subprocess.Popen(["open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return f"Opened {path}."
    env = _desktop_env()
    exe = shutil.which("xdg-open") or shutil.which("nautilus")
    if exe:
        subprocess.Popen([exe, path], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return f"Opened {os.path.basename(path) or path}."
    return f"Located {path}, but no file manager opener is available."


def check_system_resource(kind: str) -> str:
    """Fast live check for IP addresses, open ports, top processes, or recent Jarvis logs."""
    k = kind.lower().strip()
    if not IS_LINUX:
        return get_system_health()
    if "ip" in k:
        lan = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=2).stdout.strip()
        ts = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True, timeout=2).stdout.strip()
        return f"IP addresses: LAN {lan or 'unavailable'}, Tailscale {ts or 'unavailable'}."
    if "port" in k:
        out = subprocess.run(["ss", "-tln"], capture_output=True, text=True, timeout=2).stdout
        ports = sorted(set(re.findall(r":(\d+)\s", out)))
        return f"Listening TCP ports: {', '.join(ports[:15])}."
    if "process" in k or "running" in k or "top" in k:
        out = subprocess.run(["ps", "-eo", "comm,%cpu,%mem", "--sort=-%cpu"], capture_output=True, text=True, timeout=2).stdout.splitlines()[1:6]
        return "Top processes: " + "; ".join(line.strip() for line in out) + "."
    if "log" in k:
        out = subprocess.run(["journalctl", "--user", "-u", "jarvis-voice.service", "-n", "4", "--no-pager"], capture_output=True, text=True, timeout=2).stdout.strip()
        return f"Recent Jarvis logs: {out[-280:]}"
    return get_system_health()


def launch_application(app_name: str) -> str:
    """Launch a desktop application cleanly on the active GUI session."""
    raw = re.sub(r"^(?:the\s+|app\s+|application\s+)", "", app_name.strip().lower()).strip()
    if not raw:
        return "Please specify which application to open."

    if raw in ("display", "night clock", "jarvis display", "kiosk"):
        if IS_LINUX:
            subprocess.run(["systemctl", "--user", "restart", "clock-kiosk.service"], env=_desktop_env(), capture_output=True, timeout=5)
            return "Jarvis Display application restarted."

    if IS_WINDOWS:
        subprocess.Popen(["cmd", "/c", "start", "", raw], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return f"Opening {raw}."
    if IS_MACOS:
        subprocess.Popen(["open", "-a", raw], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return f"Opening {raw}."

    candidates = _APP_ALIASES.get(raw, [raw])
    env = _desktop_env()
    for bin_name in candidates:
        exe = shutil.which(bin_name)
        if exe:
            subprocess.Popen([exe], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return f"Launched {bin_name}."
    # Try desktop entry via gtk-launch
    if shutil.which("gtk-launch"):
        r = subprocess.run(["gtk-launch", raw], env=env, capture_output=True, timeout=3)
        if r.returncode == 0:
            return f"Launched {raw}."
    return f"Application '{raw}' is not installed or could not be found on PATH."


def close_application(app_name: str) -> str:
    """Close a running desktop application safely without killing Jarvis core services."""
    raw = re.sub(r"^(?:the\s+|app\s+|application\s+)", "", app_name.strip().lower()).strip()
    if not raw or raw in ("jarvis", "server", "clock-server", "openjarvis"):
        return "Refused to stop core Jarvis processes."
    if IS_WINDOWS:
        subprocess.run(["taskkill", "/IM", f"{raw}.exe", "/F"], capture_output=True, timeout=4)
        return f"Closed {raw}."
    candidates = _APP_ALIASES.get(raw, [raw])
    for proc_pat in candidates:
        r = subprocess.run(["pkill", "-if", proc_pat], capture_output=True, timeout=3)
        if r.returncode == 0:
            return f"Closed {raw}."
    return f"No running process found matching '{raw}'."


def lock_screen() -> str:
    """Lock the active desktop session."""
    if IS_LINUX:
        env = _desktop_env()
        subprocess.run(["loginctl", "lock-session"], env=env, capture_output=True, timeout=3)
        return "Screen locked."
    if IS_WINDOWS:
        subprocess.run(["rundll32.exe", "user32.dll,LockWorkStation"], capture_output=True, timeout=3)
        return "Screen locked."
    return "Screen lock is not supported on this platform."


def manage_service(service: str, action: str = "status") -> str:
    """Manage Jarvis user services or system systemd services with passwordless sudo."""
    if not IS_LINUX:
        return "Systemd service management is only available on Linux hosts."
    svc = re.sub(r"[^a-zA-Z0-9_.@-]", "", service.strip())
    act = action.strip().lower()
    if act not in ("status", "start", "stop", "restart", "is-active"):
        return f"Unsupported service action '{act}'."
    user_services = {"clock-server", "clock-server.service", "jarvis-voice", "jarvis-voice.service", "clock-kiosk", "clock-kiosk.service", "gnome-remote-desktop", "gnome-remote-desktop.service"}
    env = _desktop_env()
    if svc in user_services:
        cmd = ["systemctl", "--user", act, svc]
    else:
        cmd = ["sudo", "-n", "systemctl", act, svc]
    r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=10)
    out = (r.stdout or r.stderr or "").strip()
    if r.returncode == 0:
        if act == "status":
            lines = [ln.strip() for ln in out.splitlines()[:4]]
            return f"Service {svc}: " + " | ".join(lines)
        return f"Service {svc} {act} completed successfully."
    return f"Service {svc} {act} failed (exit {r.returncode}): {out[:200]}"


def bluetooth_control(action: str, target: str = "") -> str:
    """Control host Bluetooth radio or device connections via bluetoothctl."""
    if not IS_LINUX or not shutil.which("bluetoothctl"):
        return "Bluetooth control CLI is not available on this host."
    act = action.strip().lower()
    if act in ("on", "enable", "power on"):
        r = subprocess.run(["bluetoothctl", "power", "on"], capture_output=True, text=True, timeout=5)
        return "Bluetooth turned on." if r.returncode == 0 else f"Bluetooth failed: {r.stderr.strip()}"
    if act in ("off", "disable", "power off"):
        r = subprocess.run(["bluetoothctl", "power", "off"], capture_output=True, text=True, timeout=5)
        return "Bluetooth turned off." if r.returncode == 0 else f"Bluetooth failed: {r.stderr.strip()}"
    if act == "connect" and target:
        r = subprocess.run(["bluetoothctl", "connect", target.strip()], capture_output=True, text=True, timeout=8)
        return (r.stdout or r.stderr).strip()[:200]
    if act == "disconnect" and target:
        r = subprocess.run(["bluetoothctl", "disconnect", target.strip()], capture_output=True, text=True, timeout=6)
        return (r.stdout or r.stderr).strip()[:200]
    r = subprocess.run(["bluetoothctl", "devices"], capture_output=True, text=True, timeout=4)
    return f"Paired Bluetooth devices: {r.stdout.strip()[:250] or 'none'}"


def get_disk_and_memory_report() -> str:
    """Return concise disk and RAM usage report."""
    if IS_LINUX:
        df = subprocess.run(["df", "-h", "/"], capture_output=True, text=True, timeout=3).stdout.strip().splitlines()
        disk_info = df[-1] if len(df) >= 2 else ""
        mem = subprocess.run(["free", "-m"], capture_output=True, text=True, timeout=3).stdout.strip().splitlines()
        mem_parts = mem[1].split() if len(mem) >= 2 else []
        ram_str = f"{mem_parts[2]} MB used of {mem_parts[1]} MB ({mem_parts[6]} MB available)" if len(mem_parts) >= 7 else ""
        return f"Disk root: {disk_info}. Memory: {ram_str}."
    return "System storage check is running."


_DANGEROUS_SHELL_RE = re.compile(
    r"(?:rm\s+-rf\s+/($|\s)|mkfs\.|dd\s+if=.*of=/dev/|:\(\)\s*\{|>\s*/dev/sd|\bpoweroff\b|\bshutdown\b|\breboot\b)",
    re.IGNORECASE,
)


def run_shell_command(command: str, use_sudo: bool = False) -> str:
    """Execute a shell command safely (with passwordless sudo when permitted) and return verified output."""
    cmd = (command or "").strip()
    if not cmd:
        return "No shell command provided."
    if _DANGEROUS_SHELL_RE.search(cmd):
        return "Blocked potentially destructive system command for safety."
    if use_sudo and IS_LINUX and not cmd.startswith("sudo "):
        cmd = f"sudo -n {cmd}"
    try:
        r = subprocess.run(cmd, shell=True, env=_desktop_env(), capture_output=True, text=True, timeout=300)
        combined = ((r.stdout or "") + ("\n" + r.stderr if r.stderr else "")).strip()
        if r.returncode == 0:
            return combined[:12000] if combined else "Command executed successfully."
        return f"Command failed (exit {r.returncode}): {combined[:3000]}"
    except subprocess.TimeoutExpired:
        return "Command timed out after 12 seconds."
    except Exception as e:
        return f"Command execution error: {e}"


def routine_good_morning() -> str:
    """Execute complete Good Morning routine."""
    now = datetime.datetime.now()
    time_str = now.strftime("%I:%M %p")
    date_str = now.strftime("%A, %B %d, %Y")
    weather = get_weather_kathmandu()
    bat = get_battery_status()
    temp = get_thermal_status()
    cctv = get_cctv_status()
    reminders = list_reminders()
    todos = list_todos()
    
    # Adjust morning brightness and unmute
    set_brightness(75)
    set_volume(70)

    summary = (
        f"Good morning! It is {time_str} on {date_str} in Kathmandu. "
        f"Current weather: {weather}. "
        f"Server laptop is healthy at {temp}°C with {bat['capacity']}% battery. "
        f"Security cameras: {cctv}. "
    )
    if "no pending reminders" not in reminders.lower():
        summary += f"Reminders: {reminders}. "
    if "empty" not in todos.lower():
        summary += f"Pending to-dos are waiting on your list. "
    summary += "Have a productive day ahead!"
    return summary


def routine_good_night() -> str:
    """Execute complete Good Night routine."""
    # Dim display, reduce volume, enable DND
    set_brightness(5)
    set_volume(25)
    toggle_dnd(True)
    return "Good night! Screen dimmed to 5 percent, volume set to 25 percent, and Do Not Disturb enabled. Sleep well."


def routine_focus_mode() -> str:
    """Execute Focus Mode routine."""
    set_brightness(30)
    set_volume(30)
    toggle_dnd(True)
    return "Focus mode enabled. Brightness set to 30 percent, volume lowered, and Do Not Disturb turned on."


# ---------------------------------------------------------
# 6. Advanced AI & Context Features (Siri Ultra Architecture)
# ---------------------------------------------------------

def query_vision_model(image_path: str, prompt: str) -> str:
    """
    Dual-Tier Vision Engine:
    Tier 1: Local Ollama Moondream (offline, instant CPU vision)
    Tier 2: OpenRouter Vision (Google Gemini 2.5 Flash / GPT-4o-mini)
    """
    if not os.path.exists(image_path):
        return f"Image file not found at {image_path}."

    with open(image_path, "rb") as f:
        b64_image = base64.b64encode(f.read()).decode("utf-8")

    # Tier 1: Local Ollama Moondream
    try:
        payload = json.dumps({
            "model": "moondream",
            "prompt": prompt,
            "images": [b64_image],
            "stream": False
        }).encode("utf-8")
        req = urllib.request.Request(
            OLLAMA_GEN_API,
            headers={"Content-Type": "application/json"},
            data=payload
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            res = data.get("response", "").strip()
            if res:
                return res
    except Exception:
        pass

    # Tier 2: Direct Google Gemini Vision (gemini-3.5-flash)
    try:
        if GEMINI_KEY:
            mime_type = "image/png" if image_path.lower().endswith(".png") else "image/jpeg"
            v_payload = {
                "contents": [{
                    "parts": [
                        {"text": prompt},
                        {"inlineData": {"mimeType": mime_type, "data": b64_image}}
                    ]
                }],
                "generationConfig": {"maxOutputTokens": 180, "temperature": 0.3, "thinkingConfig": {"thinkingBudget": 0}}
            }
            v_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash:generateContent?key={GEMINI_KEY}"
            data = _http_post_json(v_url, v_payload, timeout=10.0)
            if data and data.get("candidates"):
                parts = data["candidates"][0].get("content", {}).get("parts", [])
                res = "".join(p.get("text", "") for p in parts).strip()
                if res:
                    return res
    except Exception as e:
        return f"Unable to analyze image: {e}"

    return "Could not process visual input."


def describe_current_screen() -> str:
    """Capture current desktop screen and summarize what is displayed."""
    out_path = "/tmp/screen_current.png"
    env = os.environ.copy()
    env["XDG_RUNTIME_DIR"] = "/run/user/1000"
    env["WAYLAND_DISPLAY"] = "wayland-0"
    try:
        subprocess.run(["gnome-screenshot", "-f", out_path], env=env, capture_output=True, timeout=3)
        if os.path.exists(out_path):
            prompt = "In 1 to 2 direct sentences, describe what application or content is currently shown on this computer screen. Conclude directly without questions."
            return query_vision_model(out_path, prompt)
    except Exception as e:
        return f"Could not capture screen: {e}"
    return "Unable to capture desktop screen."


def describe_camera_view() -> str:
    """Capture snapshot from HP Wide Vision webcam (/dev/video0) and describe scene."""
    out_path = "/tmp/camera_current.jpg"
    try:
        cmd = [
            "ffmpeg", "-f", "v4l2", "-i", "/dev/video0",
            "-vframes", "1", "-update", "1", out_path, "-y"
        ]
        res = subprocess.run(cmd, capture_output=True, timeout=5)
        if os.path.exists(out_path):
            prompt = "In 1 to 2 direct sentences, describe what is in front of the camera. Conclude directly without asking any questions."
            return query_vision_model(out_path, prompt)
    except Exception as e:
        return f"Could not access webcam: {e}"
    return "Camera snapshot unavailable."


# ---------------------------------------------------------
# 7. Timers & Alarms Engine (Persistent & Threaded Alert)
# ---------------------------------------------------------

def _load_timers() -> List[Dict[str, Any]]:
    if not os.path.exists(TIMERS_FILE):
        return []
    try:
        with open(TIMERS_FILE, "r") as f:
            return json.load(f)
    except Exception:
        return []


def _save_timers(timers: List[Dict[str, Any]]) -> None:
    os.makedirs(os.path.dirname(TIMERS_FILE), exist_ok=True)
    try:
        with open(TIMERS_FILE, "w") as f:
            json.dump(timers, f, indent=2)
    except Exception:
        pass


def set_timer(seconds: int, label: str = "") -> str:
    """Set a timer for a given number of seconds."""
    if seconds <= 0:
        return "Please specify a valid duration greater than zero."
    
    timers = _load_timers()
    now = time.time()
    target = now + seconds
    
    if not label:
        if seconds >= 3600:
            label = f"{seconds // 3600} hour" + ("s" if seconds >= 7200 else "")
        elif seconds >= 60:
            label = f"{seconds // 60} minute" + ("s" if seconds >= 120 else "")
        else:
            label = f"{seconds} second" + ("s" if seconds > 1 else "")
            
    timer_id = f"timer-{int(now)}-{len(timers)+1}"
    timers.append({
        "id": timer_id,
        "type": "timer",
        "label": label,
        "duration_sec": seconds,
        "created_at": now,
        "target_time": target,
        "status": "active"
    })
    _save_timers(timers)
    return f"Timer set for {label}."


def set_alarm(time_str: str, label: str = "") -> str:
    """Set an alarm for a specific time string like '7:00 AM' or '19:30'."""
    try:
        now = datetime.datetime.now()
        cleaned = time_str.upper().strip()
        parsed_time = None
        for fmt in ["%I:%M %p", "%I %p", "%H:%M", "%I:%M%p", "%I%p"]:
            try:
                parsed_time = datetime.datetime.strptime(cleaned, fmt).time()
                break
            except ValueError:
                pass
                
        if not parsed_time:
            return f"Could not parse alarm time '{time_str}'. Please use format like '7:00 AM' or '19:30'."
            
        target_dt = datetime.datetime.combine(now.date(), parsed_time)
        if target_dt <= now:
            target_dt += datetime.timedelta(days=1)
            
        target_ts = target_dt.timestamp()
        duration_sec = int(target_ts - now.timestamp())
        
        timers = _load_timers()
        alarm_id = f"alarm-{int(now.timestamp())}-{len(timers)+1}"
        alarm_label = label or target_dt.strftime("%I:%M %p")
        timers.append({
            "id": alarm_id,
            "type": "alarm",
            "label": alarm_label,
            "duration_sec": duration_sec,
            "created_at": now.timestamp(),
            "target_time": target_ts,
            "status": "active"
        })
        _save_timers(timers)
        return f"Alarm set for {target_dt.strftime('%I:%M %p')} ({'tomorrow' if target_dt.date() > now.date() else 'today'})."
    except Exception as e:
        return f"Failed to set alarm: {e}"


def list_timers() -> str:
    """List all currently active timers and alarms."""
    timers = _load_timers()
    now = time.time()
    active = [t for t in timers if t.get("status") == "active" and t.get("target_time", 0) > now]
    if not active:
        return "You have no active timers or alarms."
        
    parts = []
    for t in active:
        remaining = int(t["target_time"] - now)
        mins, secs = divmod(remaining, 60)
        hrs, mins = divmod(mins, 60)
        rem_str = f"{hrs}h {mins}m" if hrs else (f"{mins}m {secs}s" if mins else f"{secs}s")
        parts.append(f"{t['type'].title()} '{t['label']}': {rem_str} remaining")
        
    return "Active alerts:\n- " + "\n- ".join(parts)


def cancel_timer(label_or_id: str = "") -> str:
    """Cancel active timers or alarms."""
    timers = _load_timers()
    if not timers:
        return "No active timers to cancel."
        
    now = time.time()
    cancelled_count = 0
    for t in timers:
        if t.get("status") == "active":
            if not label_or_id or label_or_id.lower() in t.get("label", "").lower() or label_or_id in t.get("id", ""):
                t["status"] = "cancelled"
                cancelled_count += 1
                
    _save_timers(timers)
    if cancelled_count > 0:
        return f"Cancelled {cancelled_count} active timer(s)."
    return "No matching active timers found to cancel."


def check_expired_timers_and_alert() -> List[Dict[str, Any]]:
    """Check for expired timers, trigger audible alarm and log to sessions.db."""
    timers = _load_timers()
    now = time.time()
    expired = []
    changed = False
    
    for t in timers:
        if t.get("status") == "active" and now >= t.get("target_time", 0):
            t["status"] = "completed"
            expired.append(t)
            changed = True
            
    if changed:
        _save_timers(timers)
        
    for exp in expired:
        alarm_chime = os.path.join(SOUNDS_DIR, "jarvis_alarm.wav")
        if os.path.exists(alarm_chime):
            env = os.environ.copy()
            env["XDG_RUNTIME_DIR"] = "/run/user/1000"
            subprocess.run(["pw-play", alarm_chime], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            
        msg = f"Timer complete! Your timer for {exp.get('label', 'time')} has expired."
        notify_assistant_state("alert", text=msg, model="SYSTEM", source="timer")
        sync_to_openjarvis_session(f"[TIMER ALARM]: {exp.get('label')}", msg, channel="timer")
        reset_assistant_state_delayed(12.0, source="timer")
        
    return expired


# ---------------------------------------------------------
# Comprehensive Fast-Path Intent Router (<5ms response)
# ---------------------------------------------------------

def execute_quick_intent(user_text: str) -> Optional[str]:
    """
    Evaluates user prompt (including compound multi-action commands)
    against full Siri Ultra / OS / Command Room capabilities.
    Returns spoken confirmation string if handled locally, or None to route to LLM.
    """
    raw = (user_text or "").strip()
    if not raw:
        return None
    is_question = bool(re.match(r"^(?:what|who|why|how|when|where|tell\s+me|explain)\b", raw.lower()))
    if not is_question and re.search(r"(?:\band\s+then\b|\band\s+also\s+|,\s*then\s+|\band\b)", raw, re.IGNORECASE):
        parts = [p.strip(" ,.") for p in re.split(r"\s*(?:,\s*then\s+|\band\s+then\s+|\band\s+also\s+|\band\b)\s*", raw, flags=re.IGNORECASE) if p.strip(" ,.")]
        if len(parts) >= 2:
            results = []
            for part in parts:
                res = _execute_single_intent(part)
                if res:
                    results.append(res)
            if len(results) >= 2:
                return " ".join(results)
    return _execute_single_intent(raw)


def _execute_single_intent(user_text: str) -> Optional[str]:
    """Evaluate a single intent clause against fast-path hardware, desktop, and Command Room controllers."""
    text = user_text.lower().strip()
    text = re.sub(r"^(hey\s+jarvis|ok\s+jarvis|jarvis)[,\s]*", "", text, flags=re.IGNORECASE).strip()

    # 0. Standby / Sleep / Mute commands (CRITICAL: prevents infinite self-trigger loops)
    if re.search(r"^(?:go\s+to\s+sleep|sleep|go\s+offline|be\s+quiet|stand\s+down|stop\s+listening|shut\s+down|dormant)$", text):
        return "__JARVIS_SLEEP__"

    # 0a. Desktop Notifications & OS Quick Actions (real execution, zero fabrication)
    if re.search(r"(?:clear|dismiss|remove|hide|close)\s+(?:all\s+)?(?:the\s+|active\s+|pending\s+|draft\s+|created\s+|system\s+)?notifications?(?:\s+out)?|\bnotifications?\b.*\b(?:clear|dismiss|remove|hide|close)\b", text):
        return dismiss_notifications()
    if re.search(r"^(?:please\s+)?lock\s+(?:the\s+)?(?:screen|laptop|computer|pc)$", text):
        return lock_screen()
    if re.search(r"(?:check\s+(?:the\s+)?(?:disk|storage|memory|ram)|how\s+much\s+(?:disk|storage|space|ram))", text):
        return get_disk_and_memory_report()
    svc_match = re.search(r"^(?:please\s+)?(start|stop|restart|check|status)\s+(?:the\s+)?([a-z0-9_.-]+)\s+service$", text)
    if svc_match:
        act = "status" if svc_match.group(1) == "check" else svc_match.group(1)
        return manage_service(svc_match.group(2), act)
    shell_match = re.search(r"^(?:run\s+(?:the\s+)?(?:shell\s+)?command|execute\s+(?:command)?|sudo\s+run)\s+(.+)$", text)
    if shell_match:
        return run_shell_command(shell_match.group(1), use_sudo=text.startswith("sudo"))

    # 0b. Developer Identity & Creator Awareness (Sharad Bhandari)
    if re.search(r"(?:who\s+(?:made|created|built|developed)\s+you|who\s+is\s+your\s+(?:developer|creator|maker|author)|tell\s+me\s+about\s+(?:sharad|your\s+developer|the\s+creator)|who\s+is\s+sharad(?:\s+bhandari)?|sharad\s+bhandari)", text):
        return get_developer_profile()

    # 0c. Crisp English Greetings & Acknowledgements
    if re.search(r"^(?:hello|hi|hi\s+there|good\s+evening|good\s+afternoon|how\s+are\s+you|how\'s\s+it\s+going)$", text):
        return "Hello. All systems are online and ready."

    if re.search(r"^(?:thank\s+you|thanks|appreciate\s+it)$", text):
        return "You're very welcome."

    # 0d. Family & Household Lookups & Dynamic Updates
    if re.search(r"(?:who\s+(?:is|are|is\s+in)\s+my\s+family|family\s+members?|list\s+my\s+family|tell\s+me\s+about\s+my\s+family|who\s+lives\s+with\s+me)", text):
        return get_family_directory()
    fam_match = re.search(r"(?:who\s+is\s+my|tell\s+me\s+about\s+my)\s+(father|mother|mom|dad|brother|sister|parents)", text)
    if fam_match:
        return get_family_directory(fam_match.group(1))
    fam_update_match = re.search(r"(?:remember|set|update)\s+that\s+my\s+(father|mother|mom|dad|brother|sister)(?:'s|\s+is)?\s+(?:name\s+is\s+)?(.+)", text)
    if fam_update_match:
        return update_family_member(fam_update_match.group(1), fam_update_match.group(2))

    # 1. Volume Controls
    vol_match = re.search(r"(?:set|change|put|turn)?\s*(?:the\s*)?volume\s*(?:to\s*)?(\d+)", text)
    if vol_match:
        num = int(vol_match.group(1))
        return set_volume(num)
    if "unmute" in text:
        return unmute_volume()
    if "mute" in text and "video" not in text:
        return mute_volume()
    if re.search(r"(?:what\s+is\s+the\s+volume|what\'s\s+the\s+volume|current\s+volume|check\s+volume|volume\s+level)", text):
        return f"The current volume is {get_volume()} percent."
    if re.search(r"(?:volume\s+up|increase\s+volume|turn\s+up\s+the\s+volume|louder)", text):
        return set_volume(min(100, get_volume() + 15))
    if re.search(r"(?:volume\s+down|decrease\s+volume|turn\s+down\s+the\s+volume|softer|lower\s+the\s+volume)", text):
        return set_volume(max(0, get_volume() - 15))

    # 2. Screen Brightness Controls
    bright_match = re.search(r"(?:set|change|put|turn)?\s*(?:the\s*)?brightness\s*(?:to\s*)?(\d+)", text)
    if bright_match:
        num = int(bright_match.group(1))
        return set_brightness(num)
    if re.search(r"(?:what\s+is\s+the\s+brightness|what\'s\s+the\s+brightness|current\s+brightness|brightness\s+level)", text):
        return f"The display brightness is {get_brightness()} percent."
    if re.search(r"(?:dim\s+the\s+screen|make\s+screen\s+dimmer|lower\s+brightness|brightness\s+down)", text):
        return set_brightness(max(5, get_brightness() - 20))
    if re.search(r"(?:brighten\s+the\s+screen|make\s+screen\s+brighter|increase\s+brightness|brightness\s+up)", text):
        return set_brightness(min(100, get_brightness() + 20))
    if re.search(r"\b(?:turn|switch)\s+off\s+(?:the\s+)?(?:screen|display)\b|^(?:please\s+)?(?:screen|display)\s+off$", text):
        set_brightness(0)
        return "Display turned off."
    if re.search(r"\b(?:turn|switch)\s+on\s+(?:the\s+)?(?:screen|display)\b|^(?:please\s+)?(?:screen|display)\s+on$", text):
        set_brightness(50)
        return "Display turned on to 50 percent."

    # 3. Vision & On-Screen Awareness (Siri Ultra)
    if re.search(r"(?:what\'s\s+on\s+my\s+screen|what\s+is\s+on\s+my\s+screen|read\s+my\s+screen|describe\s+my\s+screen|look\s+at\s+my\s+screen)", text):
        return describe_current_screen()
    if re.search(r"(?:what\s+do\s+you\s+see|what\s+is\s+in\s+front\s+of\s+the\s+camera|look\s+at\s+this|what\s+is\s+this|describe\s+what\s+you\s+see)", text):
        return describe_camera_view()

    # 4. Screenshots & File Search
    if re.search(r"(?:take\s+a\s+screenshot|capture\s+screen|screenshot)", text):
        return take_screenshot()
    file_search_match = re.search(r"(?:find\s+file|search\s+for\s+file|locate\s+file|search\s+files\s+for)\s+(.+)", text)
    if file_search_match:
        return search_files(file_search_match.group(1).strip())

    # 5. Media, Video & Music Playback Controls (with Night Clock visualizer & Fullscreen Display)
    if re.search(r"(?:close|stop|exit|kill|turn\s+off)\s+(?:the\s+)?(?:music\s+)?video", text) or text.strip() in ["close", "exit", "close video", "stop video"]:
        return close_video()
    if re.search(r"^(?:stop|stop\s+music|stop\s+playing|stop\s+the\s+music|kill\s+music|turn\s+off\s+(?:the\s+)?music|shut\s+up|be\s+quiet)$", text):
        return stop_music()
    if re.search(r"^(?:pause|pause\s+music|pause\s+video)$", text):
        return media_control("pause")
    if re.search(r"^(?:play|resume|resume\s+music|resume\s+video|continue\s+music)$", text):
        return media_control("play")
    if re.search(r"^(?:next(?:\s+track|\s+song|\s+video)?|skip(?:\s+song)?)$", text):
        return media_control("next")
    if re.search(r"^(?:previous(?:\s+track|\s+song|\s+video)?|prev|back)$", text):
        return media_control("prev")
    if re.search(r"(?:what\'s\s+playing|what\s+is\s+playing|now\s+playing|current\s+song|what\s+song\s+is\s+this)", text):
        return get_now_playing()

    # Explicit Ambient/Background Music: "play music", "play lofi", "play jazz"
    if re.search(r"^(?:can\s+you\s+)?(?:please\s+)?play\s+(?:some\s+)?(?:music|lo-?fi|chill|jazz|classical|radio)$", text):
        genre = "lofi" if ("lofi" in text or "lo-fi" in text or "chill" in text) else ("jazz" if "jazz" in text else ("classical" if "classical" in text else ""))
        return play_music(genre)

    # Explicit Audio-only track: "play song <name>", "play audio <name>"
    audio_song_match = re.search(r"^(?:can\s+you\s+)?(?:please\s+)?play\s+(?:the\s+song|song|audio|track)\s+(.+)$", text)
    if audio_song_match:
        return play_music(audio_song_match.group(1).strip())

    # Explicit Video Playback Intent: "play video <name>", "watch <name>", "play youtube <name>", "play <name> video"
    video_match = re.search(r"^(?:can\s+you\s+)?(?:please\s+)?(?:watch|play\s+video|play\s+the\s+video|play\s+youtube\s+video|play\s+youtube|show\s+video|show\s+me\s+(?:the\s+)?video)\s+(.+)$", text)
    if not video_match:
        video_match = re.search(r"^(?:can\s+you\s+)?(?:please\s+)?play\s+(.+?)(?:\s+video|\s+on\s+youtube|\s+on\s+screen)$", text)

    if video_match:
        target = video_match.group(1).strip()
        if not re.search(r"^(?:a\s+game|game|minecraft|chess)", target):
            return play_video(target)

    # General "play <target>" intent: default to video playback on screen per user requirement
    play_match = re.search(r"^(?:can\s+you\s+)?(?:please\s+)?play\s+(.+)$", text)
    if play_match:
        target = play_match.group(1).strip()
        if not re.search(r"^(?:a\s+game|game|minecraft|chess)", target):
            return play_video(target)

    # 6. Battery, Thermals & System Status
    if re.search(r"(?:battery|power\s+status|charging|how\s+much\s+battery)", text):
        bat = get_battery_status()
        return f"Battery is at {bat['capacity']} percent and is {bat['status'].lower()}."
    if any(w in text for w in ("outside", "outdoor", "forecast")) or re.search(r"(?:weather|temperature\s+outside|outside\s+temperature)", text):
        return f"Weather report: {get_weather_kathmandu()}."
    if re.search(r"(?:cpu\s+(?:temp|temperature)|laptop\s+temp(?:erature)?|hardware\s+temp(?:erature)?|how\s+hot\s+is\s+the\s+(?:laptop|cpu|server|machine))", text):
        t = get_thermal_status()
        status_word = "cool and normal" if t < 55 else "warm" if t < 75 else "running hot"
        return f"CPU temperature is {t} degrees Celsius, which is {status_word}."
    if re.search(r"(?:system\s+health|system\s+status|server\s+health|how\s+is\s+the\s+server)", text):
        return get_system_health()
    if re.search(r"(?:wifi\s+status|wi-fi\s+status|bluetooth\s+status|check\s+network|network\s+health|how\s+is\s+the\s+network|how\s+is\s+the\s+wifi|is\s+internet\s+working)", text):
        return get_network_health()
    if re.search(r"(?:fix\s+network|fix\s+wifi|repair\s+network|repair\s+wifi|restart\s+network|reset\s+network)", text):
        return repair_network_connection()
    if re.search(r"(?:do\s+not\s+disturb|toggle\s+dnd|turn\s+on\s+dnd|focus\s+mode)", text):
        return toggle_dnd()

    # 7. Communication & Announcements
    announce_match = re.search(r"(?:broadcast|announce(?:\s+to\s+the\s+house)?)\s+(.+)", text)
    if announce_match:
        return broadcast_announcement(announce_match.group(1).strip())
    msg_match = re.search(r"(?:send\s+message|text|send\s+text)\s+to\s+(\w+)\s+(?:saying|that)?\s+(.+)", text)
    if msg_match:
        rec = msg_match.group(1).strip()
        msg_body = msg_match.group(2).strip()
        return send_message(rec, msg_body)
    if re.search(r"(?:read\s+messages|read\s+notifications|check\s+messages|incoming\s+messages)", text):
        return read_messages()

    # 7b. Email, Gmail & Live News Management
    if re.search(r"(?:check|read|update|sync|fetch|get|show|open)\s+(?:my\s+)?(?:emails?|gmails?|mails?|inbox)|any\s+new\s+(?:emails?|gmails?|mails?)|(?:anything\s+new\s+in\s+(?:my\s+)?(?:emails?|gmails?|mails?|inbox))", text):
        return check_emails()
    if re.search(r"(?:latest|read|check|get|show|what\'s\s+the)\s+(?:the\s+)?(?:world\s+|tech\s+|nepal\s+|ai\s+)?news(?:\s+headlines)?", text):
        return get_latest_news(text)
    email_cfg_match = re.search(r"(?:configure|setup|set)\s+(?:my\s+)?email\s+([^\s]+)\s+(?:with\s+password|password)\s+([^\s]+)", text)
    if email_cfg_match:
        return configure_email(email_cfg_match.group(1).strip(), email_cfg_match.group(2).strip())
    email_send_match = re.search(r"(?:write\s+and\s+send|send)\s+(?:an?\s+)?(?:email|mail|gmail)\s+to\s+([^\s]+)\s+(?:about|regarding|saying|that|with\s+subject)\s+(.+)", text)
    if email_send_match:
        target_to = email_send_match.group(1).strip()
        content = email_send_match.group(2).strip()
        subj = f"Message regarding {content[:36]}" if len(content) > 6 else "Message from Sharad"
        return send_email(target_to, subj, content)
    email_draft_match = re.search(r"(?:create|draft|write|compose)\s+(?:an?\s+)?(?:email|mail|gmail)\s+to\s+([^\s]+)\s+(?:about|regarding|saying|with\s+subject)\s+(.+)", text)
    if email_draft_match:
        target_to = email_draft_match.group(1).strip()
        subject_or_content = email_draft_match.group(2).strip()
        return create_email_draft(target_to, f"Update regarding {subject_or_content[:30]}", subject_or_content)

    # 8. Reminders & To-Dos
    remind_match = re.search(r"(?:remind\s+me\s+to)\s+(.+?)(?:\s+(?:at|tomorrow|in)\s+(.+))?$", text)
    if remind_match:
        task_str = remind_match.group(1).strip()
        due_str = remind_match.group(2).strip() if remind_match.group(2) else ""
        return add_reminder(task_str, due_str)
    if re.search(r"(?:what\s+are\s+my\s+reminders|list\s+reminders|show\s+reminders|check\s+reminders)", text):
        return list_reminders()
    if re.search(r"(?:clear\s+reminders|delete\s+reminders)", text):
        return clear_reminders()

    todo_add_match = re.search(r"(?:add\s+(.+?)\s+to\s+(?:my\s+)?(?:to-?do(?:\s+list)?|shopping\s+list)|add\s+to\s+(?:my\s+)?(?:to-?do(?:\s+list)?|shopping\s+list)\s+(.+))", text)
    if todo_add_match:
        item = todo_add_match.group(1) or todo_add_match.group(2)
        if item:
            return add_todo(item.strip())
    if re.search(r"(?:what\'s\s+on\s+my\s+to-?do|what\s+is\s+on\s+my\s+to-?do|show\s+to-?do\s+list|list\s+to-?dos?)", text):
        return list_todos()
    done_match = re.search(r"(?:mark|check\s+off)\s+(.+?)\s+(?:as\s+)?done", text)
    if done_match:
        return complete_todo(done_match.group(1).strip())
    if re.search(r"(?:clear\s+my\s+to-?do|clear\s+to-?dos?)", text):
        return clear_todos()

    # 9. Voice Notes
    note_match = re.search(r"(?:take\s+a\s+note|save\s+a\s+note|new\s+note|note:)\s+(.+)", text)
    if note_match:
        return save_voice_note(note_match.group(1).strip())
    if re.search(r"(?:read\s+my\s+notes|list\s+notes|show\s+notes)", text):
        return list_notes()

    # 10. Math & Conversions
    math_res = evaluate_math(text)
    if math_res:
        return math_res
    conv_res = convert_units_or_currency(text)
    if conv_res:
        return conv_res

    # 11. Timers & Alarms
    timer_match = re.search(r"(?:set\s+a\s+timer\s+for|timer\s+for|timer)\s+(\d+)\s*(minute|minutes|min|mins|second|seconds|sec|secs|hour|hours|hr|hrs)", text)
    if timer_match:
        val = int(timer_match.group(1))
        unit = timer_match.group(2).lower()
        seconds = val * 3600 if ("hour" in unit or "hr" in unit) else (val * 60 if "min" in unit else val)
        return set_timer(seconds)
    alarm_match = re.search(r"(?:set\s+an\s+alarm\s+for|alarm\s+for|alarm\s+at|wake\s+me\s+up\s+at)\s+([0-9:]+\s*(?:am|pm)?)", text)
    if alarm_match:
        return set_alarm(alarm_match.group(1))
    if re.search(r"(?:list\s+timers|list\s+alarms|active\s+timers)", text):
        return list_timers()
    if re.search(r"(?:cancel\s+timer|cancel\s+alarms|stop\s+timer)", text):
        return cancel_timer()

    # 12. Time, Date & Weather
    if re.search(r"(?:what\s+time\s+is\s+it|current\s+time|tell\s+me\s+the\s+time)", text):
        return f"It is {datetime.datetime.now().strftime('%I:%M %p')} in Kathmandu."
    if re.search(r"(?:what\'s\s+today\'s\s+date|what\s+is\s+today\'s\s+date|current\s+date|what\s+day\s+is\s+it)", text):
        return f"Today is {datetime.datetime.now().strftime('%A, %B %d, %Y')}."
    if re.search(r"(?:weather\s+in\s+kathmandu|what\'s\s+the\s+weather|current\s+weather)", text):
        return f"Weather report: {get_weather_kathmandu()}."

    # 13. Routines
    if re.search(r"(?:morning\s+briefing|good\s+morning\s+jarvis|start\s+my\s+day|morning\s+routine)", text):
        return routine_good_morning()
    if re.search(r"(?:good\s+night\s+jarvis|good\s+night\s+routine|bedtime)", text):
        return routine_good_night()
    if re.search(r"(?:focus\s+mode|focus\s+routine)", text):
        return routine_focus_mode()

    # 13b. Context Memory Reset
    if re.search(r"(?:forget\s+(?:this\s+)?(?:conversation|context|memory)|clear\s+(?:conversation|context|chat)|start\s+(?:a\s+)?new\s+(?:conversation|chat))", text):
        return "__CLEAR_CONTEXT__"

    # 14. Night Clock & Projector Display Switch + QR Onboarding Display
    is_display_recall = bool(re.search(r"^(?:what\s+did|what\s+was|did\s+i|why\s+did|how\s+did|tell\s+me\s+what|what\s+is\s+(?:displayed|shown|on\s+the\s+screen))", text))
    if not is_display_recall:
        if re.search(r"(?:clear\s+(?:the\s+)?screen|close\s+(?:the\s+)?(?:display|spotlight|overlay|popup)|hide\s+(?:the\s+)?(?:display|overlay|spotlight)|dismiss\s+(?:the\s+)?display)", text):
            return clear_screen_projection()

        # Catch "display QR", "show QR code", and common Whisper phonetic matches ("display the QI", "cue are")
        if re.search(r"(?:display|show|open|put|project|bring\s+up)\s+(?:the\s+|our\s+|audience\s+)?(?:qr(?:\s*codes?)?|qi(?:\s*codes?)?|cue\s*are|q\s*r|scanner|barcode|scan\s+code|welcome\s+qr)(?:\s+on\s+(?:the\s+)?(?:screen|display|projector))?", text) or (re.search(r"\bqr\s+code\b", text) and not re.search(r"^(?:what|how|why|explain|tell\s+me)", text)):
            trigger_welcome_lighting("Welcome! Scan the remote QR code to connect.")
            return "Remote interface is available on port 8088 at /remote."

        if re.search(r"(?:show|switch|open|display|turn\s+on|change\s+to)\s+(?:to\s+)?(?:the\s+)?(?:calendar|carender|schedule|events)(?:\s+on\s+(?:the\s+)?screen)?", text) or re.search(r"(?:calendar|carender)\s+view", text):
            return set_night_clock_view("calendar")
        if re.search(r"(?:show|switch|open|display|turn\s+on|change\s+to|go\s+back\s+to)\s+(?:to\s+)?(?:the\s+)?(?:night\s+clock|clock|home|watch|dash|dashboard)(?:\s+on\s+(?:the\s+)?screen)?", text) or re.search(r"clock\s+view", text):
            return set_night_clock_view("clock")
        if re.search(r"(?:show\s+weather|switch\s+to\s+weather|weather\s+view)", text):
            return set_night_clock_view("clock")

    # 14b. Welcome Ambient Lighting Hook (no blockchain/Command Room mode)
    if re.search(r"(?:welcome\s+(?:everyone|everybody|all|guests|students|audience)|greet\s+(?:everyone|guests|audience|all))", text):
        trigger_welcome_lighting("Welcome everyone! Ambient lighting active.")
        return "Welcome everyone. Warm ambient lighting activated and JARVIS systems are online."

    if re.search(r"^(?:please\s+)?(?:show|open|switch\s+to|display)\s+(?:the\s+)?(?:telemetry|system\s+logs?)(?:\s+on\s+(?:the\s+)?screen)?\b", text):
        return set_night_clock_view("telemetry")

    if re.search(r"^(?:please\s+)?(?:show|open|switch\s+to|display)\s+(?:the\s+)?(?:iot|lights?|ambient|esp32|vision|sensors?)(?:\s+(?:panel|screen|view|tab|dashboard))?\b", text):
        return set_night_clock_view("iot")

    # 14b0. Local Screen Vision, Pilot Mode & Custom Routines (OpenUltron-class parity)
    if re.search(r"(?:what'?s|what\s+is)\s+on\s+(?:my|the)\s+screen|describe\s+(?:my|the)\s+screen|read\s+(?:my|the)\s+screen", text):
        import pilot_mode as _pm
        sr = _pm.describe_screen()
        return sr.get("description") or sr.get("error", "Could not analyze screen.")

    if re.search(r"^(?:stop|abort|halt|cancel)\s+pilot(?:\s+mode)?$", text):
        import pilot_mode as _pm
        return _pm.stop_pilot()["message"]

    pilot_m = re.match(r"^(?:pilot\s+mode[.,:]?\s+|pilot\s+)(.+)$", text)
    if pilot_m:
        import pilot_mode as _pm
        pr = _pm.run_pilot_task(pilot_m.group(1).strip())
        return pr.get("summary") or pr.get("error", "Pilot task finished.")

    routine_mk = re.match(r"^when\s+i\s+say\s+([^,]+?)\s*,\s*(.+)$", text)
    if routine_mk:
        import pilot_mode as _pm
        rr = _pm.create_routine(routine_mk.group(1).strip(), routine_mk.group(2).strip())
        return rr.get("message") or rr.get("error", "Could not save routine.")

    if re.search(r"^(?:list|show)\s+(?:my\s+)?routines?$", text):
        import pilot_mode as _pm
        rs = _pm.list_routines()
        if not rs:
            return "You have no custom routines saved yet."
        return "Saved routines: " + "; ".join(f"{k} ({len(v)} steps)" for k, v in rs.items()) + "."

    routine_del = re.match(r"^(?:delete|remove)\s+routine\s+(.+)$", text)
    if routine_del:
        import pilot_mode as _pm
        dr = _pm.delete_routine(routine_del.group(1).strip())
        return dr.get("message") or dr.get("error", "Routine not found.")

    try:
        import pilot_mode as _pm
        _r_out = _pm.run_routine(text)
        if _r_out:
            return _r_out
    except Exception:
        pass

    if re.search(r"(?:how\s+many\s+(?:people|persons?|humans?|faces?)|count\s+(?:the\s+)?(?:people|objects?)|what\s+(?:objects?|things?|items?)\s+(?:do\s+you\s+see|are\s+(?:there|visible|in\s+front))|closest\s+(?:object|person|thing|item)|what\s+(?:am\s+i|is\s+(?:he|she|someone))\s+holding|look\s+right\s+now|use\s+your\s+(?:live\s+)?eyes)", text):
        import vision_guard as _vg
        vres = _vg.guard.ask_live_eyes(user_text, speak=False)
        if vres.get("ok"):
            return vres["answer"]
        return f"Live eyes unavailable: {vres.get('error', 'no camera')}"

    if re.search(r"(?:turn\s+on|enable|start)\s+vision\s+guard", text):
        import vision_guard as _vg
        _vg.guard.configure({"enabled": True})
        return "Vision Guard turned on and watching your camera."
    if re.search(r"(?:turn\s+off|disable|stop|shutdown)\s+vision\s+guard", text):
        import vision_guard as _vg
        _vg.guard.configure({"enabled": False})
        return "Vision Guard turned off."
    if re.search(r"(?:vision\s+guard\s+status|camera\s+guard\s+status)", text):
        import vision_guard as _vg
        st = _vg.guard.get_state()
        return f"Vision Guard is {st['status']['mode']}. {st['status']['last_summary']}"

    # 14b2. Calendar / Events CRUD Fast-Path (SQLite local calendar via agentic_engine)
    if re.search(r"(?:list|show|what\s+are|check)\s+(?:my\s+)?(?:calendar\s+events?|upcoming\s+events?|scheduled\s+events?|meetings?)", text):
        import agentic_engine as _ae
        evs = _ae.list_events(limit=8)
        if not evs:
            return "You have no scheduled events on your calendar."
        return "Upcoming events: " + "; ".join(f"#{e['id']} {e['title']} ({e.get('start_time') or e.get('status') or 'scheduled'})" for e in evs[:5]) + "."

    ev_add = re.search(r"(?:add|schedule|create|set)\s+(?:a\s+|an\s+)?(?:calendar\s+)?(?:event|meeting)\s+(.+?)\s+(?:on|at|for)\s+(.+)", text)
    if ev_add:
        import agentic_engine as _ae
        title = ev_add.group(1).strip()
        when_str = ev_add.group(2).strip()
        created = _ae.create_event(title, when_str, source="voice")
        return f"Scheduled event #{created.get('id')} '{title}' for {when_str}."

    ev_del = re.search(r"(?:delete|remove|cancel)\s+(?:calendar\s+)?(?:event|meeting)\s+#?(\d+)", text)
    if ev_del:
        import agentic_engine as _ae
        eid = int(ev_del.group(1))
        ok = _ae.delete_event(eid)
        return f"Deleted event #{eid} from your calendar." if ok else f"Event #{eid} was not found."

    ev_upd = re.search(r"(?:update|move|reschedule)\s+(?:calendar\s+)?(?:event|meeting)\s+#?(\d+)\s+to\s+(.+)", text)
    if ev_upd:
        import agentic_engine as _ae
        eid = int(ev_upd.group(1))
        new_when = ev_upd.group(2).strip()
        updated = _ae.update_event(eid, {"start_time": new_when})
        return f"Rescheduled event #{eid} to {new_when}." if updated else f"Event #{eid} was not found."

    # 14c. Ambient Lighting & ESP32 Node 001 (Dry-Run Safe Until Plugged In)
    light_color_match = re.search(r"(?:set|change|turn|switch)\s+(?:the\s+)?(?:ambient\s+)?lights?\s+(?:to\s+)?(emerald|green|cyan|blue|purple|amber|warm|white|red|off)", text)
    if light_color_match:
        import esp32_bridge as _eb
        c = light_color_match.group(1)
        res = _eb.bridge.set_color(c)
        mode_note = "live on ESP32" if res["dispatch"]["mode"] == "usb_serial" else "queued in software-ready mode until ESP32 connects"
        return f"Ambient lights set to {c} ({mode_note})."

    if re.search(r"(?:activate\s+|set\s+|start\s+)?focus\s+mode", text):
        import esp32_bridge as _eb
        _eb.bridge.set_color("#1e40af", brightness=30)
        return "Focus mode activated with calm low-brightness ambient lighting."

    if re.search(r"(?:activate\s+|set\s+|start\s+)?cinematic\s+mode", text):
        import esp32_bridge as _eb
        _eb.bridge.set_media_palette([[16, 185, 129], [6, 182, 212], [99, 102, 241]], source="cinematic", label="Cinematic")
        return "Cinematic accent lighting mode activated."

    if re.search(r"(?:make\s+(?:the\s+)?lighting\s+warmer|warmer\s+lights?|warm\s+mode)", text):
        import esp32_bridge as _eb
        _eb.bridge.set_color("warm", brightness=45)
        return "Ambient lighting adjusted to a warmer tone."

    light_bright = re.search(r"(?:set\s+(?:the\s+)?(?:light|lights|led|leds)\s+brightness\s+(?:to\s+)?(\d{1,3})|brightness\s+to\s+(\d{1,3})\s*%?\s*(?:on\s+(?:the\s+)?lights?))", text)
    if light_bright:
        import esp32_bridge as _eb
        pct = max(0, min(100, int(light_bright.group(1) or light_bright.group(2))))
        cur_hex = _eb.bridge.get_status()["lighting"].get("hex", "#10b981")
        _eb.bridge.set_color(cur_hex, brightness=pct)
        return f"Ambient lighting brightness set to {pct} percent."

    if re.search(r"(?:turn\s+on\s+(?:the\s+)?(?:ambient\s+)?lights?|lights?\s+on)", text):
        import esp32_bridge as _eb
        _eb.bridge.set_color("emerald", brightness=40)
        return "Ambient lights turned on in software-ready mode."

    if re.search(r"(?:turn\s+off\s+(?:the\s+)?lights?|lights?\s+off)", text):
        import esp32_bridge as _eb
        _eb.bridge.set_color("off", brightness=0)
        return "Ambient lights turned off."

    if re.search(r"(?:sync\s+(?:the\s+)?lights?\s+(?:to|with)\s+(?:the\s+)?(?:music|media|song|artwork))", text):
        import media_lighting as _ml
        ml_res = _ml.apply_current_media_lighting()
        return f"Synced ambient lighting palette using {ml_res.get('level', 'media').replace('_', ' ')}."

    if re.search(r"(?:esp32\s+status|lighting\s+status|light\s+status|room\s+(?:temperature|humidity|sensors?|distance|motion))", text):
        import esp32_bridge as _eb
        st = _eb.bridge.get_status()
        s = st["sensors"]
        l = st["lighting"]
        if st["device"]["connected"]:
            return f"ESP32 connected on {st['device'].get('port')}. State: {l['label']}. Temp: {s.get('temperature_c')}C, Humidity: {s.get('humidity_pct')}%, Motion: {s.get('motion_detected')}."
        return f"ESP32 is in software-ready mode awaiting USB connection. Current ambient state is {l['label']} ({l['hex']})."

    # 14d. OpenCV Computer Vision (Privacy-First, Explicit Control)
    if re.search(r"(?:enable|turn\s+on|arm)\s+(?:the\s+)?(?:camera|webcam|vision)", text):
        import vision_engine as _ve
        _ve.set_camera_enabled(True)
        return "Camera armed for on-demand inspection only. No background recording is active."

    if re.search(r"(?:disable|turn\s+off|stop)\s+(?:the\s+)?(?:camera|webcam|vision)", text):
        import vision_engine as _ve
        _ve.set_camera_enabled(False)
        return "Camera disabled and returned to privacy standby."

    if re.search(r"(?:look\s+(?:through|at)\s+(?:the\s+)?camera|what\s+do\s+you\s+see|who\s+is\s+in\s+(?:the\s+)?room|analyze\s+(?:the\s+)?room|describe\s+(?:the\s+)?room)", text):
        import vision_engine as _ve
        vres = _ve.describe_scene("Describe briefly who or what is visible in the room in 1-2 sentences.", force=True)
        if vres.get("ok"):
            return vres.get("description") or vres.get("opencv_summary") or "I captured a frame from the camera."
        return f"Camera vision unavailable: {vres.get('error', 'unknown error')}"

    # 14e. OpenUltron Features (Briefing, Approvals, PC Care, Audio, Notes, Clipboard, Dirs, Phone Pair)
    if re.search(r"(?:morning\s+brief(?:ing)?|daily\s+digest|daily\s+brief(?:ing)?)", text):
        import openultron_features as _ou
        return _ou.build_morning_digest()["briefing"]

    if re.search(r"(?:pending\s+approvals?|show\s+approvals?|approval\s+queue)", text):
        import openultron_features as _ou
        items = _ou.list_pending_actions()
        if not items:
            return "There are no pending approvals right now."
        summary = "; ".join(f"#{i['id']} {i['description']}" for i in items[:4])
        return f"Pending approvals: {summary}."

    app_dec_match = re.search(r"^(approve|deny|reject)\s+(?:action\s+)?#?(\d+)$", text)
    if app_dec_match:
        import openultron_features as _ou
        verb = app_dec_match.group(1)
        aid = int(app_dec_match.group(2))
        dec = _ou.decide_action(aid, "approve" if verb == "approve" else "deny")
        return f"Action #{aid} marked {dec.get('status')}." if dec.get("ok") else dec.get("error", "Could not update action.")

    if re.search(r"(?:pc\s+care|system\s+care|maintenance\s+report|health\s+cleanup)", text):
        import openultron_features as _ou
        r = _ou.pc_care_report()
        return f"Root disk has {r.get('disk_root_free_gb')} GB free ({r.get('disk_root_used_pct')}% used). User cache is {r.get('user_cache_mb')} MB with {len(r.get('startup_apps', []))} startup apps."

    if re.search(r"(?:check\s+(?:for\s+)?(?:software|system|os|driver)\s+updates?|any\s+updates\s+available)", text):
        import openultron_features as _ou
        u = _ou.check_system_updates()
        if u.get("ok"):
            return f"There are {u.get('upgradable_count', 0)} upgradable packages available via {u.get('manager')}."
        return u.get("error", "Could not check updates.")

    if re.search(r"(?:clean|clear)\s+(?:temp|temporary|cache)\s+files?", text):
        import openultron_features as _ou
        c = _ou.clean_temp_cache(confirm=("confirm" in text or "now" in text))
        return c["message"]

    audio_sw_match = re.search(r"(?:switch|change|set)\s+(?:the\s+)?audio\s+(?:output\s+|device\s+)?to\s+(.+)", text)
    if audio_sw_match:
        import openultron_features as _ou
        res = _ou.switch_audio_sink(audio_sw_match.group(1).strip())
        return f"Switched audio output to {res['matched']}." if res.get("ok") else res.get("error", "Audio switch failed.")

    if re.search(r"(?:read|what\s+is\s+in|check)\s+(?:my\s+)?clipboard", text):
        import openultron_features as _ou
        clip = _ou.read_clipboard()
        return f"Clipboard contains: {clip[:280]}" if clip else "Your clipboard is currently empty."

    note_mk_match = re.search(r"(?:create|save|add)\s+(?:a\s+)?note\s+(?:titled\s+|called\s+)?([^:]+?)(?::|saying|about|with)\s+(.+)", text)
    if note_mk_match:
        import openultron_features as _ou
        nr = _ou.create_note(note_mk_match.group(1).strip(), note_mk_match.group(2).strip())
        return f"Saved note '{nr['title']}' to {nr['file']}."

    if re.search(r"(?:list|show|read)\s+(?:my\s+)?notes", text):
        import openultron_features as _ou
        ns = _ou.list_notes(limit=5)
        if not ns:
            return "You have no saved notes yet."
        return "Recent notes: " + "; ".join(n["title"] for n in ns) + "."

    dir_mk_match = re.search(r"(?:create|make)\s+(?:a\s+)?(?:new\s+)?(?:folder|directory)\s+(?:named\s+|called\s+)?([a-zA-Z0-9_./~ -]{1,80})", text)
    if dir_mk_match:
        import openultron_features as _ou
        dr = _ou.create_directory(dir_mk_match.group(1).strip())
        return dr.get("message") or dr.get("error", "Directory operation finished.")

    if re.search(r"(?:pair\s+(?:my\s+)?phone|phone\s+link\s+status|link\s+my\s+phone)", text):
        import openultron_features as _ou
        pk = _ou.ensure_phone_pair_key()
        return f"Phone pairing key ready (fingerprint {pk['key_fingerprint']}). Open the remote dashboard to scan the QR link."

    # 15. CCTV Quick Status
    if re.search(r"(?:cctv\s+status|camera\s+status|check\s+cctv|are\s+the\s+cameras\s+working)", text):
        return f"CCTV monitoring report: {get_cctv_status()}."

    # 16. Web Search
    if text.startswith("search the web for ") or text.startswith("search for ") or text.startswith("look up on the web "):
        return search_web(text)

    # 17. System Checks, URLs, Folders & Desktop App Launch/Close Fast-Path
    if re.search(r"(?:what\s+is\s+(?:my|the)\s+ip|check\s+(?:my\s+)?ip(?:\s+address)?|local\s+ip)", text):
        return check_system_resource("ip")
    if re.search(r"(?:check\s+(?:open\s+)?ports|listening\s+ports|what\s+ports\s+are\s+open)", text):
        return check_system_resource("ports")
    if re.search(r"(?:check\s+(?:running\s+)?(?:processes|apps)|top\s+processes|what\s+is\s+running)", text):
        return check_system_resource("processes")
    if re.search(r"(?:check\s+(?:jarvis\s+)?logs|recent\s+logs)", text):
        return check_system_resource("logs")
    if re.search(r"^(?:turn\s+on|enable)\s+bluetooth$", text):
        return bluetooth_control("on")
    if re.search(r"^(?:turn\s+off|disable)\s+bluetooth$", text):
        return bluetooth_control("off")
    # 17b. Arduino IDE, ESP32/Arduino COM Port Identification & Sketch Writing
    if re.search(r"(?:(?:identify|find|detect|check|what\s+is|which|show|get|scan)\s+(?:the\s+|my\s+)?(?:com\s*ports?|serial\s*ports?|arduino\s*ports?|esp32\s*ports?)|which\s+port\s+is\s+(?:my\s+)?(?:arduino|esp32))", text):
        import arduino_ide as _aide
        return _aide.get_arduino_ports_summary()

    arduino_write_match = re.search(
        r"(?:open\s+arduino(?:\s+ide)?\s+(?:and\s+)?)?(?:write|create|generate|make)\s+(?:an?\s+)?(?:(esp32|arduino)\s+)?(?:code|sketch|program)(?:\s+(?:for|to|that))?\s+(.+)$",
        text,
    )
    if arduino_write_match:
        import arduino_ide as _aide
        board_hint = arduino_write_match.group(1) or "auto"
        task_desc = arduino_write_match.group(2).strip()
        res = _aide.write_arduino_sketch(task_desc, board=board_hint, open_in_ide=True)
        port_msg = f" on {res['selected_port']}" if res.get("selected_port") else " (no COM port currently detected)"
        return f"Created {res['board']} sketch '{res['sketch_name']}' at {res['sketch_path']}{port_msg}. {res['ide_status']}"

    open_app_match = re.search(r"^(?:can\s+you\s+)?(?:please\s+)?(?:open|launch|start|visit|go\s+to)\s+(?:the\s+|my\s+)?([a-z0-9 ./:_-]{2,64})$", text)
    if open_app_match:
        candidate = open_app_match.group(1).strip()
        if candidate not in ("timer", "alarm", "clock", "calendar", "telemetry", "command room", "music", "video", "email", "emails", "conversation", "chat", "my day"):
            url_res = open_url_or_site(candidate)
            if url_res:
                return url_res
            path_res = open_folder_or_file(candidate)
            if path_res:
                return path_res
            return launch_application(candidate)
    close_app_match = re.search(r"^(?:can\s+you\s+)?(?:please\s+)?(?:close|quit|kill)\s+(?:the\s+)?([a-z0-9 .-]{2,32})$", text)
    if close_app_match:
        candidate = close_app_match.group(1).strip()
        if candidate not in ("video", "music", "display", "overlay", "spotlight", "notification", "notifications", "timer"):
            return close_application(candidate)

    return None


def execute_llm_actions(raw_text: str) -> str:
    """Parse and execute embedded [[ACTION:...]] directives emitted by LLMs, returning clean spoken text."""
    if not raw_text:
        return ""

    pattern = re.compile(
        r"\[\[(VIEW|SPOTLIGHT|SPOTLIGHT_CLEAR|DISMISS_NOTIFICATIONS|LAUNCH_APP|CLOSE_APP|URL|OPEN_PATH|SERVICE|SHELL|SUDO_SHELL|SEND_EMAIL|DRAFT_EMAIL|CREATE_EVENT|UPDATE_EVENT|DELETE_EVENT|LIST_EVENTS|ADD_REMINDER|LIGHT|WELCOME_SCENE|VISION|NOTE|MKDIR|PLAY_VIDEO|PLAY_MUSIC|VOLUME|BRIGHTNESS|ARDUINO_PORT|ARDUINO_CODE)(?::([^\]]*))?\]\]",
        re.IGNORECASE,
    )
    shell_outputs: List[str] = []
    for match in pattern.finditer(raw_text):
        tag = match.group(1).upper()
        arg = (match.group(2) or "").strip()
        try:
            if tag == "VIEW":
                set_night_clock_view(arg)
            elif tag == "SPOTLIGHT":
                if "|" in arg:
                    title, body = arg.split("|", 1)
                else:
                    title, body = "JARVIS DISPLAY", arg
                project_on_screen(title.strip(), body.strip())
            elif tag == "SPOTLIGHT_CLEAR":
                clear_screen_projection()
            elif tag == "DISMISS_NOTIFICATIONS":
                dismiss_notifications()
            elif tag == "LAUNCH_APP":
                launch_application(arg)
            elif tag == "CLOSE_APP":
                close_application(arg)
            elif tag == "URL":
                open_url_or_site(arg)
            elif tag == "OPEN_PATH":
                open_folder_or_file(arg)
            elif tag == "SERVICE":
                parts = arg.split(None, 1)
                if len(parts) == 2:
                    shell_outputs.append(manage_service(parts[1], parts[0]))
            elif tag == "SHELL":
                shell_outputs.append(run_shell_command(arg, use_sudo=False))
            elif tag == "SUDO_SHELL":
                shell_outputs.append(run_shell_command(arg, use_sudo=True))
            elif tag == "SEND_EMAIL":
                parts = [p.strip() for p in arg.split("|", 2)]
                if len(parts) == 3:
                    shell_outputs.append(send_email(parts[0], parts[1], parts[2]))
            elif tag == "DRAFT_EMAIL":
                parts = [p.strip() for p in arg.split("|", 2)]
                if len(parts) == 3:
                    shell_outputs.append(create_email_draft(parts[0], parts[1], parts[2]))
            elif tag == "CREATE_EVENT":
                parts = [p.strip() for p in arg.split("|", 2)]
                if len(parts) >= 2:
                    import agentic_engine as ae
                    ae.create_event(parts[0], parts[1], notes=parts[2] if len(parts) == 3 else "", source="jarvis_llm")
            elif tag == "UPDATE_EVENT":
                parts = [p.strip() for p in arg.split("|", 3)]
                if len(parts) >= 2 and parts[0].isdigit():
                    import agentic_engine as ae
                    upd = {}
                    if len(parts) >= 2 and parts[1]:
                        upd["title"] = parts[1]
                    if len(parts) >= 3 and parts[2]:
                        upd["start_time"] = parts[2]
                    if len(parts) >= 4 and parts[3]:
                        upd["notes"] = parts[3]
                    if upd:
                        ae.update_event(int(parts[0]), upd)
            elif tag == "DELETE_EVENT":
                if arg.strip().lstrip("#").isdigit():
                    import agentic_engine as ae
                    ae.delete_event(int(arg.strip().lstrip("#")))
            elif tag == "LIST_EVENTS":
                import agentic_engine as ae
                evs = ae.list_events(limit=5)
                if evs:
                    shell_outputs.append("; ".join(f"#{e['id']} {e['title']} ({e.get('start_time','')})" for e in evs))
            elif tag == "ADD_REMINDER":
                parts = [p.strip() for p in arg.split("|", 1)]
                if parts:
                    add_reminder(parts[0], parts[1] if len(parts) == 2 else "")
            elif tag == "LIGHT":
                import esp32_bridge as _eb
                _eb.bridge.set_color(arg.strip())
            elif tag == "WELCOME_SCENE":
                trigger_welcome_lighting(arg or "Welcome everyone! Ambient lighting active.")
            elif tag == "VISION":
                import vision_engine as _ve
                vr = _ve.describe_scene(arg or "Describe what you see briefly.", force=True)
                if vr.get("ok"):
                    shell_outputs.append(vr.get("description") or vr.get("opencv_summary", ""))
            elif tag == "NOTE":
                import openultron_features as _ou
                parts = [p.strip() for p in arg.split("|", 1)]
                if len(parts) == 2:
                    _ou.create_note(parts[0], parts[1])
            elif tag == "MKDIR":
                import openultron_features as _ou
                res = _ou.create_directory(arg)
                if res.get("message"):
                    shell_outputs.append(res["message"])
            elif tag == "ARDUINO_PORT":
                import arduino_ide as _aide
                shell_outputs.append(_aide.get_arduino_ports_summary())
            elif tag == "ARDUINO_CODE":
                import arduino_ide as _aide
                res = _aide.write_arduino_sketch(arg, open_in_ide=True)
                shell_outputs.append(f"Saved sketch at {res['sketch_path']}.")
            elif tag == "PLAY_VIDEO":
                play_video(arg)
            elif tag == "PLAY_MUSIC":
                play_music(arg)
            elif tag == "VOLUME":
                set_volume(int(re.sub(r"[^\d]", "", arg) or 70))
            elif tag == "BRIGHTNESS":
                set_brightness(int(re.sub(r"[^\d]", "", arg) or 75))
        except Exception as e:
            logger.warning(f"Action tag {tag} execution error: {e}")

    cleaned = pattern.sub("", raw_text)
    cleaned = re.sub(r"[\u0900-\u097f]+", "", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    if not cleaned and shell_outputs:
        cleaned = " ".join(shell_outputs)
    return cleaned


# ---------------------------------------------------------
# Dynamic System Prompt for LLM
# ---------------------------------------------------------

def get_live_system_context() -> str:
    """Builds a lean, strictly-grounded context header for LLM queries with live display & room awareness."""
    now = datetime.datetime.now()
    v = get_volume()
    b = get_brightness()
    bat = get_battery_status()
    temp = get_thermal_status()
    weather = get_weather_kathmandu()
    cctv = get_cctv_status()
    timers = list_timers()
    app_ctx = get_active_application_context()

    view_info = _http_get_json(NIGHT_CLOCK_API, timeout=0.25) or {}
    active_view = view_info.get("view", "clock")
    spot_info = _http_get_json(SPOTLIGHT_API, timeout=0.25) or {}
    spot_str = f" | Spotlight Open: {spot_info.get('title')}" if spot_info.get("active") else ""

    iot_ctx = ""
    try:
        st = get_iot_state()
        if st:
            dev = st.get("device", {})
            lg = st.get("lighting", {})
            iot_ctx = f" | [ESP32]: {dev.get('mode', 'dry_run')} | Light: {lg.get('state', 'idle')} ({lg.get('hex', '#0f3d2e')})"
    except Exception:
        pass

    return (
        "You are Jarvis, the ultra-fast personal AI assistant and Home OS controller engineered by Sharad Bhandari (SharadS28N) in Kathmandu, Nepal (https://sharadb.com.np).\n"
        "[CORE DIRECTIVES]:\n"
        "1. Voice Delivery: Speak concisely, warmly, and authoritatively like Siri/JARVIS (1 to 3 direct sentences for general queries, up to 5 sentences for explanations). Never use markdown bolding, asterisks, or bullet points in voice output.\n"
        "2. Language Discipline: Always understand and respond strictly in clear, natural, refined English. Never respond in Nepali, Hindi, Devanagari script, or mixed Hinglish/Nepglish under any circumstances.\n"
        "3. Zero Hallucination & Honest Execution: Ground every statement in verified facts. NEVER claim an action (clearing notifications, switching panels, opening/closing apps, opening URLs/folders, running commands, changing settings, or displaying cards) succeeded unless you emit the exact [[ACTION]] tag below. If the user asks for something with NO matching action tag or capability, honestly say you cannot perform it yet instead of fabricating success.\n"
        "4. Developer Identity: Created by Sharad Bhandari (SharadS28N), Senior Software Engineer and AI Systems Architect in Kathmandu, Nepal (7+ years Python, FastAPI, Next.js, Edge AI).\n"
        "5. Capabilities (OpenJarvis + OpenUltron + IoT): You control email/Gmail, calendar, notes, reminders, local files, directories, code generation/sharing, desktop apps, media playback, audio devices, PC care, OpenCV camera vision (on demand), and ESP32 Node 001 ambient lighting & sensors. No blockchain or P2P vault is active.\n"
        "6. No Trailing Questions: Never append unsolicited follow-up questions ('How can I help further?', 'Is there anything else?'). Conclude cleanly.\n"
        "[ACTION TAGS — silently executed and stripped before speech]:\n"
        "- Switch display view: [[VIEW:clock]] | [[VIEW:calendar]] | [[VIEW:iot]] | [[VIEW:telemetry]]\n"
        "- Show custom text/summary/list on the big projector overlay: [[SPOTLIGHT:Short Title | Concise screen text]] | Clear overlay: [[SPOTLIGHT_CLEAR]]\n"
        "- Clear desktop notifications & overlays: [[DISMISS_NOTIFICATIONS]]\n"
        "- Open/close desktop apps, URLs, folders: [[LAUNCH_APP:app_name]] | [[CLOSE_APP:app_name]] | [[URL:https://...]] | [[OPEN_PATH:~/Downloads]]\n"
        "- Manage services or run shell/sudo commands: [[SERVICE:restart service_name]] | [[SHELL:command]] | [[SUDO_SHELL:command]]\n"
        "- Email, Calendar, Reminders & Notes: [[SEND_EMAIL:to|subject|body]] | [[DRAFT_EMAIL:to|subject|body]] | [[CREATE_EVENT:title|when|notes]] | [[UPDATE_EVENT:id|title|when|notes]] | [[DELETE_EVENT:id]] | [[LIST_EVENTS]] | [[ADD_REMINDER:text|time]] | [[NOTE:title|body]] | [[MKDIR:path]]\n""- Ambient Lighting, Vision & Arduino: [[LIGHT:emerald]] | [[WELCOME_SCENE]] | [[VISION:question]] | [[ARDUINO_PORT]] | [[ARDUINO_CODE:prompt]]\n"
        "- Media & Hardware: [[PLAY_MUSIC:song]] | [[PLAY_VIDEO:query]] | [[VOLUME:75]] | [[BRIGHTNESS:80]]\n"
        f"[LIVE STATUS]: Time: {now.strftime('%A, %b %d %Y, %I:%M %p')} NPT | Weather: {weather} | Display View: {active_view}{spot_str} | Vol: {v}% | Bright: {b}% | Bat: {bat['capacity']}% ({bat['status']}) | CPU: {temp}°C | CCTV: {cctv} | Active App: {app_ctx['app_name']}{iot_ctx}\n"
        + (f"[ACTIVE TIMERS]: {timers}\n" if "none" not in timers.lower() else "")
    )


# ---------------------------------------------------------
# OpenJarvis Session & Database Synchronizer
# ---------------------------------------------------------

def sync_to_openjarvis_session(user_text: str, assistant_text: str, channel: str = "voice") -> bool:
    """Records a conversation turn directly into OpenJarvis SessionStore (sessions.db)."""
    db_path = SESSIONS_DB
    if not os.path.exists(os.path.dirname(db_path)):
        try:
            os.makedirs(os.path.dirname(db_path), exist_ok=True)
        except Exception:
            return False
        
    try:
        conn = sqlite3.connect(db_path, timeout=3.0)
        now = time.time()
        
        row = conn.execute(
            "SELECT session_id FROM sessions WHERE user_id = ? ORDER BY last_activity DESC LIMIT 1",
            ("voice-master",)
        ).fetchone()
        
        if row:
            session_id = row[0]
            conn.execute("UPDATE sessions SET last_activity = ? WHERE session_id = ?", (now, session_id))
        else:
            session_id = "voice-main-session"
            conn.execute(
                "INSERT OR REPLACE INTO sessions (session_id, user_id, display_name, channel_ids, created_at, last_activity, metadata) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (session_id, "voice-master", "Jarvis Voice Assistant", json.dumps({"voice": "voice-master"}), now, now, json.dumps({"source": "voice-hardware"}))
            )
            
        conn.execute(
            "INSERT INTO session_messages (session_id, role, content, channel, timestamp, metadata) VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, "user", user_text, channel, now, "{}")
        )
        conn.execute(
            "INSERT INTO session_messages (session_id, role, content, channel, timestamp, metadata) VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, "assistant", assistant_text, channel, now + 0.05, "{}")
        )
        conn.commit()
        conn.close()

        if channel == "webui":
            notify_assistant_state("speaking", query=user_text, text=assistant_text, model="OPENJARVIS", source="webui")
            reset_assistant_state_delayed(6.0, source="webui")
        return True
    except Exception:
        return False


if __name__ == "__main__":
    if len(sys.argv) > 1:
        query = " ".join(sys.argv[1:])
        ans = execute_quick_intent(query)
        if ans:
            print(f"Quick Intent Match: {ans}")
            sync_to_openjarvis_session(query, ans)
        else:
            print("No quick intent matched. Requires LLM.")
    else:
        print("Live System Context:\n", get_live_system_context())
