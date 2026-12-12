import time
import numpy as np
import sounddevice as sd
from openwakeword.vad import VAD

vad = VAD()
dev = 12
CHUNK = 1280
RATE = 16000

print("Testing Silero VAD on microphone for 5 seconds...")
with sd.InputStream(device=dev, samplerate=RATE, channels=1, dtype="int16", blocksize=CHUNK) as stream:
    t0 = time.time()
    scores = []
    while time.time() - t0 < 5.0:
        data, _ = stream.read(CHUNK)
        chunk = np.frombuffer(data, dtype=np.int16)
        prob = vad.predict(chunk)
        scores.append(prob)
        if prob > 0.3:
            print(f"[{time.time()-t0:.2f}s] Voice detected! Probability: {prob:.4f}")

avg_prob = sum(scores) / len(scores) if scores else 0
print(f"Average ambient voice prob: {avg_prob:.4f} | Max: {max(scores):.4f}")
