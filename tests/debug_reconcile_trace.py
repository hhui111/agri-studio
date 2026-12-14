import sys
from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish
import force_write_eight_tasks

tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
ylh_before = [t.get("id") for t in tasks if "ylh" in t.get("id", "").lower()]
print(f"Step 0 (After force write): {len(tasks)}, YLH ({len(ylh_before)}): {ylh_before}")

# 1. reconcile_expired_schedule_times
jobs_dict = api_matrix_publish._read_json(api_matrix_publish.MIX_JOBS_FILE, {})
res_tasks, _, _, _ = api_matrix_publish.reconcile_expired_schedule_times(tasks=tasks, mix_jobs_dict=jobs_dict, persist=True)
ylh_after_sched = [t.get("id") for t in res_tasks if "ylh" in t.get("id", "").lower()]
print(f"Step 1 (After reconcile_expired_schedule_times): {len(res_tasks)}, YLH ({len(ylh_after_sched)}): {ylh_after_sched}")

# 2. Check disk file
tasks_disk = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
ylh_disk = [t.get("id") for t in tasks_disk if "ylh" in t.get("id", "").lower()]
print(f"Step 2 (On disk): {len(tasks_disk)}, YLH ({len(ylh_disk)}): {ylh_disk}")

# 3. Now let's call list_state()
print("Calling list_state()...")
state = api_matrix_publish.list_state()
tasks_after_state = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
ylh_after_state = [t.get("id") for t in tasks_after_state if "ylh" in t.get("id", "").lower()]
print(f"Step 3 (On disk after list_state()): {len(tasks_after_state)}, YLH ({len(ylh_after_state)}): {ylh_after_state}")

# 4. Now let's call publish_task_summary()
print("Calling publish_task_summary()...")
summary = api_matrix_publish.publish_task_summary()
tasks_after_summary = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
ylh_after_summary = [t.get("id") for t in tasks_after_summary if "ylh" in t.get("id", "").lower()]
print(f"Step 4 (On disk after publish_task_summary()): {len(tasks_after_summary)}, YLH ({len(ylh_after_summary)}): {ylh_after_summary}")
