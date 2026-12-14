import json
from pathlib import Path
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
t = next((x for x in tasks if x.get("id") == "pub_1793150289886_1778"), None)
print(json.dumps(t, ensure_ascii=False, indent=2))
