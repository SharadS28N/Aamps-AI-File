import time
import numpy as np
import sounddevice as sd
from openwakeword.vad import VAD
from faster_whisper import WhisperModel

vad = VAD()
stt = WhisperModel("base", device="cpu", compute_type="int8")

dev = 12
CHUNK = 1280
RATE = 16000

print("Silero VAD Voice Capture Test initialized.")
print("When you see 'START SPEAKING', speak a sentence naturally with pauses...")

def read_audio(stream):
    data, _ = stream.read(CHUNK)
    return np.frombuffer(data, dtype=np.int16)

def test_record(stream):
    frames = []
    has_spoken = False
    speech_start_time = None
    silence_start = None
    start_time = time.time()

    INITIAL_WAIT_TIMEOUT = 4.5
    SPEECH_PAUSE_TIMEOUT = 1.6
    VAD_VOICE_THRESHOLD = 0.35

    vad.reset_states()
    print(">>> LISTENING (Waiting up to 4.5s for voice)...")

    while time.time() - start_time < 15.0:
        chunk = read_audio(stream)
        frames.append(chunk)

        voice_prob = vad.predict(chunk)
        is_voice = voice_prob >= VAD_VOICE_THRESHOLD

        if is_voice:
            if not has_spoken:
                has_spoken = True
                speech_start_time = time.time()
                print(f">>> User speaking! (prob: {voice_prob:.2f})")
            silence_start = None
        else:
            if not has_spoken:
                if time.time() - start_time >= INITIAL_WAIT_TIMEOUT:
                    print("Initial wait timeout: no voice detected.")
                    return None
            else:
                if silence_start is None:
                    silence_start = time.time()
                elif time.time() - silence_start >= SPEECH_PAUSE_TIMEOUT:
                    dur = time.time() - speech_start_time
                    print(f">>> Natural pause detected ({SPEECH_PAUSE_TIMEOUT}s silence). Captured {dur:.2f}s of speech.")
                    break

    if not has_spoken:
        return None
    return np.concatenate(frames)

with sd.InputStream(device=dev, samplerate=RATE, channels=1, dtype="int16", blocksize=CHUNK) as stream:
    audio = test_record(stream)
    if audio is not None:
        print(f"Captured {len(audio)/RATE:.2f}s of audio. Transcribing with Whisper...")
        audio_float = audio.astype(np.float32) / 32768.0
        segments, _ = stt.transcribe(audio_float, beam_size=3, language="en", condition_on_previous_text=False, vad_filter=True)
        text = " ".join(seg.text for seg in segments).strip()
        print(f"Transcription: '{text}'")
    else:
        print("No audio captured.")
