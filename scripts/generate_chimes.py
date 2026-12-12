import wave
import math
import struct
import os

def generate_tone(frequencies, durations, volume=0.35, sample_rate=44100):
    audio = bytearray()
    for freq, duration in zip(frequencies, durations):
        total_samples = int(sample_rate * duration)
        if freq == 0:
            audio.extend(b'\x00\x00' * total_samples)
            continue
        for i in range(total_samples):
            t = i / sample_rate
            # Smooth envelope: fast attack, exponential decay
            env = math.sin((i / total_samples) * math.pi) ** 0.5
            decay = math.exp(-2.5 * (i / total_samples))
            amplitude = volume * env * decay
            
            sample = amplitude * math.sin(2 * math.pi * freq * t)
            # Add subtle harmonic for richness
            sample += (amplitude * 0.25) * math.sin(4 * math.pi * freq * t)
            
            int_sample = max(-32767, min(32767, int(sample * 32767)))
            audio.extend(struct.pack('<h', int_sample))
    return bytes(audio)

def create_chimes(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    
    # 1. Listen Chime (Cortana/Google Home style bright ascending two-tone)
    listen_path = os.path.join(out_dir, "jarvis_listen.wav")
    audio = generate_tone([659.25, 880.00], [0.12, 0.22], volume=0.4) # E5 -> A5
    with wave.open(listen_path, 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(44100)
        wf.writeframes(audio)
    print("Created:", listen_path)

    # 2. Acknowledge / Process Chime (Subtle soft confirmation)
    ack_path = os.path.join(out_dir, "jarvis_ack.wav")
    audio = generate_tone([784.00], [0.15], volume=0.25) # G5
    with wave.open(ack_path, 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(44100)
        wf.writeframes(audio)
    print("Created:", ack_path)

    # 3. Done / Close Chime (Descending gentle tone)
    done_path = os.path.join(out_dir, "jarvis_done.wav")
    audio = generate_tone([784.00, 523.25], [0.10, 0.18], volume=0.3) # G5 -> C5
    with wave.open(done_path, 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(44100)
        wf.writeframes(audio)
    print("Created:", done_path)

    # 4. Alarm / Timer Alert Chime (Harmonic triple ring)
    alarm_path = os.path.join(out_dir, "jarvis_alarm.wav")
    audio = generate_tone(
        [880.0, 0, 880.0, 0, 1046.5, 0, 1318.5],
        [0.10, 0.05, 0.10, 0.05, 0.12, 0.05, 0.28],
        volume=0.45
    ) # A5, A5, C6, E6
    with wave.open(alarm_path, 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(44100)
        wf.writeframes(audio)
    print("Created:", alarm_path)

if __name__ == "__main__":
    create_chimes("d:\\Code\\Projects\\Aamps-AI-File\\sounds")
