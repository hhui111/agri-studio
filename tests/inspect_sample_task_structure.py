import json
from pathlib import Path
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
sample_dy = next((t for t in tasks if t.get("id") == "pub_ylhtd2026091501_dy01"), None)
sample_wx = next((t for t in tasks if t.get("id") == "pub_ylhtd2026091501_wx01"), None)

print("Sample DY task:")
print(json.dumps(sample_dy, ensure_ascii=False, indent=2))
print("\nSample WX task:")
print(json.dumps(sample_wx, ensure_ascii=False, indent=2))
