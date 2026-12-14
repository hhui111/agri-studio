import json
from pathlib import Path
from datetime import datetime
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish
import force_write_eight_tasks

# Load actual files
jobs_data = api_matrix_publish._read_json(api_matrix_publish.MIX_JOBS_FILE, {})
tasks_data = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])

job = jobs_data.get("job_ylhtd2026091501_douyin4_latest", {})
results = (job.get("result") or {}).get("results", [])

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

for idx, r in enumerate(results, 1):
    vp = str(r.get("video_path") or "").strip()
    title = str(r.get("title") or r.get("name") or "").strip()
    synth_ts = parse_ts(r.get("synthesized_at") or r.get("created_at"))

    related_tasks = []
    for t in tasks_data:
        t_vp = str(t.get("video_path") or "").strip()
        t_title = str(t.get("title") or "").strip()
        if (vp and t_vp and (vp == t_vp or vp.endswith(t_vp) or t_vp.endswith(vp))) or (title and t_title and title == t_title):
            related_tasks.append(t)

    pub_task = None
    for t in related_tasks:
        if t.get("status") in ["已发布", "已手动发布", "发布成功"]:
            t_pub_at = t.get("published_at") or t.get("updated_at") or t.get("created_at")
            pub_ts = parse_ts(t_pub_at)
            if synth_ts and pub_ts and synth_ts > pub_ts + 60000:
                continue
            pub_task = t
            break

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

    # Simulation of fastMixRenderResults input
    raw_copy = dict(r)
    raw_copy["related_tasks"] = related_tasks
    if is_verified_pub:
        raw_copy["status"] = "平台已发布"
    elif is_platform_sched:
        raw_copy["status"] = "平台定时中(未正式发布)"
    else:
        # Check current tasks
        current_tasks = [t for t in related_tasks if not (synth_ts and parse_ts(t.get("updated_at") or t.get("created_at")) and synth_ts > parse_ts(t.get("updated_at") or t.get("created_at")) + 60000)]
        has_pending = any(t.get("status") in ["待发布", "发布中"] for t in current_tasks)
        active_task = next((t for t in current_tasks if t.get("status") in ["待发布", "发布中"]), None)
        pub_time = active_task.get("publish_time") if active_task else ""
        raw_copy["status"] = "待发布(建议定时)" if (has_pending and pub_time) else ("待发布" if has_pending else "其他")
        raw_copy["publish_time"] = pub_time

    # In fastMixRenderResults:
    r_rendered = raw_copy
    r_is_verified_pub = bool(r_rendered.get("is_verified_published") or r_rendered.get("status") == "平台已发布")
    r_is_platform_sched = bool(r_rendered.get("is_platform_scheduled") or r_rendered.get("status") == "平台定时中(未正式发布)")
    r_pubs = [p for p in (r_rendered.get("published_info") or []) if p.get("is_verified_published") or p.get("status") in ["已发布", "已手动发布", "发布成功"]]

    # Filter pubs by synthTs like fastMixGetUnifiedVideoPool does:
    if synth_ts:
        r_pubs = [p for p in r_pubs if parse_ts(p.get("published_at") or p.get("updated_at") or p.get("created_at")) > synth_ts - 60000]

    is_already_handled = bool(r_is_verified_pub or r_is_platform_sched or len(r_pubs) > 0)
    checkbox_checked = not is_already_handled

    print(f"Video {idx}: {title[:20]}...")
    print(f"  Status: {r_rendered.get('status')}")
    print(f"  r_is_verified_pub: {r_is_verified_pub}")
    print(f"  r_is_platform_sched: {r_is_platform_sched}")
    print(f"  r_pubs: {len(r_pubs)}")
    print(f"  is_already_handled: {is_already_handled} => Checkbox checked: {checkbox_checked}")
    print(f"  Scheduled publish time: {r_rendered.get('publish_time')}")
    print()
