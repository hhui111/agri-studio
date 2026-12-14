import json
from pathlib import Path

mix_jobs_file = Path('/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/mix_jobs.json')
tasks_file = Path('/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish_tasks.json')

with open(mix_jobs_file, 'r', encoding='utf-8') as f:
    jobs = json.load(f)

with open(tasks_file, 'r', encoding='utf-8') as f:
    tasks = json.load(f)

job_list = jobs if isinstance(jobs, list) else list(jobs.values())
print(f"Total jobs: {len(job_list)}")
for j in job_list:
    if not isinstance(j, dict):
        continue
    jid = j.get('id') or j.get('job_id')
    results = (j.get('result') or {}).get('results', [])
    for idx, r in enumerate(results):
        if not isinstance(r, dict):
            continue
        vp = r.get('video_path', '')
        if 'ylhtd' in vp.lower():
            print(f"Job {jid} (status={j.get('status')}) result[{idx}]: vp={vp}")
            print(f"   synthesized_at={r.get('synthesized_at')}")
            print(f"   published_info={r.get('published_info')}")
            print(f"   is_verified_published={r.get('is_verified_published')}")

print("\n--- Tasks related to ylhtd ---")
task_list = tasks if isinstance(tasks, list) else list(tasks.values())
for t in task_list:
    if not isinstance(t, dict):
        continue
    vp = t.get('video_path', '')
    tid = t.get('id', '')
    if 'ylhtd' in vp.lower() or 'ylhtd' in tid.lower():
        print(f"Task {t.get('id')}: status={t.get('status')}, platform={t.get('platform')}, published_at={t.get('published_at')}, created_at={t.get('created_at')}")
        print(f"   video_path={vp}")
