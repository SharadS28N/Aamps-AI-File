#!/usr/bin/env python3
path = "/srv/company-storage/openjarvis/src/src/openjarvis/server/dashboard.py"
with open(path, "r") as f:
    content = f.read()

target = '@dashboard_router.get("/dashboard", response_class=HTMLResponse)'
replacement = '@dashboard_router.get("/savings-legacy", response_class=HTMLResponse)'

if target in content:
    content = content.replace(target, replacement)
    with open(path, "w") as f:
        f.write(content)
    print("SUCCESS: Route replaced to /savings-legacy")
else:
    print("Target not found or already replaced.")
