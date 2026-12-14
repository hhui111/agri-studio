import json
from pathlib import Path
from datetime import datetime
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

jobs_data = api_matrix_publish._read_json(api_matrix_publish.MIX_JOBS_FILE, {})
tasks_data = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])

job = jobs_data.get("job_ylhtd2026091501_douyin4_latest", {})
results = (job.get("result") or {}).get("results", [])

r3 = results[2] # Video 3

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

vp3 = str(r3.get("video_path") or "").strip()
title3 = str(r3.get("title") or "").strip()
synth_ts3 = parse_ts(r3.get("synthesized_at") or r3.get("created_at"))

print("Video 3 synthesized_at:", r3.get("synthesized_at"), "synth_ts:", synth_ts3)

related = []
for t in tasks_data:
    t_vp = str(t.get("video_path") or "").strip()
    t_title = str(t.get("title") or "").strip()
    if (vp3 and t_vp and (vp3 == t_vp or vp3.endswith(t_vp) or t_vp.endswith(vp3))) or (title3 and t_title and title3 == t_title):
        related.append(t)

print(f"Total related tasks for V3: {len(related)}")
for t in related:
    t_at = t.get("updated_at") or t.get("created_at")
    ts = parse_ts(t_at)
    filtered_out = bool(synth_ts3 and ts and synth_ts3 > ts + 60000)
    print(f"  id: {t.get('id')} | status: {t.get('status')} | t_at: {t_at} (ts: {ts}) | filtered_out: {filtered_out}")
