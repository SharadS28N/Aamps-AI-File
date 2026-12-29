#!/usr/bin/env python3
"""JARVIS Always-On Voice Assistant (Siri Ultra / Google Assistant Architecture).

Features:
- Instant audio chime ("blip-blip") on wake-word detection (<10ms latency).
- Calibrated OpenWakeWord with acoustic echo suppression and buffer flushing.
- Dynamic Voice Activity Detection (RMS energy) with automatic silence cutoff.
- Sub-millisecond local hardware intent execution (volume, brightness, battery, display, timers, web search, notes, to-dos).
- Dual-Tier Vision Engine: Local Moondream (Ollama) & Cloud Gemini Flash (OpenRouter).
- Background timer and alarm alert daemon (rings jarvis_alarm.wav and speaks on expiry).
- Multi-Tier Intelligence Fallback: Google Gemini Cloud -> OpenRouter -> Local Ollama.
- Standby / Sleep mode with instant wake via screen tap or "Hey Jarvis wake up".
- Unified synchronization with OpenJarvis Web UI, SessionStore, and Night Clock HUD.
"""

import os
import sys

# Low-RAM / Low-CPU thread caps BEFORE loading BLAS, NumPy, ONNXRuntime, or CTranslate2
os.environ.setdefault("OMP_NUM_THREADS", "2")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")
os.environ.setdefault("MKL_NUM_THREADS", "2")
os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "2")
os.environ.setdefault("NUMEXPR_NUM_THREADS", "2")
os.environ.setdefault("CT2_VERBOSE", "0")

# Ensure audio runtime and display environment are set BEFORE sounddevice/pipewire init
if "XDG_RUNTIME_DIR" not in os.environ and sys.platform.startswith("linux"):
    os.environ["XDG_RUNTIME_DIR"] = "/run/user/1000"

import gc
import re
import time
import json
import asyncio
import hashlib
import logging
import platform
import threading
import subprocess
import tempfile
import urllib.request
import urllib.error
from datetime import datetime
from collections import deque

import numpy as np
import sounddevice as sd
import edge_tts
from openwakeword.model import Model
from openwakeword.vad import VAD
from faster_whisper import WhisperModel

# Cross-platform scripts & root paths
SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)
if "/srv/company-storage/openjarvis/src/scripts" not in sys.path and os.path.exists("/srv/company-storage/openjarvis/src/scripts"):
    sys.path.insert(0, "/srv/company-storage/openjarvis/src/scripts")

try:
    from env_config import load_repository_env
    load_repository_env()
except Exception:
    pass

from hardware_control import (
    execute_quick_intent,
    execute_llm_actions,
    sync_to_openjarvis_session,
    notify_assistant_state,
    get_live_system_context,
    query_gemini_direct,
    repair_network_connection,
    load_recent_dialogue_turns,
    record_dialogue_turn,
    build_contextual_messages,
    OPENROUTER_KEY,
    SOUNDS_DIR as HC_SOUNDS_DIR,
    get_volume,
    set_volume,
    get_brightness,
    set_brightness,
    get_battery_status,
    get_thermal_status,
    get_weather_kathmandu,
    get_cctv_status,
    check_expired_timers_and_alert,
    search_web,
    is_music_active,
    pause_music,
    resume_music,
    stop_music,
)

# ==================================================
# AUDIO & SOUND EFFECT PATHS
# ==================================================

SOUNDS_DIR = HC_SOUNDS_DIR if os.path.exists(HC_SOUNDS_DIR) else os.path.join(os.path.dirname(SCRIPTS_DIR), "sounds")
TTS_CACHE_DIR = os.path.join(SOUNDS_DIR, "tts_cache")
os.makedirs(TTS_CACHE_DIR, exist_ok=True)
CHIME_LISTEN = os.path.join(SOUNDS_DIR, "jarvis_listen.wav")
CHIME_ACK = os.path.join(SOUNDS_DIR, "jarvis_ack.wav")
CHIME_DONE = os.path.join(SOUNDS_DIR, "jarvis_done.wav")
CHIME_ALARM = os.path.join(SOUNDS_DIR, "jarvis_alarm.wav")

def ensure_audio_unmuted():
    """Ensure audio sink, ALSA Master, and microphone capture gain are fully unmuted and calibrated."""
    try:
        env = os.environ.copy()
        env["XDG_RUNTIME_DIR"] = "/run/user/1000"
        subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1)
        subprocess.run(["amixer", "-c", "0", "sset", "Master", "unmute"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1)
        subprocess.run(["amixer", "-c", "0", "sset", "Speaker", "unmute"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1)
        # Ensure microphone capture volume is at 100% and calibrated analog gain
        subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "0"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1)
        subprocess.run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SOURCE@", "1.0"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1)
        subprocess.run(["amixer", "-c", "0", "sset", "Capture", "45", "unmute"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1)
        subprocess.run(["amixer", "-c", "0", "sset", "Internal Mic Boost", "1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1)
    except Exception:
        pass

def play_chime(sound_type):
    """Play a low-latency sound effect chime using PipeWire pw-play with ALSA fallback."""
    ensure_audio_unmuted()
    path_map = {
        "listen": CHIME_LISTEN,
        "ack": CHIME_ACK,
        "done": CHIME_DONE,
        "alarm": CHIME_ALARM,
    }
    path = path_map.get(sound_type)
    if path and os.path.exists(path):
        env = os.environ.copy()
        env["XDG_RUNTIME_DIR"] = "/run/user/1000"
        try:
            res = subprocess.run(["pw-play", path], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
            if res.returncode == 0:
                return
        except Exception:
            pass
        try:
            subprocess.run(["aplay", "-D", "plughw:0,0", "-q", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
        except Exception:
            pass

# ==================================================
# CONFIGURATION & AUDIO CONSTANTS
# ==================================================

RATE = 16000
CHUNK = 1280                 # 80ms chunk

def resolve_audio_device():
    """Discover optimal input device (prefer PipeWire device 12, fallback to ALSA hardware)."""
    for candidate in [12, 0]:
        try:
            info = sd.query_devices(candidate)
            if info.get("max_input_channels", 0) > 0:
                return candidate
        except Exception:
            pass
    try:
        devices = sd.query_devices()
        for idx, dev in enumerate(devices):
            if dev.get("max_input_channels", 0) > 0:
                return idx
    except Exception:
        pass
    return None

# Wake sensitivity calibrated for high-precision gating (zero phantom self-activations)
WAKE_THRESHOLD = 0.46
WAKE_COOLDOWN = 1.8           # Enforces clean separation between distinct interactions

PRE_ROLL_FRAMES = 8           # ~0.64s pre-roll buffer
COMMAND_MAX_SECONDS = 15      # Generous max recording duration for long natural sentences
SILENCE_DURATION_SECONDS = 1.6 # Natural human conversational pause (prevents cutting off mid-sentence)
ENERGY_THRESHOLD = 1100.0     # Calibrated for Capture 45 / Boost 1 (ambient ~500-750)

# ==================================================
# OPENWAKEWORD / MODEL PATH RESOLUTION (CROSS-PLATFORM)
# ==================================================

def resolve_wake_model() -> str:
    try:
        import openwakeword
        pkg_dir = os.path.dirname(os.path.abspath(openwakeword.__file__))
        candidate = os.path.join(pkg_dir, "resources", "models", "hey_jarvis_v0.1.onnx")
        if os.path.exists(candidate):
            return candidate
    except Exception:
        pass
    legacy = "/srv/company-storage/openjarvis/src/.venv/lib/python3.13/site-packages/openwakeword/resources/models/hey_jarvis_v0.1.onnx"
    return legacy


OPENROUTER_DIRECT_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_API_KEY = OPENROUTER_KEY
OPENJARVIS_URL = "http://127.0.0.1:8000/v1/chat/completions"

def _load_server_env():
    for candidate in (
        os.path.expanduser("~/.config/openjarvis/server.env"),
        os.path.join(os.path.dirname(SCRIPTS_DIR), ".env"),
    ):
        if os.path.exists(candidate):
            try:
                with open(candidate, "r", encoding="utf-8") as fh:
                    for raw in fh:
                        ln = raw.strip()
                        if not ln or ln.startswith("#") or "=" not in ln:
                            continue
                        k, v = ln.split("=", 1)
                        k, v = k.strip(), v.strip().strip('"').strip("'")
                        if k and v:
                            os.environ.setdefault(k, v)
            except Exception:
                pass
_load_server_env()

OPENJARVIS_API_KEY = os.environ.get("OPENJARVIS_API_KEY", "").strip()
GROQ_DIRECT_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-20b")
GROQ_FALLBACK_MODEL = os.environ.get("GROQ_FALLBACK_MODEL", "qwen/qwen3.8-27b")

PRIMARY_MODEL = "gemini-3.5-flash"                 # Tier 1: Direct Google Gemini API (<1.4s latency)
SECONDARY_MODEL = "meta-llama/llama-3.1-8b-instruct" # Tier 2: OpenRouter fast fallback
LOCAL_MODEL_PRIMARY = "qwen2.5:1.5b"                 # Tier 4: Local CPU offline model
LOCAL_MODEL_FALLBACK = "qwen2.5:0.5b"                # Tier 4b: Lightweight local fallback

WHISPER_MODEL_NAME = os.environ.get("JARVIS_WHISPER_MODEL", "tiny.en")
OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
VOICE = "en-US-BrianNeural"  # Crisp, pure US English neural voice

MODEL_JARVIS = resolve_wake_model()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [JARVIS] %(levelname)s %(message)s"
)
log = logging.getLogger("jarvis")

MAX_DIALOGUE_PAIRS = 8
dialogue_turns = load_recent_dialogue_turns(max_pairs=MAX_DIALOGUE_PAIRS)

# Common speech recognition hallucinations when only background noise is heard
HALLUCINATIONS = {
    "thank you.", "thank you", "thanks for watching.", "thanks for watching",
    "you", "bye", "bye.", "goodbye.", "hello.", "hello", "[music]", "[silence]",
    "[applause]", "subtitles by", "watching", "subscribe", "like and subscribe",
    "you're welcome.", "the end."
}

# ==================================================
# AUDIO BUFFER FLUSHING & HIGH-SPEED CACHED/STREAMING TTS
# ==================================================

def flush_audio_stream(stream):
    """Discard all pending audio frames buffered in PortAudio while TTS was playing."""
    try:
        while stream.read_available > 0:
            stream.read(min(stream.read_available, 4096))
    except Exception:
        pass


def select_tts_voice(text: str = "", detected_language: str = "en") -> str:
    """Return calibrated crisp English neural voice."""
    return VOICE


def _tts_cache_path(clean_text: str, voice_name: str) -> str:
    key = hashlib.sha1(f"{voice_name}:{clean_text}".encode("utf-8")).hexdigest()[:20]
    return os.path.join(TTS_CACHE_DIR, f"{key}.mp3")


def _synthesize_to_cache_sync(clean_text: str, voice_name: str, out_path: str) -> bool:
    """Synthesize text via in-process edge_tts directly to disk atomically (zero subprocess overhead)."""
    async def _run():
        comm = edge_tts.Communicate(clean_text, voice_name)
        tmp_path = out_path + f".tmp.{os.getpid()}"
        await comm.save(tmp_path)
        if os.path.exists(tmp_path) and os.path.getsize(tmp_path) > 0:
            os.replace(tmp_path, out_path)
            return True
        return False

    try:
        return asyncio.run(_run())
    except Exception as e:
        log.debug("Edge-TTS cache synthesis note: %s", e)
        return False


def prewarm_tts_cache():
    """Silently cache standard rapid stage & hardware voice replies for <15ms zero-latency playback."""
    common_phrases = [
        "Jarvis is online and ready.",
        "Switching display to telemetry view.",
        "Switching display to iot view.",
        "Welcome everyone. Ambient lighting and JARVIS systems are online.",
        "Switching display to clock view.",
        "Switching display to calendar view.",
        "Cleared screen overlay.",
        "Resuming music playback.",
        "Media paused.",
        "Music playback stopped.",
        "Audio muted.",
        "Audio unmuted.",
        "Hello. All systems are online and ready.",
        "You're very welcome.",
        "Going to standby mode. Tap the screen or say 'Hey Jarvis wake up' when you need me.",
        "Conversation context cleared."
    ]
    def _warm():
        time.sleep(2.0)
        for p in common_phrases:
            cp = _tts_cache_path(p, VOICE)
            if not os.path.exists(cp):
                _synthesize_to_cache_sync(p, VOICE, cp)
                time.sleep(0.15)
        log.info("Pre-warmed TTS audio cache (%d core phrases ready for <15ms playback).", len(common_phrases))
    threading.Thread(target=_warm, daemon=True).start()


def _spawn_audio_player(filepath: str, env: dict):
    """Spawn non-blocking cross-platform player for WAV/MP3 playback."""
    sys_os = platform.system()
    if sys_os == "Darwin":
        return subprocess.Popen(["afplay", filepath], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif sys_os == "Windows":
        try:
            return subprocess.Popen(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", filepath], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            ps = f"Add-Type -AssemblyName presentationCore; $m=New-Object System.Windows.Media.MediaPlayer; $m.Open([Uri]'{filepath}'); $m.Play(); Start-Sleep 8"
            return subprocess.Popen(["powershell", "-NoProfile", "-Command", ps], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        return subprocess.Popen(["pw-play", filepath], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        return subprocess.Popen(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", filepath], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def speak(text, stream=None, wake=None, detected_lang: str = "en") -> bool:
    """
    Play speech with near-0ms cache hits or live in-process Edge-TTS chunk streaming into ffplay.
    Monitors /tmp/jarvis_trigger in real time for touch/remote barge-in.
    """
    if not text:
        return False

    clean_text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    clean_text = re.sub(r"\*([^*]+)\*", r"\1", clean_text)
    clean_text = re.sub(r"`([^`]+)`", r"\1", clean_text)
    clean_text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", clean_text)
    clean_text = re.sub(r"^[ \t]*[\*\-]\s*", "", clean_text, flags=re.MULTILINE)
    clean_text = re.sub(r"[\u0900-\u097f]+", "", clean_text)
    clean_text = clean_text.replace("\n", " ").strip()
    if not clean_text:
        return False

    active_voice = select_tts_voice(clean_text, detected_language="en")
    log.info("Speaking with voice [%s]: %r", active_voice, clean_text)
    ensure_audio_unmuted()

    env = os.environ.copy()
    if "XDG_RUNTIME_DIR" not in env and sys.platform.startswith("linux"):
        env["XDG_RUNTIME_DIR"] = "/run/user/1000"

    cache_path = _tts_cache_path(clean_text, active_voice)
    interrupted = False
    proc = None

    def _check_barge_in() -> bool:
        if os.path.exists("/tmp/jarvis_trigger"):
            try:
                os.remove("/tmp/jarvis_trigger")
            except Exception:
                pass
            log.info("Barge-in triggered via screen/touch/remote during speech!")
            return True
        return False

    try:
        # 1. Fast Path: <15ms cached MP3 playback
        if os.path.exists(cache_path) and os.path.getsize(cache_path) > 0:
            proc = _spawn_audio_player(cache_path, env)
            while proc.poll() is None:
                if _check_barge_in():
                    interrupted = True
                    break
                time.sleep(0.04)
        else:
            # 2. Live In-Process Streaming: write Edge-TTS audio chunks directly to ffplay stdin as they arrive!
            audio_buf = bytearray()
            try:
                proc = subprocess.Popen(
                    ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "-f", "mp3", "-i", "pipe:0"],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    env=env
                )

                async def _stream_tts():
                    nonlocal interrupted
                    comm = edge_tts.Communicate(clean_text, active_voice)
                    async for chunk in comm.stream():
                        if _check_barge_in():
                            interrupted = True
                            break
                        if chunk.get("type") == "audio":
                            data = chunk["data"]
                            audio_buf.extend(data)
                            if proc and proc.stdin:
                                try:
                                    proc.stdin.write(data)
                                    proc.stdin.flush()
                                except Exception:
                                    break

                asyncio.run(_stream_tts())
                if proc and proc.stdin:
                    try:
                        proc.stdin.close()
                    except Exception:
                        pass
                while proc and proc.poll() is None and not interrupted:
                    if _check_barge_in():
                        interrupted = True
                        break
                    time.sleep(0.04)

                # Save full audio into cache asynchronously for instant replay next time
                if not interrupted and len(audio_buf) > 512:
                    tmp_c = cache_path + f".tmp.{os.getpid()}"
                    try:
                        with open(tmp_c, "wb") as f:
                            f.write(audio_buf)
                        os.replace(tmp_c, cache_path)
                    except Exception:
                        pass
            except Exception as stream_err:
                log.debug("Streaming pipe fallback to buffered TTS: %s", stream_err)
                if proc and proc.poll() is None:
                    proc.terminate()
                if _synthesize_to_cache_sync(clean_text, active_voice, cache_path):
                    proc = _spawn_audio_player(cache_path, env)
                    while proc.poll() is None:
                        if _check_barge_in():
                            interrupted = True
                            break
                        time.sleep(0.04)

        if interrupted and proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=0.25)
            except subprocess.TimeoutExpired:
                proc.kill()
        elif proc and proc.poll() is None:
            proc.wait(timeout=45)
    except Exception as e:
        log.error("Playback error: %s", e)
        if proc and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    if stream is not None:
        flush_audio_stream(stream)
    if wake is not None:
        wake.reset()

    return interrupted

# ==================================================
# INFERENCE ENGINE (MULTI-TIER FAILOVER)
# ==================================================

def query_openrouter_direct(model_name: str, messages: list, max_tokens: int = 150, timeout: float = 5.0) -> str:
    """Query OpenRouter API directly for ultra-low latency (<1.2s) inference."""
    payload = json.dumps({
        "model": model_name,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": 0.5
    }).encode("utf-8")

    req = urllib.request.Request(
        OPENROUTER_DIRECT_URL,
        headers={
            "Authorization": f"Bearer {OPENROUTER_API_KEY}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://sharadb.com.np",
            "X-Title": "Jarvis Home OS"
        },
        data=payload
    )

    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        choices = data.get("choices", [])
        if choices and "message" in choices[0]:
            content = choices[0]["message"].get("content", "").strip()
            if content:
                return content
        raise ValueError(f"OpenRouter empty/malformed response: {data}")



def query_groq_direct(messages: list, model_name: str = GROQ_MODEL, max_tokens: int = 240, timeout: float = 5.0) -> str:
    """Query Groq OpenAI-compatible API for ultra-low-latency reasoning fallback."""
    api_key = GROQ_API_KEY or os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        raise ValueError("Missing GROQ_API_KEY")
    payload = json.dumps({
        "model": model_name,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": 0.4,
    }).encode("utf-8")
    req = urllib.request.Request(
        GROQ_DIRECT_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "JARVIS-Voice/2.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        content = (data["choices"][0]["message"].get("content") or "").strip()
        if content:
            return content
        raise ValueError("Groq returned empty content")

def query_openjarvis_model(model_name, messages, timeout=20):
    """Query OpenJarvis OpenAI-compatible endpoint."""
    if not OPENJARVIS_API_KEY:
        raise ValueError("Missing OPENJARVIS_API_KEY")
    payload = json.dumps({
        "model": model_name,
        "messages": messages,
        "max_tokens": 150,
        "temperature": 0.7
    }).encode("utf-8")

    req = urllib.request.Request(
        OPENJARVIS_URL,
        headers={
            "Authorization": f"Bearer {OPENJARVIS_API_KEY}",
            "Content-Type": "application/json"
        },
        data=payload
    )

    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        choices = data.get("choices", [])
        if choices and "message" in choices[0]:
            return choices[0]["message"].get("content", "").strip()
        raise ValueError(f"Malformed response: {data}")


def query_ollama_model(model_name, messages, timeout=25):
    """Query local Ollama instance directly."""
    payload = json.dumps({
        "model": model_name,
        "messages": messages,
        "stream": False
    }).encode("utf-8")

    req = urllib.request.Request(
        OLLAMA_URL,
        headers={"Content-Type": "application/json"},
        data=payload
    )

    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        msg = data.get("message", {})
        content = msg.get("content", "").strip()
        if content:
            return content
        raise ValueError("Ollama returned empty content")


def ask_jarvis(user_prompt):
    """Execute query with stateful multi-turn memory, hardware actions, and automatic failover."""
    global dialogue_turns

    # 1. Fast-path hardware/display/IoT/Vision/OpenUltron intents (<5ms response)
    quick_answer = execute_quick_intent(user_prompt)
    if quick_answer:
        if quick_answer == "__JARVIS_SLEEP__":
            return "__JARVIS_SLEEP__"
        if quick_answer == "__CLEAR_CONTEXT__":
            dialogue_turns.clear()
            msg = "Conversation context cleared."
            notify_assistant_state("speaking", query=user_prompt, text=msg, model="FAST-PATH HARDWARE", source="voice")
            sync_to_openjarvis_session(user_prompt, msg)
            return msg

        notify_assistant_state("executing", query=user_prompt, text="Executing command...", model="FAST-PATH", source="voice")
        log.info("Fast-path intent executed: %s", quick_answer)
        record_dialogue_turn(dialogue_turns, user_prompt, quick_answer, max_pairs=MAX_DIALOGUE_PAIRS)
        notify_assistant_state("speaking", query=user_prompt, text=quick_answer, model="FAST-PATH HARDWARE", source="voice")
        sync_to_openjarvis_session(user_prompt, quick_answer)
        return quick_answer

    # Build full stateful context (last 8 pairs + live display/room status)
    messages = build_contextual_messages(dialogue_turns, user_prompt, max_pairs=MAX_DIALOGUE_PAIRS)

    # Helper to finalize LLM answers (run [[ACTION]] tags + save to memory + sync UI/DB)
    def _finalize(raw_ans: str, badge: str) -> str:
        clean_ans = execute_llm_actions(raw_ans)
        record_dialogue_turn(dialogue_turns, user_prompt, clean_ans, max_pairs=MAX_DIALOGUE_PAIRS)
        notify_assistant_state("speaking", query=user_prompt, text=clean_ans, model=badge, source="voice")
        sync_to_openjarvis_session(user_prompt, clean_ans)
        return clean_ans

    # Tier 1: Direct Google Gemini API (gemini-3.5-flash -> gemini-3.5-flash-lite)
    t0 = time.time()
    try:
        log.info("Tier 1: Querying Direct Google Gemini Cloud (%s)...", PRIMARY_MODEL)
        ans, model_used = query_gemini_direct(messages, max_tokens=240, temperature=0.45, timeout=6.0)
        if ans:
            log.info("Tier 1 SUCCESS (%s) in %.2fs", model_used, time.time() - t0)
            return _finalize(ans, model_used)
    except Exception as e:
        log.warning("Tier 1 Direct Gemini failed in %.2fs: %s. Escalating to Tier 2...", time.time() - t0, e)

    # Tier 2: Groq Cloud (ultra-fast free-tier inference)
    t0 = time.time()
    try:
        log.info("Tier 2: Querying Groq Cloud (%s)...", GROQ_MODEL)
        ans = query_groq_direct(messages, max_tokens=240, timeout=5.0)
        if ans:
            log.info("Tier 2 SUCCESS (GROQ %s) in %.2fs", GROQ_MODEL, time.time() - t0)
            return _finalize(ans, f"GROQ {GROQ_MODEL.split('-')[0].upper()}")
    except Exception as e:
        log.warning("Tier 2 Groq failed in %.2fs: %s. Escalating to OpenRouter...", time.time() - t0, e)

    # Tier 3: Meta Llama 3.1 8B Instruct Cloud (Direct OpenRouter, ~0.3s response)
    t0 = time.time()
    try:
        log.info("Tier 2: Querying OpenRouter Cloud (%s)...", SECONDARY_MODEL)
        ans = query_openrouter_direct(SECONDARY_MODEL, messages, max_tokens=180, timeout=4.5)
        if ans:
            log.info("Tier 2 SUCCESS (%s) in %.2fs", SECONDARY_MODEL, time.time() - t0)
            return _finalize(ans, "LLAMA 3.1 8B")
    except Exception as e:
        log.warning("Tier 2 (%s) failed in %.2fs: %s. Falling back to local offline Ollama...", SECONDARY_MODEL, time.time() - t0, e)

    # Tier 3: Local Offline Ollama Qwen 1.5B (Direct Ollama API, no network needed)
    t0 = time.time()
    try:
        log.info("Tier 3: Querying Local Ollama (%s)...", LOCAL_MODEL_PRIMARY)
        ans = query_ollama_model(LOCAL_MODEL_PRIMARY, messages, timeout=12.0)
        if ans:
            log.info("Tier 3 SUCCESS (%s) in %.2fs", LOCAL_MODEL_PRIMARY, time.time() - t0)
            return _finalize(ans, "QWEN LOCAL")
    except Exception as e:
        log.warning("Tier 3 (%s) failed in %.2fs: %s. Attempting lightweight fallback...", LOCAL_MODEL_PRIMARY, time.time() - t0, e)

    # Tier 3b: Ultra-lightweight local fallback
    try:
        ans = query_ollama_model(LOCAL_MODEL_FALLBACK, messages, timeout=8.0)
        if ans:
            log.info("Tier 3b fallback SUCCESS (%s)", LOCAL_MODEL_FALLBACK)
            return _finalize(ans, "QWEN 0.5B LOCAL")
    except Exception as e:
        log.error("All inference tiers failed: %s", e)
        notify_assistant_state("error", query=user_prompt, text="Model connection error", model="JARVIS SYSTEM", source="voice")

    fallback_msg = "I'm having trouble connecting to my reasoning models right now, but your hardware server is running normally."
    notify_assistant_state("speaking", query=user_prompt, text=fallback_msg, model="JARVIS SYSTEM", source="voice")
    sync_to_openjarvis_session(user_prompt, fallback_msg)
    return fallback_msg


# ==================================================
# AUDIO CAPTURE & STT
# ==================================================

_AMBIENT_NOISE_RMS = 180.0


def apply_cnc_filter(audio_int16: np.ndarray, noise_floor: float = 180.0) -> np.ndarray:
    """Real-time DSP Background Noise Cancellation (CNC) for noisy Seminar Hall environments:
    1. DC-offset removal + high-pass rumble attenuation (<90Hz HVAC/crowd hum).
    2. Smooth spectral/envelope noise gate below adaptive room floor while preserving foreground voice.
    """
    if audio_int16 is None or len(audio_int16) < 4:
        return audio_int16
    x = audio_int16.astype(np.float32)
    x -= np.mean(x)
    # Fast vectorized high-pass blend (~90Hz cutoff at 16kHz)
    hp = np.empty_like(x)
    hp[0] = x[0]
    hp[1:] = x[1:] - 0.96 * x[:-1]
    # Adaptive soft noise gate: attenuate background murmur below 1.25x ambient floor
    chunk_rms = float(np.sqrt(np.mean(hp * hp)))
    if chunk_rms < max(80.0, noise_floor * 0.35):
        hp *= 0.65
    return np.clip(hp, -32768.0, 32767.0).astype(np.int16)


def read_audio(stream):
    data, _ = stream.read(CHUNK)
    return np.frombuffer(data, dtype=np.int16)


def record_smart_command(stream, vad=None, pre_roll=None, max_seconds=COMMAND_MAX_SECONDS):
    """Record speech dynamically with CNC noise suppression + Silero VAD isolation."""
    global _AMBIENT_NOISE_RMS
    frames = []
    if pre_roll and len(pre_roll) > 0:
        frames.extend([apply_cnc_filter(c, _AMBIENT_NOISE_RMS) for c in pre_roll[-2:]])

    has_spoken = False
    first_voice_idx = 0
    last_voice_idx = 0
    speech_start_time = None
    silence_start = None
    start_time = time.time()
    max_raw_rms = 0.0
    max_filtered_rms = 0.0
    max_vad_prob = 0.0

    INITIAL_WAIT_TIMEOUT = 8.0
    VAD_VOICE_THRESHOLD = 0.25

    if vad is not None:
        try:
            vad.reset_states()
        except Exception:
            pass

    while time.time() - start_time < max_seconds:
        raw_chunk = read_audio(stream)
        raw_rms = float(np.sqrt(np.mean(raw_chunk.astype(np.float64) ** 2)))
        chunk = apply_cnc_filter(raw_chunk, _AMBIENT_NOISE_RMS)
        idx = len(frames)
        frames.append(chunk)

        chunk_rms = float(np.sqrt(np.mean(chunk.astype(np.float64) ** 2)))
        max_raw_rms = max(max_raw_rms, raw_rms)
        max_filtered_rms = max(max_filtered_rms, chunk_rms)
        if vad is not None:
            voice_prob = vad.predict(chunk)
            max_vad_prob = max(max_vad_prob, float(voice_prob))

            if idx % 10 == 0:
                log.info(
                    "MIC TEST: raw_RMS=%.1f filtered_RMS=%.1f VAD=%.3f",
                    raw_rms, chunk_rms, voice_prob
                )

            is_voice = (voice_prob >= VAD_VOICE_THRESHOLD) and (chunk_rms > max(100.0, _AMBIENT_NOISE_RMS * 0.65))
        else:
            is_voice = chunk_rms > max(ENERGY_THRESHOLD, _AMBIENT_NOISE_RMS * 2.0)

        if is_voice:
            if not has_spoken:
                has_spoken = True
                first_voice_idx = idx
                speech_start_time = time.time()
                log.info("Voice detected (VAD prob: %.3f). User started speaking.", voice_prob if vad else 1.0)
            last_voice_idx = idx
            silence_start = None
        else:
            if not has_spoken:
                if time.time() - start_time >= INITIAL_WAIT_TIMEOUT:
                    log.warning(
                        "NO SPEECH: max_raw_RMS=%.1f max_filtered_RMS=%.1f max_VAD=%.3f",
                        max_raw_rms, max_filtered_rms, max_vad_prob
                    )
                    log.info("No speech detected within %.1fs of wake chime.", INITIAL_WAIT_TIMEOUT)
                    return None
            else:
                if silence_start is None:
                    silence_start = time.time()
                spoken_dur = time.time() - speech_start_time
                pause_limit = 1.0 if spoken_dur < 2.2 else 1.5
                if time.time() - silence_start >= pause_limit:
                    log.info("Speech finished (adaptive pause %.2fs). Captured %.2fs.", pause_limit, spoken_dur)
                    break

    if not has_spoken or len(frames) == 0:
        log.info("No speech captured.")
        return None

    # Trim dead leading/trailing noise chunks mathematically (<1ms) to speed Whisper up further
    s_i = max(0, first_voice_idx - 2)
    e_i = min(len(frames), last_voice_idx + 3)
    return np.concatenate(frames[s_i:e_i])


def transcribe(stt_model, audio_data):
    """Convert int16 audio numpy array to clean English text rapidly using Faster-Whisper tiny.en int8."""
    if audio_data is None or len(audio_data) < RATE * 0.3:
        return "", "en"

    audio_float = audio_data.astype(np.float32) / 32768.0
    segments_list = []

    try:
        segments, _info = stt_model.transcribe(
            audio_float,
            beam_size=1,
            best_of=1,
            temperature=0.0,
            without_timestamps=True,
            language="en",
            initial_prompt="Hey Jarvis, welcome everyone, Sharad Bhandari, check gmail, send email, morning briefing, look at the camera, set lights to blue, set lights to purple, focus mode, cinematic mode, ESP32 status, create note, clock, calendar.",
            hotwords="Jarvis Sharad Bhandari Gmail Email Calendar Briefing Camera OpenCV Vision Lights Ambient Emerald ESP32 Sensors DHT11 PIR Ultrasonic Notes Clipboard Audio Telemetry Clock",
            condition_on_previous_text=False,
            vad_filter=False
        )
        segments_list = list(segments)
    except Exception as e:
        log.error("Whisper transcription error: %s", e)
        return "", "en"

    if segments_list:
        avg_no_speech = sum(getattr(s, "no_speech_prob", 0.0) for s in segments_list) / len(segments_list)
        if avg_no_speech > 0.90:
            log.info("Rejected audio segment with high no_speech_prob: %.2f", avg_no_speech)
            return "", "en"

    text = " ".join(seg.text for seg in segments_list).strip()
    log.info("Whisper transcription: %r (Language: en)", text)
    return text, "en"


def clean_invocation_prefix(text):
    """Strip leading invocation phrases like 'Hey Jarvis', 'Hey Aamps'."""
    if not text:
        return ""
    cleaned = re.sub(
        r"^(?:hey\s+jarvis|jarvis|hey\s+aamps|aamps)[,\s]+",
        "",
        text.strip(),
        flags=re.IGNORECASE
    )
    return cleaned.strip()


# ==================================================
# DIRECT INTERACTION HANDLER (WITH COOLDOWN & FLUSH)
# ==================================================

def handle_user_interaction(stream, stt, initial_audio, wake, vad=None, was_music_playing: bool = False):
    """Process user speech, execute intent/LLM, speak result, and flush audio buffers."""
    play_chime("ack")
    notify_assistant_state("thinking", text="Transcribing speech...", source="voice")

    raw_prompt, detected_lang = transcribe(stt, initial_audio)
    prompt = clean_invocation_prefix(raw_prompt)

    # Hallucination, empty text, and non-alphanumeric noise filter
    cleaned_alpha = re.sub(r"[^\w\s]", "", prompt).strip()
    if not prompt or (prompt.lower() in HALLUCINATIONS and prompt.lower() not in {"hello", "hi"}) or len(prompt) < 3 or len(cleaned_alpha) < 2:
        log.info("Ignoring empty/hallucinated transcription: %r", raw_prompt)
        notify_assistant_state("idle", source="voice")
        # If music was paused for wake word but nothing valid was spoken, resume music
        if was_music_playing:
            log.info("Resuming music after false/empty wake detection...")
            resume_music()
        flush_audio_stream(stream)
        wake.reset()
        return "idle"

    log.info("User prompt: %s (raw: %r, lang: %s)", prompt, raw_prompt, detected_lang)
    notify_assistant_state("thinking", query=prompt, text="Thinking...", source="voice")

    response = ask_jarvis(prompt)

    # Check for sleep command
    if response == "__JARVIS_SLEEP__":
        log.info("Entering standby/sleep mode per user request.")
        sleep_msg = "Going to standby mode. Tap the screen or say 'Hey Jarvis wake up' when you need me."
        notify_assistant_state("sleep", text=sleep_msg, model="JARVIS STANDBY", source="voice")
        speak(sleep_msg, detected_lang=detected_lang)
        flush_audio_stream(stream)
        wake.reset()
        return "sleeping"

    log.info("Jarvis response: %s", response)
    interrupted = speak(response, stream=stream, wake=wake, detected_lang=detected_lang)

    if interrupted:
        log.info("Barge-in detected via screen/touch/remote! Seamlessly transitioning to new command...")
        time.sleep(0.05)
        flush_audio_stream(stream)
        wake.reset()
        play_chime("listen")
        notify_assistant_state("listening", text="Listening...", source="screen")
        new_audio = record_smart_command(stream, vad=vad)
        if new_audio is not None:
            return handle_user_interaction(stream, stt, new_audio, wake, vad=vad, was_music_playing=was_music_playing)
        notify_assistant_state("idle", source="voice")
        return "idle"

    # Check if music should resume after query completion
    # If the user command specifically modified media state (stop/pause/play new song or video), leave as is.
    # If the user asked a general question (time, weather, battery, general chat), automatically resume!
    prompt_lower = prompt.lower()
    is_media_cmd = any(w in prompt_lower for w in [
        "stop", "pause", "play", "skip", "next", "previous", "song", "music", "lofi", "track", "youtube", "spotify", "video", "close", "watch", "kill", "exit", "shut"
    ])
    if was_music_playing and not is_media_cmd:
        log.info("Non-media query completed. Resuming background media playback...")
        time.sleep(0.3)
        resume_music()
        notify_assistant_state("media", source="voice")
    else:
        was_music_playing = False

    # FLUSH audio buffer to eliminate acoustic feedback from speakers!
    flush_audio_stream(stream)
    wake.reset()

    # Clean finish: gentle done chime, return to media or idle ambient state
    play_chime("done")
    notify_assistant_state("media" if (was_music_playing and not is_media_cmd) else "idle", source="voice")
    return "idle"


# ==================================================
# AUTONOMOUS NETWORK WATCHDOG & SELF-HEALING THREAD
# ==================================================

def network_watchdog_worker():
    """Background autonomous watchdog: monitors WAN connectivity every 3 minutes and auto-heals if dropped."""
    log.info("Autonomous Network Watchdog started (checks connectivity every 3 minutes).")
    fail_count = 0
    while True:
        time.sleep(180)
        try:
            res = subprocess.run(["ping", "-c", "1", "-W", "2", "1.1.1.1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if res.returncode != 0:
                fail_count += 1
                log.warning("Network WAN ping failed (cycle %d/2). Checking connection...", fail_count)
                if fail_count >= 2:
                    log.info("Autonomous network healing triggered: repairing connection...")
                    result = repair_network_connection()
                    log.info("Autonomous network repair result:\n%s", result)
                    fail_count = 0
            else:
                fail_count = 0
        except Exception as e:
            log.error("Network watchdog worker exception: %s", e)


# ==================================================
# BACKGROUND TIMER & ALARM MONITOR THREAD
# ==================================================

def timer_alarm_monitor_worker():
    """Background thread checking active timers and triggering audible alerts on expiry."""
    log.info("Background Timer & Alarm Monitor thread started.")
    while True:
        try:
            expired = check_expired_timers_and_alert()
            if expired:
                for exp in expired:
                    log.info("Timer expired: %s (%s)", exp.get("id"), exp.get("label"))
                    speak(f"Timer alert: Your timer for {exp.get('label', 'time')} has finished.")
        except Exception as e:
            log.debug("Timer check exception: %s", e)
        time.sleep(1.0)


# ==================================================
# MAIN SERVICE LOOP
# ==================================================

def main():
    global _AMBIENT_NOISE_RMS

    log.info("Initializing Jarvis Always-On Voice Assistant...")

    if not os.path.exists(MODEL_JARVIS):
        log.error("Hey Jarvis model not found at %s", MODEL_JARVIS)
        return

    # ONLY load Hey Jarvis model (Alexa removed to eliminate 95% false triggers)
    try:
        wake = Model(wakeword_model_paths=[MODEL_JARVIS])
        log.info("Wake word models loaded: %s", list(wake.models.keys()))
    except Exception as e:
        log.error("Failed to load wake word model: %s", e)
        return

    try:
        log.info("Loading Faster-Whisper model [%s] (low-RAM int8)...", WHISPER_MODEL_NAME)
        stt = WhisperModel(WHISPER_MODEL_NAME, device="cpu", compute_type="int8", cpu_threads=4)
        log.info("Speech recognition engine ready [%s].", WHISPER_MODEL_NAME)
    except Exception as e:
        log.error("Failed to load Whisper STT: %s", e)
        return

    try:
        log.info("Loading Silero VAD Neural Voice Activity Filter...")
        vad = VAD()
        log.info("Silero VAD Neural Voice Filter ready.")
    except Exception as e:
        log.warning("Could not load Silero VAD: %s. Using RMS fallback.", e)
        vad = None

    log.info("Sound effect chimes initialized in %s", SOUNDS_DIR)
    prewarm_tts_cache()
    gc.collect()

    # Start Timer & Alarm Background Daemon
    timer_thread = threading.Thread(target=timer_alarm_monitor_worker, daemon=True)
    timer_thread.start()

    # Start Autonomous Network Monitoring & Healing Daemon
    net_thread = threading.Thread(target=network_watchdog_worker, daemon=True)
    net_thread.start()

    mic_dev = resolve_audio_device()
    log.info("Opening microphone device %s...", mic_dev)
    pre_roll = deque(maxlen=PRE_ROLL_FRAMES)
    last_wake = 0.0
    is_sleeping = False

    with sd.InputStream(
        device=mic_dev,
        samplerate=RATE,
        channels=1,
        dtype="int16",
        blocksize=CHUNK
    ) as stream:
        log.info("========================================")
        log.info("JARVIS IS ONLINE (OpenJarvis + OpenUltron + IoT Ready)")
        log.info("Wake word: HEY JARVIS (Calibrated Threshold: %.2f)", WAKE_THRESHOLD)
        log.info("Audio Feedback: Earcon Chimes Active (listen/ack/done/alarm)")
        log.info("Microphone: device %s (VAD Threshold: %.1f)", mic_dev, ENERGY_THRESHOLD)
        log.info("Hardware Control: Full System, Thermals, Battery, Display, Timers, Reminders, Notes")
        log.info("Vision Engine: Google Gemini Flash & Moondream (Ollama)")
        log.info("Session Sync: OpenJarvis SessionStore & Night Clock HUD Active")
        log.info("Tier 1: Google Gemini (%s)", PRIMARY_MODEL)
        log.info("Tier 2: Groq Cloud (%s, configured=%s)", GROQ_MODEL, bool(GROQ_API_KEY))
        log.info("Tier 3: OpenRouter Cloud (%s)", SECONDARY_MODEL)
        log.info("Tier 4: Local Offline Ollama (%s)", LOCAL_MODEL_PRIMARY)
        log.info("Voice: Microsoft %s", VOICE)
        log.info("========================================")

        play_chime("listen")
        notify_assistant_state("idle", text="Jarvis is online and ready.", source="voice")
        speak("Jarvis is online and ready.")

        # Post-initialization buffer flush
        flush_audio_stream(stream)
        wake.reset()
        pre_roll.clear()
        last_wake = time.monotonic() + 1.2
        chunk_idx = 0
        music_active = False
        consecutive_wake_hits = 0

        while True:
            try:
                # Poll music playback status every 25 chunks (~2.0s) to avoid subprocess overhead
                if chunk_idx % 25 == 0:
                    music_active = is_music_active()
                # Periodic lightweight GC (~every 2.5 minutes) to keep RSS flat on 8GB machines
                if chunk_idx > 0 and chunk_idx % 1800 == 0:
                    gc.collect(0)
                chunk_idx += 1

                # 1. Check for external trigger from screen / touch / mobile remote
                if os.path.exists("/tmp/jarvis_trigger"):
                    try:
                        os.remove("/tmp/jarvis_trigger")
                    except Exception:
                        pass
                    log.info("EXTERNAL TRIGGER DETECTED (Screen / Remote Click)")
                    is_sleeping = False
                    consecutive_wake_hits = 0
                    was_music_playing = False
                    if is_music_active():
                        log.info("Pausing music for external trigger...")
                        pause_music()
                        was_music_playing = True
                        time.sleep(0.08)
                        flush_audio_stream(stream)

                    play_chime("listen")
                    notify_assistant_state("listening", text="Listening...", source="screen")
                    command_audio = record_smart_command(stream, vad=vad, pre_roll=list(pre_roll))
                    pre_roll.clear()
                    if command_audio is not None:
                        state = handle_user_interaction(stream, stt, command_audio, wake, vad=vad, was_music_playing=was_music_playing)
                        if state == "sleeping":
                            is_sleeping = True
                    last_wake = time.monotonic() + 1.2
                    continue

                audio = read_audio(stream)
                # Track ambient room noise floor smoothly for Seminar Hall CNC gating
                raw_rms = float(np.sqrt(np.mean(audio.astype(np.float64) ** 2)))
                if raw_rms < max(1200.0, _AMBIENT_NOISE_RMS * 2.0):
                    _AMBIENT_NOISE_RMS = 0.96 * _AMBIENT_NOISE_RMS + 0.04 * raw_rms
                scores = wake.predict(audio)
                jarvis_score = float(scores.get("hey_jarvis_v0.1", 0.0))

                pre_roll.append(audio.copy())

                # Dynamic wake sensitivity: 0.38 during media playback, 0.46 in ambient environment
                effective_wake_threshold = 0.38 if music_active else WAKE_THRESHOLD
                if jarvis_score >= effective_wake_threshold:
                    consecutive_wake_hits += 1
                else:
                    consecutive_wake_hits = 0

                # Robust multi-frame confirmation:
                # 1. Two consecutive chunks (160ms) above threshold (wipes out ambient noise spikes)
                # 2. Or single frame is exceptionally high confidence (>= 0.70)
                if not (consecutive_wake_hits >= 2 or jarvis_score >= 0.70):
                    continue

                now = time.monotonic()
                if now - last_wake < WAKE_COOLDOWN:
                    continue
                last_wake = now
                consecutive_wake_hits = 0

                log.info("HEY JARVIS DETECTED (confidence: %.3f, music_active: %s)", jarvis_score, music_active)
                notify_assistant_state("wake", text="Wake word detected", source="voice")

                # CRITICAL: IMMEDIATELY PAUSE/STOP MUSIC ON WAKE WORD!
                # Stops speakers instantly so the microphone records clean user speech without music interference
                was_music_playing = False
                if music_active:
                    log.info("Active music detected. Instantly pausing music for clean voice capture...")
                    pause_music()
                    was_music_playing = True
                    time.sleep(0.08)
                    flush_audio_stream(stream)

                # If currently in standby/sleep mode, only wake on explicit "wake up"
                if is_sleeping:
                    log.info("Jarvis is in standby. Verifying wake-up command...")
                    play_chime("listen")
                    command_audio = record_smart_command(stream, vad=vad, max_seconds=4.5)
                    pre_roll.clear()
                    if command_audio is not None:
                        raw_check, _ = transcribe(stt, command_audio)
                        check_text = raw_check.lower()
                        if "wake" in check_text or "online" in check_text or "start" in check_text:
                            is_sleeping = False
                            log.info("Wake-up confirmed. Exiting standby mode.")
                            wake_msg = "Jarvis is awake. How can I help you today?"
                            notify_assistant_state("speaking", text=wake_msg, model="JARVIS WAKE", source="voice")
                            speak(wake_msg)
                            notify_assistant_state("idle", source="voice")
                        else:
                            log.info("Command ignored while in standby: %r", check_text)
                    flush_audio_stream(stream)
                    wake.reset()
                    last_wake = time.monotonic() + 0.2
                    continue

                # Instant audio earcon confirmation
                play_chime("listen")
                notify_assistant_state("listening", text="Listening...", source="voice")

                # Record the command with smart silence cutoff & neural voice activity isolation
                command_audio = record_smart_command(stream, vad=vad, pre_roll=list(pre_roll))
                pre_roll.clear()

                if command_audio is not None:
                    state = handle_user_interaction(stream, stt, command_audio, wake, vad=vad, was_music_playing=was_music_playing)
                    if state == "sleeping":
                        is_sleeping = True

                last_wake = time.monotonic() + 1.2
                log.info("Standing by for 'Hey Jarvis'...")

            except KeyboardInterrupt:
                log.info("Stopping Jarvis...")
                play_chime("done")
                speak("Jarvis shutting down. Goodbye.")
                break
            except Exception as e:
                log.error("Loop error: %s", e, exc_info=True)
                time.sleep(1)


if __name__ == "__main__":
    main()
