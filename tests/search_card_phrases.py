from pathlib import Path
import re

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
with open(STUDIO_DIR / "web/static/js/tabs/matrix_publish.js", "r", encoding="utf-8") as f:
    text = f.read()

for phrase in ["查看视频", "建议文案", "平台已发布", "平台定时发布中"]:
    matches = [m.start() for m in re.finditer(re.escape(phrase), text)]
    print(f"Phrase '{phrase}' matches at line numbers:")
    for m in matches:
        line_no = text[:m].count('\n') + 1
        print(f"  Line {line_no}")
