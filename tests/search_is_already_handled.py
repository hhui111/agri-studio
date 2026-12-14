from pathlib import Path
import re

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
with open(STUDIO_DIR / "web/static/js/tabs/matrix_publish.js", "r", encoding="utf-8") as f:
    text = f.read()

matches = [m.start() for m in re.finditer(r"isAlreadyHandled", text)]
for m in matches:
    line_no = text[:m].count('\n') + 1
    print(f"Line {line_no}")
    start = max(0, m - 100)
    end = min(len(text), m + 100)
    print(text[start:end])
