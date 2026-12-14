from pathlib import Path
import json

tasks_path = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish_tasks.json")
tasks = json.loads(tasks_path.read_text(encoding="utf-8"))

for tid in [
    "pub_ylhtd2026091501_dy01", "pub_ylhtd2026091501_wx01",
    "pub_ylhtd2026091501_dy02", "pub_ylhtd2026091501_wx02",
    "pub_ylhtd2026091501_dy03", "pub_ylhtd2026091501_wx03",
    "pub_ylhtd2026091501_dy04", "pub_ylhtd2026091501_wx04",
]:
    found = any(t.get("id") == tid for t in tasks)
    print(f"{tid}: {found}")
