import os
import sys
import time
import numpy as np
import sounddevice as sd
from openwakeword.model import Model

SCRIPTS_DIR = "/srv/company-storage/openjarvis/src/scripts"
sys.path.insert(0, SCRIPTS_DIR)
import hardware_control

MODEL_JARVIS = "/srv/company-storage/openjarvis/src/.venv/lib/python3.13/site-packages/openwakeword/resources/models/hey_jarvis_v0.1.onnx"
wake = Model(wakeword_model_paths=[MODEL_JARVIS])

def resolve_audio_device():
    for candidate in [12, 10, 0]:
        try:
            info = sd.query_devices(candidate)
            if info.get("max_input_channels", 0) > 0:
                return candidate
        except Exception:
            pass
    return None

mic_dev = resolve_audio_device()
print(f"Using mic device: {mic_dev} ({sd.query_devices(mic_dev)['name']})")

CHUNK = 1280
RATE = 16000

print("Sampling 4 seconds of microphone audio...")
with sd.InputStream(device=mic_dev, samplerate=RATE, channels=1, dtype="int16", blocksize=CHUNK) as stream:
    t0 = time.time()
    rms_vals = []
    max_score = 0.0
    while time.time() - t0 < 4.0:
        data, _ = stream.read(CHUNK)
        audio = np.frombuffer(data, dtype=np.int16)
        scores = wake.predict(audio)
        score = float(scores.get("hey_jarvis_v0.1", 0.0))
        rms = float(np.sqrt(np.mean(audio.astype(np.float64) ** 2)))
        rms_vals.append(rms)
        if score > max_score:
            max_score = score

avg_rms = sum(rms_vals) / len(rms_vals) if rms_vals else 0
print(f"Average ambient RMS: {avg_rms:.1f} (min: {min(rms_vals):.1f}, max: {max(rms_vals):.1f})")
print(f"Max Jarvis score during ambient: {max_score:.4f}")
