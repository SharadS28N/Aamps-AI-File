import time
import numpy as np
import sounddevice as sd
from openwakeword.model import Model

MODEL_JARVIS = "/srv/company-storage/openjarvis/src/.venv/lib/python3.13/site-packages/openwakeword/resources/models/hey_jarvis_v0.1.onnx"
wake = Model(wakeword_model_paths=[MODEL_JARVIS])

dev = 12
CHUNK = 1280
RATE = 16000

print("Please say 'Hey Jarvis' in 3... 2... 1... NOW!")
top_scores = []
with sd.InputStream(device=dev, samplerate=RATE, channels=1, dtype="int16", blocksize=CHUNK) as stream:
    t0 = time.time()
    while time.time() - t0 < 5.0:
        data, _ = stream.read(CHUNK)
        audio = np.frombuffer(data, dtype=np.int16)
        scores = wake.predict(audio)
        sc = float(scores.get("hey_jarvis_v0.1", 0.0))
        if sc > 0.1:
            top_scores.append((time.time() - t0, sc))

if top_scores:
    top_scores.sort(key=lambda x: x[1], reverse=True)
    print("Top scores detected:")
    for t, sc in top_scores[:10]:
        print(f"  at {t:.2f}s: score = {sc:.4f}")
else:
    print("No scores above 0.10 detected.")
