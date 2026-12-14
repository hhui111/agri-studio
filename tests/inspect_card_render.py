from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
with open(STUDIO_DIR / "web/static/js/tabs/matrix_publish.js", "r", encoding="utf-8") as f:
    lines = f.readlines()

for i, line in enumerate(lines[1000:1350], 1001):
    if "is_verified_published" in line or "input type=\"checkbox\"" in line or "disabled" in line or "checkbox" in line:
        print(f"{i}: {line.strip()}")
