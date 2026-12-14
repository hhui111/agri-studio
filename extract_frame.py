import os
import subprocess
from pathlib import Path

video_dir = Path("/path/to/home/LivePortrait/matrix_publish/mix_1791762585518_1964/ai_asr_recreation/v01")
v_files = list(video_dir.glob("*.mp4"))
print("Found video files in v01:", v_files)

if v_files:
    v_path = v_files[0]
    tmpdir = os.environ.get("TMPDIR", "/tmp")
    out_img = Path(tmpdir) / "inspect_v01_frame.jpg"
    cmd = [
        "ffmpeg", "-y",
        "-ss", "0.5",
        "-i", str(v_path),
        "-vframes", "1",
        "-update", "1",
        str(out_img),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    print("FFmpeg return code:", r.returncode)
    print("Output exists:", out_img.exists(), "size:", out_img.stat().st_size if out_img.exists() else 0)
    print("Output path:", str(out_img))
