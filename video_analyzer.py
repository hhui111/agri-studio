import os
import json
import shutil
import subprocess
from pathlib import Path
from datetime import datetime
import cv2
import numpy as np
import base64

from prompt_text_policy import normalize_visual_prompt

# 配置
UPLOAD_DIR = Path.home() / ".openclaw" / "video_uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

ARK_MODEL = os.environ.get("CLIAPI_VISION_MODEL", "gemini-3-flash")

def analyze_frame(image_path):
    """调用LLM Vision分析单帧画面内容"""
    with open(image_path, "rb") as f:
        base64_image = base64.b64encode(f.read()).decode('utf-8')
    prompt = "请描述这张图片的画面内容，重点说清楚：这是什么场景？有什么物体？人物/主体在做什么？构图景别是什么（全景/近景/特写）？颜色是什么样的？控制在50字以内，简洁描述。"
    try:
        import llm_router
        result = llm_router.complete_vision(prompt, [base64_image], max_tokens=120, timeout=45)
        text = str((result or {}).get("text") or "").strip()
        return text or "无法分析画面内容"
    except Exception as e:
        print(f"[Vision] Frame analysis failed: {e}")
        return "无法分析画面内容"

def get_video_info(video_path):
    """提取视频基础信息：时长、分辨率、帧率、帧数"""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None
    
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS)
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    duration = frame_count / fps if fps > 0 else 0
    
    cap.release()
    
    # 判断比例类型
    ratio = width / height
    if 0.50 <= ratio <= 0.60:
        ratio_type = "9:16 竖屏"
    elif 1.70 <= ratio <= 1.85:
        ratio_type = "16:9 横屏"
    else:
        ratio_type = f"{width}:{height}"
    
    return {
        "width": width,
        "height": height,
        "fps": fps,
        "frame_count": frame_count,
        "duration": duration,
        "ratio_type": ratio_type
    }

def extract_key_frames(video_path, output_dir, max_frames=15):
    """按每秒一帧提取关键帧"""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return []
    
    fps = cap.get(cv2.CAP_PROP_FPS)
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    duration = frame_count / fps
    
    # 每秒提取一帧，不超过最大数量
    interval = int(fps) if fps > 0 else 1
    frames_extracted = []
    count = 0
    
    while cap.isOpened() and len(frames_extracted) < max_frames:
        ret, frame = cap.read()
        if not ret:
            break
        
        if count % interval == 0:
            timestamp = count / fps
            frame_path = output_dir / f"frame_{count:04d}_{timestamp:.1f}s.jpg"
            cv2.imwrite(str(frame_path), frame)
            frames_extracted.append({
                "path": frame_path,
                "timestamp": timestamp
            })
        
        count += 1
    
    cap.release()
    return frames_extracted

def extract_audio(video_path, output_wav):
    """提取音频用于ASR"""
    cmd = [
    "ffmpeg", "-y", "-i", str(video_path),
    "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le",
    str(output_wav)
    ]
    try:
        subprocess.run(cmd, capture_output=True, timeout=120)
        return output_wav.exists()
    except Exception:
        return False

def call_asr(audio_path):
    """调用ASR识别文案"""
    # ASR 当前不调用外部模型；如后续启用，必须接入统一豆包/本地 ASR 配置
    try:
        # 这里简化处理，实际使用可以集成openai-whisper本地
        # 先返回空，后面可以补全
        return ""
    except Exception as e:
        print(f"[ASR] Error: {e}")
        return ""

def analyze_video_structure(info, frames, asr_text):
    """调用LLM分析视频结构和风格"""
    
    frame_desc_text = "\n".join([f"- {f['timestamp']:.1f}秒: {f['description']}" for f in frames])
    
    prompt = f"""你是专业的短视频拆解分析师。请根据以下提取的视频关键帧描述和音频文案，分析这个视频的：
1. 整体结构（分时间段描述每个时间段做了什么）
2. 节奏特点（镜头切换频率、整体时长控制）
3. 拍摄角度（第一/第三人称、景别运用特点）
4. 色彩风格（主色调、光影特点）
5. 核心带货/表达逻辑

重要限制：
- **过滤掉水印、logo、文字字幕相关内容**，不要分析水印，不要在结果中描述水印
- 忽略所有二维码、文字、贴纸位置，只分析画面主体内容

视频基础信息：
- 时长: {info['duration']:.1f}秒
- 分辨率: {info['width']} × {info['height']}
- 比例: {info['ratio_type']}

关键帧内容（按时间顺序）:
{frame_desc_text}

识别到的音频文案:
{asr_text or '未识别到有效音频'}

请用简洁的中文分段分析，重点讲结构、节奏、镜头运用。不要太冗长。"""

    try:
        import llm_router
        result = llm_router.complete(prompt, max_tokens=800, temperature=0.7)
        return str((result or {}).get("text") or "").strip() or "分析失败，无法获取结构分析。"
    except Exception as e:
        print(f"[Analysis] LLM error: {e}")
        return "分析失败，无法获取结构分析。"

def generate_prompts(analysis, asr_text, info, prompt_count=2):
    """根据分析结果生成N段同款风格的AI视频生成提示词"""
    
    ratio = info['ratio_type']
    duration = f"{int(round(info['duration']))}秒"
    
    prompt = f"""基于以下短视频拆解分析，生成{prompt_count}段 {duration} {ratio} 的AI视频生成提示词。

要求：
1. 严格保持原视频的**结构、节奏、拍摄风格**，相似度保持约 **60%** 即可，保留核心结构但允许内容/场景有合理变化，不要完全一样
2. 每段提示词要包含：时间段划分、画面内容、运镜、风格要求
3. 保持和原视频相同的带货逻辑和表达方式
4. {prompt_count}段提示词之间要有细微差异（不同的开场角度或展示顺序），不要完全重复
5. 提示词要适合Pika/Runway/Sora等AI视频生成模型使用
6. **严禁在视频中出现清晰可辨识或乱码的文字、字幕、水印、logo**；合同、文件、证件、牌匾、包装、屏幕等文字载体可以真实存在，但必须采用远景、小比例、侧拍、遮挡或虚焦使内容不可辨识，保留自然排版纹理，严禁纯空白载体

原视频拆解分析：
{analysis}

原视频音频文案：
{asr_text or '无音频文案'}

请输出JSON格式，格式如下：
{{
  "prompts": [
    "第一段完整提示词...",
    "第二段完整提示词...",
    ... 根据prompt_count数量输出 ...
  ]
}}
只输出JSON，不要其他内容。"""

    try:
        import llm_router
        result = llm_router.complete_writing(
            prompt,
            max_tokens=max(4096, 1500 * int(prompt_count or 1)),
            json_mode=True,
            timeout=180,
        )
        content = str((result or {}).get("text") or "").strip()
        
        # 尝试解析JSON
        # 移除可能的markdown包裹
        content = content.replace("```json", "").replace("```", "").strip()
        data = json.loads(content)
        prompts = data.get("prompts", [])
        
        # 确保数量正确
        while len(prompts) < prompt_count:
            prompts.append(f"{duration} {ratio} 同款风格农产品展示短视频，第一视角。")
        return [normalize_visual_prompt(item) for item in prompts[:prompt_count]]
    except Exception as e:
        print(f"[Generate] LLM error: {e}")
        default_prompts = []
        for i in range(prompt_count):
            default_prompts.append(f"{duration} {ratio} 同款风格短视频，保持原视频结构节奏，相似度约60%。")
        return [normalize_visual_prompt(item) for item in default_prompts]

def process_uploaded_video(video_path, session_id, prompt_count=2):
    """完整处理流程"""
    # 创建工作目录
    work_dir = UPLOAD_DIR / session_id
    work_dir.mkdir(parents=True, exist_ok=True)
    
    # 1. 获取视频信息
    info = get_video_info(video_path)
    if not info:
        return {"success": False, "error": "无法读取视频文件"}
    
    # 2. 提取关键帧
    frames = extract_key_frames(video_path, work_dir)
    if not frames:
        return {"success": False, "error": "无法提取视频帧"}
    
    # 3. 对每一帧进行视觉分析（调用LLM Vision）
    for f in frames:
        f['description'] = analyze_frame(f['path'])
    
    # 提取音频做ASR（占位，实际可以补全）
    asr_text = ""
    
    # 4. 分析结构
    structure_analysis = analyze_video_structure(info, frames, asr_text)
    
    # 5. 生成提示词
    prompts = generate_prompts(structure_analysis, asr_text, info, prompt_count)
    
    return {
        "success": True,
        "duration": info['duration'],
        "width": info['width'],
        "height": info['height'],
        "total_frames": len(frames),
        "ratio_type": info['ratio_type'],
        "structure_analysis": structure_analysis,
        "asr_text": asr_text,
        "prompts": prompts
    }
