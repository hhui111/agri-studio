from pathlib import Path
from datetime import datetime
import json

paths = [
    Path("/path/to/home/.hermes/workspace/find-agri-info-workflow/data/matrix_publish/publish_tasks.json"),
    Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish_tasks.json")
]

for p in paths:
    print("=" * 60)
    print("Path:", p)
    if not p.exists():
        print("Does not exist")
        continue
    mtime = datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    print(f"Size: {p.stat().st_size} bytes, mtime: {mtime}")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        print(f"Total tasks: {len(data)}")
        ylh = [t for t in data if "ylh" in t.get("id", "").lower()]
        print(f"YLH tasks ({len(ylh)}):")
        for t in ylh:
            print(f"  {t.get('id')} | {t.get('platform')} | {t.get('status')}")
    except Exception as e:
        print("Error reading json:", e)
