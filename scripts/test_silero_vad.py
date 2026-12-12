import onnxruntime as ort
import numpy as np

vad_path = "/srv/company-storage/openjarvis/src/.venv/lib/python3.13/site-packages/openwakeword/resources/models/silero_vad.onnx"
session = ort.InferenceSession(vad_path, providers=["CPUExecutionProvider"])

for inp in session.get_inputs():
    print("Input:", inp.name, inp.shape, inp.type)
for out in session.get_outputs():
    print("Output:", out.name, out.shape, out.type)
