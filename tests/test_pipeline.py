#!/usr/bin/env python3
import sys, shutil
from pathlib import Path

scripts_dir = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts")
sys.path.append(str(scripts_dir))

import api_video

def main():
    print("Testing api_video.ffmpeg_assemble with cover and ending...")
    
    test_dir = Path("/tmp/test_video_pipeline")
    img_path = test_dir / "input_img.jpg"
    logo_path = test_dir / "logo.png"
    audio_path = test_dir / "test_audio.wav"
    final_path = test_dir / "output_video_with_cover.mp4"
    
    frame_dir = test_dir / "frames"
    tts_text = "四川成都温江高标准水田正式对外招商啦！欢迎合作。"
    
    assets = api_video.prepare_frames([str(img_path)], [tts_text], logo_path, frame_dir)
    duration = api_video.get_duration(audio_path)
    
    success = api_video.ffmpeg_assemble(
        assets=assets,
        audio_path=str(audio_path),
        avatar_path=None,
        final_path=final_path,
        duration=duration,
        is_full_video=True,
        cover_title="四川成都双流高标准水稻田",
        show_ending=True
    )
    print(f"Assembly success? {success}, exists: {final_path.exists()}, size: {final_path.stat().st_size if final_path.exists() else 0}")

if __name__ == "__main__":
    main()
