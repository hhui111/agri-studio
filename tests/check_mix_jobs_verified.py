import json
from pathlib import Path
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

jobs = api_matrix_publish._read_json(api_matrix_publish.MIX_JOBS_FILE, {})
print(f"Total jobs: {len(jobs)}")
for jid, job in jobs.items():
    if not isinstance(job, dict):
        continue
    res = job.get("result") or {}
    results = res.get("results", []) if isinstance(res, dict) else []
    for r in results:
        vp = r.get("video_path", "")
        if "YLHTD2026091501_抖音推广" in vp:
            print(f"Job: {jid}, created_at: {job.get('created_at')}, video: {Path(vp).name}, is_verified: {r.get('is_verified_published')}, pub_info: {r.get('published_info')}")
