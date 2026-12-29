#!/usr/bin/env python3
"""
JARVIS Media-Reactive Ambient Lighting Engine.

Two distinct, honestly labeled levels:
- Level 1 (`artwork_palette`): Extracts dominant RGB colors from album/video artwork via Pillow.
- Level 2 (`realtime_audio_fft`): Computes bass, mid, and treble energy bands using NumPy FFT
  from PipeWire/PulseAudio monitor audio or live PCM chunks.
"""

from __future__ import annotations

import io
import os
import subprocess
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np


def extract_palette_from_image(image_source: str | bytes, count: int = 3) -> List[List[int]]:
    """Level 1: Extract dominant vibrant RGB colors from local file, URL, or raw bytes."""
    try:
        from PIL import Image  # type: ignore
    except ImportError:
        return [[5, 150, 105], [16, 185, 129], [4, 120, 87]]

    raw: Optional[bytes] = None
    if isinstance(image_source, (bytes, bytearray)):
        raw = bytes(image_source)
    elif isinstance(image_source, str):
        src = image_source.strip()
        if src.startswith(("http://", "https://")):
            req = urllib.request.Request(src, headers={"User-Agent": "JARVIS-MediaLighting/1.0"})
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                raw = resp.read(2 * 1024 * 1024)
        elif Path(src).exists():
            raw = Path(src).read_bytes()
    if not raw:
        return [[5, 150, 105], [16, 185, 129], [4, 120, 87]]

    img = Image.open(io.BytesIO(raw)).convert("RGB").resize((96, 96))
    quantized = img.quantize(colors=max(6, count * 2), method=Image.Quantize.MEDIANCUT)
    pal_raw = quantized.getpalette() or []
    color_counts = sorted(quantized.getcolors() or [], reverse=True)

    picked: List[List[int]] = []
    for _, idx in color_counts:
        base = idx * 3
        if base + 2 >= len(pal_raw):
            continue
        r, g, b = int(pal_raw[base]), int(pal_raw[base + 1]), int(pal_raw[base + 2])
        # Skip near-black / near-white washes for ambient strips
        lum = 0.299 * r + 0.587 * g + 0.114 * b
        if lum < 22 or lum > 240:
            continue
        picked.append([r, g, b])
        if len(picked) >= count:
            break
    return picked or [[5, 150, 105], [16, 185, 129], [4, 120, 87]]


def compute_audio_bands(pcm_int16: np.ndarray, sample_rate: int = 16000) -> Dict[str, float]:
    """Level 2: Compute normalized bass (20-250Hz), mid (250-2kHz), treble (2k-8kHz) FFT levels."""
    if pcm_int16 is None or len(pcm_int16) < 256:
        return {"bass": 0.0, "mid": 0.0, "treble": 0.0}
    x = pcm_int16.astype(np.float32) / 32768.0
    x = x - np.mean(x)
    win = np.hanning(len(x))
    spec = np.abs(np.fft.rfft(x * win))
    freqs = np.fft.rfftfreq(len(x), d=1.0 / sample_rate)

    def _band(lo: float, hi: float) -> float:
        mask = (freqs >= lo) & (freqs < hi)
        if not np.any(mask):
            return 0.0
        val = float(np.sqrt(np.mean(spec[mask] ** 2)))
        return round(max(0.0, min(1.0, val / 12.0)), 3)

    return {
        "bass": _band(20.0, 250.0),
        "mid": _band(250.0, 2000.0),
        "treble": _band(2000.0, 8000.0),
    }


def apply_current_media_lighting() -> Dict[str, Any]:
    """Inspect active playerctl metadata artwork and push Level 1 artwork palette to ESP32 bridge."""
    import esp32_bridge as eb

    art_url = ""
    title = ""
    try:
        r = subprocess.run(
            ["playerctl", "metadata", "--format", "{{mpris:artUrl}}|{{title}}"],
            capture_output=True,
            text=True,
            timeout=2.0,
        )
        if r.returncode == 0 and r.stdout.strip():
            parts = r.stdout.strip().split("|", 1)
            art_url = parts[0].strip()
            title = parts[1].strip() if len(parts) > 1 else ""
    except Exception:
        pass

    if art_url.startswith("file://"):
        art_url = art_url[7:]

    if art_url:
        palette = extract_palette_from_image(art_url, count=3)
        res = eb.bridge.set_media_palette(palette, source="artwork_palette", label=title or "Now Playing")
        return {"ok": True, "level": "artwork_palette", "title": title, "palette": palette, "dispatch": res}

    # No artwork available -> calm emerald-teal media preset
    palette = [[5, 150, 105], [6, 182, 212], [16, 185, 129]]
    res = eb.bridge.set_media_palette(palette, source="media_default", label=title or "Media")
    return {"ok": True, "level": "media_default", "title": title, "palette": palette, "dispatch": res}
