# Jarvis Agentic OS & Softwarica Command Room

Sovereign personal **Jarvis Voice AI**, **Full Agentic CRUD & Autonomous Email Monitor**, **HTTP JSON-RPC MCP Server (Antigravity-ready)**, **Ed25519 + SHA-256 Peer-to-Peer Blockchain**, and **Night Clock / Command Room Display** — built for portable self-hosted deployment on **Linux, Windows, and macOS**.

> **Security First**: This repository contains **zero personal credentials, API keys, or passwords**. Every user supplies their own keys locally (gitignored via `.gitignore`).

---

## 1. Credentials You Supply (Bring Your Own Keys)

Copy `.env.example` to `.env` (gitignored) or configure securely in the Remote UI:

| Credential | Where to Generate | Required? | Where to Put It |
|---|---|---|---|
| `GEMINI_API_KEY` | [Google AI Studio](https://aistudio.google.com/app/apikey) | Recommended | `.env` or `gemini-api.txt` |
| `OPENROUTER_API_KEY` | [OpenRouter Keys](https://openrouter.ai/keys) | Optional fallback | `.env` or `openrouter-api.txt` |
| Gmail Address + 16-char **App Password** | Google Account -> Security -> 2-Step Verification -> App Passwords | For email read/send & auto-meeting scheduling | Remote UI (`http://<HOST>:8088/remote.html` -> **Accounts & Connections**) or `~/.openjarvis/email.json` |
| `JARVIS_API_TOKEN` | Generate any random string (`openssl rand -hex 24`) | Optional (protects `/api/v1/mcp` & `/api/v1/execute`) | `.env` / systemd service env |
| `ROOMO_WEBHOOK` | Local smart-plug/ESP32 HTTP endpoint | Optional | `.env` |

---

## 2. Quick Start (Linux / Windows / macOS)

```bash
git clone <YOUR_PRIVATE_REPO_URL>
cd Aamps-AI-File
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install faster-whisper openwakeword edge-tts cryptography requests sounddevice numpy
cp .env.example .env
```

Start the services:
```bash
python3 clock-dashboard/server.py      # Hub, P2P Chain, REST API v1, HTTP MCP (:8088)
python3 scripts/jarvis_display_app.py  # Native GTK3/WebKit2 display app (or --app fallback)
python3 scripts/jarvis_always_on.py    # Always-on voice + CNC noise cancellation
```

Windows CLI client:
```powershell
.\scripts\jarvis.ps1 "read the latest news"
```

---

## 3. Connect to Antigravity (MCP Integration)

Copy [`config/antigravity_mcp.example.json`](config/antigravity_mcp.example.json) into your Antigravity MCP config.

**Option A — Live HTTP JSON-RPC MCP (Zero SSH):**
```json
{
  "mcpServers": {
    "jarvis-http": {
      "url": "http://<HOST_OR_TAILSCALE_IP>:8088/api/v1/mcp",
      "headers": {
        "Authorization": "Bearer YOUR_OPTIONAL_JARVIS_API_TOKEN"
      }
    }
  }
}
```

**Option B — SSH stdio MCP:**
```json
{
  "mcpServers": {
    "jarvis-ssh-stdio": {
      "command": "ssh",
      "args": [
        "<user>@<HOST_IP>",
        "<repo>/.venv/bin/python",
        "<repo>/scripts/jarvis_mcp_server.py"
      ]
    }
  }
}
```

---

## 4. Exposed REST API v1 & OpenAPI

Full live OpenAPI 3.1 schema: `GET http://<HOST>:8088/api/v1/openapi.json`

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/v1/activity` | `GET` | Full state snapshot (events, shared code files, email status, P2P chain, view) |
| `/api/v1/tools` | `GET` | List all 58+ registered MCP tools |
| `/api/v1/mcp` | `POST` | JSON-RPC 2.0 MCP endpoint (`initialize`, `tools/list`, `tools/call`) |
| `/api/v1/execute` | `POST` | Run natural-language command (`{"prompt": "..."}`) or direct tool (`{"tool": "...", "args": {...}}`) |
| `/api/v1/events` | `GET` / `POST` | List or create scheduled meetings/events |
| `/api/v1/events/update` | `POST` | Update an event by `id` |
| `/api/v1/events/delete` | `POST` | Delete an event by `id` |
| `/api/v1/files` | `GET` / `POST` | List or write code/files and receive a downloadable LAN/Tailscale URL |
| `/api/files/<filename>` | `GET` | Download a shared code file directly to your laptop |
| `/api/v1/email/scan` | `POST` | Scan unread emails and auto-schedule important meetings/events + reminders |
| `/api/integrations/email` | `POST` | Save Gmail address & App Password locally (`~/.openjarvis/email.json`) |
| `/api/p2p/chain` | `GET` | Live Ed25519 + SHA-256 P2P blockchain snapshot |
| `/api/p2p/node.py` | `GET` | Zero-dependency student P2P validator node client |
| `/api/p2p/rogue` | `POST` | Simulate forged override attempt and verify P2P rejection |

---

## 5. Student P2P Validator Node (Zero Dependencies)

```bash
curl -s http://<HOST_LAN_IP>:8088/api/p2p/node.py | python3 - --hub http://<HOST_LAN_IP>:8088 --name StudentNode
```

---

## 6. Verification

```bash
python3 verify_command_room.py
python3 verify_voice_intents.py
```
