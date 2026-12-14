from pathlib import Path
import time
import json

p = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish_tasks.json")
print("mtime:", p.stat().st_mtime, time.ctime(p.stat().st_mtime))
data = json.loads(p.read_text(encoding="utf-8"))
print("Current items in publish_tasks.json:", len(data))
print("IDs of first 10:")
for t in data[:10]:
    print(" ", t.get("id"))
