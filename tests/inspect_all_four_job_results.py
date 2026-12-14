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

print(f"Total results: {len(results)}")
for idx, r in enumerate(results, 1):
    print(f"\n--- Item {idx} ---")
    for k in ["title", "video_path", "cover_path", "media_id", "poster_url", "synthesized_at", "voice_name", "bgm_name", "topic"]:
        print(f"  {k}: {r.get(k)}")
