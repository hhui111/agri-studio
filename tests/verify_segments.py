import subprocess
from pathlib import Path

pdir = Path("/path/to/home/csMVP/agri_studio/tests/test_pdir/promo_01")
for seg in ["seg1.mp4", "seg2.mp4", "seg3.mp4", "seg4.mp4"]:
    seg_file = pdir / seg
    out_frame = pdir / f"{seg}.frame.jpg"
    cmd = ["ffmpeg", "-y", "-ss", "00:00:02", "-i", str(seg_file), "-vframes", "1", str(out_frame)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    size = out_frame.stat().st_size if out_frame.exists() else 0
    print(f"{seg}: size={seg_file.stat().st_size} bytes -> extracted frame {out_frame.name} ({size} bytes)")

# 检查 bg_sig.txt
sig_file = pdir / "bg_sig.txt"
if sig_file.exists():
    print("\nbg_sig.txt content:")
    print(sig_file.read_text(encoding="utf-8"))
