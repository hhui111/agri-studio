import sys
from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
print("Total tasks in TASKS_FILE:", len(tasks))

target_ids = [
    "pub_ylhtd2026091501_dy01", "pub_ylhtd2026091501_wx01",
    "pub_ylhtd2026091501_dy02", "pub_ylhtd2026091501_wx02",
    "pub_ylhtd2026091501_dy03", "pub_ylhtd2026091501_wx03",
    "pub_ylhtd2026091501_dy04", "pub_ylhtd2026091501_wx04",
]

for tid in target_ids:
    matches = [t for t in tasks if t.get("id") == tid]
    print(f"Target ID {tid}: found {len(matches)}")

# Also look for any task with ylhtd2026091501
all_ylh = [t for t in tasks if "ylhtd2026091501" in str(t.get("id") or "").lower()]
print(f"Total tasks matching ylhtd2026091501: {len(all_ylh)}")
for t in all_ylh:
    print(f"  {t.get('id')} | {t.get('platform')} | {t.get('status')} | {t.get('title')[:25]}")
