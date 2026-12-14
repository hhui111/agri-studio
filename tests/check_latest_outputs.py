import os
from pathlib import Path
from datetime import datetime

p = Path("/path/to/home/Documents/账号管理与视频分发（Agri Matrix）/04_成片与矩阵发布/03_成品视频库")
if p.exists():
    files = list(p.glob("*.*"))
    files.sort(key=lambda x: x.stat().st_mtime, reverse=True)
    print(f"Total files in {p}: {len(files)}")
    for f in files[:15]:
        mtime = datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        size_mb = f.stat().st_size / (1024 * 1024)
        print(f"{mtime} | {size_mb:6.2f}MB | {f.name}")
else:
    print(f"{p} does not exist")
