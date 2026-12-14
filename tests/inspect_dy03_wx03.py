import json
from pathlib import Path
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

tasks_data = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])

t_dy03 = next((t for t in tasks_data if t.get("id") == "pub_ylhtd2026091501_dy03"), None)
t_wx03 = next((t for t in tasks_data if t.get("id") == "pub_ylhtd2026091501_wx03"), None)

print("dy03:", json.dumps(t_dy03, ensure_ascii=False, indent=2))
print("wx03:", json.dumps(t_wx03, ensure_ascii=False, indent=2))
