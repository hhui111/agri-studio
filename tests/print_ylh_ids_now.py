import json
from pathlib import Path

p = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish_tasks.json")
tasks = json.loads(p.read_text(encoding="utf-8"))
ylh = [t.get("id") for t in tasks if "ylh" in t.get("id", "").lower()]
print(f"Total tasks: {len(tasks)}, YLH tasks ({len(ylh)}): {ylh}")
