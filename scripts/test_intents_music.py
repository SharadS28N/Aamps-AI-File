import sys
sys.path.insert(0, "/srv/company-storage/openjarvis/src/scripts")
import hardware_control

queries = [
    "play bohemian rhapsody",
    "can you play starboy by the weeknd",
    "play some lofi",
    "what's playing",
    "pause",
    "resume",
    "stop music",
    "stop"
]

for q in queries:
    ans = hardware_control.execute_quick_intent(q)
    print(f"Query: '{q}' -> Result: '{ans}'")
    # clean up any started player during the test
    hardware_control.stop_music()
