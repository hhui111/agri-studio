import sys
from pathlib import Path

js_path = Path("/path/to/home/csMVP/agri_studio/web/static/js/tabs/matrix_publish.js")
text = js_path.read_text(encoding="utf-8")
lines = text.splitlines()

targets = ["已过期", "不足2h", "顺延", "scheduleBadgeExtra"]
found = []
for idx, line in enumerate(lines):
    for t in targets:
        if t in line:
            found.append((idx + 1, t, line.strip()))
            break

print(f"Found {len(found)} matches in matrix_publish.js:")
for line_no, t, line_text in found:
    print(f"L{line_no} [{t}]: {line_text}")
