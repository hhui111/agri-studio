import sys
from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

jobs = api_matrix_publish._read_json(api_matrix_publish.MIX_JOBS_FILE, {})
job = jobs.get("job_ylhtd2026091501_douyin4_latest", {})
results = (job.get("result") or {}).get("results", [])

print("results count:", len(results))
for r in results:
    vp = str(r.get("video_path"))
    idx = 1
    if "推广02" in vp: idx = 2
    elif "推广03" in vp: idx = 3
    elif "推广04" in vp: idx = 4
    print("vp:", vp)
    print(f"idx: {idx}, dy: pub_ylhtd2026091501_dy{idx:02d}, wx: pub_ylhtd2026091501_wx{idx:02d}")
