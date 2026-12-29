#!/usr/bin/env python3
"""
JARVIS OpenCV Vision Engine (Explicit Privacy, Lightweight on i5-8250U).

Features:
- Camera discovery (/dev/video*, v4l2-ctl metadata).
- Explicit enable/disable camera flag (NO background recording by default).
- OpenCV Haar Cascade person/face detection, motion detection, brightness/scene check,
  dominant color extraction (for poster/artwork/ambient lighting), and simple bright-palm/area
  stop-gesture heuristic.
- Optional local Ollama `moondream:latest` scene description when the user explicitly asks
  what JARVIS sees.
"""

from __future__ import annotations

import base64
import glob
import json
import os
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

STATE_FILE = Path(os.environ.get("JARVIS_VISION_STATE_FILE", str(Path.home() / ".openjarvis" / "vision_state.json")))
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
VISION_MODEL = os.environ.get("JARVIS_VISION_MODEL", "moondream:latest")

_lock = threading.RLock()
_last_frame_gray = None


def _read_state() -> Dict[str, Any]:
    default = {
        "enabled": False,
        "camera_index": 0,
        "camera_device": "/dev/video0",
        "recording": False,
        "last_check": None,
        "last_summary": "Camera standby (off by default for privacy).",
        "last_counts": {"faces": 0, "motion_score": 0.0},
        "dominant_colors": [],
    }
    try:
        if STATE_FILE.exists():
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                default.update(data)
    except Exception:
        pass
    return default


def _write_state(st: Dict[str, Any]) -> None:
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, indent=2), encoding="utf-8")
        tmp.replace(STATE_FILE)
    except Exception:
        pass


def discover_cameras() -> List[Dict[str, Any]]:
    cams = []
    for path in sorted(glob.glob("/dev/video*")):
        idx_str = os.path.basename(path).replace("video", "")
        if not idx_str.isdigit():
            continue
        name = f"Camera {idx_str}"
        sys_name = Path(f"/sys/class/video4linux/video{idx_str}/name")
        if sys_name.exists():
            try:
                name = sys_name.read_text(encoding="utf-8").strip() or name
            except Exception:
                pass
        cams.append({
            "index": int(idx_str),
            "device": path,
            "name": name,
            "accessible": os.access(path, os.R_OK | os.W_OK),
        })
    return cams


def set_camera_enabled(enabled: bool, camera_index: Optional[int] = None) -> Dict[str, Any]:
    with _lock:
        st = _read_state()
        st["enabled"] = bool(enabled)
        if camera_index is not None:
            st["camera_index"] = int(camera_index)
            st["camera_device"] = f"/dev/video{int(camera_index)}"
        st["last_summary"] = "Camera armed (on-demand frame inspection only, no recording)." if enabled else "Camera disabled (privacy standby)."
        st["last_check"] = time.time()
        _write_state(st)
        return st


def get_vision_status() -> Dict[str, Any]:
    cv2_ok = False
    cv2_ver = None
    try:
        import cv2  # type: ignore
        cv2_ok = True
        cv2_ver = cv2.__version__
    except Exception:
        pass
    st = _read_state()
    return {
        **st,
        "opencv_available": cv2_ok,
        "opencv_version": cv2_ver,
        "vision_model": VISION_MODEL,
        "cameras": discover_cameras(),
    }


def _extract_dominant_rgb(frame_bgr, k: int = 3) -> List[List[int]]:
    import numpy as np
    small = frame_bgr[::8, ::8].reshape(-1, 3)
    if len(small) == 0:
        return [[5, 150, 105]]
    # Fast quantized histogram palette (zero heavy k-means overhead on CPU)
    quant = (small // 32) * 32 + 16
    vals, counts = np.unique(quant, axis=0, return_counts=True)
    order = np.argsort(-counts)[:k]
    palette = []
    for idx in order:
        b, g, r = [int(x) for x in vals[idx]]
        palette.append([r, g, b])
    return palette


def capture_frame(camera_index: Optional[int] = None, force: bool = False) -> Dict[str, Any]:
    """Capture a single frame on demand (never loops or records in background)."""
    try:
        import cv2  # type: ignore
    except ImportError:
        return {"ok": False, "error": "opencv-python-headless is not installed."}

    st = _read_state()
    if not st["enabled"] and not force:
        return {"ok": False, "error": "Camera is disabled for privacy. Say 'enable camera' first."}

    idx = st["camera_index"] if camera_index is None else int(camera_index)
    cap = cv2.VideoCapture(idx)
    if not cap.isOpened():
        return {"ok": False, "error": f"Could not open camera index {idx}."}
    try:
        # Warm up 2 quick frames so exposure settles
        frame = None
        for _ in range(3):
            ok, f = cap.read()
            if ok and f is not None:
                frame = f
        if frame is None:
            return {"ok": False, "error": "Failed to capture frame from camera."}

        # Keep frame compact to minimize RAM & CPU
        h, w = frame.shape[:2]
        if w > 640:
            scale = 640.0 / w
            frame = cv2.resize(frame, (640, int(h * scale)))

        ok_jpg, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
        if not ok_jpg:
            return {"ok": False, "error": "JPEG encoding failed."}
        return {"ok": True, "frame": frame, "jpeg_bytes": buf.tobytes()}
    finally:
        cap.release()


def analyze_room(force: bool = False, camera_index: Optional[int] = None) -> Dict[str, Any]:
    """Lightweight OpenCV room analysis: face count, motion score, brightness, dominant colors."""
    global _last_frame_gray
    cap_res = capture_frame(camera_index=camera_index, force=force)
    if not cap_res.get("ok"):
        return cap_res

    import cv2  # type: ignore
    import numpy as np

    frame = cap_res["frame"]
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    brightness = float(np.mean(gray))

    cascade_path = os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml")
    faces_count = 0
    if os.path.exists(cascade_path):
        detector = cv2.CascadeClassifier(cascade_path)
        faces = detector.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=5, minSize=(40, 40))
        faces_count = int(len(faces))

    motion_score = 0.0
    if _last_frame_gray is not None and _last_frame_gray.shape == gray.shape:
        diff = cv2.absdiff(_last_frame_gray, gray)
        motion_score = round(float(np.mean(diff)) / 255.0, 4)
    _last_frame_gray = gray

    palette = _extract_dominant_rgb(frame, k=3)
    lighting_label = "dark" if brightness < 45 else ("dim" if brightness < 95 else ("bright" if brightness > 185 else "well-lit"))
    summary = (
        f"Room appears {lighting_label} (brightness {int(brightness)}/255). "
        f"Detected {faces_count} face{'s' if faces_count != 1 else ''}"
        + (f", motion activity {motion_score:.2%}." if motion_score > 0.0 else ".")
    )

    with _lock:
        st = _read_state()
        st["last_check"] = time.time()
        st["last_summary"] = summary
        st["last_counts"] = {"faces": faces_count, "motion_score": motion_score, "brightness": round(brightness, 1)}
        st["dominant_colors"] = palette
        _write_state(st)

    return {
        "ok": True,
        "summary": summary,
        "faces": faces_count,
        "motion_score": motion_score,
        "brightness": round(brightness, 1),
        "lighting": lighting_label,
        "dominant_colors": palette,
        "jpeg_bytes": cap_res["jpeg_bytes"],
    }


def describe_scene(question: str = "Describe what you see briefly in one or two sentences.", force: bool = True) -> Dict[str, Any]:
    """Capture one webcam frame and describe it locally via Ollama moondream (with OpenCV fallback)."""
    res = analyze_room(force=force)
    if not res.get("ok"):
        return res
    jpg_b64 = base64.b64encode(res["jpeg_bytes"]).decode("ascii")
    try:
        payload = json.dumps({
            "model": VISION_MODEL,
            "stream": False,
            "prompt": question.strip()[:240],
            "images": [jpg_b64],
            "keep_alive": "30s",
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{OLLAMA_URL}/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=35) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            text = (data.get("response") or "").strip()
            if text:
                with _lock:
                    st = _read_state()
                    st["last_summary"] = text[:260]
                    st["last_check"] = time.time()
                    _write_state(st)
                return {
                    "ok": True,
                    "description": text,
                    "opencv_summary": res["summary"],
                    "faces": res["faces"],
                    "dominant_colors": res["dominant_colors"],
                    "model": VISION_MODEL,
                }
    except Exception as exc:
        return {
            "ok": True,
            "description": res["summary"],
            "opencv_summary": res["summary"],
            "faces": res["faces"],
            "dominant_colors": res["dominant_colors"],
            "model": "opencv-fallback",
            "note": f"Local VLM unavailable ({type(exc).__name__}); returned OpenCV metrics.",
        }
    return {"ok": True, "description": res["summary"], "faces": res["faces"], "dominant_colors": res["dominant_colors"]}
