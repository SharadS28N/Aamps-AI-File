#!/usr/bin/env python3
import sys
sys.path.insert(0, '/srv/company-storage/openjarvis/src/scripts')
from hardware_control import execute_quick_intent

res = execute_quick_intent("what do you see")
print("WEBCAM VISION RESULT:", res)
