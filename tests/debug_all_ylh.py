from pathlib import Path
import json

tasks_path = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish_tasks.json")
tasks = json.loads(tasks_path.read_text(encoding="utf-8"))

print(f"Total tasks: {len(tasks)}")
ylh_tasks = [t for t in tasks if "ylh" in str(t.get("id")).lower() or "ylh" in str(t.get("ylh_id", "")).lower() or "2026091501" in str(t.get("title", ""))]

print(f"Total matching tasks: {len(ylh_tasks)}")
for t in ylh_tasks:
    print(f"id: {t.get('id')}, platform: {t.get('platform')}, title: {t.get('title')[:30] if t.get('title') else ''}")
