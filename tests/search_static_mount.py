from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
with open(STUDIO_DIR / "agri_studio.py", "r", encoding="utf-8") as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r"StaticFiles|static", text)]
for m in matches[:10]:
    start = max(0, m - 100)
    end = min(len(text), m + 150)
    print("--- MATCH ---")
    print(text[start:end])
