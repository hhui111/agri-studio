import re

with open("/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts/agri_studio.py", "r", encoding="utf-8") as f:
    content = f.read()

endpoints = re.findall(r'@app\.(?:route|get|post)\(["\']([^"\']+)["\']', content)
print("Found endpoints related to reload/admin/restart/matrix:")
for ep in endpoints:
    if any(k in ep for k in ["reload", "restart", "admin", "matrix", "publish", "sync", "reset"]):
        print(" ", ep)
