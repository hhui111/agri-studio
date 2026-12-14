import sys
from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

# Load tasks
tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
before_count = len([t for t in tasks if "YLHTD2026091501" in str(t) and t.get("status") == "待发布"])

# Run reconcile
cleaned_tasks, has_removed = api_matrix_publish._reconcile_tasks_in_memory(tasks)
after_count = len([t for t in cleaned_tasks if "YLHTD2026091501" in str(t) and t.get("status") == "待发布"])

print(f"Pending tasks before reconcile: {before_count}")
print(f"Pending tasks after reconcile: {after_count}")
print(f"Any removed? {has_removed}")

assert before_count == 8, f"Expected 8 pending tasks, got {before_count}"
assert after_count == 8, f"Expected 8 pending tasks after reconcile, got {after_count}"
print("VERIFICATION SUCCESSFUL: All 8 pending tasks strictly preserved!")
