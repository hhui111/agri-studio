import sys
from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

tasks_data = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
print("Total tasks:", len(tasks_data))
for i, t in enumerate(tasks_data):
    if "ylhtd" in t.get("id", "").lower():
        print(f"[{i}] {t.get('id')} | {t.get('platform')}")
