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

# Let's run _enrich_result_media_status
import copy
res_copy = copy.deepcopy(results)
api_matrix_publish._enrich_result_media_status(res_copy)

for idx, r in enumerate(res_copy, 1):
    print(f"\n--- Result {idx} ---")
    print(f"title: {r.get('title')}")
    print(f"is_verified_published: {r.get('is_verified_published')}")
    print(f"is_platform_scheduled: {r.get('is_platform_scheduled')}")
    print(f"actual_published_at: {r.get('actual_published_at')}")
    print(f"published_info count: {len(r.get('published_info') or [])}")
    for p in r.get('published_info') or []:
        print(f"    p: {p.get('platform')}, {p.get('status')}, is_verified={p.get('is_verified_published')}, sched={p.get('is_platform_scheduled')}, pub_at={p.get('published_at')}")
