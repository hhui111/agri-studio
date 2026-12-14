import sys
from pathlib import Path
import time

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

p = api_matrix_publish.TASKS_FILE
print("File:", p)
print("Before write - mtime:", p.stat().st_mtime)

tasks = api_matrix_publish._read_json(p, [])
print("Before write - tasks count:", len(tasks))

# Check permissions
print("Can write:", p.stat().st_mode)

# Let's see what happens if we write
tasks.append({"id": "test_write_123", "title": "test"})
api_matrix_publish._write_json(p, tasks)

print("After write - mtime:", p.stat().st_mtime)

# Read it back immediately
tasks_after = api_matrix_publish._read_json(p, [])
print("After write - tasks count:", len(tasks_after))
found = any(t.get("id") == "test_write_123" for t in tasks_after)
print("Found test task:", found)

# Clean up
tasks_clean = [t for t in tasks_after if t.get("id") != "test_write_123"]
api_matrix_publish._write_json(p, tasks_clean)
print("Cleaned up tasks count:", len(api_matrix_publish._read_json(p, [])))
