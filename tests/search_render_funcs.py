from pathlib import Path
import re

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
with open(STUDIO_DIR / "web/static/js/tabs/matrix_publish.js", "r", encoding="utf-8") as f:
    text = f.read()

for m in re.finditer(r"function\s+(fastMixRender\w+)", text):
    line_no = text[:m.start()].count('\n') + 1
    print(f"Line {line_no}: {m.group(1)}")
