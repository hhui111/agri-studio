from pathlib import Path
import re

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
with open(STUDIO_DIR / "web/static/js/tabs/matrix_publish.js", "r", encoding="utf-8") as f:
    text = f.read()

matches = [m.start() for m in re.finditer(r"is_verified_published", text)]
print(f"Total occurrences: {len(matches)}")
for i, m in enumerate(matches):
    start = max(0, m - 100)
    end = min(len(text), m + 120)
    print(f"\n--- Occurrence {i+1} ---")
    print(text[start:end])
