import json
from pathlib import Path

log_file = Path.home() / ".openclaw" / "skills" / "find-agri-info-workflow" / "data" / "matrix_publish" / "browser_publish_records.jsonl"
print(f"File exists: {log_file.exists()}")
if log_file.exists():
    lines = log_file.read_text(encoding="utf-8", errors="ignore").splitlines()
    print(f"Total lines: {len(lines)}")
    for line in lines[-50:]:
        try:
            row = json.loads(line)
            title = row.get("title", "")
            vp = row.get("video_path", "")
            if "YLHTD2026091501" in vp or "25亩" in title or "陈哥" in title:
                print(f"Date: {row.get('created_at') or row.get('timestamp') or row.get('published_at')}, Success: {row.get('success')}, Platform: {row.get('platform')}, Title: {title[:30]}")
        except Exception:
            pass
