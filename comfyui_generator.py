import ssl
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
芋灵辉 - ComfyUI 图片生成器
适配模型：z_image_turbo (Flux-style)
  - 扩散模型: z_image_turbo_bf16.safetensors
  - 文本编码: qwen_3_4b.safetensors
  - VAE:      ae.safetensors
  - LoRA(可选): pixel_art_style_z_image_turbo.safetensors

用法:
  python3 comfyui_generator.py <输出目录> <提示词1> [提示词2] ...
"""

import json
import sys
import time
import uuid
import urllib.request
import urllib.parse
from pathlib import Path

from prompt_text_policy import normalize_negative_prompt, normalize_visual_prompt

COMFYUI_URL = "http://127.0.0.1:8188"
CLIENT_ID = str(uuid.uuid4())

# 固定使用你本地已有的模型
UNET_MODEL   = "z_image_turbo_bf16.safetensors"
TEXT_ENCODER = "qwen_3_4b.safetensors"
VAE_MODEL    = "ae.safetensors"

# 图片参数（适合短视频竖屏封面）
IMG_WIDTH  = 1024
IMG_HEIGHT = 1024
STEPS      = 8    # z_image_turbo 专为少步推理设计，8步以获得高质量
CFG_SCALE  = 1.0  # Turbo 模型 CFG 设为 1


def build_workflow(prompt: str, negative_prompt: str = None) -> dict:
    """构建 z_image_turbo 的 ComfyUI workflow JSON（API格式）"""
    prompt = normalize_visual_prompt(prompt)
    # 正向提示词加入农业风格后缀以提升画面质量
    full_prompt = (
        f"{prompt}, agricultural photography, Chinese farm, natural lighting, "
        "high quality, detailed, realistic"
    )
    if negative_prompt:
        neg_prompt = normalize_negative_prompt(negative_prompt)
    else:
        neg_prompt = normalize_negative_prompt(
            "low quality, blurry, watermark, readable or garbled text, readable numbers, logo, cartoon, anime, "
            "dark, ugly, distorted"
        )

    return {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": UNET_MODEL,
                "weight_dtype": "default"
            }
        },
        "2": {
            "class_type": "CLIPLoader",
            "inputs": {
                "clip_name": TEXT_ENCODER,
                "type": "qwen_image",
                "device": "default"
            }
        },
        "3": {
            "class_type": "VAELoader",
            "inputs": {
                "vae_name": VAE_MODEL
            }
        },
        "4": {
            "class_type": "CLIPTextEncode",
            "inputs": {
                "clip": ["2", 0],
                "text": full_prompt
            }
        },
        "5": {
            "class_type": "CLIPTextEncode",
            "inputs": {
                "clip": ["2", 0],
                "text": neg_prompt
            }
        },
        "6": {
            "class_type": "EmptyLatentImage",
            "inputs": {
                "width": IMG_WIDTH,
                "height": IMG_HEIGHT,
                "batch_size": 1
            }
        },
        "7": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["1", 0],
                "positive": ["4", 0],
                "negative": ["5", 0],
                "latent_image": ["6", 0],
                "seed": int(time.time() * 1000) % (2**31),
                "steps": STEPS,
                "cfg": CFG_SCALE,
                "sampler_name": "euler",
                "scheduler": "simple",
                "denoise": 1.0
            }
        },
        "8": {
            "class_type": "VAEDecode",
            "inputs": {
                "samples": ["7", 0],
                "vae": ["3", 0]
            }
        },
        "9": {
            "class_type": "SaveImage",
            "inputs": {
                "images": ["8", 0],
                "filename_prefix": "agri_scene"
            }
        }
    }


def queue_prompt(workflow: dict) -> str:
    """提交 workflow 到 ComfyUI 队列，返回 prompt_id"""
    payload = json.dumps({
        "prompt": workflow,
        "client_id": CLIENT_ID
    }).encode()
    req = urllib.request.Request(
        f"{COMFYUI_URL}/prompt",
        data=payload,
        headers={"Content-Type": "application/json"}
    )
    try:
        resp = urllib.request.urlopen(req, context=ssl._create_unverified_context(), timeout=30)
        result = json.loads(resp.read())
        return result.get("prompt_id", "")
    except Exception as e:
        print(f"  ❌ 提交失败: {e}")
        return ""


def wait_for_result(prompt_id: str, timeout: int = 5400) -> list:
    """等待 ComfyUI 处理完成，返回生成的图片文件名列表。
    【关键】如果 ComfyUI 中途挂掉（如 macOS OOM-kill），连续连接失败 5 次即 fail-fast，
    不再盲等 timeout，避免上层 subprocess 白白挂 90 分钟。

    默认 timeout=5400（90 分钟）：用户实测 z_image_turbo 8 步在 M 系列 MacBook Air 上
    单张耗时 46-52 分钟，最差可能接近 60 分钟。90 分钟为最差值留 30 分钟 buffer。
    期间只要 ComfyUI 一返回结果就立刻退出 wait_for_result，
    上层 for 循环立即进入下一张，不会浪费剩余时间。
    """
    start = time.time()
    last_print = 0
    consecutive_conn_fail = 0
    max_consecutive_fail = 5  # 连续 5 次连接失败 (~15 秒) 判定 ComfyUI 已死
    while time.time() - start < timeout:
        elapsed = int(time.time() - start)
        got_response = False
        try:
            resp = urllib.request.urlopen(
                f"{COMFYUI_URL}/history/{prompt_id}", timeout=10
            )
            history = json.loads(resp.read())
            got_response = True
            consecutive_conn_fail = 0  # 拿到响应就重置计数
            if prompt_id in history:
                outputs = history[prompt_id].get("outputs", {})
                images = []
                for node_id, node_output in outputs.items():
                    for img in node_output.get("images", []):
                        images.append(img)
                return images
        except (urllib.error.URLError, ConnectionRefusedError, OSError) as _conn_err:
            consecutive_conn_fail += 1
            if consecutive_conn_fail >= max_consecutive_fail:
                print(f"  💀 ComfyUI 连续 {consecutive_conn_fail} 次连接失败（{_conn_err}），"
                      f"判定服务已挂（可能被 macOS OOM-kill）。立即 fail-fast 退出。")
                return []
        except Exception as _other:
            # 其它异常（比如 JSON 解析失败）视为软错误，不计入连接失败
            pass
        if elapsed - last_print >= 10:
            print(f"     ⏳ 等待中... {elapsed}s / {timeout}s"
                  + (f" (连接失败 {consecutive_conn_fail}/{max_consecutive_fail})" if consecutive_conn_fail else ""))
            last_print = elapsed
        time.sleep(3)
    print(f"  ⏱️ 超时（{timeout}s）")
    return []


def download_image(filename: str, subfolder: str, img_type: str, save_path: Path):
    """从 ComfyUI 下载图片到本地"""
    params = urllib.parse.urlencode({
        "filename": filename,
        "subfolder": subfolder,
        "type": img_type
    })
    url = f"{COMFYUI_URL}/view?{params}"
    try:
        resp = urllib.request.urlopen(url, timeout=30)
        save_path.write_bytes(resp.read())
        return True
    except Exception as e:
        print(f"  下载失败: {e}")
        return False


def generate_images(prompts: list, output_dir: Path) -> int:
    """批量生成图片，返回成功数量"""
    output_dir.mkdir(parents=True, exist_ok=True)
    success = 0
    total = len(prompts)
    print(f"🎨 开始通过 ComfyUI 生成 {total} 张场景配图...")

    for i, prompt in enumerate(prompts, 1):
        clean_prompt = prompt
        neg_prompt = None
        if "Image:" in prompt or "ComfyUI:" in prompt:
            parts = prompt.split("|")
            for part in parts:
                if "Image_Neg:" in part:
                    neg_prompt = part.replace("Image_Neg:", "").strip()
                elif "Image:" in part:
                    clean_prompt = part.replace("Image:", "").strip()
                elif "ComfyUI_Neg:" in part:
                    neg_prompt = part.replace("ComfyUI_Neg:", "").strip()
                elif "ComfyUI:" in part:
                    clean_prompt = part.replace("ComfyUI:", "").strip()
        print(f"  -> 正在生成第 {i} 张图: [{clean_prompt[:60]}]")
        workflow = build_workflow(clean_prompt, neg_prompt)
        prompt_id = queue_prompt(workflow)
        if not prompt_id:
            print(f"  ❌ 生成失败")
            continue

        images = wait_for_result(prompt_id, timeout=5400)
        if not images:
            print(f"  ❌ 等待超时")
            continue

        for img_info in images:
            save_path = output_dir / f"scene_{i:02d}_{img_info['filename']}"
            if download_image(
                img_info["filename"],
                img_info.get("subfolder", ""),
                img_info.get("type", "output"),
                save_path
            ):
                print(f"  ✅ 已保存: {save_path.name}")
                success += 1
                break

    print(f"🎉 生图阶段结束，成功: {success}/{total}")
    return success


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("用法: python3 comfyui_generator.py <输出目录> <提示词1> [提示词2] ...")
        sys.exit(1)

    out_dir = Path(sys.argv[1])
    prompts = sys.argv[2:]
    count = generate_images(prompts, out_dir)
    sys.exit(0 if count > 0 else 1)
