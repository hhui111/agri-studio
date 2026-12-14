import json
from pathlib import Path

TASKS_FILE = Path.home() / "LivePortrait" / "matrix_publish" / "publish_tasks.json"

if not TASKS_FILE.exists():
    print("Tasks file does not exist!")
else:
    with open(TASKS_FILE, "r", encoding="utf-8") as f:
        tasks = json.load(f)
    print(f"Total tasks in file: {len(tasks)}")
    ylh_tasks = [t for t in tasks if "YLHTD2026091501" in str(t)]
    print(f"Tasks for YLHTD2026091501: {len(ylh_tasks)}")
    for t in ylh_tasks:
        print(f"  [{t.get('status')}] {t.get('id')} - {t.get('title')[:25]} - {t.get('publish_time')}")
