#!/usr/bin/env python3
"""
THE SOFTWARICA COMMAND ROOM - MASTER CROSS-PLATFORM RUNNER
Universal Launcher for macOS, Linux, and Windows.

Theme: From Centralized Control to Trustless Execution
Integrates: Solana Devnet + AWS IoT Core + Jarvis AI + Dual-Projector HUD + Smart Lighting

Usage:
    python start_command_room.py [--port 8088] [--no-browser] [--no-voice]
"""

import os
import sys
import time
import socket
import argparse
import platform
import threading
import subprocess
import webbrowser

# Resolve paths
ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPTS_DIR = os.path.join(ROOT_DIR, "scripts")
DASHBOARD_DIR = os.path.join(ROOT_DIR, "clock-dashboard")

if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)
if DASHBOARD_DIR not in sys.path:
    sys.path.insert(0, DASHBOARD_DIR)

# Import local engines
try:
    import command_room
    engine = command_room.engine
except Exception as e:
    print(f"[Warning] Could not import command_room: {e}")
    engine = None


def get_local_ip():
    """Detect local LAN / Hotspot IP address."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def print_banner(local_ip, port):
    os_name = platform.system()
    print("=" * 70)
    print("  ⚡ THE SOFTWARICA COMMAND ROOM — LIVE SHOWCASE SYSTEM ⚡")
    print("  Theme: From Centralized Control to Trustless Execution")
    print("  Partners: IT Club of Softwarica × Superteam Nepal × AWS SBG")
    print("=" * 70)
    print(f"  • Operating System: {os_name} ({platform.machine()})")
    print(f"  • Local Host IP:    {local_ip}")
    print(f"  • Command Dashboard: http://{local_ip}:{port}/")
    print(f"  • Projector 1 (HUD): http://{local_ip}:{port}/?view=commandroom")
    print(f"  • Projector 2 (AWS): http://{local_ip}:{port}/?view=telemetry")
    print(f"  • Mobile Remote:     http://{local_ip}:{port}/remote.html")
    print(f"  • Audience QR App:   http://{local_ip}:{port}/audience.html")
    print("=" * 70)
    print("  FAILSAFE COMMANDS (Type in this console or press W / F1-F3 on screen):")
    print("    [0] 'welcome'   - Trigger Official Welcome Greeting & Show QRs (W)")
    print("    [1] 'act1'      - Trigger Centralized Blackout & Demand 20 Sigs")
    print("    [2] 'vote'      - Simulate +1 Solana Validator Vote")
    print("    [3] 'unlock'    - Instant Climax: Unlock Smart Vault (F1)")
    print("    [4] 'hop'       - Advance Act 2 Supply Chain Checkpoint")
    print("    [5] 'tamper'    - Trigger Cryptographic Tamper Breach Alert (F2)")
    print("    [6] 'restore'   - Majority Consensus: Reject Bad Block (F3)")
    print("    [7] 'squad1..4' - Trigger Act 3 AWS Sandbox Room Hijack")
    print("    [8] 'reset'     - Reset Command Room state back to Standby")
    print("    [9] 'exit'      - Stop and exit system")
    print("=" * 70)


def start_server_thread(port):
    """Start the clock-dashboard HTTP & SSE server."""
    os.environ["CLOCK_PORT"] = str(port)
    server_py = os.path.join(DASHBOARD_DIR, "server.py")
    if os.path.exists(server_py):
        proc = subprocess.Popen([sys.executable, server_py], cwd=DASHBOARD_DIR)
        return proc
    return None


def interactive_console():
    """Interactive CLI loop for stage controller / presenter."""
    while True:
        try:
            line = input("\n[CommandRoom > ").strip().lower()
            if not line:
                continue
            if line in ("exit", "quit", "q"):
                print("Shutting down Command Room...")
                break

            if not engine:
                print("Error: Command Room engine not initialized.")
                continue

            if line in ("welcome", "w", "greet"):
                print(">> Triggering Official Welcome Greeting & Showing QR Codes...")
                engine.announce_welcome()
            elif line in ("act1", "blackout", "start"):
                print(">> Initiating Act 1 Blackout & Centralized Lock...")
                engine.start_act1_blackout()
            elif line in ("vote", "v", "+1"):
                st = engine.record_validator_signature(1)
                print(f">> Vote recorded! Current count: {st['vault']['signatures']}/20")
            elif line in ("vote5", "+5"):
                st = engine.record_validator_signature(5)
                print(f">> 5 Votes recorded! Current count: {st['vault']['signatures']}/20")
            elif line in ("unlock", "f1"):
                print(">> Triggering Act 1 Climax: UNLOCK VAULT...")
                engine.unlock_vault()
            elif line in ("hop", "step"):
                print(">> Advancing Supply Chain Hop...")
                engine.advance_supply_chain_hop()
            elif line in ("tamper", "breach", "f2"):
                print(">> Triggering Act 2 Climax: TAMPER BREACH ALERT...")
                engine.trigger_tamper_alert()
            elif line in ("restore", "reject", "f3"):
                print(">> Restoring System via Validator Majority Vote...")
                engine.reject_bad_block_restore()
            elif line.startswith("squad"):
                sq = line if line in ("squad1", "squad2", "squad3", "squad4") else "squad1"
                print(f">> Triggering Act 3 Finale: {sq.upper()} LIVE HIJACK...")
                engine.trigger_squad_hijack(sq)
            elif line in ("reset", "standby"):
                print(">> Resetting to Standby...")
                engine.reset_to_standby()
            elif line in ("status", "info"):
                st = engine.get_state()
                print(f"State: {st['phase_title']} | Vault: {st['vault']['status']} ({st['vault']['signatures']}/20)")
            else:
                print(f"Unknown command '{line}'. Type 'help' for commands.")
        except (KeyboardInterrupt, EOFError):
            print("\nExiting...")
            break


def main():
    parser = argparse.ArgumentParser(description="Softwarica Command Room Master Runner")
    parser.add_argument("--port", type=int, default=8088, help="Server port (default: 8088)")
    parser.add_argument("--no-browser", action="store_true", help="Do not open browser automatically")
    parser.add_argument("--view", type=str, default="commandroom", choices=["clock", "calendar", "commandroom", "telemetry"])
    args = parser.parse_args()

    local_ip = get_local_ip()
    print_banner(local_ip, args.port)

    # Start dashboard server
    print(f"[*] Starting Command Room Server on port {args.port}...")
    proc = start_server_thread(args.port)
    time.sleep(1.2)

    # Launch browser on stage display
    if not args.no_browser:
        target_url = f"http://localhost:{args.port}/?view={args.view}"
        print(f"[*] Launching Projector HUD in browser: {target_url}")
        try:
            webbrowser.open(target_url)
        except Exception as e:
            print(f"[Warning] Could not open browser: {e}")

    # Enter interactive hotkey console
    try:
        interactive_console()
    finally:
        if proc:
            proc.terminate()


if __name__ == "__main__":
    main()
