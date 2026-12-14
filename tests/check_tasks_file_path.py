import sys
from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

print("api_matrix_publish.TASKS_FILE:", api_matrix_publish.TASKS_FILE)
tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
print("Number of tasks:", len(tasks))
for t in tasks:
    if "03" in t.get("id", ""):
        print("Found task with 03:", t.get("id"))
