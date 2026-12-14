from pathlib import Path
import os
import time
import json
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

p = api_matrix_publish.TASKS_FILE
print("Target path:", p)
print("Before mtime:", p.stat().st_mtime, time.ctime(p.stat().st_mtime))

tasks = api_matrix_publish._read_json(p, [])
print("Before tasks count:", len(tasks))

# Let's see what happens if we write using _write_json
api_matrix_publish._write_json(p, tasks)

print("After mtime:", p.stat().st_mtime, time.ctime(p.stat().st_mtime))
