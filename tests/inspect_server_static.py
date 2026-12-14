from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
with open(STUDIO_DIR / "agri_studio.py", "r", encoding="utf-8") as f:
    lines = f.readlines()

for idx, line in enumerate(lines[:200], 1):
    if "static" in line.lower() or "mount" in line.lower() or "app" in line.lower() or "matrix" in line.lower():
        print(f"{idx}: {line.strip()}")
