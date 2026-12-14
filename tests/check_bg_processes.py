import psutil
import sys
from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

print("TASKS_FILE:", api_matrix_publish.TASKS_FILE)
print("TASKS_FILE mtime:", api_matrix_publish.TASKS_FILE.stat().st_mtime)

# Check running python processes
for p in psutil.process_iter(['pid', 'name', 'cmdline']):
    try:
        cmdline = " ".join(p.info['cmdline'] or [])
        if "python" in cmdline and ("agri_studio" in cmdline or "matrix" in cmdline or "8899" in cmdline):
            print(f"PID {p.info['pid']}: {cmdline}")
    except Exception:
        pass
