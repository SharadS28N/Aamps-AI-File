#!/usr/bin/env python3
"""
Softwarica Command Room - Master Event & Hardware Orchestration Engine
Theme: From Centralized Control to Trustless Execution
Integrates: Solana Devnet + AWS Cloud (IoT Core / Lambda) + Jarvis AI + Smart Lighting (Roomo/ESP32)

Operates standalone or integrated with Jarvis assistant & Clock Dashboard (Port 8088).
Includes built-in synthetic audio generation, modular Solana/AWS QR configuration, and offline failsafes.
"""

import os
import sys
import re
import time
import json
import math
import wave
import struct
import platform
import tempfile
import threading
import subprocess
import urllib.request
import urllib.parse
from datetime import datetime

# Base directories
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR)
SOUNDS_DIR = os.path.join(ROOT_DIR, "sounds")
os.makedirs(SOUNDS_DIR, exist_ok=True)

SERVER_SOUNDS_DIR = "/srv/company-storage/openjarvis/sounds"


def _find_config_path():
    candidates = [
        os.path.join(ROOT_DIR, "portable", "config.json"),
        os.path.join(BASE_DIR, "portable", "config.json"),
        "/home/aamps/portable/config.json",
        "/srv/company-storage/openjarvis/src/portable/config.json",
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    return candidates[0]


def _load_portal_config():
    p = _find_config_path()
    try:
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return {}


def _save_portal_config(cfg: dict):
    p = _find_config_path()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except Exception:
        pass


# =========================================================
# SYNTHETIC AUDIO SOUND EFFECTS GENERATOR
# =========================================================

def _generate_tone_bytes(frequencies, durations, volumes=None, sample_rate=44100):
    audio = bytearray()
    if volumes is None:
        volumes = [0.35] * len(frequencies)
    for freq, duration, vol in zip(frequencies, durations, volumes):
        total_samples = int(sample_rate * duration)
        if freq == 0:
            audio.extend(b'\x00\x00' * total_samples)
            continue
        for i in range(total_samples):
            t = i / sample_rate
            env = math.sin((i / total_samples) * math.pi) ** 0.5
            decay = math.exp(-2.2 * (i / total_samples))
            amplitude = vol * env * decay
            sample = amplitude * math.sin(2 * math.pi * freq * t)
            sample += (amplitude * 0.3) * math.sin(4 * math.pi * freq * t)
            int_sample = max(-32767, min(32767, int(sample * 32767)))
            audio.extend(struct.pack('<h', int_sample))
    return bytes(audio)


def generate_command_room_sounds():
    """Generates sci-fi event sounds if not already present."""
    targets = [SOUNDS_DIR]
    if os.path.exists(SERVER_SOUNDS_DIR) and os.access(SERVER_SOUNDS_DIR, os.W_OK):
        targets.append(SERVER_SOUNDS_DIR)

    for out_dir in targets:
        # 1. Vault Unlock (Heavy mechanical latch + rising cyber chord)
        v_path = os.path.join(out_dir, "command_vault_unlock.wav")
        if not os.path.exists(v_path):
            audio = _generate_tone_bytes(
                [110.0, 164.8, 220.0, 329.6, 440.0, 659.2, 880.0],
                [0.15, 0.15, 0.18, 0.20, 0.25, 0.35, 0.60],
                [0.55, 0.50, 0.50, 0.45, 0.45, 0.40, 0.35]
            )
            with wave.open(v_path, 'wb') as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(44100)
                wf.writeframes(audio)

        # 2. Tamper Alert (Emergency dual-frequency industrial klaxon)
        t_path = os.path.join(out_dir, "command_tamper_alarm.wav")
        if not os.path.exists(t_path):
            freqs = [960.0, 720.0, 960.0, 720.0, 960.0, 720.0, 960.0, 720.0]
            durs = [0.22, 0.22, 0.22, 0.22, 0.22, 0.22, 0.25, 0.35]
            vols = [0.55] * len(freqs)
            audio = _generate_tone_bytes(freqs, durs, vols)
            with wave.open(t_path, 'wb') as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(44100)
                wf.writeframes(audio)

        # 3. Vote Ping (Solana cryptographic block confirmation chime)
        p_path = os.path.join(out_dir, "command_vote_chime.wav")
        if not os.path.exists(p_path):
            audio = _generate_tone_bytes([1318.5, 1760.0], [0.08, 0.18], [0.35, 0.30])
            with wave.open(p_path, 'wb') as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(44100)
                wf.writeframes(audio)

        # 4. Hijack Cyber Pulse (Act 3 Lambda rule deployment burst)
        h_path = os.path.join(out_dir, "command_hijack_pulse.wav")
        if not os.path.exists(h_path):
            audio = _generate_tone_bytes(
                [220.0, 440.0, 880.0, 1760.0, 1174.6],
                [0.10, 0.12, 0.15, 0.25, 0.40],
                [0.45, 0.50, 0.50, 0.45, 0.35]
            )
            with wave.open(h_path, 'wb') as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(44100)
                wf.writeframes(audio)


try:
    generate_command_room_sounds()
except Exception:
    pass


# =========================================================
# CROSS-PLATFORM AUDIO PLAYBACK HELPERS
# =========================================================

def _play_audio_file_sync(filepath: str, timeout: int = 30):
    """Play WAV or MP3 across Linux, macOS, and Windows cleanly."""
    sys_os = platform.system()
    env = os.environ.copy()
    if "XDG_RUNTIME_DIR" not in env:
        env["XDG_RUNTIME_DIR"] = "/run/user/1000"

    if sys_os == "Darwin":
        try:
            subprocess.run(["afplay", filepath], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout)
            return
        except Exception:
            pass
    elif sys_os == "Windows":
        if filepath.lower().endswith(".wav"):
            try:
                import winsound
                winsound.PlaySound(filepath, winsound.SND_FILENAME)
                return
            except Exception:
                pass
        try:
            subprocess.run(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", filepath], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout)
            return
        except Exception:
            pass
        try:
            ps_cmd = (
                f"Add-Type -AssemblyName presentationCore; "
                f"$mp = New-Object System.Windows.Media.MediaPlayer; "
                f"$mp.Open([Uri]'{filepath}'); $mp.Play(); Start-Sleep -Seconds 6"
            )
            subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout)
            return
        except Exception:
            pass
    else:
        for cmd in (
            ["pw-play", filepath],
            ["paplay", filepath],
            ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", filepath],
            ["aplay", "-q", filepath],
        ):
            try:
                res = subprocess.run(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout)
                if res.returncode == 0:
                    return
            except Exception:
                pass


# =========================================================
# COMMAND ROOM STATE MACHINE
# =========================================================

class CommandRoomManager:
    """Singleton manager for the Softwarica Command Room live event."""

    _instance = None
    _lock = threading.RLock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._init_state()
            return cls._instance

    def _init_state(self):
        cfg = _load_portal_config()
        welcome_cfg = cfg.get("welcome", {})
        integ_cfg = cfg.get("integrations", {})
        sol_cfg = cfg.get("solana", {})
        aws_cfg = cfg.get("aws", {})
        voice_cfg = cfg.get("voice", {})

        default_welcome_msg = (
            "Welcome to the Softwarica Command Room! "
            "Presented by the Robotics and AI Club and Creative Tech Club under the IT Club of Softwarica. "
            "Your voice, your room, your private Peer-to-Peer blockchain."
        )

        sol_url = (integ_cfg.get("solana_qr_url") or "auto").strip()
        aws_url = (integ_cfg.get("aws_qr_url") or "auto").strip()

        self.voice_name = voice_cfg.get("voice_name", "en-US-BrianNeural")
        if "Multilingual" in self.voice_name:
            self.voice_name = "en-US-BrianNeural"

        from p2p_chain import P2PBlockchain
        self.p2p = P2PBlockchain()
        p2p_snap = self.p2p.get_snapshot()

        self.state = {
            "mode": "SHOWCASE_STANDBY",
            "phase_title": "Doors Open · Floor Circle Standby",
            "act": 0,
            "welcome": {
                "title": welcome_cfg.get("title", "SOFTWARICA COMMAND ROOM"),
                "subtitle": welcome_cfg.get("subtitle", "Robotics & AI Club × Creative Tech Club · IT Club of Softwarica"),
                "message": welcome_cfg.get("message", default_welcome_msg),
                "active": True
            },
            "integrations": {
                "solana_qr_url": sol_url,
                "solana_qr_label": integ_cfg.get("solana_qr_label", "P2P VALIDATOR PORTAL"),
                "solana_webhook_url": integ_cfg.get("solana_webhook_url", ""),
                "solana_connected": bool(sol_url and sol_url != "auto"),
                "aws_qr_url": aws_url,
                "aws_qr_label": integ_cfg.get("aws_qr_label", "MOBILE NODE & CONTROLLER"),
                "aws_iot_endpoint": integ_cfg.get("aws_iot_endpoint", ""),
                "aws_lambda_url": integ_cfg.get("aws_lambda_url", ""),
                "aws_connected": bool((aws_url and aws_url != "auto") or integ_cfg.get("aws_iot_endpoint") or integ_cfg.get("aws_lambda_url"))
            },
            "vault": {
                "status": "LOCKED",
                "signatures": 0,
                "target_signatures": int(sol_cfg.get("target_signatures", 20)),
                "percentage": 0,
                "unlocked_at": None
            },
            "blockchain": {
                "network": f"Softwarica P2P ({p2p_snap['crypto_mode']} + SHA-256)",
                "cluster": "LAN Peer Mesh (ws/http:8088)",
                "program_id": f"pk:{p2p_snap['public_key'][:20]}...",
                "tps": p2p_snap["peers_online"],
                "avg_slot_time_ms": 18,
                "recent_slot": p2p_snap["chain_length"],
                "recent_hash": p2p_snap["latest_block_hash"][:20] + "...",
                "transactions": []
            },
            "p2p": p2p_snap,
            "iot": {
                "relays": {
                    "ch1_projector": False,
                    "ch2_led_strip": False,
                    "ch3_room_lamps": False,
                    "ch4_floor_circle": False,
                },
                "sensors": {
                    "temperature_c": 24.4,
                    "humidity_pct": 54,
                    "pir_motion": True,
                    "gate_closed": False,
                },
                "mqtt_broker": "127.0.0.1:1883",
            },
            "cloud_bridge": {
                "provider": "Local Mosquitto MQTT + Optional AWS Sandbox",
                "iot_core_topic": aws_cfg.get("iot_core_topic", "softwarica/command-room/state"),
                "lambda_service": aws_cfg.get("lambda_service", "esp32-4ch-relay-controller"),
                "dynamodb_table": aws_cfg.get("dynamodb_table", "LocalP2PLedger"),
                "mqtt_connected": True,
                "recent_events": []
            },
            "lighting": {
                "roomo_scene": "STANDBY_DIM",
                "smart_vault_rgb": "#c2b7a3",
                "ambient_level": "standby"
            },
            "supply_chain": {
                "status": "NORMAL",
                "current_hop_idx": 0,
                "hops": [
                    {"step": "1. Voice Capture (Whisper)", "location": "Host Laptop AI", "status": "VERIFIED", "hash": p2p_snap["latest_block_hash"][:10]},
                    {"step": "2. Ed25519 Signature", "location": "Private Key Host", "status": "VERIFIED", "hash": p2p_snap["public_key"][:10]},
                    {"step": "3. P2P Peer Consensus", "location": "Student Validator Mesh", "status": "PENDING", "hash": "CONSENSUS_GATE"},
                    {"step": "4. ESP32 4-Ch Relay", "location": "Seminar Hall IoT", "status": "WAITING", "hash": "MQTT_EXEC"}
                ]
            },
            "squads": {
                "squad1": {"name": "Node Group 1 · AI Track", "theme": "CHAMPAGNE_IGNITION", "color": "#c2b7a3", "message": "AI Track validator nodes reached P2P consensus!"},
                "squad2": {"name": "Node Group 2 · SE Track", "theme": "ROYAL_INDIGO", "color": "#818cf8", "message": "Software Engineering validator quorum confirmed!"},
                "squad3": {"name": "Node Group 3 · IoT Track", "theme": "WARM_AMBER", "color": "#f59e0b", "message": "IoT Relay Bridge authorized via P2P ledger!"},
                "squad4": {"name": "Node Group 4 · Security", "theme": "EMERALD_SAFE", "color": "#10b981", "message": "Cryptographic audit passed across all peer nodes!"}
            },
            "active_squad": None,
            "last_announcement": welcome_cfg.get("message", default_welcome_msg),
            "updated_at": time.time()
        }
        self.subscribers = []

    def _commit_p2p(self, command: str, params: dict = None, issuer: str = "JARVIS_HOST"):
        """Sign and commit a real block to the P2P chain and refresh blockchain telemetry."""
        ok, rec = self.p2p.submit_transaction(command, params=params, issuer=issuer)
        snap = self.p2p.get_snapshot()
        with self._lock:
            self.state["p2p"] = snap
            self.state["blockchain"]["recent_slot"] = snap["chain_length"]
            self.state["blockchain"]["recent_hash"] = snap["latest_block_hash"][:20] + "..."
            self.state["blockchain"]["tps"] = snap["peers_online"]
            if ok:
                self.state["blockchain"]["transactions"].insert(0, {
                    "sig": rec["tx"]["tx_id"],
                    "slot": rec["index"],
                    "hash": rec["block_hash"][:16],
                    "cmd": rec["tx"]["command"],
                    "time": rec["time_str"],
                })
                self.state["blockchain"]["transactions"] = self.state["blockchain"]["transactions"][:20]
        return ok, rec

    # -----------------------------------------------------
    # Telemetry, Config Persistence & Event Broadcast
    # -----------------------------------------------------
    def get_state(self):
        with self._lock:
            self.state["p2p"] = self.p2p.get_snapshot()
            self.state["blockchain"]["recent_slot"] = self.state["p2p"]["chain_length"]
            self.state["blockchain"]["tps"] = self.state["p2p"]["peers_online"]
            return json.loads(json.dumps(self.state))

    def log_event(self, event_type, details):
        entry = {
            "time": datetime.now().strftime("%H:%M:%S"),
            "event": event_type,
            "details": details
        }
        with self._lock:
            self.state["cloud_bridge"]["recent_events"].insert(0, entry)
            self.state["cloud_bridge"]["recent_events"] = self.state["cloud_bridge"]["recent_events"][:15]
            self.state["updated_at"] = time.time()

    def broadcast(self):
        """Broadcast state updates to all subscribed SSE queues."""
        st = self.get_state()
        data = f"data: {json.dumps(st)}\n\n".encode("utf-8")
        dead = []
        for q in self.subscribers:
            try:
                q.put_nowait(data)
            except Exception:
                dead.append(q)
        for q in dead:
            if q in self.subscribers:
                self.subscribers.remove(q)

    def update_integrations(self, updates: dict):
        """Update Solana Team / AWS Team QR URLs, webhooks, or Welcome message dynamically."""
        cfg = _load_portal_config()
        cfg.setdefault("welcome", {})
        cfg.setdefault("integrations", {})

        with self._lock:
            if "welcome_message" in updates and updates["welcome_message"] is not None:
                msg = str(updates["welcome_message"]).strip()
                if msg:
                    self.state["welcome"]["message"] = msg
                    cfg["welcome"]["message"] = msg

            if "welcome_title" in updates and updates["welcome_title"] is not None:
                t = str(updates["welcome_title"]).strip()
                if t:
                    self.state["welcome"]["title"] = t
                    cfg["welcome"]["title"] = t

            for field in ("solana_qr_url", "solana_qr_label", "solana_webhook_url", "aws_qr_url", "aws_qr_label", "aws_iot_endpoint", "aws_lambda_url"):
                if field in updates and updates[field] is not None:
                    val = str(updates[field]).strip()
                    if field in ("solana_qr_url", "aws_qr_url") and not val:
                        val = "auto"
                    self.state["integrations"][field] = val
                    cfg["integrations"][field] = val

            if updates.get("solana_program_id"):
                pid = str(updates["solana_program_id"]).strip()
                self.state["blockchain"]["program_id"] = pid
                cfg.setdefault("solana", {})["program_id"] = pid

            sol_url = self.state["integrations"]["solana_qr_url"]
            aws_url = self.state["integrations"]["aws_qr_url"]
            self.state["integrations"]["solana_connected"] = bool(sol_url and sol_url != "auto")
            self.state["integrations"]["aws_connected"] = bool(
                (aws_url and aws_url != "auto")
                or self.state["integrations"].get("aws_iot_endpoint")
                or self.state["integrations"].get("aws_lambda_url")
            )

        _save_portal_config(cfg)
        self.log_event("CONFIG_UPDATED", "Updated Welcome / P2P / IoT portal endpoints.")
        self.broadcast()
        return self.get_state()

    # -----------------------------------------------------
    # Audio & Actuation Helpers
    # -----------------------------------------------------
    def play_sound(self, sound_name):
        """Play synthetic or recorded sound effect through local audio device."""
        filename_map = {
            "vault_unlock": "command_vault_unlock.wav",
            "tamper_alarm": "command_tamper_alarm.wav",
            "vote_ping": "command_vote_chime.wav",
            "hijack_pulse": "command_hijack_pulse.wav",
            "ack": "jarvis_ack.wav",
            "listen": "jarvis_listen.wav"
        }
        fname = filename_map.get(sound_name, sound_name)
        candidate_paths = [
            os.path.join(SOUNDS_DIR, fname),
            os.path.join(SERVER_SOUNDS_DIR, fname),
            os.path.join(ROOT_DIR, "sounds", fname)
        ]
        chosen = next((p for p in candidate_paths if os.path.exists(p)), None)
        if chosen:
            threading.Thread(target=_play_audio_file_sync, args=(chosen, 6), daemon=True).start()

    def speak_narration(self, text):
        """Speak crisp English Jarvis narration over hall PA mixer."""
        clean = re.sub(r"\*\*([^*]+)\*\*", r"\1", text or "")
        clean = re.sub(r"[\u0900-\u097f]+", "", clean).replace("\n", " ").strip()
        if not clean:
            return
        with self._lock:
            self.state["last_announcement"] = clean

        def _speak():
            path = None
            try:
                fd, path = tempfile.mkstemp(suffix=".mp3")
                os.close(fd)
                edge_tts = os.path.join(os.path.dirname(sys.executable), "edge-tts")
                if not os.path.exists(edge_tts):
                    edge_tts = "/srv/company-storage/openjarvis/src/.venv/bin/edge-tts"
                if not os.path.exists(edge_tts):
                    edge_tts = "edge-tts"

                subprocess.run([
                    edge_tts,
                    "--voice", self.voice_name,
                    "--text", clean,
                    "--write-media", path
                ], check=True, timeout=25, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                _play_audio_file_sync(path, timeout=35)
            except Exception:
                for fallback_cmd in (["espeak-ng", clean], ["say", clean]):
                    try:
                        subprocess.run(fallback_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
                        break
                    except Exception:
                        pass
            finally:
                if path and os.path.exists(path):
                    try:
                        os.remove(path)
                    except Exception:
                        pass
        threading.Thread(target=_speak, daemon=True).start()

    def trigger_lighting_scene(self, scene_name, rgb_hex=None):
        """Trigger local Roomo smart plugs or ESP32 MQTT scene."""
        with self._lock:
            self.state["lighting"]["roomo_scene"] = scene_name
            if rgb_hex:
                self.state["lighting"]["smart_vault_rgb"] = rgb_hex

        cfg = _load_portal_config()
        default_roomo = cfg.get("lighting", {}).get("roomo_base_url", "http://192.168.43.100/scene")
        roomo_url = os.environ.get("ROOMO_WEBHOOK", default_roomo)

        def _post():
            try:
                payload = json.dumps({"scene": scene_name, "rgb": rgb_hex}).encode("utf-8")
                req = urllib.request.Request(roomo_url, data=payload, headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=1.2):
                    pass
            except Exception:
                pass
        threading.Thread(target=_post, daemon=True).start()

    # -----------------------------------------------------
    # PRE-SHOW WELCOME GREETING
    # -----------------------------------------------------
    def announce_welcome(self, custom_message=None, narrate=True):
        """Trigger official English welcome banner and greeting for guests entering the hall."""
        with self._lock:
            self.state["mode"] = "WELCOME_GREETING"
            self.state["act"] = 0
            self.state["phase_title"] = "Welcome · Softwarica Command Room"
            self.state["welcome"]["active"] = True
            if custom_message:
                self.state["welcome"]["message"] = custom_message
            msg = self.state["welcome"]["message"]
            self.state["last_announcement"] = msg
            self.state["lighting"]["roomo_scene"] = "CYAN_WELCOME"
            self.state["lighting"]["smart_vault_rgb"] = "#00f0ff"

        self.play_sound("vote_ping")
        self.trigger_lighting_scene("CYAN_WELCOME", "#00f0ff")
        self.log_event("WELCOME_ALL", "Official welcome greeting delivered to attendees.")
        if narrate:
            self.speak_narration(msg)
        self.broadcast()
        return self.get_state()

    # -----------------------------------------------------
    # ACT 1: THE CENTRALIZED BLACKOUT & TRUSTLESS UNLOCK
    # -----------------------------------------------------
    def start_act1_blackout(self, narrate=True):
        """Pre-Show to Act 1 transition: Lock room, darken lights, demand 20 signatures."""
        with self._lock:
            target = self.state["vault"]["target_signatures"]
            self.state["mode"] = "ACT1_BLACKOUT"
            self.state["act"] = 1
            self.state["welcome"]["active"] = False
            self.state["phase_title"] = "Act 1 · Centralized Authority Locked"
            self.state["vault"]["status"] = "LOCKED"
            self.state["vault"]["signatures"] = 0
            self.state["vault"]["percentage"] = 0
            self.state["lighting"]["roomo_scene"] = "OFF"
            self.state["lighting"]["smart_vault_rgb"] = "#551a8b"

        self.trigger_lighting_scene("OFF", "#551a8b")
        self.log_event("ACT1_START", f"Centralized admin lock initiated. {target} signatures demanded.")

        intro_text = (
            f"Systems online. Welcome to the Softwarica Command Room. "
            f"Currently, my protocols hold centralized authority over all lighting and physical locks. "
            f"To revoke admin control, {target} independent validator signatures are required on our private P2P blockchain."
        )
        with self._lock:
            self.state["last_announcement"] = intro_text
        if narrate:
            self.speak_narration(intro_text)
        self.broadcast()
        return self.get_state()

    def record_validator_signature(self, count_increment=1, signer_wallet=None, narrate=True):
        """Record Solana Devnet transaction vote toward the 20-signature threshold."""
        milestone_phrase = None
        should_unlock = False

        with self._lock:
            target = self.state["vault"]["target_signatures"]
            current = self.state["vault"]["signatures"]
            new_count = min(target, current + count_increment)
            self.state["vault"]["signatures"] = new_count
            pct = int((new_count / float(target)) * 100) if target > 0 else 100
            self.state["vault"]["percentage"] = pct
            self.state["mode"] = "ACT1_VOTING"
            self.state["act"] = 1
            self.state["welcome"]["active"] = False
            self.state["phase_title"] = f"Act 1 · Collecting Consensus ({new_count}/{target})"

            tx_sig = signer_wallet or f"5Kt{datetime.now().strftime('%M%S%f')[:8]}...Vote"
            tx_entry = {
                "sig": tx_sig,
                "slot": self.state["blockchain"]["recent_slot"] + new_count,
                "count": new_count,
                "time": datetime.now().strftime("%H:%M:%S")
            }
            self.state["blockchain"]["transactions"].insert(0, tx_entry)
            self.state["blockchain"]["transactions"] = self.state["blockchain"]["transactions"][:10]

            self.log_event("VOTE_RECORDED", f"Signature {new_count}/{target} verified on P2P mesh.")

            if new_count in [5, 10, 15, 18, 19] and new_count < target:
                milestone_phrase = f"{new_count} validator signatures verified on the P2P chain."
            elif new_count >= target and current < target:
                should_unlock = True

        self.play_sound("vote_ping")
        self.broadcast()

        if milestone_phrase and narrate:
            self.speak_narration(milestone_phrase)

        if should_unlock:
            self.unlock_vault(narrate=narrate)

        return self.get_state()

    def unlock_vault(self, narrate=True):
        """Act 1 Climax: 20th signature verified! Mechanical unlock, gold lights, cyan particles."""
        with self._lock:
            target = self.state["vault"]["target_signatures"]
            self.state["vault"]["status"] = "UNLOCKED"
            self.state["vault"]["signatures"] = target
            self.state["vault"]["percentage"] = 100
            self.state["vault"]["unlocked_at"] = datetime.now().strftime("%H:%M:%S")
            self.state["mode"] = "ACT1_UNLOCKED"
            self.state["act"] = 1
            self.state["welcome"]["active"] = False
            self.state["phase_title"] = "Act 1 Climax · Smart Vault Unlocked"
            self.state["lighting"]["roomo_scene"] = "STAGE_LIGHTS_ON_GOLD"
            self.state["lighting"]["smart_vault_rgb"] = "#00ff88"

        self.play_sound("vault_unlock")
        self.trigger_lighting_scene("STAGE_LIGHTS_ON_GOLD", "#00ff88")
        self.log_event("UNLOCK_VAULT", "20/20 Consensus reached. Mechanical latch released.")

        unlock_phrase = "Consensus reached. 20 signatures verified. Admin control revoked. Smart Vault unlocked."
        with self._lock:
            self.state["last_announcement"] = unlock_phrase
        if narrate:
            self.speak_narration(unlock_phrase)
        self.broadcast()
        return self.get_state()

    # -----------------------------------------------------
    # ACT 2: SUPPLY CHAIN & DePIN SABOTAGE BREACH
    # -----------------------------------------------------
    def advance_supply_chain_hop(self, hop_index=None, narrate=True):
        """Volunteer scans legitimate checkpoint tag."""
        hop_name = ""
        with self._lock:
            self.state["mode"] = "ACT2_SUPPLY_CHAIN"
            self.state["act"] = 2
            self.state["welcome"]["active"] = False
            self.state["phase_title"] = "Act 2 · Supply Chain Ledger Tracking"
            if hop_index is None:
                hop_index = (self.state["supply_chain"]["current_hop_idx"] + 1) % len(self.state["supply_chain"]["hops"])
            self.state["supply_chain"]["current_hop_idx"] = hop_index
            self.state["supply_chain"]["hops"][hop_index]["status"] = "VERIFIED"
            hop_name = self.state["supply_chain"]["hops"][hop_index]["step"]
            self.log_event("CHECKPOINT_SCAN", f"Checkpoint '{hop_name}' immutably written to Solana Devnet.")

        self.play_sound("vote_ping")
        msg = f"Checkpoint verified: {hop_name}. Ledger confirmed."
        with self._lock:
            self.state["last_announcement"] = msg
        if narrate:
            self.speak_narration(msg)
        self.broadcast()
        return self.get_state()

    def trigger_tamper_alert(self, narrate=True):
        """Act 2 Climax: Auditor scans tampered tag! Red strobe, klaxon, execution halted."""
        with self._lock:
            self.state["mode"] = "ACT2_BREACH"
            self.state["act"] = 2
            self.state["welcome"]["active"] = False
            self.state["phase_title"] = "Act 2 Sabotage · Cryptographic Tamper Alert"
            self.state["supply_chain"]["status"] = "BREACH_DETECTED"
            auditor_hop = self.state["supply_chain"]["hops"][2]
            auditor_hop["status"] = "TAMPER_DETECTED"
            self.state["lighting"]["roomo_scene"] = "RED_STROBE_ALARM"
            self.state["lighting"]["smart_vault_rgb"] = "#ff0033"

        self.play_sound("tamper_alarm")
        self.trigger_lighting_scene("RED_STROBE_ALARM", "#ff0033")
        self.log_event("TAMPER_ALERT", "Cryptographic hash mismatch. AWS Lambda flagged malicious block.")

        alert_phrase = (
            "Warning! Cryptographic integrity breach detected at checkpoint 3. "
            "Hash mismatch on the P2P blockchain. Centralized execution halted pending validator consensus."
        )
        with self._lock:
            self.state["last_announcement"] = alert_phrase
        if narrate:
            self.speak_narration(alert_phrase)
        self.broadcast()
        return self.get_state()

    def reject_bad_block_restore(self, narrate=True):
        """Act 2 Resolution: Seated students tap 'Reject Bad Block', majority consensus restores system."""
        with self._lock:
            self.state["mode"] = "ACT2_RESTORED"
            self.state["act"] = 2
            self.state["welcome"]["active"] = False
            self.state["phase_title"] = "Act 2 Resolved · Bad Block Rejected"
            self.state["supply_chain"]["status"] = "RESOLVED"
            self.state["supply_chain"]["hops"][2]["status"] = "BLOCKED_REJECTED"
            self.state["lighting"]["roomo_scene"] = "STAGE_LIGHTS_ON_GOLD"
            self.state["lighting"]["smart_vault_rgb"] = "#00e5ff"

        self.play_sound("vault_unlock")
        self.trigger_lighting_scene("STAGE_LIGHTS_ON_GOLD", "#00e5ff")
        self.log_event("BLOCK_REJECTED", "Majority consensus reached. Malicious transaction pruned.")

        restore_phrase = "Majority consensus verified. Bad block rejected from ledger. Supply chain integrity restored."
        with self._lock:
            self.state["last_announcement"] = restore_phrase
        if narrate:
            self.speak_narration(restore_phrase)
        self.broadcast()
        return self.get_state()

    # -----------------------------------------------------
    # ACT 3: AWS SANDBOX ROOM HIJACK CHALLENGE
    # -----------------------------------------------------
    def trigger_squad_hijack(self, squad_key, custom_message=None, narrate=True):
        """Squad fires custom AWS Lambda routing rule, shifting room atmosphere."""
        with self._lock:
            self.state["mode"] = "ACT3_HIJACK"
            self.state["act"] = 3
            self.state["welcome"]["active"] = False
            if squad_key not in self.state["squads"]:
                squad_key = "squad1"
            squad_info = self.state["squads"][squad_key]
            self.state["active_squad"] = squad_key
            self.state["phase_title"] = f"Act 3 Finale · {squad_info['name']} Live Trigger"
            self.state["lighting"]["roomo_scene"] = squad_info["theme"]
            self.state["lighting"]["smart_vault_rgb"] = squad_info["color"]
            msg = custom_message or squad_info["message"]
            self.state["last_announcement"] = msg

        self.play_sound("hijack_pulse")
        self._commit_p2p("SQUAD_HIJACK", {"squad": squad_key})
        self.trigger_lighting_scene(squad_info["theme"], squad_info["color"])
        self.log_event("CUSTOM_HIJACK", f"{squad_info['name']} committed P2P block & fired relay rule.")
        if narrate:
            self.speak_narration(msg)
        self.broadcast()
        return self.get_state()

    def activate_command_room(self, narrate=True):
        """Section 3.1/3.2: Voice Ignition ('Hey Jarvis, activate Command Room') -> P2P consensus -> ESP32 Relays ON."""
        ok, blk = self._commit_p2p("ACTIVATE_COMMAND_ROOM", {"relays": "ALL_ON", "gate": "CLOSED"})
        with self._lock:
            self.state["mode"] = "WELCOME_GREETING"
            self.state["act"] = 1
            self.state["welcome"]["active"] = True
            self.state["phase_title"] = f"Command Room Active · Block #{blk.get('index', 1)} Verified"
            self.state["iot"]["relays"] = {
                "ch1_projector": True,
                "ch2_led_strip": True,
                "ch3_room_lamps": True,
                "ch4_floor_circle": True,
            }
            self.state["iot"]["sensors"]["gate_closed"] = True
            self.state["supply_chain"]["hops"][2]["status"] = "VERIFIED"
            self.state["supply_chain"]["hops"][3]["status"] = "VERIFIED"
            self.state["lighting"]["roomo_scene"] = "CHAMPAGNE_IGNITION"
            self.state["lighting"]["smart_vault_rgb"] = "#c2b7a3"
            msg = (
                "Command Room activated. Ed25519 signature verified by peer validator nodes. "
                "ESP32 relays engaged. Welcome to the Softwarica Command Room."
            )
            self.state["last_announcement"] = msg

        self.play_sound("vault_unlock")
        self.trigger_lighting_scene("CHAMPAGNE_IGNITION", "#c2b7a3")
        self.log_event("COMMAND_ROOM_IGNITION", f"P2P Block #{blk.get('index', 1)} ({blk.get('block_hash', '')[:12]}...) approved. ESP32 Relays CH1-CH4 ON.")
        if narrate:
            self.speak_narration(msg)
        self.broadcast()
        return self.get_state()

    def simulate_rogue_attack(self, command="SHUTDOWN_LIGHTS", attacker="rogue-node", narrate=True):
        """Section 3.3: Forged/unsigned override attempt -> real Ed25519 verification rejects & triggers intrusion alert."""
        ok, rej = self.p2p.submit_transaction(command, issuer=attacker, forge_invalid=True)
        with self._lock:
            self.state["p2p"] = self.p2p.get_snapshot()
            self.state["mode"] = "ACT2_BREACH"
            self.state["act"] = 2
            self.state["welcome"]["active"] = False
            self.state["phase_title"] = f"Intrusion Blocked · {rej.get('reason', 'INVALID_SIGNATURE')}"
            self.state["supply_chain"]["status"] = "BREACH"
            self.state["supply_chain"]["hops"][2]["status"] = "TAMPER_DETECTED"
            self.state["lighting"]["roomo_scene"] = "RED_STROBE_ALARM"
            self.state["lighting"]["smart_vault_rgb"] = "#ef4444"
            alert_phrase = "Unauthorized override detected. Consensus rejected. Command Room remains secure."
            self.state["last_announcement"] = alert_phrase

        self.play_sound("tamper_alarm")
        self.trigger_lighting_scene("RED_STROBE_ALARM", "#ef4444")
        self.log_event("ROGUE_REJECTED", f"Forged '{command}' from {attacker} rejected ({rej.get('reason')}). Relays held secure.")
        if narrate:
            self.speak_narration(alert_phrase)
        self.broadcast()
        return self.get_state()

    def update_iot_telemetry(self, payload: dict):
        """Accept live ESP32 sensor readings (temperature, humidity, PIR motion, gate state)."""
        with self._lock:
            sensors = self.state["iot"]["sensors"]
            for k in ("temperature_c", "humidity_pct", "pir_motion", "gate_closed"):
                if k in payload:
                    sensors[k] = payload[k]
            self.state["updated_at"] = time.time()
        self.log_event("ESP32_TELEMETRY", f"Temp={sensors['temperature_c']}C Hum={sensors['humidity_pct']}% GateClosed={sensors['gate_closed']}")
        self.broadcast()
        return self.get_state()

    def set_signatures(self, count: int, narrate: bool = False):
        """Admin backend control to directly set validator signature count (0..target)."""
        with self._lock:
            target = self.state["vault"]["target_signatures"]
            val = max(0, min(target, int(count)))
            self.state["vault"]["signatures"] = val
            self.state["vault"]["percentage"] = int((val / float(target)) * 100) if target > 0 else 100
            if val >= target:
                self.state["vault"]["status"] = "UNLOCKED"
                self.state["mode"] = "ACT1_UNLOCKED"
                self.state["phase_title"] = f"Admin Consensus Verified ({val}/{target})"
            elif val > 0:
                self.state["vault"]["status"] = "LOCKED"
                self.state["mode"] = "ACT1_VOTING"
                self.state["phase_title"] = f"Act 1 · Collecting Consensus ({val}/{target})"
            else:
                self.state["vault"]["status"] = "LOCKED"
                self.state["mode"] = "ACT1_BLACKOUT"
                self.state["phase_title"] = "Act 1 · Centralized Authority Locked"
        self._commit_p2p("ADMIN_SET_SIGNATURES", {"count": val}, issuer="SHARAD_ADMIN")
        self.log_event("ADMIN_SIGNATURES", f"Admin set consensus signatures to {val}/{target}.")
        self.broadcast()
        return self.get_state()

    def reset_to_standby(self):
        """Reset all state back to pre-show welcome standby while keeping subscribers, peers & config."""
        with self._lock:
            subs = self.subscribers
            existing_p2p = self.p2p
            self._init_state()
            self.subscribers = subs
            self.p2p = existing_p2p
            self.state["p2p"] = self.p2p.get_snapshot()
        self.trigger_lighting_scene("STANDBY_DIM", "#c2b7a3")
        self.log_event("SYSTEM_RESET", "Command Room state returned to welcome standby.")
        self.broadcast()
        return self.get_state()


# Global Singleton
engine = CommandRoomManager()

if __name__ == "__main__":
    print("==================================================")
    print(" Softwarica Command Room Engine Online")
    print(" Theme: From Centralized Control to Trustless Execution")
    print(" State:", engine.get_state()["mode"])
    print(" Voice:", engine.voice_name)
    print(" Sound FX Directory:", SOUNDS_DIR)
    print("==================================================")
