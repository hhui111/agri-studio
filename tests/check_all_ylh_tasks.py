import json
from pathlib import Path
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
ylh_tasks = [t for t in tasks if "ylh" in str(t.get("id", "")).lower() or "ylh" in str(t.get("video_path", "")).lower()]
for t in ylh_tasks:
    print(t.get("id"), t.get("platform"), t.get("status"), t.get("video_path")[-40:] if t.get("video_path") else "")
