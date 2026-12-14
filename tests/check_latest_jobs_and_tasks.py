import json
from pathlib import Path
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

# Read mix_jobs to see the latest synthesized videos for YLHTD2026091501
jobs = api_matrix_publish._read_json(api_matrix_publish.MIX_JOBS_FILE, {})
tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])

print(f"Total jobs: {len(jobs)}, Total tasks: {len(tasks)}")

ylh_videos = []
for jid, job in jobs.items():
    if not isinstance(job, dict):
        continue
    res = job.get("result") or {}
    results = res.get("results", []) if isinstance(res, dict) else []
    for r in results:
        vp = r.get("video_path", "")
        if "YLHTD2026091501" in vp:
            ylh_videos.append((jid, r))

print(f"Found {len(ylh_videos)} YLH video entries in mix_jobs:")
for jid, r in ylh_videos:
    print(f"  Job {jid}: {Path(r.get('video_path')).name}, synth_at={r.get('synthesized_at')}")

print("\nCurrent tasks for YLH:")
for t in tasks:
    vid = str(t.get("video_path", ""))
    tid = str(t.get("id", ""))
    if "YLHTD2026091501" in vid or "ylhtd2026091501" in tid:
        print(f"  id={tid}, platform={t.get('platform')}, status={t.get('status')}, created_at={t.get('created_at')}, video={Path(vid).name if vid else ''}")
