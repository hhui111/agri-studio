from pathlib import Path
import sys
import os

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
print("Read tasks count:", len(tasks))

test_task = {"id": "test_write_123", "status": "待发布"}
tasks_with_test = [test_task] + tasks

try:
    api_matrix_publish._write_json(api_matrix_publish.TASKS_FILE, tasks_with_test)
    print("Write called successfully.")
except Exception as e:
    print("Exception during write:", e)

# Read back
tasks_after = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
print("Read back tasks count:", len(tasks_after))
print("Is test task in tasks_after:", any(t.get("id") == "test_write_123" for t in tasks_after))

# Revert
tasks_reverted = [t for t in tasks_after if t.get("id") != "test_write_123"]
api_matrix_publish._write_json(api_matrix_publish.TASKS_FILE, tasks_reverted)
print("Reverted.")
