#!/usr/bin/env python3
import os
import sys
import json
import base64
import urllib.request

def test_moondream(img_path):
    print("Testing local Moondream with:", img_path)
    with open(img_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("utf-8")
    payload = json.dumps({
        "model": "moondream",
        "prompt": "Describe what is shown in this image in one crisp sentence.",
        "images": [b64],
        "stream": False
    }).encode("utf-8")
    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        headers={"Content-Type": "application/json"},
        data=payload
    )
    with urllib.request.urlopen(req, timeout=35) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        print("MOONDREAM RESULT:", data.get("response", "").strip())

if __name__ == "__main__":
    test_moondream(sys.argv[1] if len(sys.argv) > 1 else "/tmp/screen_test.png")
