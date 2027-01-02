import http.server
import socketserver
import json
import urllib.request
import urllib.parse
import urllib.error
import threading
import time
import os
import sys
import subprocess
import queue
import socket

def get_lan_ip():
    """Detect local LAN/Hotspot IPv4 address for scannable QR generation."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"

PI_BASE_URL = os.environ.get("PI_AAMPS_URL", "http://192.168.18.159:8000")
REQUEST_TIMEOUT = 3.0
PORT = int(os.environ.get("CLOCK_PORT", 8088))

# Load Softwarica Command Room Engine
try:
    candidates = [
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"),
        "/srv/company-storage/openjarvis/src/scripts"
    ]
    for c in candidates:
        if os.path.exists(c) and c not in sys.path:
            sys.path.insert(0, c)
    import command_room
    cmd_engine = command_room.engine
except Exception as e:
    cmd_engine = None

# In-memory screen view & spotlight state controlled from phone, voice, or screen
INDEX_HTML_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html")
try:
    SERVER_BUILD_ID = str(int(os.path.getmtime(INDEX_HTML_PATH)))
except Exception:
    SERVER_BUILD_ID = str(int(time.time()))

current_screen_view = "clock"  # "clock", "calendar", "commandroom", "telemetry"
current_spotlight = {"active": False, "title": "", "body": "", "badge": "JARVIS DISPLAY", "qr_url": ""}
remote_dialogue_history = []
remote_history_lock = threading.RLock()
JARVIS_API_TOKEN = os.environ.get("JARVIS_API_TOKEN", "").strip()



def _load_vision_guard():
    local_scripts = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
    for sd_path in (local_scripts, "/srv/company-storage/openjarvis/src/scripts"):
        if os.path.exists(sd_path) and sd_path not in sys.path:
            sys.path.insert(0, sd_path)
    import vision_guard as vg
    return vg

def _load_agent_modules():
    local_scripts = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
    for sd_path in (local_scripts, "/srv/company-storage/openjarvis/src/scripts"):
        if os.path.exists(sd_path) and sd_path not in sys.path:
            sys.path.insert(0, sd_path)
    import agentic_engine as ae
    import hardware_control as hc
    import jarvis_mcp_server as mcp
    return ae, hc, mcp


def _build_openapi_spec(host_header: str) -> dict:
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Jarvis Agentic OS & Softwarica Command Room API",
            "version": "1.0.0",
            "description": "Full CRUD, P2P Blockchain, Email/Event Automation, Code Sharing, and HTTP JSON-RPC MCP API.",
        },
        "servers": [{"url": f"http://{host_header}"}],
        "paths": {
            "/api/v1/activity": {"get": {"summary": "Full activity snapshot (events, files, email, P2P, view)"}},
            "/api/v1/tools": {"get": {"summary": "List all registered MCP tools"}},
            "/api/v1/mcp": {"post": {"summary": "JSON-RPC 2.0 MCP endpoint (initialize, tools/list, tools/call)"}},
            "/api/v1/execute": {"post": {"summary": "Execute prompt or direct tool call"}},
            "/api/v1/events": {"get": {"summary": "List events/meetings"}, "post": {"summary": "Create event/meeting"}},
            "/api/v1/events/update": {"post": {"summary": "Update event/meeting by id"}},
            "/api/v1/events/delete": {"post": {"summary": "Delete event/meeting by id"}},
            "/api/v1/files": {"get": {"summary": "List shared code/files"}, "post": {"summary": "Write and share code file"}},
            "/api/files/{filename}": {"get": {"summary": "Download shared code/file"}},
            "/api/v1/email/scan": {"post": {"summary": "Scan unread emails and auto-schedule meetings/events"}},
            "/api/p2p/chain": {"get": {"summary": "Get P2P blockchain snapshot"}},
            "/api/p2p/rogue": {"post": {"summary": "Simulate forged rogue override rejection"}},
        },
    }

# In-memory weather cache
cached_weather = {
    "temperature_2m": 16.0,
    "relative_humidity_2m": 90,
    "apparent_temperature": 17.0,
    "weather_code": 45,
    "status": "cached"
}


def fetch_kathmandu_weather():
    global cached_weather
    url = (
        "https://api.open-meteo.com/v1/forecast"
        "?latitude=27.7172&longitude=85.3240"
        "&current=temperature_2m,relative_humidity_2m,apparent_temperature,weather_code"
        "&timezone=Asia%2FKathmandu"
    )
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "AAMPS-Clock-Dashboard/1.0"})
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                current = data.get("current")
                if current:
                    cached_weather = {
                        "temperature_2m": current.get("temperature_2m"),
                        "relative_humidity_2m": current.get("relative_humidity_2m"),
                        "apparent_temperature": current.get("apparent_temperature"),
                        "weather_code": current.get("weather_code"),
                        "status": "ok"
                    }
    except Exception:
        pass


def weather_background_worker():
    while True:
        fetch_kathmandu_weather()
        time.sleep(600)


weather_thread = threading.Thread(target=weather_background_worker, daemon=True)
weather_thread.start()

# =========================================================
# JARVIS ASSISTANT STATE & REAL-TIME SSE BROADCAST
# =========================================================
assistant_lock = threading.RLock()
assistant_state = {
    "state": "idle",       # "idle", "listening", "thinking", "speaking", "alert"
    "query": "",
    "text": "",
    "model": "",
    "source": "voice",     # "voice", "webui", "screen"
    "view": current_screen_view,
    "spotlight": current_spotlight,
    "build_id": SERVER_BUILD_ID,
    "timestamp": time.time(),
    "updated_at": time.time()
}
assistant_subscribers = []  # list of queue.Queue for SSE streams


def broadcast_assistant_state(st):
    """Broadcast state to all open Server-Sent Event (SSE) clients."""
    global assistant_subscribers
    with assistant_lock:
        data = f"data: {json.dumps(st)}\n\n".encode("utf-8")
        dead = []
        for q in assistant_subscribers:
            try:
                q.put_nowait(data)
            except Exception:
                dead.append(q)
        for q in dead:
            if q in assistant_subscribers:
                assistant_subscribers.remove(q)


def assistant_watchdog():
    """Reset assistant state to idle if stuck in non-idle state for too long."""
    while True:
        time.sleep(1.0)
        reset_needed = False
        with assistant_lock:
            now = time.time()
            st = assistant_state.get("state")
            updated = assistant_state.get("updated_at", now)
            if st in ("listening", "thinking") and (now - updated > 30.0):
                assistant_state["state"] = "idle"
                assistant_state["text"] = ""
                assistant_state["updated_at"] = now
                reset_needed = True
            elif st in ("speaking", "alert") and (now - updated > 45.0):
                assistant_state["state"] = "idle"
                assistant_state["text"] = ""
                assistant_state["updated_at"] = now
                reset_needed = True
            st_copy = dict(assistant_state)
        if reset_needed:
            broadcast_assistant_state(st_copy)


assistant_thread = threading.Thread(target=assistant_watchdog, daemon=True)
assistant_thread.start()


# Query local MPRIS media players on the laptop (e.g. YouTube in Firefox/Chrome, Spotify, VLC)
def query_local_mpris():
    try:
        env = dict(os.environ)
        env["XDG_RUNTIME_DIR"] = "/run/user/1000"
        cmd = [
            "playerctl",
            "metadata",
            "--format",
            "{{playerName}}|||{{status}}|||{{artist}}|||{{title}}|||{{position}}|||{{mpris:length}}"
        ]
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=0.8)
        if proc.returncode == 0 and proc.stdout.strip():
            lines = [l for l in proc.stdout.strip().split("\n") if "|||" in l]
            if lines:
                parts = lines[0].split("|||")
                if len(parts) >= 4:
                    raw_player = parts[0].strip()
                    status = parts[1].strip()
                    artist = parts[2].strip()
                    title = parts[3].strip()

                    pos_sec = 0.0
                    if len(parts) > 4 and parts[4].strip():
                        try:
                            pos_sec = round(float(parts[4].strip()) / 1000000.0, 1)
                        except Exception:
                            pass

                    dur_sec = 0.0
                    if len(parts) > 5 and parts[5].strip():
                        try:
                            dur_sec = round(float(parts[5].strip()) / 1000000.0, 1)
                        except Exception:
                            pass

                    # Determine application name
                    app_name = "LAPTOP AUDIO"
                    low = raw_player.lower()
                    if "firefox" in low:
                        app_name = "YOUTUBE · FIREFOX"
                    elif "chromium" in low or "chrome" in low:
                        app_name = "YOUTUBE · CHROME"
                    elif "spotify" in low:
                        app_name = "SPOTIFY"
                    elif "vlc" in low:
                        app_name = "VLC"
                    elif "mpv" in low:
                        app_name = "MPV"

                    is_playing = (status.lower() == "playing")
                    if is_playing or title or artist:
                        track_name = f"{artist} - {title}".strip(" -") if (artist or title) else title
                        return {
                            "playing": is_playing,
                            "paused": not is_playing,
                            "artist": artist,
                            "title": title,
                            "track": track_name,
                            "position": pos_sec,
                            "duration": dur_sec,
                            "volume": 75,
                            "source": "laptop",
                            "app": app_name,
                            "connected": True
                        }
    except Exception:
        pass
    return None


_last_pi_status = None
_last_pi_time = 0.0


def query_pi_status(force=False):
    global _last_pi_status, _last_pi_time
    now = time.time()
    if not force and _last_pi_status and (now - _last_pi_time < 1.2):
        return _last_pi_status

    try:
        req = urllib.request.Request(
            f"{PI_BASE_URL}/api/status",
            headers={"User-Agent": "AAMPS-Clock-Dashboard/1.0"}
        )
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                player = data.get("player") or {}
                current_song = data.get("current_song") or {}
                paused = bool(player.get("paused", True))
                artist = (current_song.get("artist") or "").strip()
                title = (current_song.get("title") or current_song.get("name") or "").strip()
                track_str = f"{artist} - {title}".strip(" -") if (artist or title) else (current_song.get("track") or "")

                is_playing = (not paused) and bool(title or artist)
                status_res = {
                    "playing": is_playing,
                    "paused": paused,
                    "artist": artist,
                    "title": title,
                    "track": track_str,
                    "position": float(player.get("position", 0.0)),
                    "duration": float(player.get("duration", 0.0)),
                    "volume": int(player.get("volume", 60)),
                    "source": "pi-aamps",
                    "app": "PI-AAMPS",
                    "connected": True
                }
                _last_pi_status = status_res
                _last_pi_time = now
                return status_res
    except Exception:
        pass

    if _last_pi_status and (now - _last_pi_time < 5.0):
        return _last_pi_status

    return {
        "playing": False,
        "paused": True,
        "artist": "",
        "title": "",
        "track": "",
        "position": 0.0,
        "duration": 0.0,
        "volume": 0,
        "source": "none",
        "app": "STANDBY",
        "connected": False,
        "error": "Pi offline"
    }


def query_unified_music():
    # 1. If laptop is actively playing local media (YouTube/Spotify), prioritize it
    local = query_local_mpris()
    if local and local.get("playing"):
        return local

    # 2. Check Pi status
    pi = query_pi_status()
    if pi and pi.get("playing"):
        return pi

    # 3. If laptop has paused media with a title
    if local and (local.get("title") or local.get("artist")):
        return local

    # 4. Fallback to Pi status
    return pi


_last_devices_info = None
_last_devices_time = 0.0
_last_paired_cache = [
    {"mac": "C0:D5:E2:38:B9:14", "name": "Sharad's A16", "type": "phone", "connected": False}
]
_last_paired_time = 0.0


def query_devices_info(force=False):
    global _last_devices_info, _last_devices_time, _last_paired_cache, _last_paired_time
    now = time.time()
    if not force and _last_devices_info and (now - _last_devices_time < 3.0):
        return _last_devices_info

    outputs = [
        {"id": "jack", "name": "3.5mm Headphone Jack (Analog Speaker)", "active": True, "type": "analog"},
        {"id": "hdmi", "name": "HDMI High-Def Audio (TV / Display)", "active": False, "type": "hdmi"},
        {"id": "bluetooth", "name": "Bluetooth Wireless Audio Sink", "active": False, "type": "bluetooth"}
    ]
    bt_info = {
        "powered": True,
        "discoverable": True,
        "mode": "receiver",
        "name": "pi-aamps Audio Receiver",
        "paired": _last_paired_cache,
        "connected_device": None
    }
    pi_alive = False

    try:
        req = urllib.request.Request(f"{PI_BASE_URL}/api/audio/outputs", headers={"User-Agent": "AAMPS-Clock/1.0"})
        with urllib.request.urlopen(req, timeout=2.0) as r:
            if r.status == 200:
                raw_outputs = json.loads(r.read().decode())
                if isinstance(raw_outputs, list) and len(raw_outputs) > 0:
                    outputs = raw_outputs
                pi_alive = True
    except Exception:
        pass

    try:
        req = urllib.request.Request(f"{PI_BASE_URL}/api/bluetooth/status", headers={"User-Agent": "AAMPS-Clock/1.0"})
        with urllib.request.urlopen(req, timeout=2.0) as r:
            if r.status == 200:
                bt_data = json.loads(r.read().decode())
                bt_info["powered"] = bt_data.get("powered", True)
                bt_info["discoverable"] = bt_data.get("discoverable", True)
                bt_info["mode"] = bt_data.get("mode", "receiver")
                bt_info["connected_device"] = bt_data.get("connected_device")
                pi_alive = True
    except Exception:
        pass

    # Only query paired devices every 60s to avoid Pi scan timeout
    if (now - _last_paired_time > 60.0) or force:
        try:
            req = urllib.request.Request(f"{PI_BASE_URL}/api/bluetooth/devices", headers={"User-Agent": "AAMPS-Clock/1.0"})
            with urllib.request.urlopen(req, timeout=4.5) as r:
                if r.status == 200:
                    paired_devs = json.loads(r.read().decode())
                    if isinstance(paired_devs, list) and len(paired_devs) > 0:
                        _last_paired_cache = paired_devs
                        bt_info["paired"] = paired_devs
                    _last_paired_time = now
                    pi_alive = True
        except Exception:
            pass

    res = {
        "lan_ip": "192.168.18.89",
        "tailscale_ip": "100.86.58.47",
        "pi_ip": "192.168.18.159",
        "pi_connected": pi_alive,
        "outputs": outputs,
        "bluetooth": bt_info,
        "screen_view": current_screen_view
    }
    _last_devices_info = res
    _last_devices_time = now
    return res


def forward_pi_post(endpoint, payload=None, timeout=REQUEST_TIMEOUT):
    try:
        url = f"{PI_BASE_URL}{endpoint}"
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {
            "User-Agent": "AAMPS-Clock-Dashboard/1.0",
            "Content-Type": "application/json"
        } if body is not None else {"User-Agent": "AAMPS-Clock-Dashboard/1.0"}

        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp_body = resp.read().decode("utf-8")
            try:
                return json.loads(resp_body)
            except Exception:
                return {"status": "ok", "raw": resp_body}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def control_laptop_media(action, val=None):
    env = dict(os.environ)
    env["XDG_RUNTIME_DIR"] = "/run/user/1000"
    try:
        if action == "toggle":
            subprocess.run(["playerctl", "play-pause"], env=env, timeout=1.0)
            return {"status": "ok", "target": "laptop"}
        elif action == "next":
            subprocess.run(["playerctl", "next"], env=env, timeout=1.0)
            return {"status": "ok", "target": "laptop"}
        elif action == "prev":
            subprocess.run(["playerctl", "previous"], env=env, timeout=1.0)
            return {"status": "ok", "target": "laptop"}
        elif action == "volume" and val is not None:
            # Scale 0-100 to wpctl and ensure unmuted
            vol_float = max(0.0, min(1.0, float(val) / 100.0))
            subprocess.run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", str(vol_float)], env=env, timeout=1.0)
            subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"], env=env, timeout=1.0)
            subprocess.run(["amixer", "-c", "0", "sset", "Master", "unmute"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1.0)
            subprocess.run(["amixer", "-c", "0", "sset", "Speaker", "unmute"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1.0)
            return {"status": "ok", "target": "laptop"}
    except Exception as e:
        return {"status": "error", "message": str(e)}
    return {"status": "error", "message": "Unknown action"}


class ClockRequestHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        directory = os.path.dirname(os.path.abspath(__file__))
        super().__init__(*args, directory=directory, **kwargs)

    def log_message(self, format, *args):
        if args and any(p in str(args[0]) for p in ("/api/view", "/api/music", "/api/weather")):
            return
        super().log_message(format, *args)

    def send_json(self, data, code=200):
        try:
            body = json.dumps(data).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def handle_command_room_action(self, action, params):
        if not cmd_engine:
            self.send_json({"status": "error", "message": "Command Room engine not available"}, 500)
            return

        raw_narrate = params.get("narrate", True)
        if isinstance(raw_narrate, str):
            narrate = raw_narrate.lower() not in ("false", "0", "no")
        else:
            narrate = bool(raw_narrate)

        action = (action or "").upper()
        res_state = None
        if action in ("WELCOME_ALL", "WELCOME", "GREET"):
            res_state = cmd_engine.announce_welcome(params.get("message"), narrate=narrate)
        elif action in ("ACTIVATE", "ACTIVATE_COMMAND_ROOM", "IGNITE"):
            res_state = cmd_engine.activate_command_room(narrate=narrate)
        elif action in ("ROGUE_ATTACK", "ROGUE", "FORGE_ATTACK"):
            res_state = cmd_engine.simulate_rogue_attack(params.get("command", "SHUTDOWN_LIGHTS"), params.get("attacker", "rogue-node"), narrate=narrate)
        elif action in ("START_ACT1", "ACT1_START", "BLACKOUT"):
            res_state = cmd_engine.start_act1_blackout(narrate=narrate)
        elif action in ("VOTE", "SIGN", "ADD_VOTE"):
            count = int(params.get("count", 1))
            signer = params.get("signer")
            res_state = cmd_engine.record_validator_signature(count, signer, narrate=narrate)
            if hasattr(cmd_engine, "_commit_p2p"):
                cmd_engine._commit_p2p("VALIDATOR_VOTE", {"count": count}, issuer=signer or "STUDENT_NODE")
                res_state = cmd_engine.get_state()
                cmd_engine.broadcast()
        elif action in ("SET_SIGNATURES", "ADMIN_SIGNATURES"):
            val = int(params.get("count", 0))
            res_state = cmd_engine.set_signatures(val, narrate=narrate)
        elif action in ("UNLOCK_VAULT", "UNLOCK"):
            if hasattr(cmd_engine, "_commit_p2p"):
                cmd_engine._commit_p2p("UNLOCK_VAULT", {"threshold": 20})
            res_state = cmd_engine.unlock_vault(narrate=narrate)
        elif action in ("NEXT_HOP", "VERIFY_HOP"):
            if hasattr(cmd_engine, "_commit_p2p"):
                cmd_engine._commit_p2p("VERIFY_HOP", {})
            res_state = cmd_engine.advance_supply_chain_hop(narrate=narrate)
        elif action in ("TAMPER_ALERT", "BREACH", "SABOTAGE"):
            res_state = cmd_engine.trigger_tamper_alert(narrate=narrate)
        elif action in ("REJECT_BAD_BLOCK", "RESTORE", "CONSENSUS_RECOVERY"):
            if hasattr(cmd_engine, "_commit_p2p"):
                cmd_engine._commit_p2p("REJECT_BAD_BLOCK", {"status": "RESTORED"})
            res_state = cmd_engine.reject_bad_block_restore(narrate=narrate)
        elif action in ("SQUAD_HIJACK", "HIJACK"):
            sq = params.get("squad", "squad1")
            msg = params.get("message")
            res_state = cmd_engine.trigger_squad_hijack(sq, msg, narrate=narrate)
        elif action in ("RESET", "STANDBY"):
            res_state = cmd_engine.reset_to_standby()
        else:
            self.send_json({"status": "error", "message": f"Unknown command action: {action}"}, 400)
            return

        self.send_json({"status": "ok", "action": action, "state": res_state})

    def do_GET(self):
        global current_screen_view, current_spotlight
        parsed = urllib.parse.urlparse(self.path)
        clean_path = parsed.path
        query_params = urllib.parse.parse_qs(parsed.query)

        if clean_path in ("/api/music", "/api/music/status"):
            self.send_json(query_unified_music())
        elif clean_path == "/api/weather":
            self.send_json(cached_weather)
        elif clean_path == "/api/devices":
            self.send_json(query_devices_info())
        elif clean_path == "/api/view":
            self.send_json({"view": current_screen_view, "build_id": SERVER_BUILD_ID})
        elif clean_path == "/api/pilot/state":
            _load_vision_guard()
            import pilot_mode as pm
            self.send_json(pm.get_pilot_state())
            return
        elif clean_path == "/api/routines":
            _load_vision_guard()
            import pilot_mode as pm
            self.send_json({"routines": pm.list_routines()})
            return
        elif clean_path == "/api/vision/state":
            vg = _load_vision_guard()
            self.send_json(vg.guard.get_state())
            return
        elif clean_path == "/api/vision/snapshot.jpg":
            vg = _load_vision_guard()
            jpg = vg.guard.get_snapshot_jpeg()
            if not jpg:
                self.send_json({"status": "empty", "message": "No snapshot yet"}, 404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(jpg)))
            self.end_headers()
            self.wfile.write(jpg)
            return
        elif clean_path == "/api/display/spotlight":
            self.send_json(current_spotlight)
        elif clean_path == "/api/health":
            self.send_json({"status": "ok", "service": "aamps-clock-dashboard", "build_id": SERVER_BUILD_ID})
        elif clean_path == "/api/command-room/state":
            self.send_json(cmd_engine.get_state() if cmd_engine else {})
        elif clean_path == "/api/p2p/chain":
            self.send_json(cmd_engine.p2p.get_snapshot() if cmd_engine else {})
        elif clean_path == "/api/v1/openapi.json":
            host_hdr = self.headers.get("Host") or f"{get_lan_ip()}:{PORT}"
            self.send_json(_build_openapi_spec(host_hdr))
            return
        elif clean_path == "/api/v1/tools":
            _, _, mcp = _load_agent_modules()
            self.send_json({"count": len(mcp.TOOLS), "tools": mcp.TOOLS})
            return
        elif clean_path == "/api/v1/events":
            ae, _, _ = _load_agent_modules()
            self.send_json({"events": ae.list_events()})
            return
        elif clean_path == "/api/v1/files":
            ae, _, _ = _load_agent_modules()
            self.send_json({"files": ae.list_shared_files()})
            return
        elif clean_path.startswith("/api/files/"):
            ae, _, _ = _load_agent_modules()
            fname = os.path.basename(urllib.parse.unquote(clean_path[len("/api/files/"):]))
            fpath = os.path.join(ae.SHARED_CODE_DIR, fname)
            if not os.path.isfile(fpath):
                self.send_json({"status": "error", "message": "File not found"}, 404)
                return
            with open(fpath, "rb") as f:
                raw = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        elif clean_path == "/api/v1/activity":
            ae, _, mcp = _load_agent_modules()
            self.send_json({
                "status": "ok",
                "view": current_screen_view,
                "spotlight": current_spotlight,
                "email": ae.get_email_config_status(),
                "events": ae.list_events(25),
                "shared_files": ae.list_shared_files(),
                "tools_count": len(mcp.TOOLS),
                "p2p": cmd_engine.p2p.get_snapshot() if cmd_engine else {},
            })
            return
        elif clean_path == "/api/p2p/node.py":
            node_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "p2p_node.py")
            if not os.path.exists(node_path):
                node_path = "/srv/company-storage/openjarvis/src/scripts/p2p_node.py"
            try:
                with open(node_path, "rb") as f:
                    content = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/x-python; charset=utf-8")
                self.send_header("Content-Disposition", "attachment; filename=p2p_node.py")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
            except Exception as e:
                self.send_json({"status": "error", "message": str(e)}, 404)
            return
        elif clean_path == "/api/command-room/config":
            st = cmd_engine.get_state() if cmd_engine else {}
            self.send_json({
                "welcome": st.get("welcome", {}),
                "integrations": st.get("integrations", {}),
                "host": {"lan_ip": get_lan_ip(), "port": PORT}
            })
        elif clean_path in ("/api/command-room/event", "/api/command-room/action"):
            action = query_params.get("action", [""])[0] or query_params.get("event", [""])[0]
            params = {k: v[0] for k, v in query_params.items()}
            self.handle_command_room_action(action, params)
            return
        elif clean_path == "/api/command-room/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache, no-transform")
            self.send_header("Connection", "keep-alive")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

            q = queue.Queue(maxsize=30)
            if cmd_engine:
                cmd_engine.subscribers.append(q)
                initial_data = f"data: {json.dumps(cmd_engine.get_state())}\n\n".encode("utf-8")
            else:
                initial_data = b"data: {}\n\n"

            try:
                self.wfile.write(initial_data)
                self.wfile.flush()
                while True:
                    try:
                        msg = q.get(timeout=15.0)
                        self.wfile.write(msg)
                        self.wfile.flush()
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, Exception):
                pass
            finally:
                if cmd_engine and q in cmd_engine.subscribers:
                    cmd_engine.subscribers.remove(q)
            return
        elif clean_path == "/api/assistant/state":
            with assistant_lock:
                self.send_json(dict(assistant_state))
        elif clean_path == "/api/assistant/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache, no-transform")
            self.send_header("Connection", "keep-alive")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

            q = queue.Queue(maxsize=30)
            with assistant_lock:
                assistant_subscribers.append(q)
                initial_data = f"data: {json.dumps(dict(assistant_state))}\n\n".encode("utf-8")

            try:
                self.wfile.write(initial_data)
                self.wfile.flush()
                while True:
                    try:
                        msg = q.get(timeout=15.0)
                        self.wfile.write(msg)
                        self.wfile.flush()
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, Exception):
                pass
            finally:
                with assistant_lock:
                    if q in assistant_subscribers:
                        assistant_subscribers.remove(q)
            return
        elif clean_path in ("/remote", "/remote.html", "/audience", "/audience.html"):
            target_html = "audience.html" if "audience" in clean_path else "remote.html"
            try:
                target_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), target_html)
                with open(target_path, "r", encoding="utf-8") as f:
                    content = f.read()
                if "audience" in clean_path and cmd_engine:
                    inject = f"<script>window.__INITIAL_COMMAND_ROOM__ = {json.dumps(cmd_engine.get_state())};</script>"
                    if "</head>" in content:
                        content = content.replace("</head>", f"{inject}\n</head>", 1)
                body = content.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            except Exception:
                super().do_GET()
        elif clean_path in ("/", "/index.html", "/commandroom", "/telemetry"):
            try:
                index_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html")
                with open(index_path, "r", encoding="utf-8") as f:
                    content = f.read()

                initial_view = current_screen_view
                if clean_path == "/commandroom":
                    initial_view = "commandroom"
                elif clean_path == "/telemetry":
                    initial_view = "telemetry"

                cmd_state = cmd_engine.get_state() if cmd_engine else {}
                host_info = {"lan_ip": get_lan_ip(), "port": PORT}

                initial_script = (
                    "<script>\n"
                    f"window.__BUILD_ID__ = \"{SERVER_BUILD_ID}\";\n"
                    f"window.__INITIAL_MUSIC__ = {json.dumps(query_unified_music())};\n"
                    f"window.__INITIAL_WEATHER__ = {json.dumps(cached_weather)};\n"
                    f"window.__INITIAL_VIEW__ = \"{initial_view}\";\n"
                    f"window.__INITIAL_ASSISTANT__ = {json.dumps(dict(assistant_state))};\n"
                    f"window.__INITIAL_COMMAND_ROOM__ = {json.dumps(cmd_state)};\n"
                    f"window.__INITIAL_HOST__ = {json.dumps(host_info)};\n"
                    "</script>"
                )
                if "</head>" in content:
                    content = content.replace("</head>", f"{initial_script}\n</head>", 1)

                body = content.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            except Exception:
                super().do_GET()
        else:
            super().do_GET()

    def do_POST(self):
        global current_screen_view, current_spotlight
        parsed = urllib.parse.urlparse(self.path)
        clean_path = parsed.path
        query_params = urllib.parse.parse_qs(parsed.query)

        def read_body():
            try:
                length = int(self.headers.get("Content-Length", 0))
                if 0 < length <= 8192:
                    raw = self.rfile.read(length).decode("utf-8")
                    return json.loads(raw)
            except Exception:
                pass
            return {}

        # Softwarica Command Room Event & Climax Controller
        if clean_path in ("/api/command-room/event", "/api/command-room/action"):
            body = read_body()
            params = {k: v[0] for k, v in query_params.items()}
            params.update(body)
            action = params.get("action") or params.get("event") or ""
            self.handle_command_room_action(action, params)
            return

        if clean_path == "/api/command-room/config":
            body = read_body()
            if not cmd_engine:
                self.send_json({"status": "error", "message": "Command Room engine not available"}, 500)
                return
            updated_state = cmd_engine.update_integrations(body)
            self.send_json({"status": "ok", "state": updated_state})
            return

        elif clean_path == "/api/p2p/join":
            body = read_body()
            if not cmd_engine:
                self.send_json({"status": "error", "message": "Engine unavailable"}, 500)
                return
            client_ip = self.client_address[0] if self.client_address else "lan"
            peer = cmd_engine.p2p.register_peer(
                node_id=str(body.get("node_id") or f"peer-{client_ip}"),
                host=client_ip,
                client_type=str(body.get("client_type") or "browser"),
                role=str(body.get("role") or "STUDENT_VALIDATOR"),
            )
            cmd_engine.log_event("PEER_JOINED", f"Validator node '{peer['node_id']}' ({peer['client_type']}) joined P2P mesh.")
            cmd_engine.broadcast()
            snap = cmd_engine.p2p.get_snapshot()
            self.send_json({"status": "ok", "peer": peer, "crypto_mode": snap["crypto_mode"], "public_key": snap["public_key"], "chain_length": snap["chain_length"]})
            return

        elif clean_path == "/api/p2p/heartbeat":
            body = read_body()
            if cmd_engine and body.get("node_id"):
                cmd_engine.p2p.heartbeat_peer(str(body.get("node_id")))
            self.send_json({"status": "ok"})
            return

        elif clean_path == "/api/p2p/rogue":
            body = read_body()
            if not cmd_engine:
                self.send_json({"status": "error", "message": "Engine unavailable"}, 500)
                return
            st = cmd_engine.simulate_rogue_attack(
                command=str(body.get("command") or "SHUTDOWN_LIGHTS"),
                attacker=str(body.get("attacker") or "student-rogue"),
                narrate=bool(body.get("narrate", True)),
            )
            self.send_json({"status": "rejected", "reason": "INVALID_ED25519_SIGNATURE", "state": st})
            return

        elif clean_path == "/api/iot/telemetry":
            body = read_body()
            if not cmd_engine:
                self.send_json({"status": "error", "message": "Engine unavailable"}, 500)
                return
            st = cmd_engine.update_iot_telemetry(body)
            self.send_json({"status": "ok", "iot": st.get("iot", {})})
            return

        elif clean_path == "/api/pilot/run":
            body = read_body()
            _load_vision_guard()
            import pilot_mode as pm
            res = pm.run_pilot_task(str(body.get("task") or ""))
            self.send_json(res, 200 if res.get("ok") else 400)
            return
        elif clean_path == "/api/pilot/stop":
            _load_vision_guard()
            import pilot_mode as pm
            self.send_json(pm.stop_pilot())
            return
        elif clean_path == "/api/pilot/screen":
            body = read_body()
            _load_vision_guard()
            import pilot_mode as pm
            res = pm.describe_screen(str(body.get("question") or "Describe what is currently visible on this computer screen in 2 concise sentences."))
            self.send_json(res, 200 if res.get("ok") else 400)
            return
        elif clean_path == "/api/routines":
            body = read_body()
            _load_vision_guard()
            import pilot_mode as pm
            action = (body.get("action") or "create").lower()
            if action == "delete":
                self.send_json(pm.delete_routine(str(body.get("trigger") or "")))
            elif action == "run":
                out = pm.run_routine(str(body.get("trigger") or ""))
                self.send_json({"ok": bool(out), "message": out or "Routine not found."})
            else:
                self.send_json(pm.create_routine(str(body.get("trigger") or ""), body.get("actions") or ""))
            return
        elif clean_path == "/api/vision/config":
            body = read_body()
            vg = _load_vision_guard()
            st = vg.guard.configure(body if isinstance(body, dict) else {})
            self.send_json({"status": "ok", "vision": st})
            return
        elif clean_path == "/api/vision/enroll":
            vg = _load_vision_guard()
            res = vg.guard.enroll_owner()
            self.send_json(res, 200 if res.get("ok") else 400)
            return
        elif clean_path == "/api/vision/clear-owner":
            vg = _load_vision_guard()
            self.send_json(vg.guard.clear_owner())
            return
        elif clean_path == "/api/vision/ask":
            body = read_body()
            vg = _load_vision_guard()
            res = vg.guard.ask_live_eyes(str(body.get("question") or ""), speak=bool(body.get("speak", False)))
            self.send_json(res, 200 if res.get("ok") else 400)
            return
        elif clean_path == "/api/vision/check":
            vg = _load_vision_guard()
            res = vg.guard.check_now()
            self.send_json(res, 200 if res.get("ok") else 400)
            return
        elif clean_path == "/api/vision/test-alert":
            vg = _load_vision_guard()
            self.send_json(vg.guard.test_alert())
            return
        elif clean_path == "/api/integrations/email":
            body = read_body()
            email_addr = (body.get("email") or "").strip()
            app_pw = (body.get("app_password") or body.get("password") or "").strip()
            if not email_addr or not app_pw:
                self.send_json({"status": "error", "message": "Email and App Password are required"}, 400)
                return
            local_scripts = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
            for sd_path in (local_scripts, "/srv/company-storage/openjarvis/src/scripts"):
                if os.path.exists(sd_path) and sd_path not in sys.path:
                    sys.path.insert(0, sd_path)
            import hardware_control as hc
            msg = hc.configure_email(
                email_addr,
                app_pw,
                imap_server=body.get("imap_server", "imap.gmail.com"),
                smtp_server=body.get("smtp_server", "smtp.gmail.com"),
            )
            self.send_json({"status": "ok", "message": msg, "email": email_addr})
            return

        elif clean_path == "/api/assistant/state":
            body = read_body()
            with assistant_lock:
                st = body.get("state", "idle")
                assistant_state["state"] = st
                if "query" in body:
                    assistant_state["query"] = body["query"]
                if "text" in body:
                    assistant_state["text"] = body["text"]
                if "model" in body:
                    assistant_state["model"] = body["model"]
                if "source" in body:
                    assistant_state["source"] = body.get("source", "voice")
                assistant_state["view"] = current_screen_view
                assistant_state["spotlight"] = current_spotlight
                assistant_state["build_id"] = SERVER_BUILD_ID
                assistant_state["updated_at"] = time.time()
                st_copy = dict(assistant_state)
            broadcast_assistant_state(st_copy)
            self.send_json({"status": "ok", "state": st_copy})
            return

        elif clean_path == "/api/display/spotlight":
            body = read_body()
            if body.get("active") is False or query_params.get("clear"):
                current_spotlight = {"active": False, "title": "", "body": "", "badge": "JARVIS DISPLAY", "qr_url": ""}
            else:
                current_spotlight = {
                    "active": True,
                    "title": str(body.get("title") or "JARVIS DISPLAY").strip(),
                    "body": str(body.get("body") or "").strip(),
                    "badge": str(body.get("badge") or "JARVIS DISPLAY").strip(),
                    "qr_url": str(body.get("qr_url") or "").strip()
                }
            with assistant_lock:
                assistant_state["spotlight"] = current_spotlight
                assistant_state["view"] = current_screen_view
                assistant_state["build_id"] = SERVER_BUILD_ID
                assistant_state["updated_at"] = time.time()
                st_copy = dict(assistant_state)
            broadcast_assistant_state(st_copy)
            self.send_json({"status": "ok", "spotlight": current_spotlight})
            return

        elif clean_path == "/api/assistant/clear":
            with remote_history_lock:
                remote_dialogue_history.clear()
            self.send_json({"status": "ok", "message": "Conversation context cleared."})
            return

        elif clean_path == "/api/assistant/trigger":
            # Screen / Remote tap trigger
            try:
                with open("/tmp/jarvis_trigger", "w") as f:
                    f.write(str(time.time()))
            except Exception:
                pass
            with assistant_lock:
                assistant_state["state"] = "listening"
                assistant_state["text"] = "Listening..."
                assistant_state["source"] = "screen"
                assistant_state["updated_at"] = time.time()
                st_copy = dict(assistant_state)
            broadcast_assistant_state(st_copy)
            self.send_json({"status": "ok", "state": st_copy})
            return

        elif clean_path == "/api/assistant/chat":
            body = read_body()
            prompt = (body.get("prompt") or body.get("message") or "").strip()
            speak_aloud = bool(body.get("speak", False))
            if not prompt:
                self.send_json({"status": "error", "message": "Missing prompt"}, 400)
                return

            with assistant_lock:
                assistant_state["state"] = "thinking"
                assistant_state["query"] = prompt
                assistant_state["text"] = "Thinking..."
                assistant_state["source"] = "remote"
                assistant_state["updated_at"] = time.time()
                st_copy = dict(assistant_state)
            broadcast_assistant_state(st_copy)

            # Process intent or AI response via hardware_control (with stateful multi-turn context & action execution)
            try:
                import re
                local_scripts = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
                for sd_path in (local_scripts, "/srv/company-storage/openjarvis/src/scripts"):
                    if os.path.exists(sd_path) and sd_path not in sys.path:
                        sys.path.insert(0, sd_path)
                import hardware_control as hc

                with remote_history_lock:
                    if not remote_dialogue_history:
                        remote_dialogue_history.extend(hc.load_recent_dialogue_turns(max_pairs=6))

                quick_res = hc.execute_quick_intent(prompt)
                if quick_res == "__CLEAR_CONTEXT__":
                    with remote_history_lock:
                        remote_dialogue_history.clear()
                    ans = "Conversation context cleared."
                    model = "FAST-PATH HARDWARE"
                elif quick_res:
                    ans = quick_res
                    model = "FAST-PATH HARDWARE"
                    with remote_history_lock:
                        hc.record_dialogue_turn(remote_dialogue_history, prompt, ans, max_pairs=8)
                else:
                    ans = None
                    model = "GEMINI 3.5 FLASH"
                    with remote_history_lock:
                        chat_msgs = hc.build_contextual_messages(remote_dialogue_history, prompt, max_pairs=8)

                    # Tier 1: Direct Google Gemini API
                    try:
                        ans, model = hc.query_gemini_direct(chat_msgs, max_tokens=240, temperature=0.45, timeout=6.0)
                    except Exception:
                        pass

                    # Tier 2: Llama 3.1 8B Instruct via OpenRouter
                    if not ans:
                        try:
                            openrouter_url = "https://openrouter.ai/api/v1/chat/completions"
                            openrouter_key = hc.OPENROUTER_KEY
                            payload = json.dumps({
                                "model": "meta-llama/llama-3.1-8b-instruct",
                                "messages": chat_msgs,
                                "max_tokens": 200,
                                "temperature": 0.4
                            }).encode("utf-8")
                            req = urllib.request.Request(
                                openrouter_url,
                                headers={
                                    "Content-Type": "application/json",
                                    "Authorization": f"Bearer {openrouter_key}",
                                    "HTTP-Referer": "https://sharadb.com.np",
                                    "X-Title": "Jarvis Remote"
                                },
                                data=payload
                            )
                            with urllib.request.urlopen(req, timeout=4.5) as r:
                                data = json.loads(r.read().decode("utf-8"))
                                ans = data["choices"][0]["message"]["content"].strip()
                            model = "LLAMA 3.1 8B"
                        except Exception:
                            pass

                    # Tier 3: Local Ollama
                    if not ans:
                        try:
                            payload = json.dumps({
                                "model": "qwen2.5:1.5b",
                                "messages": chat_msgs,
                                "stream": False
                            }).encode("utf-8")
                            req = urllib.request.Request(
                                "http://127.0.0.1:11434/api/chat",
                                headers={"Content-Type": "application/json"},
                                data=payload
                            )
                            with urllib.request.urlopen(req, timeout=12.0) as r:
                                data = json.loads(r.read().decode("utf-8"))
                                ans = data["message"]["content"].strip()
                            model = "QWEN LOCAL"
                        except Exception:
                            ans = "I was unable to retrieve a response from reasoning models."
                            model = "SYSTEM"

                    if ans:
                        ans = hc.execute_llm_actions(ans)
                        with remote_history_lock:
                            hc.record_dialogue_turn(remote_dialogue_history, prompt, ans, max_pairs=8)
            except Exception as e:
                ans = f"Error processing request: {e}"
                model = "SYSTEM ERROR"

            with assistant_lock:
                assistant_state["state"] = "speaking"
                assistant_state["query"] = prompt
                assistant_state["text"] = ans
                assistant_state["model"] = model
                assistant_state["source"] = "remote"
                assistant_state["view"] = current_screen_view
                assistant_state["spotlight"] = current_spotlight
                assistant_state["build_id"] = SERVER_BUILD_ID
                assistant_state["updated_at"] = time.time()
                st_copy = dict(assistant_state)
            broadcast_assistant_state(st_copy)

            # Sync to OpenJarvis session
            try:
                hc.sync_to_openjarvis_session(prompt, ans)
            except Exception:
                pass

            if speak_aloud:
                def _do_speak(text_to_speak):
                    try:
                        import tempfile
                        import re
                        clean_s = re.sub(r"\*\*([^*]+)\*\*", r"\1", text_to_speak)
                        clean_s = clean_s.replace("\n", " ").strip()
                        fd, path = tempfile.mkstemp(suffix=".mp3")
                        os.close(fd)
                        subprocess.run([
                            "/srv/company-storage/openjarvis/src/.venv/bin/edge-tts",
                            "--voice", "en-US-BrianNeural",
                            "--text", clean_s,
                            "--write-media", path
                        ], check=True, timeout=20)
                        env = os.environ.copy()
                        env["XDG_RUNTIME_DIR"] = "/run/user/1000"
                        subprocess.run(["pw-play", path], env=env, timeout=30)
                        if os.path.exists(path):
                            os.remove(path)
                    except Exception:
                        pass
                threading.Thread(target=_do_speak, args=(ans,), daemon=True).start()

            # Schedule idle reset after 6 seconds
            def _reset_idle():
                time.sleep(6.0)
                with assistant_lock:
                    if assistant_state.get("state") == "speaking":
                        assistant_state["state"] = "idle"
                        assistant_state["updated_at"] = time.time()
                        st_idle = dict(assistant_state)
                        broadcast_assistant_state(st_idle)
            threading.Thread(target=_reset_idle, daemon=True).start()

            self.send_json({"status": "ok", "prompt": prompt, "response": ans, "model": model})
            return

        # Screen View Controller (Set display to clock, calendar, commandroom, or telemetry from phone remote)
        if clean_path == "/api/view":
            body = read_body()
            v = body.get("view") or (query_params.get("view") or [None])[0]
            if v in ("clock", "calendar", "commandroom", "telemetry"):
                current_screen_view = v
                # Also notify via assistant broadcast so real-time connected screens switch immediately
                with assistant_lock:
                    assistant_state["view"] = current_screen_view
                    assistant_state["spotlight"] = current_spotlight
                    assistant_state["build_id"] = SERVER_BUILD_ID
                    assistant_state["updated_at"] = time.time()
                    st_copy = dict(assistant_state)
                broadcast_assistant_state(st_copy)
                self.send_json({"status": "ok", "view": current_screen_view, "build_id": SERVER_BUILD_ID})
            else:
                self.send_json({"status": "error", "message": "Invalid view"}, 400)
            return

        # Music Controls: detect whether local laptop or Pi is active
        active_music = query_unified_music()
        is_laptop_active = (active_music.get("source") == "laptop")

        if clean_path == "/api/music/toggle":
            if is_laptop_active:
                self.send_json(control_laptop_media("toggle"))
            else:
                self.send_json(forward_pi_post("/api/toggle"))
        elif clean_path == "/api/music/play":
            if is_laptop_active:
                self.send_json(control_laptop_media("toggle"))
            else:
                self.send_json(forward_pi_post("/api/resume"))
        elif clean_path == "/api/music/pause":
            if is_laptop_active:
                self.send_json(control_laptop_media("toggle"))
            else:
                self.send_json(forward_pi_post("/api/pause"))
        elif clean_path == "/api/music/next":
            if is_laptop_active:
                self.send_json(control_laptop_media("next"))
            else:
                self.send_json(forward_pi_post("/api/autoplay/next"))
        elif clean_path == "/api/music/prev":
            if is_laptop_active:
                self.send_json(control_laptop_media("prev"))
            else:
                self.send_json(forward_pi_post("/api/seek", {"position": 0.0}))
        elif clean_path == "/api/music/volume":
            body = read_body()
            val = body.get("volume") or (query_params.get("volume") or query_params.get("val") or [None])[0]
            if val is not None:
                try:
                    vol_int = max(0, min(100, int(val)))
                    if is_laptop_active:
                        self.send_json(control_laptop_media("volume", vol_int))
                    else:
                        self.send_json(forward_pi_post("/api/volume", {"volume": vol_int}))
                    return
                except Exception as e:
                    self.send_json({"status": "error", "message": str(e)}, 400)
                    return
            self.send_json({"status": "error", "message": "Missing volume value"}, 400)
        elif clean_path == "/api/devices/output":
            body = read_body()
            out_id = body.get("output") or (query_params.get("output") or [None])[0]
            if out_id:
                result = forward_pi_post("/api/audio/output", {"output": out_id})
                self.send_json(result)
            else:
                self.send_json({"status": "error", "message": "Missing output parameter"}, 400)
        elif clean_path == "/api/devices/bluetooth/pair":
            result = forward_pi_post("/api/bluetooth/mode", {"mode": "receiver"})
            self.send_json(result)
        elif clean_path == "/api/devices/bluetooth/connect":
            body = read_body()
            mac = body.get("mac") or "C0:D5:E2:38:B9:14"
            result = forward_pi_post("/api/bluetooth/connect", {"mac": mac}, timeout=6.0)
            self.send_json(result)
        elif clean_path == "/api/v1/mcp":
            if JARVIS_API_TOKEN and self.headers.get("Authorization") != f"Bearer {JARVIS_API_TOKEN}":
                self.send_json({"jsonrpc": "2.0", "id": None, "error": {"code": -32001, "message": "Unauthorized"}}, 401)
                return
            body = read_body()
            req_id = body.get("id")
            method = body.get("method")
            params = body.get("params") or {}
            _, _, mcp = _load_agent_modules()
            if method == "initialize":
                self.send_json({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "jarvis-command-room-mcp", "version": "4.0.0"},
                    },
                })
                return
            elif method == "tools/list":
                self.send_json({"jsonrpc": "2.0", "id": req_id, "result": {"tools": mcp.TOOLS}})
                return
            elif method == "tools/call":
                try:
                    out = mcp.handle_call(params.get("name"), params.get("arguments") or {})
                    txt = json.dumps(out, indent=2) if isinstance(out, (dict, list)) else str(out)
                    self.send_json({"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": txt}]}})
                except Exception as e:
                    self.send_json({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32603, "message": str(e)}})
                return
            self.send_json({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}, 400)
            return

        elif clean_path == "/api/v1/execute":
            if JARVIS_API_TOKEN and self.headers.get("Authorization") != f"Bearer {JARVIS_API_TOKEN}":
                self.send_json({"status": "error", "message": "Unauthorized"}, 401)
                return
            body = read_body()
            _, hc, mcp = _load_agent_modules()
            if body.get("tool"):
                try:
                    res = mcp.handle_call(body["tool"], body.get("args") or {})
                    self.send_json({"status": "ok", "tool": body["tool"], "result": res})
                except Exception as e:
                    self.send_json({"status": "error", "message": str(e)}, 400)
                return
            prompt = (body.get("prompt") or "").strip()
            if not prompt:
                self.send_json({"status": "error", "message": "Provide 'prompt' or 'tool'"}, 400)
                return
            quick = hc.execute_quick_intent(prompt)
            self.send_json({"status": "ok", "handled": quick is not None, "response": quick or ""})
            return

        elif clean_path == "/api/v1/events":
            ae, _, _ = _load_agent_modules()
            body = read_body()
            title = (body.get("title") or "").strip()
            start_time = (body.get("start_time") or "").strip()
            if not title or not start_time:
                self.send_json({"status": "error", "message": "title and start_time required"}, 400)
                return
            ev = ae.create_event(title, start_time, body.get("end_time", ""), body.get("location", ""), body.get("notes", ""), body.get("source", "api"))
            self.send_json({"status": "ok", "event": ev})
            return

        elif clean_path == "/api/v1/events/update":
            ae, _, _ = _load_agent_modules()
            body = read_body()
            ev = ae.update_event(int(body.get("id", 0)), body)
            if not ev:
                self.send_json({"status": "error", "message": "Event not found or no valid fields"}, 404)
                return
            self.send_json({"status": "ok", "event": ev})
            return

        elif clean_path == "/api/v1/events/delete":
            ae, _, _ = _load_agent_modules()
            body = read_body()
            ok = ae.delete_event(int(body.get("id", 0)))
            self.send_json({"status": "ok" if ok else "not_found", "deleted": ok})
            return

        elif clean_path == "/api/v1/files":
            ae, _, _ = _load_agent_modules()
            body = read_body()
            host_hdr = self.headers.get("Host") or f"{get_lan_ip()}:{PORT}"
            res = ae.write_and_share_code(body.get("filename", "snippet.py"), body.get("content", ""), base_url=f"http://{host_hdr}")
            self.send_json({"status": "ok", "file": res})
            return

        elif clean_path == "/api/v1/email/scan":
            ae, _, _ = _load_agent_modules()
            created = ae.scan_inbox_for_events(limit=8)
            self.send_json({"status": "ok", "scheduled_events": created, "count": len(created)})
            return

        elif clean_path == "/api/devices/bluetooth/disconnect":
            body = read_body()
            mac = body.get("mac") or "C0:D5:E2:38:B9:14"
            result = forward_pi_post("/api/bluetooth/disconnect", {"mac": mac}, timeout=4.0)
            self.send_json(result)
        else:
            self.send_json({"status": "error", "message": "Endpoint not allowed"}, 404)


class ThreadedTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    try:
        _ae, _, _ = _load_agent_modules()
        _ae.start_email_monitor(interval_sec=300)
    except Exception:
        pass
    with ThreadedTCPServer(("", PORT), ClockRequestHandler) as httpd:
        print(f"Clock Dashboard Server running on port {PORT} (Pi music: {PI_BASE_URL})")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
