import sys
from pathlib import Path
import json

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

# Load tasks
tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
print("1. Read initial tasks:", len(tasks))

# Check what force_write_eight_tasks does:
import force_write_eight_tasks

# Now inspect immediately:
tasks_after = json.loads(api_matrix_publish.TASKS_FILE.read_text(encoding="utf-8"))
print("2. Read back immediately from disk:", len(tasks_after))
target_ids = [
    "pub_ylhtd2026091501_dy01", "pub_ylhtd2026091501_wx01",
    "pub_ylhtd2026091501_dy02", "pub_ylhtd2026091501_wx02",
    "pub_ylhtd2026091501_dy03", "pub_ylhtd2026091501_wx03",
    "pub_ylhtd2026091501_dy04", "pub_ylhtd2026091501_wx04",
]
for tid in target_ids:
    found = any(t.get("id") == tid for t in tasks_after)
    print(f"   {tid}: {found}")
