import sys
from pathlib import Path
from datetime import datetime

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

def parse_ts(val):
    if not val:
        return 0
    if isinstance(val, (int, float)):
        return val if val > 1e11 else val * 1000
    s = str(val).strip().replace(" ", "T")
    try:
        dt = datetime.fromisoformat(s)
        return dt.timestamp() * 1000
    except Exception:
        return 0

jobs_data = api_matrix_publish._read_json(api_matrix_publish.MIX_JOBS_FILE, {})
tasks_data = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])

job = jobs_data.get("job_ylhtd2026091501_douyin4_latest", {})
results = (job.get("result") or {}).get("results", [])

r = results[2] # Video 3
vp = str(r.get("video_path") or "").strip()
title = str(r.get("title") or r.get("name") or "").strip()
synth_ts = parse_ts(r.get("synthesized_at") or r.get("created_at"))

print("Video 3 title:", repr(title))
print("Video 3 vp:", repr(vp))
print("Video 3 synth_ts:", synth_ts, r.get("synthesized_at"))

related_tasks = []
for t in tasks_data:
    t_vp = str(t.get("video_path") or "").strip()
    t_title = str(t.get("title") or "").strip()
    match_vp = (vp and t_vp and (vp == t_vp or vp.endswith(t_vp) or t_vp.endswith(vp)))
    match_title = (title and t_title and title == t_title)
    if match_vp or match_title:
        related_tasks.append((t, match_vp, match_title))

print(f"Matched related tasks: {len(related_tasks)}")
for t, mv, mt in related_tasks:
    print(f"  Task: {t.get('id')} | mv={mv}, mt={mt} | status={t.get('status')} | updated={t.get('updated_at')} | created={t.get('created_at')}")
    t_up = parse_ts(t.get("updated_at") or t.get("created_at"))
    print(f"    t_up: {t_up}, diff(synth - t_up): {synth_ts - t_up}")
    print(f"    filtered_out: {synth_ts and t_up and synth_ts > t_up + 60000}")
