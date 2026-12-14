import sys
from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

jobs = api_matrix_publish._read_json(api_matrix_publish.MIX_JOBS_FILE, {})
job = jobs.get("job_ylhtd2026091501_douyin4_latest", {})
results = (job.get("result") or {}).get("results", [])
print(f"Total results in job: {len(results)}")
for i, r in enumerate(results):
    print(f"[{i}] title: {r.get('title')}")
    print(f"    vp: {r.get('video_path')}")
