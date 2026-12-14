from pathlib import Path
import os
import time

p = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish_tasks.json")
stat = p.stat()
print("File:", p)
print("Size:", stat.st_size)
print("mtime:", time.ctime(stat.st_mtime))
print("is_symlink:", p.is_symlink())

# Check all files in directory
d = p.parent
print("\nFiles in directory:")
for f in d.iterdir():
    print(f"  {f.name}: size={f.stat().st_size}, mtime={time.ctime(f.stat().st_mtime)}")
