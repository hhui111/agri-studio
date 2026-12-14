import json
from pathlib import Path

p = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish_tasks.json")
data = json.loads(p.read_text(encoding="utf-8"))

for i, t in enumerate(data):
    tid = t.get("id", "")
    if "ylhtd" in tid.lower():
        print(f"[{i}] id={tid}, vp={Path(t.get('video_path','')).name}, title={t.get('title')[:20]}")
