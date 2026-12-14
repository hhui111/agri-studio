import json
from pathlib import Path

p = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish_tasks.json")
data = json.loads(p.read_text(encoding="utf-8"))
print(f"Total tasks: {len(data)}")
for i, t in enumerate(data):
    tid = t.get("id")
    if "ylh" in tid.lower() or "20260915" in tid.lower():
        print(f"[{i}] {tid}")
