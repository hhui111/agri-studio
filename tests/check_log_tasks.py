from pathlib import Path

# 检查最近的任务操作日志
log_file = Path("/path/to/home/csMVP/agri_studio/agri_studio.log")
lines = log_file.read_text(encoding="utf-8", errors="ignore").splitlines()
for l in lines:
    if "pub_ylhtd2026091501" in l or "publish_tasks" in l or "sync_results" in l:
        print(l)
