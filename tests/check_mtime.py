from pathlib import Path
import os
import time

tasks_path = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish_tasks.json")
stat = tasks_path.stat()
print("mtime:", stat.st_mtime, time.ctime(stat.st_mtime))
print("size:", stat.st_size)
