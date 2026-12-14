import sys
from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
print("Total tasks:", len(tasks))

ylh_tasks = [t for t in tasks if "ylhtd2026091501" in t.get("id", "").lower()]
print(f"Tasks with ylhtd2026091501: {len(ylh_tasks)}")
for t in ylh_tasks:
    print(f"id: {t.get('id')}, platform: {t.get('platform')}, status: {t.get('status')}, updated: {t.get('updated_at')}")
    print(f"  vp: {t.get('video_path')}")
