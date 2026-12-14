import sys
from pathlib import Path

ROOT = Path("/path/to/home/csMVP/agri_studio")
sys.path.insert(0, str(ROOT))

import api_matrix_publish

def check_current_state():
    state = api_matrix_publish.list_state()
    tasks = state.get("tasks", [])
    print(f"Total tasks in state: {len(tasks)}")
    for t in tasks:
        st = t.get("status")
        pt = t.get("publish_time")
        aname = t.get("account_name")
        title = t.get("title", "")[:20]
        print(f"Task: {title} | {aname} | Status: {st} | PublishTime: {pt}")

    # Check job_1792138254026_6085
    job = api_matrix_publish.get_fast_mix_job("job_1792138254026_6085")
    results = (job.get("result") or {}).get("results", [])
    print(f"\nJob 6085 results ({len(results)} items):")
    for r in results:
        name = (r.get("name") or r.get("title", ""))[:20]
        aname = r.get("target_account_name")
        pt = r.get("publish_time")
        print(f"Result: {name} | {aname} | PublishTime: {pt}")

if __name__ == "__main__":
    check_current_state()
