from datetime import datetime
import json
from pathlib import Path

p = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish_tasks.json")
mtime = p.stat().st_mtime
print("publish_tasks.json mtime:", datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S"))

data = json.loads(p.read_text(encoding="utf-8"))
print("Current task count:", len(data))
ylh_tasks = [t for t in data if "ylhtd" in t.get("id", "").lower()]
print(f"ylh tasks in file ({len(ylh_tasks)}):")
for t in ylh_tasks:
    print(f"  {t.get('id')}: {t.get('title')[:25]}")
