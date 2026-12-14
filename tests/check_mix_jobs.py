import json
from pathlib import Path

job_file = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/mix_jobs.json")
if job_file.exists():
    data = json.loads(job_file.read_text(encoding="utf-8"))
    print(f"Total jobs: {len(data)}")
    for jid in list(data.keys())[-5:]:
        job = data[jid]
        res = (job.get("result") or {}).get("results", [])
        print(f"Job: {jid} | Results: {len(res)}")
        for r in res[:2]:
            print(f"  Result: {r.get('name') or r.get('title')} | {r.get('target_account_name')} | {r.get('publish_time')}")
else:
    print("mix_jobs.json does not exist")
