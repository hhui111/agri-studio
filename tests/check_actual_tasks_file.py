import sys
from pathlib import Path
STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish
print("TASKS_FILE path:", api_matrix_publish.TASKS_FILE)
print("Exists:", api_matrix_publish.TASKS_FILE.exists())
tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
print("Total tasks:", len(tasks))
ylh = [t for t in tasks if "YLHTD2026091501" in str(t)]
print("YLHTD tasks:", len(ylh))
for t in ylh:
    print(f"  [{t.get('status')}] {t.get('id')} - {t.get('title')[:25]}")
