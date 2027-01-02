#!/usr/bin/env python3
"""Jarvis System MCP Server (Extended Siri Ultra Suite).
Provides Model Context Protocol (MCP) JSON-RPC 2.0 stdio tools for home server diagnostics,
hardware control (volume, brightness, battery, thermals), timers & alarms, vision awareness
(screen and camera view), reminders, to-do lists, voice notes, messaging, announcements, and briefings.
"""

import sys
import json
import os
import shutil
import subprocess
import urllib.request
from datetime import datetime, timezone, timedelta

# Ensure scripts directory is on sys.path
SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import hardware_control as hc

TOOLS = [
    {
        "name": "get_morning_briefing",
        "description": "Fetch real-time morning briefing summary combining local time, weather in Kathmandu, server resource metrics, and container states.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "get_server_status",
        "description": "Get detailed system telemetry: CPU load average, available RAM, disk storage, and Docker container health.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "get_system_health",
        "description": "Get CPU thermal temperature, RAM usage, storage percentage, and battery capacity.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "get_weather_kathmandu",
        "description": "Get live Kathmandu weather conditions, temperature in Celsius, and humidity.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "get_cctv_status",
        "description": "Check MediaMTX RTSP/WebRTC CCTV video server status and active streams.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "describe_current_screen",
        "description": "Capture current desktop screen and summarize what is displayed using multimodal vision.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "describe_camera_view",
        "description": "Capture live snapshot from HP Wide Vision webcam (/dev/video0) and describe what is visible.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "take_screenshot",
        "description": "Capture full desktop screen and save to /srv/company-storage/screenshots/.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "set_volume",
        "description": "Set master speaker audio volume percentage (0 to 100).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "percent": {"type": "integer", "description": "Volume percentage between 0 and 100"}
            },
            "required": ["percent"]
        }
    },
    {
        "name": "get_volume",
        "description": "Get current audio volume percentage.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "mute_volume",
        "description": "Mute speaker audio output.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "unmute_volume",
        "description": "Unmute speaker audio output.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "set_screen_brightness",
        "description": "Set laptop display backlight brightness percentage (0 to 100).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "percent": {"type": "integer", "description": "Brightness percentage from 0 to 100"}
            },
            "required": ["percent"]
        }
    },
    {
        "name": "get_screen_brightness",
        "description": "Get current laptop screen brightness percentage.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "get_battery_status",
        "description": "Get laptop battery charge percentage and charging status.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "get_thermal_status",
        "description": "Get CPU thermal temperature in degrees Celsius.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "set_night_clock_view",
        "description": "Switch fullscreen night clock kiosk display view ('clock', 'calendar', 'commandroom', 'telemetry').",
        "inputSchema": {
            "type": "object",
            "properties": {
                "view": {"type": "string", "enum": ["clock", "calendar", "commandroom", "telemetry"], "description": "View name to display"}
            },
            "required": ["view"]
        }
    },
    {
        "name": "project_on_screen",
        "description": "Project a prominent structured visual overlay card (title, body, optional QR URL) onto the main Night Clock / Stage projector screen.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Headline to display on screen"},
                "body": {"type": "string", "description": "Detailed text or bullet points to display cleanly"},
                "qr_url": {"type": "string", "description": "Optional URL to render as a live scannable QR code on the card"}
            },
            "required": ["title", "body"]
        }
    },
    {
        "name": "command_room_action",
        "description": "Control The Softwarica Command Room 3-Act showcase ('WELCOME_ALL', 'START_ACT1', 'VOTE', 'UNLOCK_VAULT', 'NEXT_HOP', 'TAMPER_ALERT', 'REJECT_BAD_BLOCK', 'SQUAD_HIJACK', 'RESET').",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "description": "Showcase action to execute"},
                "squad": {"type": "string", "description": "Optional squad ID (squad1..squad4) for SQUAD_HIJACK"},
                "count": {"type": "integer", "description": "Optional vote increment for VOTE"},
                "message": {"type": "string", "description": "Optional custom PA message"}
            },
            "required": ["action"]
        }
    },
    {
        "name": "get_command_room_state",
        "description": "Get current Softwarica Command Room live showcase state, P2P blockchain consensus count, peer nodes, and ESP32 IoT relay telemetry.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "search_web",
        "description": "Search the live web for real-time facts, current events, and news.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query or question"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "set_timer",
        "description": "Set a countdown timer for a given number of seconds with an audible alert on expiry.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "seconds": {"type": "integer", "description": "Duration in seconds"},
                "label": {"type": "string", "description": "Optional timer name"}
            },
            "required": ["seconds"]
        }
    },
    {
        "name": "set_alarm",
        "description": "Set an alarm for a specific time of day (e.g. '7:00 AM' or '19:30').",
        "inputSchema": {
            "type": "object",
            "properties": {
                "time_str": {"type": "string", "description": "Time string e.g. '7:00 AM' or '18:30'"},
                "label": {"type": "string", "description": "Optional alarm label"}
            },
            "required": ["time_str"]
        }
    },
    {
        "name": "list_timers",
        "description": "List all active countdown timers and alarms.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "cancel_timer",
        "description": "Cancel active timers or alarms.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "label": {"type": "string", "description": "Optional label to cancel"}
            },
            "required": []
        }
    },
    {
        "name": "add_reminder",
        "description": "Add a task reminder with optional due time to SQLite database.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task": {"type": "string", "description": "Reminder task description"},
                "due_time": {"type": "string", "description": "Optional due time string"}
            },
            "required": ["task"]
        }
    },
    {
        "name": "list_reminders",
        "description": "List all active reminders from database.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "add_todo",
        "description": "Add an item to the persistent to-do list.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "item": {"type": "string", "description": "To-do item"}
            },
            "required": ["item"]
        }
    },
    {
        "name": "list_todos",
        "description": "List all pending to-dos.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "complete_todo",
        "description": "Mark a to-do item as done.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "item": {"type": "string", "description": "Item description or keyword"}
            },
            "required": ["item"]
        }
    },
    {
        "name": "save_voice_note",
        "description": "Save note content to markdown files.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "content": {"type": "string", "description": "Note content to save"}
            },
            "required": ["content"]
        }
    },
    {
        "name": "list_notes",
        "description": "List recent saved notes.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "send_message",
        "description": "Send a text message and display a desktop alert.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "recipient": {"type": "string", "description": "Recipient name"},
                "message": {"type": "string", "description": "Message content"}
            },
            "required": ["recipient", "message"]
        }
    },
    {
        "name": "broadcast_announcement",
        "description": "Play alert sound and speak announcement across all speakers.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "message": {"type": "string", "description": "Announcement text"}
            },
            "required": ["message"]
        }
    },
    {
        "name": "get_developer_profile",
        "description": "Get verified background, education, tech stack, and achievements of developer Sharad Bhandari.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "play_video",
        "description": "Play a YouTube video or stream fullscreen on the server display with hardware acceleration, auto-close at end, and built-in ad blocking.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Video title, topic, or YouTube URL to play on the display"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "close_video",
        "description": "Close the active video window and return to the Night Clock dashboard.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "play_music",
        "description": "Search and play any song on YouTube via yt-dlp, or stream radio presets (lofi, jazz), with Night Clock visualizer sync.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Song title, artist, or genre (e.g. 'Bohemian Rhapsody', 'Starboy', 'lofi', 'jazz')"}
            },
            "required": []
        }
    },
    {
        "name": "pause_music",
        "description": "Pause currently playing music.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "stop_music",
        "description": "Stop music playback and close the player.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "resume_music",
        "description": "Resume paused music playback.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "next_track",
        "description": "Skip to the next track.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "previous_track",
        "description": "Return to previous track.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "get_now_playing",
        "description": "Get currently playing track title, artist, and playback status.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "get_network_health",
        "description": "Comprehensive network health audit: ping gateway, internet WAN latency, DNS resolution, Wi-Fi link quality, and Tailscale mesh status.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "repair_network_connection",
        "description": "Autonomously diagnose and repair network issues by flushing DNS cache, restarting NetworkManager, and reconnecting Tailscale.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "check_emails",
        "description": "Check unread or recent incoming emails via IMAP (Gmail or custom mail server) or view saved drafts.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "Number of emails to inspect (default 5)"}
            },
            "required": []
        }
    },
    {
        "name": "create_email_draft",
        "description": "Create, format, and save an email draft with direct 1-click web compose URL.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "to": {"type": "string", "description": "Recipient email address"},
                "subject": {"type": "string", "description": "Email subject line"},
                "body": {"type": "string", "description": "Formatted email body"}
            },
            "required": ["to", "subject", "body"]
        }
    },
    {
        "name": "send_email",
        "description": "Send an email immediately via configured SMTP server or save draft if unconfigured.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "to": {"type": "string", "description": "Recipient email address"},
                "subject": {"type": "string", "description": "Email subject line"},
                "body": {"type": "string", "description": "Email body content"}
            },
            "required": ["to", "subject", "body"]
        }
    },
    {
        "name": "configure_email",
        "description": "Configure or update user Gmail / IMAP / SMTP credentials for live inbox checking and email sending hands-free.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "email": {"type": "string", "description": "User email address e.g. user@gmail.com"},
                "app_password": {"type": "string", "description": "Google 16-character App Password"},
                "imap_server": {"type": "string", "description": "IMAP server hostname (default imap.gmail.com)"},
                "smtp_server": {"type": "string", "description": "SMTP server hostname (default smtp.gmail.com)"}
            },
            "required": ["email", "app_password"]
        }
    },
    {
        "name": "get_active_application_context",
        "description": "Inspect foreground desktop window, running processes, and active application context.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "get_family_directory",
        "description": "Retrieve family members, household contacts, and relationship records for Sharad Bhandari.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "relation_or_name": {"type": "string", "description": "Optional relation or name e.g. 'father', 'mother', 'sister', 'brother'"}
            },
            "required": []
        }
    },
    {
        "name": "update_family_member",
        "description": "Add or update a family member entry with relation, name, contact info, and notes.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "relation": {"type": "string", "description": "Relationship e.g. 'Father', 'Mother', 'Brother', 'Sister'"},
                "name": {"type": "string", "description": "Name of the family member"},
                "notes": {"type": "string", "description": "Optional notes or details"},
                "phone": {"type": "string", "description": "Optional phone number"},
                "email": {"type": "string", "description": "Optional email address"}
            },
            "required": ["relation", "name"]
        }
    },
    {
        "name": "dismiss_notifications",
        "description": "Dismiss active desktop GNOME notification banners and clear Jarvis screen overlays.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "launch_application",
        "description": "Launch a desktop application on the active GUI session (firefox, terminal, files, code, settings, etc.).",
        "inputSchema": {
            "type": "object",
            "properties": {"app_name": {"type": "string", "description": "Application name or binary"}},
            "required": ["app_name"]
        }
    },
    {
        "name": "close_application",
        "description": "Close a running desktop application safely without stopping Jarvis services.",
        "inputSchema": {
            "type": "object",
            "properties": {"app_name": {"type": "string", "description": "Application name or process pattern"}},
            "required": ["app_name"]
        }
    },
    {
        "name": "manage_service",
        "description": "Start, stop, restart, or inspect status of user or system systemd services.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "service": {"type": "string", "description": "Service name e.g. 'clock-server', 'openjarvis', 'docker'"},
                "action": {"type": "string", "description": "status | start | stop | restart"}
            },
            "required": ["service", "action"]
        }
    },
    {
        "name": "vision_guard_status",
        "description": "Get JARVIS OpenCV Vision Guard status (mode, motion %, owner match, phone camera URL).",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "vision_guard_toggle",
        "description": "Turn JARVIS Vision Guard ON or OFF (true shutdown when off) and optionally set phone camera URL.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "enabled": {"type": "boolean"},
                "source_type": {"type": "string", "description": "phone_url or laptop"},
                "source_url": {"type": "string", "description": "e.g. http://100.104.106.101:8080/shot.jpg"},
                "speak_alerts": {"type": "boolean"},
                "sensitivity": {"type": "string", "description": "low, medium, or high"}
            },
            "required": ["enabled"]
        }
    },
    {
        "name": "vision_guard_check",
        "description": "Capture and analyze one frame now with OpenCV + local moondream for person/object/motion detection.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "vision_ask_question",
        "description": "Use JARVIS Live Eyes (phone camera with laptop webcam fallback) to answer any real-time visual question (number of people, objects visible, closest object, what you are holding).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "speak": {"type": "boolean"}
            },
            "required": ["question"]
        }
    },
    {
        "name": "vision_guard_enroll_owner",
        "description": "Enroll the current camera view locally as the recognized owner reference.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "pilot_describe_screen",
        "description": "Capture current desktop screen locally and describe what is visible (privacy-first, local Ollama moondream).",
        "inputSchema": {"type": "object", "properties": {"question": {"type": "string"}}, "required": []}
    },
    {
        "name": "pilot_run_task",
        "description": "Run a safe Pilot Mode desktop automation sequence (refuses banking/password targets; stoppable anytime).",
        "inputSchema": {"type": "object", "properties": {"task": {"type": "string"}}, "required": ["task"]}
    },
    {
        "name": "pilot_stop",
        "description": "Immediately halt Pilot Mode execution.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "routine_create",
        "description": "Create a custom offline voice routine mapping a trigger phrase to sequential actions.",
        "inputSchema": {"type": "object", "properties": {"trigger": {"type": "string"}, "actions": {"type": "string"}}, "required": ["trigger", "actions"]}
    },
    {
        "name": "routine_list",
        "description": "List all saved custom voice routines.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "routine_run",
        "description": "Execute a saved custom voice routine by trigger phrase.",
        "inputSchema": {"type": "object", "properties": {"trigger": {"type": "string"}}, "required": ["trigger"]}
    },
    {
        "name": "routine_delete",
        "description": "Delete a saved custom voice routine by trigger phrase.",
        "inputSchema": {"type": "object", "properties": {"trigger": {"type": "string"}}, "required": ["trigger"]}
    },
    {
        "name": "calendar_list_events",
        "description": "List scheduled events from local JARVIS calendar.",
        "inputSchema": {"type": "object", "properties": {"limit": {"type": "integer"}}, "required": []}
    },
    {
        "name": "calendar_create_event",
        "description": "Create a new event/meeting in the local JARVIS calendar.",
        "inputSchema": {"type": "object", "properties": {"title": {"type": "string"}, "when": {"type": "string"}, "notes": {"type": "string"}}, "required": ["title", "when"]}
    },
    {
        "name": "calendar_update_event",
        "description": "Update an existing calendar event by ID.",
        "inputSchema": {"type": "object", "properties": {"event_id": {"type": "integer"}, "title": {"type": "string"}, "start_time": {"type": "string"}, "notes": {"type": "string"}}, "required": ["event_id"]}
    },
    {
        "name": "calendar_delete_event",
        "description": "Delete a calendar event by ID.",
        "inputSchema": {"type": "object", "properties": {"event_id": {"type": "integer"}}, "required": ["event_id"]}
    },
    {
        "name": "morning_brief",
        "description": "Generate an offline-grounded morning briefing (date, weather, schedule, reminders, headlines).",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "pc_care_report",
        "description": "Check disk usage, user cache size, startup apps, and top memory processes.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "check_system_updates",
        "description": "Read-only check for available OS package updates.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "read_clipboard",
        "description": "Read current desktop clipboard text when requested.",
        "inputSchema": {"type": "object", "properties": {}, "required": []}
    },
    {
        "name": "switch_audio_output",
        "description": "Switch PipeWire default audio output device by name/query.",
        "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}
    },
    {
        "name": "run_shell_command",
        "description": "Execute a shell command on the host machine (with optional passwordless sudo) and return verified output.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "Shell command to execute"},
                "use_sudo": {"type": "boolean", "description": "Whether to prepend sudo -n"}
            },
            "required": ["command"]
        }
    }
]

def handle_call(name, args):
    if name == "get_morning_briefing":
        return hc.get_morning_briefing()
    elif name == "get_server_status":
        load1, load5, load15 = os.getloadavg()
        bat = hc.get_battery_status()
        temp = hc.get_thermal_status()
        return {
            "cpu_load": [load1, load5, load15],
            "cpu_temp_c": temp,
            "battery": bat,
            "weather": hc.get_weather_kathmandu(),
            "cctv": hc.get_cctv_status()
        }
    elif name == "get_system_health":
        return hc.get_system_health()
    elif name == "get_weather_kathmandu":
        return hc.get_weather_kathmandu()
    elif name == "get_cctv_status":
        return hc.get_cctv_status()
    elif name == "describe_current_screen":
        return hc.describe_current_screen()
    elif name == "describe_camera_view":
        return hc.describe_camera_view()
    elif name == "take_screenshot":
        return hc.take_screenshot()
    elif name == "set_volume":
        return hc.set_volume(args.get("percent", 80))
    elif name == "get_volume":
        return f"Volume is {hc.get_volume()}%"
    elif name == "mute_volume":
        return hc.mute_volume()
    elif name == "unmute_volume":
        return hc.unmute_volume()
    elif name == "set_screen_brightness":
        return hc.set_brightness(args.get("percent", 50))
    elif name == "get_screen_brightness":
        return f"Brightness is {hc.get_brightness()}%"
    elif name == "get_battery_status":
        return hc.get_battery_status()
    elif name == "get_thermal_status":
        return f"{hc.get_thermal_status()}°C"
    elif name == "set_night_clock_view":
        return hc.set_night_clock_view(args.get("view", "clock"))
    elif name == "project_on_screen":
        return hc.project_on_screen(args.get("title", "JARVIS DISPLAY"), args.get("body", ""), qr_url=args.get("qr_url", ""))
    elif name == "command_room_action":
        act = (args.get("action") or "").upper()
        return hc.dispatch_command_room(
            act,
            narrate=True,
            squad=args.get("squad"),
            count=args.get("count"),
            message=args.get("message")
        )
    elif name == "get_command_room_state":
        return hc.get_authoritative_command_room_state()
    elif name == "search_web":
        return hc.search_web(args.get("query", ""))
    elif name == "set_timer":
        return hc.set_timer(args.get("seconds", 60), args.get("label", ""))
    elif name == "set_alarm":
        return hc.set_alarm(args.get("time_str", "7:00 AM"), args.get("label", ""))
    elif name == "list_timers":
        return hc.list_timers()
    elif name == "cancel_timer":
        return hc.cancel_timer(args.get("label", ""))
    elif name == "add_reminder":
        return hc.add_reminder(args.get("task", ""), args.get("due_time", ""))
    elif name == "list_reminders":
        return hc.list_reminders()
    elif name == "add_todo":
        return hc.add_todo(args.get("item", ""))
    elif name == "list_todos":
        return hc.list_todos()
    elif name == "complete_todo":
        return hc.complete_todo(args.get("item", ""))
    elif name == "save_voice_note":
        return hc.save_voice_note(args.get("content", ""))
    elif name == "list_notes":
        return hc.list_notes()
    elif name == "send_message":
        return hc.send_message(args.get("recipient", "Contact"), args.get("message", ""))
    elif name == "broadcast_announcement":
        return hc.broadcast_announcement(args.get("message", ""))
    elif name == "get_developer_profile":
        return hc.get_developer_profile()
    elif name == "play_video":
        return hc.play_video(args.get("query", ""))
    elif name == "close_video":
        return hc.close_video()
    elif name == "play_music":
        return hc.play_music(args.get("query") or args.get("genre") or args.get("song", ""))
    elif name == "pause_music":
        return hc.media_control("pause")
    elif name == "stop_music":
        return hc.stop_music()
    elif name == "resume_music":
        return hc.media_control("play")
    elif name == "next_track":
        return hc.media_control("next")
    elif name == "previous_track":
        return hc.media_control("prev")
    elif name == "get_now_playing":
        return hc.get_now_playing()
    elif name == "get_network_health":
        return hc.get_network_health()
    elif name == "repair_network_connection":
        return hc.repair_network_connection()
    elif name == "check_emails":
        return hc.check_emails(args.get("limit", 5))
    elif name == "create_email_draft":
        return hc.create_email_draft(args.get("to", ""), args.get("subject", ""), args.get("body", ""))
    elif name == "send_email":
        return hc.send_email(args.get("to", ""), args.get("subject", ""), args.get("body", ""))
    elif name == "configure_email":
        return hc.configure_email(
            email_addr=args.get("email", ""),
            app_password=args.get("app_password", ""),
            imap_server=args.get("imap_server", "imap.gmail.com"),
            smtp_server=args.get("smtp_server", "smtp.gmail.com")
        )
    elif name == "get_active_application_context":
        return hc.get_active_application_context()
    elif name == "get_family_directory":
        return hc.get_family_directory(args.get("relation_or_name", ""))
    elif name == "update_family_member":
        return hc.update_family_member(
            relation=args.get("relation", ""),
            name=args.get("name", ""),
            notes=args.get("notes", ""),
            phone=args.get("phone", ""),
            email=args.get("email", "")
        )
    elif name == "dismiss_notifications":
        return hc.dismiss_notifications()
    elif name == "launch_application":
        return hc.launch_application(args.get("app_name", ""))
    elif name == "close_application":
        return hc.close_application(args.get("app_name", ""))
    elif name == "manage_service":
        return hc.manage_service(args.get("service", ""), args.get("action", "status"))
    elif name == "run_shell_command":
        return hc.run_shell_command(args.get("command", ""), use_sudo=bool(args.get("use_sudo", False)))
    elif name == "vision_guard_status":
        import vision_guard as vg
        return vg.guard.get_state()
    elif name == "vision_guard_toggle":
        import vision_guard as vg
        return vg.guard.configure(args)
    elif name == "vision_guard_check":
        import vision_guard as vg
        return vg.guard.check_now()
    elif name == "vision_ask_question":
        import vision_guard as vg
        return vg.guard.ask_live_eyes(args.get("question", ""), speak=bool(args.get("speak", False)))
    elif name == "vision_guard_enroll_owner":
        import vision_guard as vg
        return vg.guard.enroll_owner()
    elif name == "pilot_describe_screen":
        import pilot_mode as pm
        return pm.describe_screen(args.get("question") or "Describe what is currently visible on this computer screen in 2 concise sentences.")
    elif name == "pilot_run_task":
        import pilot_mode as pm
        return pm.run_pilot_task(args.get("task", ""))
    elif name == "pilot_stop":
        import pilot_mode as pm
        return pm.stop_pilot()
    elif name == "routine_create":
        import pilot_mode as pm
        return pm.create_routine(args.get("trigger", ""), args.get("actions", ""))
    elif name == "routine_list":
        import pilot_mode as pm
        return pm.list_routines()
    elif name == "routine_run":
        import pilot_mode as pm
        return pm.run_routine(args.get("trigger", "")) or "Routine not found."
    elif name == "routine_delete":
        import pilot_mode as pm
        return pm.delete_routine(args.get("trigger", ""))
    elif name == "calendar_list_events":
        import agentic_engine as ae
        return ae.list_events(limit=int(args.get("limit", 20)))
    elif name == "calendar_create_event":
        import agentic_engine as ae
        return ae.create_event(args.get("title", ""), args.get("when", ""), notes=args.get("notes", ""), source="mcp")
    elif name == "calendar_update_event":
        import agentic_engine as ae
        upd = {k: args[k] for k in ("title", "start_time", "notes") if args.get(k)}
        return ae.update_event(int(args["event_id"]), upd) or {"error": "Event not found"}
    elif name == "calendar_delete_event":
        import agentic_engine as ae
        return {"deleted": ae.delete_event(int(args["event_id"]))}
    elif name == "morning_brief":
        import openultron_features as ou
        return ou.build_morning_digest()
    elif name == "pc_care_report":
        import openultron_features as ou
        return ou.pc_care_report()
    elif name == "check_system_updates":
        import openultron_features as ou
        return ou.check_system_updates()
    elif name == "read_clipboard":
        import openultron_features as ou
        return ou.read_clipboard() or "Clipboard is empty."
    elif name == "switch_audio_output":
        import openultron_features as ou
        return ou.switch_audio_sink(args.get("query", ""))
    else:
        raise ValueError(f"Unknown tool: {name}")

def main():
    while True:
        line = sys.stdin.readline()
        if not line:
            break
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue

        req_id = req.get("id")
        method = req.get("method")
        params = req.get("params", {})

        if method == "initialize":
            res = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "jarvis-system-mcp", "version": "3.0.0"}
                }
            }
            sys.stdout.write(json.dumps(res) + "\n")
            sys.stdout.flush()

        elif method == "notifications/initialized":
            pass

        elif method == "tools/list":
            res = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": TOOLS}
            }
            sys.stdout.write(json.dumps(res) + "\n")
            sys.stdout.flush()

        elif method == "tools/call":
            tool_name = params.get("name")
            tool_args = params.get("arguments", {})
            try:
                result_data = handle_call(tool_name, tool_args)
                text_output = json.dumps(result_data, indent=2) if isinstance(result_data, (dict, list)) else str(result_data)
                res = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": text_output}]
                    }
                }
            except Exception as e:
                res = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32603, "message": str(e)}
                }
            sys.stdout.write(json.dumps(res) + "\n")
            sys.stdout.flush()

        elif req_id is not None:
            res = {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"}
            }
            sys.stdout.write(json.dumps(res) + "\n")
            sys.stdout.flush()

if __name__ == "__main__":
    main()
