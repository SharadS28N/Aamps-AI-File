# ⚡ THE SOFTWARICA COMMAND ROOM: LIVE STAGE MANUAL ⚡
> **Theme**: *From Centralized Control to Trustless Execution*  
> **Organizers**: IT Club of Softwarica × Superteam Nepal × AWS Student Builder Group (AWS SBG)  
> **Integration**: Solana Devnet + AWS IoT Core + Jarvis AI Assistant + Smart Lighting (Roomo) + Dual-Projector HUD

---

## 1. Executive Summary & Showcase Objectives

The **Softwarica Command Room** is an interactive, multi-sensory live demonstration designed for the Softwarica College seminar hall. Rather than presenting static slides, the stage transforms into a live operational control center where students directly interact with **Solana Devnet blockchain**, **AWS Serverless infrastructure**, **Jarvis AI voice intelligence**, and **physical IoT room controls**.

### The 3 Core Acts:
1. **Act 1: Centralized Blackout & Trustless Unlock (05:00 – 12:00)**
   - Jarvis takes centralized authority over the seminar hall, cutting all lighting into complete blackout.
   - 20 student attendees scan a live QR code on the main projector to cast cryptographic validator votes on Solana Devnet.
   - Upon reaching 20 signatures, the Smart Vault unlocks with gold stage lighting, particle explosion, and celebratory voice announcement.
2. **Act 2: Supply Chain & DePIN Breach Simulation (12:00 – 20:00)**
   - A multi-hop supply chain route across Kathmandu is displayed live on the tech telemetry wall.
   - A presenter scans a deliberately tampered QR tag on stage, instantly triggering red strobe emergency lighting, klaxon alarms, and an autonomous breach warning.
   - The decentralized validator network rejects the malicious block via consensus vote, restoring normal operations.
3. **Act 3: AWS Sandbox Room Hijack (20:00 – 28:00)**
   - 4 student squads in the audience deploy custom AWS Lambda serverless rules via AWS IoT Core MQTT.
   - Each squad's payload overrides room lighting (Cyber-Cyan, Solana-Purple, AWS-Amber, Matrix-Green) and triggers custom Jarvis PA announcements.

---

## 2. Hardware Wiring & Stage Layout Blueprint

```
                     +---------------------------------------+
                     |         SEMINAR HALL CEILING          |
                     |  [Roomo Smart Lighting LAN Controller] |
                     +---------------------------------------+
                                        ▲ (HTTP / Wi-Fi)
                                        │
+-------------------+        +----------------------+        +-------------------+
|  PROJECTOR 1      |        |     STAGE LAPTOP     |        |   PROJECTOR 2     |
|  (Center Wall)    |◄───────| (Command Room Host)  |───────►|   (Side Wall)     |
|  HUD & 3D Vault   | HDMI 1 |                      | HDMI 2 |   AWS Telemetry   |
|  :8088/?view=     |        |  Port 8088 Dashboard |        |   :8088/?view=    |
|   commandroom     |        |  Port 8000 OpenJarvis|        |    telemetry      |
+-------------------+        +----------------------+        +-------------------+
                                   │          │
                     (Audio Out / 3.5mm)   (Tailscale / LAN)
                                   ▼          ▼
                        +-------------+   +-------------------+
                        | HALL SOUND  |   | PRESENTER'S PHONE |
                        | MIXER / PA  |   | (Pocket Remote)   |
                        +-------------+   | :8088/remote.html |
                                          +-------------------+
```

### Stage Connections Checklist:
- [ ] **Laptop HDMI 1**: Connect to Main Center Projector (Extend display mode). Open Chrome or Firefox to `http://localhost:8088/?view=commandroom` and press `F11` (Fullscreen).
- [ ] **Laptop HDMI 2 / USB-C Display**: Connect to Side Wall Projector. Open `http://localhost:8088/?view=telemetry` and press `F11`.
- [ ] **Audio Out (3.5mm to Dual 6.35mm / XLR)**: Connect from Stage Laptop headphone jack to Seminar PA Mixer Channel 1 & 2. Ensure system volume is at 85%.
- [ ] **Presenter Mobile Remote**: Connect presenter's smartphone to the same Wi-Fi or Tailscale network. Navigate to `http://<LAPTOP_IP>:8088/remote.html`.
- [ ] **Smart Lighting Controller**: Ensure Roomo smart light bulb/strip is powered on and assigned static IP (Default: `192.168.1.150`).

---

## 3. 30-Minute Run-of-Show Choreography

| Time | Stage Action | Jarvis Voice & Visual Cue | Lighting Cue | Failsafe Hotkey |
| :--- | :--- | :--- | :--- | :---: |
| **00:00 - 05:00** | **Pre-Show Welcome & QR Onboarding**<br>Audience enters. Screen 1 displays the Official Welcome Banner, 3D rotating vault, and Dual QR Dock (`Solana Vote` + `AWS Squad`). | Press `W`, tap `Welcome Everyone`, or say *"Jarvis, welcome everyone."* | Cyan breathing pulse (`CYAN_WELCOME`) | **`W`** (Welcome All) |
| **05:00 - 07:00** | **Act 1 Initiation** | Speaker commands: *"Jarvis, initiate command room."* | **Instant Blackout** | `1` or "Blackout" |
| **07:00 - 11:00** | **The Voting Sprint**<br>Audience scans QR code on Screen 1. Real-time counter ticks `1/20`, `2/20`, ... with synthetic chime on each vote. | Chime sounds on each incoming validator signature. Progress bar fills dynamically. | Vault glow shifts from purple to gold as votes climb. | Press `Space` to simulate votes |
| **11:00 - 12:00** | **The Trustless Climax**<br>20th vote arrives. Vault explodes into gold rings and cryptographic particle burst. | Jarvis announces: *"Consensus reached. 20 validator signatures confirmed. Smart vault unlocked."* | **Full Gold Surge** (`#ffd700` high intensity) | **`F1`** (Instant Unlock) |
| **12:00 - 15:00** | **Act 2: DePIN Supply Chain**<br>Speaker moves to Screen 2. Demonstrates 4-hop cryptographic transit across Kathmandu. | Checkpoints advance: Genesis ➜ Transit ➜ Stage Auditor. | Stage lights turn Clean White. | Click "Verify Hop" |
| **15:00 - 17:00** | **The Cryptographic Tamper Breach**<br>Presenter scans deliberate bad QR code. Signature mismatch detected. | Jarvis alarm sounds: *"Warning! Tampered hash detected on block 4029. Payload quarantined."* | **Red Klaxon Strobe** (`#ef4444` rapid strobe) | **`F2`** (Trigger Tamper) |
| **17:00 - 20:00** | **Consensus Recovery**<br>Validator quorum rejects malicious block. System auto-reverts to verified state. | Jarvis: *"Malicious block rejected by 94% network consensus. Safe state restored."* | **Emerald Green** (`#10b981` solid) | **`F3`** (Reject Bad Block) |
| **20:00 - 27:00** | **Act 3: AWS Sandbox Hijack**<br>4 student squads deploy custom AWS Lambda rules triggering room takeovers. | Each squad deployment triggers custom visual banner, Jarvis voice shoutout, and lighting theme. | Squad 1: Cyan<br>Squad 2: Purple<br>Squad 3: Amber<br>Squad 4: Green | Keys `1`, `2`, `3`, `4` |
| **27:00 - 30:00** | **Closing & Q&A**<br>Speaker summarizes Web3 + Cloud + AI convergence. | System returns to standby. Background music fades in. | Soft Warm White | Click "Emergency Reset" |

---

## 4. Emergency Failsafe Guide (Zero-Freeze Guarantee)

> [!IMPORTANT]
> **Live Demo Golden Rule**: Never let a conference presentation stall because of university Wi-Fi or rate limits. Every single stage action has **3 redundant execution paths**:

1. **Hardware Keyboard Hotkeys (Fastest)**:
   - When viewing the Command Room HUD on the stage laptop:
     - **`W`**: Triggers the **Welcome Everyone** banner & official spoken welcome greeting.
     - **`F1`**: Instantly force-unlocks the Smart Vault (Climax failsafe).
     - **`F2`**: Instantly triggers the Cryptographic Tamper Alarm (Red strobe + klaxon).
     - **`F3`**: Instantly restores consensus and rejects the bad block.
     - **`Spacebar`**: Adds +1 Solana validator vote with audio chime.
     - **`1`, `2`, `3`, `4`**: Triggers Squad 1 through 4 AWS room takeover.

2. **Mobile Pocket Remote (`/remote.html`)**:
   - The presenter can walk freely around the seminar stage with their phone.
   - Tap `BLACKOUT`, `+1 VOTE`, `+5 VOTES`, `UNLOCK VAULT`, `VERIFY HOP`, `TAMPER ALERT`, `REJECT BAD BLOCK`, or any `SQUAD` button.
   - Changes take effect instantaneously across all connected screens via local SSE broadcast.

3. **Master Console Interactive Terminal (`start_command_room.py`)**:
   - Type commands directly into the terminal window:
     - `act1` ➜ Initiates centralized lockdown
     - `vote` ➜ Casts validator vote
     - `unlock` ➜ Triggers vault opening
     - `hop` ➜ Advances supply chain hop
     - `tamper` ➜ Triggers breach alert
     - `restore` ➜ Quarantines malicious block
     - `squad1` .. `squad4` ➜ Triggers student squad takeover
     - `reset` ➜ Returns to standby

4. **Zero-Network Audio Fallback**:
   - Audio files (`command_vault_unlock.wav`, `command_tamper_alarm.wav`, `command_vote_chime.wav`, `command_hijack_pulse.wav`) are synthesized on-the-fly and cached locally.
   - If internet access drops completely, Jarvis speech falls back to pre-rendered sound effects and local text-to-speech without hanging.

---

## 5. Cross-Platform Setup Guide (Mac, Windows, Linux)

### Option A: Windows (Laptop or Desktop)
1. **One-Click Automated Setup**:
   - Double-click `portable\setup.bat` (or right-click `portable\setup.ps1` and select *Run with PowerShell*).
   - This checks Python 3, sets up `.venv`, and installs dependencies automatically.
2. **Launch**:
   - Double-click `launch_command_room.bat` in the project root.
   - Browser will automatically open `http://localhost:8088/?view=commandroom`.

### Option B: Apple macOS (MacBook Pro / Air M1/M2/M3 or Intel)
1. **Terminal Setup**:
   ```bash
   cd /path/to/Aamps-AI-File
   chmod +x portable/setup.sh launch_command_room.sh
   ./portable/setup.sh
   ```
2. **Launch**:
   ```bash
   ./launch_command_room.sh
   ```
   *Note: macOS automatically utilizes `afplay` for low-latency hardware audio output.*

### Option C: Linux (Debian, Ubuntu, Fedora, Arch)
1. **Terminal Setup**:
   ```bash
   cd /path/to/Aamps-AI-File
   chmod +x portable/setup.sh launch_command_room.sh
   ./portable/setup.sh
   ```
2. **Launch**:
   ```bash
   ./launch_command_room.sh
   ```
   *Note: Linux automatically detects PulseAudio (`paplay`), ALSA (`aplay`), or `ffmpeg`.*

---

## 6. Modular Team QR & Endpoint Integration (Solana × AWS)

Both Standby QR codes on Projector 1 (`#slide-commandroom`) operate seamlessly out of the box via [`audience.html`](file:///D:/Code/Projects/Aamps-AI-File/clock-dashboard/audience.html) (`http://<HOST_IP>:8088/audience.html`), letting attendees test casting Solana votes and triggering AWS squad colors immediately.

Once the final URLs are agreed with the **Superteam Nepal (Solana)** and **AWS Student Builder Group** teams, you can switch them live in 2 ways (no HTML changes needed):

1. **From Mobile Remote (`/remote.html`)**:
   - Tap **`🔗 Team QR & Welcome Setup`** inside the Softwarica Command Room card.
   - Paste the final Solana Blink / Action URL (`solana_qr_url`), AWS Squad API URL (`aws_qr_url`), or update the `Welcome Message`.
   - Tap **`💾 Save & Push Live QR`** — all projector screens update instantly over SSE and persist to `portable/config.json`.
2. **Via Configuration File ([`portable/config.json`](file:///D:/Code/Projects/Aamps-AI-File/portable/config.json))**:
   - Edit `"integrations": { "solana_qr_url": "...", "aws_qr_url": "..." }` and `"welcome": { "message": "..." }`.

---

## 7. Remote Device & Tailscale Pairing

To control the Command Room from a smartphone or secondary tablet:
1. **Find Host IP**:
   - The launcher banner displays the host IP upon starting (e.g., `100.86.58.47` or `192.168.1.105`).
2. **Open Browser on Phone**:
   - Open Chrome / Safari and navigate to:
     ```
     http://<HOST_IP>:8088/remote.html
     ```
3. **Screen View Switcher**:
   - Tap **COMMAND ROOM** to switch all connected projectors to the 3D Vault.
   - Tap **TELEMETRY** to switch all connected projectors to the AWS / Solana block monitor.
   - Tap **NIGHT CLOCK** or **CALENDAR** to return to standard utility screens.

---

## 7. File Manifest Reference

| File | Description |
| :--- | :--- |
| [`scripts/command_room.py`](file:///D:/Code/Projects/Aamps-AI-File/scripts/command_room.py) | Master Command Room Engine (State Machine, Audio Synth, Lighting, SSE) |
| [`scripts/hardware_control.py`](file:///D:/Code/Projects/Aamps-AI-File/scripts/hardware_control.py) | OpenJarvis Voice Assistant intents & live hardware grounding |
| [`clock-dashboard/server.py`](file:///D:/Code/Projects/Aamps-AI-File/clock-dashboard/server.py) | Port 8088 HTTP server, SSE broadcaster, API routes |
| [`clock-dashboard/index.html`](file:///D:/Code/Projects/Aamps-AI-File/clock-dashboard/index.html) | Dual-Projector HUD with 3D Holographic Vault Canvas & Hotkeys |
| [`clock-dashboard/remote.html`](file:///D:/Code/Projects/Aamps-AI-File/clock-dashboard/remote.html) | Mobile Pocket Remote with real-time stage buttons |
| [`start_command_room.py`](file:///D:/Code/Projects/Aamps-AI-File/start_command_room.py) | Master universal cross-platform Python launcher & failsafe console |
| [`portable/setup.sh`](file:///D:/Code/Projects/Aamps-AI-File/portable/setup.sh) | Automated setup script for macOS and Linux |
| [`portable/setup.ps1`](file:///D:/Code/Projects/Aamps-AI-File/portable/setup.ps1) | Automated setup script for Windows PowerShell |
| [`portable/setup.bat`](file:///D:/Code/Projects/Aamps-AI-File/portable/setup.bat) | One-click Windows setup runner |
| [`portable/config.json`](file:///D:/Code/Projects/Aamps-AI-File/portable/config.json) | Centralized showcase configuration file |
| [`launch_command_room.bat`](file:///D:/Code/Projects/Aamps-AI-File/launch_command_room.bat) | 1-click project launcher for Windows |
| [`launch_command_room.sh`](file:///D:/Code/Projects/Aamps-AI-File/launch_command_room.sh) | 1-click project launcher for macOS/Linux |
