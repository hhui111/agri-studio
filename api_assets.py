#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, re
from pathlib import Path

# 路径对齐
LIVE_PORTRAIT_DIR = Path.home() / "LivePortrait"
WORK_DIR    = LIVE_PORTRAIT_DIR / "agri_studio_jobs"
OUTPUT_DIR  = LIVE_PORTRAIT_DIR / "agri_final_output"
VOICE_DIR   = LIVE_PORTRAIT_DIR / "voice_tmp"
PHOTO_DIR   = LIVE_PORTRAIT_DIR / "agri_photo_lib"
LOGO_PATH   = PHOTO_DIR / "logo" / "logo.png"

# 数字人形象目录
AVATAR_DIRS = [
    LIVE_PORTRAIT_DIR / "agri_photo_lib" / "human_experts",
    LIVE_PORTRAIT_DIR / "assets" / "examples" / "source" / "human_experts"
]

# 驱动视频目录
DRIVING_DIRS = [
    LIVE_PORTRAIT_DIR / "assets" / "examples" / "driving",
    Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts/driving_videos")
]

ANIMATIONS_DIR = LIVE_PORTRAIT_DIR / "animations"
AGRI_VOICE_LIB = LIVE_PORTRAIT_DIR / "agri_voice_lib"
VOICE_LIB      = LIVE_PORTRAIT_DIR / "voice_lib"

def ensure_dirs():
    for d in [WORK_DIR, OUTPUT_DIR, VOICE_DIR, PHOTO_DIR, ANIMATIONS_DIR, AGRI_VOICE_LIB] + AVATAR_DIRS + DRIVING_DIRS:
        d.mkdir(parents=True, exist_ok=True)

def list_voices():
    voices = []
    # 仅扫描用户专属音频库，不再扫描临时文件夹
    scan_dirs = [AGRI_VOICE_LIB]
    for d in scan_dirs:
        if d.exists():
            for f in d.rglob("*"):
                if f.is_file() and f.suffix.lower() in [".wav", ".mp3", ".m4a"]:
                    name = f.stem
                    # 过滤掉可能的残留临时前缀
                    if name.startswith("studio_") or name.startswith("voice_1"): continue
                    
                    if "本人" in name or "原声" in name:
                        voices.append({"name": f"👤 本人：{name}", "path": str(f)})
                    else:
                        voices.append({"name": f"🎙️ 录音：{name}", "path": str(f)})
    
    # 扩充专家音色库
    voices.append({"name": "🎙️ 专家：云阳 (磁性男声)", "path": "edge-tts:zh-CN-YunyangNeural"})
    voices.append({"name": "🎙️ 专家：云希 (阳光男声)", "path": "edge-tts:zh-CN-YunxiNeural"})
    voices.append({"name": "🎙️ 专家：云健 (沉稳男声)", "path": "edge-tts:zh-CN-YunjianNeural"})
    voices.append({"name": "🎙️ 专家：晓晓 (亲切女声)", "path": "edge-tts:zh-CN-XiaoxiaoNeural"})
    voices.append({"name": "🎙️ 专家：晓依 (知性女声)", "path": "edge-tts:zh-CN-XiaoyiNeural"})
    voices.append({"name": "🎙️ 专家：晓墨 (情感女声)", "path": "edge-tts:zh-CN-XiaomoNeural"})
    
    seen = set()
    unique_voices = []
    for v in voices:
        if v['path'] not in seen:
            unique_voices.append(v)
            seen.add(v['path'])
    return sorted(unique_voices, key=lambda x: x['name'])

def list_avatars():
    avatars = []
    for d in AVATAR_DIRS:
        if d.exists():
            for f in d.iterdir():
                if f.is_file() and f.suffix.lower() in [".png", ".jpg", ".jpeg"]:
                    avatars.append({"name": f.stem, "full_path": str(f)})
    return sorted(avatars, key=lambda x: x['name'])

def list_driving_videos():
    videos = []
    for d in DRIVING_DIRS:
        if d.exists():
            for f in d.iterdir():
                if f.is_file() and f.suffix.lower() in [".mp4", ".mov", ".avi"]:
                    videos.append({"name": f.name, "full_path": str(f)})
    return sorted(videos, key=lambda x: x['name'])

def list_rvc_models():
    """扫描 RVC 的权重模型 (.pth)"""
    rvc_weights_dir = Path.home() / "RVC" / "assets" / "weights"
    models = []
    if rvc_weights_dir.exists():
        for f in rvc_weights_dir.glob("*.pth"):
            if f.is_file():
                models.append({"name": f.stem, "path": f.name})
    return sorted(models, key=lambda x: x['name'])

def handle_upload(data, filename, upload_type):
    try:
        ensure_dirs()
        filename = Path(filename).name
        allowed_extensions = {
            "avatar": {".png", ".jpg", ".jpeg", ".webp"},
            "voice": {".wav", ".mp3", ".ogg", ".flac", ".m4a"},
            "driving_video": {".mp4", ".mov", ".avi", ".mkv"}
        }
        ext = Path(filename).suffix.lower()
        if ext not in allowed_extensions.get(upload_type, set()):
            return {"success": False, "error": f"Invalid file extension: {ext}"}

        if upload_type == "avatar": save_path = AVATAR_DIRS[0] / filename
        elif upload_type == "voice": save_path = AGRI_VOICE_LIB / filename
        elif upload_type == "driving_video": save_path = DRIVING_DIRS[1] / filename
        else: return {"success": False, "error": "Unknown type"}
        
        with open(save_path, "wb") as f:
            f.write(data)
        return {"success": True, "name": filename, "path": str(save_path)}
    except Exception as e:
        return {"success": False, "error": str(e)}
