import sys
from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

jobs_data = api_matrix_publish._read_json(api_matrix_publish.MIX_JOBS_FILE, {})
tasks_data = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])

job = jobs_data.get("job_ylhtd2026091501_douyin4_latest", {})
results = (job.get("result") or {}).get("results", [])

v3 = results[2]
print("Video 3 from job:")
print("  title:", repr(v3.get("title")))
print("  video_path:", repr(v3.get("video_path")))
print("  synthesized_at:", repr(v3.get("synthesized_at")))

t_dy03 = next((t for t in tasks_data if t.get("id") == "pub_ylhtd2026091501_dy03"), None)
t_wx03 = next((t for t in tasks_data if t.get("id") == "pub_ylhtd2026091501_wx03"), None)

print("\nTask dy03:")
if t_dy03:
    print("  title:", repr(t_dy03.get("title")))
    print("  video_path:", repr(t_dy03.get("video_path")))
    print("  updated_at:", repr(t_dy03.get("updated_at")))
    print("  created_at:", repr(t_dy03.get("created_at")))
    print("  status:", repr(t_dy03.get("status")))

print("\nTask wx03:")
if t_wx03:
    print("  title:", repr(t_wx03.get("title")))
    print("  video_path:", repr(t_wx03.get("video_path")))
    print("  updated_at:", repr(t_wx03.get("updated_at")))
    print("  created_at:", repr(t_wx03.get("created_at")))
    print("  status:", repr(t_wx03.get("status")))
