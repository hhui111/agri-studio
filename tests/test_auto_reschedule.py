import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import api_daily_ops
import api_matrix_publish

def test_full_job_reconcile():
    tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
    jobs = api_matrix_publish._read_json(api_matrix_publish.MIX_JOBS_FILE, {})

    now = datetime.now()
    reconciled_tasks, _ = api_matrix_publish._reconcile_tasks_in_memory(tasks)

    accounts = api_matrix_publish._read_json(api_matrix_publish.ACCOUNTS_FILE, [])
    acc_map = {str(a.get("id")): a for a in accounts if isinstance(a, dict)}
    for a in accounts:
        if isinstance(a, dict):
            if a.get("key"):
                acc_map[str(a.get("key"))] = a
            if a.get("nickname"):
                acc_map[str(a.get("nickname"))] = a

    in_memory_allocated = {}
    title_to_safe_time = {}
    vp_to_safe_time = {}

    for t in reconciled_tasks:
        if not isinstance(t, dict):
            continue
        st = str(t.get("status") or "").strip()
        if st in ("已发布", "已手动发布", "平台定时发布中", "放弃发布", "发布失败", "已归档"):
            continue

        aid = str(t.get("account_id") or "").strip()
        acc = acc_map.get(aid) or acc_map.get(str(t.get("account_name") or "").strip()) or {}
        acc_key = acc.get("key") or f"{acc.get('platform', 'douyin')}_{acc.get('slot', '1')}"

        orig_time = str(t.get("publish_time") or "").strip()
        need_reschedule = False
        if orig_time:
            for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
                try:
                    dt = datetime.strptime(orig_time, fmt)
                    if (dt - now).total_seconds() < 120 * 60:
                        need_reschedule = True
                    break
                except Exception:
                    pass
            else:
                need_reschedule = True
        else:
            need_reschedule = True

        acc_ident = aid or acc_key
        existing_dts = in_memory_allocated.get(acc_ident, [])

        if need_reschedule:
            row_idx = len(existing_dts)
            safe_time = api_daily_ops.resolve_safe_publish_time(
                account_key=acc_key,
                account_id=aid,
                row_idx=row_idx,
                desired_time="",
                base_time=now,
                avoid_conflicts=True,
                extra_occupied_dts=existing_dts,
            )
            try:
                dt_obj = datetime.strptime(safe_time, "%Y-%m-%d %H:%M:%S")
                existing_dts.append(dt_obj)
                in_memory_allocated[acc_ident] = existing_dts
            except Exception:
                pass
            t["publish_time"] = safe_time
        else:
            try:
                dt_obj = datetime.strptime(orig_time, "%Y-%m-%d %H:%M:%S")
                existing_dts.append(dt_obj)
                in_memory_allocated[acc_ident] = existing_dts
            except Exception:
                pass

        if t.get("publish_time"):
            k_title = api_matrix_publish._norm_title_key(t.get("title"))
            if k_title:
                title_to_safe_time[k_title] = t["publish_time"]
            vp = t.get("video_path")
            if vp:
                vp_to_safe_time[os.path.abspath(vp)] = t["publish_time"]

    # Now reconcile all job results
    j6085 = jobs.get("job_1792138254026_6085", {})
    res_list = (j6085.get("result") or {}).get("results", [])
    print("\n--- JOB 6085 Results with unlinked fallback ---")
    for r in res_list:
        vp = r.get("video_path")
        orig_r_time = r.get("publish_time")
        target_safe_time = None
        if vp and os.path.abspath(vp) in vp_to_safe_time:
            target_safe_time = vp_to_safe_time[os.path.abspath(vp)]
        else:
            k_title = api_matrix_publish._norm_title_key(r.get("name") or r.get("title"))
            if k_title and k_title in title_to_safe_time:
                target_safe_time = title_to_safe_time[k_title]

        if not target_safe_time and orig_r_time:
            r_aid = str(r.get("target_account_id") or "").strip()
            r_acc = acc_map.get(r_aid) or acc_map.get(str(r.get("target_account_name") or "").strip()) or {}
            r_key = r_acc.get("key") or f"{r_acc.get('platform', 'douyin')}_{r_acc.get('slot', '1')}"
            r_ident = r_aid or r_key
            r_dts = in_memory_allocated.get(r_ident, [])
            r_idx = len(r_dts)
            target_safe_time = api_daily_ops.resolve_safe_publish_time(
                account_key=r_key,
                account_id=r_aid,
                row_idx=r_idx,
                desired_time="",
                base_time=now,
                avoid_conflicts=True,
                extra_occupied_dts=r_dts,
            )
            try:
                dt_obj = datetime.strptime(target_safe_time, "%Y-%m-%d %H:%M:%S")
                r_dts.append(dt_obj)
                in_memory_allocated[r_ident] = r_dts
            except Exception:
                pass

        print(f"Result: {r.get('name')[:15]}... | {r.get('target_account_name')} | {orig_r_time} -> {target_safe_time}")

if __name__ == "__main__":
    test_full_job_reconcile()
