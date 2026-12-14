import sys
from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import creator_paths
print("creator_paths.MATRIX_PUBLISH_DATA_DIR:", creator_paths.MATRIX_PUBLISH_DATA_DIR)
print("creator_paths.MATRIX_TASKS_FILE:", creator_paths.MATRIX_TASKS_FILE)

# Also check if there is another publish_tasks.json somewhere!
import os
for root, dirs, files in os.walk("/path/to/home/.openclaw"):
    for file in files:
        if file == "publish_tasks.json":
            p = Path(root) / file
            print(f"Found publish_tasks.json at: {p}, size={p.stat().st_size}, mtime={p.stat().st_mtime}")

for root, dirs, files in os.walk("/path/to/home/csMVP"):
    for file in files:
        if file == "publish_tasks.json":
            p = Path(root) / file
            print(f"Found publish_tasks.json at: {p}, size={p.stat().st_size}, mtime={p.stat().st_mtime}")
