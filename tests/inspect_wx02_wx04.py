import json
from pathlib import Path
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
for tid in ["pub_ylhtd2026091501_wx02", "pub_ylhtd2026091501_wx04"]:
    t = next((x for x in tasks if x.get("id") == tid), None)
    print(f"\n=== Task {tid} ===")
    if t:
        print(f"publish_time: {t.get('publish_time')}")
        print(f"created_at: {t.get('created_at')}")
        print(f"synthesized_at: {t.get('synthesized_at')}")
        print(f"title: {t.get('title')}")
