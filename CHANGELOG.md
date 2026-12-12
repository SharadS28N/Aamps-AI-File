# Infrastructure Changelog

All notable changes, fixes, and improvements to the `company-server` infrastructure are documented here.

---

## [2026-11-25] - Strict English-Only Precision, Direct Gemini Cloud, Welcome Choreography & Modular Team QR Integration

### Fixed & Improved
- **Strict English-Only AI Discipline (Removed Nepali / Hindi / Devanagari Modes)**:
  - Forced `language="en"` in Faster-Whisper (`jarvis_always_on.py`), eliminating language misdetection and Devanagari/mixed-script hallucinations.
  - Switched TTS permanently to crisp pure US English (`en-US-BrianNeural`), removing `ne-NP-SagarNeural` and `hi-IN-MadhurNeural` selection plus defensive Devanagari stripping before speech playback.
  - Replaced `USER.md`, `hardware_control.py` quick intents, and system prompt directives with strict English-only enforcement.
- **Direct Google Gemini API Primary Engine & Network Watchdog Fix**:
  - Updated Tier 1 LLM engine in `jarvis_always_on.py` and `clock-dashboard/server.py` from OpenRouter paid routes (`402 Payment Required`) to Direct Google Gemini API (`gemini-3.5-flash` -> `gemini-3.6-flash` with `thinkingBudget: 0`), preventing output truncation and eliminating broken fallback replies.
  - Fixed `NameError` bug in `network_watchdog_worker()` where `hc.repair_network_connection()` referenced an unimported alias.
- **Welcome Message Stage Flow & Modular Solana/AWS QR Codes**:
  - Added dedicated `WELCOME_ALL` (`W` hotkey, `👋 Welcome Everyone` remote button, `"Jarvis, welcome everyone"` voice trigger) displaying the welcome banner on Projector 1 and speaking the welcome announcement over hall PA.
  - Wired `clock-dashboard/qrcode.min.js` into Projector 1 (`#slide-commandroom`) to display Dual Modular QR Codes (`SOLANA VOTE QR` and `AWS SQUAD QR`).
  - Added [`clock-dashboard/audience.html`](file:///D:/Code/Projects/Aamps-AI-File/clock-dashboard/audience.html) interactive student participation portal (`auto` default QR target) plus `/api/command-room/config` & live setup drawer in `remote.html` so final Solana Blink and AWS Lambda/API endpoints can be swapped live without editing code.

## [2026-11-23] - Multilingual Whisper (Nepali/Hindi/Accents), Dynamic Neural TTS, Family Directory & Lean Non-Hallucinating Context

### Added & Improved
- **Multilingual Whisper Automatic Language Detection (Nepali, Hindi, English, Accents)**:
  - Removed hardcoded `language="en"` restriction in `transcribe()` to enable dynamic 100-language auto-detection in Faster-Whisper.
  - Implemented acoustic and domain priming `initial_prompt` covering conversational English, Nepali (`नेपाली`), Hindi (`हिन्दी`), and regional code-switching (Nepglish / Hinglish).
  - Captures detected language codes and probability metrics per utterance for language-aware response routing.
- **Dynamic High-End Neural Text-To-Speech (TTS) Engine**:
  - Upgraded default voice from generic TTS to Microsoft's state-of-the-art `en-US-BrianMultilingualNeural` (warm, natural Copilot/Siri style).
  - Implemented dynamic script and language-aware neural voice routing (`select_tts_voice`):
    - Nepali language / Devanagari with Nepali markers -> `ne-NP-SagarNeural`
    - Hindi language / Devanagari with Hindi markers -> `hi-IN-MadhurNeural`
    - English / regional accents -> `en-US-BrianMultilingualNeural`
  - Added native Nepali and Hindi conversational quick intents (*"Namaste"*, *"Kasto chha"*, *"Kaise ho"*, *"Dhanyabad"*, *"Shukriya"*).
- **Family & Household Directory (`family.json`)**:
  - Created persistent family registry in `/srv/company-storage/data/family.json` and mirrored in `~/.openjarvis/family.json`.
  - Added `get_family_directory(relation_or_name)` and `update_family_member(relation, name, notes, phone, email)` in `hardware_control.py`.
  - Registered 2 new native MCP tools in `scripts/jarvis_mcp_server.py`, expanding the tool library to **49 native MCP tools**.
  - Updated `USER.md` with Bhandari household context in Kathmandu.
- **Zero-Hallucination Lean Context Architecture**:
  - Tightened conversation history window from 6 turns down to the last 2 complete turns (4 messages max: 2 user + 2 assistant) + current prompt, eliminating context bloat, attention degradation, and hallucinations.
  - Refactored dynamic system prompt into a lean, structured directive with explicit multilingual fluency, factual grounding constraints, and strict prohibition on unsolicited trailing questions.

## [2026-11-22] - Speech Barge-in / Interruption, Anti-Looping History Pruning, Autonomous Network Self-Healing & Gmail MCP Integration

### Fixed
- **Long-Answer Hallucination & Dialogue Loop-Back**:
  - Identified root cause of conversation loop-back: `conversation_history[-6:]` sliced an odd number of turns, leaving an orphan Assistant message at the beginning of the context window. LLMs interpreted this orphan turn as a continuation cue, causing them to repeat or hallucinate from the beginning of the conversation.
  - Replaced naive slicing with strict paired-turn pruning: dialogue history is now always pruned in complete `(user, assistant)` pairs, ensuring the dialogue strictly begins with a User message and ends with the current User prompt.
  - Raised `max_tokens` from `180` to `512` in `query_openjarvis_model`, preventing responses from being truncated mid-sentence during complex or technical explanations.
  - Added anti-looping conversational grounding to `get_live_system_context()`.

### Added
- **Full Speech Interruption / Barge-in Support (`speak`)**:
  - Upgraded TTS output player from synchronous blocking to interruptible asynchronous streaming (`speak(response, stream=stream, wake=wake)`).
  - Continuously monitors the microphone in real-time during speech output using `openWakeWord` (`hey_jarvis_v0.1` threshold `0.38`) and touch/remote triggers (`/tmp/jarvis_trigger`).
  - Saying *"Hey Jarvis"* while Jarvis is speaking immediately terminates playback in `<10ms`, flushes PipeWire audio buffers, plays the listening earcon, and directly begins capturing the user's interruption or follow-up command.
- **Autonomous Network Monitoring & Self-Healing Watchdog**:
  - Implemented `get_network_health()` in `hardware_control.py`: audits LAN default gateway ping, WAN ping to `1.1.1.1`, DNS resolution against `google.com`, Wi-Fi SSID/signal quality/bitrate via `nmcli`, and Tailscale mesh status.
  - Implemented `repair_network_connection()`: automatically flushes systemd DNS cache (`resolvectl flush-caches`), restarts `NetworkManager`, and reconnects `tailscaled`.
  - Configured passwordless sudo privileges for network maintenance utilities (`systemctl`, `resolvectl`, `nmcli`, `ip`, `tailscale`) on `company-server`.
  - Added background daemon thread in `jarvis_always_on.py` monitoring WAN connectivity every 3 minutes, automatically executing self-healing if connection drops.
- **Gmail & Email Integration**:
  - Added `check_emails()`, `create_email_draft()`, and `send_email()` in `hardware_control.py`.
  - Generates direct 1-click Gmail web compose URLs (`https://mail.google.com/mail/?view=cm&fs=1...`) and stores drafts in `/srv/company-storage/openjarvis/email_drafts/`.
  - Added IMAP inbox support via `~/.openjarvis/email.json`.
- **Active Application Context Awareness**:
  - Implemented `get_active_application_context()`: inspects active foreground processes and applications, injecting style hints (email format, chat bullets, technical code blocks) into the dynamic LLM system prompt.
- **MCP Server Extended to 47 Native Tools**:
  - Registered 6 new tools in `scripts/jarvis_mcp_server.py`: `get_network_health`, `repair_network_connection`, `check_emails`, `create_email_draft`, `send_email`, and `get_active_application_context`.

## [2026-11-22] - Neural Silero VAD Voice Isolation, Extended Conversational Listening, Ad-Free Video & Night Clock View Control

### Added & Improved
- **Neural Silero VAD Voice Isolation & Background Noise Filter**:
  - Replaced crude RMS energy thresholding in `record_smart_command()` with ONNX-accelerated neural Silero VAD (`VAD_VOICE_THRESHOLD = 0.35`).
  - Tested ambient room noise floor registering `< 0.08` VAD probability, while human voice scores `> 0.50` (typically `> 0.90`), achieving complete immunity to fan hum, keyboard clatter, and distant room noise.
  - **Generous Conversational Listening Timing**:
    - **Initial Wait Timeout (`4.5s`)**: Jarvis patiently waits up to 4.5 seconds after chime playback for the user to begin speaking, eliminating rushed starts.
    - **Natural Speech Pause Window (`1.6s`)**: Replaced the abrupt 0.85s cutoff with a natural 1.6-second conversational pause, allowing the user to pause, breathe, or think between clauses without being cut off mid-sentence.
    - **Maximum Command Duration (`15.0s`)**: Accommodates long, complex multi-sentence requests and dictations.
  - **Eliminated Pre-Roll Buffer Poisoning**:
    - Identified that when wake-word ducked active music, the circular audio ring buffer retained loud music frames (~2500 RMS), artificially skewing dynamic speech thresholds and causing legitimate speech to be dropped.
    - Trimmed pre-roll to the last 3 chunks (~240ms) and decoupled speech detection to neural VAD probabilities.
  - **Dual-Stage Noise Suppression in Faster-Whisper**:
    - Enabled `vad_filter=True` in Faster-Whisper, filtering out acoustic non-speech artifacts before transformer processing.

- **Night Clock Display View Control (`set_night_clock_view`)**:
  - Connected voice intents (*"switch to calendar"*, *"show calendar"*, *"switch to clock"*, *"show clock"*) directly to the Night Clock carousel API (`http://127.0.0.1:8088/api/view?view=calendar|clock`).
  - Added phonetic matching accommodating STT acoustic transcriptions (e.g., *"switch to carender"*).

- **Fullscreen Ad-Free Video Playback on Display (`play_video`)**:
  - Implemented `play_video(query)` in `hardware_control.py` to play any YouTube video fullscreen on the server display with Intel UHD 620 GPU hardware acceleration (`--hwdec=auto-safe`, `--vo=gpu,dmabuf-wayland,wayland`).
  - **Zero Commercial Ads**: `yt-dlp` extracts raw video streams directly from GoogleVideo, bypassing browser ad-injection scripts completely (no 30s unskippables, no banner popups, and no countdowns).
  - **SponsorBlock Integration**: Configured `--ytdl-raw-options="sponsorblock-remove=all"` to automatically strip out in-video sponsor segments, channel promos, and intros without requiring manual skipping.
  - **Auto-Close on Completion**: Configured `--keep-open=no`, automatically closing the player window the instant the video finishes and cleanly restoring the Night Clock display.
  - **Mid-Playback Voice Control**: Voice commands (*"close video"*, *"stop video"*, *"close"*, *"stop"*, *"pause video"*, *"resume video"*) allow instant termination or pausing at any moment.
  - **Audio vs. Video Mode Distinction**: Ambient queries (*"play music"*, *"play lofi"*, *"play jazz"*, *"play song <name>"*) stream background audio with the Night Clock visualizer, while visual queries (*"play video <name>"*, *"watch <name>"*, *"play <name>"*) open fullscreen video.
- **MCP Server Extended to 41 Native Tools**:
  - Registered `play_video` and `close_video` tools in `scripts/jarvis_mcp_server.py` for remote control via OpenJarvis web UI.
- **YouTube & Multi-Source Dynamic Song Search Engine via `yt-dlp`**:
  - Upgraded system `yt-dlp` to `2026.10.26` and symlinked to `/usr/local/bin/yt-dlp`.
  - Upgraded `play_music(query)` to support arbitrary track, artist, and genre queries (e.g., *"play Bohemian Rhapsody"*, *"play Starboy by The Weeknd"*, *"can you play Shape of You"*).
  - Searches and streams best-audio direct from YouTube via `mpv --no-video ytdl://ytsearch1:<query>`, automatically publishing live track metadata and album art to MPRIS D-Bus.
  - Synchronized with Night Clock HUD (`http://localhost:8088/`), dynamically displaying real track names and driving the live audio spectrum visualizer (`.vz`).
- **Instant Music Interruption & Acoustic Wake Word Ducking**:
  - Implemented dynamic wake threshold in `jarvis_always_on.py`: automatically lowers threshold from `0.58` to `0.44` while background music is active, allowing openWakeWord to detect "Hey Jarvis" cleanly over speaker output.
  - Zero-latency pause: the instant "Hey Jarvis" or screen/remote trigger is detected, `pause_music()` instantly freezes playback (<35ms) and flushes PipeWire audio buffers before playing `jarvis_listen.wav`.
  - Faster-Whisper captures clean speech in dead room silence with zero music bleeding.
  - Smart Assistant Resume: if the user asks a non-music question (e.g., *"What time is it?"*, *"What's the weather?"*), Jarvis speaks the answer and smoothly resumes the track from where it paused. Saying *"stop"* or *"stop music"* halts playback permanently.

### Fixed
- **OpenJarvis Web UI `/dashboard` Routing Discrepancy**:
  - Identified conflict between legacy raw HTML endpoint `@dashboard_router.get("/dashboard")` in `openjarvis/server/dashboard.py` ("Savings Dashboard") and the React SPA router `<Route path="dashboard" element={<DashboardPage />} />`.
  - Direct HTTP GET requests and browser refreshes on `http://100.86.58.47:8000/dashboard` were intercepted by FastAPI, rendering legacy HTML rather than the modern Vite+React SPA.
  - Relocated the legacy route to `/savings-legacy`, allowing `/dashboard` to pass through to `spa_catch_all` in `app.py`. Both `http://100.86.58.47:8000/` and `/dashboard` now cleanly serve the unified React SPA `index.html` with zero routing desynchronization.

### Added
- **Sharad Bhandari Developer Identity & Persona Grounding**:
  - Researched and authored comprehensive developer profiles for Sharad Bhandari (GitHub: `SharadS28N`, Portfolio: `https://sharadb.com.np/`, `Portfolio-V2`):
    - `/home/aamps/.openjarvis/USER.md`: Professional biography, technical stack (Python, FastAPI, Next.js 15, React 19, TypeScript, Edge AI), education (BSc Hons Computing with AI, Softwarica / Coventry University), and major projects.
    - `/home/aamps/.openjarvis/SOUL.md`: Assistant persona, unwavering creator loyalty to Sharad Bhandari, and authoritative, direct communication guidelines.
    - `/home/aamps/.openjarvis/MEMORY.md`: Living topology of hardware, network, systemd services, and AI models.
  - Added `get_developer_profile()` to `hardware_control.py` and fast-path intent matching for *"who made you"*, *"who is your developer"*, and *"tell me about sharad bhandari"*.
  - Verified OpenJarvis `/v1/chat/completions` API automatically injects these profiles and correctly answers developer inquiries with zero hallucinations.
- **Native Music Playback & Night Clock Audio Spectrum Visualizer**:
  - Integrated native `mpv` background audio player with `mpv-mpris` D-Bus integration for zero-overhead streaming.
  - Curated high-fidelity audio streams: Lofi Chill Beats Radio and Classic Jazz Radio.
  - Voice commands and fast intents: "play music", "play lofi", "stop music", "pause music", "resume music", "what is playing".
  - Synchronized playback state with Night Clock HUD (`http://localhost:8088/`), activating the Now Playing card (`#mwrap`) and live audio spectrum visualizer (`.vz`).
- **MCP Server Extended to 39 Native Tools**:
  - Added 8 new tools to `scripts/jarvis_mcp_server.py`: `get_developer_profile`, `play_music`, `pause_music`, `stop_music`, `resume_music`, `next_track`, `previous_track`, and `get_now_playing`.
- **Ollama Moondream Vision Model Deployment**:
  - Pulled and verified `moondream:latest` (1.7 GB) in local Ollama service, complementing OpenRouter Gemini 2.5 Flash for hybrid offline/cloud vision analysis.

---

## [2026-11-21] - Permanent Self-Trigger Acoustic Loop Elimination, Siri Ultra Vision & Extended Intelligence Suite

### Fixed
- **Acoustic Feedback Self-Trigger Infinite Loop**:
  - Identified that speaker output during TTS speech accumulated in the `sounddevice.InputStream` PortAudio buffer while the main thread was blocked playing audio.
  - After speech completion, the buffered speaker reverberation was read by openWakeWord, where the `alexa_v0.1` model triggered false wake alarms on phonemes in words like "briefing", "for you", and "trip", creating a continuous self-reinforcing acoustic loop.
  - Eliminated `alexa_v0.1` completely, strictly loading only `hey_jarvis_v0.1.onnx`.
  - Elevated wake threshold from `0.38` to `0.58` for crisp, reliable activation without false alarms.
  - Implemented `flush_audio_stream()` to read out and discard all pending audio frames buffered during speech.
  - Added explicit `wake.reset()` calls to clear openWakeWord's recurrent hidden states post-TTS.
  - Enforced a 1.2-second post-speech settling cooldown before re-arming the wake detector.
  - Added Faster-Whisper hallucination filter to discard empty strings, `[Music]`, `[Silence]`, `Thank you`, and single-word noise artifacts without querying LLMs or speaking.

### Added
- **Dedicated Standby / Sleep / Mute Mode**:
  - Intercepts commands such as "Hey Jarvis go to sleep", "sleep", "go offline", "be quiet", "stand down", "stop listening", and "shut down" in `execute_quick_intent()`.
  - Spoken confirmation: *"Going to standby mode. Tap the screen or say 'Hey Jarvis wake up' when you need me."*
  - Transitions into dormant state (`is_sleeping = True`), ignoring ambient speech and only resuming upon explicit wake phrase ("Hey Jarvis wake up") or touchscreen tap (`/tmp/jarvis_trigger`).
- **Siri Ultra Multimodal Vision Suite**:
  - **On-Screen Awareness**: "What's on my screen?" / "Read my screen" captures desktop display via `gnome-screenshot` and uses multimodal vision (local `moondream` / cloud Gemini 2.5 Flash via OpenRouter) to deliver a concise 1-2 sentence description of open windows and active interfaces.
  - **Visual Search (Webcam)**: "What do you see?" / "Look at this" captures a frame from HP Wide Vision HD webcam (`/dev/video0`) via `ffmpeg` and describes objects, persons, or scene in front of the server laptop.
- **Full Modern Voice Assistant Capabilities (Siri Ultra Parity)**:
  - **Communication & Messaging**:
    - `send_message(recipient, text)`: Logs to `/srv/company-storage/data/messages.json` and displays desktop notification via `notify-send`.
    - `read_messages()`: Reads recent incoming messages aloud.
    - `broadcast_announcement(message)`: Triggers alert chime, broadcasts speech across speakers, and displays flashing alert badge on the Night Clock HUD.
  - **Schedule, Reminders & Organization**:
    - Persistent SQLite database `/srv/company-storage/data/jarvis_tasks.db` storing reminders and to-dos.
    - "Remind me to [task] at [time]", "What are my reminders?", "Clear reminders".
    - "Add [item] to my to-do/shopping list", "What is on my to-do list?", "Mark [item] as done", "Clear to-dos".
    - Quick Voice Notes: "Take a note: [content]" saves timestamped markdown to `/srv/company-storage/notes/` and reads them aloud on request.
  - **Device & System Control**:
    - Wi-Fi and Bluetooth status check (`nmcli`, `bluetoothctl`).
    - Do Not Disturb mode toggle (`toggle_dnd()`).
    - System health check: CPU thermals, battery %, RAM usage, and disk capacity.
    - File search: "Find file [name]" searches `/srv/company-storage/`.
    - Media playback control: "Play", "Pause", "Next", "Previous" via `playerctl`.
  - **Information & Daily Utilities**:
    - Safe mathematical expression evaluation and percentage calculation.
    - Currency conversion: USD, EUR, GBP, INR to NPR (Nepalese Rupee).
    - Unit conversion: Celsius <-> Fahrenheit, kg <-> lbs, km <-> miles.
    - Kathmandu live weather and air quality via Open-Meteo API.
  - **Routines & Shortcuts**:
    - "Good morning routine": Kathmandu weather, date/time, battery/thermal health, active reminders and to-do count.
    - "Good night routine": Screen dimmed to 5%, volume set to 25%, Do Not Disturb enabled.
    - "Focus mode routine": Screen dimmed to 30%, volume to 30%, Do Not Disturb enabled.
- **Model Context Protocol (MCP) Server 3.0**:
  - Expanded `jarvis_mcp_server.py` with 17 native tools to 31 tools exposing all vision, tasks, reminders, messaging, and system telemetry to OpenJarvis Web UI.

---

## [2026-11-20] - Audio Playback Pipeline Fix, Hardware Unmute & Single-Turn Direct Response (No Follow-Ups)

### Fixed
- **ALSA Hardware Master & Speaker Muting**:
  - Identified that ALSA Mixer `Master` playback switch was `[off]` (hardware muted) and PipeWire sink was `[vol: 1.00 MUTED]`, blocking all audio output through the laptop's physical speakers.
  - Added automatic unmuting logic in `ensure_audio_unmuted()`, `set_volume()`, and `control_laptop_media()` to guarantee that `Master`, `Speaker`, and `@DEFAULT_AUDIO_SINK@` are unmuted whenever speech or chimes play.
  - Persisted unmuted mixer state to `/var/lib/alsa/asound.state` with `alsactl store`.
- **Low-Latency PipeWire Native Speech & Chime Playback**:
  - Replaced `ffplay` audio execution with native PipeWire `pw-play` for both TTS and earcon chimes (`jarvis_listen.wav`, `jarvis_ack.wav`, `jarvis_done.wav`, `jarvis_alarm.wav`).
  - Added `Environment=XDG_RUNTIME_DIR=/run/user/1000` to `~/.config/systemd/user/jarvis-voice.service`.

### Changed
- **Removed Continuous Follow-Up Window & Unsolicited Prompts**:
  - Removed the continuous 6.0-second follow-up listening loop (`Listening for follow-up prompt...`) from `run_conversation_mode()`. Jarvis now delivers the answer, plays the gentle completion chime, and immediately returns to standing by for the wake word.
  - Added strict directive in `get_live_system_context()` forbidding the LLM (Gemini, OpenRouter, Ollama) from adding unsolicited follow-up questions (e.g. *"Is there anything else I can help you with?"*), keeping answers clean, authoritative, and direct.

---

## [2026-11-20] - Night Clock Floating HUD Relocation, Firefox Kiosk Profile Hygiene & Instant Touch-to-Wake

### Added
- **Global Floating Jarvis Assistant Capsule Across All Slides**:
  - Relocated `#jarvis-hud` from inside `#slide-clock` to a persistent floating layer outside `#slider-viewport` (`position: fixed; bottom: 36px; left: 50%; transform: translateX(-50%); z-index: 100`).
  - The champagne gold assistant capsule (`JARVIS · STANDBY`) is now persistently visible and accessible on **both** the Clock slide and the Calendar slide.
  - Positioned the frosted-glass response card (`#jarvis-details`) directly above the capsule (`bottom: 84px`), allowing long answers and query details to expand smoothly upwards without shifting or disrupting the Clock, Date, Weather, or Music visualizer layout.
- **Instant Touch-to-Wake Feedback**:
  - Updated `#jarvis-pill.onclick` with instant optimistic UI state transition to `LISTENING...` on touch/click before triggering `POST /api/assistant/trigger`, providing zero-latency visual confirmation to the user.

### Fixed
- **Firefox Kiosk Stale Session & Multi-Tab Restoration**:
  - Discovered that Firefox ESR in kiosk mode was restoring old cached session tabs from `sessionstore-backups/recovery.jsonlz4` (showing the 3-day-old "Night Clock" tab rather than the updated display).
  - Purged all stale `sessionstore*` files and profile cache in `/home/aamps/.config/mozilla/firefox/icceihco.default-esr/`.
  - Configured `user.js` in the profile to strictly disable session crash recovery and disk caching:
    - `browser.sessionstore.resume_from_crash = false`
    - `browser.sessionstore.enabled = false`
    - `browser.cache.disk.enable = false`
    - `browser.cache.memory.enable = false`
    - `browser.startup.homepage = "http://localhost:8088/"`
  - Streamlined autostart by configuring `/home/aamps/.config/autostart/night-clock.desktop` to invoke `systemctl --user start clock-kiosk.service`, eliminating competing unmanaged browser instances.
- **BrokenPipe Handling in Clock Dashboard Server**:
  - Added graceful exception suppression for client socket disconnects (`BrokenPipeError`, `ConnectionResetError`) in `server.py` `send_json`.

---

## [2026-11-20] - Night Clock Visual Assistant Integration (EchoMuse / Luna UX), Real-Time SSE Stream, Multi-Wake & Ecosystem Parity

### Added
- **Night Clock Visual Assistant HUD & Animated Voice Orb (EchoMuse / Luna Architecture)**:
  - Integrated luxury interactive assistant HUD (`#jarvis-hud`) directly into the Night Clock kiosk (`http://localhost:8088` on physical laptop screen) matching obsidian (`#050505`) and champagne gold (`#c2b7a3`) styling:
    - **Mic Mode (Standby)**: Floating hairline pill with breathing halo (`JARVIS · STANDBY`). Tappable from laptop touchscreen or mouse to immediately wake Jarvis.
    - **Listening Mode**: Smoothly expands into an animated voice orb with dynamic equalizer wave bars dancing to speech, labeled `LISTENING...`.
    - **Thinking Mode**: Hypnotic rotating gradient ring with label `THINKING...` and recognized user query card (`Query: "..."`).
    - **Speaking Mode**: Oscillating voice output waves, status `SPEAKING · JARVIS`, AI model badge (`GEMINI CLOUD` / `QWEN LOCAL`), and full answer text displayed in a high-legibility frosted-glass HUD card so answers can be read while heard.
    - **Linger & Graceful Return**: 3.5s reading linger after speech ends before smoothly collapsing back to minimal idle mic mode.
    - **Continuous Conversation Follow-Up**: Stays illuminated with badge `READY FOR FOLLOW-UP (6s)` during the 6s window.
    - **Timer / Alarm Alert Mode**: Flashing amber alarm card `⏰ TIMER FINISHED: {label}` when timers expire.
- **Server-Sent Events (SSE) Real-Time Broadcast on Port 8088**:
  - Implemented `GET /api/assistant/events` streaming state changes with 0ms latency to connected displays.
  - Implemented `POST /api/assistant/trigger` enabling touchscreen tap-to-talk from screen or phone remote.
  - Added deadlock-safe reentrant lock (`threading.RLock()`) and auto-idle watchdog daemon in `server.py`.
- **Mobile Pocket Controller Remote (`remote.html`) Integration**:
  - Added "JARVIS PERSONAL ASSISTANT" card with live LED status indicator, active query/response display, and "🎙️ WAKE JARVIS" button for instant remote voice activation.
- **Pure Ecosystem Synchronization (Night Clock $\longleftrightarrow$ Personal Voice $\longleftrightarrow$ OpenJarvis)**:
  - Both Voice turns and OpenJarvis Web UI queries (`http://100.86.58.47:8000/`) now broadcast to the Night Clock screen in real time.
  - All interactions persist chronologically to `/home/aamps/.openjarvis/sessions.db` under the shared `voice-master` session.
- **Multi-Wake Word & Invocation Prefix Stripping**:
  - Loaded both `hey_jarvis_v0.1` and `alexa_v0.1` in openWakeWord.
  - Added automatic regex cleaning for prefixes like "Hey Jarvis", "Hey Aamps", "Jarvis", "Aamps", and "Alexa".

### Fixed
- **OpenJarvis Agent Route UnboundLocalError (`UsageInfo`)**:
  - Fixed local scope shadowing in `routes.py` where inner imports inside fast-path blocks shadowed the global `UsageInfo` class, enabling flawless multi-turn streaming for Google Gemini Cloud.

---

## [2026-11-19] - Full Siri/Cortana/Google Assistant Parity: Web UI & Voice Seamless Integration, Timers & Real-Time Web Search

### Added
- **Full Parity Between Web UI (`http://100.86.58.47:8000/`) and Laptop Voice Assistant ("Hey Jarvis")**:
  - Wired fast-path intent execution directly into OpenJarvis server routes (`_handle_stream`, `_handle_agent_stream`, and `_handle_direct`).
  - Web UI chat queries now execute hardware actions with sub-10ms response time:
    - *"Set volume to 82"* $\rightarrow$ Changes speaker volume on laptop in 11ms and confirms in Web UI chat.
    - *"What is the battery status"* $\rightarrow$ Reads hardware power state and returns in 7ms.
    - *"What is the temperature of the laptop"* $\rightarrow$ Reads CPU thermals and responds in 8ms.
    - *"Set a timer for 5 minutes"* $\rightarrow$ Starts persistent timer and logs alert in real time.
    - *"Turn off / on screen"* $\rightarrow$ Changes laptop backlight immediately.
    - *"Switch to clock / weather / dashboard"* $\rightarrow$ Controls fullscreen HDMI kiosk display.
- **Persistent Timers & Alarms Engine**:
  - Implemented `set_timer()`, `set_alarm()`, `list_timers()`, and `cancel_timer()` in `hardware_control.py`.
  - Active alerts persist to `/srv/company-storage/openjarvis/timers.json`.
  - Background daemon thread running inside `jarvis-voice.service` monitors timers every 1 second:
    - On expiry: plays `jarvis_alarm.wav` earcon, speaks audible alert *"Timer alert: Your timer for {label} has expired"* over laptop speakers, and pushes a notification into `sessions.db` so it displays in the Web UI.
- **Keyless Live Internet Surfing & Web Search**:
  - Integrated `search_web()` via `ddgs` (DuckDuckGo Search) and Wikipedia/DDG instant answers into `hardware_control.py` and `jarvis_mcp_server.py`.
  - When asked *"search the web for X"* or *"look up X on the internet"*, Jarvis retrieves real-time facts, summaries, and source URLs, and speaks the summary.
- **17 Native Model Context Protocol (MCP) Tools**:
  - Expanded `jarvis_mcp_server.py` to 17 tools: `get_morning_briefing`, `get_server_status`, `get_weather_kathmandu`, `get_cctv_status`, `set_volume`, `get_volume`, `mute_volume`, `unmute_volume`, `set_screen_brightness`, `get_screen_brightness`, `get_battery_status`, `get_thermal_status`, `set_night_clock_view`, `search_web`, `set_timer`, `set_alarm`, `list_timers`, `cancel_timer`.
- **New Sound Earcon (`jarvis_alarm.wav`)**:
  - Synthesized upbeat triple-chime alarm ($A_5 \rightarrow C_6 \rightarrow E_6$) for timer and alarm alerts.
- **Dynamic Audio Device Auto-Discovery**:
  - Patched `jarvis_always_on.py` to set `XDG_RUNTIME_DIR=/run/user/1000` before initializing `sounddevice`/PortAudio, with automatic fallback discovery between PipeWire (device 12) and raw ALSA (device 0).

---

## [2026-11-19] - Smart Assistant Sound Effects (Cortana/Google Home UX), Hardware Controls Suite & OpenJarvis Session Sync

### Added
- **Audio Earcons & Chimes (Cortana / Google Home / Alexa Architecture)**:
  - Synthesized 3 harmonic sinusoidal audio chimes with smooth ADSR envelopes in `/srv/company-storage/openjarvis/sounds/`:
    - `jarvis_listen.wav`: Ascending 2-tone earcon (E5 659 Hz -> A5 880 Hz, 340 ms) providing instant audio feedback on "Hey Jarvis" detection (<10 ms latency via `pw-play`).
    - `jarvis_ack.wav`: Soft single-tone acknowledgement (G5 784 Hz, 150 ms) confirming speech capture ended and inference started.
    - `jarvis_done.wav`: Descending gentle chime (G5 784 Hz -> C5 523 Hz, 280 ms) signaling completion of conversation cycle and return to standby.
- **Hardware & Device Controls Suite (Native & Fast-Path)**:
  - Built `/srv/company-storage/openjarvis/src/scripts/hardware_control.py` providing zero-dependency, ultra-fast (<5 ms) system control:
    - **Master Volume**: `get_volume()`, `set_volume(pct)`, `mute_volume()`, `unmute_volume()` via ALSA (`amixer`) and PipeWire/WirePlumber (`wpctl @DEFAULT_AUDIO_SINK@`).
    - **Display Brightness**: `get_brightness()`, `set_brightness(pct)`, `screen_off()`, `screen_on()` via `brightnessctl`.
    - **Power & Battery**: `get_battery_status()` reading `/sys/class/power_supply/BAT0/capacity` and `status`.
    - **CPU Thermals**: `get_thermal_status()` reading `/sys/class/thermal/thermal_zone0/temp`.
    - **Night Clock Kiosk Display**: `set_night_clock_view(mode)` switching between clock, weather, and dashboard views via `http://localhost:8088/api/view`.
    - **Environmental Context**: `get_weather_kathmandu()`, `get_cctv_status()`, and `get_morning_briefing()`.
  - Expanded `jarvis_mcp_server.py` to 13 native Model Context Protocol (MCP) tools over JSON-RPC stdio transport.
- **Unified Voice Assistant & OpenJarvis Web UI Synchronization**:
  - Implemented `sync_to_openjarvis_session(user_text, assistant_text, channel="voice")` in `hardware_control.py` writing directly to `/home/aamps/.openjarvis/sessions.db`.
  - Fixed `/v1/sessions` API endpoint in OpenJarvis by introducing a backward-compatible `store.py` shim and adding `to_dict()`, `get()`, and `recent()` methods on `SessionStore`.
  - Every voice turn now appears in real time under `/v1/sessions` and inside the OpenJarvis web UI.
- **Workspace Architecture & Cleanup**:
  - Organized `d:\Code\Projects\Aamps-AI-File` into clean, modular directories (`scripts/`, `config/`, `services/`, `diagnostics/`, `sounds/`).

---

## [2026-11-19] - Voice Wake-Word Hardware Fix, Morning Briefing & MCP Integration

### Fixed
- **Microphone Saturation & Wake-Word Non-Response**:
  - Calibrated ALSA mixer: `Internal Mic Boost` set to 1 (+10 dB) and `Capture` set to 45 (+16.5 dB). Noise floor dropped from 9,511 RMS to 536 RMS, restoring acoustic headroom. Persisted via `alsactl store`.
  - Tuned `WAKE_THRESHOLD` to `0.38` and `ENERGY_THRESHOLD` to `750.0`.
- **OpenJarvis Tool Call Validation Crash (HTTP 400)**:
  - Fixed empty tool call names and sanitized orphaned tool call IDs when routing through OpenRouter/OpenAI.
- **Trace Persistence Crash on Binary Data (HTTP 500)**:
  - Added `default=str` serialization across all `json.dumps()` calls in `store.py`.

---

## [2026-11-19] - API Docs Access & Browser Authentication Fix

### Fixed
- **FastAPI Documentation 401 Gating**:
  - Exempted `/docs`, `/redoc`, and `/openapi.json` from mandatory header checks in `auth_middleware.py`.
  - Added query parameter token support (`?api_key=<key>`) alongside `Authorization: Bearer <key>`.

---

## [2026-11-19] - AI Infrastructure: Multi-Tier Intelligence & Free Cloud/Local Models

### Added
- **Google Gemini Integration**: Integrated `google-genai` SDK with `gemini-3.5-flash-lite`, `gemini-3.5-flash`, and `gemini-3.8-flash`.
- **Qwen Local Model Upgrade**: Deployed `qwen2.5:1.5b` (986 MB) and `qwen2.5:0.5b` (397 MB) to local Ollama.
- **OpenRouter Free Models Catalog**: Integrated routing for `openrouter/auto` and free model catalog.
- **Jarvis Always-On 3-Tier Failover Engine**: Primary Google Gemini -> OpenRouter -> Local Ollama.

---

## [2026-11-19] - Comprehensive Infrastructure Upgrade & Optimization

### Added
- Central documentation in `/srv/company-storage/server-docs/`.
- Automated daily backup system (`company-backup.timer` at 03:00 AM).
- Fullscreen night clock dashboard service (`clock-server.service` on port 8088).
- CCTV WebRTC streaming via MediaMTX (0% idle CPU).
