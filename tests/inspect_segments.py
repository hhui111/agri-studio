import json
import subprocess
from pathlib import Path
from datetime import datetime

work_dir = Path("/tmp/real_shot_4promos_ylhtd2026091501")
p1 = work_dir / "promo_01"

print("Files in promo_01:")
for f in sorted(p1.iterdir()):
    mtime = datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    print(f"  {mtime} | {f.stat().st_size:10d} | {f.name}")

# 用 ffprobe 检查 seg1, seg2, seg3, seg4 的时长和流信息
for seg_name in ["seg1.mp4", "seg2.mp4", "seg3.mp4", "seg4.mp4", "bg_concat.mp4"]:
    seg_file = p1 / seg_name
    if seg_file.exists():
        cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration,size:stream=width,height,r_frame_rate", "-of", "json", str(seg_file)]
        res = subprocess.run(cmd, capture_output=True, text=True)
        try:
            data = json.loads(res.stdout)
            fmt = data.get("format", {})
            dur = fmt.get("duration", "N/A")
            print(f"{seg_name}: dur={dur}s, size={fmt.get('size')} bytes")
        except Exception as e:
            print(f"{seg_name}: error {e}")
