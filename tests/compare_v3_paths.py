import sys
from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

tasks_data = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
t03 = next((t for t in tasks_data if t.get("id") == "pub_ylhtd2026091501_dy03"), None)
print("t03 is in tasks_data:", t03 is not None)
if t03:
    print("t03 video_path:", repr(t03.get("video_path")))
    print("t03 title:     ", repr(t03.get("title")))

jobs_data = api_matrix_publish._read_json(api_matrix_publish.MIX_JOBS_FILE, {})
job = jobs_data.get("job_ylhtd2026091501_douyin4_latest", {})
results = (job.get("result") or {}).get("results", [])
r3 = results[2]
print("r3 video_path: ", repr(r3.get("video_path")))
print("r3 title:      ", repr(r3.get("title")))
