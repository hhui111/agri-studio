import json
from pathlib import Path
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

jobs = api_matrix_publish._read_json(api_matrix_publish.MIX_JOBS_FILE, {})
job = jobs.get("job_ylhtd2026091501_douyin4_latest", {})
results = (job.get("result") or {}).get("results", [])

print(f"Results in job_ylhtd2026091501_douyin4_latest: {len(results)}")
for idx, r in enumerate(results, 1):
    print(f"\n--- Result {idx} ---")
    print(f"title: {r.get('title')}")
    print(f"video_path: {r.get('video_path')}")
    print(f"cover_path: {r.get('cover_path')}")
    print(f"media_id: {r.get('media_id')}")
    print(f"poster_url: {r.get('poster_url')}")
    print(f"copywriting: {r.get('copywriting')[:50]}...")
    print(f"synthesized_at: {r.get('synthesized_at')}")
