import json
from pathlib import Path

mix_jobs_file = Path('/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/mix_jobs.json')
with open(mix_jobs_file, 'r', encoding='utf-8') as f:
    jobs = json.load(f)

latest_job = jobs.get("job_ylhtd2026091501_douyin4_latest")
if latest_job:
    print("Latest job params rows:")
    rows = latest_job.get("params", {}).get("rows", [])
    for r in rows:
        print("  index:", r.get("index"), "title:", r.get("title"))
    print("Latest job results:")
    for res in latest_job.get("result", {}).get("results", []):
        print("  name:", res.get("name"), "synthesized_at:", res.get("synthesized_at"))
