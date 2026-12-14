import time
import json
import sys
from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

p = api_matrix_publish.TASKS_FILE
data1 = json.loads(p.read_text(encoding="utf-8"))
ylh1 = [t.get("id") for t in data1 if "ylh" in t.get("id", "").lower()]
print(f"1. Before write: {len(data1)} tasks, YLH tasks ({len(ylh1)}): {ylh1}")

# Execute force_write
import force_write_eight_tasks

data2 = json.loads(p.read_text(encoding="utf-8"))
ylh2 = [t.get("id") for t in data2 if "ylh" in t.get("id", "").lower()]
print(f"2. Immediately after write: {len(data2)} tasks, YLH tasks ({len(ylh2)}): {ylh2}")

print("3. Sleeping 3 seconds to see if anything overwrites it...")
time.sleep(3)

data3 = json.loads(p.read_text(encoding="utf-8"))
ylh3 = [t.get("id") for t in data3 if "ylh" in t.get("id", "").lower()]
print(f"4. After 3s sleep: {len(data3)} tasks, YLH tasks ({len(ylh3)}): {ylh3}")
