import json
from pathlib import Path
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])

ylh_id = "YLHTD2026091501"
for idx in [1, 2, 3, 4]:
    dy_id = f"pub_{ylh_id.lower()}_dy0{idx}"
    wx_id = f"pub_{ylh_id.lower()}_wx0{idx}"
    found_dy = [t for t in tasks if t.get('id') == dy_id]
    found_wx = [t for t in tasks if t.get('id') == wx_id]
    print(f"Index {idx}: dy_id={dy_id} (count={len(found_dy)}), wx_id={wx_id} (count={len(found_wx)})")
