import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import api_daily_ops

def simulate_full_reconcile():
    tasks_file = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish_tasks.json")
    accounts_file = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/accounts.json")
    jobs_file = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/mix_jobs.json")

    accounts = json.loads(accounts_file.read_text())
    acc_map = {str(a.get("id")): a for a in accounts}
    for a in accounts:
        if a.get("key"):
            acc_map[str(a.get("key"))] = a
        if a.get("nickname"):
            acc_map[str(a.get("nickname"))] = a

    tasks = json.loads(tasks_file.read_text())
    now = datetime.now()

    in_memory_allocated = {}
    tasks_changed = False

    for t in tasks:
        st = str(t.get("status") or "").strip()
        # Only pending tasks need schedule reconciliation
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
            )
            # Check conflict with existing_dts
            attempts = 0
            while attempts < 10:
                conflict = False
                try:
                    safe_dt = datetime.strptime(safe_time, "%Y-%m-%d %H:%M:%S")
                    for ex_dt in existing_dts:
                        if abs((safe_dt - ex_dt).total_seconds()) < 90 * 60:
                            conflict = True
                            break
                except Exception:
                    pass
                if conflict:
                    attempts += 1
                    safe_time = api_daily_ops.resolve_safe_publish_time(
                        account_key=acc_key,
                        account_id=aid,
                        row_idx=row_idx + attempts,
                        desired_time="",
                        base_time=now,
                        avoid_conflicts=True,
                    )
                else:
                    break

            try:
                dt_obj = datetime.strptime(safe_time, "%Y-%m-%d %H:%M:%S")
                existing_dts.append(dt_obj)
                in_memory_allocated[acc_ident] = existing_dts
            except Exception:
                pass

            if safe_time != orig_time:
                t["publish_time"] = safe_time
                tasks_changed = True
                print(f"[RECONCILED] {t.get('title')[:15]}... ({acc_key}): {orig_time} -> {safe_time}")
        else:
            # Valid future time, record it
            try:
                dt_obj = datetime.strptime(orig_time, "%Y-%m-%d %H:%M:%S")
                existing_dts.append(dt_obj)
                in_memory_allocated[acc_ident] = existing_dts
            except Exception:
                pass

    print(f"Tasks changed: {tasks_changed}")

if __name__ == "__main__":
    simulate_full_reconcile()
