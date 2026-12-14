import json
from pathlib import Path
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
morning_ids = ["pub_1793149565173_7882", "pub_1793150289886_7276", "pub_1793150289886_3659", "pub_1793150289886_1778", "pub_1793150289886_1595"]
for t in tasks:
    if t.get("id") in morning_ids:
        print(f"\nTask {t.get('id')}:")
        print(f"  status: {t.get('status')}")
        print(f"  created_at: {t.get('created_at')}")
        print(f"  updated_at: {t.get('updated_at')}")
        print(f"  published_at: {t.get('published_at')}")
        print(f"  platform_scheduled_time: {t.get('platform_scheduled_time')}")
        print(f"  scheduled_publish_time: {t.get('scheduled_publish_time')}")
        print(f"  publish_time: {t.get('publish_time')}")
