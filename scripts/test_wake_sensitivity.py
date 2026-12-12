import os
import sys
import time
import numpy as np
import sounddevice as sd
from openwakeword.model import Model

MODEL_JARVIS = "/srv/company-storage/openjarvis/src/.venv/lib/python3.13/site-packages/openwakeword/resources/models/hey_jarvis_v0.1.onnx"
wake = Model(wakeword_model_paths=[MODEL_JARVIS])

dev = 12
RATE = 16000
CHUNK = 1280

print("Testing openWakeWord on mic device 12 for 10 seconds...")
print("Please say 'Hey Jarvis' or speak into the room...")

with sd.InputStream(device=dev, samplerate=RATE, channels=1, dtype="int16", blocksize=CHUNK) as stream:
    t0 = time.time()
    max_score = 0.0
    while time.time() - t0 < 10:
        data, _ = stream.read(CHUNK)
        audio = np.frombuffer(data, dtype=np.int16)
        scores = wake.predict(audio)
        score = float(scores.get("hey_jarvis_v0.1", 0.0))
        rms = float(np.sqrt(np.mean(audio.astype(np.float64) ** 2)))
        if score > max_score:
            max_score = score
        if score > 0.15 or rms > 600:
            print(f"Time: {time.time()-t0:.1f}s | Score: {score:.4f} | RMS: {rms:.1f}")
    print(f"Max score achieved in 10s: {max_score:.4f}")
