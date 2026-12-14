with open("/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts/agri_studio.py", "r", encoding="utf-8") as f:
    lines = f.readlines()

for i in range(8800, 8850):
    if "def " in lines[i-1] or "route" in lines[i-1]:
        print(f"{i}: {lines[i-1].rstrip()}")

# Also check around line 1000
for i in range(980, 1020):
    if "action" in lines[i-1]:
        print(f"{i}: {lines[i-1].rstrip()}")
