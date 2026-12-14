from pathlib import Path

js_path = Path("/path/to/home/csMVP/agri_studio/web/static/js/tabs/matrix_publish.js")
lines = js_path.read_text(encoding="utf-8").splitlines()

for i, line in enumerate(lines):
    if "publish_time" in line:
        print(f"L{i+1}: {line.strip()[:100]}")
