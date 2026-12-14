import sys
from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

tasks_data = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
t03 = next((t for t in tasks_data if t.get("id") == "pub_ylhtd2026091501_dy03"), None)
print("Task pub_ylhtd2026091501_dy03:")
if t03:
    print("  id:", t03.get("id"))
    print("  title:", repr(t03.get("title")))
    print("  video_path:", repr(t03.get("video_path")))
else:
    print("  Not found in tasks_data!")
