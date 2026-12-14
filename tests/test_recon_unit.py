import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import api_daily_ops
import api_matrix_publish

def test_reconcile_function():
    tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
    jobs = api_matrix_publish._read_json(api_matrix_publish.MIX_JOBS_FILE, {})

    # Call the logic we designed
    print("Testing reconciliation logic...")
    reconciled_tasks, tasks_changed = api_matrix_publish._reconcile_tasks_in_memory(tasks)
    print(f"Orphan reconciliation tasks changed: {tasks_changed}")

    # Inspect pending tasks before and after
    pending_before = [t for t in reconciled_tasks if t.get("status") in ["待发布", "待发布(建议定时)", "待发布(平台定时)"]]
    print(f"Pending tasks count: {len(pending_before)}")
    for t in pending_before:
        print(f"  Before: {t.get('title')[:15]} | {t.get('account_name')} | {t.get('publish_time')}")

if __name__ == "__main__":
    test_reconcile_function()
