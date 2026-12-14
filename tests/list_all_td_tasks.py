import json
from pathlib import Path

tasks_file = Path('/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish_tasks.json')
with open(tasks_file, 'r', encoding='utf-8') as f:
    tasks = json.load(f)

print(f"Total tasks in publish_tasks.json: {len(tasks)}")
for idx, t in enumerate(tasks):
    vp = t.get('video_path', '')
    if 'YLHTD2026091501' in vp or 'ylhtd' in t.get('id', '').lower():
        print(f"[{idx}] id={t.get('id')}, status={t.get('status')}, platform={t.get('platform')}, created_at={t.get('created_at')}, updated_at={t.get('updated_at')}, vp={Path(vp).name if vp else ''}")
