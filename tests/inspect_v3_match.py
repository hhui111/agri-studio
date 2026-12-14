import sys
from pathlib import Path
from datetime import datetime

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

jobs_data = api_matrix_publish._read_json(api_matrix_publish.MIX_JOBS_FILE, {})
tasks_data = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])

job = jobs_data.get("job_ylhtd2026091501_douyin4_latest", {})
results = (job.get("result") or {}).get("results", [])
r3 = results[2]

vp3 = str(r3.get("video_path") or "").strip()
title3 = str(r3.get("title") or "").strip()
print("r3 video_path:", repr(vp3))
print("r3 title:     ", repr(title3))

t03_dy = next((t for t in tasks_data if t.get("id") == "pub_ylhtd2026091501_dy03"), None)
print("t03_dy in tasks_data:", t03_dy is not None)
if t03_dy:
    print("t03_dy video_path:", repr(t03_dy.get("video_path")))
    print("t03_dy title:     ", repr(t03_dy.get("title")))
    print("Paths equal?      ", vp3 == t03_dy.get("video_path"))
    print("Titles equal?     ", title3 == t03_dy.get("title"))

t03_wx = next((t for t in tasks_data if t.get("id") == "pub_ylhtd2026091501_wx03"), None)
print("t03_wx in tasks_data:", t03_wx is not None)
