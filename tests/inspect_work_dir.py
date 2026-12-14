import os
import json
from pathlib import Path
from datetime import datetime

work_dir = Path("/tmp/real_shot_4promos_ylhtd2026091501")
if work_dir.exists():
    print(f"work_dir exists: {work_dir}")
    for item in sorted(work_dir.iterdir()):
        mtime = datetime.fromtimestamp(item.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        if item.is_file():
            print(f"FILE: {mtime} | {item.stat().st_size} bytes | {item.name}")
        elif item.is_dir():
            print(f"DIR : {mtime} | {item.name}/")
            for sub in sorted(item.iterdir())[:10]:
                sub_mtime = datetime.fromtimestamp(sub.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                print(f"  -> {sub_mtime} | {sub.name}")
else:
    print(f"work_dir {work_dir} does NOT exist")
