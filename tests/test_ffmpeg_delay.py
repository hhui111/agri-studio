#!/usr/bin/env python3
import subprocess, shutil
from pathlib import Path

FFMPEG_BIN = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"

def main():
    print("Testing FFmpeg audio delay and apad...")
    
    # Create a dummy audio file if it doesn't exist
    audio_in = Path("/tmp/test_video_pipeline/test_audio.wav")
    video_in = Path("/tmp/test_video_pipeline/seg_000.mp4")
    out_file = Path("/tmp/test_delay_output.mp4")
    
    if not audio_in.exists() or not video_in.exists():
        print("Required test files not found. Run test_pipeline.py first.")
        return
        
    # Test command with adelay and apad
    cmd = [
        FFMPEG_BIN, "-y", "-i", str(video_in), "-i", str(audio_in),
        "-filter_complex", "[1:a]adelay=1500|1500,apad[aout]",
        "-map", "0:v", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-shortest",
        str(out_file)
    ]
    
    print("Running cmd:", " ".join(cmd))
    res = subprocess.run(cmd, capture_output=True, text=True)
    print("Return code:", res.returncode)
    if res.returncode != 0:
        print("Error Stderr:")
        print(res.stderr)
    else:
        print("Success! Output exists:", out_file.exists(), "size:", out_file.stat().st_size)

if __name__ == "__main__":
    main()
