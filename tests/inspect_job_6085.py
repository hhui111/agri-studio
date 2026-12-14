import json
from pathlib import Path

job_file = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/mix_jobs.json")
data = json.loads(job_file.read_text(encoding="utf-8"))
j = data.get("job_1792138254026_6085", {})
res = (j.get("result") or {}).get("results", [])

print(f"Job 6085 total results: {len(res)}")
for i, r in enumerate(res):
    print(f"{i+1}. 《{r.get('name') or r.get('title')}》 | 目标账号: {r.get('target_account_name')} | 排期时间: {r.get('publish_time')}")
