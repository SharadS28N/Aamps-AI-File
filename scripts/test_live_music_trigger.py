import sys
import time
sys.path.insert(0, "/srv/company-storage/openjarvis/src/scripts")
import hardware_control

print("1. Starting music playback (Bohemian Rhapsody)...")
hardware_control.play_music("Bohemian Rhapsody Queen")
time.sleep(3)
print("Music active:", hardware_control.is_music_active())
print("Status:", hardware_control.get_now_playing())

print("2. Simulating screen tap / external wake trigger (/tmp/jarvis_trigger)...")
with open("/tmp/jarvis_trigger", "w") as f:
    f.write("1")

print("3. Waiting 3 seconds for Jarvis to catch trigger and pause music...")
time.sleep(3)
print("Status during listening:", hardware_control.get_now_playing())

print("4. Cleaning up and stopping music...")
hardware_control.stop_music()
print("Cleaned up.")
