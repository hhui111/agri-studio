import json
from pathlib import Path
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])

print("All tasks matching YLHTD2026091501:")
for idx, t in enumerate(tasks):
    vid = str(t.get("video_path", ""))
    tid = str(t.get("id", ""))
    if "YLHTD2026091501" in vid or "ylhtd2026091501" in tid:
        print(f"[{idx}] id={tid}, platform={t.get('platform')}, status={t.get('status')}, updated_at={t.get('updated_at')}, video={Path(vid).name if vid else ''}")
