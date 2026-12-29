#!/usr/bin/env python3
"""
JARVIS ESP32 Node 001 USB-Serial Bridge (Software-Ready, Dry-Run Safe).

Features:
- Auto-discovers ESP32/Arduino USB serial ports (/dev/ttyUSB*, /dev/ttyACM*, /dev/serial/by-id)
  with zero hardcoded IPs or COM ports.
- NDJSON protocol @ 115200 baud with device identity, command IDs, ACKs, heartbeat,
  bounded payloads, and strict allowlisted commands.
- Supports all 9 required ambient lighting states + welcome lighting scene + media palettes
  + DHT11 / PIR / Ultrasonic sensor telemetry.
- Runs cleanly in simulated dry-run mode when ESP32 hardware is not yet attached, exposing
  the exact same API and state file so JARVIS, Night Clock, and MCP tools work seamlessly.
"""

from __future__ import annotations

import glob
import json
import logging
import os
import re
import threading
import time
import uuid
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional

logger = logging.getLogger("jarvis.esp32_bridge")

ALLOWED_STATES = {
    "idle",
    "wake",
    "listening",
    "thinking",
    "speaking",
    "executing",
    "error",
    "media",
    "conversation",
    "welcome",
    "off",
}

ALLOWED_COMMANDS = {
    "set_state",
    "set_palette",
    "set_audio_levels",
    "set_brightness",
    "set_color",
    "welcome_scene",
    "ping",
    "get_sensors",
    "get_info",
}

STATE_COLORS: Dict[str, Dict[str, Any]] = {
    "idle": {"label": "Idle / Ambient", "hex": "#0f3d2e", "rgb": [15, 61, 46], "pattern": "breathe_dim", "brightness": 22},
    "wake": {"label": "Wake Detected", "hex": "#10b981", "rgb": [16, 185, 129], "pattern": "pulse_once", "brightness": 90},
    "listening": {"label": "Listening", "hex": "#06b6d4", "rgb": [6, 182, 212], "pattern": "pulse_cyan", "brightness": 78},
    "thinking": {"label": "Thinking", "hex": "#6366f1", "rgb": [99, 102, 241], "pattern": "wave_slow", "brightness": 65},
    "speaking": {"label": "Speaking", "hex": "#059669", "rgb": [5, 150, 105], "pattern": "voice_sync", "brightness": 85},
    "executing": {"label": "Executing Task", "hex": "#f59e0b", "rgb": [245, 158, 11], "pattern": "progress_sweep", "brightness": 80},
    "error": {"label": "Attention / Error", "hex": "#ef4444", "rgb": [239, 68, 68], "pattern": "blink_warn", "brightness": 88},
    "media": {"label": "Media Reactive", "hex": "#14b8a6", "rgb": [20, 184, 166], "pattern": "palette_flow", "brightness": 72},
    "conversation": {"label": "Conversation Mode", "hex": "#34d399", "rgb": [52, 211, 153], "pattern": "aurora_steady", "brightness": 58},
    "welcome": {"label": "Welcome Showcase", "hex": "#10b981", "rgb": [16, 185, 129], "pattern": "emerald_wave", "brightness": 96},
    "off": {"label": "Lights Off", "hex": "#000000", "rgb": [0, 0, 0], "pattern": "solid", "brightness": 0},
}

DEFAULT_STATE_FILE = Path(os.environ.get("JARVIS_ESP32_STATE_FILE", str(Path.home() / ".openjarvis" / "esp32_state.json")))
BAUD_RATE = int(os.environ.get("JARVIS_ESP32_BAUD", "115200"))
MAX_PAYLOAD_BYTES = 512


def _sanitize_rgb(rgb: Any) -> List[int]:
    if not isinstance(rgb, (list, tuple)) or len(rgb) != 3:
        return [5, 150, 105]
    out = []
    for ch in rgb:
        try:
            out.append(max(0, min(255, int(ch))))
        except Exception:
            out.append(0)
    return out


def _sanitize_hex(value: str, fallback_rgb: List[int]) -> str:
    if isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value.strip()):
        return value.strip().lower()
    return "#{:02x}{:02x}{:02x}".format(*fallback_rgb)


def discover_serial_ports() -> List[Dict[str, Any]]:
    """Auto-discover candidate ESP32/Arduino serial devices without hardcoded paths."""
    found: List[Dict[str, Any]] = []
    seen = set()
    try:
        import serial.tools.list_ports  # type: ignore

        for p in serial.tools.list_ports.comports():
            dev = p.device
            if not dev or dev in seen:
                continue
            if not (dev.startswith("/dev/ttyUSB") or dev.startswith("/dev/ttyACM") or dev.upper().startswith("COM")):
                continue
            seen.add(dev)
            hwid = (p.hwid or "")
            desc = (p.description or "")
            is_esp = any(tok in f"{desc} {hwid}".upper() for tok in ("1A86", "10C4", "303A", "CH340", "CP210", "ESP32", "ESPRESSIF", "FTDI"))
            found.append({
                "port": dev,
                "description": desc,
                "hwid": hwid,
                "likely_esp32": is_esp,
                "writable": os.access(dev, os.R_OK | os.W_OK) if dev.startswith("/dev/") else True,
            })
    except Exception:
        pass

    if not found:
        for pat in ("/dev/serial/by-id/*", "/dev/ttyUSB*", "/dev/ttyACM*"):
            for dev in sorted(glob.glob(pat)):
                real = os.path.realpath(dev)
                if real in seen:
                    continue
                seen.add(real)
                found.append({
                    "port": real,
                    "description": os.path.basename(dev),
                    "hwid": "",
                    "likely_esp32": any(tok in os.path.basename(dev).upper() for tok in ("CH340", "1A86", "CP210", "10C4", "ESP32", "USB")),
                    "writable": os.access(real, os.R_OK | os.W_OK),
                })

    found.sort(key=lambda d: (0 if d.get("likely_esp32") else 1, d.get("port", "")))
    return found


class ESP32Bridge:
    """Thread-safe allowlisted NDJSON USB-serial bridge with dry-run simulation."""

    def __init__(self, state_file: Path = DEFAULT_STATE_FILE, baud: int = BAUD_RATE):
        self._lock = threading.RLock()
        self._state_file = Path(state_file)
        self._baud = baud
        self._serial = None
        self._port: Optional[str] = None
        self._stop = threading.Event()
        self._reader_thread: Optional[threading.Thread] = None
        self._pending_acks: Dict[str, Dict[str, Any]] = {}
        self._events: Deque[Dict[str, Any]] = deque(maxlen=40)
        self._last_heartbeat = 0.0
        self._device_info: Dict[str, Any] = {
            "node_id": "esp32-node-001",
            "chip": "ESP32-D0WD-V3 (awaiting USB)",
            "firmware": "pending-flash",
            "connected": False,
            "mode": "dry_run",
        }
        self._lighting: Dict[str, Any] = {
            "state": "idle",
            **STATE_COLORS["idle"],
            "palette": [[5, 150, 105], [16, 185, 129], [4, 120, 87]],
            "media_mode": "idle",
            "audio_levels": {"bass": 0.0, "mid": 0.0, "treble": 0.0},
            "updated_at": time.time(),
        }
        self._sensors: Dict[str, Any] = {
            "device_id": "esp32-node-001",
            "temperature_c": None,
            "humidity_pct": None,
            "motion_detected": None,
            "distance_cm": None,
            "simulated": True,
            "timestamp": None,
            "note": "ESP32 Node 001 not attached yet. Ready for USB serial plug-and-play.",
        }
        self._load_state_file()

    def _load_state_file(self) -> None:
        try:
            if self._state_file.exists():
                data = json.loads(self._state_file.read_text(encoding="utf-8"))
                if isinstance(data.get("lighting"), dict):
                    self._lighting.update(data["lighting"])
                if isinstance(data.get("sensors"), dict):
                    self._sensors.update(data["sensors"])
        except Exception:
            pass

    def _persist(self) -> None:
        try:
            self._state_file.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "device": self._device_info,
                "lighting": self._lighting,
                "sensors": self._sensors,
                "recent_events": list(self._events)[-15:],
                "updated_at": time.time(),
            }
            tmp = self._state_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            tmp.replace(self._state_file)
        except Exception:
            pass

    def _record_event(self, kind: str, detail: str, data: Optional[Dict[str, Any]] = None) -> None:
        self._events.append({
            "ts": time.time(),
            "kind": kind,
            "detail": detail[:160],
            "data": data or {},
        })

    def connect(self, port: Optional[str] = None) -> bool:
        """Attempt USB-serial connection; stays cleanly in dry-run mode if absent."""
        with self._lock:
            if self._serial is not None:
                return True
            ports = discover_serial_ports()
            target = port or os.environ.get("JARVIS_ESP32_PORT", "").strip()
            if not target and ports:
                target = ports[0]["port"]
            if not target:
                self._device_info["connected"] = False
                self._device_info["mode"] = "dry_run"
                self._persist()
                return False
            try:
                import serial  # type: ignore

                ser = serial.Serial(target, self._baud, timeout=0.5, write_timeout=1.0)
                self._serial = ser
                self._port = target
                self._device_info.update({
                    "connected": True,
                    "mode": "usb_serial",
                    "port": target,
                    "baud": self._baud,
                })
                self._last_heartbeat = time.time()
                self._record_event("connect", f"Connected to {target} @ {self._baud}")
                self._persist()
                if self._reader_thread is None or not self._reader_thread.is_alive():
                    self._stop.clear()
                    self._reader_thread = threading.Thread(target=self._reader_loop, daemon=True)
                    self._reader_thread.start()
                self.send_command("get_info", {})
                return True
            except Exception as exc:
                self._serial = None
                self._device_info["connected"] = False
                self._device_info["mode"] = "dry_run"
                self._device_info["last_error"] = str(exc)[:120]
                self._persist()
                return False

    def close(self) -> None:
        self._stop.set()
        with self._lock:
            if self._serial is not None:
                try:
                    self._serial.close()
                except Exception:
                    pass
                self._serial = None
            self._device_info["connected"] = False
            self._device_info["mode"] = "dry_run"
            self._persist()

    def _reader_loop(self) -> None:
        while not self._stop.is_set():
            ser = self._serial
            if ser is None:
                time.sleep(0.5)
                continue
            try:
                raw = ser.readline()
                if not raw:
                    continue
                line = raw.decode("utf-8", errors="ignore").strip()
                if not line or not line.startswith("{"):
                    continue
                if len(line.encode("utf-8")) > 2048:
                    continue
                msg = json.loads(line)
                if not isinstance(msg, dict):
                    continue
                self._handle_incoming(msg)
            except Exception as exc:
                logger.warning("ESP32 reader error: %s", exc)
                self.close()
                time.sleep(1.5)

    def _handle_incoming(self, msg: Dict[str, Any]) -> None:
        with self._lock:
            self._last_heartbeat = time.time()
            ev = msg.get("event") or msg.get("type")
            if ev == "ack" and msg.get("cmd_id"):
                self._pending_acks[str(msg["cmd_id"])] = msg
            elif ev == "info":
                self._device_info.update({
                    "node_id": str(msg.get("node_id", "esp32-node-001"))[:40],
                    "chip": str(msg.get("chip", "ESP32"))[:40],
                    "firmware": str(msg.get("firmware", "1.0"))[:24],
                    "connected": True,
                    "mode": "usb_serial",
                })
                self._record_event("device_info", f"Node {self._device_info['node_id']} online")
            elif ev == "sensors":
                temp = msg.get("temperature_c")
                hum = msg.get("humidity_pct")
                dist = msg.get("distance_cm")
                self._sensors = {
                    "device_id": str(msg.get("node_id", "esp32-node-001"))[:40],
                    "temperature_c": float(temp) if isinstance(temp, (int, float)) and -20 <= temp <= 80 else None,
                    "humidity_pct": float(hum) if isinstance(hum, (int, float)) and 0 <= hum <= 100 else None,
                    "motion_detected": bool(msg["motion"]) if isinstance(msg.get("motion"), bool) else None,
                    "distance_cm": float(dist) if isinstance(dist, (int, float)) and 0 <= dist <= 500 else None,
                    "simulated": False,
                    "timestamp": time.time(),
                    "note": "Live USB serial telemetry",
                }
            elif ev == "heartbeat":
                pass
            self._persist()

    def send_command(self, cmd: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Send an allowlisted, bounded NDJSON command to ESP32 (or apply in dry-run mode)."""
        if cmd not in ALLOWED_COMMANDS:
            return {"ok": False, "error": f"Command '{cmd}' is not allowlisted."}
        params = params if isinstance(params, dict) else {}
        cmd_id = uuid.uuid4().hex[:10]
        frame = {"event": "command", "cmd_id": cmd_id, "cmd": cmd, "params": params, "ts": int(time.time())}
        raw = json.dumps(frame, separators=(",", ":")).encode("utf-8") + b"\n"
        if len(raw) > MAX_PAYLOAD_BYTES:
            return {"ok": False, "error": "Payload exceeds maximum bounded size."}

        with self._lock:
            if self._serial is not None:
                try:
                    self._serial.write(raw)
                    self._serial.flush()
                    self._record_event("tx", f"{cmd}", {"cmd_id": cmd_id, "mode": "usb_serial"})
                    return {"ok": True, "mode": "usb_serial", "cmd_id": cmd_id, "cmd": cmd}
                except Exception as exc:
                    self.close()
                    self._record_event("tx_fallback", f"{cmd} ({exc})")
            self._record_event("tx_dry_run", f"{cmd}", {"cmd_id": cmd_id, "params": params})
            self._persist()
            return {"ok": True, "mode": "dry_run", "cmd_id": cmd_id, "cmd": cmd, "note": "Hardware queued in software-ready dry-run mode."}

    def set_assistant_state(self, state: str, reason: str = "") -> Dict[str, Any]:
        """Publish an official JARVIS voice/assistant state transition."""
        norm = (state or "idle").strip().lower()
        if norm not in ALLOWED_STATES:
            norm = "idle"
        preset = STATE_COLORS[norm]
        with self._lock:
            self._lighting.update({
                "state": norm,
                "label": preset["label"],
                "hex": preset["hex"],
                "rgb": list(preset["rgb"]),
                "pattern": preset["pattern"],
                "brightness": preset["brightness"],
                "reason": reason[:120],
                "updated_at": time.time(),
            })
            self._record_event("assistant_state", f"{norm}" + (f": {reason[:60]}" if reason else ""))
            self._persist()
        res = self.send_command("set_state", {"state": norm, "rgb": preset["rgb"], "pattern": preset["pattern"], "brightness": preset["brightness"]})
        return {"ok": True, "state": norm, "lighting": dict(self._lighting), "dispatch": res}

    def set_color(self, hex_or_name: str, brightness: Optional[int] = None) -> Dict[str, Any]:
        named = {
            "emerald": [5, 150, 105],
            "green": [16, 185, 129],
            "cyan": [6, 182, 212],
            "blue": [59, 130, 246],
            "purple": [139, 92, 246],
            "amber": [245, 158, 11],
            "warm": [251, 191, 36],
            "white": [240, 253, 244],
            "red": [239, 68, 68],
            "off": [0, 0, 0],
        }
        key = (hex_or_name or "").strip().lower()
        if key in named:
            rgb = named[key]
        elif re.fullmatch(r"#[0-9a-f]{6}", key):
            rgb = [int(key[1:3], 16), int(key[3:5], 16), int(key[5:7], 16)]
        else:
            rgb = named["emerald"]
        b = max(0, min(100, int(brightness))) if brightness is not None else (0 if key == "off" else 78)
        hx = _sanitize_hex(key, rgb)
        state_name = "off" if b == 0 or key == "off" else "media"
        with self._lock:
            self._lighting.update({
                "state": state_name,
                "label": f"Custom ({key or hx})",
                "hex": hx,
                "rgb": rgb,
                "pattern": "solid",
                "brightness": b,
                "updated_at": time.time(),
            })
            self._persist()
        res = self.send_command("set_color", {"rgb": rgb, "hex": hx, "brightness": b})
        return {"ok": True, "lighting": dict(self._lighting), "dispatch": res}

    def set_media_palette(self, colors_rgb: List[List[int]], source: str = "artwork", label: str = "") -> Dict[str, Any]:
        clean = [_sanitize_rgb(c) for c in (colors_rgb or [])[:4]] or [[5, 150, 105], [16, 185, 129]]
        primary = clean[0]
        hx = _sanitize_hex("", primary)
        with self._lock:
            self._lighting.update({
                "state": "media",
                "label": f"Media Palette ({label[:28] or source})",
                "hex": hx,
                "rgb": primary,
                "palette": clean,
                "media_mode": "artwork_palette" if "art" in source else source,
                "pattern": "palette_flow",
                "brightness": 76,
                "updated_at": time.time(),
            })
            self._record_event("media_palette", f"{source}: {hx}")
            self._persist()
        return self.send_command("set_palette", {"palette": clean, "source": source[:32]})

    def set_audio_levels(self, bass: float, mid: float, treble: float) -> Dict[str, Any]:
        levels = {
            "bass": round(max(0.0, min(1.0, float(bass))), 3),
            "mid": round(max(0.0, min(1.0, float(mid))), 3),
            "treble": round(max(0.0, min(1.0, float(treble))), 3),
        }
        with self._lock:
            self._lighting["audio_levels"] = levels
            self._lighting["media_mode"] = "realtime_audio_fft"
            self._lighting["updated_at"] = time.time()
            self._persist()
        return self.send_command("set_audio_levels", levels)

    def trigger_welcome_scene(self, note: str = "Welcome everyone to the Command Room") -> Dict[str, Any]:
        """Software-ready welcome lighting sequence for IoT showcase (works with or without ESP32)."""
        res = self.set_assistant_state("welcome", reason=note)
        self.send_command("welcome_scene", {"duration_ms": 5000, "primary": "#10b981", "accent": "#06b6d4"})
        return {
            "ok": True,
            "scene": "welcome_emerald_wave",
            "mode": res["dispatch"]["mode"],
            "lighting": res["lighting"],
            "message": "Welcome ambient lighting scene triggered.",
        }

    def get_status(self) -> Dict[str, Any]:
        ports = discover_serial_ports()
        with self._lock:
            return {
                "device": dict(self._device_info),
                "lighting": dict(self._lighting),
                "sensors": dict(self._sensors),
                "detected_ports": ports,
                "last_heartbeat": self._last_heartbeat,
                "recent_events": list(self._events)[-12:],
                "available_states": sorted(ALLOWED_STATES),
            }


bridge = ESP32Bridge()


def main() -> None:
    """Optional standalone daemon loop that keeps ESP32 connected when plugged in."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logger.info("JARVIS ESP32 Bridge starting (auto-discover, dry-run safe)...")
    while True:
        if not bridge._device_info.get("connected"):
            bridge.connect()
        else:
            bridge.send_command("ping", {})
        time.sleep(5.0)


if __name__ == "__main__":
    main()
