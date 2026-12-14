import subprocess
from pathlib import Path

work_dir = Path("/tmp/real_shot_4promos_ylhtd2026091501/promo_01")
out_dir = Path("/path/to/home/csMVP/agri_studio/tests")
for seg in ["seg1.mp4", "seg2.mp4", "seg3.mp4", "seg4.mp4"]:
    f = work_dir / seg
    out_png = out_dir / f"{seg}.jpg"
    cmd = ["ffmpeg", "-y", "-ss", "00:00:02", "-i", str(f), "-vframes", "1", str(out_png)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    print(f"Extracted {out_png.name}, size={out_png.stat().st_size if out_png.exists() else 0}")
    if res.returncode != 0:
        print("Error:", res.stderr[:200])
