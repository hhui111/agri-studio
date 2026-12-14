import json
from pathlib import Path

p = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish_tasks.json")
tasks = json.loads(p.read_text(encoding="utf-8"))

ylh = [t for t in tasks if "ylh" in t.get("id", "").lower()]
print(f"Total YLH tasks: {len(ylh)}")
for t in ylh:
    print(t.get("id"), t.get("platform"), t.get("status"), t.get("publish_time"), t.get("created_at"))
