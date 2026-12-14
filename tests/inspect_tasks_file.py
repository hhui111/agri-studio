from pathlib import Path
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import creator_paths
import api_matrix_publish

print("TASKS_FILE:", creator_paths.MATRIX_TASKS_FILE)
print("api_matrix_publish.TASKS_FILE:", api_matrix_publish.TASKS_FILE)

# Let's read it directly with json
import json
with open(creator_paths.MATRIX_TASKS_FILE, "r", encoding="utf-8") as f:
    data = json.load(f)

print(f"Total tasks: {len(data)}")
for t in data:
    tid = t.get("id")
    if "ylh" in str(tid).lower():
        print("  found:", tid, t.get("platform"), t.get("status"))
