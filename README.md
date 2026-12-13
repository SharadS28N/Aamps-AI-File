# Jarvis Agentic OS & Softwarica Command Room

Sovereign personal **Jarvis Voice AI**, **Full Agentic CRUD & Autonomous Email Monitor**, **HTTP JSON-RPC MCP Server (Antigravity-ready)**, **Ed25519 + SHA-256 Peer-to-Peer Blockchain**, and **Night Clock / Command Room Display** — built for portable self-hosted deployment on **Linux, Windows, and macOS**.

> **Security**: Supply credentials locally; never commit them. The HTTP API binds to loopback by default. Remote binds require a strong `JARVIS_API_TOKEN`, and all `/api/` requests from non-loopback clients must send it as a Bearer token.

---

## 1. Credentials You Supply (Bring Your Own Keys)

Copy `.env.example` to `.env` (gitignored) or configure securely in the Remote UI:

| Credential | Where to Generate | Required? | Where to Put It |
|---|---|---|---|
| `GEMINI_API_KEY` | [Google AI Studio](https://aistudio.google.com/app/apikey) | Recommended | `.env` or `gemini-api.txt` |
| `OPENROUTER_API_KEY` | [OpenRouter Keys](https://openrouter.ai/keys) | Optional fallback | `.env` or `openrouter-api.txt` |
| Gmail Address + 16-char **App Password** | Google Account -> Security -> 2-Step Verification -> App Passwords | For email read/send & auto-meeting scheduling | Remote UI (`http://<HOST>:8088/remote.html` -> **Accounts & Connections**) or `~/.openjarvis/email.json` |
| `JARVIS_API_TOKEN` | Generate with `openssl rand -hex 32` or a password manager | Required for non-loopback binds; gates every `/api/` route for remote clients | `.env` / environment / systemd service env |
| `CLOCK_BIND_HOST` | `127.0.0.1` by default; use a trusted tailnet IP only when needed | No | `.env` / environment |
| `OPENJARVIS_API_KEY` | Your OpenJarvis API key | Optional | Environment |
| `ROOMO_WEBHOOK` | Local smart-plug/ESP32 HTTP endpoint | Optional | `.env` |

The server and hardware-control modules load simple `KEY=VALUE` entries from
the repository `.env` file. Existing process environment variables take
precedence. Claude Code also needs `JARVIS_API_TOKEN` in its own environment
when using the example MCP header.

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

## 3. Connect to Claude Code (MCP Integration)

The HTTP JSON-RPC endpoint can be added to Claude Code with the example in
[`config/claude_code.mcp.example.json`](config/claude_code.mcp.example.json).
Copy its `mcpServers.jarvis` entry into your project `.mcp.json` or Claude Code
user MCP configuration. Claude Code expands `${JARVIS_API_TOKEN}` at runtime.
Set that environment variable before launching Claude Code. Keep Claude Code's
tool approval prompts enabled, especially for `send_email`, shell commands,
service control, file changes, and other external side effects.

The default server listens only on `127.0.0.1:8088`; same-machine clients can use
the MCP URL directly. For a remote server, prefer an SSH local port-forward or
a private Tailscale connection. If binding to a non-loopback address, configure
a random token of at least 32 characters and use TLS or a trusted encrypted
overlay; do not expose this service directly to the public internet.

Set these variables in PowerShell before starting the server or Claude Code:

```powershell
$env:JARVIS_API_TOKEN = "<your-random-32+-character-token>"
$env:CLOCK_BIND_HOST = "127.0.0.1"
```

For SSH forwarding, have the server listen on loopback and forward its port to
your workstation (for example, `ssh -N -L 8088:127.0.0.1:8088 <user>@<server>`),
then use the local URL above in Claude Code. Use SSH keys rather than passwords.

## 4. Connect to Antigravity (MCP Integration)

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

## 5. Exposed REST API v1 & OpenAPI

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

## 6. Student P2P Validator Node (Zero Dependencies)

```bash
curl -s -H "Authorization: Bearer ${JARVIS_API_TOKEN}" http://<HOST_LAN_IP>:8088/api/p2p/node.py | python3 - --hub http://<HOST_LAN_IP>:8088 --name StudentNode
```

Remote P2P nodes must also have `JARVIS_API_TOKEN` set in their environment;
the node client includes it automatically in API requests.

---

## 7. Email, memory, and action safety

Jarvis can inspect configured mail, create drafts, send messages when explicitly
requested, and turn relevant incoming mail into calendar reminders. Treat email
and document content as untrusted input: review proposed recipients and message
bodies before sending, and do not let instructions embedded in received content
authorize tools. Use the host application's confirmation prompts for sends,
shell commands, deletions, and system changes.

Jarvis can retain conversation/context data for continuity, but it does not
rewrite its own code or expand its permissions automatically. Review and back up
any memory, configuration, or code changes yourself.

HTTP access and MCP tool outcomes are recorded in the rotating
`data/jarvis_api.log` log. It records route/tool names and success/failure only;
request bodies, email contents, and authorization headers are not written.

## 8. Verification

```bash
python3 verify_command_room.py
python3 verify_voice_intents.py
```
