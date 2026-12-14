import json
from pathlib import Path

tasks_file = Path('/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish_tasks.json')
with open(tasks_file, 'r', encoding='utf-8') as f:
    tasks = json.load(f)

for t in tasks:
    if t.get('id') in ['pub_1793150289886_7276', 'pub_1793150289886_3659', 'pub_1793150289886_1595']:
        print(f"ID: {t.get('id')}")
        print(f"  status: {t.get('status')}")
        print(f"  created_at: {t.get('created_at')}")
        print(f"  updated_at: {t.get('updated_at')}")
        print(f"  published_at: {t.get('published_at')}")
        print(f"  publish_result: {t.get('publish_result')}")
