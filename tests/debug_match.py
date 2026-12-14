import sys
from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

jobs_data = api_matrix_publish._read_json(api_matrix_publish.MIX_JOBS_FILE, {})
tasks_data = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])

job = jobs_data.get("job_ylhtd2026091501_douyin4_latest", {})
results = (job.get("result") or {}).get("results", [])

print("YLH tasks in tasks_data:")
for t in tasks_data:
    if "ylhtd2026091501" in str(t.get("id")):
        print(f"Task ID: {t.get('id')} | vp: {t.get('video_path')} | title: {t.get('title')[:30] if t.get('title') else ''} | updated_at: {t.get('updated_at')} | created_at: {t.get('created_at')}")

print("\nResults in job:")
for idx, r in enumerate(results, 1):
    print(f"Result {idx:02d}: vp: {r.get('video_path')} | title: {r.get('title')[:30] if r.get('title') else ''} | synth_at: {r.get('synthesized_at')}")
