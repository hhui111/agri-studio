with open("/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts/agri_studio.py", "r", encoding="utf-8") as f:
    lines = f.readlines()

for i in range(8895, 8910):
    print(f"{i}: {lines[i-1].rstrip()}")
