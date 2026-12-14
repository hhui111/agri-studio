import sys
from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
print("Total count:", len(tasks))
for i, t in enumerate(tasks):
    tid = t.get("id", "")
    if "ylhtd" in tid.lower() or "01" in tid or "02" in tid or "03" in tid or "04" in tid:
        print(f"[{i}] id: {tid}, platform: {t.get('platform')}, title: {t.get('title')[:30]}")
