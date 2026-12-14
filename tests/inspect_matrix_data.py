import json
from pathlib import Path

def inspect_data():
    base_dir = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish")
    accounts_file = base_dir / "accounts.json"
    tasks_file = base_dir / "publish_tasks.json"
    jobs_file = base_dir / "mix_jobs.json"

    print("=== ACCOUNTS ===")
    if accounts_file.exists():
        accs = json.loads(accounts_file.read_text())
        for a in accs:
            print(f"ID: {a.get('id')}, Nick: {a.get('nickname')}, Platform: {a.get('platform')}, Key: {a.get('key')}, Slot: {a.get('slot')}")

    print("\n=== PENDING TASKS ===")
    if tasks_file.exists():
        tasks = json.loads(tasks_file.read_text())
        for t in tasks:
            if t.get("status") in ["待发布", "待发布(建议定时)", "待发布(平台定时)"]:
                print(f"Task: {t.get('title')}, Status: {t.get('status')}, Account: {t.get('account_name')}/{t.get('account_id')}, PubTime: {t.get('publish_time')}")

    print("\n=== LATEST COMPLETED JOB RESULTS ===")
    if jobs_file.exists():
        jobs = json.loads(jobs_file.read_text())
        for jid, j in list(jobs.items())[-2:]:
            print(f"Job: {jid}, Status: {j.get('status')}")
            for r in (j.get("result") or {}).get("results", []):
                print(f"  Result: {r.get('title') or r.get('name')}, Status: {r.get('status')}, TargetAcc: {r.get('target_account_name')}/{r.get('target_account_id')}, PubTime: {r.get('publish_time')}")

if __name__ == "__main__":
    inspect_data()
