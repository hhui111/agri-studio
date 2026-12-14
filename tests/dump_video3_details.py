import json
from pathlib import Path
from datetime import datetime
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
print("Result 3 from job:")
print("  title:", r3.get("title"))
print("  video_path:", r3.get("video_path"))
print("  synthesized_at:", r3.get("synthesized_at"))

print("\nTasks related to 03:")
for t in tasks_data:
    tid = t.get("id", "")
    vp = t.get("video_path", "")
    title = t.get("title", "")
    if "03" in tid or "03" in vp or "推广03" in vp:
        print(f"Task {tid}:")
        print("  title:", title)
        print("  video_path:", vp)
        print("  status:", t.get("status"))
        print("  created_at:", t.get("created_at"))
        print("  updated_at:", t.get("updated_at"))
        print("  publish_time:", t.get("publish_time"))
