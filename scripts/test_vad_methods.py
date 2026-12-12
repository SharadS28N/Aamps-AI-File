from openwakeword.vad import VAD
import numpy as np

vad = VAD()
methods = [m for m in dir(vad) if not m.startswith("_")]
print("VAD methods and attributes:", methods)

# Test with dummy 1280 audio chunk (80ms at 16kHz)
dummy = np.zeros(1280, dtype=np.int16)
try:
    res = vad(dummy)
    print("vad(dummy) result:", res)
except Exception as e:
    print("vad(dummy) error:", e)

try:
    res = vad.predict(dummy)
    print("vad.predict(dummy) result:", res)
except Exception as e:
    print("vad.predict(dummy) error:", e)
