from pathlib import Path
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
ylh_tasks = [t for t in tasks if "ylhtd2026091501" in str(t.get("id"))]
print(f"Total tasks: {len(tasks)}")
print(f"Total YLH tasks: {len(ylh_tasks)}")
for t in ylh_tasks:
    print(t.get("id"), t.get("platform"), t.get("title")[:20] if t.get("title") else "no title")
