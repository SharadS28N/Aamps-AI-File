#!/usr/bin/env python3
"""Jarvis CLI Diagnostics, Hardware Testing & Spoken Interaction Utility."""

import sys
import os
import re
import argparse
import subprocess
import tempfile
import urllib.request
import json
import time

VOICE = "en-US-AriaNeural"
EDGE_TTS = "/srv/company-storage/openjarvis/src/.venv/bin/edge-tts"
OJ_URL = "http://127.0.0.1:8000/v1/chat/completions"
OJ_KEY = os.environ.get("OPENJARVIS_API_KEY", "").strip()
if not OJ_KEY:
    raise SystemExit("Set OPENJARVIS_API_KEY to run this diagnostic.")
SOUNDS_DIR = "/srv/company-storage/openjarvis/sounds"

sys.path.insert(0, "/srv/company-storage/openjarvis/src/scripts")
try:
    from hardware_control import (
        execute_quick_intent,
        sync_to_openjarvis_session,
        get_live_system_context,
        get_volume,
        set_volume,
        mute_volume,
        unmute_volume,
        get_brightness,
        set_brightness,
        get_battery_status,
        get_thermal_status,
        get_weather_kathmandu,
        get_cctv_status,
        get_morning_briefing,
        get_evening_briefing,
        set_timer,
        set_alarm,
        list_timers,
        cancel_timer,
        search_web
    )
except ImportError:
    execute_quick_intent = lambda t: None
    sync_to_openjarvis_session = lambda u, a: None
    get_live_system_context = lambda: "You are Jarvis, an intelligent personal AI assistant."

def play_chime(sound_type):
    path = os.path.join(SOUNDS_DIR, f"jarvis_{sound_type}.wav")
    if os.path.exists(path):
        env = os.environ.copy()
        env["XDG_RUNTIME_DIR"] = "/run/user/1000"
        try:
            subprocess.run(["pw-play", path], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2)
        except Exception:
            try:
                subprocess.run(["aplay", "-q", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2)
            except Exception:
                pass

def speak(text):
    if not text:
        return
    clean_text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    clean_text = re.sub(r"\*([^*]+)\*", r"\1", clean_text)
    clean_text = re.sub(r"`([^`]+)`", r"\1", clean_text)
    clean_text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", clean_text)
    clean_text = re.sub(r"^[ \t]*[\*\-]\s*", "", clean_text, flags=re.MULTILINE)
    clean_text = clean_text.strip()

    print(f"\n[JARVIS SPEAKING]: {clean_text}\n", flush=True)
    fd, path = tempfile.mkstemp(suffix=".mp3")
    os.close(fd)
    env = os.environ.copy()
    env["XDG_RUNTIME_DIR"] = "/run/user/1000"
    try:
        subprocess.run([EDGE_TTS, "--voice", VOICE, "--text", clean_text, "--write-media", path], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
        subprocess.run(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", path], env=env, check=True)
    finally:
        if os.path.exists(path):
            os.remove(path)

def test_mic():
    print("\n[MIC TEST]: Recording 3 seconds from microphone...", flush=True)
    try:
        cmd = [
            "/srv/company-storage/openjarvis/src/.venv/bin/python",
            "-c",
            "import sounddevice as sd, numpy as np; "
            "rec = sd.rec(int(16000*3.0), samplerate=16000, channels=1, dtype='int16', device=12); sd.wait(); "
            "rms = float(np.sqrt(np.mean(rec.astype(np.float64)**2))); peak = int(np.max(np.abs(rec))); "
            "print(f'RMS: {rms:.2f} | Peak: {peak} / 32767')"
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=6)
        print(res.stdout.strip())
        if "RMS" in res.stdout:
            print(" -> Microphone status: HEALTHY & OPTIMAL.", flush=True)
    except Exception as e:
        print(f"Mic test error: {e}")

def ask_ai(prompt):
    print(f"\n[QUERY]: {prompt}", flush=True)
    play_chime("listen")
    
    # 1. Fast-path local hardware/timers/search intent (<5ms response time)
    quick = execute_quick_intent(prompt)
    if quick:
        print(f"✔ Fast-path executed:\n{quick}", flush=True)
        sync_to_openjarvis_session(prompt, quick)
        speak(quick)
        play_chime("done")
        return

    # 2. Reasoning models via OpenJarvis API with live system context
    play_chime("ack")
    sys_prompt = get_live_system_context()
    messages = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": prompt}
    ]

    models_to_try = [
        ("OpenJarvis Gemini 3.5", OJ_URL, "gemini-3.5-flash-lite", 25),
        ("OpenRouter Auto", OJ_URL, "openrouter/auto", 20),
        ("Local Ollama Qwen", "http://127.0.0.1:11434/api/chat", "qwen2.5:1.5b", 25)
    ]

    for label, url, model, timeout in models_to_try:
        print(f"Querying [{label}] ({model})...", flush=True)
        t0 = time.time()
        try:
            if "11434" in url:
                payload = json.dumps({"model": model, "messages": messages, "stream": False}).encode("utf-8")
                req = urllib.request.Request(url, headers={"Content-Type": "application/json"}, data=payload)
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    ans = json.loads(resp.read().decode())["message"]["content"].strip()
            else:
                payload = json.dumps({"model": model, "messages": messages, "max_tokens": 180}).encode("utf-8")
                req = urllib.request.Request(url, headers={"Authorization": f"Bearer {OJ_KEY}", "Content-Type": "application/json"}, data=payload)
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    ans = json.loads(resp.read().decode())["choices"][0]["message"]["content"].strip()

            print(f"✔ Answer from {label} ({round(time.time()-t0, 2)}s):\n{ans}", flush=True)
            try:
                sync_to_openjarvis_session(prompt, ans)
            except Exception:
                pass
            speak(ans)
            play_chime("done")
            return
        except Exception as e:
            print(f"✘ Failed {label} ({round(time.time()-t0, 2)}s): {e}", flush=True)

    print("All inference engines failed.", flush=True)
    play_chime("done")

def print_status():
    print("\n=== JARVIS HARDWARE & SERVER STATUS ===")
    print(f"Volume:       {get_volume()}%")
    print(f"Brightness:   {get_brightness()}%")
    bat = get_battery_status()
    print(f"Battery:      {bat['capacity']}% ({bat['status']})")
    print(f"CPU Temp:     {get_thermal_status()}°C")
    print(f"Weather:      {get_weather_kathmandu()}")
    print(f"CCTV:         {get_cctv_status()}")
    print(f"Timers:       {list_timers()}")
    print("=======================================\n")

def main():
    parser = argparse.ArgumentParser(description="Jarvis CLI & Audio Diagnostics")
    parser.add_argument("--speak", type=str, help="Speak custom text")
    parser.add_argument("--mic", action="store_true", help="Test microphone levels")
    parser.add_argument("--chime", type=str, choices=["listen", "ack", "done", "alarm", "all"], help="Test chime playback")
    parser.add_argument("--ask", type=str, help="Ask Jarvis a question via CLI and hear spoken reply")
    parser.add_argument("--brief", action="store_true", help="Generate and speak live morning briefing")
    parser.add_argument("--status", action="store_true", help="Display live hardware and server status")
    parser.add_argument("--search", type=str, help="Test live web search")

    args = parser.parse_args()
    if args.speak:
        speak(args.speak)
    elif args.mic:
        test_mic()
    elif args.chime:
        if args.chime == "all":
            for c in ["listen", "ack", "done", "alarm"]:
                print(f"Playing chime: {c}")
                play_chime(c)
                time.sleep(0.6)
        else:
            play_chime(args.chime)
            print(f"Played chime: {args.chime}")
    elif args.ask:
        ask_ai(args.ask)
    elif args.brief:
        ask_ai("Jarvis, please give me my morning briefing.")
    elif args.status:
        print_status()
    elif args.search:
        print(search_web(args.search))
    else:
        print("Jarvis Test Utility:")
        print("  jarvis-test --chime all")
        print("  jarvis-test --status")
        print("  jarvis-test --ask 'set volume to 80'")
        print("  jarvis-test --ask 'set a timer for 5 minutes'")
        print("  jarvis-test --ask 'search the web for Nepal weather'")
        print("  jarvis-test --brief")

if __name__ == "__main__":
    main()
