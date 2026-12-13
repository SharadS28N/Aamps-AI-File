import requests
import json
import os

base_url = "http://127.0.0.1:8000"
api_key = os.environ.get("OPENJARVIS_API_KEY", "").strip()
if not api_key:
    raise SystemExit("Set OPENJARVIS_API_KEY to run this diagnostic.")
headers = {
    "Authorization": f"Bearer {api_key}",
    "Content-Type": "application/json"
}

# 1. Get models
try:
    m_resp = requests.get(f"{base_url}/v1/models", headers=headers, timeout=10)
    print("Models status:", m_resp.status_code)
    models_data = m_resp.json()
    model_ids = [m["id"] for m in models_data.get("data", [])]
    print("Available models:", model_ids)
    model = model_ids[0] if model_ids else "default"
except Exception as e:
    print("Error listing models:", e)
    model = "default"

# 2. Chat completion
payload = {
    "model": model,
    "messages": [
        {"role": "user", "content": "Who made you and who is your developer?"}
    ],
    "max_tokens": 150
}

try:
    resp = requests.post(f"{base_url}/v1/chat/completions", headers=headers, json=payload, timeout=30)
    print("Chat status:", resp.status_code)
    data = resp.json()
    if "choices" in data:
        print("Reply:", data["choices"][0]["message"]["content"])
    else:
        print("Raw Response:", json.dumps(data, indent=2))
except Exception as e:
    print("Error:", e)
