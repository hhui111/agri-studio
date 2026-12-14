import json
from pathlib import Path
import sys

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
title3 = str(r3.get("title") or r3.get("name") or "").strip()
print(f"Video 3 vp: {vp3}")
print(f"Video 3 title: {title3}")

for t in tasks_data:
    t_vp = str(t.get("video_path") or "").strip()
    t_title = str(t.get("title") or "").strip()
    if (vp3 and t_vp and (vp3 == t_vp or vp3.endswith(t_vp) or t_vp.endswith(vp3))) or (title3 and t_title and title3 == t_title):
        print("\nMatched task:")
        print(f"  id: {t.get('id')}")
        print(f"  status: {t.get('status')}")
        print(f"  created_at: {t.get('created_at')}")
        print(f"  updated_at: {t.get('updated_at')}")
        print(f"  scheduled_publish_time: {t.get('scheduled_publish_time')}")
        print(f"  publish_time: {t.get('publish_time')}")
