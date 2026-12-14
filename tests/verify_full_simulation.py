import json
from pathlib import Path
from datetime import datetime
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

# Load actual files
jobs_data = api_matrix_publish._read_json(api_matrix_publish.MIX_JOBS_FILE, {})
tasks_data = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])

# Target job
job = jobs_data.get("job_ylhtd2026091501_douyin4_latest", {})
results = (job.get("result") or {}).get("results", [])

print(f"Total results in job_ylhtd2026091501_douyin4_latest: {len(results)}")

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

# Simulate fastMixGetUnifiedVideoPool
for idx, r in enumerate(results, 1):
    vp = str(r.get("video_path") or "").strip()
    title = str(r.get("title") or r.get("name") or "").strip()
    synth_ts = parse_ts(r.get("synthesized_at") or r.get("created_at"))

    # related tasks
    related_tasks = []
    for t in tasks_data:
        t_vp = str(t.get("video_path") or "").strip()
        t_title = str(t.get("title") or "").strip()
        if (vp and t_vp and (vp == t_vp or vp.endswith(t_vp) or t_vp.endswith(vp))) or (title and t_title and title == t_title):
            related_tasks.append(t)

    # Arbitration for pubTask
    pub_task = None
    for t in related_tasks:
        if t.get("status") in ["已发布", "已手动发布", "发布成功"]:
            t_pub_at = t.get("published_at") or t.get("updated_at") or t.get("created_at")
            pub_ts = parse_ts(t_pub_at)
            if synth_ts and pub_ts and synth_ts > pub_ts + 60000:
                continue
            pub_task = t
            break

    # Arbitration for verifiedPubRecords
    verified_pub_records = []
    for p in (r.get("published_info") or []):
        if p.get("is_verified_published") or p.get("status") in ["已发布", "已手动发布", "发布成功"]:
            p_ts = parse_ts(p.get("published_at") or p.get("updated_at") or p.get("created_at"))
            if synth_ts and p_ts and synth_ts > p_ts + 60000:
                continue
            verified_pub_records.append(p)

    has_verified_pub_info = len(verified_pub_records) > 0

    is_raw_verified_valid = bool(r.get("is_verified_published"))
    if is_raw_verified_valid and synth_ts:
        raw_pub_ts = parse_ts(r.get("actual_published_at") or r.get("published_at"))
        if raw_pub_ts and synth_ts > raw_pub_ts + 60000:
            is_raw_verified_valid = False

    is_verified_pub = bool(pub_task or has_verified_pub_info or is_raw_verified_valid)

    # schedTask
    sched_task = None
    for t in related_tasks:
        if t.get("status") == "平台定时发布中":
            sched_at = t.get("scheduled_at") or t.get("updated_at") or t.get("created_at")
            sched_ts = parse_ts(sched_at)
            if synth_ts and sched_ts and synth_ts > sched_ts + 60000:
                continue
            sched_task = t
            break

    is_platform_sched = (not is_verified_pub) and bool(sched_task)

    # Current tasks filter
    current_tasks = []
    for t in related_tasks:
        task_ts = parse_ts(t.get("updated_at") or t.get("created_at"))
        if synth_ts and task_ts and synth_ts > task_ts + 60000:
            continue
        current_tasks.append(t)

    is_failed = any(t.get("status") in ["发布失败", "浏览器发布失败"] for t in current_tasks)
    is_abandon = (not is_failed) and any(t.get("status") == "放弃发布" for t in current_tasks)
    has_pending = any(t.get("status") in ["待发布", "发布中"] for t in current_tasks)
    is_pending = (not is_failed) and (not is_abandon) and has_pending

    active_task = next((t for t in current_tasks if t.get("status") in ["待发布", "发布中"]), None)
    publish_time = active_task.get("publish_time") if active_task else ""

    status_label = "待发布(建议定时)" if (is_pending and publish_time) else ("待发布" if is_pending else "其他")
    is_already_handled = bool(is_verified_pub or is_platform_sched)

    print(f"\n==================== Video {idx:02d} ====================")
    print(f"Title: {title}")
    print(f"Synthesized At: {r.get('synthesized_at')}")
    print(f"Total Related Tasks: {len(related_tasks)}, Current Version Tasks: {len(current_tasks)}")
    for ct in current_tasks:
        print(f"  -> Task: {ct.get('id')} | {ct.get('platform')} | {ct.get('status')} | {ct.get('publish_time')}")
    print(f"is_verified_pub: {is_verified_pub}")
    print(f"is_platform_sched: {is_platform_sched}")
    print(f"is_pending: {is_pending}")
    print(f"status_label: {status_label}")
    print(f"is_already_handled (Checkbox checked if False): {is_already_handled}")
