# JARVIS Persistent Memory & Platform Architecture

## Server Host Telemetry & Topology
- **Hostname**: `aamps-laptop` (`company-server`)
- **Primary Tailscale IP**: `100.86.58.47`
- **Location**: Kathmandu, Nepal
- **Hardware**: HP Pavilion x360 Convertible 14-ba1xx, Intel Core i5-8250U, 8GB DDR4 RAM, 120GB SSD system root, 1TB Seagate SSHD storage at `/srv/company-storage/`
- **Audio Routing**: Realtek ALC295 with HP Dual-Array Microphone, PipeWire audio server, hardware unmuted Master/Speaker.

## Key Active Platform Services
1. **OpenJarvis Web UI & API**: Port `8000` (`http://100.86.58.47:8000/`)
   - Interactive chat interface, MCP tool dispatcher, and multi-model router.
   - Database: `/home/aamps/.openjarvis/sessions.db` (shared `voice-master` session).
2. **Night Clock Kiosk & Visual Assistant HUD**: Port `8088` (`http://localhost:8088/`)
   - Always-on fullscreen clock, live Kathmandu weather, dynamic calendar carousel, and EchoMuse / Luna visual voice orb (`JARVIS · STANDBY`).
   - Unified Now Playing music card with dynamic frequency spectrum bars (`.vz`).
3. **CCTV Video Server**: MediaMTX RTSP on port `8554` and WebRTC on port `8889` (`/cctv`).
4. **Cloud Storage**: Nextcloud 35.0.1 on port `8080`.
5. **Minecraft Server**: Paper 26.2 on port `25565` with Bedrock cross-play on port `19132`.
6. **Local AI Inference**: Ollama on port `11434` (`qwen2.5:1.5b`, `qwen2.5:0.5b`, `moondream:latest`).

## Data Locations
- Tasks & Reminders SQLite DB: `/srv/company-storage/data/jarvis_tasks.db`
- Messages & Notifications: `/srv/company-storage/data/messages.json`
- Voice Notes: `/srv/company-storage/notes/`
- Screen Captures: `/srv/company-storage/screenshots/`
- Camera Snapshots: `/srv/company-storage/camera/`
- Music Library: `/srv/company-storage/music/`
