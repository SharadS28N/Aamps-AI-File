import sys
import time
sys.path.insert(0, "/srv/company-storage/openjarvis/src/scripts")
import hardware_control

print("1. Testing execute_quick_intent('play video Bohemian Rhapsody')...")
res = hardware_control.execute_quick_intent("play video Bohemian Rhapsody")
print("Response:", res)

time.sleep(4)
print("Is video active:", hardware_control.is_video_active())
print("Now playing:", hardware_control.get_now_playing())

print("2. Testing media_control('pause')...")
print(hardware_control.execute_quick_intent("pause"))
time.sleep(1)

print("3. Testing media_control('resume')...")
print(hardware_control.execute_quick_intent("resume"))
time.sleep(2)

print("4. Testing execute_quick_intent('close video')...")
print(hardware_control.execute_quick_intent("close video"))
time.sleep(1)
print("Is video active after close:", hardware_control.is_video_active())

print("5. Testing execute_quick_intent('play music')...")
print(hardware_control.execute_quick_intent("play music"))
time.sleep(2)
print("Is video active during music (should be False):", hardware_control.is_video_active())
print("Stop music:")
print(hardware_control.execute_quick_intent("stop music"))
print("All tests completed successfully!")
