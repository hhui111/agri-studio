from datetime import datetime
import json
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import api_daily_ops

def test_reconcile():
    tasks_file = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish_tasks.json")
    accounts_file = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/accounts.json")

    accounts = json.loads(accounts_file.read_text())
    acc_map = {a["id"]: a for a in accounts}

    tasks = json.loads(tasks_file.read_text())
    now = datetime.now()
    print(f"Current now: {now}")

    for t in tasks:
        if t.get("status") in ["待发布", "待发布(建议定时)", "待发布(平台定时)"]:
            aid = t.get("account_id")
            acc = acc_map.get(aid, {})
            acc_key = acc.get("key") or f"{acc.get('platform')}_{acc.get('slot')}"
            orig_time = t.get("publish_time")
            safe_time = api_daily_ops.resolve_safe_publish_time(
                account_key=acc_key,
                account_id=aid,
                desired_time=orig_time,
                base_time=now,
                avoid_conflicts=True,
            )
            print(f"Task: {t.get('title')[:15]}... | Acc: {acc_key} | Orig: {orig_time} -> Safe: {safe_time}")

if __name__ == "__main__":
    test_reconcile()
