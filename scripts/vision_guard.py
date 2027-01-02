#!/usr/bin/env python3
"""
JARVIS Vision Guard — Phone Camera + OpenCV 5.1 Security & Scene Intelligence.

Designed specifically for Debian 13 + OpenCV 5.1.0 (headless) + Ollama moondream:latest:
- Camera sources: Phone IP Webcam / DroidCam HTTP snapshot URL (e.g. http://192.168.x.x:8080/shot.jpg)
  OR local laptop webcam (/dev/video0 via "laptop").
- True ON/OFF shutdown: when disabled (default), the worker stops immediately (0% CPU, zero alerts).
- Fast local detection: OpenCV MOG2 background subtraction + contour bounding boxes for movement.
- Owner check ("my face / appearance"): saves a local HSV histogram signature (0600, never leaves PC)
  and compares via cv2.compareHist on motion events.
- Person & object detection: on significant motion (or manual Analyze Now), sends ONE compact JPEG
  (<=640px) to local Ollama moondream:latest for person/object/scene identification.
- Spoken alerts: non-blocking Edge-TTS (en-US-BrianNeural) + PipeWire pw-play with cooldown gating.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2  # type: ignore
import numpy as np

log = logging.getLogger("jarvis.vision_guard")

CONFIG_DIR = Path(os.environ.get("OPENJARVIS_HOME", str(Path.home() / ".openjarvis")))
STATE_FILE = CONFIG_DIR / "vision_guard_config.json"
OWNER_FILE = CONFIG_DIR / "vision_guard_owner.json"
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
VISION_MODEL = os.environ.get("JARVIS_VISION_MODEL", "moondream:latest")
TTS_VOICE = "en-US-BrianNeural"

SENSITIVITY_THRESHOLDS = {
    "low": 4.5,     # % of frame area moving
    "medium": 2.0,
    "high": 0.8,
}


def _speak_async(text: str) -> None:
    """Speak alert non-blockingly using in-process edge_tts + PipeWire pw-play."""
    clean = (text or "").strip()
    if not clean:
        return

    def _run():
        tmp_path = ""
        try:
            import edge_tts  # type: ignore

            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tf:
                tmp_path = tf.name

            async def _synth():
                comm = edge_tts.Communicate(clean, TTS_VOICE)
                await comm.save(tmp_path)

            asyncio.run(_synth())
            env = os.environ.copy()
            env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}" if hasattr(os, "getuid") else "/run/user/1000")
            subprocess.run(["pw-play", tmp_path], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
        except Exception as exc:
            log.warning("Vision alert TTS error: %s", exc)
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass

    threading.Thread(target=_run, daemon=True).start()


def _hsv_signature(frame_bgr: np.ndarray) -> List[float]:
    """Compute a normalized center-crop HSV color/appearance histogram for local owner matching."""
    h, w = frame_bgr.shape[:2]
    y1, y2 = int(h * 0.12), int(h * 0.88)
    x1, x2 = int(w * 0.22), int(w * 0.78)
    crop = frame_bgr[y1:y2, x1:x2]
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [24, 16], [0, 180, 0, 256])
    cv2.normalize(hist, hist, 0, 1, cv2.NORM_MINMAX)
    return [round(float(x), 5) for x in hist.flatten()]


def _compare_signatures(sig_a: List[float], sig_b: List[float]) -> float:
    a = np.array(sig_a, dtype=np.float32)
    b = np.array(sig_b, dtype=np.float32)
    if a.shape != b.shape or len(a) == 0:
        return 0.0
    score = float(cv2.compareHist(a, b, cv2.HISTCMP_CORREL))
    return max(0.0, min(1.0, score))



def _load_env_key(name: str) -> str:
    val = os.environ.get(name, "").strip()
    if val:
        return val
    env_p = Path.home() / ".config" / "openjarvis" / "server.env"
    if env_p.exists():
        try:
            for ln in env_p.read_text(encoding="utf-8").splitlines():
                s = ln.strip()
                if s and not s.startswith("#") and "=" in s:
                    k, v = s.split("=", 1)
                    if k.strip() == name:
                        return v.strip().strip('"').strip("'")
        except Exception:
            pass
    return ""


def _query_gemini_vision(jpeg_bytes: bytes, question: str) -> str:
    """Fast cloud vision Q&A via Gemini Flash (count people, list objects, closest item)."""
    api_key = _load_env_key("GEMINI_API_KEY") or _load_env_key("GOOGLE_API_KEY")
    if not api_key:
        raise ValueError("Missing GEMINI_API_KEY")
    b64 = base64.b64encode(jpeg_bytes).decode("ascii")
    prompt = (
        "You are JARVIS looking through a live camera. Answer the user's question directly and concisely "
        "(1 to 2 short spoken sentences, no markdown). Always give exact counts if asked about people or objects, "
        "and judge which object or person appears closest based on size and foreground position. "
        f"Question: {question.strip()[:260]}"
    )
    payload = json.dumps({
        "contents": [{
            "parts": [
                {"text": prompt},
                {"inline_data": {"mime_type": "image/jpeg", "data": b64}},
            ]
        }],
        "generationConfig": {"maxOutputTokens": 120, "temperature": 0.2},
    }).encode("utf-8")
    for model in ("gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-2.5-flash", "gemini-2.0-flash"):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                text = (
                    data.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                    .strip()
                )
                if text:
                    return text
        except Exception as exc:
            log.debug("Gemini vision %s failed: %s", model, type(exc).__name__)
    raise RuntimeError("No Gemini vision model responded")

def _query_moondream(jpeg_bytes: bytes, prompt: str) -> str:
    """Single-frame local VLM check via Ollama moondream:latest (no cloud upload)."""
    b64 = base64.b64encode(jpeg_bytes).decode("ascii")
    payload = json.dumps({
        "model": VISION_MODEL,
        "stream": False,
        "prompt": prompt,
        "images": [b64],
        "keep_alive": "45s",
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{OLLAMA_URL}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        return (data.get("response") or "").strip()


class VisionGuard:
    """Thread-safe on/off OpenCV phone camera watcher with spoken alerts."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._worker: Optional[threading.Thread] = None
        self._mog2 = None
        self._latest_jpeg: Optional[bytes] = None
        self._owner_sig: Optional[List[float]] = None

        self._config: Dict[str, Any] = {
            "enabled": False,
            "source_type": "phone_url",  # "phone_url" or "laptop"
            "source_url": "http://100.104.106.101:8080/shot.jpg",
            "speak_alerts": True,
            "sensitivity": "medium",     # low | medium | high
            "cooldown_sec": 20,
            "owner_match_threshold": 0.58,
            "use_vlm": True,
            "poll_sec": 1.1,
        }
        self._status: Dict[str, Any] = {
            "mode": "off",               # off | watching | alert | error
            "motion_pct": 0.0,
            "regions": 0,
            "owner_match": None,
            "last_summary": "Vision Guard is off (standby).",
            "last_vlm": "",
            "last_alert_at": 0.0,
            "last_frame_at": 0.0,
            "alerts_count": 0,
            "last_error": "",
        }
        self._load_persisted()

    def _load_persisted(self) -> None:
        try:
            if STATE_FILE.exists():
                saved = json.loads(STATE_FILE.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    self._config.update({k: saved[k] for k in self._config if k in saved})
                    # Always boot safely OFF until user toggles ON from /remote or voice
                    self._config["enabled"] = False
        except Exception:
            pass
        try:
            if OWNER_FILE.exists():
                od = json.loads(OWNER_FILE.read_text(encoding="utf-8"))
                if isinstance(od.get("signature"), list):
                    self._owner_sig = od["signature"]
        except Exception:
            pass

    def _save_config(self) -> None:
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            STATE_FILE.write_text(json.dumps(self._config, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _grab_frame(self) -> Tuple[Optional[np.ndarray], str]:
        src_type = self._config.get("source_type", "phone_url")
        src_url = (self._config.get("source_url") or "").strip()

        frame = None
        if src_type == "phone_url":
            if not src_url:
                return None, "Set your Phone IP Webcam URL (e.g. http://PHONE_IP:8080/shot.jpg)."
            if not src_url.startswith(("http://", "https://")):
                return None, "Phone URL must start with http:// or https://."
            try:
                req = urllib.request.Request(src_url, headers={"User-Agent": "JARVIS-VisionGuard/1.0"})
                with urllib.request.urlopen(req, timeout=4.0) as resp:
                    raw = resp.read(5 * 1024 * 1024)
                arr = np.frombuffer(raw, dtype=np.uint8)
                frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                if frame is None:
                    return None, "URL did not return a valid JPEG image. Use /shot.jpg from IP Webcam."
            except Exception as exc:
                return None, f"Phone camera unreachable ({type(exc).__name__})."
        else:
            cap = cv2.VideoCapture(0)
            if not cap.isOpened():
                return None, "Could not open laptop camera (/dev/video0)."
            try:
                for _ in range(3):
                    ok, f = cap.read()
                    if ok and f is not None:
                        frame = f
            finally:
                cap.release()
            if frame is None:
                return None, "Failed to read frame from /dev/video0."

        h, w = frame.shape[:2]
        if w > 640:
            frame = cv2.resize(frame, (640, int(h * (640.0 / w))))
        return frame, ""

    def _analyze_frame(self, frame: np.ndarray, force_vlm: bool = False) -> Dict[str, Any]:
        if self._mog2 is None:
            self._mog2 = cv2.createBackgroundSubtractorMOG2(history=120, varThreshold=36, detectShadows=True)

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        fg = self._mog2.apply(gray)
        _, thresh = cv2.threshold(fg, 200, 255, cv2.THRESH_BINARY)
        kernel = np.ones((5, 5), np.uint8)
        thresh = cv2.dilate(thresh, kernel, iterations=2)

        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        h, w = frame.shape[:2]
        total_area = float(h * w)
        moving_area = 0.0
        boxes: List[Tuple[int, int, int, int]] = []
        for c in contours:
            area = cv2.contourArea(c)
            if area < 900:
                continue
            moving_area += area
            boxes.append(cv2.boundingRect(c))

        motion_pct = round(min(100.0, (moving_area / max(1.0, total_area)) * 100.0), 2)
        sens = self._config.get("sensitivity", "medium")
        trig_pct = SENSITIVITY_THRESHOLDS.get(sens, 2.0)
        has_motion = motion_pct >= trig_pct and len(boxes) > 0

        owner_score: Optional[float] = None
        is_owner = False
        if self._owner_sig is not None:
            cur_sig = _hsv_signature(frame)
            owner_score = round(_compare_signatures(cur_sig, self._owner_sig), 3)
            is_owner = owner_score >= float(self._config.get("owner_match_threshold", 0.58))

        # Annotate snapshot cleanly in emerald (idle/owner) or amber/red (unwanted movement)
        vis = frame.copy()
        box_color = (16, 185, 129) if is_owner else (40, 140, 255)
        for (x, y, bw, bh) in boxes[:8]:
            cv2.rectangle(vis, (x, y), (x + bw, y + bh), box_color, 2)

        label = f"JARVIS VISION  |  MOTION {motion_pct:.1f}%"
        if owner_score is not None:
            label += f"  |  OWNER {owner_score:.2f}"
        cv2.rectangle(vis, (0, 0), (w, 28), (12, 24, 20), -1)
        cv2.putText(vis, label, (10, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (180, 245, 215), 1, cv2.LINE_AA)

        ok_jpg, buf = cv2.imencode(".jpg", vis, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        jpeg_bytes = buf.tobytes() if ok_jpg else b""
        with self._lock:
            self._latest_jpeg = jpeg_bytes
            self._status["motion_pct"] = motion_pct
            self._status["regions"] = len(boxes)
            self._status["owner_match"] = owner_score
            self._status["last_frame_at"] = time.time()
            self._status["last_error"] = ""

        now = time.time()
        cooldown = max(8, int(self._config.get("cooldown_sec", 20)))
        can_alert = (now - float(self._status.get("last_alert_at", 0.0))) >= cooldown
        vlm_text = ""

        if (has_motion and can_alert) or force_vlm:
            if self._config.get("use_vlm", True) and jpeg_bytes:
                try:
                    raw_vlm = _query_moondream(
                        jpeg_bytes,
                        "In one short sentence, list any person, face, or notable objects visible in this image.",
                    )
                    vlm_text = raw_vlm.replace("\n", " ").strip()[:200]
                except Exception as exc:
                    log.debug("Moondream skipped: %s", exc)

        if has_motion:
            if is_owner and not force_vlm:
                summary = f"Owner recognized (match {owner_score:.2f}). Motion {motion_pct:.1f}%."
                with self._lock:
                    self._status["mode"] = "watching"
                    self._status["last_summary"] = summary
                    if vlm_text:
                        self._status["last_vlm"] = vlm_text
            else:
                summary = f"Unwanted movement detected ({motion_pct:.1f}%, {len(boxes)} region{'s' if len(boxes) != 1 else ''})."
                if vlm_text:
                    summary += f" Sees: {vlm_text}"
                with self._lock:
                    self._status["mode"] = "alert"
                    self._status["last_summary"] = summary
                    if vlm_text:
                        self._status["last_vlm"] = vlm_text
                    if can_alert:
                        self._status["last_alert_at"] = now
                        self._status["alerts_count"] = int(self._status.get("alerts_count", 0)) + 1
                if can_alert and self._config.get("speak_alerts", True):
                    spoken = "Alert. Unwanted movement detected."
                    if vlm_text:
                        spoken += f" I see {vlm_text}"
                    elif self._owner_sig is not None and not is_owner:
                        spoken = "Alert. Unrecognized movement detected in front of the camera."
                    _speak_async(spoken)
        elif force_vlm:
            summary = vlm_text or f"Scene calm (motion {motion_pct:.1f}%)."
            with self._lock:
                self._status["last_summary"] = summary
                if vlm_text:
                    self._status["last_vlm"] = vlm_text
        else:
            with self._lock:
                if self._config.get("enabled"):
                    self._status["mode"] = "watching"
                if not self._status.get("last_vlm"):
                    self._status["last_summary"] = f"Watching — calm (motion {motion_pct:.1f}%)."

        return {"ok": True, "motion_pct": motion_pct, "regions": len(boxes), "owner_match": owner_score, "summary": self._status["last_summary"], "vlm": vlm_text}

    def _run_loop(self) -> None:
        log.info("Vision Guard background loop started.")
        # Warmup frame count so MOG2 learns baseline before alerting
        warmup = 3
        while not self._stop_event.is_set():
            frame, err = self._grab_frame()
            if frame is None:
                with self._lock:
                    self._status["mode"] = "error"
                    self._status["last_error"] = err
                    self._status["last_summary"] = err
                self._stop_event.wait(2.5)
                continue
            if warmup > 0:
                if self._mog2 is None:
                    self._mog2 = cv2.createBackgroundSubtractorMOG2(history=120, varThreshold=36, detectShadows=True)
                self._mog2.apply(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
                warmup -= 1
                self._stop_event.wait(0.4)
                continue
            try:
                self._analyze_frame(frame, force_vlm=False)
            except Exception as exc:
                with self._lock:
                    self._status["mode"] = "error"
                    self._status["last_error"] = str(exc)[:140]
            self._stop_event.wait(max(0.5, float(self._config.get("poll_sec", 1.1))))
        log.info("Vision Guard stopped cleanly.")

    def configure(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            for k in ("source_type", "source_url", "speak_alerts", "sensitivity", "cooldown_sec", "use_vlm", "poll_sec"):
                if k in updates and updates[k] is not None:
                    self._config[k] = updates[k]
            if self._config.get("sensitivity") not in SENSITIVITY_THRESHOLDS:
                self._config["sensitivity"] = "medium"
            if self._config.get("source_type") not in ("phone_url", "laptop"):
                self._config["source_type"] = "phone_url"
            self._config["cooldown_sec"] = max(8, min(180, int(self._config.get("cooldown_sec", 20))))

            if "enabled" in updates:
                want = bool(updates["enabled"])
                self._config["enabled"] = want
                if want:
                    self._mog2 = None
                    self._stop_event.clear()
                    if self._worker is None or not self._worker.is_alive():
                        self._worker = threading.Thread(target=self._run_loop, daemon=True)
                        self._worker.start()
                    self._status["mode"] = "watching"
                    self._status["last_summary"] = "Starting Vision Guard..."
                else:
                    self._stop_event.set()
                    self._status["mode"] = "off"
                    self._status["motion_pct"] = 0.0
                    self._status["regions"] = 0
                    self._status["last_error"] = ""
                    self._status["last_summary"] = "Vision Guard is off (shutdown)."
            self._save_config()
            return self.get_state()

    def enroll_owner(self) -> Dict[str, Any]:
        frame, err = self._grab_frame()
        if frame is None:
            return {"ok": False, "error": err}
        sig = _hsv_signature(frame)
        with self._lock:
            self._owner_sig = sig
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            OWNER_FILE.write_text(json.dumps({"signature": sig, "enrolled_at": time.time()}), encoding="utf-8")
            try:
                os.chmod(OWNER_FILE, 0o600)
            except Exception:
                pass
            self._status["last_summary"] = "Owner reference enrolled locally."
        return {"ok": True, "message": "Owner appearance enrolled locally.", "state": self.get_state()}

    def clear_owner(self) -> Dict[str, Any]:
        with self._lock:
            self._owner_sig = None
            OWNER_FILE.unlink(missing_ok=True)
            self._status["owner_match"] = None
            self._status["last_summary"] = "Owner reference cleared."
        return {"ok": True, "message": "Owner reference cleared.", "state": self.get_state()}

    def ask_live_eyes(self, question: str, speak: bool = False) -> Dict[str, Any]:
        """Answer any real-time visual question using the live phone camera (or laptop webcam fallback)."""
        q = (question or "How many people do you see, what objects are visible, and what is closest?").strip()
        used_source = self._config.get("source_type", "phone_url")
        frame, err = self._grab_frame()
        if frame is None and used_source == "phone_url":
            # Seamless fallback to laptop webcam so live Q&A keeps working if phone stream is offline
            cap = cv2.VideoCapture(0)
            if cap.isOpened():
                try:
                    for _ in range(3):
                        ok, f = cap.read()
                        if ok and f is not None:
                            frame = f
                    if frame is not None:
                        h, w = frame.shape[:2]
                        if w > 640:
                            frame = cv2.resize(frame, (640, int(h * (640.0 / w))))
                        used_source = "laptop_fallback"
                finally:
                    cap.release()
        if frame is None:
            return {"ok": False, "error": err or "No camera available."}

        ok_jpg, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
        if not ok_jpg:
            return {"ok": False, "error": "JPEG encoding failed."}
        jpeg_bytes = buf.tobytes()

        with self._lock:
            self._latest_jpeg = jpeg_bytes
            self._status["last_frame_at"] = time.time()

        answer = ""
        engine = ""
        try:
            answer = _query_gemini_vision(jpeg_bytes, q)
            if answer:
                engine = "gemini-vision"
        except Exception:
            answer = ""
        if not answer:
            try:
                answer = _query_moondream(
                    jpeg_bytes,
                    f"Answer briefly in 1-2 sentences. {q}",
                )
                if answer:
                    engine = VISION_MODEL
            except Exception as exc:
                return {"ok": False, "error": f"Vision models unavailable ({type(exc).__name__})."}
        if not answer:
            return {"ok": False, "error": "Vision models returned an empty description. Try again or check lighting."}

        answer = answer.replace("*", "").replace("\n", " ").strip()
        with self._lock:
            self._status["last_vlm"] = answer[:260]
            self._status["last_summary"] = answer[:260]
        if speak and answer:
            _speak_async(answer)
        return {
            "ok": True,
            "question": q,
            "answer": answer,
            "engine": engine,
            "source": used_source,
            "state": self.get_state(),
        }

    def check_now(self) -> Dict[str, Any]:
        frame, err = self._grab_frame()
        if frame is None:
            return {"ok": False, "error": err}
        res = self._analyze_frame(frame, force_vlm=True)
        res["state"] = self.get_state()
        return res

    def test_alert(self) -> Dict[str, Any]:
        _speak_async("Vision Guard test alert. JARVIS camera monitoring is working.")
        return {"ok": True, "message": "Spoken test alert triggered."}

    def get_snapshot_jpeg(self) -> Optional[bytes]:
        with self._lock:
            return self._latest_jpeg

    def get_state(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "config": dict(self._config),
                "status": dict(self._status),
                "owner_enrolled": self._owner_sig is not None,
                "has_snapshot": self._latest_jpeg is not None,
                "opencv_version": cv2.__version__,
                "vlm_model": VISION_MODEL,
            }


guard = VisionGuard()
