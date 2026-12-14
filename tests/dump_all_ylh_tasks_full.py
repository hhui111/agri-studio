import json
from pathlib import Path

p = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish_tasks.json")
tasks = json.loads(p.read_text(encoding="utf-8"))

for i, t in enumerate(tasks):
    vp = str(t.get("video_path") or "")
    title = str(t.get("title") or "")
    tid = str(t.get("id") or "")
    if "ylh" in vp.lower() or "ylh" in title.lower() or "ylh" in tid.lower() or "2026091501" in vp:
        print(f"[{i}] id: {tid} | st: {t.get('status')} | aid: {t.get('account_id')} | cr: {t.get('created_at')} | up: {t.get('updated_at')} | pb: {t.get('published_at')}")
        print(f"     title: {title[:30]}")
        print(f"     vp: {Path(vp).name}")
