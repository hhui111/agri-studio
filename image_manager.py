#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import ssl
"""
芋灵辉 - 图片素材管理器
优先级：用户实景照片（自动裁剪竖屏）；AI 配图请走 8899 工作台（Ark Seedream/Lightning）。
通义万象/dashscope 云端生图已下线。

用法:
  python3 image_manager.py <输出目录> <主题> <提示词1> [提示词2] ...
"""

import sys
import os
import json
import time
import shutil
import urllib.request
import urllib.parse
import random
from pathlib import Path

from prompt_text_policy import normalize_visual_prompt

# ====== 用户实景照片库（你自己拍的农业照片）======
# 把你拍的农业照片放到这个目录，系统会优先使用
USER_PHOTO_DIR = Path.home() / "LivePortrait" / "agri_photo_lib"
USER_PHOTO_DIR.mkdir(parents=True, exist_ok=True)

# ====== 图片来源 ======
# v10.35.0：已下线阿里通义万象/dashscope 云端生图。AI 图片统一由火山 Ark Seedream /
# Lightning Z-Image 承担（见 api_ai_media_generation.py）；本脚本只负责本地实景照片裁剪。
COMFYUI_URL = "http://127.0.0.1:8188"

# ====== 输出尺寸（抖音/快手/视频号竖屏标准）======
OUT_WIDTH  = 1080
OUT_HEIGHT = 1920


def resize_to_portrait(src: Path, dest: Path) -> bool:
    """
    将任意尺寸照片智能裁剪为 1080×1920 竖屏（9:16）
    保留画面中心区域，不拉伸变形
    """
    w, h = OUT_WIDTH, OUT_HEIGHT
    target_ratio = w / h  # 9:16 ≈ 0.5625

    # 优先用 Pillow（质量最好）
    try:
        from PIL import Image
        img = Image.open(src)
        img_w, img_h = img.size
        img_ratio = img_w / img_h

        if img_ratio > target_ratio:
            # 图片太宽 → 左右裁切，保留中心
            new_w = int(img_h * target_ratio)
            left = (img_w - new_w) // 2
            img = img.crop((left, 0, left + new_w, img_h))
        else:
            # 图片太高 → 上下裁切，保留中心
            new_h = int(img_w / target_ratio)
            top = (img_h - new_h) // 2
            img = img.crop((0, top, img_w, top + new_h))

        img = img.resize((w, h), Image.LANCZOS)
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        img.save(str(dest), "JPEG", quality=92)
        return True
    except ImportError:
        pass
    except Exception as e:
        print(f"    Pillow 处理失败: {e}")

    # 降级：用 macOS 内置 sips 工具
    try:
        import subprocess
        # sips 先缩放再裁剪
        tmp = dest.with_suffix(".tmp.jpg")
        subprocess.run(
            ["sips", "-z", str(h), str(w), str(src), "--out", str(tmp)],
            check=True, capture_output=True
        )
        tmp.rename(dest)
        return True
    except Exception as e:
        print(f"    sips 处理失败: {e}，直接复制原图")

    # 最后降级：直接复制不裁剪
    import shutil as _sh
    _sh.copy2(src, dest)
    return True


def find_user_photos(topic: str, count: int = 3) -> list:
    """从用户实景照片库中智能匹配照片"""
    if not USER_PHOTO_DIR.exists():
        return []
    
    all_photos = []
    for ext in ["*.jpg", "*.jpeg", "*.png", "*.heic", "*.HEIC", "*.JPG"]:
        all_photos.extend(USER_PHOTO_DIR.glob(ext))
        all_photos.extend(USER_PHOTO_DIR.rglob(ext))
    
    if not all_photos:
        return []
    
    # 按关键词模糊匹配文件名
    topic_keywords = topic.replace("，", " ").replace("、", " ").split()
    scored = []
    for p in all_photos:
        score = sum(1 for kw in topic_keywords if kw in p.stem)
        scored.append((score, p))
    
    scored.sort(key=lambda x: (-x[0], x[1].stat().st_mtime))
    
    # 有匹配的优先，否则随机取最近的
    matched = [p for s, p in scored if s > 0]
    if len(matched) >= count:
        return matched[:count]
    
    # 补充随机照片
    others = [p for s, p in scored if s == 0]
    random.shuffle(others)
    result = matched + others[:count - len(matched)]
    return result[:count]


def generate_images(topic: str, prompts: list, output_dir: Path) -> list:
    """
    图片获取主函数（v10.35.0：已下线通义万象/dashscope 云端生图）：
    优先级 1: 用户实景照片（自动裁剪竖屏）
    优先级 2: 提示跳过（AI 图片请走 8899 工作台 Ark Seedream / Lightning Z-Image）
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    needed = len(prompts)
    result_paths = []

    # === 优先级 1: 用户实景照片 ===
    user_photos = find_user_photos(topic, needed)
    if user_photos:
        print(f"  📸 找到 {len(user_photos)} 张您的实景照片，自动裁剪为竖屏(1080×1920)...")
        for i, photo in enumerate(user_photos):
            dest = output_dir / f"scene_{i+1:02d}.jpg"
            resize_to_portrait(photo, dest)
            result_paths.append(dest)
            print(f"    ✅ {photo.name} → {dest.name} (1080×1920)")
        return result_paths

    # === 优先级 2: 跳过（AI 图片走工作台）===
    print(f"""
  ⚠️  当前无可用实景照片，跳过本地生图步骤。

  【推荐做法】把您在田间拍的照片放入以下目录：
    {USER_PHOTO_DIR}

  之后系统会自动裁剪使用您的实景照片！

  【AI 配图】请在 8899 工作台生成（火山 Ark Seedream / Lightning Z-Image），
  通义万象/dashscope 云端生图已下线。
  """)
    return []


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print("用法: python3 image_manager.py <输出目录> <主题> <提示词1> ...")
        sys.exit(1)

    out_dir = Path(sys.argv[1])
    topic = sys.argv[2]
    prompts = sys.argv[3:]
    results = generate_images(topic, prompts, out_dir)
    print(f"\n📸 共获取 {len(results)} 张图片")
    sys.exit(0 if results else 1)
