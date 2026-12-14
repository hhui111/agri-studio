import os
from pathlib import Path

p = Path("/path/to/home/csMVP/agri_studio")
for f in sorted(p.iterdir()):
    if f.is_file() and f.suffix in [".py", ".json", ".js", ".html"]:
        print(f"{f.name} ({f.stat().st_size} bytes)")
