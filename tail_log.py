# -*- coding: utf-8 -*-
from pathlib import Path

p = Path("/path/to/home/csMVP/agri_studio/agri_studio_runtime.log")
if p.exists():
    lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
    print("Total lines:", len(lines))
    for line in lines[-30:]:
        print(line)
