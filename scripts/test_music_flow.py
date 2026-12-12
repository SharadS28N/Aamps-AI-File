import sys
import os
import time

sys.path.insert(0, "/srv/company-storage/openjarvis/src/scripts")
import hardware_control

print("Testing play_music with a specific song query...")
res = hardware_control.play_music("Bohemian Rhapsody Queen")
print("play_music response:", res)

time.sleep(3)
meta = hardware_control.get_now_playing()
print("Now playing metadata:", meta)

time.sleep(2)
print("Testing media_control('pause')...")
print(hardware_control.media_control("pause"))

time.sleep(1)
print("Metadata while paused:", hardware_control.get_now_playing())

time.sleep(1)
print("Testing media_control('play')...")
print(hardware_control.media_control("play"))

time.sleep(2)
print("Testing stop_music()...")
print(hardware_control.stop_music())
