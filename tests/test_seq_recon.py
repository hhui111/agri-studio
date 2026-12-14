from datetime import datetime
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import api_daily_ops

def test_sequential_reconciliation():
    tasks_file = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish_tasks.json")
    accounts_file = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/accounts.json")

    accounts = json.loads(accounts_file.read_text())
    acc_map = {a["id"]: a for a in accounts}

    tasks = json.loads(tasks_file.read_text())
    now = datetime.now()

    # Track allocated times in memory during reconciliation pass
    allocated_by_account = {}

    print(f"Reconciling at now = {now}")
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
                # If there are already allocated times for this account in this run, simulate context
                safe_time = api_daily_ops.resolve_safe_publish_time(
                    account_key=acc_key,
                    account_id=aid,
                    desired_time=orig_time,
                    base_time=now,
                    avoid_conflicts=True,
                )
                print(f"Task: {t.get('title')[:15]}... | Acc: {acc_key} | Orig: {orig_time} -> Safe: {safe_time}")

if __name__ == "__main__":
    test_sequential_reconciliation()
