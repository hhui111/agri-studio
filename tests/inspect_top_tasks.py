import sys
from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

# Let's inspect what is currently at the top of publish_tasks.json
tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
print("Top 10 tasks in publish_tasks.json:")
for i, t in enumerate(tasks[:10]):
    print(f"[{i}] id: {t.get('id')}, platform: {t.get('platform')}, updated_at: {t.get('updated_at')}")
