from pathlib import Path

p = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish_tasks.json")
print("path:", p)
print("is_symlink:", p.is_symlink())
print("resolve():", p.resolve())
