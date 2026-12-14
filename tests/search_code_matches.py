import re
from pathlib import Path

# 搜索所有 py 文件中是否有针对 pub_ylhtd2026091501 或 任务过滤的代码
for py_file in Path("/path/to/home/csMVP/agri_studio").glob("**/*.py"):
    if "test" in py_file.name or ".backup" in py_file.name:
        continue
    content = py_file.read_text(encoding="utf-8", errors="ignore")
    if "pub_ylhtd2026091501" in content or "delete_publish_task" in content:
        print(f"Match in {py_file}")
