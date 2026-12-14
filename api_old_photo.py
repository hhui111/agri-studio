import os
import time
import base64
import json
import subprocess
import cv2
import numpy as np
from pathlib import Path
from typing import Dict, Any

WORKSPACE_ROOT = Path(__file__).resolve().parent
STATIC_OLD_PHOTO_DIR = WORKSPACE_ROOT / "web" / "static" / "old_photo"
UPLOADS_DIR = STATIC_OLD_PHOTO_DIR / "uploads"
RESTORED_DIR = STATIC_OLD_PHOTO_DIR / "restored"
VIDEOS_DIR = STATIC_OLD_PHOTO_DIR / "videos"
SAMPLES_DIR = STATIC_OLD_PHOTO_DIR / "samples"

for d in [UPLOADS_DIR, RESTORED_DIR, VIDEOS_DIR, SAMPLES_DIR]:
    d.mkdir(parents=True, exist_ok=True)

EDGE_TTS_BIN = "/opt/miniconda3/bin/edge-tts"
FFMPEG_BIN = "/opt/homebrew/bin/ffmpeg"

# AI 修复在独立环境里跑（ModelScope 依赖不装进 Studio 环境）
AI_PYTHON = Path.home() / "csMVP" / "photo_restore_env" / "bin" / "python"
AI_SCRIPT = WORKSPACE_ROOT / "photo_restore_ai.py"
AI_TIMEOUT_SEC = 600
# 清晰度档位 → 送进模型的长边（输出约两倍）
QUALITY_MAX_SIDE = {"hd": 1600, "4k": 1920}

# 先发给买家看效果的小图：压小、加满屏斜水印，拿去也没法直接用
PREVIEW_DIR = STATIC_OLD_PHOTO_DIR / "previews"
PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
PREVIEW_LONG_SIDE = 800
PREVIEW_FONT = "/System/Library/Fonts/STHeiti Medium.ttc"
PREVIEW_TEXT = "效果预览 · 付款后发高清原图"


def _make_watermark_preview(src: Path, dst: Path, text: str = PREVIEW_TEXT) -> Dict[str, Any]:
    from PIL import Image, ImageDraw, ImageFont

    im = Image.open(src).convert("RGB")
    im.thumbnail((PREVIEW_LONG_SIDE, PREVIEW_LONG_SIDE), Image.LANCZOS)
    w, h = im.size
    size = max(20, w // 18)
    font = ImageFont.truetype(PREVIEW_FONT, size)
    # 先在一张大透明图上横着铺满文字，再整体旋转 30 度贴上去，避免旋转后边角漏空
    side = int((w ** 2 + h ** 2) ** 0.5) + size * 2
    layer = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    tw = int(d.textlength(text, font=font))
    step_x, step_y = tw + size * 2, size * 4
    for row, y in enumerate(range(0, side, step_y)):
        for x in range(-(row % 2) * step_x // 2, side, step_x):
            d.text((x + 2, y + 2), text, font=font, fill=(0, 0, 0, 70))  # 暗影，亮背景上也看得见
            d.text((x, y), text, font=font, fill=(255, 255, 255, 110))
    layer = layer.rotate(30, resample=Image.BICUBIC)
    left, top = (side - w) // 2, (side - h) // 2
    layer = layer.crop((left, top, left + w, top + h))
    out = Image.alpha_composite(im.convert("RGBA"), layer).convert("RGB")
    out.save(dst, "JPEG", quality=70)
    return {"url": f"/static/old_photo/previews/{dst.name}", "width": w, "height": h}


def _restore_image_ai(input_path: Path, output_path: Path, colorize: str = "auto", quality: str = "hd") -> Dict[str, Any]:
    """本地 AI 修复：去划痕 → GPEN 人脸修复并放大 2 倍 → 黑白/泛黄照自动上色。"""
    if not AI_PYTHON.exists():
        raise RuntimeError("AI 修复环境不存在：~/csMVP/photo_restore_env")
    max_side = QUALITY_MAX_SIDE.get(quality, 1600)
    if colorize not in ("auto", "yes", "no"):
        colorize = "auto"
    cmd = [str(AI_PYTHON), "-I", str(AI_SCRIPT), str(input_path), str(output_path),
           "--max-side", str(max_side), "--colorize", colorize]
    env = dict(os.environ, OMP_NUM_THREADS="4", VECLIB_MAXIMUM_THREADS="4")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(WORKSPACE_ROOT), env=env)
    # Studio 由 launchd 以后台优先级启动，子进程会继承节流，CPU/GPU 慢到像卡死；这里把子进程提回正常优先级
    subprocess.run(["/usr/sbin/taskpolicy", "-B", "-t", "0", "-l", "0", "-p", str(proc.pid)],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    try:
        out_b, err_b = proc.communicate(timeout=AI_TIMEOUT_SEC)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        raise RuntimeError(f"AI 修复超时（超过 {AI_TIMEOUT_SEC} 秒）")
    lines = [l for l in out_b.decode("utf-8", errors="ignore").splitlines() if l.strip().startswith("{")]
    info = json.loads(lines[-1]) if lines else {}
    if proc.returncode != 0 or not info.get("ok"):
        tail = err_b.decode("utf-8", errors="ignore").strip().splitlines()[-3:]
        raise RuntimeError("AI 修复失败：" + (info.get("error") or " | ".join(tail) or "未知错误"))
    return {
        "width": info["width"],
        "height": info["height"],
        "colorized": info.get("colorized", False),
        "scratch_pixels": info.get("scratch_pixels", 0),
        "seconds": info.get("seconds"),
        "output_path": str(output_path),
        "url": f"/static/old_photo/restored/{output_path.name}",
    }


def _restore_image_cv(input_path: Path, output_path: Path, enhancement_level: str = "balanced") -> Dict[str, Any]:
    """
    使用 OpenCV 保边滤波、CLAHE 自适应直方图均衡与反掩模锐化算法进行高质量老照片修复。
    """
    img = cv2.imread(str(input_path))
    if img is None:
        raise ValueError("无法解析图像文件，请检查格式是否为 JPG/PNG/WEBP")

    # 1. 颜色空间转换 LAB
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)

    # 2. CLAHE (对 L 通道自适应直方图均衡，恢复泛黄/褪色/暗部细节)
    clip_limit = 2.0 if enhancement_level == "mild" else (3.5 if enhancement_level == "deep" else 2.5)
    clahe = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=(8, 8))
    cl = clahe.apply(l)

    # 3. 双边滤波保边去噪 (去除老照片颗粒、轻微霉斑和噪点)
    cl_denoised = cv2.bilateralFilter(cl, d=7, sigmaColor=50, sigmaSpace=50)

    # 4. 反掩模锐化 (提高毛发、眼睛、衣服轮廓清晰度)
    blurred = cv2.GaussianBlur(cl_denoised, (0, 0), sigmaX=3.0)
    sharpened_l = cv2.addWeighted(cl_denoised, 1.4, blurred, -0.4, 0)

    # 5. 合并通道
    merged_lab = cv2.merge((sharpened_l, a, b))
    restored_bgr = cv2.cvtColor(merged_lab, cv2.COLOR_LAB2BGR)

    # 6. 色调微调（减少偏黄，还原自然通透感）
    if enhancement_level == "deep":
        # 适度增加色彩饱和度
        hsv = cv2.cvtColor(restored_bgr, cv2.COLOR_BGR2HSV)
        h, s, v = cv2.split(hsv)
        s = cv2.multiply(s, 1.15)
        s = np.clip(s, 0, 255).astype(np.uint8)
        restored_bgr = cv2.cvtColor(cv2.merge((h, s, v)), cv2.COLOR_HSV2BGR)

    cv2.imwrite(str(output_path), restored_bgr, [cv2.IMWRITE_JPEG_QUALITY, 95])
    return {
        "width": restored_bgr.shape[1],
        "height": restored_bgr.shape[0],
        "output_path": str(output_path),
        "url": f"/static/old_photo/restored/{output_path.name}"
    }


def _generate_video_ffmpeg(img_path: Path, audio_path: Path, output_video_path: Path, duration_sec: int = 5) -> Dict[str, Any]:
    """
    通过 FFmpeg 渲染 Ken Burns 缓慢推镜纪念短视频 (720x1280 竖屏)。
    """
    total_frames = int(duration_sec * 25)
    # zoompan 从 1.0 慢慢放大到 1.12，中心对称推进
    filter_expr = (
        f"[0:v]scale=720:1280:force_original_aspect_ratio=decrease,"
        f"pad=720:1280:(ow-iw)/2:(oh-ih)/2:color=black,"
        f"zoompan=z='min(zoom+0.0012,1.15)':d={total_frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=720x1280:fps=25[v]"
    )

    cmd = [
        FFMPEG_BIN, "-y",
        "-loop", "1", "-i", str(img_path),
        "-i", str(audio_path),
        "-filter_complex", filter_expr,
        "-map", "[v]", "-map", "1:a",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
        "-shortest",
        str(output_video_path)
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg 渲染失败: {res.stderr.decode('utf-8', errors='ignore')}")

    return {
        "output_path": str(output_video_path),
        "url": f"/static/old_photo/videos/{output_video_path.name}"
    }


def route(action: str, body: Dict[str, Any]) -> Dict[str, Any]:
    """
    老照片工作坊后端路由调度
    """
    try:
        if action == "old_photo_restore":
            # 接收 base64 图像或服务器本地路径
            image_data = body.get("image_data")
            image_path_str = body.get("image_path")
            enhancement_level = body.get("enhancement_level", "balanced")
            engine = body.get("engine", "ai")  # ai=本地模型修复；basic=只调对比度和锐化
            colorize = body.get("colorize", "auto")
            quality = body.get("quality", "hd")

            ts = int(time.time() * 1000)
            input_file = UPLOADS_DIR / f"upload_{ts}.jpg"

            if image_data:
                # 剔除 data:image/xxx;base64, 前缀
                if "," in image_data:
                    image_data = image_data.split(",", 1)[1]
                with open(input_file, "wb") as f:
                    f.write(base64.b64decode(image_data))
            elif image_path_str and os.path.exists(image_path_str) and \
                    Path(image_path_str).resolve().is_relative_to(STATIC_OLD_PHOTO_DIR.resolve()):
                input_file = Path(image_path_str)
            else:
                # 默认使用示例老照片
                input_file = SAMPLES_DIR / "vintage_sample_1.jpg"

            output_file = RESTORED_DIR / f"restored_{ts}.jpg"
            if engine == "basic":
                meta = _restore_image_cv(input_file, output_file, enhancement_level=enhancement_level)
                meta.update(colorized=False, scratch_pixels=0)
            else:
                meta = _restore_image_ai(input_file, output_file, colorize=colorize, quality=quality)

            preview = _make_watermark_preview(output_file, PREVIEW_DIR / f"preview_{ts}.jpg")

            return {
                "success": True,
                "data": {
                    "original_url": f"/static/old_photo/uploads/{input_file.name}" if input_file.parent == UPLOADS_DIR else f"/static/old_photo/samples/{input_file.name}",
                    "restored_url": meta["url"],
                    "restored_path": meta["output_path"],
                    "width": meta["width"],
                    "height": meta["height"],
                    "engine": "basic" if engine == "basic" else "ai",
                    "colorized": meta.get("colorized", False),
                    "scratch_pixels": meta.get("scratch_pixels", 0),
                    "seconds": meta.get("seconds"),
                    "preview_url": preview["url"],
                }
            }

        elif action == "old_photo_make_video":
            image_url_or_path = body.get("image_path") or body.get("restored_path")
            narration_text = (body.get("text") or "岁月从不败容颜，时光深处是故人。定格最美芳华，愿爱常伴左右。").strip()
            voice = body.get("voice", "zh-CN-XiaoxiaoNeural")

            # 寻源物理图片
            if image_url_or_path and os.path.exists(image_url_or_path):
                img_path = Path(image_url_or_path)
            else:
                # 找最新的 restored 文件或示例
                restored_files = sorted(RESTORED_DIR.glob("*.jpg"), key=os.path.getmtime, reverse=True)
                img_path = restored_files[0] if restored_files else (SAMPLES_DIR / "vintage_sample_1.jpg")

            ts = int(time.time() * 1000)
            audio_path = STATIC_OLD_PHOTO_DIR / "uploads" / f"audio_{ts}.mp3"
            video_path = VIDEOS_DIR / f"memory_video_{ts}.mp4"

            # 1. Edge-TTS 生成旁白
            cmd_tts = [
                EDGE_TTS_BIN,
                "--voice", voice,
                "--text", narration_text,
                "--write-media", str(audio_path)
            ]
            subprocess.run(cmd_tts, check=True)

            # 2. FFmpeg 合成竖屏短视频
            v_meta = _generate_video_ffmpeg(img_path, audio_path, video_path, duration_sec=5)

            return {
                "success": True,
                "data": {
                    "video_url": v_meta["url"],
                    "video_path": v_meta["output_path"],
                    "audio_url": f"/static/old_photo/uploads/{audio_path.name}",
                    "text": narration_text
                }
            }

        elif action == "old_photo_get_samples":
            samples = []
            for p in SAMPLES_DIR.glob("*.*"):
                if p.suffix.lower() in [".jpg", ".png", ".mp4"]:
                    samples.append({
                        "name": p.name,
                        "url": f"/static/old_photo/samples/{p.name}",
                        "type": "video" if p.suffix.lower() == ".mp4" else "image"
                    })
            return {"success": True, "samples": samples}

        else:
            return {"success": False, "error": f"未知的操作: {action}"}

    except Exception as e:
        return {"success": False, "error": str(e)}
