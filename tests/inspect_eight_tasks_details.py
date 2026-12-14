import sys
from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

tasks_data = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
for tid in [
    "pub_ylhtd2026091501_dy01", "pub_ylhtd2026091501_wx01",
    "pub_ylhtd2026091501_dy02", "pub_ylhtd2026091501_wx02",
    "pub_ylhtd2026091501_dy03", "pub_ylhtd2026091501_wx03",
    "pub_ylhtd2026091501_dy04", "pub_ylhtd2026091501_wx04",
]:
    t = next((x for x in tasks_data if x.get("id") == tid), None)
    if t:
        print(f"ID: {tid}")
        print(f"  vp: {t.get('video_path')}")
        print(f"  title: {t.get('title')}")
        print(f"  updated_at: {t.get('updated_at')}")
        print(f"  created_at: {t.get('created_at')}")
    else:
        print(f"ID: {tid} NOT FOUND!")
