with open("/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts/agri_studio.py", "r", encoding="utf-8") as f:
    lines = f.readlines()

for i in range(8850, 8880):
    if "def " in lines[i-1] or "route" in lines[i-1] or "class " in lines[i-1] or "action =" in lines[i-1]:
        print(f"{i}: {lines[i-1].rstrip()}")
