from pathlib import Path
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

tasks_data = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
for t in tasks_data:
    if "ylh" in str(t.get("id")).lower():
        print(t.get("id"))
