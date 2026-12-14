import json
from pathlib import Path
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import real_shot_promo_engine
import api_matrix_publish

mix_jobs_file = api_matrix_publish.MIX_JOBS_FILE
jobs = api_matrix_publish._read_json(mix_jobs_file, {})
latest_job = jobs.get("job_ylhtd2026091501_douyin4_latest")
results = latest_job.get("result", {}).get("results", [])

print("Results in latest_job:", len(results))
for idx, r in enumerate(results, 1):
    print(f"[{idx}] name={r.get('name')}")
    print(f"     spec title={r.get('spec', {}).get('title')}")
