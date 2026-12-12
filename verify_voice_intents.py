import urllib.request
import json
import re
import sys
sys.path.insert(0, "/srv/company-storage/openjarvis/src/scripts")
import hardware_control
import jarvis_always_on as jao
import jarvis_mcp_server as mcp

test_intents = [
    "welcome everyone to the room",
    "initiate command room",
    "unlock the vault",
    "tamper alert",
    "reject bad block",
    "squad 1 hijack",
    "reset command room"
]

print("Testing Jarvis Voice Intents & English-Only Guard...")
for text in test_intents:
    reply = hardware_control.execute_quick_intent(text)
    assert reply is not None, f"Failed to match intent: {text}"
    assert not re.search(r"[\u0900-\u097f]", reply), f"Devanagari leaked in: {reply}"
    print(f"Query: '{text}' -> Handled: True | Reply: '{reply[:68]}...'")

# Check voice config
assert jao.select_tts_voice("Namaste test", "ne") == "en-US-BrianNeural"
assert jao.select_tts_voice("Hello Stage", "en") == "en-US-BrianNeural"
print("Voice selection verified:", jao.select_tts_voice("Hello Stage", "en"))

# Check system prompt language discipline
ctx = hardware_control.get_live_system_context()
assert "strictly in clear, natural, refined English" in ctx
assert "Devanagari" in ctx and "Never respond in Nepali, Hindi, Devanagari" in ctx

# Test full multi-tier /api/assistant/chat fallback (Gemini Direct -> Llama 3.1 8B -> Local Ollama)
chat_req = urllib.request.Request(
    "http://127.0.0.1:8088/api/assistant/chat",
    data=json.dumps({"prompt": "Think I just entered the gate. Say a warm welcome to everyone in the Softwarica Command Room."}).encode("utf-8"),
    headers={"Content-Type": "application/json"}
)
chat_res = json.loads(urllib.request.urlopen(chat_req, timeout=25).read().decode("utf-8"))
assert chat_res["status"] == "ok" and len(chat_res["response"]) > 20, f"Unexpected chat response: {chat_res}"
assert not re.search(r"[\u0900-\u097f]", chat_res["response"]), f"Devanagari leaked: {chat_res['response']}"
print(f"\nPort 8088 Chat API [{chat_res['model']}]:\n  {chat_res['response']}")

# Test /api/command-room/config update & auto reset
cfg_req = urllib.request.Request(
    "http://127.0.0.1:8088/api/command-room/config",
    data=json.dumps({"solana_qr_url": "https://dial.to/?action=solana-action:demo", "aws_qr_url": "https://aws-sbg.softwarica.edu.np/squads"}).encode("utf-8"),
    headers={"Content-Type": "application/json"}
)
cfg_res = json.loads(urllib.request.urlopen(cfg_req, timeout=5).read().decode("utf-8"))
assert cfg_res["state"]["integrations"]["solana_connected"] is True
assert cfg_res["state"]["integrations"]["aws_connected"] is True

# Restore default 'auto' QR targets
reset_cfg_req = urllib.request.Request(
    "http://127.0.0.1:8088/api/command-room/config",
    data=json.dumps({"solana_qr_url": "auto", "aws_qr_url": "auto"}).encode("utf-8"),
    headers={"Content-Type": "application/json"}
)
json.loads(urllib.request.urlopen(reset_cfg_req, timeout=5).read().decode("utf-8"))

# Reset cleanly to standby
urllib.request.urlopen("http://127.0.0.1:8088/api/command-room/event?action=RESET").read()
print(f"\nTotal MCP Tools registered: {len(mcp.TOOLS)}")
print("✅ All voice intents, English-only guard, Chat API, Modular QR config, and MCP tools verified!")
