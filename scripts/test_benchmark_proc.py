import os
import time

t0 = time.time()
found = False
for p in os.listdir("/proc"):
    if p.isdigit():
        try:
            with open(f"/proc/{p}/comm", "r") as f:
                if f.read().strip() == "mpv":
                    found = True
                    break
        except (FileNotFoundError, PermissionError):
            continue

dt = (time.time() - t0) * 1000
print(f"Proc check took: {dt:.2f} ms | MPV active: {found}")
