from datetime import datetime, timedelta
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import api_daily_ops

def test_conflict_free_sequential():
    tasks_file = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish_tasks.json")
    accounts_file = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/accounts.json")

    accounts = json.loads(accounts_file.read_text())
    acc_map = {a["id"]: a for a in accounts}

    tasks = json.loads(tasks_file.read_text())
    now = datetime.now()

    # Track in-memory scheduled dates per account so subsequent videos for the same account don't clash
    in_memory_occupied = {}

    for t in tasks:
        st = t.get("status")
        if st in ["待发布", "待发布(建议定时)", "待发布(平台定时)"]:
            aid = t.get("account_id")
            acc = acc_map.get(aid, {})
            acc_key = acc.get("key") or f"{acc.get('platform')}_{acc.get('slot')}"
            orig_time = t.get("publish_time")

            # Check if expired or < 120 mins
            need_reschedule = False
            if orig_time:
                try:
                    dt = datetime.strptime(orig_time, "%Y-%m-%d %H:%M:%S")
                    if (dt - now).total_seconds() < 120 * 60:
                        need_reschedule = True
                except Exception:
                    need_reschedule = True
            else:
                need_reschedule = True

            if need_reschedule:
                existing_for_acc = in_memory_occupied.get(aid, [])
                # Pass row_idx as the number of existing videos for this account
                row_idx = len(existing_for_acc)
                safe_time = api_daily_ops.resolve_safe_publish_time(
                    account_key=acc_key,
                    account_id=aid,
                    row_idx=row_idx,
                    desired_time=orig_time,
                    base_time=now,
                    avoid_conflicts=True,
                )
                # If safe_time conflicts with existing_for_acc, pick next slot or next day
                if safe_time in existing_for_acc:
                    # try next row_idx
                    safe_time = api_daily_ops.resolve_safe_publish_time(
                        account_key=acc_key,
                        account_id=aid,
                        row_idx=row_idx + 1,
                        desired_time="",
                        base_time=now,
                        avoid_conflicts=True,
                    )
                in_memory_occupied.setdefault(aid, []).append(safe_time)
                print(f"Task: {t.get('title')[:15]}... | Acc: {acc_key} | Orig: {orig_time} -> Safe: {safe_time}")

if __name__ == "__main__":
    test_conflict_free_sequential()
