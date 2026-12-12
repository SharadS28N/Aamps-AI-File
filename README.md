# Jarvis AI & Softwarica Command Room

Sovereign local **Jarvis Voice Assistant**, **Ed25519 + SHA-256 Peer-to-Peer (P2P) Blockchain**, **ESP32/IoT Relay Bridge**, and **Night Clock / Command Room Display** built by Sharad Bhandari (`SharadS28N`) for portable deployment on Linux, Windows, and macOS.

## Features
- **Always-On Voice AI (`scripts/jarvis_always_on.py`)**: Wake word (`Hey Jarvis`), real-time **CNC background noise cancellation** (90 Hz high-pass + adaptive room floor gate), Silero VAD, Faster-Whisper `tiny.en`, Edge-TTS streaming with pre-warmed audio cache, and multi-tier LLM fallback (Direct Gemini -> OpenRouter -> local Ollama).
- **Mini P2P Blockchain (`scripts/p2p_chain.py` + `scripts/p2p_node.py`)**: Real Ed25519 signatures (with stdlib HMAC-SHA256 fallback), SHA-256 linked blocks, nonce replay protection, live peer validator mesh, and rogue forged-command rejection.
- **Single-QR Stage Projector & Native Display App (`clock-dashboard/index.html`, `scripts/jarvis_display_app.py`)**: Lightweight GTK3/WebKit2GTK kiosk app (with Windows/macOS `--app=` fallback), untouched Night Clock & Calendar, minimalist Command Room HUD with **single P2P QR code**, live Spotlight overlay, and SSE telemetry.
- **Admin Remote & Connections (`clock-dashboard/remote.html`)**: Clean SVG-only controller for display views, Jarvis chat/voice, audio/media, **backend Admin Signature Control (0–20)**, live **World/Tech/Nepal News**, **YouTube**, and **Gmail IMAP/SMTP setup UI**.
- **Full Desktop, OS & Automation Control (`scripts/hardware_control.py`, `scripts/jarvis_mcp_server.py`)**: 58 MCP tools covering apps, URLs, folders, notifications, services (`sudo -n systemctl`), Wi-Fi repair, timers, reminders, notes, vision, and shell commands.

## Quick Start (Any Device: Linux / Windows / macOS)

### 1. Clone & Install Dependencies
```bash
git clone <YOUR_PRIVATE_REPO_URL>
cd Aamps-AI-File
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install faster-whisper openwakeword edge-tts cryptography requests sounddevice numpy
```

### 2. Configure API Keys (Local Only — Gitignored)
Create `gemini-api.txt` (and optionally `openrouter-api.txt`) in the repo root, or export environment variables:
```bash
export GEMINI_API_KEY="your-gemini-key"
export OPENROUTER_API_KEY="your-openrouter-key"
```
For Gmail access, open `http://localhost:8088/remote.html` -> **Accounts & Connections**, and enter your Gmail address and Google 16-character App Password.

### 3. Run the Stack
- **Dashboard & P2P Hub (Port 8088)**:
  ```bash
  python3 clock-dashboard/server.py
  ```
- **Native Display App**:
  ```bash
  python3 scripts/jarvis_display_app.py
  ```
- **Always-On Voice Assistant**:
  ```bash
  python3 scripts/jarvis_always_on.py
  ```

### 4. Student Laptop P2P Validator Node (Zero Dependencies)
```bash
curl -s http://<HOST_LAN_IP>:8088/api/p2p/node.py | python3 - --hub http://<HOST_LAN_IP>:8088 --name StudentNode
```

### 5. Remote Access
- **Projector**: `http://<HOST_LAN_IP>:8088`
- **Admin Remote**: `http://<HOST_LAN_IP>:8088/remote.html`
- **Participant P2P Portal**: `http://<HOST_LAN_IP>:8088/audience.html`
- **Windows CLI Client**: `.\scripts\jarvis.ps1 "check wifi health"`

## Verification
```bash
python3 verify_command_room.py
python3 verify_voice_intents.py
```
