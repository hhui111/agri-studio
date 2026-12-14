from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
with open(STUDIO_DIR / "api_matrix_publish.py", "r", encoding="utf-8") as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r"def ", text)]
for pos in matches:
    line = text[pos:text.find("\n", pos)]
    print(line)
