import json
from pathlib import Path
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

# Check if there are other files or functions
print("api_matrix_publish TASKS_FILE:", api_matrix_publish.TASKS_FILE)
print("api_matrix_publish MIX_JOBS_FILE:", api_matrix_publish.MIX_JOBS_FILE)

# Let's inspect the existing 4 tasks for YLH in TASKS_FILE
tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
ylh_latest_tasks = [t for t in tasks if str(t.get("id", "")).startswith("pub_ylhtd2026091501_")]
for t in ylh_latest_tasks:
    print(t["id"], t["platform"], t["title"][:20], t["status"], t.get("publish_time"))
