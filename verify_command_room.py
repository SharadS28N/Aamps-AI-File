import urllib.request
import json
import sys

BASE_URL = "http://127.0.0.1:8088" if len(sys.argv) < 2 else sys.argv[1]

def call(action, **kwargs):
    url = f"{BASE_URL}/api/command-room/event?action={action}"
    for k, v in kwargs.items():
        url += f"&{k}={urllib.parse.quote(str(v))}"
    req = urllib.request.urlopen(url)
    data = json.loads(req.read().decode('utf-8'))
    status = data.get("status")
    state = data.get("state", {})
    mode = state.get("mode")
    vault = state.get("vault", {}).get("status")
    sigs = state.get("vault", {}).get("signatures")
    print(f"[{action:16}] -> status: {status:2} | mode: {mode:17} | vault: {vault:8} | sigs: {sigs}")
    return state

import urllib.parse
print(f"Testing Command Room API at {BASE_URL}...")
st_w = call("WELCOME_ALL")
assert st_w["mode"] == "WELCOME_GREETING"
assert "integrations" in st_w and "solana_qr_url" in st_w["integrations"]

# Verify GET /api/command-room/config & HTML endpoints
cfg = json.loads(urllib.request.urlopen(f"{BASE_URL}/api/command-room/config").read().decode("utf-8"))
print("[CONFIG GET      ] -> lan_ip:", cfg.get("host", {}).get("lan_ip"), "| sol_qr:", cfg["integrations"]["solana_qr_url"])
aud_html = urllib.request.urlopen(f"{BASE_URL}/audience.html").read().decode("utf-8")
assert "COMMAND ROOM NODE" in aud_html
idx_html = urllib.request.urlopen(f"{BASE_URL}/?view=commandroom").read().decode("utf-8")
assert "cmd-qr-solana" in idx_html and "cmd-qr-aws" in idx_html and "cmd-welcome-box" in idx_html

call("START_ACT1")
call("VOTE", count=10)
call("UNLOCK")
call("NEXT_HOP")
call("TAMPER_ALERT")
call("REJECT_BAD_BLOCK")
call("SQUAD_HIJACK", squad="squad2")
call("RESET")
print("✅ Full Command Room API + Welcome + Modular QR verification passed!")
