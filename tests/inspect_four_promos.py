import json
from pathlib import Path

mix_jobs_file = Path('/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/mix_jobs.json')
with open(mix_jobs_file, 'r', encoding='utf-8') as f:
    jobs = json.load(f)

latest_job = jobs.get("job_ylhtd2026091501_douyin4_latest")
results = latest_job.get("result", {}).get("results", [])
for idx, r in enumerate(results, 1):
    vp = Path(r.get("video_path", ""))
    print(f"[{idx}] {r.get('name')}")
    print(f"    Path: {vp.name}")
    print(f"    Exists: {vp.exists()}, size: {vp.stat().st_size if vp.exists() else 0}")
    print(f"    synthesized_at: {r.get('synthesized_at')}")
