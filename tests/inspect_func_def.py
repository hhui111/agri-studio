with open("/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts/agri_studio.py", "r", encoding="utf-8") as f:
    lines = f.readlines()

for i in range(8850, 0, -1):
    if lines[i-1].strip().startswith("def ") or lines[i-1].strip().startswith("class "):
        print(f"{i}: {lines[i-1].rstrip()}")
        break
