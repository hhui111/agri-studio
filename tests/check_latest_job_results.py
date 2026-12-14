import json
from pathlib import Path
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

mix_jobs_file = api_matrix_publish.MIX_JOBS_FILE
jobs = api_matrix_publish._read_json(mix_jobs_file, {})
latest_job = jobs.get("job_ylhtd2026091501_douyin4_latest", {})
results = latest_job.get("result", {}).get("results", [])

print(f"Total results: {len(results)}")
for idx, r in enumerate(results):
    print(f"--- Result {idx} ---")
    print(f"name: {r.get('name')}")
    print(f"video_path: {r.get('video_path')}")
    print(f"synthesized_at: {r.get('synthesized_at')}")
    print(f"is_verified_published: {r.get('is_verified_published')}")
    print(f"published_info: {r.get('published_info')}")
    print(f"status: {r.get('status')}")
