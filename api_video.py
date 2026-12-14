#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, re, subprocess, shutil, json, urllib.request, uuid, time, ssl, asyncio, edge_tts, tempfile, signal, hashlib, random, queue, threading, wave, math
from pathlib import Path
from typing import Union, Optional, List, Dict, Any
from datetime import datetime
import api_transitions
import api_sfx
try:
    import ending_cache as _ending_cache
except Exception:
    _ending_cache = None

import atexit

_active_processes = []

def run_cmd_monitored(cmd, **kwargs):
    global _active_processes
    timeout = kwargs.pop("timeout", None)
    # 【辉哥硬要求】兼容 subprocess.run 风格调用：Popen 不认 check/input/capture_output/text
    check = kwargs.pop("check", False)
    input_data = kwargs.pop("input", None)
    text_mode = kwargs.pop("text", None) or kwargs.pop("universal_newlines", None)
    if text_mode is not None:
        kwargs["text"] = text_mode
    if kwargs.get("capture_output"):
        del kwargs["capture_output"]
        kwargs["stdout"] = subprocess.PIPE
        kwargs["stderr"] = subprocess.PIPE
    if input_data is not None and "stdin" not in kwargs:
        kwargs["stdin"] = subprocess.PIPE
    p = subprocess.Popen(cmd, **kwargs)
    _active_processes.append(p)
    try:
        try:
            stdout, stderr = p.communicate(input=input_data, timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                if p.poll() is None:
                    p.terminate()
                    p.wait(timeout=3)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
            raise
        result = subprocess.CompletedProcess(cmd, p.returncode, stdout, stderr)
        if check and p.returncode != 0:
            raise subprocess.CalledProcessError(p.returncode, cmd, output=stdout, stderr=stderr)
        return result
    finally:
        if p in _active_processes:
            _active_processes.remove(p)

def cleanup_active_processes():
    global _active_processes
    for p in list(_active_processes):
        try:
            if p.poll() is not None:
                continue
            p.terminate()
            p.wait(timeout=2)
        except Exception:
            try:
                p.kill()
            except Exception:
                pass
    _active_processes.clear()

def cleanup_video_generation_processes():
    cleanup_active_processes()

atexit.register(cleanup_active_processes)

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFile
ImageFile.LOAD_TRUNCATED_IMAGES = True
import api_local_voice_engines
import api_voice_roles

from core_media.ffprobe import (
    FFMPEG_BIN,
    FFPROBE_BIN,
    probe_duration,
    probe_dimensions,
    build_video_canvas_filter,
    resolve_bin as _resolve_bin,
)
EDGE_TTS_BIN = shutil.which("edge-tts") or "/opt/miniconda3/bin/edge-tts"

# 竖屏成片。preset slow + crf 17 + 30fps 会让一条 30 秒片子压近 10 分钟。
_SEG_X264_ARGS = ["-c:v", "libx264", "-crf", "20", "-preset", "veryfast", "-pix_fmt", "yuv420p"]
_FINAL_X264_ARGS = [
    "-c:v", "libx264", "-crf", "20", "-preset", "veryfast", "-r", "25",
    "-maxrate", "8000k", "-bufsize", "16000k", "-pix_fmt", "yuv420p",
]

# 豆包语音模型固定配置（历史接口保留）：当前不再接入混剪口播音色库。
DOUBAO_TTS_RESOURCE_ID = os.getenv("DOUBAO_TTS_RESOURCE_ID", "seed-tts-2.0")
DOUBAO_ASR_RESOURCE_ID = os.getenv("DOUBAO_ASR_RESOURCE_ID", "volc.seedasr.sauc.duration")
DOUBAO_TTS_HTTP_URL = os.getenv("DOUBAO_TTS_HTTP_URL", "https://openspeech.bytedance.com/api/v3/plan/tts/unidirectional")
DOUBAO_TTS_WS_BIDIRECTION_URL = os.getenv("DOUBAO_TTS_WS_BIDIRECTION_URL", "wss://openspeech.bytedance.com/api/v3/plan/tts/bidirection")
DOUBAO_TTS_WS_STREAM_URL = os.getenv("DOUBAO_TTS_WS_STREAM_URL", "wss://openspeech.bytedance.com/api/v3/plan/tts/unidirectional/stream")
DOUBAO_TTS_VOICE = os.getenv("DOUBAO_TTS_VOICE", "zh_female_qingxin")
DOUBAO_TTS_FORMAT = os.getenv("DOUBAO_TTS_FORMAT", "wav")
DOUBAO_TTS_TIMEOUT = int(os.getenv("DOUBAO_TTS_TIMEOUT", "60"))
# 默认恢复为 auto：优先 GPT-SoVITS/Edge 原有音色链路；只有显式设置 AGRI_TTS_ENGINE=doubao 才调用豆包 TTS。
DOUBAO_TTS_ENGINE = os.getenv("AGRI_TTS_ENGINE", "auto").lower()


def doubao_speech_config_status():
    return {
        "success": True,
        "tts": {
            "provider": "local_edge_tts",
            "model": "edge-tts-local",
            "note": "火山豆包语音 API 已彻底下线，全量使用本地 Edge-TTS / 本地 GPT-SoVITS 纯本地引擎。",
        },
        "asr": {
            "provider": "local_whisper",
            "model": "whisper-local",
            "note": "火山豆包语音 ASR 已彻底下线，全量使用本地 Whisper 纯本地转写与字幕对齐。",
        },
        "configured": False,
    }

def parse_color_rgba(c, default=(255, 255, 255, 255)):
    if not c:
        return default
    if isinstance(c, (list, tuple)):
        if len(c) == 3:
            return tuple(c) + (255,)
        return tuple(c)
    if isinstance(c, str):
        c = c.strip().lower()
        if c == "white": return (255, 255, 255, 255)
        if c == "black": return (0, 0, 0, 255)
        if c == "yellow": return (255, 255, 0, 255)
        if c == "green": return (34, 197, 94, 255)
        if c == "red": return (255, 60, 60, 255)
        if c == "blue": return (60, 120, 255, 255)
        if c == "orange": return (255, 165, 0, 255)
        if c.startswith("#"):
            h = c.lstrip("#")
            if len(h) == 6:
                return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)
            elif len(h) == 8:
                return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16))
    return default

def soft_bold_stroke(font_size, ratio=0.025, max_width=2):
    return max(1, min(max_width, int(font_size * ratio)))

def make_vertical_gradient(size, color1, color2):
    base = Image.new("RGBA", size, color1)
    top = Image.new("RGBA", size, color2)
    mask = Image.new("L", size)
    for y in range(size[1]):
        mask.paste(int(255 * (y / size[1])), (0, y, size[0], y+1))
    return Image.alpha_composite(base, Image.composite(top, base, mask))

def load_cover_outro_config():
    cfg_path = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts/assets/cover_outro_config.json")
    default_cfg = {
        "cover_type": "poster",
        "ending_type": "remotion",
        # 照片动画运镜：auto=轻微慢推/单方向平移，不再往返呼吸缩放。
        # breathing 仅保留旧配置兼容，执行时自动转为 zoom_in。
        "photo_motion_style": "auto",
        "cover_bg_source": "first_frame",   # first_frame | upload | none
        "policy_bg_source": "first_frame",  # first_frame | upload | none
        "cover_badge": "芋灵辉农业",
        "cover_subtitle": "✦ 精品招商 · 现场直拍 ✦",
        "cover_fixed_title": "",
        "cover_number_text": "",
        "cover_title": "",
        "cover_logo_path": "",
        "cover_logo_enabled": False,
        "ending_logo_enabled": False,
        "watermark_enabled": False,
        "watermark_text": "芋灵辉农业信息",
        "watermark_count": 12,
        "watermark_opacity": 58,
        "watermark_layout": "diagonal_grid",
        "fast_mix_bgm_dir": str(Path.home() / "LivePortrait" / "materials" / "bgm"),
        "cover_bg_path": "",
        "cover_title_y": 930,
        "cover_fixed_title_color": "#ffffff",
        "cover_fixed_title_size": 54,
        "cover_number_color": "#22c55e",
        "cover_number_size": 30,
        "cover_fixed_title_bold": False,
        "cover_number_bold": False,
        "cover_title_bold": False,
        "cover_subtitle_bold": False,
        "cover_badge_bold": True,
        "ending_title_bold": True,
        "ending_subtitle_bold": False,
        "ending_guide_bold": True,
        # v10.21 (2026-07-15): 三件套默认Y改到抖音/视频号顶部安全带下沿（280–680px）
        # 抖音顶部UI(0–260)完全避让；行距100+85保证46–50px字号不粘连
        "playback_title_y": 300,
        "playback_video_title_y": 400,
        "playback_subtitle_y": 485,
        "playback_header_enabled": True,
        # v10.21.4: 正片播放态三件套样式独立于封面样式
        "playback_fixed_title_color": "#ffffff",
        "playback_fixed_title_size": 54,
        "playback_fixed_title_bold": False,
        "playback_video_title_color": "#ffffff",
        "playback_video_title_size": 60,
        "playback_video_title_bold": False,
        "playback_subtitle_color": "#22c55e",
        "playback_subtitle_size": 36,
        "playback_subtitle_bold": False,
        "ending_title": "芋灵辉 · 懂地更懂你",
        "ending_subtitle": "科学种植 · 科技兴农",
        "ending_guide": "✦ 点赞 · 收藏 · 关注 ✦",
        "ending_logo_path": "",
        "subtitle_style": {
            "font_size": 42,
            "font_color": "white",
            "bg_color": "black",
            "bg_opacity": 130,
            "position_y": 1344,
            "line_limit": 18
        },
        # v10.19 (2026-07-15): 每种封面独立字幕样式预设
        # subtitle_style_presets: 字典 { key: {...} }；key ∈ poster/policy/plain
        # subtitle_style_selected: "auto" 表示合成时按 cover_type 自动匹配；也可强制指定某个 key
        "subtitle_style_presets": {
            "poster": {
                # 招商海报封面（米黄+大红）配套：白字黑底重色
                "font_size": 46,
                "font_color": "white",
                "bg_color": "black",
                "bg_opacity": 160,
                "position_y": 1344,
                "line_limit": 16,
                # v10.20: 播放态顶部三件套 Y 坐标（与本预设绑定，合成时自动应用）
                # v10.21: poster 招商 — 品牌钩子偏上，商品卖点紧贴（280起 100/85 行距）
                "playback_title_y": 300,
                "playback_video_title_y": 400,
                "playback_subtitle_y": 485
            },
            "policy": {
                # 政策解读封面（深蓝+金印章）配套：金字深蓝底
                "font_size": 44,
                "font_color": "yellow",
                "bg_color": "#0d2b4e",
                "bg_opacity": 200,
                "position_y": 1300,
                "line_limit": 18,
                # v10.21: policy 政策 — 略下沉更庄重，行距 105/85 显气场
                "playback_title_y": 310,
                "playback_video_title_y": 415,
                "playback_subtitle_y": 500
            },
            "technique": {
                "font_size": 42,
                "font_color": "white",
                "bg_color": "black",
                "bg_opacity": 140,
                "position_y": 1344,
                "line_limit": 18,
                "playback_title_y": 300,
                "playback_video_title_y": 400,
                "playback_subtitle_y": 485
            },
            "market": {
                "font_size": 44,
                "font_color": "yellow",
                "bg_color": "black",
                "bg_opacity": 160,
                "position_y": 1344,
                "line_limit": 18,
                "playback_title_y": 300,
                "playback_video_title_y": 400,
                "playback_subtitle_y": 485
            },
            "experience": {
                "font_size": 46,
                "font_color": "white",
                "bg_color": "black",
                "bg_opacity": 180,
                "position_y": 1344,
                "line_limit": 16,
                "playback_title_y": 300,
                "playback_video_title_y": 400,
                "playback_subtitle_y": 485
            },
            "plain": {
                # 无封面/纯正片场景：标准白字半透明黑底
                "font_size": 42,
                "font_color": "white",
                "bg_color": "black",
                "bg_opacity": 130,
                "position_y": 1344,
                "line_limit": 18,
                # v10.21: plain 正片 — 整体最下沉，把顶部让给算法UI（100/85 行距）
                "playback_title_y": 320,
                "playback_video_title_y": 420,
                "playback_subtitle_y": 505
            }
        },
        "subtitle_style_selected": "auto",
        # 顶部标题在正片全周期全程常驻显示（0.0 表示无淡出，贯穿正片直到片尾切入退场）
        "playback_header_duration": 0.0,
        "playback_header_fade": False,
        # 双平台生态秒级防划走片尾时长（抖音极速 1.2s，视频号社交 1.8s）
        "ending_duration_sec": 1.2,
        "ending_duration_douyin_sec": 1.2,
        "ending_duration_channels_sec": 1.8,
        "target_platform": "douyin",
        # v10.20: 政策封面高级参数（独立于招商高级参数）
        "policy_tag_color": "#0d2b4e",
        "policy_tag_size": 40,
        "policy_tag_bold": True,
        "policy_main_title_color": "#0d2b4e",
        "policy_main_title_size": 56,
        "policy_main_title_bold": True,
        "policy_key_point_color": "#c62828",
        "policy_key_point_size": 38,
        "policy_key_point_bold": True,
        "policy_tag_y": 110,
        "policy_main_title_y": 260,
        "policy_key_point_y": 430,
        "policy_theme_main": "#0d2b4e",
        "policy_theme_accent": "#d4a24c",
        "policy_theme_highlight": "#c62828"
    }
    if cfg_path.exists():
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                # top-level 缺项补齐
                for k, v in default_cfg.items():
                    if k not in loaded:
                        loaded[k] = v
                # v10.20: subtitle_style_presets 深度补齐每套预设内部缺失字段
                dflt_presets = default_cfg.get("subtitle_style_presets") or {}
                cur_presets = loaded.get("subtitle_style_presets") or {}
                for pkey, pdflt in dflt_presets.items():
                    if pkey not in cur_presets or not isinstance(cur_presets.get(pkey), dict):
                        cur_presets[pkey] = dict(pdflt)
                    else:
                        for fk, fv in pdflt.items():
                            if fk not in cur_presets[pkey]:
                                cur_presets[pkey][fk] = fv
                loaded["subtitle_style_presets"] = cur_presets
                return loaded
        except Exception:
            pass
    return default_cfg

def save_cover_outro_config(config):
    cfg_path = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts/assets/cover_outro_config.json")
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    existing = {}
    if cfg_path.exists():
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                existing = json.load(f)
        except Exception:
            pass
    config = dict(config or {})

    def _as_int(value):
        try:
            return int(value)
        except Exception:
            return None

    # v10.21.3 / v10.21.4: 统一所有封面类型（policy/experience/technique/market/poster）的 Y 坐标保存。
    # 彻底打通设置页调整间距到所有多主题顶挂件的联动链路，杜绝配置落空导致的回退默认值。
    presets = config.get("subtitle_style_presets")
    if not isinstance(presets, dict):
        presets = existing.get("subtitle_style_presets") if isinstance(existing.get("subtitle_style_presets"), dict) else {}
    policy_preset = presets.get("policy") if isinstance(presets.get("policy"), dict) else {}

    cover_type = str(config.get("cover_type") or "policy").strip().lower()

    y_tag = _as_int(config.get("policy_tag_y")) or _as_int(config.get(f"{cover_type}_tag_y")) or _as_int(config.get("playback_title_y"))
    y_main = _as_int(config.get("policy_main_title_y")) or _as_int(config.get(f"{cover_type}_main_title_y")) or _as_int(config.get("playback_video_title_y"))
    y_key = _as_int(config.get("policy_key_point_y")) or _as_int(config.get(f"{cover_type}_key_point_y")) or _as_int(config.get("playback_subtitle_y"))

    if y_tag is None:
        y_tag = _as_int(policy_preset.get("playback_title_y")) or _as_int(existing.get("policy_tag_y")) or _as_int(existing.get("playback_title_y"))
    if y_main is None:
        y_main = _as_int(policy_preset.get("playback_video_title_y")) or _as_int(existing.get("policy_main_title_y")) or _as_int(existing.get("playback_video_title_y"))
    if y_key is None:
        y_key = _as_int(policy_preset.get("playback_subtitle_y")) or _as_int(existing.get("policy_key_point_y")) or _as_int(existing.get("playback_subtitle_y"))

    if y_tag is not None:
        config["playback_title_y"] = y_tag
        config["policy_tag_y"] = y_tag
        for ct in ("policy", "experience", "technique", "market"):
            config[f"{ct}_tag_y"] = y_tag
        policy_preset["playback_title_y"] = y_tag
    if y_main is not None:
        config["playback_video_title_y"] = y_main
        config["policy_main_title_y"] = y_main
        for ct in ("policy", "experience", "technique", "market"):
            config[f"{ct}_main_title_y"] = y_main
        policy_preset["playback_video_title_y"] = y_main
    if y_key is not None:
        config["playback_subtitle_y"] = y_key
        config["policy_key_point_y"] = y_key
        for ct in ("policy", "experience", "technique", "market"):
            config[f"{ct}_key_point_y"] = y_key
        policy_preset["playback_subtitle_y"] = y_key

    # v10.33: 全量同步多主题字号与粗体/颜色，彻底打通 8899 设置面板调整到后端的完整链路
    size_main = _as_int(config.get("main_title_size")) or _as_int(config.get("policy_main_title_size")) or _as_int(config.get("playback_video_title_size"))
    if size_main is not None:
        config["playback_video_title_size"] = size_main
        for ct in ("policy", "experience", "technique", "market"):
            config[f"{ct}_main_title_size"] = size_main
    size_tag = _as_int(config.get("tag_size")) or _as_int(config.get("policy_tag_size")) or _as_int(config.get("playback_fixed_title_size"))
    if size_tag is not None:
        config["playback_fixed_title_size"] = size_tag
        for ct in ("policy", "experience", "technique", "market"):
            config[f"{ct}_tag_size"] = size_tag
    size_key = _as_int(config.get("key_point_size")) or _as_int(config.get("policy_key_point_size")) or _as_int(config.get("playback_subtitle_size"))
    if size_key is not None:
        config["playback_subtitle_size"] = size_key
        for ct in ("policy", "experience", "technique", "market"):
            config[f"{ct}_key_point_size"] = size_key

    if policy_preset:
        presets["policy"] = policy_preset
        config["subtitle_style_presets"] = presets

    if not config.get("fast_mix_bgm_dir"):
        if existing.get("fast_mix_bgm_dir"):
            config["fast_mix_bgm_dir"] = existing["fast_mix_bgm_dir"]
        else:
            default_bgm = Path.home() / "LivePortrait" / "materials" / "bgm"
            if default_bgm.exists() and default_bgm.is_dir():
                config["fast_mix_bgm_dir"] = str(default_bgm)

    existing.update(config)
    with open(cfg_path, "w", encoding="utf-8") as f:
        json.dump(existing, f, ensure_ascii=False, indent=4)
    # 同步更新项目内静态资源配置副本
    cs_cfg_path = Path("/path/to/home/csMVP/agri_studio/assets/cover_outro_config.json")
    if cs_cfg_path.parent.exists():
        try:
            with open(cs_cfg_path, "w", encoding="utf-8") as f:
                json.dump(existing, f, ensure_ascii=False, indent=4)
        except Exception:
            pass
    # 方案A：任何配置改动都触发 Remotion 片尾缓存失效
    try:
        if _ending_cache is not None:
            _ending_cache.invalidate_cache()
    except Exception as e:
        print(f"⚠️ ending_cache invalidate 失败: {e}")


def resolve_subtitle_style(config=None, override_key=None):
    """v10.19 (2026-07-15): 根据封面类型/显式指定解析出应用的字幕样式预设。

    Args:
        config: cover_outro_config；不传则读取当前保存的。
        override_key: 显式指定使用哪个 preset key ("poster"/"policy"/"plain")；
                      优先级最高，其次是 config["subtitle_style_selected"]，
                      再次按 cover_type 自动匹配（auto 模式）。

    Returns:
        字幕样式 dict（保底回退到 config["subtitle_style"] 全局旧值）。
    """
    cfg = config if isinstance(config, dict) else load_cover_outro_config()
    presets = cfg.get("subtitle_style_presets") or {}
    selected = (override_key or cfg.get("subtitle_style_selected") or "auto").strip().lower()
    # auto → 按 cover_type 自动对齐
    if selected == "auto":
        cover_type = str(cfg.get("cover_type") or "poster").strip().lower()
        if cover_type in presets and isinstance(presets[cover_type], dict):
            selected = cover_type
        elif cover_type == "none":
            selected = "plain"
        elif cover_type in ("poster", "policy", "technique", "market", "experience", "plain"):
            selected = cover_type
        else:
            selected = "poster"
    # 找到 preset；找不到就回退到旧全局 subtitle_style，再不行返回空 {}
    if selected in presets and isinstance(presets[selected], dict):
        return dict(presets[selected])
    return dict(cfg.get("subtitle_style") or {})


def format_cover_number(config, cover_number=None):
    """v10.18：编号策略调整——优先使用行级传参 cover_number 或表单填写的 cover_number_text。
    留空 → 返回空串，封面渲染时跳过这一行。
    这样避免默认硬塞"编号 01"造成视觉冗余。
    """
    manual = str(cover_number or config.get("cover_number_text") or config.get("number") or "").strip()
    if manual:
        return manual if manual.startswith("编号：") else f"编号：{manual}"
    return ""  # v10.35: 严禁自动生成编号 01 导致与标题骑脸重叠，未明确配置则彻底留空隐藏

def _clean_logo_background(img):
    try:
        img = img.convert("RGBA")
        datas = img.getdata()
        new_data = []
        for item in datas:
            # If pixel is near white (R, G, B > 240)
            if item[0] > 240 and item[1] > 240 and item[2] > 240:
                new_data.append((255, 255, 255, 0))
            else:
                new_data.append(item)
        img.putdata(new_data)
    except Exception:
        pass
    return img

def generate_cover_slide(title, bg_path, logo_path, out_path, cover_number=None):
    config = load_cover_outro_config()
    
    c_bg = config.get("cover_bg_path")
    if c_bg:
        c_bg = c_bg.strip("'\"")
    if c_bg and Path(c_bg).exists():
        bg_path = c_bg
    c_logo = config.get("cover_logo_path")
    if c_logo:
        c_logo = c_logo.strip("'\"")
    if c_logo and Path(c_logo).exists():
        logo_path = c_logo
    
    fixed_title = str(config.get("cover_fixed_title") or "").strip()
    # 【辉哥硬要求】用户在混剪页每行输入的标题（title 参数）必须优先！
    # cover_title 只作为空标题时的全局默认 fallback，不能覆盖用户手输标题。
    global_title = config.get("cover_title", "")
    display_title = (title or "").strip() or global_title or ""
        
    font_path = "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"
    if not Path(font_path).exists():
        font_path = "/Library/Fonts/Arial Unicode.ttf"
    if not Path(font_path).exists():
        font_path = "/System/Library/Fonts/PingFang.ttc"
    if not Path(font_path).exists():
        font_path = "/System/Library/Fonts/Hiragino Sans GB.ttc"
    
    if bg_path and Path(bg_path).suffix.lower() in {".mp4", ".mov", ".avi", ".mkv", ".webm"}:
        frame_path = Path(tempfile.gettempdir()) / f"agri_cover_{uuid.uuid4().hex}.jpg"
        try:
            run_cmd_monitored([FFMPEG_BIN, "-y", "-ss", "1", "-i", str(bg_path), "-frames:v", "1", str(frame_path)], capture_output=True, timeout=20)
            if frame_path.exists() and frame_path.stat().st_size > 1000:
                bg_path = str(frame_path)
        except Exception:
            pass

    if bg_path and Path(bg_path).exists():
        try:
            img = Image.open(bg_path).convert("RGBA")
            w, h = img.size
            tr = 1080/1920
            if w/h > tr:
                nw = int(h*tr)
                img = img.crop(((w-nw)//2, 0, (w+nw)//2, h))
            else:
                nh = int(w/tr)
                img = img.crop((0, (h-nh)//2, w, (h+nh)//2))
            img = img.resize((1080, 1920), Image.LANCZOS)
        except Exception:
            img = make_vertical_gradient((1080, 1920), (12, 45, 28, 255), (25, 80, 50, 255))
    else:
        img = make_vertical_gradient((1080, 1920), (12, 45, 28, 255), (25, 80, 50, 255))
    
    overlay = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    
    card_y1, card_y2 = 660, 1260
    
    # Custom cover styles
    cover_title_color = parse_color_rgba(config.get("cover_title_color"), (255, 255, 255, 255))
    cover_fixed_title_color = parse_color_rgba(config.get("cover_fixed_title_color"), (255, 255, 255, 255))
    cover_subtitle_color = parse_color_rgba(config.get("cover_subtitle_color"), (200, 200, 200, 255))
    cover_number_color = parse_color_rgba(config.get("cover_number_color"), (34, 197, 94, 255))
    cover_badge_color = parse_color_rgba(config.get("cover_badge_color"), (255, 255, 255, 255))
    cover_badge_bg = parse_color_rgba(config.get("cover_badge_bg"), (34, 197, 94, 255))
    cover_card_border = parse_color_rgba(config.get("cover_card_border"), (34, 197, 94, 255))
    cover_card_bg = parse_color_rgba(config.get("cover_card_bg"), (0, 0, 0, 180))
    
    cover_title_size = int(config.get("cover_title_size") or 60)
    cover_fixed_title_size = int(config.get("cover_fixed_title_size") or 54)
    cover_number_size = int(config.get("cover_number_size") or 30)
    cover_subtitle_size = int(config.get("cover_subtitle_size") or 36)
    cover_badge_size = int(config.get("cover_badge_size") or 28)

    cover_fixed_title_bold = bool(config.get("cover_fixed_title_bold"))
    cover_number_bold = bool(config.get("cover_number_bold"))
    cover_title_bold = bool(config.get("cover_title_bold"))
    cover_subtitle_bold = bool(config.get("cover_subtitle_bold"))
    cover_badge_bold = config.get("cover_badge_bold", True)

    draw.rectangle([(80, card_y1), (1000, card_y2)], fill=cover_card_bg, outline=cover_card_border, width=4)
    draw.line([(120, card_y1 + 40), (960, card_y1 + 40)], fill=cover_card_border, width=3)
    draw.line([(120, card_y2 - 40), (960, card_y2 - 40)], fill=cover_card_border, width=3)
    
    try:
        font_title = ImageFont.truetype(font_path, cover_title_size)
        font_fixed_title = ImageFont.truetype(font_path, cover_fixed_title_size)
        font_number = ImageFont.truetype(font_path, cover_number_size)
        font_sub = ImageFont.truetype(font_path, cover_subtitle_size)
        font_badge = ImageFont.truetype(font_path, cover_badge_size)
    except Exception:
        font_title = font_fixed_title = font_number = font_sub = font_badge = ImageFont.load_default()
        
    badge_text = config.get("cover_badge") or "芋灵辉农业"
    badge_w = max(280, len(badge_text) * cover_badge_size + 40)
    draw.rectangle([(540 - badge_w // 2, card_y1 - 30), (540 + badge_w // 2, card_y1 + 10)], fill=cover_badge_bg)
    stroke_w_badge = soft_bold_stroke(cover_badge_size) if cover_badge_bold else 0
    draw.text((540, card_y1 - 10), badge_text, font=font_badge, fill=cover_badge_color, anchor="mm",
              stroke_width=stroke_w_badge, stroke_fill=cover_badge_color)
    
    if len(display_title) > 10:
        display_title = display_title[:10] + "\n" + display_title[10:20]
    if fixed_title:
        cover_no = format_cover_number(config, cover_number)
        stroke_w_fixed = soft_bold_stroke(cover_fixed_title_size) if cover_fixed_title_bold else 0
        draw.text((540 + 2, 805 + 2), fixed_title, font=font_fixed_title, fill=(0, 0, 0, 150), anchor="mm", align="center",
                  stroke_width=stroke_w_fixed, stroke_fill=(0, 0, 0, 150))
        draw.text((540, 805), fixed_title, font=font_fixed_title, fill=cover_fixed_title_color, anchor="mm", align="center",
                  stroke_width=stroke_w_fixed, stroke_fill=cover_fixed_title_color)

        # v10.18：只有 cover_no 非空才绘制编号行；用户没填 cover_number_text 时留空即隐藏
        if cover_no:
            stroke_w_num = soft_bold_stroke(cover_number_size) if cover_number_bold else 0
            draw.text((240 + 1, 865 + 1), cover_no, font=font_number, fill=(0, 0, 0, 150), anchor="lm",
                      stroke_width=stroke_w_num, stroke_fill=(0, 0, 0, 150))
            draw.text((240, 865), cover_no, font=font_number, fill=cover_number_color, anchor="lm",
                      stroke_width=stroke_w_num, stroke_fill=cover_number_color)
    # 标题 Y 位置可配置，默认 930（卡片中央）
    title_y = config.get("cover_title_y", 930)
    stroke_w_title = soft_bold_stroke(cover_title_size) if cover_title_bold else 0
    draw.text((540, title_y), display_title, font=font_title, fill=cover_title_color, anchor="mm", align="center",
              stroke_width=stroke_w_title, stroke_fill=cover_title_color)
    
    sub_text = config.get("cover_subtitle") or "✦ 精品招商 · 现场直拍 ✦"
    stroke_w_sub = soft_bold_stroke(cover_subtitle_size) if cover_subtitle_bold else 0
    draw.text((540, card_y2 - 80), sub_text, font=font_sub, fill=cover_subtitle_color, anchor="mm",
              stroke_width=stroke_w_sub, stroke_fill=cover_subtitle_color)
    
    final_img = Image.alpha_composite(img, overlay)
    
    if config.get("cover_logo_enabled", False) and logo_path and Path(logo_path).exists():
        try:
            logo = Image.open(logo_path).convert("RGBA")
            logo = _clean_logo_background(logo)
            logo = logo.resize((120, int(120 * logo.height / logo.width)), Image.LANCZOS)
            final_img.paste(logo, (480, 480), logo)
        except Exception:
            pass
            
    final_img.convert("RGB").save(out_path, "JPEG", quality=95)

def generate_ending_slide(logo_path, out_path):
    config = load_cover_outro_config()
    
    c_logo = config.get("ending_logo_path")
    if c_logo:
        c_logo = c_logo.strip("'\"")
    if not c_logo or not Path(c_logo).exists():
        c_logo = config.get("cover_logo_path")
        if c_logo:
            c_logo = c_logo.strip("'\"")
        
    if c_logo and Path(c_logo).exists():
        logo_path = c_logo
        
    font_path = "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"
    if not Path(font_path).exists():
        font_path = "/Library/Fonts/Arial Unicode.ttf"
    if not Path(font_path).exists():
        font_path = "/System/Library/Fonts/PingFang.ttc"
    if not Path(font_path).exists():
        font_path = "/System/Library/Fonts/Hiragino Sans GB.ttc"
        
    ending_bg_color1 = parse_color_rgba(config.get("ending_bg_color1"), (10, 35, 20, 255))
    ending_bg_color2 = parse_color_rgba(config.get("ending_bg_color2"), (15, 60, 35, 255))
    img = make_vertical_gradient((1080, 1920), ending_bg_color1, ending_bg_color2)
    draw = ImageDraw.Draw(img)
    
    # Custom ending styles
    ending_title_color = parse_color_rgba(config.get("ending_title_color"), (245, 200, 80, 255))
    ending_subtitle_color = parse_color_rgba(config.get("ending_subtitle_color"), (200, 200, 200, 255))
    ending_guide_color = parse_color_rgba(config.get("ending_guide_color"), (34, 197, 94, 255))
    ending_ring_color = parse_color_rgba(config.get("ending_ring_color"), (34, 197, 94, 255))
    
    ending_title_size = int(config.get("ending_title_size") or 48)
    ending_subtitle_size = int(config.get("ending_subtitle_size") or 30)
    ending_guide_size = int(config.get("ending_guide_size") or 30)

    ending_title_bold = config.get("ending_title_bold", True)
    ending_subtitle_bold = bool(config.get("ending_subtitle_bold"))
    ending_guide_bold = config.get("ending_guide_bold", True)
    
    ring_color_60 = ending_ring_color[:3] + (60,)
    ring_color_30 = ending_ring_color[:3] + (30,)
    draw.ellipse((540 - 150, 800 - 150, 540 + 150, 800 + 150), outline=ring_color_60, width=6)
    draw.ellipse((540 - 170, 800 - 170, 540 + 170, 800 + 170), outline=ring_color_30, width=2)
    
    if config.get("ending_logo_enabled", False) and logo_path and Path(logo_path).exists():
        try:
            logo = Image.open(logo_path).convert("RGBA")
            logo = _clean_logo_background(logo)
            logo = logo.resize((180, int(180 * logo.height / logo.width)), Image.LANCZOS)
            img.paste(logo, (540 - 90, 800 - int(90 * logo.height / logo.width)), logo)
        except Exception:
            pass
            
    try:
        font_main = ImageFont.truetype(font_path, ending_title_size)
        font_sub = ImageFont.truetype(font_path, ending_subtitle_size)
        font_guide = ImageFont.truetype(font_path, ending_guide_size)
    except Exception:
        font_main = font_sub = font_guide = ImageFont.load_default()
        
    e_title = config.get("ending_title") or "芋灵辉 · 懂地更懂你"
    e_sub = config.get("ending_subtitle") or "科学种植 · 科技兴农"
    e_guide = config.get("ending_guide") or "✦ 点赞 · 收藏 · 关注 ✦"
    
    stroke_w_main = soft_bold_stroke(ending_title_size) if ending_title_bold else 0
    draw.text((540, 1100), e_title, font=font_main, fill=ending_title_color, anchor="mm",
              stroke_width=stroke_w_main, stroke_fill=ending_title_color)
    
    stroke_w_sub = soft_bold_stroke(ending_subtitle_size) if ending_subtitle_bold else 0
    draw.text((540, 1200), e_sub, font=font_sub, fill=ending_subtitle_color, anchor="mm",
              stroke_width=stroke_w_sub, stroke_fill=ending_subtitle_color)
              
    stroke_w_guide = soft_bold_stroke(ending_guide_size) if ending_guide_bold else 0
    draw.text((540, 1260), e_guide, font=font_guide, fill=ending_guide_color, anchor="mm",
              stroke_width=stroke_w_guide, stroke_fill=ending_guide_color)
    
    img.convert("RGB").save(out_path, "JPEG", quality=95)

def get_duration(path):
    return probe_duration(path, default=5.0)


def _atempo_chain(rate):
    """Return an FFmpeg atempo chain; every stage must stay within 0.5..2.0."""
    value = max(0.01, float(rate or 1.0))
    stages = []
    while value > 2.0:
        stages.append(2.0)
        value /= 2.0
    while value < 0.5:
        stages.append(0.5)
        value /= 0.5
    stages.append(value)
    return ",".join(f"atempo={stage:.6f}" for stage in stages)


def _clean_explicit_markers(text):
    """去除显式标记符号（如【...】、「...」、*...*、<hl>...</hl>），返回纯净文本"""
    cleaned = str(text or "")
    cleaned = re.sub(r'【([^】]+)】', r'\1', cleaned)
    cleaned = re.sub(r'「([^」]+)」', r'\1', cleaned)
    cleaned = re.sub(r'\*([^*]+)\*', r'\1', cleaned)
    cleaned = re.sub(r'</?hl>', '', cleaned)
    return cleaned


def clean_subtitle_text(text: str) -> str:
    r"""
    短视频口播字幕深度视觉净化：
    1. 彻底剥除首尾全部停顿标点（。！？!?，,；;：:、. ~～—…-_·/\|）及空白；
    2. 彻底剥除首尾单边悬挂符号（句尾悬挂的开书名号/开括号/前引号，句首悬挂的闭书名号/闭括号/后引号）；
    3. 自愈孤立单边符号：若整句中仅存在孤立且未配对的单边《或》或“或”等，彻底清洗孤立符号，保证排版整洁。
    """
    if not text:
        return ""
    s = str(text).strip()

    # 针对显式标记先做基础解包（【...】->...）
    s = _clean_explicit_markers(s)

    # 循环清洗首尾标点与悬挂单边符号
    punct_strip = r"^[，。！？!?、；：,;:. ~～—…\-_·/\\|]+|[，。！？!?、；：,;:. ~～—…\-_·/\\|]+$"
    dangling_strip = r"^[》”’】）\)\]」』〉]+|[《“‘【（\(\[{「『〈]+$"

    for _ in range(5):
        prev = s
        s = re.sub(punct_strip, "", s).strip()
        s = re.sub(dangling_strip, "", s).strip()
        if s == prev:
            break

    # 孤立单边书名号自愈（针对历史异常切分或残留）：
    if s.count("《") != s.count("》"):
        if s.count("《") > s.count("》"):
            s = s.replace("《", "")
        if s.count("》") > s.count("《"):
            s = s.replace("》", "")

    # 孤立单边引号自愈
    if s.count("“") != s.count("”"):
        if s.count("“") > s.count("”"):
            s = s.replace("“", "")
        if s.count("”") > s.count("“"):
            s = s.replace("”", "")

    # 孤立单边方括号/圆括号自愈
    if s.count("【") != s.count("】"):
        s = s.replace("【", "").replace("】", "")
    if s.count("（") != s.count("）"):
        s = s.replace("（", "").replace("）", "")
    if s.count("(") != s.count(")"):
        s = s.replace("(", "").replace(")", "")

    # 再次清理首尾标点
    for _ in range(3):
        prev = s
        s = re.sub(punct_strip, "", s).strip()
        s = re.sub(dangling_strip, "", s).strip()
        if s == prev:
            break

    return s


def split_text_into_clean_sentences(raw_text: str) -> list:
    """
    智能口播文案断句器：
    1. 按停顿标点（，。！？!?、；：,;:\n）精准断句；
    2. 严格检测成对括号深度：处于未闭合书名号《...》或双引号“...”内部时，禁止因内部标点切断断裂；
    3. 每句统一执行 clean_subtitle_text 彻底剥除首尾停顿标点、悬挂符号并自愈孤立单边残片。
    """
    if not raw_text:
        return []
    text = str(raw_text).strip()
    punct_set = set("，。！？!?、；：,;:\n")
    sentences = []
    buf = []

    in_book = 0
    in_quote = 0

    for ch in text:
        if ch == '《':
            in_book += 1
        elif ch == '》' and in_book > 0:
            in_book -= 1
        elif ch in ('“', '【'):
            in_quote += 1
        elif ch in ('”', '】') and in_quote > 0:
            in_quote -= 1

        if ch in punct_set and in_book == 0 and in_quote == 0:
            part = "".join(buf).strip()
            cleaned = clean_subtitle_text(part)
            if cleaned:
                sentences.append(cleaned)
            buf = []
        else:
            buf.append(ch)

    if buf:
        part = "".join(buf).strip()
        cleaned = clean_subtitle_text(part)
        if cleaned:
            sentences.append(cleaned)

    return sentences


def align_words_to_text(original_text, words):
    spans = []
    cursor = 0
    for w in words:
        idx = original_text.find(w["word"], cursor)
        if idx != -1:
            spans.append({
                "word": w["word"],
                "start_char": idx,
                "end_char": idx + len(w["word"]),
                "start_time": w["start"],
                "end_time": w["end"]
            })
            cursor = idx + len(w["word"])
        else:
            spans.append({
                "word": w["word"],
                "start_char": cursor,
                "end_char": cursor + len(w["word"]),
                "start_time": w["start"],
                "end_time": w["end"]
            })
            cursor += len(w["word"])

    if not spans:
        return []

    # 严格按标点符号划分字幕：遇任意标点符号（，。！？!?、；：,;!?:\s\n）立即精准断句
    punctuation_pattern = re.compile(r'[，。！？!?、；：,;!?:\s\n]')
    OPEN_PUNCT = "《“‘【（([{「『〈"

    segments = []
    current_segment_spans = []
    seg_start_idx = 0  # 追踪当前字幕分句在 original_text 中的真实起始绝对下标

    for i, span in enumerate(spans):
        current_segment_spans.append(span)

        is_break_point = False
        split_idx = span["end_char"]

        if i + 1 < len(spans):
            gap_start = span["end_char"]
            gap_end = spans[i+1]["start_char"]
            gap_text = original_text[gap_start:gap_end]

            # 检查当前切分点是否落在未闭合的书名号《...》或双引号“...”内部
            prefix_text = original_text[:span["end_char"]]
            in_book_bracket = prefix_text.count("《") > prefix_text.count("》")
            in_quote = (prefix_text.count("“") > prefix_text.count("”")) or (prefix_text.count("【") > prefix_text.count("】"))

            # 计算当前句累计字数和时长
            curr_chars = span["end_char"] - current_segment_spans[0]["start_char"]
            curr_dur = span["end_time"] - current_segment_spans[0]["start_time"]

            has_punct = bool(punctuation_pattern.search(gap_text) or punctuation_pattern.search(span["word"]))

            if has_punct:
                # 若处于未闭合书名号或引号内部，除非超长(>=30字或>=6秒)，否则坚决不断句，防止将书名/专有名词腰斩
                if (in_book_bracket or in_quote) and (curr_chars < 30 and curr_dur < 6.0):
                    is_break_point = False
                else:
                    is_break_point = True
            else:
                # 极端兜底：单句无标点连续超过30字或6秒才强制换行，避免正常长句被截断
                if curr_chars >= 30 or curr_dur >= 6.0:
                    is_break_point = True

            if is_break_point:
                # 核心标点归属与切分点定位：
                # 若 gap_text 中含有前置开启符号（如《、“、等），开启符号必须划归下一句的起点！
                # 开启符号之前的终止/停顿标点（如。、，等）归属前一句（随后被清洗剥离）
                open_pos = None
                for g_idx, g_ch in enumerate(gap_text):
                    if g_ch in OPEN_PUNCT:
                        open_pos = g_idx
                        break

                if open_pos is not None:
                    split_idx = gap_start + open_pos
                else:
                    split_idx = gap_end
        else:
            is_break_point = True
            split_idx = len(original_text)

        if is_break_point:
            raw_seg = original_text[seg_start_idx:split_idx]
            seg_text = clean_subtitle_text(raw_seg)
            if seg_text:
                segments.append({
                    "text": seg_text,
                    "start": current_segment_spans[0]["start_time"],
                    "end": span["end_time"]
                })
            seg_start_idx = split_idx
            current_segment_spans = []

    return segments

def _tts_runtime():
    """熔断状态放在独立模块上，避免混剪里 importlib.reload(api_video) 把记忆清掉。"""
    import sys
    import types
    box = sys.modules.get("_agri_tts_runtime")
    if box is None:
        box = types.ModuleType("_agri_tts_runtime")
        box.edge_until = 0.0
        box.sovits_until = 0.0
        box.dead_proxies = {}
        sys.modules["_agri_tts_runtime"] = box
    return box


def _proxy_route_blocked(proxy_url):
    key = proxy_url if proxy_url else "direct"
    return time.time() < float(_tts_runtime().dead_proxies.get(key) or 0)


def _mark_proxy_route_dead(proxy_url, seconds=900):
    key = proxy_url if proxy_url else "direct"
    _tts_runtime().dead_proxies[key] = time.time() + float(seconds)


def _edge_circuit_open():
    return time.time() < float(_tts_runtime().edge_until or 0)


def _open_edge_circuit(seconds=900):
    _tts_runtime().edge_until = time.time() + float(seconds)


def _sovits_circuit_open():
    return time.time() < float(_tts_runtime().sovits_until or 0)


def _open_sovits_circuit(seconds=1800):
    _tts_runtime().sovits_until = time.time() + float(seconds)


def _tts_route_failure(exc):
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return True
    return is_network_or_dns_outage(exc)


_PROXY_HEALTH_CACHE = {}

def _check_proxy_alive(proxy_url, timeout=0.3):
    if not proxy_url:
        return False
    now = time.time()
    cached = _PROXY_HEALTH_CACHE.get(proxy_url)
    if cached and (now - cached[1] < 30.0):
        return cached[0]
    alive = False
    try:
        import urllib.parse, socket
        parsed = urllib.parse.urlparse(proxy_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (7897 if "7897" in proxy_url else 80)
        with socket.create_connection((host, port), timeout=timeout):
            alive = True
    except Exception:
        alive = False
    _PROXY_HEALTH_CACHE[proxy_url] = (alive, now)
    return alive

def _invalidate_proxy_cache():
    _PROXY_HEALTH_CACHE.clear()

def _detect_system_proxy():
    """读取 macOS 系统代理设置，自动发现 Clash/V2Ray 等代理软件实际端口。"""
    try:
        import subprocess, re
        result = subprocess.run(["scutil", "--proxy"], capture_output=True, text=True, timeout=3)
        if result.returncode != 0:
            return []
        output = result.stdout
        proxies = []
        http_match = re.search(r"HTTPEnable\s*:\s*1", output)
        if http_match:
            host_m = re.search(r"HTTPProxy\s*:\s*(\S+)", output)
            port_m = re.search(r"HTTPPort\s*:\s*(\d+)", output)
            if host_m and port_m:
                proxies.append(f"http://{host_m.group(1)}:{port_m.group(1)}")
        https_match = re.search(r"HTTPSEnable\s*:\s*1", output)
        if https_match:
            host_m = re.search(r"HTTPSProxy\s*:\s*(\S+)", output)
            port_m = re.search(r"HTTPSPort\s*:\s*(\d+)", output)
            if host_m and port_m:
                proxies.append(f"http://{host_m.group(1)}:{port_m.group(1)}")
        socks_match = re.search(r"SOCKSEnable\s*:\s*1", output)
        if socks_match:
            host_m = re.search(r"SOCKSProxy\s*:\s*(\S+)", output)
            port_m = re.search(r"SOCKSPort\s*:\s*(\d+)", output)
            if host_m and port_m:
                proxies.append(f"socks5://{host_m.group(1)}:{port_m.group(1)}")
        return proxies
    except Exception:
        return []

def _scan_local_proxy_ports():
    """快速扫描本地常见代理端口，发现未在硬编码列表中的活跃代理。"""
    import socket
    extra_ports = [7898, 7899, 1080, 1087, 8080, 8118, 9090, 20171]
    found = []
    for port in extra_ports:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.15):
                found.append(f"http://127.0.0.1:{port}")
        except Exception:
            pass
    return found

def _edge_proxy_attempts(proxy=None):
    """已经熔断的代理和直连不再塞回尝试列表。"""
    if proxy is not None:
        attempts = [proxy]
        if not _proxy_route_blocked(None):
            attempts.append(None)
    else:
        attempts = list(_get_candidate_tts_proxies())
    kept = []
    for item in attempts:
        if _proxy_route_blocked(item) or item in kept:
            continue
        kept.append(item)
    return kept


def _get_candidate_tts_proxies():
    candidates = []
    env_p = os.getenv("EDGE_TTS_PROXY") or os.getenv("all_proxy") or os.getenv("http_proxy") or os.getenv("https_proxy")
    if env_p and env_p.strip():
        candidates.append(env_p.strip())
    for local_p in ["http://127.0.0.1:7897", "http://127.0.0.1:7890", "http://127.0.0.1:10809"]:
        if local_p not in candidates:
            candidates.append(local_p)
    # 自动检测 macOS 系统代理设置（Clash/V2Ray 开启系统代理时自动注入）
    for sys_p in _detect_system_proxy():
        if sys_p not in candidates:
            candidates.append(sys_p)
    live_proxies = [p for p in candidates if _check_proxy_alive(p) and not _proxy_route_blocked(p)]
    # 若硬编码+系统代理全部失败，扫描常见端口做最后挣扎
    if not live_proxies:
        print("⚠️ [TTS] 所有已知代理端口均不可达，正在扫描本地常见代理端口...", flush=True)
        _invalidate_proxy_cache()
        for scan_p in _scan_local_proxy_ports():
            if scan_p not in candidates and _check_proxy_alive(scan_p) and not _proxy_route_blocked(scan_p):
                live_proxies.append(scan_p)
                print(f"✅ [TTS] 发现活跃代理端口: {scan_p}", flush=True)
    # 直连只在这条路线还没熔断时保留。端口通但连不上语音服务时，不再每条片子干等。
    if not _proxy_route_blocked(None):
        live_proxies.append(None)
    return live_proxies

async def amake_word_vtt(text, voice, rate, pitch, out_path, sub_path, proxy=None):
    """v10.29.17：原子性下载写入，彻底防止网络抖动残留 0 字节损坏音频文件。支持智能代理与直连双通道自愈降级。"""
    out_path = Path(out_path)
    sub_path = Path(sub_path)
    tmp_out = out_path.with_name(f"{out_path.stem}.tmp_{uuid.uuid4().hex[:6]}{out_path.suffix}")
    tmp_sub = sub_path.with_name(f"{sub_path.stem}.tmp_{uuid.uuid4().hex[:6]}{sub_path.suffix}")

    # 直连只在没熔断时出现。不要在过滤之后再把 None 加回来。
    proxies_to_try = _edge_proxy_attempts(proxy)
    if not proxies_to_try:
        raise TimeoutError("Edge TTS 通道已熔断")

    last_exc = None
    for cur_proxy in proxies_to_try:
        try:
            try:
                if cur_proxy:
                    communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="WordBoundary", proxy=cur_proxy)
                else:
                    communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="WordBoundary")
            except TypeError:
                communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="WordBoundary")
            words = []

            async def _drain():
                started = asyncio.get_running_loop().time()
                saw_audio = False
                with open(tmp_out, "wb") as f:
                    async for chunk in communicate.stream():
                        if not saw_audio and asyncio.get_running_loop().time() - started > 8:
                            raise TimeoutError("TTS 8s 内没有音频数据")
                        if chunk["type"] == "audio":
                            saw_audio = True
                            f.write(chunk["data"])
                        elif chunk["type"] == "WordBoundary":
                            start_sec = chunk["offset"] / 10000000.0
                            dur_sec = chunk["duration"] / 10000000.0
                            words.append({
                                "word": chunk["text"],
                                "start": start_sec,
                                "end": start_sec + dur_sec
                            })

            drain_timeout = max(60, int(len(text) * 0.35))
            await asyncio.wait_for(_drain(), timeout=drain_timeout)
            if not tmp_out.exists() or tmp_out.stat().st_size <= 1000:
                raise RuntimeError(f"TTS 生成产物过小或为空 (size={tmp_out.stat().st_size if tmp_out.exists() else 0})")

            segments = align_words_to_text(text, words)

            with open(tmp_sub, "w", encoding="utf-8") as f:
                f.write("WEBVTT\n\n")
                for idx, seg in enumerate(segments, 1):
                    def format_time(s):
                        h = int(s // 3600)
                        m = int((s % 3600) // 60)
                        sec = s % 60
                        return f"{h:02d}:{m:02d}:{sec:06.3f}"

                    f.write(f"{idx}\n")
                    f.write(f"{format_time(seg['start'])} --> {format_time(seg['end'])}\n")
                    f.write(f"{seg['text']}\n\n")

            # 原子性替换至正式文件
            os.replace(tmp_out, out_path)
            os.replace(tmp_sub, sub_path)
            return True
        except Exception as e:
            tmp_out.unlink(missing_ok=True)
            tmp_sub.unlink(missing_ok=True)
            last_exc = e
            if _tts_route_failure(e):
                _mark_proxy_route_dead(cur_proxy)
            if cur_proxy:
                print(f"⚠️ [TTS] 代理 {cur_proxy} 连接失败: {e}，自动切换下一通道/直连自愈重试...")
            else:
                print(f"⚠️ [TTS] 直连失败: {e}", flush=True)
            continue

    if last_exc:
        raise last_exc
    return False

def is_network_or_dns_outage(exc):
    """检测是否属于底层网络断网、DNS解析黑洞、代理端口拒绝等网络层故障。"""
    if exc is None:
        return False
    msg = str(exc).lower()
    tname = type(exc).__name__.lower()
    keywords = [
        "gaierror", "nodename nor servname", "clientconnectordnserror",
        "clientconnectorerror", "clienthttpproxyerror", "connectionrefused",
        "proxyerror", "timeouterror", "timed out", "handshake", "connection reset",
        "403", "forbidden", "cannot connect to host", "skewadjustmenterror", "errno 8", "errno 61"
    ]
    return any(k in msg or k in tname for k in keywords)


def make_word_vtt(text, voice, rate, pitch, out_path, sub_path, proxy=None):
    make_word_vtt.last_error = None
    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(amake_word_vtt(text, voice, rate, pitch, out_path, sub_path, proxy=proxy))
        loop.close()
        return True
    except Exception as e:
        make_word_vtt.last_error = e
        print(f"❌ [make_word_vtt] 报错: {e}")
        return False


make_word_vtt.last_error = None

def _doubao_speech_api_key():
    return os.getenv("DOUBAO_SPEECH_API_KEY") or os.getenv("AI_MEDIA_ARK_API_KEY") or os.getenv("ARK_API_KEY") or ""


def synthesize_with_doubao_tts(text, out_path, voice_role_id=""):
    """火山豆包语音 API 已彻底下线，系统纯走本地 Edge-TTS 与 GPT-SoVITS。"""
    return False


def _apply_global_speed_boost(rate_str, boost_override=None):
    """v10.8: 短视频节奏加速——在既有 rate 基础上叠加 +10%（默认），
    可用 EDGE_TTS_SPEED_BOOST_PCT 环境变量覆盖（例：'0' 关闭；'15' 改 +15%）。
    edge-tts 支持累加，如原 rate='+4%'、boost=+10%，结果为 '+14%'。
    """
    try:
        boost_raw = os.getenv("EDGE_TTS_SPEED_BOOST_PCT", "10").strip()
        boost = int(boost_override) if boost_override is not None else (int(boost_raw) if boost_raw else 0)
    except (TypeError, ValueError):
        boost = 10
    if not boost:
        return rate_str
    m = re.match(r"^([+-]?)(\d+)%?$", (rate_str or "0%").strip())
    if not m:
        return f"+{boost}%"
    sign = m.group(1) or "+"
    val = int(m.group(2))
    combined = (val if sign == "+" else -val) + boost
    return ("+" if combined >= 0 else "") + str(combined) + "%"


_CN_DIGIT_MAP = {
    "0": "零", "1": "一", "2": "二", "3": "三", "4": "四",
    "5": "五", "6": "六", "7": "七", "8": "八", "9": "九",
}


def _digits_read_cn(num_str):
    """逐位念：98 → 九八，2027 → 二零二七（用于年份，非数量）。"""
    return "".join(_CN_DIGIT_MAP.get(c) or c for c in num_str)


# 2 位年份缩写的时间点线索：跟在数字后表示"某年做了某事"，而非"多少年时长"。
# 例：98年买的 / 20年建的 / 08年那会 / 98年二轮承包地 → 年份；承包30年 / 30年承包 → 时长（不匹配）。
# 注意：裸"承包"两义（98年承包=年份 / 30年承包=时长），故不收；只收明确指历史节点的词。
_YEAR_ABBR_CUE = (
    "买|卖|建|盖|种|签|办|出生|拿下|入手|那|开始|落户|确权|登记|"
    "二轮|三轮|一轮|分的|分田|包产|入社|建社"  # 承包轮次/历史事件线索（不含裸"承包"）
)

# 4 位年份后即使不跟"年"字，只要接这些年份语境词也判定为年份（如 "2027延包" / "2026新规"）。
_YEAR_CONTEXT_WORD = (
    "年|延包|新规|新政|政策|文件|中央|一号|补贴|奖补|改革|规定|办法|通知|"
    "印发|出台|实施|截止|申报|开始|起|以后|以前|之后|之前|底|初|上半年|下半年"
)


def normalize_numbers_for_tts(text):
    """把年份数字改成逐位念，避免 TTS 把 '98年' 读成 '九十八年'（应为'九八年'）。

    - 4 位年份（19xx/20xx）+ 年份语境词（年/延包/新规/政策…） → 逐位：2027延包 → 二零二七延包。
      四位 19xx/20xx 基本必是年份，误伤概率极低（'2000元' 因 '元' 不在语境词内被安全保留）。
    - 2 位年份缩写：仅在有明确时间点线索时转，保护 '承包30年 / 流转20年' 这类时长。
      a) 前置介词 从/自/打/在/到；b) 后接买/建/种等时间点动作。
    """
    text = str(text or "")
    # 4 位年份 19xx/20xx + 年份语境词
    text = re.sub(
        r"(?<!\d)(19\d{2}|20\d{2})(?=(?:" + _YEAR_CONTEXT_WORD + r"))",
        lambda m: _digits_read_cn(m.group(1)),
        text,
    )
    # 2 位年份缩写：前置时间介词
    text = re.sub(
        r"(?<=[从自打在到])(\d{2})(?=年)",
        lambda m: _digits_read_cn(m.group(1)),
        text,
    )
    # 2 位年份缩写：后接时间点动作/词
    text = re.sub(
        r"(?<!\d)(\d{2})年(?=(?:" + _YEAR_ABBR_CUE + r"))",
        lambda m: _digits_read_cn(m.group(1)) + "年",
        text,
    )
    return text


def normalize_pronunciation_for_tts(text):
    """农业与短视频专有多音字校音防线与自愈，防止 TTS 引擎误判词性读错声调。"""
    try:
        import polyphone_defense
        healed, records = polyphone_defense.heal_polyphone_text_for_tts(text)
        if records:
            print(f"🛡️ [多音字自愈] 触发 {len(records)} 处发音校正: {[r['before'] + '→' + r['after'] for r in records]}")
        return healed
    except Exception as _e:
        text = str(text or "")
        return re.sub(r"流转地(?!块|区|段|点|域|界|形|貌|质|租|类)", "流转土地", text)


_CACHED_WHISPER_MODEL = None


def get_whisper_model():
    """全局单例缓存 Whisper 模型，避免单次任务重复从磁盘载入模型耗时。"""
    global _CACHED_WHISPER_MODEL
    if _CACHED_WHISPER_MODEL is None:
        import whisper
        _CACHED_WHISPER_MODEL = whisper.load_model("base")
    return _CACHED_WHISPER_MODEL


def generate_proportional_vtt(audio_path, script_text_or_list, vtt_path):
    """基于音频总时长的智能比例字幕分配器（0秒瞬时生成，100%兜底不报错）。"""
    try:
        dur = get_duration(audio_path)
        if not dur or dur <= 0:
            dur = 5.0

        if isinstance(script_text_or_list, list):
            raw_text = "，".join(str(s) for s in script_text_or_list)
        else:
            raw_text = str(script_text_or_list or "")
        sents = split_text_into_clean_sentences(raw_text)

        if not sents:
            sents = [clean_subtitle_text(str(script_text_or_list or ""))]

        char_lens = [max(1, len(re.sub(r"[\s，。！？!?；;：:、]", "", s))) for s in sents]
        total_chars = max(1, sum(char_lens))

        def _fmt(s):
            h = int(s // 3600)
            m = int((s % 3600) // 60)
            sec = s % 60
            return f"{h:02d}:{m:02d}:{sec:06.3f}"

        lines = ["WEBVTT\n"]
        cur_st = 0.0
        acc_chars = 0
        for idx, (sent, clen) in enumerate(zip(sents, char_lens), 1):
            acc_chars += clen
            et = dur * (acc_chars / total_chars)
            if idx == len(sents):
                et = dur
            lines.append(f"{idx}\n{_fmt(cur_st)} --> {_fmt(et)}\n{sent}\n")
            cur_st = et

        Path(vtt_path).write_text("\n".join(lines), encoding="utf-8")
        print(f"🎙️ [VTT-Proportional] 成功按文字比例生成 {len(sents)} 句字幕时间轴 → {vtt_path}", flush=True)
        return Path(vtt_path).exists() and Path(vtt_path).stat().st_size > 20
    except Exception as e:
        print(f"⚠️ [VTT-Proportional] 比例字幕分配异常: {e}", flush=True)
        return False


def generate_vtt_from_audio_transcription(audio_path, script_text_or_list, vtt_path):
    """使用本地 Whisper 对已生成的 TTS 音频进行真实时间戳与台词逐句精准对齐，生成 100% 音画同步的 WEBVTT 字幕。"""
    try:
        if not audio_path or not Path(audio_path).exists() or Path(audio_path).stat().st_size < 1000:
            return generate_proportional_vtt(audio_path, script_text_or_list, vtt_path)

        try:
            model = get_whisper_model()
            res = model.transcribe(str(audio_path), language="zh", fp16=False)
            segs = res.get("segments", [])
            if not segs:
                return generate_proportional_vtt(audio_path, script_text_or_list, vtt_path)
        except Exception as we:
            print(f"⚠️ [VTT-Whisper] Whisper 推理异常: {we}，降级至比例时间轴兜底", flush=True)
            return generate_proportional_vtt(audio_path, script_text_or_list, vtt_path)

        total_audio_dur = segs[-1]["end"]

        # 提取所有 whisper 子句及精准时间
        timed_clauses = []
        for seg in segs:
            st = float(seg["start"])
            et = float(seg["end"])
            dur = et - st
            raw_text = seg.get("text", "")
            raw_parts = [p.strip() for p in re.split(r"[,，。！？!?；; \n]", raw_text) if p.strip()]
            if not raw_parts:
                timed_clauses.append({"start": st, "end": et, "text": raw_text})
                continue
            total_len = sum(len(p) for p in raw_parts)
            cur_t = st
            for p in raw_parts:
                part_dur = dur * (len(p) / total_len) if total_len > 0 else dur / len(raw_parts)
                timed_clauses.append({
                    "start": cur_t,
                    "end": cur_t + part_dur,
                    "text": p
                })
                cur_t += part_dur

        if isinstance(script_text_or_list, list):
            raw_text = "，".join(str(s) for s in script_text_or_list)
        else:
            raw_text = str(script_text_or_list or "")
        sents = split_text_into_clean_sentences(raw_text)

        final_subs = []
        if sents:
            char_lens = [len(re.sub(r"[\s，。！？!?；;：:、]", "", s)) for s in sents]
            total_chars = max(1, sum(char_lens))
            cur_st = 0.0
            acc_char = 0
            for s_idx, (sent, clen) in enumerate(zip(sents, char_lens)):
                acc_char += clen
                target_ratio = acc_char / total_chars
                target_et = target_ratio * total_audio_dur
                if s_idx == len(sents) - 1:
                    target_et = total_audio_dur

                best_et = target_et
                if timed_clauses:
                    candidates = [c["end"] for c in timed_clauses if cur_st < c["end"] <= target_et + 0.5]
                    if candidates:
                        best_et = max(candidates)

                et_time = min(total_audio_dur, max(cur_st + 0.3, best_et))
                if s_idx == len(sents) - 1:
                    et_time = total_audio_dur

                final_subs.append({
                    "text": sent,
                    "start": cur_st,
                    "end": et_time
                })
                cur_st = et_time
        else:
            for seg in segs:
                txt = seg.get("text", "").strip()
                if txt:
                    final_subs.append({"start": float(seg["start"]), "end": float(seg["end"]), "text": txt})

        def _fmt(s):
            h = int(s // 3600)
            m = int((s % 3600) // 60)
            sec = s % 60
            return f"{h:02d}:{m:02d}:{sec:06.3f}"

        lines = ["WEBVTT\n"]
        for idx, item in enumerate(final_subs, 1):
            st = _fmt(item["start"])
            et = _fmt(item["end"])
            tx = item["text"]
            lines.append(f"{idx}\n{st} --> {et}\n{tx}\n")

        Path(vtt_path).write_text("\n".join(lines), encoding="utf-8")
        print(f"🎙️ [VTT-Whisper] 成功精准对齐生成 {len(final_subs)} 句字幕时间轴 → {vtt_path}", flush=True)
        return Path(vtt_path).exists() and Path(vtt_path).stat().st_size > 20
    except Exception as e:
        print(f"⚠️ [VTT-Whisper] 自动对齐字幕生成异常: {e}，降级至比例时间轴兜底", flush=True)
        return generate_proportional_vtt(audio_path, script_text_or_list, vtt_path)


def synthesize_with_macos_say(text, out_path):
    """Edge 和 GPT-SoVITS 都不可用时，用 macOS say 留下有声口播。"""
    out_path = Path(out_path)
    spoken = re.sub(r"\s+", "", str(text or "")).strip()[:500]
    if len(spoken) < 2:
        return False
    aiff = out_path.with_suffix(".say.aiff")
    voices = []
    env_voice = os.getenv("AGRI_SAY_VOICE", "").strip()
    if env_voice:
        voices.append(env_voice)
    voices.extend(["Tingting", "Meijia"])
    wrote = False
    for voice in voices:
        try:
            res = subprocess.run(
                ["say", "-v", voice, "-o", str(aiff), spoken],
                capture_output=True, text=True, timeout=40,
            )
            if res.returncode == 0 and aiff.exists() and aiff.stat().st_size > 1000:
                wrote = True
                break
            print(f"⚠️ [TTS] macOS say 音色 {voice} 未写出音频", flush=True)
        except Exception as exc:
            print(f"⚠️ [TTS] macOS say 音色 {voice} 失败: {exc}", flush=True)
    if not wrote:
        aiff.unlink(missing_ok=True)
        return False
    try:
        conv = subprocess.run(
            [FFMPEG_BIN, "-y", "-i", str(aiff), "-ar", "24000", "-ac", "1", str(out_path)],
            capture_output=True, timeout=30,
        )
    finally:
        aiff.unlink(missing_ok=True)
    if conv.returncode != 0 or not out_path.exists() or out_path.stat().st_size <= 1000:
        return False
    try:
        generate_proportional_vtt(out_path, spoken, out_path.with_suffix(".vtt"))
    except Exception as exc:
        print(f"⚠️ [TTS] 系统语音字幕兜底失败: {exc}", flush=True)
    do_tts.last_engine = "macos_say"
    do_tts.last_degraded = True
    try:
        out_path.with_suffix(".degraded").write_text("macos_say\n", encoding="utf-8")
    except Exception as exc:
        print(f"⚠️ [TTS] 系统语音标记写入失败: {exc}", flush=True)
    print(f"✅ [TTS] 第三梯队 macOS 系统语音兜底成功: {out_path} ({out_path.stat().st_size} bytes)", flush=True)
    return True


def stamp_tts_voice(audio_path, voice_role_id, sichuan, text="", speed_boost_pct=None):
    """记下这条口播是哪个音色、字幕是否按句对齐、文本哈希与语速增益。换音色、换文本或变语速均不得复用。"""
    t_clean = str(text or "").strip()
    t_hash = hashlib.md5(t_clean.encode("utf-8")).hexdigest() if t_clean else ""
    meta = {
        "voice_role_id": str(voice_role_id or ""),
        "sichuan": bool(sichuan),
        "align": "sentence" if sichuan else "engine",
        "text_hash": t_hash,
        "speed_boost_pct": int(speed_boost_pct) if speed_boost_pct is not None else None,
    }
    Path(audio_path).with_suffix(".voice.json").write_text(
        json.dumps(meta, ensure_ascii=False),
        encoding="utf-8",
    )


def tts_voice_reusable(audio_path, voice_role_id, sichuan, text="", speed_boost_pct=None):
    """同一音色、同一对齐方式、同一文本哈希与同一语速增益才复用。四川话没有按句时间轴时必须重合成。"""
    side = Path(audio_path).with_suffix(".voice.json")
    if not side.exists():
        # 若没有元数据，且调用方传入了 text 或 speed_boost_pct，无法验证一致性，禁止盲目复用
        if text or speed_boost_pct is not None:
            return False
        return not bool(sichuan)
    try:
        meta = json.loads(side.read_text(encoding="utf-8"))
    except Exception:
        return False
    if str(meta.get("voice_role_id") or "") != str(voice_role_id or ""):
        return False
    if sichuan and meta.get("align") != "sentence":
        return False
    t_clean = str(text or "").strip()
    if t_clean:
        t_hash = hashlib.md5(t_clean.encode("utf-8")).hexdigest()
        if meta.get("text_hash") and meta.get("text_hash") != t_hash:
            return False
        if not meta.get("text_hash"):
            return False
    if speed_boost_pct is not None:
        rec_boost = meta.get("speed_boost_pct")
        if rec_boost is not None and int(rec_boost) != int(speed_boost_pct):
            return False
        if rec_boost is None:
            return False
    vtt = Path(audio_path).with_suffix(".vtt")
    if sichuan and (not vtt.exists() or vtt.stat().st_size < 20):
        return False
    return True


def split_spoken_sentences(text):
    """按字幕会切开的标点拆句。顿号留在句内，避免把一条字幕拆成两段声音。"""
    pieces = []
    buf = []
    for ch in str(text or ""):
        if ch == "\n":
            ch = "。"
        buf.append(ch)
        if ch in ",，。！？!?;；":
            piece = "".join(buf).strip()
            buf = []
            core = re.sub(r"[\s，。！？!?；;：:、,.]", "", piece)
            if core:
                pieces.append(piece)
    tail = "".join(buf).strip()
    core = re.sub(r"[\s，。！？!?；;：:、,.]", "", tail)
    if core:
        if tail[-1:] not in "。！？!?":
            tail += "。"
        pieces.append(tail)
    return pieces


def _read_wav_mono16(path):
    with wave.open(str(path)) as wf:
        rate = wf.getframerate()
        width = wf.getsampwidth()
        channels = wf.getnchannels()
        frames = wf.getnframes()
        raw = wf.readframes(frames)
    if width != 2 or channels not in (1, 2):
        raise RuntimeError(f"不支持的音频格式: {path}")
    if channels == 2:
        mono = bytearray()
        for i in range(0, len(raw), 4):
            mono.extend(raw[i:i + 2])
        raw = bytes(mono)
    samples = [int.from_bytes(raw[i:i + 2], "little", signed=True) for i in range(0, len(raw), 2)]
    if rate != 24000 and samples:
        import audioop
        raw = b"".join(int(s).to_bytes(2, "little", signed=True) for s in samples)
        raw, _ = audioop.ratecv(raw, 2, 1, rate, 24000, None)
        samples = [int.from_bytes(raw[i:i + 2], "little", signed=True) for i in range(0, len(raw), 2)]
        rate = 24000
    return samples, rate


def _write_wav_mono16(path, samples, rate=24000):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"".join(int(max(-32768, min(32767, s))).to_bytes(2, "little", signed=True) for s in samples))


def _trim_synth_silence(samples, rate, thresh=500, pad_ms=40):
    if not samples or rate <= 0:
        return samples
    hop = max(1, int(rate * 0.01))
    pad = int(rate * pad_ms / 1000)

    def loud(i):
        chunk = samples[i:i + hop]
        return chunk and sum(abs(s) for s in chunk) / len(chunk) > thresh

    first = 0
    for i in range(0, len(samples), hop):
        if loud(i):
            first = max(0, i - pad)
            break
    last = len(samples)
    for i in range(max(0, len(samples) - hop), -1, -hop):
        if loud(i):
            last = min(len(samples), i + hop + pad)
            break
    if last - first < int(rate * 0.25):
        return samples
    return samples[first:last]


def _write_sentence_vtt(cues, vtt_path):
    def _fmt(sec):
        sec = max(0.0, float(sec))
        h = int(sec // 3600)
        m = int((sec % 3600) // 60)
        s = sec % 60
        return f"{h:02d}:{m:02d}:{s:06.3f}"

    lines = ["WEBVTT", ""]
    for idx, (start, end, text) in enumerate(cues, 1):
        shown = _display_subtitle_text(text) or text
        lines.append(str(idx))
        lines.append(f"{_fmt(start)} --> {_fmt(end)}")
        lines.append(shown)
        lines.append("")
    Path(vtt_path).write_text("\n".join(lines), encoding="utf-8")


def synthesize_sichuan_sentence_track(text, out_path, role, timeout):
    """一句一口播，字幕时间轴就是这句音频的起止。封面延时由混剪统一加。"""
    sentences = split_spoken_sentences(text)
    if not sentences:
        return False
    out_path = Path(out_path)
    pieces = []
    cues = []
    cursor = 0.0
    failed = False
    temps = []
    api_local_voice_engines.hold_sovits()
    try:
        for idx, sentence in enumerate(sentences, 1):
            tmp = out_path.with_name(out_path.stem + f".sent{idx}.wav")
            temps.append(tmp)
            tmp.unlink(missing_ok=True)
            ok = api_local_voice_engines.synthesize_with_sovits(
                sentence, tmp, role=role, timeout=timeout,
            )
            if not ok or not tmp.exists() or tmp.stat().st_size < 1000:
                print(f"⚠️ [TTS] 四川话分句合成失败: {sentence}", flush=True)
                failed = True
                break
            try:
                samples, rate = _read_wav_mono16(tmp)
            except Exception as exc:
                print(f"⚠️ [TTS] 四川话分句音频无法读取: {sentence} / {exc}", flush=True)
                failed = True
                break
            samples = _trim_synth_silence(samples, rate)
            dur = len(samples) / float(rate or 24000)
            if dur < 0.2:
                print(f"⚠️ [TTS] 四川话分句过短: {sentence} {dur:.2f}s", flush=True)
                failed = True
                break
            cues.append((cursor, cursor + dur, sentence))
            pieces.extend(samples)
            cursor += dur
    finally:
        api_local_voice_engines.release_sovits_hold()
        for tmp in temps:
            tmp.unlink(missing_ok=True)
    if failed or not pieces or not cues:
        out_path.unlink(missing_ok=True)
        out_path.with_suffix(".vtt").unlink(missing_ok=True)
        return False
    _write_wav_mono16(out_path, pieces, 24000)
    _write_sentence_vtt(cues, out_path.with_suffix(".vtt"))
    print(
        f"✅ [TTS] 四川话按 {len(cues)} 句对齐，口播 {cursor:.2f}s → {out_path.name}",
        flush=True,
    )
    return out_path.exists() and out_path.stat().st_size > 1000


def do_tts(text, out_path, avatar_name="", voice_role_id="", speed_boost_pct=None):
    try:
        out_path = Path(out_path)
        sub_path = Path(out_path).with_suffix(".vtt")
        text = normalize_numbers_for_tts(text)  # 年份逐位念，修复 98年→九十八年
        text = normalize_pronunciation_for_tts(text)  # 涉农专有多音字校正，修复 流转地(de)→流转土地(dì)
        do_tts.last_engine = ""
        do_tts.last_degraded = False
        out_path.with_suffix(".degraded").unlink(missing_ok=True)
        # 工作台下拉框会直接传入 group:/accent:/random。先解析成具体角色，再合成。
        raw_voice = str(voice_role_id or "").strip()
        raw_low = raw_voice.lower()
        if (
            not raw_voice
            or raw_low in {"random", "all"}
            or raw_low.startswith("group:")
            or raw_low.startswith("accent:")
            or "random" in raw_low
        ):
            voice_role_id = api_voice_roles.pick_random_voice_role(raw_voice or "random")
        role = api_voice_roles.get_voice_role(voice_role_id) if voice_role_id else None
        is_sichuan_role = bool(role and (role.get("accent") == "sichuan" or "四川" in role.get("group", "") or "四川" in role.get("name", "")))
        # 冷启动要先把 GPT-SoVITS 模型载进内存。这台机器上 360 秒会在出声前被掐掉。
        sovits_timeout = max(900, int(len(text) * 2.5))
        sovits_tried = False

        # 1. 如果角色显式要求本地克隆引擎 (GPT-SoVITS)，优先走本地，不走豆包。
        if api_local_voice_engines.should_try_sovits(role):
            if is_sichuan_role:
                # 🌶️ 纯正四川真人方言是用户显式选定的方言资产，不可受历史临时熔断限制
                _tts_runtime().sovits_until = 0

            if _sovits_circuit_open():
                print(f"⚠️ [TTS] GPT-SoVITS 熔断中，跳过角色克隆: {role.get('name')}", flush=True)
            else:
                print(f"🎙️ [TTS] 使用本地 GPT-SoVITS 克隆引擎合成: {role.get('name')} (超时上限: {sovits_timeout}s)")
                _sovits_started = time.time()
                sovits_tried = True
                if is_sichuan_role:
                    # 按字幕句合成。时间轴来自每句真实时长，不再按字数平摊。
                    synthesized = synthesize_sichuan_sentence_track(text, out_path, role, sovits_timeout)
                else:
                    synthesized = api_local_voice_engines.synthesize_with_sovits(
                        text, out_path, role=role, timeout=sovits_timeout,
                    )
                    if synthesized:
                        generate_vtt_from_audio_transcription(out_path, text, sub_path)
                if synthesized:
                    do_tts.last_engine = "gpt-sovits"
                    return True
                if not is_sichuan_role and time.time() - _sovits_started >= sovits_timeout - 5:
                    _open_sovits_circuit(900)
                    print("⚠️ [TTS] GPT-SoVITS 超时，本进程后续跳过克隆", flush=True)
                
        # 2. 火山豆包语音 API 已彻底下线，系统纯走本地 Edge-TTS 音色库并由本地 Whisper 对齐字幕
        def _try_cli_tts(target_voice, target_rate, target_pitch="+0Hz"):
            cli_proxies = [p for p in _edge_proxy_attempts() if p is None or _check_proxy_alive(p)]
            if not cli_proxies:
                return False
            for p_try in cli_proxies:
                cmd = [EDGE_TTS_BIN, "--voice", target_voice, f"--rate={target_rate}", f"--pitch={target_pitch}", "--text", text, "--write-media", str(out_path), "--write-subtitles", str(sub_path)]
                if p_try:
                    cmd.extend(["--proxy", p_try])
                try:
                    run_cmd_monitored(cmd, check=True, timeout=25)
                    if out_path.exists() and out_path.stat().st_size > 1000:
                        return True
                except Exception as cli_err:
                    if _tts_route_failure(cli_err):
                        _mark_proxy_route_dead(p_try)
                    if p_try:
                        print(f"⚠️ [TTS CLI] 代理 {p_try} 异常，切换下一通道...")
                    else:
                        print(f"⚠️ [TTS CLI] 直连执行异常: {cli_err}")
                out_path.unlink(missing_ok=True)
                sub_path.unlink(missing_ok=True)
            return False

        is_net_err = False
        if _edge_circuit_open():
            print("⚠️ [TTS] Edge 通道熔断中，跳过远端口播", flush=True)
            is_net_err = True
        elif is_sichuan_role:
            # 🌶️ 铁律：四川纯正真人方言严禁静默降级为普通话 Edge-TTS（如 zh-CN-YunyangNeural），避免成片货不对板
            print(f"⚠️ [TTS] 四川真人方言角色 ({role.get('name') if role else ''}) 本地克隆未产出，严禁降级为普通话 Edge-TTS", flush=True)
            is_net_err = True
        elif role:
            voice = role.get("edge_voice", "zh-CN-XiaoxiaoNeural")
            rate = role.get("rate", "0%")
            if not rate.startswith("+") and not rate.startswith("-"):
                rate = "+" + rate
            rate = _apply_global_speed_boost(rate, speed_boost_pct)  # 混剪可使用专用节奏增益
            pitch = role.get("pitch", "0Hz")
            if not pitch.startswith("+") and not pitch.startswith("-"):
                pitch = "+" + pitch
            print(f"🎙️ [TTS] 第一梯队 Edge-TTS 角色音色: {role.get('name')} / {voice} / rate={rate} pitch={pitch}")
            is_net_err = False
            for attempt in range(3):
                if make_word_vtt(text, voice, rate, pitch, out_path, sub_path) and out_path.exists() and out_path.stat().st_size > 1000:
                    return True
                if _tts_route_failure(make_word_vtt.last_error):
                    print(f"⚠️ [TTS Fast-Fail] 捕获网络/DNS/代理故障: {make_word_vtt.last_error}，立即熔断远端并切换第二梯队本地 GPT-SoVITS！", flush=True)
                    is_net_err = True
                    break
                time.sleep(random.uniform(0.3, 0.8))

            if not is_net_err:
                # 选中音色多次重试失败且非网络断网时，根据性别回退同性别的保底音色池轮换
                is_male = any(m in voice.lower() for m in ["yun", "male", "nan"])
                fallback_voices = (
                    ["zh-CN-YunxiNeural", "zh-CN-YunjianNeural", "zh-CN-YunyangNeural"]
                    if is_male else
                    ["zh-CN-XiaoxiaoNeural", "zh-CN-XiaoyiNeural", "zh-CN-XiaohanNeural"]
                )
                for fb_v in fallback_voices:
                    if fb_v == voice:
                        continue
                    print(f"⚠️ [TTS] 尝试轮换保底音色: {fb_v}")
                    out_path.unlink(missing_ok=True)
                    sub_path.unlink(missing_ok=True)
                    for attempt in range(2):
                        if make_word_vtt(text, fb_v, rate, pitch, out_path, sub_path) and out_path.exists() and out_path.stat().st_size > 1000:
                            return True
                        if _tts_route_failure(make_word_vtt.last_error):
                            is_net_err = True
                            break
                        time.sleep(random.uniform(0.3, 0.8))
                    if is_net_err:
                        break

                if not is_net_err:
                    # CLI 备用命令兜底（优先 live 代理，失败后无缝切换直连）
                    if _try_cli_tts(fallback_voices[0], rate, pitch):
                        return True
        else:
            gender = "female"
            if "na" in avatar_name.lower():
                gender = "male"
            voice = "zh-CN-XiaoxiaoNeural" if gender == "female" else "zh-CN-YunyangNeural"
            default_rate = _apply_global_speed_boost("+0%", speed_boost_pct)
            print(f"🎙️ [TTS] 第一梯队 Edge-TTS 分配音色: {voice} / rate={default_rate}")
            is_net_err = False
            for attempt in range(3):
                if make_word_vtt(text, voice, default_rate, "+0Hz", out_path, sub_path) and out_path.exists() and out_path.stat().st_size > 1000:
                    return True
                if _tts_route_failure(make_word_vtt.last_error):
                    print(f"⚠️ [TTS Fast-Fail] 捕获网络/DNS/代理故障: {make_word_vtt.last_error}，立即熔断远端并切换第二梯队本地 GPT-SoVITS！", flush=True)
                    is_net_err = True
                    break
                time.sleep(random.uniform(0.3, 0.8))
            if not is_net_err:
                # CLI 备用命令兜底（优先 live 代理，失败后无缝切换直连）
                if _try_cli_tts(voice, default_rate, "+0Hz"):
                    return True
        if is_net_err:
            _open_edge_circuit()
        if out_path.exists() and out_path.stat().st_size > 1000:
            do_tts.last_engine = do_tts.last_engine or "edge-tts"
            return True

        # 3. 第二梯队：本地 GPT-SoVITS。同一句已经克隆过就不再冷启动第二次。
        if sovits_tried:
            print("⚠️ [TTS] 本句本地克隆已试过，不再二次拉起模型。", flush=True)
        elif not is_sichuan_role and _sovits_circuit_open():
            print("⚠️ [TTS] GPT-SoVITS 熔断中，跳过克隆兜底", flush=True)
        else:
            print(f"⚠️ [TTS] 启动第二梯队智能兜底：本地 GPT-SoVITS 神经网络克隆引擎与 Whisper 兜底合成... (超时上限: {sovits_timeout}s)", flush=True)
            _sovits_started = time.time()
            if api_local_voice_engines.synthesize_with_sovits(text, out_path, role=role, timeout=sovits_timeout):
                generate_vtt_from_audio_transcription(out_path, text, sub_path)
                if out_path.exists() and out_path.stat().st_size > 1000:
                    print(f"✅ [TTS] 第二梯队本地 GPT-SoVITS 兜底成功: {out_path} ({out_path.stat().st_size} bytes)", flush=True)
                    do_tts.last_engine = "gpt-sovits"
                    return True
            if not is_sichuan_role and time.time() - _sovits_started >= sovits_timeout - 5:
                _open_sovits_circuit(900)
                print("⚠️ [TTS] GPT-SoVITS 超时，本进程后续跳过克隆", flush=True)

        # 4. 第三梯队：有声但非克隆音色。
        if is_sichuan_role:
            print("⚠️ [TTS] 🌶️ 四川真人方言角色严禁降级为 macOS 系统普通话机械音，确保音色纯正", flush=True)
            out_path.unlink(missing_ok=True)
            sub_path.unlink(missing_ok=True)
            return False

        print("⚠️ [TTS] 启动第三梯队：macOS 系统语音兜底，成片需人工听审后再发布", flush=True)
        if synthesize_with_macos_say(text, out_path):
            return True

        out_path.unlink(missing_ok=True)
        sub_path.unlink(missing_ok=True)
        return False
    except Exception as e:
        print(f"❌ [TTS] 报错: {e}")
        try:
            out_path.unlink(missing_ok=True)
            sub_path.unlink(missing_ok=True)
            Path(out_path).with_suffix(".degraded").unlink(missing_ok=True)
        except Exception:
            pass
        return False


def _build_amix_filter(input_labels, output_label, duration="longest"):
    """Build fixed-gain amix; delayed/finished tracks must not change other tracks' gain."""
    labels = list(input_labels or [])
    return (
        f"{''.join(labels)}amix=inputs={len(labels)}:duration={duration}:"
        f"dropout_transition=0:normalize=0[{output_label}]"
    )


def _build_ducked_amix_filter(voice_label, bgm_label, output_label, duration="first"):
    """Sidechain Ducking: When voiceover is active, dynamically attenuate BGM by 12-14dB.
    When voice stops or pauses, BGM recovers smoothly (attack=15ms, release=250ms).
    """
    clean_v = voice_label.strip("[]")
    return (
        f"{voice_label}asplit=2[{clean_v}_main][{clean_v}_sc];"
        f"{bgm_label}[{clean_v}_sc]sidechaincompress=threshold=0.08:ratio=8:attack=15:release=250[bgm_ducked];"
        f"[{clean_v}_main][bgm_ducked]amix=inputs=2:duration={duration}:dropout_transition=0:normalize=0[{output_label}]"
    )


def _append_audio_mix_filters(filters, mix_inputs, has_bgm):
    """Append audio mixing filters with broadcast-grade sidechain ducking."""
    if len(mix_inputs) > 1:
        filters.append(_build_amix_filter(mix_inputs, "voice_mixed", duration="longest"))
        if has_bgm:
            filters.append(_build_ducked_amix_filter("[voice_mixed]", "[bgm]", "aout", duration="first"))
        else:
            filters[-1] = filters[-1].replace("[voice_mixed]", "[aout]")
        return "[aout]"

    if len(mix_inputs) == 1:
        voice_label = mix_inputs[0]
        if has_bgm:
            filters.append(_build_ducked_amix_filter(voice_label, "[bgm]", "aout", duration="first"))
        else:
            for idx in range(len(filters) - 1, -1, -1):
                if voice_label in filters[idx]:
                    filters[idx] = filters[idx].replace(voice_label, "[aout]")
                    break
        return "[aout]"

    if has_bgm:
        for idx in range(len(filters) - 1, -1, -1):
            if "[bgm]" in filters[idx]:
                filters[idx] = filters[idx].replace("[bgm]", "[aout]")
                break
        return "[aout]"
    return None

def do_rvc_conversion(driving_video_path, out_path, rvc_model_name):
    try:
        temp_wav = out_path.with_suffix(".temp.wav")
        run_cmd_monitored([FFMPEG_BIN, "-y", "-i", str(driving_video_path), "-vn", "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "2", str(temp_wav)], check=True)
        rvc_dir = Path.home() / "RVC"
        rvc_cmd = ["conda", "run", "-n", "rvc", "python", "tools/infer_cli.py", "--input_path", str(temp_wav), "--opt_path", str(out_path), "--model_name", rvc_model_name, "--device", "mps", "--f0method", "rmvpe", "--is_half", "True"]
        run_cmd_monitored(rvc_cmd, cwd=str(rvc_dir), check=True)
        if temp_wav.exists(): temp_wav.unlink()
        return True
    except Exception as e:
        print(f"❌ [RVC] 失败: {e}")
        return False

def step_generate_avatar(source_img_path, driving_video_path, allow_expired=False) -> Path | None:
    lp_dir = Path.home() / "LivePortrait"
    anim_dir = lp_dir / "animations"
    anim_dir.mkdir(parents=True, exist_ok=True)
    source_img = Path(source_img_path)
    driving_video = Path(driving_video_path)
    source_mtime = source_img.stat().st_mtime
    exact = anim_dir / f"{source_img.stem}--{driving_video.stem}.mp4"
    if exact.exists() and (allow_expired or exact.stat().st_mtime > source_mtime):
        return exact
    all_mp4 = sorted(anim_dir.glob("*.mp4"), key=lambda f: f.stat().st_mtime, reverse=True)
    for f in all_mp4:
        if source_img.stem in f.stem and driving_video.stem[:8] in f.stem and not f.stem.startswith("lipsync"):
            if allow_expired or f.stat().st_mtime > source_mtime: return f
    print(f"⚠️ [数字人] 触发生成...")
    target_mp4 = anim_dir / f"{source_img.stem}--{driving_video.stem}.mp4"
    if trigger_comfyui_liveportrait(source_img, driving_video, target_mp4):
        return target_mp4
    return None

def trigger_comfyui_liveportrait(source_img: Path, driving_video: Path, out_file: Path) -> bool:
    COMFYUI_URL = "http://127.0.0.1:8188"
    CLIENT_ID = str(uuid.uuid4())
    comfy_dir = Path.home() / "ComfyUI"
    input_dir = comfy_dir / "input"
    output_dir = comfy_dir / "output"
    img_name = f"lp_src_{uuid.uuid4().hex[:8]}_{source_img.name}"
    vid_name = f"lp_drv_{uuid.uuid4().hex[:8]}_{driving_video.name}"
    shutil.copy2(source_img, input_dir / img_name)
    shutil.copy2(driving_video, input_dir / vid_name)
    prefix = f"Avatar_{int(time.time())}"
    workflow = {
        "8": {"class_type": "LoadImage", "inputs": {"image": img_name}},
        "10": {"class_type": "DownloadAndLoadLivePortraitModels", "inputs": {"precision": "auto", "mode": "human"}},
        "11": {"class_type": "LivePortraitLoadCropper", "inputs": {"onnx_device": "CPU", "keep_model_loaded": True}},
        "12": {"class_type": "VHS_LoadVideo", "inputs": {"video": vid_name, "custom_width": 512, "custom_height": 512}},
        "13": {"class_type": "LivePortraitCropper", "inputs": {"pipeline": ["10", 0], "cropper": ["11", 0], "source_image": ["8", 0], "scale": 2.3}},
        "14": {"class_type": "LivePortraitProcess", "inputs": {"pipeline": ["10", 0], "crop_info": ["13", 1], "source_image": ["8", 0], "driving_images": ["12", 0], "stitching": True}},
        "18": {"class_type": "VHS_VideoCombine", "inputs": {"images": ["14", 0], "filename_prefix": prefix, "format": "video/h264-mp4"}}
    }
    try:
        payload = json.dumps({"prompt": workflow, "client_id": CLIENT_ID}).encode()
        req = urllib.request.Request(f"{COMFYUI_URL}/prompt", data=payload, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as resp:
            prompt_id = json.loads(resp.read()).get("prompt_id")
        if not prompt_id: return False
        start = time.time()
        while time.time() - start < 3600:
            hist_req = urllib.request.Request(f"{COMFYUI_URL}/history/{prompt_id}")
            with urllib.request.urlopen(hist_req) as h_resp:
                history = json.loads(h_resp.read())
            if prompt_id in history:
                matches = list(output_dir.glob(f"{prefix}*.mp4"))
                if matches:
                    shutil.move(matches[0], out_file)
                    return True
            time.sleep(5)
    except Exception as e:
        import traceback
        print(f"❌ [ComfyUI 数字人] 触发 ComfyUI 异常: {e}")
        traceback.print_exc()
    return False

def run_watermark_removal(input_video_path: Path, output_video_path: Path) -> bool:
    COMFYUI_URL = "http://127.0.0.1:8188"
    CLIENT_ID = str(uuid.uuid4())
    WORKFLOW_PATH = Path("/path/to/home/ComfyUI/user/default/workflows/三农视频生产套件/5_自动无损去水印.json")
    if not WORKFLOW_PATH.exists(): return False
    comfy_dir = Path.home() / "ComfyUI"
    input_dir = comfy_dir / "input"
    output_dir = comfy_dir / "output"
    vid_name = f"wm_rem_{uuid.uuid4().hex[:8]}_{input_video_path.name}"
    shutil.copy2(input_video_path, input_dir / vid_name)
    with open(WORKFLOW_PATH, "r", encoding="utf-8") as f:
        workflow = json.load(f)
    workflow["1"]["inputs"]["video"] = vid_name
    prefix = f"Removed_{int(time.time())}"
    workflow["10"]["inputs"]["filename_prefix"] = prefix
    try:
        payload = json.dumps({"prompt": workflow, "client_id": CLIENT_ID}).encode()
        req = urllib.request.Request(f"{COMFYUI_URL}/prompt", data=payload, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as resp:
            prompt_id = json.loads(resp.read()).get("prompt_id")
        if not prompt_id: return False
        start = time.time()
        while time.time() - start < 600:
            hist_req = urllib.request.Request(f"{COMFYUI_URL}/history/{prompt_id}")
            with urllib.request.urlopen(hist_req) as h_resp:
                history = json.loads(h_resp.read())
            if prompt_id in history:
                matches = list(output_dir.glob(f"{prefix}*.mp4"))
                if matches:
                    shutil.move(matches[0], output_video_path)
                    return True
            time.sleep(5)
    except Exception as e:
        import traceback
        print(f"❌ [ComfyUI 去水印] 触发 ComfyUI 异常: {e}")
        traceback.print_exc()
    return False

def parse_vtt_timings(vtt_path):
    """Read VTT entries verbatim with their precise start/end timestamps from edge-tts WordBoundary.
    No re-splitting, no merging – the VTT already contains perfectly aligned sentences."""
    if not vtt_path or not Path(vtt_path).exists():
        return []
    import re
    with open(vtt_path, "r", encoding="utf-8") as f:
        content = f.read()
    pattern = re.compile(r"(\d+)\s*\n(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*\n(.+?)(?=\n\s*\n|\n*$)", re.DOTALL)
    matches = pattern.findall(content)
    results = []
    for m in matches:
        start_ms = int(m[1])*3600000 + int(m[2])*60000 + int(m[3])*1000 + int(m[4])
        end_ms = int(m[5])*3600000 + int(m[6])*60000 + int(m[7])*1000 + int(m[8])
        text = m[9].replace("\n", " ").strip()
        start_sec = start_ms / 1000.0
        end_sec = end_ms / 1000.0
        duration = max(0.1, end_sec - start_sec)
        if text:
            results.append({
                "text": text,
                "start": start_sec,
                "end": end_sec,
                "duration": duration
            })
    return results


def _clean_explicit_markers(text):
    """去除显式标记符号（如【...】、「...」、*...*、<hl>...</hl>），返回纯净文本"""
    cleaned = str(text or "")
    cleaned = re.sub(r'【([^】]+)】', r'\1', cleaned)
    cleaned = re.sub(r'「([^」]+)」', r'\1', cleaned)
    cleaned = re.sub(r'\*([^*]+)\*', r'\1', cleaned)
    cleaned = re.sub(r'</?hl>', '', cleaned)
    return cleaned


def _extract_explicit_markers(text):
    """主动提取创作者或文案中显式标注的关键词"""
    explicit_words = []
    patterns = [r'【([^】]+)】', r'「([^」]+)」', r'\*([^*]+)\*', r'<hl>([^<]+)</hl>']
    for pat in patterns:
        for m in re.finditer(pat, str(text or "")):
            w = m.group(1).strip()
            if w and w not in explicit_words:
                explicit_words.append(w)
    return explicit_words


def _display_subtitle_text(text):
    return clean_subtitle_text(text)


def _prefer_cover_background(scenes):
    for scene in scenes or []:
        if scene.get("type") == "image":
            return scene.get("path")
    return scenes[0].get("path") if scenes else None


def _extract_first_frame_to(bg_path_out: Path, source_path: str) -> bool:
    """将素材（图片直接拷贝 / 视频抽第 1 帧）保存到 bg_path_out。返回是否成功。"""
    try:
        if not source_path or not Path(source_path).exists():
            return False
        src = Path(source_path)
        bg_path_out.parent.mkdir(parents=True, exist_ok=True)
        ext = src.suffix.lower()
        if ext in (".jpg", ".jpeg", ".png", ".webp"):
            shutil.copyfile(str(src), str(bg_path_out))
            return True
        # 视频：ffmpeg 抽第 1 帧
        cmd = [FFMPEG_BIN, "-y", "-ss", "0.5", "-i", str(src),
               "-frames:v", "1", "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
               "-q:v", "2", str(bg_path_out)]
        run_cmd_monitored(cmd, capture_output=True)
        return bg_path_out.exists() and bg_path_out.stat().st_size > 1000
    except Exception as e:
        print(f"⚠️ 抽首帧失败: {e}")
        return False


def build_video_canvas_filter(
    src_path: Union[str, Path],
    target_w: int = 1080,
    target_h: int = 1920,
    fps: int = 25,
    pts_expr: str = "PTS-STARTPTS",
    extra_filter: str = "",
    overlay_input_tag: str = "",
    output_tag: str = "v"
) -> str:
    """
    自适应视频画幅滤镜（上下高斯模糊背景 + 中间 100% 清晰原画）：
    - 针对 16:9 等横屏或宽高比明显宽于目标画幅的视频资产：
      背景流：等比放大至填满 target_w x target_h，居中裁切后施加 boxblur=25:5 柔和高斯模糊；
      前景流：保持原画宽高比缩放至宽度 target_w (scale=target_w:-2)，完全保留 100% 原始像素锐度与无裁切画幅；
      合成流：居中覆盖 overlay=0:(H-h)/2，上下垂直留白区域由自然环境模糊背景无缝衬托；
      彻底根除横屏强行放大裁切导致丢损 68.3% 水平画面与数码插值拉伸模糊。
    - 针对原生竖屏资产（w <= h 且宽高比接近 9:16）：
      使用标准 scale + crop 保持满屏填充。
    """
    sw, sh = probe_dimensions(src_path)
    is_horizontal = (sw > 0 and sh > 0 and (sw > sh or (sw / sh > (target_w / target_h) * 1.05)))

    if is_horizontal:
        base_filter = (
            f"[0:v]split[bg_in][fg_in];"
            f"[bg_in]scale={target_w}:{target_h}:force_original_aspect_ratio=increase,crop={target_w}:{target_h},boxblur=25:5[bg];"
            f"[fg_in]scale={target_w}:-2[fg];"
            f"[bg][fg]overlay=0:(H-h)/2,fps={fps},setpts={pts_expr}{extra_filter}"
        )
    else:
        base_filter = (
            f"[0:v]scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
            f"crop={target_w}:{target_h},fps={fps},setpts={pts_expr}{extra_filter}"
        )

    if overlay_input_tag:
        return f"{base_filter}[base];[base]{overlay_input_tag}overlay=0:0[{output_tag}]"
    else:
        return f"{base_filter}[{output_tag}]"


def _apply_bg_source_before_remotion(cover_cfg: dict, assets_or_scenes, is_policy: bool) -> dict:
    """v10.11 —— 合成前根据 cover_bg_source/policy_bg_source 三态决定 Remotion 背景。
       first_frame: 抽本行素材首帧 → assets/branding/{cover|policy}_bg_firstframe.jpg，覆盖 *_bg_path 并 enabled=True
       upload:    保持 config 内 *_bg_path/*_bg_enabled 原状
       none:      *_bg_enabled=False（Remotion 走纯渐变）
    返回一份**副本** cfg（不写盘），供 get_or_render_cover / get_or_render_cover_policy 使用。"""
    cfg = dict(cover_cfg)
    src_key = "policy_bg_source" if is_policy else "cover_bg_source"
    path_key = "policy_bg_path" if is_policy else "cover_bg_path"
    enab_key = "policy_bg_enabled" if is_policy else "cover_bg_enabled"
    mode = str(cfg.get(src_key) or "first_frame").strip().lower()
    if mode == "none":
        cfg[enab_key] = False
        cfg[path_key] = ""
        return cfg
    if mode == "upload":
        # 尊重手工上传：只要有 path 就 enabled
        if cfg.get(path_key) and Path(str(cfg.get(path_key))).exists():
            cfg[enab_key] = True
        else:
            cfg[enab_key] = False
        return cfg
    # first_frame
    try:
        scenes = []
        for item in (assets_or_scenes or []):
            p = item.get("path") or item.get("origin")
            t = item.get("type") or ("image" if str(p or "").lower().endswith((".jpg",".jpeg",".png",".webp")) else "video")
            if p:
                scenes.append({"type": t, "path": p})
        first_src = _prefer_cover_background(scenes)
        if not first_src:
            cfg[enab_key] = False
            cfg[path_key] = ""
            return cfg
        branding = Path(__file__).parent / "assets" / "branding"
        branding.mkdir(parents=True, exist_ok=True)
        fname = "policy_bg_firstframe.jpg" if is_policy else "cover_bg_firstframe.jpg"
        out = branding / fname
        if _extract_first_frame_to(out, first_src):
            cfg[path_key] = str(out)
            cfg[enab_key] = True
        else:
            cfg[enab_key] = False
            cfg[path_key] = ""
    except Exception as e:
        print(f"⚠️ first_frame 抽帧失败：{e}")
        cfg[enab_key] = False
    return cfg

def _norm_align_text(text):
    """句级对齐用归一化：去空白与标点，保留汉字/字母/数字。"""
    s = re.sub(r"[\s\W_]+", "", str(text or ""), flags=re.UNICODE)
    return s.lower()


def _sentence_align_score(a, b):
    """口播句 ↔ 锚点句相似度 [0,1]。优先子串包含，其次 difflib。"""
    from difflib import SequenceMatcher
    na, nb = _norm_align_text(a), _norm_align_text(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    if na in nb or nb in na:
        return 0.92 + 0.08 * min(len(na), len(nb)) / max(len(na), len(nb))
    return SequenceMatcher(None, na, nb).ratio()


def _order_images_by_slots(images, material_slots):
    """按 material_slots.slot_index 稳定排序路径，再追加 images 中多余路径。"""
    if not material_slots:
        return list(images or [])
    slots = sorted(
        [s for s in material_slots if isinstance(s, dict) and s.get("path")],
        key=lambda s: int(s.get("slot_index") if s.get("slot_index") is not None else (int(s.get("media_index") or s.get("slot_ordinal") or 1) - 1)),
    )
    ordered = []
    seen = set()
    for s in slots:
        p = str(s.get("path") or "").strip()
        if not p or p in seen:
            continue
        seen.add(p)
        ordered.append(p)
    for img in images or []:
        p = str(img or "").strip()
        if p and p not in seen:
            seen.add(p)
            ordered.append(p)
    return ordered


def _build_scene_material_map(sents, n_mat, material_slots=None, align_mode=None):
    """句级强对齐：字幕句 i → 素材下标 mi。

    策略：
    1) sentence_slot：先用 anchor_sentence / anchor 文本匹配（贪心唯一），未命中再按槽序/分桶补齐
    2) 默认：句数 ≤ 素材 → 一句一镜；句数 > 素材 → 连续分桶
    返回 (scene_material, material_sentences, slot_meta_by_mi)
    """
    num_scenes = len(sents)
    slot_meta_by_mi = {}
    slots = []
    if material_slots:
        slots = sorted(
            [s for s in material_slots if isinstance(s, dict)],
            key=lambda s: int(s.get("slot_index") if s.get("slot_index") is not None else (int(s.get("media_index") or 1) - 1)),
        )[:n_mat]
        for mi, s in enumerate(slots):
            slot_meta_by_mi[mi] = {
                "slot_index": int(s.get("slot_index") if s.get("slot_index") is not None else mi),
                "media_index": int(s.get("media_index") or (mi + 1)),
                "anchor": s.get("anchor") or "",
                "anchor_sentence": s.get("anchor_sentence") or "",
                "shot_type": s.get("shot_type") or "",
                "key_number": s.get("key_number") or "",
            }

    use_strong = bool(align_mode == "sentence_slot" or (slots and any(
        (s.get("anchor_sentence") or s.get("anchor")) for s in slots
    )))

    scene_material = [0] * num_scenes
    material_sentences = {mi: [] for mi in range(n_mat)}

    if use_strong and n_mat > 0 and num_scenes > 0:
        # 【辉哥硬规则 2026-07-22】同片内禁止复用同一素材、画面只前进不回头。
        # 旧逻辑用 anchor 文本相似度匹配，会让后面的句子匹配回前面的素材
        # （如句4"农业经营"又命中 slot0），造成同素材在一片内出现两次 + 画面跳回。
        # 改为「单调连续分块」：每个素材占一段连续字幕，按 slot 顺序推进，
        # 素材少于句数时相邻字幕合并到同一镜（画面只出一次），素材绝不复用。
        # 用 anchor 匹配找每个素材的"锚点句"作为分块中心，保证语义对齐 + 单调。
        anchor_center = {}  # mi -> 最佳锚点句 si
        used_si = set()
        pairs = []
        for si, sent in enumerate(sents):
            for mi in range(n_mat):
                meta = slot_meta_by_mi.get(mi) or {}
                score = _sentence_align_score(sent, meta.get("anchor_sentence") or "")
                anchor = str(meta.get("anchor") or "").strip()
                if anchor and len(anchor) >= 2 and anchor in str(sent or ""):
                    score = max(score, 0.55)
                else:
                    score = max(score, _sentence_align_score(sent, anchor) * 0.65)
                pairs.append((score, si, mi))
        pairs.sort(key=lambda x: (-x[0], x[1], x[2]))
        for score, si, mi in pairs:
            if score < 0.38:
                break
            if mi in anchor_center or si in used_si:
                continue
            anchor_center[mi] = si
            used_si.add(si)

        # 确定每个素材的锚点句序（无匹配的按 slot 顺序均分兜底），并强制单调递增
        centers = []
        for mi in range(n_mat):
            centers.append(anchor_center.get(mi, mi * num_scenes // max(1, n_mat)))
        # 单调化：素材必须按 slot 顺序在时间轴上依次推进，后一个中心 >= 前一个
        for mi in range(1, n_mat):
            if centers[mi] <= centers[mi - 1]:
                centers[mi] = centers[mi - 1] + 1
        centers = [min(c, num_scenes - 1) for c in centers]

        # 边界策略：素材少于句数时，按「均分为主 + 锚点微调」切连续块，
        # 避免最后一个素材独吞剩余全部句（画面长时间不切换）。
        # 1) 先均分出每素材的理想句数；2) 锚点句尽量落在对应块内做微调。
        base = num_scenes // n_mat
        extra = num_scenes % n_mat  # 前 extra 个素材各多 1 句
        boundaries = [0]
        acc = 0
        for mi in range(n_mat):
            seg = base + (1 if mi < extra else 0)
            acc += seg
            boundaries.append(acc)
        # 锚点微调：均分为主（画面均匀切换），锚点只在均分边界附近小幅微调，
        # 幅度上限 = 每块基准句数的一半，防止锚点把边界拉塌成"一个素材独吞剩余全部句"。
        even_boundaries = list(boundaries)
        nudge_cap = max(1, base // 2)
        for mi in range(1, n_mat):
            c_prev = centers[mi - 1]
            c_cur = centers[mi]
            ideal = (c_prev + c_cur + 1) // 2
            even_b = even_boundaries[mi]
            # 限制在均分边界 ± nudge_cap 内
            target = max(even_b - nudge_cap, min(ideal, even_b + nudge_cap))
            lo_limit = boundaries[mi - 1] + 1          # 前块至少留 1 句
            hi_limit = even_boundaries[mi + 1] - 1     # 后块至少留 1 句
            if lo_limit <= hi_limit:
                boundaries[mi] = max(lo_limit, min(target, hi_limit))
        boundaries[-1] = num_scenes

        material_sentences = {mi: [] for mi in range(n_mat)}
        for mi in range(n_mat):
            lo, hi = boundaries[mi], boundaries[mi + 1]
            for si in range(lo, hi):
                scene_material[si] = mi
                material_sentences[mi].append(si)
        # 保证每个 mi 的句子按时间序
        for mi in material_sentences:
            material_sentences[mi] = sorted(material_sentences[mi])
        # 自检：每素材恰好用一次连续块，无复用无跳回
        _seq = [scene_material[si] for si in range(num_scenes)]
        _monotonic = all(_seq[i] <= _seq[i + 1] for i in range(len(_seq) - 1))
        print(
            f"[prepare_frames · 单调连续分块] scenes={num_scenes} mats={n_mat} "
            f"monotonic={_monotonic} boundaries={boundaries} "
            f"map={[(i, scene_material[i]) for i in range(min(num_scenes, 20))]}",
            flush=True,
        )
        return scene_material, material_sentences, slot_meta_by_mi

    # 默认顺序映射
    if num_scenes <= n_mat:
        scene_material = list(range(num_scenes))
        material_sentences = {i: [i] for i in range(num_scenes)}
    else:
        material_sentences = {mi: [] for mi in range(n_mat)}
        for si in range(num_scenes):
            mi = min(n_mat - 1, si * n_mat // num_scenes)
            material_sentences[mi].append(si)
        scene_material = [0] * num_scenes
        for mi, sis in material_sentences.items():
            for si in sis:
                scene_material[si] = mi
    return scene_material, material_sentences, slot_meta_by_mi


_HUD_FONTS_CACHE = None

def _get_hud_fonts():
    global _HUD_FONTS_CACHE
    if _HUD_FONTS_CACHE:
        return _HUD_FONTS_CACHE
    pf_candidates = [
        "/System/Library/AssetsV2/com_apple_MobileAsset_Font8/86ba2c91f017a3749571a82f2c6d890ac7ffb2fb.asset/AssetData/PingFang.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    ]
    font_bold = None
    font_reg = None
    font_small = None
    for pfp in pf_candidates:
        if Path(pfp).exists():
            try:
                font_bold = ImageFont.truetype(pfp, 26, index=11)
                font_reg = ImageFont.truetype(pfp, 22, index=7)
                font_small = ImageFont.truetype(pfp, 18, index=7)
                break
            except Exception:
                try:
                    font_bold = ImageFont.truetype(pfp, 26)
                    font_reg = ImageFont.truetype(pfp, 22)
                    font_small = ImageFont.truetype(pfp, 18)
                    break
                except Exception:
                    pass
    if not font_bold:
        font_bold = font_reg = font_small = ImageFont.load_default()
    _HUD_FONTS_CACHE = (font_bold, font_reg, font_small)
    return _HUD_FONTS_CACHE


def _detect_video_tier(account_key=None, lane=None, title=None, script=None):
    acc = str(account_key or "").lower()
    l = str(lane or "").lower()
    t = str(title or "")
    if isinstance(script, list):
        s = " ".join([str(x) for x in script])
    elif isinstance(script, dict):
        s = str(script.get("content") or "")
    else:
        s = str(script or "")
    combined = f"{t} {s}"

    if "douyin_1" in acc or "wechat_1" in acc or l in ["inspection", "resource", "实勘", "验真"]:
        return 1
    if "douyin_2" in acc or "wechat_2" in acc or l in ["feasibility", "planning", "规划", "算盘", "造梦"]:
        return 2
    if "douyin_3" in acc or "wechat_3" in acc or l in ["compliance", "policy", "合规", "合同", "排雷"]:
        return 3

    if any(k in combined for k in ["合同", "违约", "红线", "非粮化", "备案", "法务", "看护房", "退租", "清算", "定金", "买卖"]):
        return 3
    if any(k in combined for k in ["算盘", "造价", "投资", "回本", "大棚", "适种", "亩均", "收益", "irr", "盈亏", "成本"]):
        return 2
    return 1


def _draw_tier_hud_overlay(ov, tier=1, scene_idx=0, num_scenes=1, title="", fonts=None):
    # 根据用户审美与产品体验反馈：坚决不加顶部遮罩内容层
    # 保持短视频画面纯净通透，避免与顶部主标题/挂件标签冲突重叠
    return ov
    card_w = 980
    card_h = 136
    left_x = (1080 - card_w) // 2
    right_x = left_x + card_w
    bottom_y = top_y + card_h

    # 四角测绘瞄准准星 brackets
    bracket_len = 16
    bracket_color = (255, 255, 255, 90)
    od.line([(left_x - 10, top_y - 10), (left_x - 10 + bracket_len, top_y - 10)], fill=bracket_color, width=2)
    od.line([(left_x - 10, top_y - 10), (left_x - 10, top_y - 10 + bracket_len)], fill=bracket_color, width=2)
    od.line([(right_x + 10, top_y - 10), (right_x + 10 - bracket_len, top_y - 10)], fill=bracket_color, width=2)
    od.line([(right_x + 10, top_y - 10), (right_x + 10, top_y - 10 + bracket_len)], fill=bracket_color, width=2)
    od.line([(left_x - 10, bottom_y + 10), (left_x - 10 + bracket_len, bottom_y + 10)], fill=bracket_color, width=2)
    od.line([(left_x - 10, bottom_y + 10), (left_x - 10, bottom_y + 10 - bracket_len)], fill=bracket_color, width=2)
    od.line([(right_x + 10, bottom_y + 10), (right_x + 10 - bracket_len, bottom_y + 10)], fill=bracket_color, width=2)
    od.line([(right_x + 10, bottom_y + 10), (right_x + 10, bottom_y + 10 - bracket_len)], fill=bracket_color, width=2)

    stage = min(2, scene_idx // 2)

    if tier == 1:
        # Tier 1: 客观实勘档案 (Cyber Slate / Cyan Accent)
        bg_color = (8, 18, 28, 220)
        border_color = (56, 189, 248, 160)
        od.rounded_rectangle([left_x, top_y, right_x, bottom_y], radius=14, fill=bg_color, outline=border_color, width=2)

        od.rounded_rectangle([left_x + 16, top_y + 14, left_x + 195, top_y + 44], radius=6, fill=(14, 116, 144, 230))
        od.text((left_x + 24, top_y + 18), "📡 客观实勘档案", font=font_bold, fill=(255, 255, 255))

        od.text((left_x + 210, top_y + 20), "GPS高精度工程测绘 · 全物理要素核验", font=font_reg, fill=(56, 189, 248))
        od.ellipse([right_x - 110, top_y + 22, right_x - 98, top_y + 34], fill=(239, 68, 68))
        od.text((right_x - 90, top_y + 18), "LIVE", font=font_small, fill=(255, 255, 255))

        od.line([(left_x + 16, top_y + 52), (right_x - 16, top_y + 52)], fill=(56, 189, 248, 60), width=1)

        if stage == 0:
            od.text((left_x + 20, top_y + 62), "坐标: N 30°42'18\" E 104°15'32\"", font=font_reg, fill=(224, 242, 254))
            od.text((left_x + 400, top_y + 62), "坡度落差: <2.5°", font=font_reg, fill=(224, 242, 254))
            od.text((left_x + 680, top_y + 62), "动力电: 50kVA三相", font=font_reg, fill=(52, 211, 153))
            od.text((left_x + 20, top_y + 98), "道路: 4.5米硬化机耕道", font=font_reg, fill=(186, 230, 253))
            od.text((left_x + 400, top_y + 98), "排灌: 自流水渠直通田头", font=font_reg, fill=(186, 230, 253))
            od.text((left_x + 680, top_y + 98), "⚠️ 瑕疵自曝: 中心微洼地", font=font_reg, fill=(251, 191, 36))
        elif stage == 1:
            od.text((left_x + 20, top_y + 62), "土壤质地: 深度沙壤土(微酸)", font=font_reg, fill=(224, 242, 254))
            od.text((left_x + 400, top_y + 62), "有效耕层: ≥45cm", font=font_reg, fill=(224, 242, 254))
            od.text((left_x + 680, top_y + 62), "机耕便利度: 98%", font=font_reg, fill=(52, 211, 153))
            od.text((left_x + 20, top_y + 98), "水源距离: 泵房直抽150米", font=font_reg, fill=(186, 230, 253))
            od.text((left_x + 400, top_y + 98), "地块形态: 规则集中连片", font=font_reg, fill=(186, 230, 253))
            od.text((left_x + 680, top_y + 98), "⚠️ 现状: 需小范围清表", font=font_reg, fill=(251, 191, 36))
        else:
            od.text((left_x + 20, top_y + 62), "东至: 规划机耕主道", font=font_reg, fill=(224, 242, 254))
            od.text((left_x + 400, top_y + 62), "南至: 生态林灌渠", font=font_reg, fill=(224, 242, 254))
            od.text((left_x + 680, top_y + 62), "西/北: 集中连片农田", font=font_reg, fill=(52, 211, 153))
            od.text((left_x + 20, top_y + 98), "权属确认: 权属清晰无纠纷", font=font_reg, fill=(186, 230, 253))
            od.text((left_x + 400, top_y + 98), "交地状态: 随时可进场施工", font=font_reg, fill=(186, 230, 253))
            od.text((left_x + 680, top_y + 98), "验真评分: 98.5分", font=font_reg, fill=(251, 191, 36))

    elif tier == 2:
        # Tier 2: 产业规划与经营算盘 (Emerald / Gold Accent)
        bg_color = (6, 24, 18, 220)
        border_color = (245, 158, 11, 160)
        od.rounded_rectangle([left_x, top_y, right_x, bottom_y], radius=14, fill=bg_color, outline=border_color, width=2)

        od.rounded_rectangle([left_x + 16, top_y + 14, left_x + 195, top_y + 44], radius=6, fill=(180, 83, 9, 230))
        od.text((left_x + 24, top_y + 18), "📊 产业规划算盘", font=font_bold, fill=(255, 255, 255))

        od.text((left_x + 210, top_y + 20), "适种可行性论证 · 投资全周期账本", font=font_reg, fill=(251, 191, 36))
        od.rounded_rectangle([right_x - 120, top_y + 16, right_x - 20, top_y + 42], radius=4, fill=(34, 197, 94, 200))
        od.text((right_x - 110, top_y + 20), "ROI模型", font=font_small, fill=(255, 255, 255))

        od.line([(left_x + 16, top_y + 52), (right_x - 16, top_y + 52)], fill=(245, 158, 11, 60), width=1)

        if stage == 0:
            od.text((left_x + 20, top_y + 62), "大棚平米造价: ¥38~55/㎡", font=font_reg, fill=(254, 243, 199))
            od.text((left_x + 380, top_y + 62), "水肥亩均投入: ¥2,400/年", font=font_reg, fill=(254, 243, 199))
            od.text((left_x + 710, top_y + 62), "保本产量: 3200斤/亩", font=font_reg, fill=(52, 211, 153))
            od.text((left_x + 20, top_y + 98), "推荐作物: 连栋精品果蔬/草莓", font=font_reg, fill=(253, 230, 138))
            od.text((left_x + 380, top_y + 98), "静态回收期: 14~18个月", font=font_reg, fill=(253, 230, 138))
            od.text((left_x + 710, top_y + 98), "IRR测算: > 21.4%", font=font_reg, fill=(74, 222, 128))
        elif stage == 1:
            od.text((left_x + 20, top_y + 62), "种苗亩均成本: ¥1,200", font=font_reg, fill=(254, 243, 199))
            od.text((left_x + 380, top_y + 62), "采摘人工弹性: ¥150/人天", font=font_reg, fill=(254, 243, 199))
            od.text((left_x + 710, top_y + 62), "冷链损耗率: < 4.2%", font=font_reg, fill=(52, 211, 153))
            od.text((left_x + 20, top_y + 98), "地头收购均价: ¥6.8/斤", font=font_reg, fill=(253, 230, 138))
            od.text((left_x + 380, top_y + 98), "亩均毛利预估: ¥8,500/年", font=font_reg, fill=(253, 230, 138))
            od.text((left_x + 710, top_y + 98), "盈亏平衡周期: 1.2年", font=font_reg, fill=(74, 222, 128))
        else:
            od.text((left_x + 20, top_y + 62), "首期资本开支: 严控轻资产", font=font_reg, fill=(254, 243, 199))
            od.text((left_x + 380, top_y + 62), "流动资金储备: 3个月营运额", font=font_reg, fill=(254, 243, 199))
            od.text((left_x + 710, top_y + 62), "综合毛利率: 46.8%", font=font_reg, fill=(52, 211, 153))
            od.text((left_x + 20, top_y + 98), "农险兜底: 政策性农业保险", font=font_reg, fill=(253, 230, 138))
            od.text((left_x + 380, top_y + 98), "产销对接: 订单前置锁定", font=font_reg, fill=(253, 230, 138))
            od.text((left_x + 710, top_y + 98), "投资评级: A+级推荐", font=font_reg, fill=(74, 222, 128))

    else:
        # Tier 3: 政策解读与合同避坑 (Deep Ruby / Crimson Accent)
        bg_color = (26, 10, 10, 225)
        border_color = (239, 68, 68, 160)
        od.rounded_rectangle([left_x, top_y, right_x, bottom_y], radius=14, fill=bg_color, outline=border_color, width=2)

        od.rounded_rectangle([left_x + 16, top_y + 14, left_x + 195, top_y + 44], radius=6, fill=(185, 28, 28, 230))
        od.text((left_x + 24, top_y + 18), "⚖️ 合规与合同避坑", font=font_bold, fill=(255, 255, 255))

        od.text((left_x + 210, top_y + 20), "坚守耕地红线 · 流转合同全条款排雷", font=font_reg, fill=(248, 113, 113))
        od.rounded_rectangle([right_x - 120, top_y + 16, right_x - 20, top_y + 42], radius=4, fill=(220, 38, 38, 200))
        od.text((right_x - 110, top_y + 20), "法务护栏", font=font_small, fill=(255, 255, 255))

        od.line([(left_x + 16, top_y + 52), (right_x - 16, top_y + 52)], fill=(239, 68, 68, 60), width=1)

        if stage == 0:
            od.text((left_x + 20, top_y + 62), "红线排查: 严禁永久农田挖塘建房", font=font_reg, fill=(254, 226, 226))
            od.text((left_x + 460, top_y + 62), "设施农用地: 乡镇自然资源所备案", font=font_reg, fill=(254, 226, 226))
            od.text((left_x + 820, top_y + 62), "状态: 已核验", font=font_reg, fill=(52, 211, 153))
            od.text((left_x + 20, top_y + 98), "合同违约条款: 明确履约保证金罚则", font=font_reg, fill=(254, 202, 202))
            od.text((left_x + 460, top_y + 98), "退租清算约定: 附着物不可移动补偿", font=font_reg, fill=(254, 202, 202))
            od.text((left_x + 820, top_y + 98), "防坑指数: ★★★★★", font=font_reg, fill=(251, 191, 36))
        elif stage == 1:
            od.text((left_x + 20, top_y + 62), "种植结构限制: 严禁违规栽种林木", font=font_reg, fill=(254, 226, 226))
            od.text((left_x + 460, top_y + 62), "看护房规范: 严控单层/不得硬化超标", font=font_reg, fill=(254, 226, 226))
            od.text((left_x + 820, top_y + 62), "排雷: 通过", font=font_reg, fill=(52, 211, 153))
            od.text((left_x + 20, top_y + 98), "权属主体穿透: 必须村集体/社员大会签章", font=font_reg, fill=(254, 202, 202))
            od.text((left_x + 460, top_y + 98), "转让中介: 严禁阴阳合同", font=font_reg, fill=(254, 202, 202))
            od.text((left_x + 820, top_y + 98), "避坑等级: 极高", font=font_reg, fill=(251, 191, 36))
        else:
            od.text((left_x + 20, top_y + 62), "不可移动资产: 约定折旧残值归属", font=font_reg, fill=(254, 226, 226))
            od.text((left_x + 460, top_y + 62), "土壤修复责任: 离场土壤无污染交割", font=font_reg, fill=(254, 226, 226))
            od.text((left_x + 820, top_y + 62), "条款: 已固定", font=font_reg, fill=(52, 211, 153))
            od.text((left_x + 20, top_y + 98), "争议管辖: 约定地块所在地人民法院", font=font_reg, fill=(254, 202, 202))
            od.text((left_x + 460, top_y + 98), "合规闭环: 完备流转备案登记", font=font_reg, fill=(254, 202, 202))
            od.text((left_x + 820, top_y + 98), "合规护栏: 100%安全", font=font_reg, fill=(251, 191, 36))

    return ov


# ==============================================================================
# 短视频字幕智能高亮引擎 (Smart Subtitle Highlighting Engine)
# ==============================================================================
try:
    import warnings
    warnings.filterwarnings(
        "ignore",
        message=r".*pkg_resources is deprecated.*",
        category=UserWarning,
    )
    import jieba
    # 扩展产业、法务、工程造价、实勘建档专用词库，加入 jieba 用户词典防止被错误切碎
    PROFESSIONAL_WORDS = [
        # 避坑与法务风险
        "土地流转合同", "土地流转协议", "流转合同", "流转协议", "土地流转费", "土地流转",
        "隐形成本", "隐性支出", "隐性超支", "二次转包", "退出机制", "违约责任", "违约金", "违约条款",
        "规避条款", "退租补偿", "残值补偿", "调价机制", "调价条款", "调价上限", "租金递增",
        "免租期", "净地交付", "半年一付", "资金压力", "资金断裂", "合同陷阱", "法律纠纷", "二次流转",
        "单方违约", "被清场", "吃大亏", "吃闷亏", "冤枉钱", "偷工减料", "被套路", "免责条款",
        "免责约定", "免责解除", "落格差距", "被清零",
        # 实勘与核验
        "实勘档案", "客观实勘", "实勘建档", "客观测绘", "三趟现场", "接手底细", "配套条件", "原始台账", "流转底档",
        "红线界址", "权属年限", "跨界权属", "建档原则", "客观事实", "公开可查", "公开瑕疵", "重点核验",
        "现场复盘", "一次性讲透", "水准仪", "最高积水线", "常水位", "高程标高", "清淤维护",
        # 工程与基建成本
        "水电路土", "低压动力电", "动力电", "机耕道路", "路面承重", "排灌通道", "积水排灌", "排灌公渠",
        "排灌高低差", "排涝隐患", "排水硬伤", "排洪渠", "设施折旧", "土壤翻耕", "大棚造价", "平米造价",
        "钢构账本", "差旅费", "三相电", "外电增容", "基建预算", "热镀锌管", "水泥基础", "地基平整",
        "排水沟渠", "施工测算", "地上附着物", "汛期倒灌",
        # 互动与态度人设
        "评论区", "老粉", "不盲目", "盲目推荐", "连片种植", "集中连片", "连片地", "私信详谈"
    ]
    for bw in PROFESSIONAL_WORDS:
        jieba.add_word(bw)
except Exception:
    jieba = None

PAIN_POINT_TERMS = {
    # 绝杀级痛点与避坑词 (金钱损失/违约法律风险/致命暗坑，最高优先级)
    "隐形成本", "隐性支出", "隐性超支", "二次转包", "退出机制", "违约责任", "违约金", "违约条款",
    "规避条款", "退租补偿", "残值补偿", "调价机制", "调价条款", "调价上限", "资金断裂", "偷工减料",
    "单方违约", "被清场", "吃大亏", "吃闷亏", "冤枉钱", "被套路", "踩坑", "避坑", "被清零",
    "法律纠纷", "合同陷阱"
}

TIER1_CORE_TERMS = {
    # 顶级实勘与核心资产词 (实勘/权属/工程/台账)
    "红线界址", "权属年限", "跨界权属", "原始台账", "流转底档", "水电路土", "平米造价", "大棚造价",
    "钢构账本", "外电增容", "路面承重", "设施折旧", "土壤翻耕", "差旅费", "排涝隐患", "排水硬伤",
    "排灌公渠", "排灌高低差", "接手底细", "实勘档案", "实勘建档", "最高积水线", "地上附着物", "基建预算",
    "汛期倒灌", "涨幅上限", "租金递增", "土地流转合同", "土地流转协议", "流转合同", "免租期", "净地交付", "半年一付"
}

TIER2_TERMS = {
    # 核心动作与专业实体
    "隐患", "实勘", "核验", "实测", "排查", "核算", "流转", "承包", "界定",
    "大棚", "排灌", "清淤", "水利", "农田", "耕地", "果园", "水准仪", "倒灌", "热镀锌管", "水泥基础",
    "客观测绘", "客观事实", "建档原则", "公开可查", "一次性讲透", "重点核验", "现场复盘", "三趟现场",
    "老粉", "不盲目", "盲目推荐", "评论区", "连片地", "排洪渠", "动力电", "常水位", "低压动力电",
    "落格差距", "清淤维护", "高程标高", "地基平整", "排水沟渠"
}

EXCLUDE_WORDS = {
    "这是", "一处", "我们", "你们", "他们", "今天", "把", "和", "与", "去", "前", "后",
    "很多", "朋友", "容易", "漏掉", "时", "首先", "其次", "再次", "这些", "在", "中", "上",
    "必须", "都", "知道", "不", "只", "是", "下一期", "将", "公布", "这类", "说说",
    "你的", "我的", "他的", "的", "了", "一个", "一次", "一下", "这个", "那个", "还有", "就会",
    "看完", "这条", "就能", "对照", "自查", "往往", "更", "要命", "谁有", "谁要", "先把", "动工",
    "才", "发现", "才是", "大头", "进场", "清单", "其一", "其二", "明确", "写清", "细化", "属于",
    "相对", "避免", "算账", "地表", "租金", "可能", "多掏", "务必", "核实", "内部", "外侧", "比如"
}

def split_text_by_keywords(text, target_keywords):
    """根据目标关键词列表精准切分文本为 (token, is_bold) 序列。
    保证 target_keywords 中的词作为独立的 bold token，其余部分作为普通 token。
    """
    if not text:
        return []
    if not target_keywords:
        return [(text, False)]

    # 按长度降序排列关键词，避免短词先匹配导致长词被切碎
    sorted_kws = sorted([k.strip() for k in target_keywords if k and k.strip() and k.strip() in text], key=lambda x: -len(x))
    if not sorted_kws:
        return [(text, False)]

    pattern = "(" + "|".join(re.escape(k) for k in sorted_kws) + ")"
    parts = re.split(pattern, text)

    tokens = []
    kw_set = set(sorted_kws)
    for p in parts:
        if not p:
            continue
        if p in kw_set:
            tokens.append((p, True))
        else:
            tokens.append((p, False))
    return tokens


def extract_keywords_local_nlp(sentences, full_text=None):
    """纯本地、零外部硬编码词库、基于当前文案内容的智能提取算法：
    1. 全局 TextRank & TF-IDF 动态权重分布（整篇文案语义焦点）
    2. N-gram 复合专业概念短语探测（实体/动宾短语）
    3. 句法结构与短视频黄金视觉停留焦点挑选
    """
    try:
        import jieba.analyse
        import jieba.posseg as pseg
    except Exception:
        pass

    if not full_text:
        full_text = "。".join(str(s) for s in sentences)

    try:
        tfidf_tags = dict(jieba.analyse.extract_tags(full_text, topK=60, withWeight=True))
        tr_tags = dict(jieba.analyse.textrank(full_text, topK=60, withWeight=True))
    except Exception:
        tfidf_tags, tr_tags = {}, {}

    global_weights = {}
    for w, sc in tfidf_tags.items():
        global_weights[w] = global_weights.get(w, 0) + sc * 1.5
    for w, sc in tr_tags.items():
        global_weights[w] = global_weights.get(w, 0) + sc * 1.0

    COMMON_STOP_WORDS = {
        "这个", "那个", "这些", "那些", "很多", "朋友", "今天", "一下", "一次", "一个",
        "来看", "其一", "其二", "其三", "往往", "可能", "我们", "你们", "他们", "这是",
        "那是", "就是", "还是", "也是", "不是", "因为", "所以", "如果", "但是", "而且",
        "发现", "有没有", "来看", "知道", "觉得", "认为", "看到", "听到", "说起"
    }
    STOP_FLAGS = {'x', 'w', 'y', 'u', 'c', 'p', 'r', 'f', 'd', 'e', 'o'}

    results = {}
    for idx, sent in enumerate(sentences):
        clean = re.sub(r'^[，。！？!?、；：,;:.\s]+|[，。！？!?、；：,;:.\s]+$', '', str(sent or "")).strip()
        if not clean:
            results[idx] = []
            continue

        explicit = _extract_explicit_markers(sent)
        if explicit:
            results[idx] = explicit[:2]
            continue

        clean_text = _clean_explicit_markers(clean)
        try:
            tokens = list(pseg.cut(clean_text))
        except Exception:
            tokens = [(w, 'n') for w in jieba.cut(clean_text)] if jieba else [(clean_text, 'n')]

        n = len(tokens)
        candidates = []

        # 1. 单词候选
        for i, (w, flag) in enumerate(tokens):
            w = w.strip()
            if len(w) < 2 or w in COMMON_STOP_WORDS or flag in STOP_FLAGS:
                continue
            candidates.append((w, flag, i, i+1))

        # 2. 复合短语
        for i in range(n - 1):
            w1, f1 = tokens[i]
            w2, f2 = tokens[i+1]
            comb = w1 + w2
            if w1 in COMMON_STOP_WORDS or w2 in COMMON_STOP_WORDS or f1 in STOP_FLAGS or f2 in STOP_FLAGS:
                continue
            is_valid = False
            if (f1.startswith('n') or f1 in ('vn', 'an')) and (f2.startswith('n') or f2 in ('vn',)):
                is_valid = True
            elif (f1.startswith('a') or f1.startswith('b')) and f2.startswith('n'):
                is_valid = True
            elif f1 in ('m', 'zg') or f2 in ('q', 'm'):
                is_valid = True
            elif f1 in ('v',) and f2.startswith('n') and any(r in w1 for r in ['规避', '排查', '核查', '漏查', '预防', '自查', '超支']):
                is_valid = True
            if is_valid and 3 <= len(comb) <= 6:
                candidates.append((comb, f"{f1}_{f2}", i, i+2))

        # 3. 三词组合
        for i in range(n - 2):
            w1, f1 = tokens[i]
            w2, f2 = tokens[i+1]
            w3, f3 = tokens[i+2]
            comb = w1 + w2 + w3
            if 4 <= len(comb) <= 6 and all(f.startswith('n') or f in ('vn', 'a', 'm') for f in (f1, f2, f3)):
                candidates.append((comb, f"{f1}_{f2}_{f3}", i, i+3))

        scored = []
        for cand, flag, s_idx, e_idx in candidates:
            score = 0.0
            for gw, g_sc in global_weights.items():
                if gw in cand:
                    score += g_sc * 50.0
            if re.search(r'[一二两三四五六七八九十百千万\d]+(?:趟|项|处|道|条|年|亩|元|度|米|毫米|公分|成|倍|次|款|类|万|千)', cand):
                score += 35.0
            if any(f in flag for f in ['n', 'nz', 'nr', 'vn']):
                score += 25.0
            if any(root in cand for root in ['纠纷', '陷阱', '受损', '漏查', '多掏', '超支', '成本', '泡汤', '大头', '倒灌', '隐患', '违约', '赔偿', '断裂', '底档', '档案', '台账', '核验', '自查', '水电路土', '动力电']):
                score += 28.0
            if 3 <= len(cand) <= 4:
                score += 15.0
            elif len(cand) == 2:
                score += 6.0
            elif len(cand) > 5:
                score -= 10.0
            scored.append((cand, score))

        scored.sort(key=lambda x: -x[1])
        selected = []
        total_len = len(clean_text)
        if total_len <= 3:
            results[idx] = []
            continue

        max_k = 1 if total_len <= 8 else 2
        for cand, sc in scored:
            if len(selected) >= max_k:
                break
            if any(cand in s or s in cand for s in selected):
                continue
            selected.append(cand)

        # 兜底保障
        if not selected and total_len >= 4:
            for w, f, _, _ in sorted(candidates, key=lambda x: -len(x[0])):
                selected.append(w)
                break

        results[idx] = selected

    return results


def extract_script_keywords(sentences, script_context=None, title=None, use_llm=True, llm_timeout=15.0):
    """文案内容智能识别与主动提取主调度器：
    1. 优先提取显式意图标记（【...】）
    2. 尝试 LLM 实时语义主动提炼（带通用 sha256 缓存与 15.0s 超时）
    3. 异常/超时秒级自愈降级至文案语境本地 NLP 智能抽取（彻底抛弃硬编码死词库）
    """
    if not sentences:
        return {}

    # 1. 优先检查是否有显式标注
    has_any_explicit = any(_extract_explicit_markers(s) for s in sentences)
    if has_any_explicit:
        explicit_map = {}
        for idx, s in enumerate(sentences):
            explicit_map[idx] = _extract_explicit_markers(s)[:2]
        if sum(bool(v) for v in explicit_map.values()) >= len(sentences) * 0.5:
            print(f"🎯 [关键词提取] 命中作者/文案显式标记焦点 (Explicit Highlights): {len(explicit_map)} 句已锁定")
            return explicit_map

    # 2. 尝试 LLM 主动提取
    if use_llm:
        try:
            import json
            from concurrent.futures import ThreadPoolExecutor
            from api_agri import call_llm

            prompt = f"""你是一名顶级短视频视觉包装总监。请针对以下短视频口播字幕，根据文案内容主动提取每一句中视觉重心最强、最抓眼球的 1~2 个关键词（用于短视频黄色大字加粗高亮，打造强视觉停留与爆款节奏）。

核心要求：
1. 【原文提取】：必须是文案中原文出现的连续词汇（严禁生造、拼凑或篡改）。
2. 【智能识别视觉重心】：主动识别金钱成本、数字指标、避坑警示、关键动作与核心实体。
   - 过渡/引导短句（如"其一"、"其二"、"关注老辉"）：若无需高亮可返回空列表 []。
3. 【输出格式】：严格返回 JSON 字典，key 为句子序号（字符串 "0" 到 "{len(sentences)-1}"），value 为该句提取的关键词列表（0~2个）。

文案标题：{title or "短视频"}
字幕列表：
{json.dumps(sentences, ensure_ascii=False, indent=2)}

返回 JSON：
"""
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(call_llm, prompt, True, None, True, True)
                raw_json = future.result(timeout=llm_timeout)

            if raw_json:
                data = json.loads(raw_json) if isinstance(raw_json, str) else raw_json
                llm_kws = {}
                for idx in range(len(sentences)):
                    kws = data.get(str(idx)) or data.get(idx) or []
                    sent_clean = _clean_explicit_markers(sentences[idx])
                    valid_kws = [w for w in kws if w in sent_clean]
                    llm_kws[idx] = valid_kws[:2]
                if any(llm_kws.values()):
                    print(f"🤖 [关键词提取] 文案内容智能识别成功 (LLM 模式): {sum(bool(v) for v in llm_kws.values())} 句焦点已定位")
                    return llm_kws
        except Exception as e:
            print(f"⚡ [关键词提取] LLM 提取降级 ({e})，自动切换至文案语境本地智能分析")

    # 3. 降级走本地文案语境 NLP 分析
    local_kws = extract_keywords_local_nlp(sentences)
    print(f"🧠 [关键词提取] 文案语境本地智能分析成功 (Zero-Wordlist Mode): {sum(bool(v) for v in local_kws.values())} 句焦点已定位")
    return local_kws


def segment_and_identify_keywords(text, target_keywords=None):
    """短视频字幕智能高亮切分：
    - 若传入 target_keywords，严格基于该句智能提取的关键词进行高亮切分；
    - 若未传入 target_keywords，优先检查是否有【显式标注】，否则使用文案语境智能提取算法。
    """
    if target_keywords is not None:
        return split_text_by_keywords(text, target_keywords)

    explicit = _extract_explicit_markers(text)
    if explicit:
        return split_text_by_keywords(_clean_explicit_markers(text), explicit)

    # 历史单元测试与单句调用兼容层
    try:
        if jieba:
            words = list(jieba.cut(text))
        else:
            words = re.findall(r"\d+(?:\.\d+)?|[A-Za-z]+|[\u4e00-\u9fff]{1,4}|[^\s]", str(text or ""))
    except Exception:
        words = [text]

    clean_text = str(text or "").strip()
    total_len = len(clean_text)

    scored_candidates = []
    for i, w in enumerate(words):
        if w in EXCLUDE_WORDS or len(w) < 2:
            continue

        score = 0
        if w in PAIN_POINT_TERMS:
            score = 190 + len(w) * 5
        elif w in TIER1_CORE_TERMS:
            score = 150 + len(w) * 5
        elif re.search(r'^[一二两三四五六七八九十百千万\d]+(?:趟|项|处|道|条|年|亩|元|度|米|毫米|厘米|公分|成|倍|次|款|类)', w):
            score = 130 + len(w) * 4
        elif w in TIER2_TERMS:
            score = 90 + len(w) * 3
        elif any(root in w for root in ["权属", "界址", "隐形", "补偿", "违约", "折旧", "翻耕", "承重", "排灌", "台账", "造价", "合同", "清淤", "水准", "倒灌"]):
            score = 85 + len(w) * 3
        else:
            score = 30 + len(w) * 2

        scored_candidates.append((w, score, i))

    scored_candidates.sort(key=lambda x: -x[1])

    selected_words = set()
    current_hl_len = 0
    max_count = 1 if total_len <= 9 else 2
    max_ratio = 0.50 if total_len <= 7 else 0.40

    for w, sc, idx in scored_candidates:
        if len(selected_words) >= max_count:
            break
        if (current_hl_len + len(w)) / max(1, total_len) > max_ratio and selected_words:
            continue
        if sc >= 160 and len(w) >= 4 and not selected_words:
            selected_words.add(w)
            break
        selected_words.add(w)
        current_hl_len += len(w)

    if not selected_words and total_len >= 4:
        for w in sorted(words, key=lambda x: -len(x)):
            if w not in EXCLUDE_WORDS and len(w) >= 2:
                selected_words.add(w)
                break

    tokens = []
    for w in words:
        tokens.append((w, w in selected_words))
    return tokens


def prepare_frames(images, script, logo_path, out_dir, vtt_path=None, subtitle_style=None, material_slots=None, align_mode=None, account_key=None, lane=None, title=None):
    """生成分镜画面+字幕叠层+3梯队专业HUD视觉图层。

    material_slots / align_mode='sentence_slot'：按锚点句与口播句强绑定素材序，
    保证「第 i 槽生成的图/视频」优先挂在对应口播句上。
    """
    if out_dir.exists(): shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    tier = _detect_video_tier(account_key=account_key, lane=lane, title=title, script=script)
    hud_fonts = _get_hud_fonts()
    print(f"🎨 [prepare_frames · 视觉HUD] 激活第 {tier} 梯队专业视效图层 (account={account_key}, lane={lane})")

    # 句级槽：强制素材路径按 slot_index 排序，禁止乱序
    if material_slots:
        images = _order_images_by_slots(images, material_slots)
        if not align_mode:
            align_mode = "sentence_slot"

    # 1. Parse timings if vtt_path is provided
    vtt_timings = parse_vtt_timings(vtt_path) if vtt_path else []
    if not vtt_timings and vtt_path:
        for _audio_ext in [".wav", ".mp3", ".m4a", ".aac"]:
            _candidate_audio = Path(vtt_path).with_suffix(_audio_ext)
            if _candidate_audio.exists() and _candidate_audio.stat().st_size > 1000:
                if generate_vtt_from_audio_transcription(_candidate_audio, script, vtt_path):
                    vtt_timings = parse_vtt_timings(vtt_path)
                    break

    if vtt_timings:
        sents = [item["text"] for item in vtt_timings]
        sents_durations = [item["duration"] for item in vtt_timings]
        sents_starts = [item["start"] for item in vtt_timings]
        sents_ends = [item["end"] for item in vtt_timings]
    else:
        if isinstance(script, list):
            raw_text = "，".join(str(s) for s in script)
        else:
            raw_text = script.get("content", "") if isinstance(script, dict) else str(script or "")
        sents = split_text_into_clean_sentences(raw_text)
        if not sents: sents = [clean_subtitle_text(raw_text)]
        sents_durations = [max(1.8, len(s) * 0.24) for s in sents]
        # Build cumulative start/end for non-VTT fallback
        sents_starts = []
        sents_ends = []
        t = 0.0
        for d in sents_durations:
            sents_starts.append(t)
            sents_ends.append(t + d)
            t += d

    # 🧠 文案内容智能识别与主动提取引擎：根据整篇台词与标题，主动提炼每句视觉焦点
    script_keywords_map = extract_script_keywords(sents, script_context=script, title=title)

    # 字幕样式参数
    if subtitle_style is None:
        # v10.19: 走 resolver，按封面类型/显式选择自动匹配预设
        subtitle_style = resolve_subtitle_style()
    sub_font_size = subtitle_style.get("font_size", 42)
    sub_font_color = subtitle_style.get("font_color", "white")
    sub_bg_color = subtitle_style.get("bg_color", "black")
    sub_bg_opacity = subtitle_style.get("bg_opacity", 130)
    sub_position_y = subtitle_style.get("position_y", 1344)
    try:
        sub_position_y = float(sub_position_y)
    except (TypeError, ValueError):
        sub_position_y = 1344.0
    # 防爆兜底：口播字幕必须位于安全区 y ∈ [240, 1440]
    # 动态计算最大/最小允许 Y，防止 1460 或历史旧数据 1780 导致 SafeAreaError 熔断停片
    _half_h = max(8.0, float(sub_font_size) * 1.0 / 2 + 4)
    max_safe_y = 1440.0 - _half_h
    min_safe_y = 240.0 + _half_h
    sub_position_y = int(max(min_safe_y, min(max_safe_y, sub_position_y)))
    sub_line_limit = subtitle_style.get("line_limit", 18)
    try:
        import ops_discipline
        ops_discipline.validate_center_text(
            540, float(sub_position_y), float(sub_font_size), 1, 720, "口播字幕"
        )
    except Exception as _sa:
        if _sa.__class__.__name__ == "SafeAreaError":
            raise
        pass

    # Parse color strings
    def _parse_color(c):
        if isinstance(c, (list, tuple)):
            return tuple(c)
        if isinstance(c, str):
            c = c.strip().lower()
            if c == "white": return (255, 255, 255, 255)
            if c == "black": return (0, 0, 0, 255)
            if c == "yellow": return (255, 255, 0, 255)
            if c == "green": return (34, 197, 94, 255)
            if c == "red": return (255, 60, 60, 255)
            if c == "blue": return (60, 120, 255, 255)
            if c == "orange": return (255, 165, 0, 255)
            if c.startswith("#"):
                h = c.lstrip("#")
                if len(h) == 6:
                    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)
                elif len(h) == 8:
                    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16))
        return (255, 255, 255, 255)

    font_color_rgba = _parse_color(sub_font_color)
    bg_color_rgba = _parse_color(sub_bg_color)
    bg_fill = bg_color_rgba[:3] + (sub_bg_opacity,)

    font_sub_reg = None
    font_sub_bold = None
    # 优先使用 macOS 原生苹方 (PingFang SC) 的真实字重系统（Medium 常规 + Semibold 中粗）
    # 彻底杜绝使用 stroke 算法描边加粗导致的汉字笔画粘连、间隙被堵死、发糊模糊失真！
    pf_candidates = [
        "/System/Library/AssetsV2/com_apple_MobileAsset_Font8/86ba2c91f017a3749571a82f2c6d890ac7ffb2fb.asset/AssetData/PingFang.ttc",
        "/System/Library/Fonts/PingFang.ttc",
    ]
    for pfp in pf_candidates:
        if Path(pfp).exists():
            try:
                font_sub_reg = ImageFont.truetype(pfp, sub_font_size, index=7)   # PingFang SC Medium
                font_sub_bold = ImageFont.truetype(pfp, sub_font_size, index=11) # PingFang SC Semibold (真粗体)
                font_wm = ImageFont.truetype(pfp, 48, index=7)
                break
            except Exception:
                pass
    if not font_sub_reg:
        for fp in ["/System/Library/Fonts/Hiragino Sans GB.ttc", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf", "/Library/Fonts/Arial Unicode.ttf"]:
            if Path(fp).exists():
                try:
                    font_sub_reg = ImageFont.truetype(fp, sub_font_size)
                    font_sub_bold = ImageFont.truetype(fp, sub_font_size)
                    font_wm = ImageFont.truetype(fp, 48)
                    break
                except Exception:
                    pass
    if not font_sub_reg:
        font_sub_reg = font_sub_bold = font_wm = ImageFont.load_default()
    font_sub = font_sub_reg

    logo = None
    if logo_path and Path(logo_path).exists():
        try:
            logo = Image.open(Path(logo_path)).convert("RGBA")
            logo = _clean_logo_background(logo)
            lw = 60
            logo = logo.resize((lw, int(lw * logo.height / logo.width)), Image.LANCZOS)
        except Exception as e:
            print(f"⚠️ [prepare_frames] 打开或处理 logo 失败: {e}")

    assets = []
    num_scenes = len(sents)
    # 硬规则：同一成片内绝不循环复用同一图片/视频（禁止 idx % len 轮转）
    unique_images = []
    _seen_img = set()
    for img_path in (images or []):
        p = Path(str(img_path or "")).expanduser()
        try:
            key = str(p.resolve(strict=False))
        except Exception:
            key = str(p)
        name_key = f"{p.name}:{p.stat().st_size}" if p.exists() else p.name
        if not key or key in _seen_img or name_key in _seen_img:
            continue
        _seen_img.add(key)
        _seen_img.add(name_key)
        unique_images.append(p)
    if not unique_images:
        print("⚠️ [prepare_frames] 无可用唯一素材，跳过画面生成")
        return assets

    n_mat = 0  # 提前初始化以便后续兜底
    print(f"[prepare_frames · v10.29.16] 开始去重 {len(images or [])} 张素材…")
    n_mat = len(unique_images)
    print(f"[prepare_frames · v10.29.16] 去重完成 唯一素材 {n_mat} 张")
    # 对齐 slots 与 unique_images：按路径重排 slot 元数据
    slots_for_map = None
    if material_slots:
        path_to_slot = {}
        for s in material_slots:
            if not isinstance(s, dict) or not s.get("path"):
                continue
            try:
                pk = str(Path(str(s["path"])).expanduser().resolve(strict=False))
            except Exception:
                pk = str(s["path"])
            path_to_slot[pk] = s
            path_to_slot[str(s["path"])] = s
        slots_for_map = []
        for p in unique_images:
            try:
                pk = str(p.resolve(strict=False))
            except Exception:
                pk = str(p)
            meta = path_to_slot.get(pk) or path_to_slot.get(str(p)) or {
                "path": str(p),
                "slot_index": len(slots_for_map),
                "media_index": len(slots_for_map) + 1,
            }
            slots_for_map.append(meta)

    scene_material, material_sentences, slot_meta_by_mi = _build_scene_material_map(
        sents, n_mat, material_slots=slots_for_map, align_mode=align_mode,
    )

    # 记录本片已用视觉素材，防止任何路径再次写入同一 source
    used_visual_sources = set()

    for idx in range(num_scenes):
        mi = scene_material[idx] if idx < len(scene_material) else (n_mat - 1)
        fpath = unique_images[mi]
        source_key = str(fpath.resolve(strict=False)) if fpath.exists() else str(fpath)
        slot_meta = slot_meta_by_mi.get(mi) or {}

        # 若该素材已作为独立视觉段用过，且当前句不是该素材分桶的首句 → 仅允许字幕叠层复用 origin
        # （视频正片段由 smart_mix 按 source 去重，保证画面只出一次）
        is_first_for_material = (material_sentences.get(mi, [idx])[0] == idx)
        if source_key in used_visual_sources and not is_first_for_material:
            # 字幕仍按句生成，origin/source 保持同一素材，assemble 去重后画面不重复
            pass
        elif source_key in used_visual_sources and is_first_for_material:
            # 理论不应发生
            print(f"⚠️ [prepare_frames] 跳过重复视觉素材: {fpath.name}")
            continue
        else:
            used_visual_sources.add(source_key)

        is_video = fpath.suffix.lower() in ['.mp4', '.mov', '.avi', '.mkv']

        ov = Image.new("RGBA", (1080, 1920), (0,0,0,0))
        od = ImageDraw.Draw(ov)

        sub = _display_subtitle_text(sents[idx])
        kws_for_scene = script_keywords_map.get(idx, [])
        if len(sub) > sub_line_limit:
            sub = sub[:sub_line_limit] + "\n" + sub[sub_line_limit:sub_line_limit*2]

        lines = sub.split("\n")
        line_tokens = [segment_and_identify_keywords(line, target_keywords=kws_for_scene) for line in lines]

        keyword_color_rgba = (255, 222, 50, 255)  # 亮金黄高亮色：视觉焦点鲜明、抓眼高级
        line_height = int(sub_font_size * 1.35)
        total_height = len(lines) * line_height

        line_widths = []
        for tokens in line_tokens:
            w_sum = 0
            for text, is_bold in tokens:
                f_cur = font_sub_bold if is_bold else font_sub_reg
                w_sum += od.textlength(text, font=f_cur)
            line_widths.append(w_sum)

        max_line_width = max(line_widths) if line_widths else 0

        # Draw rounded rectangle capsule background
        pad_x = 28
        pad_y = 14
        half_h = total_height / 2
        half_w = max_line_width / 2
        box = [
            540 - half_w - pad_x,
            sub_position_y - half_h - pad_y,
            540 + half_w + pad_x,
            sub_position_y + half_h + pad_y
        ]
        od.rounded_rectangle(box, radius=18, fill=bg_fill)

        # Draw each line centered
        y_current = sub_position_y - half_h
        for i, tokens in enumerate(line_tokens):
            w_line = line_widths[i]
            x_start = 540 - w_line / 2
            for text, is_bold in tokens:
                f_cur = font_sub_bold if is_bold else font_sub_reg
                w_tok = od.textlength(text, font=f_cur)
                if is_bold:
                    # 关键词：苹果 PingFang 原生中粗真字重（True Semibold）+ 亮金黄高光，无描边糊化，字形骨架分明锐利
                    od.text((x_start, y_current), text, font=f_cur, fill=keyword_color_rgba, anchor="la")
                else:
                    # 普通字：苹果 PingFang 原生 Medium 优雅中黑 + 高清纯白
                    od.text((x_start, y_current), text, font=f_cur, fill=font_color_rgba, anchor="la")
                x_start += w_tok
            y_current += line_height

        if logo: ov.paste(logo, (20, 160), logo)

        # 🚀 注入 3 梯队专业全生命周期顾问 HUD 视效图层（实勘测绘/规划算盘/合规排雷）
        try:
            _draw_tier_hud_overlay(ov, tier=tier, scene_idx=idx, num_scenes=num_scenes, title=title, fonts=hud_fonts)
        except Exception as _hud_err:
            print(f"⚠️ [prepare_frames] HUD 图层绘制异常: {_hud_err}")

        scene_dur = sents_durations[idx]
        asset_meta = {
            "slot_index": slot_meta.get("slot_index", mi),
            "media_index": slot_meta.get("media_index", mi + 1),
            "anchor": slot_meta.get("anchor", ""),
            "anchor_sentence": slot_meta.get("anchor_sentence", ""),
            "shot_type": slot_meta.get("shot_type", ""),
            "align": align_mode or "sequential",
            "sentence_index": idx,
        }

        if not is_video:
            try:
                img = Image.open(fpath).convert("RGB")
                w, h = img.size
                tr = 1080/1920
                if w/h > tr:
                    nw = int(h*tr); img = img.crop(((w-nw)//2, 0, (w+nw)//2, h))
                else:
                    nh = int(w/tr); img = img.crop((0, (h-nh)//2, w, (h+nh)//2))
                img = img.resize((1080, 1920), Image.LANCZOS)
            except Exception as e:
                print(f"⚠️ [prepare_frames] 图片读取失败，使用占位画面继续: {fpath} / {e}")
                img = Image.new("RGB", (1080, 1920), (20, 24, 32))
                pd = ImageDraw.Draw(img)
                pd.text((540, 860), "素材读取失败", font=font_wm, fill=(220, 220, 220), anchor="mm")
                pd.text((540, 940), fpath.name[:24], font=font_sub, fill=(180, 180, 180), anchor="mm")
            bg_out = out_dir / f"bg_{idx:03d}.jpg"
            img.save(str(bg_out), "JPEG", quality=93)
            ov_path = out_dir / f"overlay_{idx:03d}.png"
            ov.save(str(ov_path))
            assets.append({
                "type": "image", "path": ov_path, "origin": bg_out, "source": str(fpath),
                "duration": scene_dur, "sub_start": sents_starts[idx], "sub_end": sents_ends[idx],
                **asset_meta,
            })
        else:
            ov_path = out_dir / f"overlay_{idx:03d}.png"
            ov.save(str(ov_path))
            assets.append({
                "type": "video", "path": ov_path, "origin": fpath, "source": str(fpath),
                "duration": scene_dur, "sub_start": sents_starts[idx], "sub_end": sents_ends[idx],
                **asset_meta,
            })
    return assets

def generate_watermark_overlay(out_path, width=1080, height=1920, text=None, count=None, opacity=None, layout=None):
    """Generate a full-screen 45-degree tiled watermark overlay PNG.
    
    Uses gray text with low alpha so it's barely visible on both light and dark backgrounds.
    Multiple watermark instances are tiled across the frame for full coverage.
    """
    import math
    
    wm_txt = str(text or "").strip() or "芋灵辉农业信息"
    try:
        wm_count = max(1, min(60, int(count if count is not None else 12)))
    except Exception:
        wm_count = 12
    try:
        wm_alpha = max(8, min(120, int(opacity if opacity is not None else 58)))
    except Exception:
        wm_alpha = 58
    wm_layout = str(layout or "diagonal_grid").strip() or "diagonal_grid"
    font_path = "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"
    if not Path(font_path).exists():
        font_path = "/Library/Fonts/Arial Unicode.ttf"
    if not Path(font_path).exists():
        font_path = "/System/Library/Fonts/PingFang.ttc"
    if not Path(font_path).exists():
        font_path = "/System/Library/Fonts/Hiragino Sans GB.ttc"
    
    try:
        wm_font = ImageFont.truetype(font_path, 42)
    except Exception:
        wm_font = ImageFont.load_default()
    
    # Create a single rotated watermark text
    tmp = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    tmp_draw = ImageDraw.Draw(tmp)
    bbox = tmp_draw.textbbox((0, 0), wm_txt, font=wm_font)
    tw = bbox[2] - bbox[0] + 20
    th = bbox[3] - bbox[1] + 20
    
    # Draw text on a small transparent canvas
    wm_single = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    wd = ImageDraw.Draw(wm_single)
    # Use gray color with low alpha — visible on both light and dark backgrounds
    # Draw a subtle dark outline first for visibility on light backgrounds
    for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
        wd.text((10 + dx, 10 + dy), wm_txt, font=wm_font, fill=(0, 0, 0, int(wm_alpha * 0.5)))
    # Main text in mid-gray
    wd.text((10, 10), wm_txt, font=wm_font, fill=(128, 128, 128, wm_alpha))
    
    # Rotate 45 degrees
    rotated = wm_single.rotate(45, resample=Image.BICUBIC, expand=True)
    
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    rw, rh = rotated.size

    def paste_one(x_pos, y_pos):
        temp = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        px = int(max(-rw + 1, min(x_pos, width - 1)))
        py = int(max(-rh + 1, min(y_pos, height - 1)))
        temp.paste(rotated, (px, py))
        return Image.alpha_composite(overlay, temp)

    positions = []
    if wm_layout == "corners":
        rings = [
            [(0.12, 0.14), (0.76, 0.14), (0.12, 0.82), (0.76, 0.82), (0.44, 0.48)],
            [(0.28, 0.24), (0.60, 0.24), (0.28, 0.72), (0.60, 0.72), (0.44, 0.34), (0.44, 0.62)],
            [(0.12, 0.34), (0.76, 0.34), (0.12, 0.62), (0.76, 0.62), (0.28, 0.48), (0.60, 0.48)],
        ]
        for ring in rings:
            for x_ratio, y_ratio in ring:
                if len(positions) >= wm_count:
                    break
                positions.append((width * x_ratio - rw / 2, height * y_ratio - rh / 2))
            if len(positions) >= wm_count:
                break
        if len(positions) < wm_count:
            cols = 4
            rows = math.ceil((wm_count - len(positions)) / cols)
            for r in range(rows):
                for c in range(cols):
                    if len(positions) >= wm_count:
                        break
                    positions.append((
                        width * (0.18 + 0.64 * ((c + 0.5) / cols)) - rw / 2,
                        height * (0.30 + 0.38 * ((r + 0.5) / max(1, rows))) - rh / 2,
                    ))
    elif wm_layout == "center_sparse":
        cols = max(1, min(4, math.ceil(math.sqrt(wm_count))))
        rows = max(1, math.ceil(wm_count / cols))
        x0, x1 = width * 0.18, width * 0.72
        y0, y1 = height * 0.22, height * 0.68
        for r in range(rows):
            for c in range(cols):
                if len(positions) >= wm_count:
                    break
                x = x0 + (x1 - x0) * (c / max(1, cols - 1))
                y = y0 + (y1 - y0) * (r / max(1, rows - 1))
                positions.append((x, y))
    else:
        # diagonal_grid/full_grid: make count predictable, then spread across the whole frame.
        cols = max(1, math.ceil(math.sqrt(wm_count * width / height)))
        rows = max(1, math.ceil(wm_count / cols))
        if wm_layout == "full_grid":
            x_pad, y_pad = width * 0.06, height * 0.08
            stagger = 0
        else:
            x_pad, y_pad = width * 0.03, height * 0.06
            stagger = width / max(2, cols + 1) * 0.45
        for r in range(rows):
            for c in range(cols):
                if len(positions) >= wm_count:
                    break
                x = x_pad + (width - x_pad * 2) * ((c + 0.5) / cols) - rw / 2
                y = y_pad + (height - y_pad * 2) * ((r + 0.5) / rows) - rh / 2
                if stagger and r % 2:
                    x += stagger
                positions.append((x, y))

    for x_pos, y_pos in positions:
        overlay = paste_one(x_pos, y_pos)
    
    overlay.save(str(out_path))
    return out_path

def wrap_text_by_width(text, font, max_width):
    if not text:
        return ""
    # 避头尾法则：行首禁排标点（感叹号、问号、逗号、句号、顿号等严禁落在行首）
    NO_START_PUNCT = set("!?,.:;!！，。？、：；）》】”’…~—")

    # 把连续数字（年份/金额/编号）视为不可拆分的整体块，避免 "2027" 被断成 "202"/"7"。
    # 其余字符逐字成块，保持中文的自由折行。
    chunks = []
    for part in re.split(r"(\d+)", text):
        if not part:
            continue
        if part.isdigit():
            chunks.append(part)          # 整段数字 = 一个块
        else:
            chunks.extend(list(part))    # 中文/标点 = 逐字块

    def _measure(s):
        try:
            return font.getlength(s)
        except AttributeError:
            try:
                return font.getsize(s)[0]
            except Exception:
                return len(s) * font.size

    lines = []
    current_line = ""
    for chunk in chunks:
        # 如果当前块是行首禁排标点且当前行不为空，强制跟在当前行末尾
        if chunk in NO_START_PUNCT and current_line:
            current_line += chunk
            continue

        test_line = current_line + chunk
        if _measure(test_line) <= max_width:
            current_line = test_line
        else:
            if current_line:
                lines.append(current_line)
            current_line = chunk
    if current_line:
        lines.append(current_line)
    return "\n".join(lines)

def generate_top_header_overlay(c_title, c_sub, out_path, cover_number=None, config_override=None):
    config = load_cover_outro_config()
    if isinstance(config_override, dict) and config_override:
        config = {**config, **config_override}
    
    # Load colors from cover config
    cover_title_color = parse_color_rgba(config.get("playback_video_title_color") or config.get("cover_title_color"), (255, 255, 255, 255))
    cover_fixed_title_color = parse_color_rgba(config.get("playback_fixed_title_color") or config.get("cover_fixed_title_color"), (255, 255, 255, 255))
    cover_subtitle_color = parse_color_rgba(config.get("playback_subtitle_color") or config.get("cover_subtitle_color"), (34, 197, 94, 255))
    
    # Scale sizes for top header (default font_title: 38, font_sub: 26)
    # The cover defaults are title: 60, subtitle: 36. We scale dynamically.
    c_title_size = int(config.get("playback_video_title_size") or config.get("cover_title_size") or 60)
    c_fixed_title_size = int(config.get("playback_fixed_title_size") or config.get("cover_fixed_title_size") or 54)
    c_sub_size = int(config.get("playback_subtitle_size") or config.get("cover_subtitle_size") or 36)
    
    scale_fixed_title = c_fixed_title_size
    scale_title = c_title_size
    scale_sub = c_sub_size

    cover_fixed_title_bold = bool(config.get("playback_fixed_title_bold", config.get("cover_fixed_title_bold")))
    cover_title_bold = bool(config.get("playback_video_title_bold", config.get("cover_title_bold")))
    cover_subtitle_bold = bool(config.get("playback_subtitle_bold", config.get("cover_subtitle_bold")))

    img = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    
    # Use Arial Unicode first on Mac for full symbol glyph support (avoid box-cross glyph error for ✦)
    font_path = "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"
    if not Path(font_path).exists():
        font_path = "/Library/Fonts/Arial Unicode.ttf"
    if not Path(font_path).exists():
        font_path = "/System/Library/Fonts/PingFang.ttc"
    if not Path(font_path).exists():
        font_path = "/System/Library/Fonts/Hiragino Sans GB.ttc"
        
    try:
        font_fixed_title = ImageFont.truetype(font_path, scale_fixed_title)
        font_title = ImageFont.truetype(font_path, scale_title)
        font_sub = ImageFont.truetype(font_path, scale_sub)
    except Exception:
        font_fixed_title = font_title = font_sub = ImageFont.load_default()
        
    # 消除幽灵标题：从配置中读取用户指定的播放顶部固定标题；若字号<=0或内容为空或为AI二创车道则不绘制
    fixed_title = str(config.get("playback_fixed_title") or config.get("cover_fixed_title") or "").strip()
    if bool(config.get("is_ai") or str(config.get("path_lane") or "").lower() == "ai") and not config.get("playback_fixed_title"):
        fixed_title = ""
    if scale_fixed_title <= 0 or fixed_title in {"出租", "默认标题", "视频混剪", "主标题", "标题", "封面标题"} or fixed_title in GENERIC_PRESET_STRINGS or fixed_title == str(c_title or "").strip():
        fixed_title = ""

    if c_sub and (c_sub in GENERIC_PRESET_STRINGS or any(k in str(c_sub) for k in ("现场实勘", "随时交地", "随时交付", "随时交货", "出租", "默认标题", "视频混剪"))):
        c_sub = ""

    # v10.20: Y 坐标改从当前字幕预设读取；预设里没有再回退到全局旧字段（默认基准 300 / 400 / 485）
    _preset_style = resolve_subtitle_style(config)
    playback_title_y = int(_preset_style.get("playback_title_y", config.get("playback_title_y") or 300))
    playback_video_title_y = int(_preset_style.get("playback_video_title_y", config.get("playback_video_title_y") or 400))
    playback_subtitle_y = int(_preset_style.get("playback_subtitle_y", config.get("playback_subtitle_y") or 485))
    video_title = str(c_title or "").strip()

    # Wrap titles to keep within 70% width (margins >= 15% on each side)
    max_w = 720  # 安全区 x96-900 内可居中的最大行宽
    if fixed_title:
        fixed_title = wrap_text_by_width(fixed_title, font_fixed_title, max_w)
    if video_title:
        video_title = wrap_text_by_width(video_title, font_title, max_w)
    if c_sub:
        c_sub = wrap_text_by_width(c_sub, font_sub, max_w)

    def avoid_overlap_when_below(current_y, anchor_y, gap):
        if current_y >= anchor_y:
            return max(current_y, anchor_y + gap)
        return current_y

    # 防爆安全区动态夹紧：确保无论预设配置如何微调，顶部标题各图层上下边界绝对收拢在 1080x1920 竖屏安全区 y240-y1440 内
    try:
        import ops_discipline
        _y_safe_min = float(ops_discipline.SAFE_AREA.get("y_min", 240))
        _y_safe_max = float(ops_discipline.SAFE_AREA.get("y_max", 1440))
        if fixed_title:
            _lines_fixed = max(1, fixed_title.count("\n") + 1)
            _half_h_fixed = max(8.0, float(scale_fixed_title) * _lines_fixed / 2 + 4)
            playback_title_y = int(max(_y_safe_min + _half_h_fixed + 2, min(_y_safe_max - _half_h_fixed, playback_title_y)))
        if video_title:
            _lines_title = max(1, video_title.count("\n") + 1)
            _half_h_title = max(8.0, float(scale_title) * _lines_title / 2 + 4)
            playback_video_title_y = int(max(_y_safe_min + _half_h_title + 2, min(_y_safe_max - _half_h_title, playback_video_title_y)))
        if c_sub and c_sub_size > 0:
            _lines_sub = max(1, str(c_sub).count("\n") + 1)
            _half_h_sub = max(8.0, float(scale_sub) * _lines_sub / 2 + 4)
            playback_subtitle_y = int(max(_y_safe_min + _half_h_sub + 2, min(_y_safe_max - _half_h_sub, playback_subtitle_y)))
    except Exception:
        pass

    def _draw_pill_text(text, font, cx, cy, fill_color, stroke_w=0):
        if not text:
            return
        try:
            bbox = draw.textbbox((cx, cy), text, font=font, anchor="mm", align="center")
            pad_x = 16
            pad_y = 6
            # 绘制对齐前端预览的半透明圆角胶囊底色 (rgba: 0, 0, 0, 85 ~ 33% 黑色)
            draw.rounded_rectangle(
                [bbox[0] - pad_x, bbox[1] - pad_y, bbox[2] + pad_x, bbox[3] + pad_y],
                radius=8,
                fill=(0, 0, 0, 85)
            )
        except Exception:
            pass
        # 阴影与描边提升字面可读性
        draw.text((cx + 1, cy + 1), text, font=font, fill=(0, 0, 0, 160), anchor="mm", align="center",
                  stroke_width=stroke_w, stroke_fill=(0, 0, 0, 160))
        draw.text((cx, cy), text, font=font, fill=fill_color, anchor="mm", align="center",
                  stroke_width=stroke_w, stroke_fill=fill_color)

    if fixed_title:
        stroke_w_fixed = soft_bold_stroke(scale_fixed_title) if cover_fixed_title_bold else 0
        _draw_pill_text(fixed_title, font_fixed_title, 540, playback_title_y, cover_fixed_title_color, stroke_w_fixed)
        if video_title:
            playback_video_title_y = avoid_overlap_when_below(playback_video_title_y, playback_title_y, 50)
            try:
                import ops_discipline
                _half_h_title = max(8.0, float(scale_title) * max(1, video_title.count("\n") + 1) / 2 + 4)
                playback_video_title_y = int(min(float(ops_discipline.SAFE_AREA.get("y_max", 1440)) - _half_h_title, playback_video_title_y))
            except Exception:
                pass
            stroke_w_title = soft_bold_stroke(scale_title) if cover_title_bold else 0
            _draw_pill_text(video_title, font_title, 540, playback_video_title_y, cover_title_color, stroke_w_title)
            playback_subtitle_y = avoid_overlap_when_below(playback_subtitle_y, playback_video_title_y, 45)
            try:
                import ops_discipline
                if c_sub and c_sub_size > 0:
                    _half_h_sub = max(8.0, float(scale_sub) * max(1, str(c_sub).count("\n") + 1) / 2 + 4)
                    playback_subtitle_y = int(min(float(ops_discipline.SAFE_AREA.get("y_max", 1440)) - _half_h_sub, playback_subtitle_y))
            except Exception:
                pass
        else:
            playback_subtitle_y = avoid_overlap_when_below(playback_subtitle_y, playback_title_y, 55)
            try:
                import ops_discipline
                if c_sub and c_sub_size > 0:
                    _half_h_sub = max(8.0, float(scale_sub) * max(1, str(c_sub).count("\n") + 1) / 2 + 4)
                    playback_subtitle_y = int(min(float(ops_discipline.SAFE_AREA.get("y_max", 1440)) - _half_h_sub, playback_subtitle_y))
            except Exception:
                pass
    elif video_title:
        stroke_w_title = soft_bold_stroke(scale_title) if cover_title_bold else 0
        _draw_pill_text(video_title, font_title, 540, playback_video_title_y, cover_title_color, stroke_w_title)
        playback_subtitle_y = avoid_overlap_when_below(playback_subtitle_y, playback_video_title_y, 45)
        try:
            import ops_discipline
            if c_sub and c_sub_size > 0:
                _half_h_sub = max(8.0, float(scale_sub) * max(1, str(c_sub).count("\n") + 1) / 2 + 4)
                playback_subtitle_y = int(min(float(ops_discipline.SAFE_AREA.get("y_max", 1440)) - _half_h_sub, playback_subtitle_y))
        except Exception:
            pass

    if c_sub and c_sub_size > 0:
        stroke_w_sub = soft_bold_stroke(scale_sub) if cover_subtitle_bold else 0
        _draw_pill_text(c_sub, font_sub, 540, playback_subtitle_y, cover_subtitle_color, stroke_w_sub)
    try:
        import ops_discipline
        if fixed_title:
            ops_discipline.validate_center_text(540, playback_title_y, scale_fixed_title, max(1, fixed_title.count("\n") + 1), 720, "品牌标题")
        if video_title:
            ops_discipline.validate_center_text(540, playback_video_title_y, scale_title, max(1, video_title.count("\n") + 1), 720, "播放标题")
        if c_sub and c_sub_size > 0:
            ops_discipline.validate_center_text(540, playback_subtitle_y, scale_sub, max(1, str(c_sub).count("\n") + 1), 720, "播放副标题")
    except Exception as _sa:
        if _sa.__class__.__name__ == "SafeAreaError":
            raise
        pass
    img.save(out_path)


def infer_inline_cta(copywriting: str = "") -> str:
    """Reuse a specific CTA from the script; otherwise provide a concise lead CTA."""
    sentences = [s.strip() for s in re.split(r"[。！？!?\n]", str(copywriting or "")) if s.strip()]
    triggers = ("评论", "留言", "交流", "说说", "探讨", "地区", "需求")
    for sentence in reversed(sentences):
        if any(token in sentence for token in triggers):
            cleaned_s = sentence[:28].rstrip("，,；;：: ")
            try:
                from compliance_guard import sanitize_script_text
                cleaned_s, _ = sanitize_script_text(cleaned_s)
            except Exception:
                pass
            return cleaned_s[:28].rstrip("，,；;：: ")
    return "在评论区说说你的地区和需求"


def generate_inline_cta_overlay(text, out_path, width=1080, height=1920):
    """Transparent CTA card shown over the moving final shot instead of a standalone outro."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font_path = "/System/Library/Fonts/PingFang.ttc"
    if not Path(font_path).exists():
        font_path = "/System/Library/Fonts/Hiragino Sans GB.ttc"
    try:
        font = ImageFont.truetype(font_path, 44)
    except Exception:
        font = ImageFont.load_default()
    cta = str(text or "").strip()[:28] or "评论地区和需求，领取核对清单"
    left, top, right, bottom = 96, 1288, width - 96, 1400
    try:
        import ops_discipline
        ops_discipline.validate_rect(left, top, right, bottom, "片尾行动条")
    except Exception as _sa:
        if _sa.__class__.__name__ == "SafeAreaError":
            raise
        pass
    draw.rounded_rectangle((left, top, right, bottom), radius=28,
                           fill=(8, 20, 36, 220), outline=(34, 197, 94, 245), width=3)
    draw.text((width // 2, (top + bottom) // 2), cta, font=font,
              fill=(255, 255, 255, 255), anchor="mm", align="center",
              stroke_width=1, stroke_fill=(0, 0, 0, 180))
    img.save(out_path)

def generate_policy_top_header_overlay(category_tag, main_title, key_point, out_path,
                                       theme_main="#0d2b4e", theme_accent="#d4a24c",
                                       theme_highlight="#c62828", advanced=None):
    """
    v10.12 政策封面模式下，正片播放时的顶部三件套 overlay（透明 PNG，1080×1920）：
        - 胶囊标签 (categoryTag)   —— 金色圆角标签，居中，与封面顶部胶囊对应
        - 主标题   (mainTitle)     —— 白底金框卡片，居中，与封面主标题对应
        - 结论章印 (keyPoint)      —— 橙红倾斜印章，右侧，与封面结论章印对应
    三个元素堆叠在顶部安全区（≤ y=520），不遮挡正片主体与底部字幕。

    v10.20: 新增 advanced dict 接管字号/颜色/Y坐标微调。字段：
        tag_size / tag_color / tag_y / tag_bold
        main_title_size / main_title_color / main_title_y / main_title_bold
        key_point_size / key_point_color / key_point_y / key_point_bold
    """
    from PIL import Image, ImageDraw, ImageFont
    import re as _re_emoji
    # v10.28.1 豆腐块修复：PIL 缺彩色 emoji 字形（Arial Unicode 无 emoji → □），剥离装饰性 emoji，保留数字/中文语义
    EMOJI_RE = _re_emoji.compile(
        r"[\U0001F000-\U0001FAFF\U0001FB00-\U0001FBFF\U00002700-\U000027BF"
        r"\U00002600-\U000026FF\U00002B00-\U00002BFF\U0001F1E6-\U0001F1FF"
        r"\U0000FE0F\u200d\U00002190-\U000021FF\u23e9-\u23fa]+"
    )
    def _strip_emoji(s):
        if not s:
            return s
        return EMOJI_RE.sub("", str(s)).strip()
    adv = advanced or {}
    def _adv(k, dflt):
        v = adv.get(k)
        return v if v not in (None, "") else dflt
    W, H = 1080, 1920
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    font_path = "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"
    if not Path(font_path).exists():
        font_path = "/System/Library/Fonts/PingFang.ttc"
    if not Path(font_path).exists():
        font_path = "/System/Library/Fonts/Hiragino Sans GB.ttc"

    def _hex_to_rgb(h, default=(13, 43, 78)):
        try:
            h = str(h).lstrip("#")
            return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))
        except Exception:
            return default
    c_main = _hex_to_rgb(theme_main, (13, 43, 78))
    c_accent = _hex_to_rgb(theme_accent, (212, 162, 76))
    c_high = _hex_to_rgb(theme_highlight, (198, 40, 40))

    # ---------- 1) 顶部胶囊 categoryTag（y 紧贴顶部安全区 y=240 · 紧凑高度） ----------
    cap_bottom = 0
    if category_tag:
        category_tag = _strip_emoji(category_tag)
        _tag_size = int(_adv("tag_size", 38))
        _tag_color = _adv("tag_color", None)
        _tag_y = int(_adv("tag_y", 246))  # 紧贴 y_min=240 顶部安全区
        try:
            font_tag = ImageFont.truetype(font_path, _tag_size)
        except Exception:
            font_tag = ImageFont.load_default()
        tw = int(font_tag.getlength(category_tag)) if hasattr(font_tag, "getlength") else len(category_tag) * _tag_size
        pad_x, pad_y = 36, 10
        cap_w = min(tw + pad_x * 2, 804)
        cap_h = _tag_size + pad_y * 2
        cap_x = 96 + (804 - cap_w) // 2
        cap_y = max(242, _tag_y)
        cap_bottom = cap_y + cap_h
        # 阴影
        draw.rounded_rectangle((cap_x + 4, cap_y + 4, cap_x + cap_w + 4, cap_y + cap_h + 4),
                               radius=cap_h // 2, fill=(0, 0, 0, 90))
        # 胶囊
        draw.rounded_rectangle((cap_x, cap_y, cap_x + cap_w, cap_y + cap_h),
                               radius=cap_h // 2, fill=c_accent + (255,), outline=(255, 255, 255, 255), width=3)
        _tag_fill = _hex_to_rgb(_tag_color, (255, 255, 255)) + (255,) if _tag_color else (255, 255, 255, 255)
        draw.text((cap_x + cap_w // 2, cap_y + cap_h // 2), category_tag,
                  font=font_tag, fill=_tag_fill, anchor="mm")

    # ---------- 2) 主标题 mainTitle（彻底消除字数强制惩罚降级，大字饱满 58~64px + 紧凑堆叠） ----------
    card_bottom = 0
    if main_title:
        s = str(_strip_emoji(main_title)).strip()
        if len(s) > 11 and "\n" not in s:
            s = format_two_line_title(s, max_len=34)
        _adv_size = _adv("main_title_size", None)
        title_size = int(_adv_size) if _adv_size else 58

        # 动态防重叠呼吸间距计算：主标题紧凑跟随胶囊
        _cfg_main_y = _adv("main_title_y", None)
        min_tag_gap = 14  # 胶囊与主标题卡片紧凑安全距离
        if category_tag and cap_bottom > 0:
            if _cfg_main_y is not None:
                _main_title_y = max(int(_cfg_main_y), cap_bottom + min_tag_gap)
            else:
                _main_title_y = cap_bottom + min_tag_gap
        else:
            _main_title_y = int(_cfg_main_y) if _cfg_main_y is not None else 246
        _main_color = _adv("main_title_color", None)
        box_w = 804
        content_w = box_w - 44  # 保证 760px 饱满大字宽度

        def _try_split_two_lines(text, font, max_w):
            if "\n" in text:
                parts = [p.strip() for p in text.split("\n") if p.strip()]
                if len(parts) == 2:
                    w1 = font.getlength(parts[0]) if hasattr(font, "getlength") else len(parts[0]) * font.size
                    w2 = font.getlength(parts[1]) if hasattr(font, "getlength") else len(parts[1]) * font.size
                    if w1 <= max_w and w2 <= max_w:
                        return parts
            if "·" in text:
                parts = [p.strip() for p in text.split("·", 1) if p.strip()]
                if len(parts) == 2:
                    w1 = font.getlength(parts[0]) if hasattr(font, "getlength") else len(parts[0]) * font.size
                    w2 = font.getlength(parts[1]) if hasattr(font, "getlength") else len(parts[1]) * font.size
                    if w1 <= max_w and w2 <= max_w:
                        return parts
            return None

        try:
            font_title = ImageFont.truetype(font_path, title_size)
        except Exception:
            font_title = ImageFont.load_default()
        two_lines = _try_split_two_lines(s, font_title, content_w)
        if two_lines:
            lines = two_lines
        else:
            wrapped = wrap_text_by_width(s, font_title, content_w)
            lines = wrapped.split("\n")
            # 仅在实际行数大于2时平滑微降字号（底线44px，绝不强制缩成蚂蚁小字）
            while len(lines) > 2 and title_size > 44:
                title_size -= 2
                try:
                    font_title = ImageFont.truetype(font_path, title_size)
                except Exception:
                    break
                two_lines = _try_split_two_lines(s, font_title, content_w)
                if two_lines:
                    lines = two_lines
                    break
                wrapped = wrap_text_by_width(s, font_title, content_w)
                lines = wrapped.split("\n")
        line_h = title_size + 8
        box_h = line_h * len(lines) + 18
        bx = 96
        by = _main_title_y
        card_bottom = by + box_h
        # 阴影
        draw.rounded_rectangle((bx + 5, by + 6, bx + box_w + 5, by + box_h + 6),
                               radius=16, fill=(0, 0, 0, 110))
        # 白底金框
        draw.rounded_rectangle((bx, by, bx + box_w, by + box_h),
                               radius=16, fill=(255, 250, 235, 245),
                               outline=c_accent + (255,), width=4)
        # 逐行绘制，数字高亮
        cy = by + 9 + line_h // 2
        for line in lines:
            import re as _re
            parts = _re.split(r"(\d+(?:\.\d+)?[亩万元%]?|\d{4}[-年])", line)
            total_w = 0
            widths = []
            for p in parts:
                if not p:
                    widths.append(0)
                    continue
                w = int(font_title.getlength(p)) if hasattr(font_title, "getlength") else len(p) * title_size
                widths.append(w)
                total_w += w
            xc = bx + (box_w - total_w) // 2
            for p, w in zip(parts, widths):
                if not p:
                    continue
                col = c_high + (255,) if _re.search(r"\d", p) else (_hex_to_rgb(_main_color, c_main) + (255,) if _main_color else c_main + (255,))
                draw.text((xc, cy), p, font=font_title, fill=col, anchor="lm")
                xc += w
            cy += line_h

    # ---------- 3) 结论章印 keyPoint（紧贴主标题卡片，消除强制520下沉，紧凑排布） ----------
    if key_point:
        s = str(_strip_emoji(key_point)).strip()
        _kp_size = int(_adv("key_point_size", 32))
        _cfg_kp_y = _adv("key_point_y", None)
        min_card_gap = 12  # 主标题卡片底边与结论章印紧凑安全距离
        if main_title and card_bottom > 0:
            if _cfg_kp_y is not None:
                _kp_y = max(int(_cfg_kp_y), card_bottom + min_card_gap)
            else:
                _kp_y = card_bottom + min_card_gap  # 紧贴卡片，彻底消除 max(520) 强制下沉
        else:
            _kp_y = int(_cfg_kp_y) if _cfg_kp_y is not None else 480
        _kp_color = _adv("key_point_color", None)
        try:
            font_seal = ImageFont.truetype(font_path, _kp_size)
        except Exception:
            font_seal = ImageFont.load_default()
        # 章印卡片
        sw = int(font_seal.getlength(s)) if hasattr(font_seal, "getlength") else len(s) * _kp_size
        pad_x, pad_y = 22, 8
        seal_w = sw + pad_x * 2
        seal_h = _kp_size + pad_y * 2
        sx = min(900 - seal_w, W - seal_w - 60)
        sx = max(96, sx)
        sy = _kp_y
        # 创建独立层做旋转
        seal_layer = Image.new("RGBA", (seal_w + 40, seal_h + 40), (0, 0, 0, 0))
        sd = ImageDraw.Draw(seal_layer)
        # 阴影
        sd.rounded_rectangle((20 + 4, 20 + 4, 20 + seal_w + 4, 20 + seal_h + 4),
                             radius=8, fill=(0, 0, 0, 110))
        sd.rounded_rectangle((20, 20, 20 + seal_w, 20 + seal_h),
                             radius=8, fill=(_hex_to_rgb(_kp_color, c_high) + (255,)) if _kp_color else c_high + (255,),
                             outline=(255, 255, 255, 255), width=3)
        sd.text((20 + seal_w // 2, 20 + seal_h // 2), s, font=font_seal,
                fill=(255, 255, 255, 255), anchor="mm")
        try:
            _resample = Image.Resampling.BICUBIC  # Pillow 9.1+
        except AttributeError:
            _resample = getattr(Image, "BICUBIC", 3)
        rotated = seal_layer.rotate(-6, resample=_resample, expand=True)
        overlay.alpha_composite(rotated, (sx - 20, sy - 20))
        try:
            import ops_discipline
            ops_discipline.validate_rect(sx, sy, sx + seal_w, sy + seal_h, "政策结论章印")
        except Exception as _sa:
            if _sa.__class__.__name__ == "SafeAreaError":
                raise
            pass

    overlay.save(str(out_path))
    return out_path


def strip_preview_teaser(text: str) -> str:
    """剔除文案片尾预告句（如'下期教你排查大棚强拆红线'），防止下期预告词反向污染当期印章与分类推断"""
    if not text:
        return ""
    return re.sub(r"(?:下期|下集|下回|下一期)[^，。！？\n\r]*[，。！？\n\r]?", " ", text).strip()


def infer_policy_category_tag(title: str = "", copywriting: str = "", topic: str = "") -> str:
    """
    v10.9.3 根据标题/文案/话题关键词，自动生成政策封面顶部胶囊标签。
    优先级：合同对赌/实勘建档/退租清算/造价 > 政策 > 补贴 > 项目/资源 > 技术/教程 > 干货兜底。
    """
    copywriting_clean = strip_preview_teaser(copywriting)
    text = f"{title or ''} {copywriting_clean} {topic or ''}"
    if not text.strip():
        return "📢 最新政策 · 干货速览"

    # 归一化：去掉 # 标签符号方便匹配
    title_t = str(title or "").replace("#", " ").lower()
    t = text.replace("#", " ").lower()

    # (关键词组, 胶囊文案) —— 顺序即优先级
    RULES = [
        (["合同", "土地合同", "流转合同", "协议", "签约", "签字", "签字笔", "租金", "递增", "对赌", "涨幅", "调价", "违约", "免租", "地租"], "📜 土地流转 · 签约防坑"),
        (["客观档案", "实勘", "踏勘", "现场核验", "现场实勘", "建档", "验真"], "📋 土地实勘 · 规范建档"),
        (["退租", "残值", "残值清算", "清算", "延包", "无偿收回", "无偿", "到期收回", "合同争议", "合同纠纷"], "⚖️ 退租清算 · 法务政策"),
        (["平米造价", "每平米造价", "大棚造价", "造价细目", "施工预算"], "💰 设施造价 · 成本核算"),
        (["高标准农田", "农田建设"], "🌾 高标准农田 · 政策拆解"),
        (["土地流转", "流转", "转让", "承包"], "🗺 土地流转 · 政策速览"),
        (["补贴", "奖补", "补助", "奖励", "拨款"], "💰 惠农补贴 · 干货速览"),
        (["贷款", "融资", "授信", "担保"], "🏦 农业金融 · 政策解读"),
        (["保险", "承保", "理赔"], "🛡 农业保险 · 政策速览"),
        (["招商", "投资", "招引", "落地"], "📌 招商引资 · 项目速览"),
        (["合作社", "家庭农场", "种植大户", "新型经营主体"], "👥 新型主体 · 政策指南"),
        (["电商", "直播", "带货", "供应链", "销售"], "🛒 农业电商 · 运营干货"),
        (["种植", "栽培", "育苗", "选种"], "🌱 种植技术 · 实操教程"),
        (["养殖", "畜牧", "水产"], "🐄 养殖技术 · 实操教程"),
        (["病虫", "防治", "农药"], "🐛 病虫防治 · 技术要点"),
        (["政策", "新政", "文件", "通知", "印发", "发布", "出台"], "📢 最新政策 · 干货速览"),
        (["解读", "干货", "科普", "知识"], "💡 三农干货 · 一图看懂"),
        (["项目", "资源", "地块", "厂房", "冷库", "仓储"], "📌 项目资源 · 快速对接"),
    ]

    for haystack in (title_t, t):
        for keywords, tag in RULES:
            for kw in keywords:
                if kw.lower() in haystack:
                    return tag

    return "📢 三农速览 · 每日一条"


def infer_policy_key_point(title: str = "", copywriting: str = "", topic: str = "") -> str:
    """
    根据标题/文案/话题生成“判断 + 动作”式结论印章。

    章印不是观看时长钩子，也不是“看懂/值不值”空泛口号；必须让用户一眼知道
    什么条件不满足时应暂停签约、投入、租赁或申报。
    """
    copywriting_clean = strip_preview_teaser(copywriting)
    text = f"{title or ''} {copywriting_clean} {topic or ''}"
    if not text.strip():
        return "条件没核清·先别定"

    title_t = str(title or "").replace("#", " ").lower()
    t = text.replace("#", " ").lower()

    RULES = [
        # 0. 合同对赌与租金约定（高优先级：合同防陷阱、调价封顶）
        (["合同", "土地合同", "流转合同", "协议", "签约", "签字", "签字笔", "租金", "递增", "对赌", "涨幅", "调价", "违约", "免租", "地租"],
         "流转合同防陷阱·调价对赌先写死"),
        # 1. 客观档案与现场实勘
        (["客观档案", "实勘", "踏勘", "现场核验", "现场实勘", "建档", "验真", "跑现场", "交定金", "定金"], "实勘建立客观档案·现场核清再定"),
        # 2. 退租残值清算与延包争议
        (["退租", "残值", "残值清算", "清算", "延包", "无偿收回", "无偿", "到期收回", "大棚归谁"], "退租清算早约定·防设施被无偿收"),
        # 3. 造价与预算
        (["平米造价", "每平米造价", "大棚造价", "造价细目", "预算超标", "施工队", "钢架壁厚"], "大棚造价核细目·防施工超支打工"),
        # 4. 审批与合规用地
        (["审批", "违建", "土地性质", "非农化", "非粮化", "强拆", "设施农用地", "红线"], "设施农用地·审批不全切忌动工"),
        # 5. 合同争议与权属边界
        (["合同争议", "合同纠纷", "协议漏项", "流转协议漏项", "流转协议", "设施权属"], "流转协议不漏项·设施权属先写清"),
        # 6. 老旧大棚改造
        (["改造", "老旧大棚", "盘活", "二手大棚", "接手这类大棚", "接手大棚", "二手温室"], "接手大棚项目·排查隐形风险"),
        # 7. 真正的大棚租赁
        (["大棚出租", "大棚租赁", "租大棚", "温室出租", "大棚设施", "大棚", "棚体", "温室"], "水电路不清·先别租"),
        # 8. 土地流转通则
        (["土地流转", "租地", "流转", "转让", "承包", "地类", "包地", "权属", "地权", "归属"], "权属不清·先别签"),
        # 9. 供需撮合
        (["农业供需", "供需撮合", "采购", "供应"], "条件不清·先别对接"),
        # 10. 高标准农田
        (["高标准农田", "农田建设"], "当地口径没核准·别申报"),
        # 11. 惠农补贴
        (["补贴", "奖补", "补助", "奖励", "拨款"], "适用条件没核准·别申报"),
        # 12. 贷款与金融
        (["贷款", "融资", "授信", "担保"], "还款来源不清·先别贷"),
        # 13. 农业保险
        (["保险", "承保", "理赔"], "保障范围不清·先别买"),
        # 14. 招商投资
        (["招商", "投资", "招引", "落地", "农业项目", "项目"], "三项没核清·先别投"),
        # 15. 合作社与大户
        (["合作社", "家庭农场", "种植大户", "新型经营主体"], "申报条件以当地为准"),
        # 16. 电商直播
        (["电商", "直播", "带货", "供应链", "销售"], "销路没验证·先别扩量"),
        # 17. 种植实操
        (["种植", "栽培", "育苗", "选种"], "投入销路没算清·别跟风"),
        # 18. 养殖实操
        (["养殖", "畜牧", "水产"], "成本销路没算清·别扩养"),
        # 19. 病虫害防治
        (["病虫", "防治", "农药"], "先确诊·再对症防治"),
        # 20. 政策通知文件
        (["政策", "新政", "文件", "通知", "印发", "发布", "出台"], "以当地正式通知为准"),
        # 21. 厂房仓储
        (["厂房", "冷库", "仓储", "资源", "地块"], "现场条件不清·先别定"),
    ]

    # 标题代表本条视频的主语义，先按标题命中；正文里的辅词不应反客为主
    for haystack in (title_t, t):
        for keywords, kp in RULES:
            for kw in keywords:
                if kw.lower() in haystack:
                    return kp

    return "条件没核清·先别定"


_VAGUE_KEY_POINT_RE = re.compile(
    r"(分钟|秒看懂|看完|值不值|能不能|一图看懂|重点|干货|少走.*弯路|教你)"
)


def normalize_policy_key_point(key_point: str = "", title: str = "",
                               copywriting: str = "", topic: str = "") -> str:
    """校验并收敛章印：拒绝空泛钩子、长句和夸张承诺，回退到内容结论。"""
    value = re.sub(r"\s+", "", str(key_point or "").strip())
    value = value.strip("，。！？；：,.!?;:")
    unsafe = ("保证", "包过", "稳赚", "一定能", "绝对", "百分百")
    if (
        not value
        or len(value) > 16
        or _VAGUE_KEY_POINT_RE.search(value)
        or any(word in value for word in unsafe)
    ):
        value = infer_policy_key_point(title, copywriting, topic)
    return value[:16]


_READTIME_RE = re.compile(r"(\d+)\s*(分钟|分|秒)")


def _floor_read_time_phrase(total_sec: float) -> str:
    """
    v10.19.x 根据视频实际时长向下取整估计一个"读时"短语：
      - < 60s：向下取 10 秒的整数倍，如 36 -> "30 秒"、45 -> "40 秒"、59 -> "50 秒"
      - >= 60s：向下取整数分钟，如 90 -> "1 分钟"、185 -> "3 分钟"
    保底最小 "10 秒"。
    """
    try:
        d = float(total_sec or 0)
    except Exception:
        d = 0.0
    if d < 60:
        sec = int(max(10, (int(d) // 10) * 10))
        return f"{sec} 秒"
    minutes = int(d // 60)
    return f"{max(1, minutes)} 分钟"


def apply_dynamic_read_time(key_point: str, total_video_sec: float) -> str:
    """
    v10.19.x 把 keyPoint 里出现的 "N 分钟 / N 秒" 替换成基于视频实际时长的向下取整估计。
    - 若 keyPoint 不含时间片段，原样返回。
    - 只替换第一次出现的时间片段，避免"3 年弯路"这类被误伤（正则本身也只匹配分钟/秒）。
    """
    kp = (key_point or "").strip()
    if not kp:
        return kp
    if not _READTIME_RE.search(kp):
        return kp
    phrase = _floor_read_time_phrase(total_video_sec)
    return _READTIME_RE.sub(phrase, kp, count=1)


def clean_cover_text(s: str) -> str:
    if not s:
        return ""
    return re.sub(r"[#＃]", " ", str(s)).strip()


def format_two_line_title(title: str, max_len: int = 34) -> str:
    """清理并格式化主标题，长标题在最接近中点的语义分隔处加·方便两行均衡断句"""
    t = re.sub(r"[【】\[\]（）()!！?？#＃]+", " ", str(title or "")).strip()
    t = re.sub(r"\s+", " ", t)
    if not t:
        return ""
    t = t[:max_len]
    if len(t) <= 12:
        return t
    # 如果已有 · 且两侧都 <= 19 字，直接保留
    if "·" in t:
        p0, p1 = t.split("·", 1)
        if 4 <= len(p0.strip()) <= 19 and 4 <= len(p1.strip()) <= 19:
            return f"{p0.strip()}·{p1.strip()}"
        # 否则还原为普通逗号重新寻找最佳平衡切分点
        t = f"{p0.strip()}，{p1.strip()}"[:max_len]

    mid = len(t) / 2.0
    best_pair = None
    best_dist = 999.0
    for m in re.finditer(r"[：:｜| ，,、/\-]", t):
        idx = m.start()
        left = t[:idx].strip()
        right = t[idx+1:].strip()
        if 4 <= len(left) <= 20 and 4 <= len(right) <= 20:
            dist = abs(len(left) - mid)
            if dist < best_dist:
                best_dist = dist
                best_pair = (left, right)
    if best_pair:
        return f"{best_pair[0]}·{best_pair[1]}"[:max_len]

    # 退化：任意分隔符满足左 >= 4
    for sep in ["：", ":", "｜", "|", " ", "，", ",", "、", "/", "-"]:
        if sep in t:
            parts = t.split(sep, 1)
            if 4 <= len(parts[0].strip()) <= 20:
                return f"{parts[0].strip()}·{parts[1].strip()}"[:max_len]
    mid_i = len(t) // 2
    return f"{t[:mid_i]}·{t[mid_i:]}"[:max_len]


def extract_copy_bullets(copywriting: str, title: str = "") -> tuple[str, str, str]:
    """从口播文案中提取 3 条核心要点，若不足则根据标题/语境智能提炼"""
    raw_sentences = [
        s.strip() for s in re.split(r"[。！？!?\n；;]+", str(copywriting or ""))
        if len(s.strip()) >= 6
    ]
    filter_words = ("关注", "大家好", "点赞", "收藏", "私信", "评论区", "点击", "记得")
    valid_sentences = [
        s for s in raw_sentences
        if not any(fw in s for fw in filter_words)
    ]

    def _format_bullet(idx: str, prefix_hint: str, s: str) -> str:
        s_clean = re.sub(r"^[①②③1234567890、.·\s]+", "", s).strip()
        content = s_clean[:26]
        return f"{idx} {prefix_hint}{content}"

    b1 = _format_bullet("①", "申报主体：", valid_sentences[0]) if len(valid_sentences) > 0 else "① 申报主体：家庭农场 · 农民合作社 · 种养大户"
    b2 = _format_bullet("②", "扶持标准：", valid_sentences[1]) if len(valid_sentences) > 1 else "② 扶持标准：依属地最新正式文件核准执行"
    b3 = _format_bullet("③", "办理方式：", valid_sentences[2]) if len(valid_sentences) > 2 else "③ 办理方式：向乡镇农业综合服务中心咨询备案"
    return b1, b2, b3


GENERIC_PRESET_STRINGS = {
    "出租", "默认标题", "视频混剪", "主标题", "标题", "封面标题",
    "—— 农业创业避坑 ——", "账没算透 · 别掏老本",
    "✦ 农业投资 · 血泪避坑 ✦", "账没算透 · 先别掏钱",
    "—— 农技实操指南 ——", "看清叶背 · 莫乱配药",
    "—— 市场行情快报 ——", "走货迟缓 · 切忌盲目",
    "—— 2026 最新政策解读 ——", "拿到真金白银",
    "✦ 精品招商 · 现场直拍 ✦", "青白江25亩土地出租",
    "多地大蒜收购价大跳水！压货老板亏惨了",
    "大棚连阴天防灰霉·记住这3招稳保丰产",
    "手里有50万想回农村包地？先算清这3笔暗账",
    "2026 高标准农田补贴新政·每亩最高奖 1200",
    "现场实勘随时交付", "现场实勘·随时交地",
}


def infer_dynamic_cover_config(
    cover_type: str,
    title: str = "",
    copywriting: str = "",
    topic: str = "",
    cover_number: str = "",
    base_config: dict = None,
    total_video_sec: float = 0.0,
) -> dict:
    """
    🎯 统一多主题封面动态推断引擎：
    除品牌角标 cover_badge/badge 保持固定品牌标识外，其余文字（大标题/钩子/副标题/要点/胶囊/章印）
    全部根据视频标题(title)、文案(copywriting)、话题(topic)进行内容驱动的动态渲染。
    """
    cfg = dict(base_config or {})
    if total_video_sec > 0:
        cfg["total_video_sec"] = total_video_sec
    _invalid_titles = {"出租", "默认标题", "视频混剪", "主标题", "标题", "封面标题"}
    if not title or str(title).strip() in _invalid_titles:
        for cand_k in ("cover_title", "title", "video_title", "policy_main_title", "technique_main_title", "market_main_title", "experience_main_title", "poster_main_title"):
            cand_v = str(cfg.get(cand_k) or "").strip()
            if cand_v and cand_v not in _invalid_titles and cand_v not in GENERIC_PRESET_STRINGS:
                title = cand_v
                break
        if str(title).strip() in _invalid_titles:
            title = ""
    if not copywriting:
        copywriting = cfg.get("copywriting") or cfg.get("row_copywriting") or ""
    if not topic:
        topic = cfg.get("topic") or cfg.get("row_topic") or ""
    if not cover_number:
        cover_number = cfg.get("cover_number") or cfg.get("cover_number_text") or cfg.get("number") or ""

    lane = str(cfg.get("path_lane") or "").lower()
    is_ai = bool(cfg.get("is_ai") or (lane == "ai"))
    c_type = str(cover_type or ("auto" if is_ai else "poster")).strip().lower()
    if is_ai and c_type not in ("auto", "policy", "technique", "market", "experience", "none"):
        c_type = "auto"
    elif not is_ai and c_type not in ("auto", "poster", "policy", "technique", "market", "experience", "none"):
        c_type = "poster"

    if c_type == "auto":
        if not is_ai:
            c_type = "poster"
        else:
            try:
                import api_daily_ops
                c_type = api_daily_ops._auto_match_cover_type(title, copywriting, allow_poster=False)
            except Exception:
                c_type = "policy"

    cfg["cover_type"] = c_type
    if title:
        cfg["title"] = title
        cfg["cover_title"] = title
        cfg["video_title"] = title
    if copywriting:
        cfg["copywriting"] = copywriting
        cfg["row_copywriting"] = copywriting
    if topic:
        cfg["topic"] = topic
        cfg["row_topic"] = topic
    title_c = clean_cover_text(title)
    copy_c = clean_cover_text(strip_preview_teaser(copywriting))
    topic_c = clean_cover_text(topic)
    title_clean = title_c.lower()
    full_text = f"{title_c} {copy_c} {topic_c}".lower()

    # 1. 品牌角标永远固定（辉哥品牌基石，绝不可覆盖篡改）
    fixed_badge = cfg.get("cover_badge") or cfg.get("badge") or "芋灵辉农业信息"
    cfg["cover_badge"] = fixed_badge
    cfg["badge"] = fixed_badge

    now = datetime.now()
    today_ym = now.strftime("%Y%m")
    today_md = now.strftime("%m%d")

    # 2. 编号解析（优先行级编号）
    num_val = str(cover_number or cfg.get("cover_number_text") or cfg.get("number") or "").strip()
    if num_val and not num_val.startswith("编号："):
        num_val = f"编号：{num_val}"
    if not num_val:
        num_val = f"编号：YLH{now.strftime('%Y%m%d')}01"
    cfg["cover_number_text"] = num_val
    cfg["number"] = num_val

    # 3. 按主题动态提取文案
    if c_type == "poster":
        existing_fixed = str(cfg.get("cover_fixed_title") or "").strip()
        clean_short = re.sub(r"[【】\[\]（）()!！?？#＃]+", " ", title_c).strip()
        clean_short = re.sub(r"\s+", "", clean_short)
        fallback_default = clean_short[:14] if clean_short else "优质农业资源流转"

        if existing_fixed and existing_fixed not in ["出租", "默认标题", "视频混剪"]:
            fixed_title = existing_fixed
        else:
            scale_m = re.search(r"(\d+多?亩|\d+多?平米?|百亩|千亩)", title_c or copy_c)
            res_m = re.search(r"(土地|耕地|水田|果园|苗圃|鱼塘|大棚|厂房|冷库|林地|荒山|基地|农庄|农场)", title_c or copy_c)
            act_m = re.search(r"(出租|转让|招租|流转|转包|承包|转租|招商)", title_c or copy_c)

            if scale_m and (res_m or act_m):
                scale = scale_m.group(1)
                res = res_m.group(1) if res_m else "土地"
                act = act_m.group(1) if act_m else "出租"
                fixed_title = f"{scale}{res}{act}"
            else:
                fixed_title = fallback_default

        if fixed_title in ["出租", "默认标题", "视频混剪"]:
            fixed_title = fallback_default

        # 视频标题 / 钩子
        selling_points = []
        sp_patterns = [
            (r"(手续齐全|合规流转|权属清晰|有证)", "手续齐全"),
            (r"(水源充[沛足]|紧邻河流|有井|通水)", "水源充足"),
            (r"(交通便利|路好|通大车|靠公路|通水泥路)", "交通便利"),
            (r"(水电齐全|通水通电|通动力电)", "通水通电"),
            (r"(带大棚|有温室|设施完备)", "带大棚设施"),
            (r"(地平|土质肥沃|一级肥地|黑土)", "土质肥沃"),
            (r"(随时看地|现场看地|随时交付)", "随时看地"),
        ]
        for pat, tag in sp_patterns:
            if re.search(pat, full_text):
                selling_points.append(tag)
        if len(selling_points) >= 2:
            video_title = f"{selling_points[0]} · {selling_points[1]}"
        elif len(selling_points) == 1:
            video_title = f"{selling_points[0]} · 随时看地"
        else:
            video_title = "真实地源 · 手续齐全"

        # 地点 / 副标题提取
        found_dist = None
        for d in ("青白江", "双流", "郫都", "新都", "金堂", "简阳", "仁寿", "广汉", "蒲江", "大邑", "崇州", "彭州", "都江堰", "邛崃", "温江", "龙泉驿"):
            if d.lower() in full_text:
                found_dist = d
                break
        found_city = None
        for c in ("成都", "德阳", "绵阳", "眉山", "乐山", "宜宾", "南充", "自贡", "达州", "内江", "遂宁", "雅安", "泸州", "巴中", "资阳"):
            if c.lower() in full_text:
                found_city = c
                break
        if found_city and found_dist and found_city != found_dist:
            sub_loc = f"{found_city} · {found_dist}"
        elif found_dist:
            sub_loc = f"成都 · {found_dist}" if found_dist in ("青白江", "双流", "郫都", "新都", "金堂", "简阳", "蒲江", "大邑", "崇州", "彭州", "都江堰", "邛崃", "温江", "龙泉驿") else f"{found_dist} · 优质地源"
        elif found_city:
            sub_loc = f"{found_city} · 优质地源"
        else:
            m_gen = re.search(r"([\u4e00-\u9fa5]{2,4}[市县区])", full_text)
            if m_gen:
                sub_loc = f"{m_gen.group(1)} · 优质地源"
            else:
                sub_loc = ""

        cfg["cover_fixed_title"] = fixed_title
        cfg["fixed_title"] = fixed_title
        cfg["cover_title"] = video_title
        cfg["video_title"] = video_title
        cfg["cover_subtitle"] = sub_loc
        cfg["subtitle"] = sub_loc

    elif c_type == "policy":
        raw_cat = str(cfg.get("policy_category_tag") or "").strip()
        if raw_cat and raw_cat not in ("📢 最新政策 · 干货速览", "📢 三农速览 · 每日一条"):
            cat_tag = raw_cat
        else:
            cat_tag = infer_policy_category_tag(title_c, copy_c, topic_c)

        raw_p_title = title_c or str(cfg.get("policy_main_title") or "").strip()
        if raw_p_title in _invalid_titles or raw_p_title in GENERIC_PRESET_STRINGS:
            raw_p_title = ""
        main_t = format_two_line_title(raw_p_title) if raw_p_title else "三农政策红利与申报指南·行家权威拆解"

        raw_kp = str(cfg.get("policy_key_point") or "").strip()
        if raw_kp and raw_kp not in ("条件没核清·先别定", "印章内容", "结论印章"):
            kp = raw_kp
        else:
            kp = normalize_policy_key_point("", title_c, copy_c, topic_c)
        if total_video_sec > 0:
            kp = apply_dynamic_read_time(kp, total_video_sec)
        b1, b2, b3 = extract_copy_bullets(copy_c, title_c)

        src_text = "来源：芋灵辉三农政策研究中心"
        if "农业农村部" in full_text:
            src_text = "来源：农业农村部 · 政策文件"
        elif "财政部" in full_text:
            src_text = "来源：财政部/农业农村部"
        elif "发改委" in full_text:
            src_text = "来源：国家发展改革委"
        elif "自然资源" in full_text:
            src_text = "来源：自然资源部 · 土地新规"

        cfg["policy_category_tag"] = cat_tag
        cfg["policy_main_title"] = main_t
        cfg["policy_key_point"] = kp
        cfg["policy_bullet1"] = b1
        cfg["policy_bullet2"] = b2
        cfg["policy_bullet3"] = b3
        cfg["policy_source_text"] = src_text
        cfg["policy_issue_no"] = f"政策第 {today_ym} 期"

    elif c_type == "technique":
        raw_t_title = title_c or str(cfg.get("technique_main_title") or "").strip()
        if raw_t_title in _invalid_titles or raw_t_title in GENERIC_PRESET_STRINGS:
            raw_t_title = ""
        main_t = format_two_line_title(raw_t_title) if raw_t_title else "高产种植管护技术指南·田间精细实操"

        raw_cat = str(cfg.get("technique_category_tag") or "").strip()
        if raw_cat and raw_cat not in ("🌱 农技实操 · 田间必读", "🌱 种植技术 · 实操教程"):
            cat_tag = raw_cat
        else:
            TECH_TAG_RULES = [
                (["病虫害", "灰霉病", "霜霉病", "白粉病", "炭疽病", "根腐病", "红蜘蛛", "蓟马", "死棵", "杀菌", "杀虫", "除草剂", "农药", "配药", "防病", "治病", "真菌", "细菌", "病毒病"],
                 "🧪 病虫害防控 · 田间必读"),
                (["冲施肥", "薄肥勤施", "烧根", "施肥", "水肥", "底肥", "追肥", "叶面肥", "水肥一体化", "复合肥", "有机肥", "氮磷钾", "控旺", "冲肥"],
                 "💧 科学水肥 · 高产管护"),
                (["大棚控温", "大棚控湿", "大棚通风", "温室大棚管护", "育苗棚管护", "地膜覆盖", "棚温管理"],
                 "🏡 设施大棚 · 精准管护"),
                (["保花保果", "果树修剪", "抹芽", "疏花疏果", "坐果率", "环剥", "高接换种"],
                 "✂️ 保花保果 · 田间实操"),
            ]
            cat_tag = "🌱 农技实操 · 田间必读"
            for scope in (title_clean, full_text):
                found = False
                for words, tag in TECH_TAG_RULES:
                    if any(w in scope for w in words):
                        cat_tag = tag
                        found = True
                        break
                if found:
                    break

        raw_kp = str(cfg.get("technique_key_point") or "").strip()
        if raw_kp and raw_kp not in ("看清长势对症·精准田间管护", "看清长势对症·精准水肥管护", "结论印章"):
            kp = raw_kp
        else:
            TECH_KP_RULES = [
                (["叶背", "打药", "农药配比", "配药", "病虫害"], "看清叶背·对症配药"),
                (["烧根", "冲施肥", "薄肥勤施", "施肥", "追肥", "底肥", "脱肥", "水肥一体化"], "薄肥勤施·切忌烧根"),
                (["湿度", "通风", "灰霉病", "霜霉病", "闷棚"], "通风控湿·防大于治"),
                (["烂根", "积水", "浇水过多", "干旱死苗"], "见干见湿·切忌积水"),
                (["冻害", "低温", "防冻", "倒春寒"], "控温防冻·保花保果"),
            ]
            kp = "看清长势对症·精准田间管护"
            for scope in (title_clean, full_text):
                found = False
                for words, val in TECH_KP_RULES:
                    if any(w in scope for w in words):
                        kp = val
                        found = True
                        break
                if found:
                    break

        cfg["technique_category_tag"] = cat_tag
        cfg["technique_main_title"] = main_t
        cfg["technique_key_point"] = kp
        cfg["technique_source_text"] = "来源：芋灵辉农技实战中心"
        cfg["technique_issue_no"] = f"农技第 {today_md} 期"

    elif c_type == "market":
        raw_m_title = title_c or str(cfg.get("market_main_title") or "").strip()
        if raw_m_title in _invalid_titles or raw_m_title in GENERIC_PRESET_STRINGS:
            raw_m_title = ""
        main_t = format_two_line_title(raw_m_title) if raw_m_title else "全国农产品产销动态·一手供求行情"

        raw_cat = str(cfg.get("market_category_tag") or "").strip()
        if raw_cat and raw_cat not in ("📊 产地行情 · 供求预警", "📊 行情监测 · 供求动态"):
            cat_tag = raw_cat
        else:
            MARKET_TAG_RULES = [
                (["暴跌", "跳水", "降价", "下滑", "烂市", "跌势", "掉价", "亏损"], "📉 价格走势 · 跌势预警"),
                (["行情飙升", "收购价上扬", "缺货涨价", "抢购", "价格上涨", "大涨"], "📈 行情异动 · 供求监测"),
                (["产地直击", "产地走货", "产地收购", "代办收货", "批发市场"], "📊 产地直击 · 收购行情"),
            ]
            cat_tag = "📊 产地行情 · 供求预警"
            for scope in (title_clean, full_text):
                found = False
                for words, tag in MARKET_TAG_RULES:
                    if any(w in scope for w in words):
                        cat_tag = tag
                        found = True
                        break
                if found:
                    break

        raw_kp = str(cfg.get("market_key_point") or "").strip()
        if raw_kp and raw_kp not in ("紧盯一手产销·防止盲目跟风", "结论印章"):
            kp = raw_kp
        else:
            MARKET_KP_RULES = [
                (["压货", "囤货", "冷库库容", "存库"], "走货迟缓·切忌盲目囤货"),
                (["产地收购", "抢货", "代办", "一手货源"], "紧盯一手产地·防止踩空"),
                (["掉价", "亏损", "赔本", "保本"], "快进快出·保本为先"),
                (["扩种", "盲目跟风", "扎堆扩种"], "切忌盲目跟风·理性出货"),
            ]
            kp = "紧盯一手产销·防止盲目跟风"
            for scope in (title_clean, full_text):
                found = False
                for words, val in MARKET_KP_RULES:
                    if any(w in scope for w in words):
                        kp = val
                        found = True
                        break
                if found:
                    break

        cfg["market_category_tag"] = cat_tag
        cfg["market_main_title"] = main_t
        cfg["market_key_point"] = kp
        cfg["market_source_text"] = "来源：全国重点批发市场价格监测网"
        cfg["market_issue_no"] = f"行情第 {today_md} 期"

    elif c_type == "experience":
        raw_e_title = title_c or str(cfg.get("experience_main_title") or "").strip()
        if raw_e_title in _invalid_titles or raw_e_title in GENERIC_PRESET_STRINGS:
            raw_e_title = ""
        main_t = format_two_line_title(raw_e_title) if raw_e_title else "农业创业投资避坑指南·算清核心底账"

        raw_cat = str(cfg.get("experience_category_tag") or "").strip()
        if raw_cat and raw_cat not in ("⚠️ 农业投资 · 血泪避坑", "⚠️ 避坑指南 · 经验警示"):
            cat_tag = raw_cat
        else:
            EXPERIENCE_TAG_RULES = [
                (["合同", "土地合同", "流转合同", "协议", "签约", "签字", "签字笔", "租金", "递增", "对赌", "涨幅", "调价", "违约", "免租", "地租"],
                 "📜 合同流转 · 签约防坑"),
                (["实勘", "踏勘", "客观档案", "建档", "现场核验", "现场核实", "验真", "尽调", "现场实勘", "交定金", "定金", "跑现场"],
                 "📋 土地实勘 · 尽调排雷"),
                (["退租", "残值", "残值清算", "清算", "无偿收回", "无偿", "延包", "到期收回", "大棚归谁", "调价"],
                 "⚖️ 退租清算 · 合同排雷"),
                (["造价", "平米造价", "每平米造价", "大棚造价", "预算超标", "施工队", "钢架壁厚", "造价细目"],
                 "💰 设施造价 · 成本核算"),
                (["改造", "老旧大棚", "盘活", "二手大棚", "接手大棚", "二手温室"],
                 "🏚️ 老旧设施 · 盘活排雷"),
                (["违建", "非农化", "非粮化", "强拆", "审批", "设施农用地", "红线"],
                 "🚫 合规用地 · 红线排雷"),
                (["合同", "权属", "协议", "违约", "条款", "地权", "纠纷"],
                 "📜 合同权属 · 风险警示"),
                (["水电", "水源", "变压器", "通水", "通电", "水电路", "打井"],
                 "🔌 基础设施 · 实勘核准"),
                (["算账", "底账", "算清", "算笔账", "两笔账", "三笔账", "暗账", "成本", "掏钱", "回本"],
                 "💡 投资底账 · 成本测算"),
                (["销路", "滞销", "渠道", "跟风", "脆李", "李子", "果树", "砍树"],
                 "📉 产销对接 · 市场排雷"),
                (["包地", "租地", "流转", "承包"],
                 "⚠️ 土地承包 · 避坑指南"),
                (["大棚", "农庄", "园区", "养殖", "种植"],
                 "🚜 农业创业 · 行家底账"),
            ]
            cat_tag = "⚠️ 农业投资 · 血泪避坑"
            for scope in (title_clean, full_text):
                found = False
                for words, tag in EXPERIENCE_TAG_RULES:
                    if any(w in scope for w in words):
                        cat_tag = tag
                        found = True
                        break
                if found:
                    break

        raw_kp = str(cfg.get("experience_key_point") or "").strip()
        if raw_kp and raw_kp not in ("账目算透核清·切忌盲目投资", "结论印章"):
            kp = raw_kp
        else:
            EXPERIENCE_KP_RULES = [
                (["合同", "土地合同", "流转合同", "协议", "签约", "签字", "签字笔", "租金", "递增", "对赌", "涨幅", "调价", "违约", "免租", "地租"],
                 "流转合同防陷阱·调价对赌先写死"),
                (["客观档案", "实勘", "踏勘", "现场核验", "现场实勘", "建档", "验真", "跑现场", "交定金", "定金"],
                 "实勘建立客观档案·现场核清再定"),
                (["退租", "残值", "残值清算", "清算", "无偿收回", "无偿", "延包", "到期收回", "大棚归谁"],
                 "退租清算早约定·防设施被无偿收"),
                (["平米造价", "每平米造价", "大棚造价", "造价细目", "预算超标", "施工队", "钢架壁厚"],
                 "大棚造价核细目·防施工超支打工"),
                (["审批", "违建", "土地性质", "非农化", "非粮化", "强拆", "设施农用地", "红线"],
                 "设施农用地·审批不全切忌动工"),
                (["改造", "老旧大棚", "盘活", "二手大棚", "接手这类大棚", "接手大棚", "二手温室"],
                 "接手大棚项目·排查隐形风险"),
                (["算账", "底账", "算清底账", "算笔账", "少算两笔账", "两笔账", "三笔账", "掏老本", "暗账"],
                 "投资账没算透·前期千万别掏钱"),
                (["权属", "合同争议", "合同纠纷", "协议漏项", "流转协议", "地权", "归属"],
                 "流转协议不漏项·设施权属先写清"),
                (["变压器", "动力电", "通水通电", "水电路", "水源枯竭", "打井"],
                 "三通没核实·切忌盲目大笔投入"),
                (["跨省", "急单", "走货", "次日达", "档口", "扣损", "一手货"],
                 "产销对接采购·谨防扣损暗坑"),
                (["跟风", "脆李", "李子", "果树", "砍树", "盲目扩种"],
                 "跟风包地种植·先看下游销路"),
                (["销路", "滞销", "卖不掉", "渠道对接"],
                 "销路没搞定·千万别盲目包地"),
                (["包地", "租地", "流转", "承包"],
                 "土地流转先核验·权属不清水不签"),
            ]
            kp = "账目算透核清·切忌盲目投资"
            for scope in (title_clean, full_text):
                found = False
                for words, val in EXPERIENCE_KP_RULES:
                    if any(w in scope for w in words):
                        kp = val
                        found = True
                        break
                if found:
                    break

        cfg["experience_category_tag"] = cat_tag
        cfg["experience_main_title"] = main_t
        cfg["experience_key_point"] = kp
        cfg["experience_source_text"] = "来源：芋灵辉农业投资避坑实战库"
        cfg["experience_issue_no"] = f"避坑第 {today_md} 期"

    return cfg


THEME_PALETTES = {
    "policy": {"main": "#0d2b4e", "accent": "#d4a24c", "highlight": "#c62828"},
    "technique": {"main": "#092e1b", "accent": "#84cc16", "highlight": "#059669"},
    "market": {"main": "#0b0f19", "accent": "#f59e0b", "highlight": "#ef4444"},
    "experience": {"main": "#181214", "accent": "#facc15", "highlight": "#e11d48"},
}


def generate_demand_top_header_overlay(demand: dict, out_path: Path) -> Path:
    """路径 C 找地需求视频正片顶部挂件（透明 PNG 1080×1920），与需求封面同一套信息：
    黄胶囊「找地 · 客户需求」+ 深色卡片「求租 面积 用途 / 地区」+ 红色行动条。只占顶部 y≤600 区域。"""
    from PIL import Image, ImageDraw, ImageFont
    d = demand if isinstance(demand, dict) else {}
    tag = str(d.get("tag") or "找地 · 客户需求").strip()
    method = str(d.get("method") or "求租").strip()
    area = str(d.get("area") or "").strip()
    usage = str(d.get("usage") or "").strip()
    region = str(d.get("region") or "").strip()
    cta = str(d.get("cta") or "").strip()

    W, H = 1080, 1920
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    hira = "/System/Library/Fonts/Hiragino Sans GB.ttc"

    def font(size, bold=True):
        if Path(hira).exists():
            try:
                return ImageFont.truetype(hira, size, index=1 if bold else 0)
            except Exception:
                pass
        for fp in ("/System/Library/Fonts/Supplemental/Arial Unicode.ttf", "/System/Library/Fonts/PingFang.ttc"):
            if Path(fp).exists():
                return ImageFont.truetype(fp, size)
        return ImageFont.load_default()

    bx, box_w = 96, 804
    # 1) 黄色胶囊
    f_tag = font(36)
    tw = int(f_tag.getlength(tag))
    cap_w, cap_h = tw + 64, 58
    cap_x, cap_y = bx + (box_w - cap_w) // 2, 246
    draw.rounded_rectangle((cap_x + 3, cap_y + 4, cap_x + cap_w + 3, cap_y + cap_h + 4), radius=cap_h // 2, fill=(0, 0, 0, 90))
    draw.rounded_rectangle((cap_x, cap_y, cap_x + cap_w, cap_y + cap_h), radius=cap_h // 2, fill=(250, 204, 21, 255))
    draw.text((cap_x + cap_w // 2, cap_y + cap_h // 2), tag, font=f_tag, fill=(15, 23, 42, 255), anchor="mm")

    # 2) 深色卡片：第一行 求租 + 面积(黄) + 用途，第二行 地区
    parts = [(method + " ", (255, 255, 255)), (area, (250, 204, 21)), (" " + usage if usage else "", (255, 255, 255))]
    parts = [(t, c) for t, c in parts if t.strip()]
    size = 66
    while size > 40:
        f_main = font(size)
        if sum(f_main.getlength(t) for t, _ in parts) <= box_w - 56:
            break
        size -= 2
    f_main = font(size)
    f_reg = font(36, bold=False)
    reg_size = 36
    while region and reg_size > 26 and f_reg.getlength(region) > box_w - 56:
        reg_size -= 2
        f_reg = font(reg_size, bold=False)
    card_y = cap_y + cap_h + 14
    card_h = 24 + size + (16 + reg_size if region else 0) + 24
    draw.rounded_rectangle((bx + 4, card_y + 5, bx + box_w + 4, card_y + card_h + 5), radius=18, fill=(0, 0, 0, 80))
    draw.rounded_rectangle((bx, card_y, bx + box_w, card_y + card_h), radius=18, fill=(10, 20, 15, 205),
                           outline=(250, 204, 21, 255), width=3)
    total = sum(f_main.getlength(t) for t, _ in parts)
    x = bx + (box_w - total) / 2
    y_mid = card_y + 24 + size / 2
    for t, c in parts:
        draw.text((x, y_mid), t, font=f_main, fill=c + (255,), anchor="lm")
        x += f_main.getlength(t)
    if region:
        draw.text((bx + box_w // 2, card_y + 24 + size + 16 + reg_size // 2), region, font=f_reg,
                  fill=(226, 232, 240, 255), anchor="mm")

    # 3) 红色行动条
    if cta:
        cta_size = 34
        f_cta = font(cta_size)
        while cta_size > 24 and f_cta.getlength(cta) > box_w - 48:
            cta_size -= 2
            f_cta = font(cta_size)
        cw = int(f_cta.getlength(cta)) + 48
        ch = cta_size + 24
        cx = bx + (box_w - cw) // 2
        cy = card_y + card_h + 14
        draw.rounded_rectangle((cx, cy, cx + cw, cy + ch), radius=14, fill=(220, 38, 38, 245))
        draw.text((cx + cw // 2, cy + ch // 2), cta, font=f_cta, fill=(255, 255, 255, 255), anchor="mm")

    out_path = Path(out_path)
    img.save(out_path)
    return out_path


def generate_multitheme_top_header_overlay(
    cover_type: str,
    cover_cfg: dict,
    out_path: Path,
    cover_title: str = "",
    copywriting: str = "",
    topic: str = "",
    cover_number: str = "",
    total_video_sec: float = 0.0,
) -> Path:
    """
    为视频正片顶部生成与封面完全同风格对齐的 Overlay 挂件：
    - 多主题 (policy/technique/market/experience)：三件套 (主题色胶囊标签 + 白底主题边框卡片 + 结论章印)
    - 招商海报/传统流转 (poster)：传统双色胶囊 + 挂件卡片
    """
    c_type = str(cover_type or "").strip().lower()
    cfg = dict(cover_cfg or {})
    # 路径 C 需求视频：挂件与找地封面同一套信息，不走避坑三件套
    if isinstance(cfg.get("demand_cover"), dict) and cfg.get("demand_cover") and c_type != "none":
        return generate_demand_top_header_overlay(cfg["demand_cover"], out_path)
    # 若为 auto、空或未指定，先智能推断出具体主题类型，严禁未解析的 auto 跌入通用招商挂件
    if c_type in ("auto", "", "none"):
        try:
            import api_daily_ops
            c_type = api_daily_ops._auto_match_cover_type(cover_title or "", copywriting or "", allow_poster=False)
        except Exception:
            c_type = "experience" if any(k in (cover_title or "") for k in ("大棚", "合同", "亏", "租金", "包地", "算账", "踩坑")) else "policy"
    if c_type in ("policy", "technique", "market", "experience"):
        tag_key = f"{c_type}_category_tag"
        main_key = f"{c_type}_main_title"
        kp_key = f"{c_type}_key_point"
        if not cfg.get(tag_key) or not cfg.get(main_key) or not cfg.get(kp_key):
            cfg = infer_dynamic_cover_config(
                c_type,
                title=cover_title,
                copywriting=copywriting,
                topic=topic,
                cover_number=cover_number,
                base_config=cfg,
                total_video_sec=total_video_sec,
            )
        tag = str(cfg.get(tag_key) or "").strip()
        main = str(cfg.get(main_key) or "").strip() or (cover_title or "").strip()
        kp = str(cfg.get(kp_key) or "").strip()
        if c_type == "policy":
            kp = normalize_policy_key_point(kp, cover_title, copywriting, topic)
            if total_video_sec > 0:
                try:
                    kp = apply_dynamic_read_time(kp, float(total_video_sec))
                except Exception:
                    pass
        pal = THEME_PALETTES.get(c_type, THEME_PALETTES["policy"])
        theme_main = str(cfg.get(f"{c_type}_theme_main") or pal["main"])
        theme_accent = str(cfg.get(f"{c_type}_theme_accent") or pal["accent"])
        theme_highlight = str(cfg.get(f"{c_type}_theme_highlight") or pal["highlight"])

        def _get_cascade_cfg(key_suffix, fallbacks=None):
            val = cfg.get(f"{c_type}_{key_suffix}")
            if val is not None and str(val).strip() != "":
                return val
            if fallbacks:
                for fb in fallbacks:
                    fb_val = cfg.get(fb)
                    if fb_val is not None and str(fb_val).strip() != "":
                        return fb_val
            return None

        adv = {
            "tag_size": _get_cascade_cfg("tag_size", ["policy_tag_size", "playback_fixed_title_size", "playback_title_size"]),
            "tag_color": _get_cascade_cfg("tag_color", ["policy_tag_color", "playback_fixed_title_color", "playback_title_color"]),
            "tag_y": _get_cascade_cfg("tag_y", ["policy_tag_y", "playback_fixed_title_y", "playback_title_y"]),
            "main_title_size": _get_cascade_cfg("main_title_size", ["policy_main_title_size", "playback_video_title_size"]),
            "main_title_color": _get_cascade_cfg("main_title_color", ["policy_main_title_color", "playback_video_title_color"]),
            "main_title_y": _get_cascade_cfg("main_title_y", ["policy_main_title_y", "playback_video_title_y"]),
            "key_point_size": _get_cascade_cfg("key_point_size", ["policy_key_point_size", "playback_subtitle_size"]),
            "key_point_color": _get_cascade_cfg("key_point_color", ["policy_key_point_color", "playback_subtitle_color"]),
            "key_point_y": _get_cascade_cfg("key_point_y", ["policy_key_point_y", "playback_subtitle_y"]),
        }
        return generate_policy_top_header_overlay(
            tag, main, kp, out_path,
            theme_main=theme_main,
            theme_accent=theme_accent,
            theme_highlight=theme_highlight,
            advanced=adv,
        )
    else:
        c_title = (cover_title or "").strip() or cfg.get("cover_title") or ""
        c_sub = cfg.get("cover_subtitle") or ""
        if c_sub in GENERIC_PRESET_STRINGS or any(k in str(c_sub) for k in ("现场实勘", "随时交地", "随时交付", "随时交货")):
            c_sub = ""
        return generate_top_header_overlay(
            c_title, c_sub, out_path,
            cover_number=cover_number,
            config_override=cfg,
        )


def ffmpeg_assemble(assets, audio_path, avatar_path, final_path, duration, is_full_video=True, cover_title=None, show_ending=True, transitions=None, cover_number=None, row_copywriting=None, row_topic=None, cover_cfg_override=None):
    # 前置校验：素材缺失时立刻失败，不要逐个镜头去撞 ffmpeg。
    # 历史故障：138 个已被删除的储备素材让本函数重复失败 12,144 次，51MB 日志里一半是
    # ffmpeg 的 "Error opening input file"，真正的异常被淹掉。这里一次性汇总报出。
    _missing = []
    for _item in (assets or []):
        _src = _item.get("origin") if isinstance(_item, dict) else None
        if _src and not Path(_src).exists():
            _missing.append(str(_src))
    for _extra, _label in ((audio_path, "音频"), (avatar_path, "数字人")):
        if _extra and not Path(_extra).exists():
            _missing.append(f"{_label}: {_extra}")
    if _missing:
        _uniq = sorted(set(_missing))
        print(f"❌ [ffmpeg_assemble] 素材缺失，已中止合成：{len(_uniq)} 个文件不存在")
        for _p in _uniq[:10]:
            print(f"   - {_p}")
        if len(_uniq) > 10:
            print(f"   ... 其余 {len(_uniq) - 10} 个略")
        return False

    temp_dir = final_path.parent / f"temp_{uuid.uuid4().hex[:6]}"
    temp_dir.mkdir(parents=True, exist_ok=True)
    fps = 25

    seg_list = []
    durations = []

    empty_overlay = temp_dir / "empty_overlay.png"
    Image.new("RGBA", (1080, 1920), (0,0,0,0)).save(empty_overlay)

    logo_path = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts/assets/logo.png")
    if not logo_path.exists():
        logo_path = Path.home() / "LivePortrait" / "agri_photo_lib" / "logo" / "logo.png"

    # v10.9 —— 封面类型分流：读取合成时的封面类型选择
    _cover_cfg = load_cover_outro_config()
    if isinstance(cover_cfg_override, dict) and cover_cfg_override:
        _cover_cfg = {**_cover_cfg, **cover_cfg_override}
    _cover_type = str(_cover_cfg.get("cover_type") or "poster").strip().lower()
    if _cover_type == "auto":
        try:
            import api_daily_ops
            _cover_type = api_daily_ops._auto_match_cover_type(cover_title or "", row_copywriting or "", allow_poster=False)
        except Exception:
            _cover_type = "experience" if any(k in (cover_title or "") for k in ("大棚", "合同", "亏", "租金", "包地", "算账", "踩坑")) else "policy"
        _cover_cfg["cover_type"] = _cover_type
    # v10.32 —— 照片动画运镜风格（auto=多样化轮换）
    _photo_motion_style = str(_cover_cfg.get("photo_motion_style") or "auto").strip().lower()
    if _photo_motion_style in ("auto", ""):
        _photo_motion_style = None
    _cover_disabled = (_cover_type == "none")
    _is_multitheme = _cover_type in ("policy", "technique", "market", "experience")
    _use_policy_cover = (_cover_type == "policy")
    _use_poster_cover = (not _cover_disabled and not _is_multitheme and bool(cover_title))
    _has_cover = not _cover_disabled and (_is_multitheme or _use_poster_cover)
    _cover_dur_sec = 4.0 if _has_cover else 0.0

    # Calculate raw durations (片尾时长按平台自适应：抖音 1.2s，视频号 1.8s)
    raw_durs = []
    if _has_cover:
        raw_durs.append(_cover_dur_sec)
    for item in assets:
        raw_durs.append(item.get("duration", 5.0))
    _platform = str(_cover_cfg.get("platform") or _cover_cfg.get("target_platform") or "douyin").strip().lower()
    _is_channels = any(k in _platform for k in ("wechat", "channels", "shipin", "视频号"))
    _dflt_ending_sec = 1.8 if _is_channels else 1.2
    try:
        if _is_channels:
            _configured_ending_sec = float(_cover_cfg.get("ending_duration_channels_sec", _cover_cfg.get("ending_duration_sec", _dflt_ending_sec)) or _dflt_ending_sec)
        else:
            _configured_ending_sec = float(_cover_cfg.get("ending_duration_douyin_sec", _cover_cfg.get("ending_duration_sec", _dflt_ending_sec)) or _dflt_ending_sec)
    except (TypeError, ValueError):
        _configured_ending_sec = _dflt_ending_sec
    _ending_dur_sec = max(0.8, min(4.0, _configured_ending_sec))
    if show_ending:
        raw_durs.append(_ending_dur_sec)
        
    M = len(raw_durs)
    trans_duration = 0.45
    
    # Generate random transitions if not provided
    if transitions is None:
        transitions = api_transitions.pick_transition_codes("agri_promo", M)

    # Calculate adjusted durations for segment creation to compensate for xfade overlap
    if M > 1:
        adj_durs = []
        adj_durs.append(raw_durs[0] + trans_duration / 2.0)
        for idx in range(1, M - 1):
            adj_durs.append(raw_durs[idx] + trans_duration)
        adj_durs.append(raw_durs[-1] + trans_duration / 2.0)
    else:
        adj_durs = list(raw_durs)

    # 1. Prepend Cover if requested (多主题封面分流: policy/technique/market/experience/poster)
    _cover_prepended = False
    if _is_multitheme:
        _total_video_sec = float(sum(raw_durs) or 0.0)
        _cover_cfg = infer_dynamic_cover_config(
            _cover_type,
            title=cover_title,
            copywriting=row_copywriting,
            topic=row_topic,
            cover_number=cover_number,
            base_config=_cover_cfg,
            total_video_sec=_total_video_sec,
        )
        try:
            if _ending_cache is not None:
                _cover_cfg = _apply_bg_source_before_remotion(_cover_cfg, assets, is_policy=True)
                theme_mp4 = _ending_cache.get_or_render_cover_by_type(_cover_type, _cover_cfg, duration_sec=4.0, width=1080, height=1920, fps=fps)
                if theme_mp4 and Path(theme_mp4).exists():
                    cover_seg_path = temp_dir / "cover_seg.mp4"
                    _cmd = [FFMPEG_BIN, "-y", "-i", str(theme_mp4),
                            "-vf", f"scale=1080:1920,fps={fps}",
                            *_SEG_X264_ARGS,
                            "-pix_fmt", "yuv420p", "-an", "-t", "4.0",
                            str(cover_seg_path)]
                    run_cmd_monitored(_cmd, capture_output=True)
                    if cover_seg_path.exists() and cover_seg_path.stat().st_size > 5000:
                        seg_list.append(cover_seg_path)
                        durations.append(4.0)
                        _cover_prepended = True
                        print(f"[cover] 使用主题封面({_cover_type}) → {theme_mp4}")
        except Exception as _e:
            print(f"[cover] 主题封面渲染失败，回退无封面：{_e}")

    if _use_poster_cover and not _cover_prepended:
        cover_seg_path = temp_dir / "cover_seg.mp4"
        cover_dur = adj_durs[0] if M > 1 else _cover_dur_sec
        try:
            if _ending_cache is not None:
                _poster_cfg = infer_dynamic_cover_config(
                    "poster",
                    title=cover_title,
                    copywriting=row_copywriting,
                    topic=row_topic,
                    cover_number=cover_number,
                    base_config=_cover_cfg,
                    total_video_sec=cover_dur,
                )
                _poster_cfg = _apply_bg_source_before_remotion(_poster_cfg, assets, is_policy=False)
                poster_mp4 = _ending_cache.get_or_render_cover(_poster_cfg, duration_sec=cover_dur, width=1080, height=1920, fps=fps)
                if poster_mp4 and Path(poster_mp4).exists():
                    _cmd = [FFMPEG_BIN, "-y", "-i", str(poster_mp4),
                            "-vf", f"scale=1080:1920,fps={fps}",
                            *_SEG_X264_ARGS,
                            "-pix_fmt", "yuv420p", "-an", "-t", f"{cover_dur:.2f}",
                            str(cover_seg_path)]
                    run_cmd_monitored(_cmd, capture_output=True)
                    if cover_seg_path.exists() and cover_seg_path.stat().st_size > 5000:
                        seg_list.append(cover_seg_path)
                        dur_actual = get_duration(cover_seg_path)
                        durations.append(dur_actual if dur_actual > 0.1 else cover_dur)
                        _cover_prepended = True
                        print(f"[cover] 使用 Remotion 招商海报封面 → {poster_mp4}")
        except Exception as _e:
            print(f"[cover] 招商海报 Remotion 封面失败，回退 PIL 静态封面：{_e}")

    if _use_poster_cover and not _cover_prepended:
        cover_img_path = temp_dir / "cover_slide.jpg"
        _cbs = str(_cover_cfg.get("cover_bg_source") or "first_frame").strip().lower()
        _uploaded_bg = _cover_cfg.get("cover_bg_path") or ""
        if _cbs == "upload" and _uploaded_bg and Path(_uploaded_bg).exists():
            first_bg = _uploaded_bg
        elif _cbs == "none":
            first_bg = None
        else:  # first_frame
            first_bg = _prefer_cover_background([
                {"type": item.get("type"), "path": item.get("origin")}
                for item in (assets or [])
            ])
        generate_cover_slide(cover_title, first_bg, logo_path, cover_img_path, cover_number=cover_number)
        
        cover_seg_path = temp_dir / "cover_seg.mp4"
        cover_dur = adj_durs[0] if M > 1 else _cover_dur_sec
        num_frames = int(cover_dur * fps)
        cmd = [FFMPEG_BIN, "-y", "-loop", "1", "-i", str(cover_img_path), "-i", str(empty_overlay), 
               "-filter_complex", f"[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,zoompan=z='min(zoom+0.0008,1.1)':d={num_frames}:s=1080x1920:fps={fps}[bg];[bg][1:v]overlay=0:0[v]", 
               "-map", "[v]", "-t", f"{cover_dur:.2f}", *_SEG_X264_ARGS, "-pix_fmt", "yuv420p", "-an", str(cover_seg_path)]
        run_cmd_monitored(cmd, capture_output=True)
        if cover_seg_path.exists():
            seg_list.append(cover_seg_path)
            durations.append(cover_dur)

    # 2. Main scenes
    start_idx = 1 if (_use_poster_cover or _use_policy_cover) else 0
    for i, item in enumerate(assets):
        seg_path = temp_dir / f"seg_{i:03d}.mp4"
        seg_dur = adj_durs[start_idx + i] if M > 1 else item.get("duration", 5.0)
        num_frames = int(seg_dur * fps)
        if item["type"] == "image":
            # 自然运镜：轻微慢推/单方向平移，一个镜头内不反向、不循环缩放。
            # 全本地 ffmpeg 完成，不花大模型额度（辉哥 2026-07-22）。
            try:
                import photo_motion_fx as _fx
                _mo = os.getenv("MIX_PHOTO_MOTION", "").strip() or _photo_motion_style
                _photo_filter = _fx.build_inline_photo_filter(
                    _mo, num_frames, 1080, 1920, fps,
                    seed=f"{item.get('origin', '')}:{i}",
                )
            except Exception:
                _photo_filter = (
                    "scale=2160:3840:force_original_aspect_ratio=increase,"
                    "crop=2160:3840,"
                    f"zoompan=z='1+0.08*on/{max(num_frames - 1, 1)}':"
                    f"d={num_frames}:s=1080x1920:fps={fps},setsar=1"
                )
            cmd = [FFMPEG_BIN, "-y", "-loop", "1", "-i", str(item["origin"]), "-i", str(item["path"]), 
                   "-filter_complex", f"[0:v]{_photo_filter}[bg];[bg][1:v]overlay=0:0[v]", 
                   "-map", "[v]", "-t", f"{seg_dur:.2f}", *_SEG_X264_ARGS, "-pix_fmt", "yuv420p", "-an", str(seg_path)]
        else:
            v_dur = max(0.1, get_duration(item["origin"]))
            pts = seg_dur / v_dur
            vf = build_video_canvas_filter(
                src_path=item["origin"],
                target_w=1080,
                target_h=1920,
                fps=fps,
                pts_expr=f"{pts:.4f}*PTS",
                overlay_input_tag="[1:v]",
                output_tag="v",
            )
            cmd = [FFMPEG_BIN, "-y", "-i", str(item["origin"]), "-i", str(item["path"]),
                   "-filter_complex", vf,
                   "-map", "[v]", "-t", f"{seg_dur:.2f}", *_SEG_X264_ARGS, "-pix_fmt", "yuv420p", "-an", str(seg_path)]
        run_cmd_monitored(cmd, capture_output=True)
        if seg_path.exists():
            seg_list.append(seg_path)
            durations.append(seg_dur)

    # 3. Append Ending if requested
    # v10.10 —— 读取 ending_type：remotion / static / none
    _ending_cfg_for_type = dict(_cover_cfg)
    _ending_type = str(_ending_cfg_for_type.get("ending_type") or "remotion").strip().lower()
    _ending_disabled = (_ending_type == "none")
    _ending_force_static = (_ending_type == "static")
    if show_ending and _ending_disabled:
        print("🎬 ending_type=none → 本次合成跳过片尾拼接")
        show_ending = False
    if show_ending and not _ending_disabled:
        ending_dur = adj_durs[-1] if M > 1 else 4.0
        ending_seg_path = temp_dir / "ending_seg.mp4"
        used_remotion = False

        # 方案A：优先复用 Remotion 缓存 mp4（支持全多主题片尾）
        if _ending_cache is not None and not _ending_force_static:
            try:
                config_for_cache = _ending_cfg_for_type
                _etype = str(config_for_cache.get("ending_type") or "remotion").lower()
                cached = _ending_cache.get_or_render_ending_by_type(
                    _etype,
                    config_for_cache,
                    duration_sec=_ending_dur_sec,
                    width=1080,
                    height=1920,
                    fps=fps,
                )
                if cached and cached.exists():
                    # 直接拷贝到 temp_dir 作为片尾片段（保证与其余 seg 同目录、可被 concat）
                    shutil.copyfile(str(cached), str(ending_seg_path))
                    used_remotion = True
            except Exception as e:
                print(f"⚠️ Remotion 片尾缓存失败，回退 PIL: {e}")

        if not used_remotion:
            ending_img_path = temp_dir / "ending_slide.jpg"
            generate_ending_slide(logo_path, ending_img_path)
            num_frames = int(ending_dur * fps)
            cmd = [FFMPEG_BIN, "-y", "-loop", "1", "-i", str(ending_img_path), "-i", str(empty_overlay),
                   "-filter_complex", f"[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,zoompan=z='min(zoom+0.0008,1.1)':d={num_frames}:s=1080x1920:fps={fps}[bg];[bg][1:v]overlay=0:0[v]",
                   "-map", "[v]", "-t", f"{ending_dur:.2f}", *_SEG_X264_ARGS, "-pix_fmt", "yuv420p", "-an", str(ending_seg_path)]
            run_cmd_monitored(cmd, capture_output=True)

        if ending_seg_path.exists():
            seg_list.append(ending_seg_path)
            dur_actual = get_duration(ending_seg_path)
            durations.append(dur_actual if dur_actual > 0.1 else ending_dur)

    if not seg_list: return False
    
    cmd = [FFMPEG_BIN, "-y"]
    for s in seg_list: cmd += ["-i", str(s)]
    cur_idx = len(seg_list)
    has_avatar = avatar_path and Path(avatar_path).exists()
    has_audio = audio_path and Path(audio_path).exists()
    if has_avatar:
        cmd += ["-stream_loop", "-1", "-i", str(avatar_path)]
        avatar_idx = cur_idx; cur_idx += 1
        mask_path = temp_dir / "avatar_mask.png"
        ring_path = temp_dir / "avatar_ring.png"
        m = Image.new("L", (400, 400), 0)
        ImageDraw.Draw(m).ellipse((15, 15, 385, 385), fill=255)
        m.save(str(mask_path))
        r = Image.new("RGBA", (400, 400), (0,0,0,0))
        ImageDraw.Draw(r).ellipse((10, 10, 390, 390), outline=(255,255,255,255), width=12)
        r.save(str(ring_path))
        cmd += ["-loop", "1", "-i", str(mask_path)]; mask_idx = cur_idx; cur_idx += 1
        cmd += ["-loop", "1", "-i", str(ring_path)]; ring_idx = cur_idx; cur_idx += 1
    if has_audio:
        cmd += ["-i", str(audio_path)]; audio_idx = cur_idx; cur_idx += 1
    ending_audio_path = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts/assets/ending_audio.wav")
    has_ending_audio = show_ending and ending_audio_path.exists()
    if has_ending_audio:
        cmd += ["-i", str(ending_audio_path)]; ending_audio_idx = cur_idx; cur_idx += 1
        
    config = _cover_cfg if isinstance(_cover_cfg, dict) else load_cover_outro_config()
    c_title = (cover_title or "").strip() or config.get("cover_title") or ""
    has_top_header = bool(config.get("playback_header_enabled", True) and (c_title or _is_multitheme))
    if has_top_header:
        top_header_path = temp_dir / "top_header.png"
        _total_video_sec_header = float(sum(raw_durs) or 0.0)
        generate_multitheme_top_header_overlay(
            _cover_type,
            config,
            top_header_path,
            cover_title=cover_title or c_title,
            copywriting=row_copywriting or "",
            topic=row_topic or "",
            cover_number=cover_number or "",
            total_video_sec=_total_video_sec_header,
        )
        cmd += ["-loop", "1", "-i", str(top_header_path)]
        top_header_idx = cur_idx; cur_idx += 1

    has_watermark = bool(config.get("watermark_enabled", False))
    if has_watermark:
        watermark_path = temp_dir / "watermark_overlay.png"
        generate_watermark_overlay(
            watermark_path,
            1080,
            1920,
            text=config.get("watermark_text"),
            count=config.get("watermark_count"),
            opacity=config.get("watermark_opacity"),
            layout=config.get("watermark_layout"),
        )
        cmd += ["-loop", "1", "-i", str(watermark_path)]
        watermark_idx = cur_idx; cur_idx += 1
        
    fc = []
    if len(seg_list) > 1:
        # v10.13【辉哥硬要求】xfade 时基归一：不同来源的 mp4（政策封面 vs 主素材 vs
        # 片尾 remotion）time_base 可能是 1/12800 / 1/15360 / 1/90000。xfade 要求
        # 两入必须同 timebase，否则 -22。先给每个视频输入 settb=AVTB + fps 归一。
        for _i in range(len(seg_list)):
            fc.append(f"[{_i}:v]settb=AVTB,fps={fps},format=yuv420p[v_n{_i}]")
        current_source = "[v_n0]"
        accumulated_dur = durations[0]
        for idx in range(1, len(seg_list)):
            trans_code = api_transitions.normalize_transition_code(
                transitions[idx - 1] if (transitions and idx - 1 < len(transitions)) else "fade"
            )

            offset = accumulated_dur - trans_duration
            if offset < 0:
                offset = 0

            next_source = "[v_concat]" if idx == len(seg_list) - 1 else f"[v_trans_{idx}]"
            fc.append(f"{current_source}[v_n{idx}]xfade=transition={trans_code}:duration={trans_duration}:offset={offset:.2f}{next_source}")

            current_source = next_source
            accumulated_dur = accumulated_dur + durations[idx] - trans_duration
        last_v = "v_concat"
    else:
        last_v = "0:v"
        
    total_mix_duration = max(1.0, sum(durations) - max(0, len(seg_list) - 1) * trans_duration)
    if show_ending:
        main_end_time = sum(durations[:-1]) - max(0, len(seg_list) - 2) * trans_duration
    else:
        main_end_time = total_mix_duration

    if has_top_header:
        cover_delay = _cover_dur_sec  # v10.9
        # 黄金4秒抓人：顶栏标题与红色印章在开篇抓住痛点，随后平滑渐隐淡出，全屏展示实勘画面
        header_dur = float(config.get("playback_header_duration") or 0.0)
        header_fade = bool(config.get("playback_header_fade", False))
        if header_dur > 0:
            header_end = min(main_end_time, cover_delay + header_dur)
            if header_fade and header_end > cover_delay:
                fade_dur = min(0.5, max(0.1, (header_end - cover_delay) * 0.2))
                fade_start = max(cover_delay, header_end - fade_dur)
                fc.append(f"[{top_header_idx}:v]format=rgba,fade=t=out:st={fade_start:.2f}:d={fade_dur:.2f}:alpha=1[v_header_faded]")
                fc.append(f"[{last_v}][v_header_faded]overlay=0:0:enable='between(t,{cover_delay:.2f},{header_end:.2f})'[v_header]")
            else:
                fc.append(f"[{last_v}][{top_header_idx}:v]overlay=0:0:enable='between(t,{cover_delay:.2f},{header_end:.2f})'[v_header]")
        else:
            fc.append(f"[{last_v}][{top_header_idx}:v]overlay=0:0:enable='between(t,{cover_delay:.2f},{main_end_time:.2f})'[v_header]")
        last_v = "v_header"

    if has_watermark:
        watermark_start = _cover_dur_sec if _has_cover else 0.0
        fc.append(f"[{last_v}][{watermark_idx}:v]overlay=0:0:enable='between(t,{watermark_start:.2f},{main_end_time:.2f})'[v_wm]")
        last_v = "v_wm"
            
    if has_avatar:
        if not is_full_video:
             fc.append(f"[{avatar_idx}:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920[vout]")
        else:
             fc.append(f"[{avatar_idx}:v]scale=400:400:force_original_aspect_ratio=increase,crop=400:400[as]")
             fc.append(f"[as][{mask_idx}:v]alphamerge[ava]")
             fc.append(f"[{last_v}][ava]overlay=1080-400-30:1920-400-240:shortest=1[va]")
             fc.append(f"[va][{ring_idx}:v]overlay=1080-400-30:1920-400-240:shortest=1[vout]")
        last_v = "vout"
        
    audio_label = None
    if has_audio or has_ending_audio:
        mix_inputs = []
        if has_audio:
            if _has_cover:  # v10.9
                _delay_ms = int(_cover_dur_sec * 1000)
                fc.append(f"[{audio_idx}:a]adelay={_delay_ms}|{_delay_ms}[main_a]")
            else:
                fc.append(f"[{audio_idx}:a]anull[main_a]")
            mix_inputs.append("[main_a]")
            
        if has_ending_audio:
            ending_start_time = main_end_time
            ending_delay_ms = int(ending_start_time * 1000)
            fc.append(f"[{ending_audio_idx}:a]adelay={ending_delay_ms}|{ending_delay_ms}[ending_a]")
            mix_inputs.append("[ending_a]")
            
        if len(mix_inputs) > 1:
            fc.append(_build_amix_filter(mix_inputs, "aout", duration="longest"))
            audio_label = "aout"
        else:
            if has_audio:
                fc[-1] = fc[-1].replace("[main_a]", "[aout]")
            elif has_ending_audio:
                fc[-1] = fc[-1].replace("[ending_a]", "[aout]")
            audio_label = "aout"

    total_duration = max(1.0, sum(raw_durs))
    if fc:
        cmd += ["-filter_complex", ";".join(fc)]
        cmd += ["-map", f"[{last_v}]"]
    else:
        cmd += ["-map", f"{last_v}"]
        
    if audio_label:
        cmd += ["-map", f"[{audio_label}]", "-c:a", "aac", "-b:a", "320k"]
    else:
        cmd += ["-an"]
        
    cmd += ["-t", f"{total_duration:.2f}", *_FINAL_X264_ARGS, str(final_path)]
    run_cmd_monitored(cmd, capture_output=True)
    shutil.rmtree(temp_dir, ignore_errors=True)
    return final_path.exists()

def _archive_unused_video_slice(
    source_video_path,
    start_time: float,
    duration: float,
    slice_type: str = "tail"
):
    """
    【辉哥四大铁律第四条 2026-10-13 / 治理增强 2026-10-21】：
    在混剪智能裁剪视频时，检测视频未使用的截余片段：
    凡是截余时长 >= 3.8s 的高可用片段，使用 FFmpeg 独立导出高质量视频切片；
    写入伴生 <stem>.json 侧车元数据，状态标记为 available（未核销·可复用）；
    双向注册入 media_registry.json 与 used_stock_materials.json，供未来混剪直接复用。
    严禁将已有切片再次切片（彻底杜绝套娃裂变），严禁保存 <3.8s 无法复用的僵尸切片。
    """
    if duration < 3.8:
        return None

    try:
        src_p = Path(str(source_video_path)).expanduser().resolve(strict=False)
        if not src_p.is_file():
            return None
        if src_p.suffix.lower() not in (".mp4", ".mov", ".m4v", ".webm"):
            return None

        # 强化绝对防套娃：若源文件自身已是 UNUSED_ 切片、或包含 _head_ / _tail_、或位于储备/临时/帧目录，绝不再二次切片！
        src_name_low = src_p.name.lower()
        if (
            "unused_" in src_name_low
            or "_head_" in src_name_low
            or "_tail_" in src_name_low
            or "04_未用高质储备资产库" in src_p.parts
            or ".frames" in src_p.parts
            or "temp" in src_p.parts
        ):
            return None

        # 寻址归档目录：优先匹配项目资产库，否则归档至全局三大素材库储备专区
        target_dir = None
        for parent in src_p.parents:
            if any(parent.name.startswith(pfx) for pfx in ["YLHTD", "YLHSS", "YLHTN", "YLHXQ", "YLHSY", "YLHNF"]) or \
               (parent.parent and parent.parent.name in ["01_土地流转_TD", "02_水域养殖_SY", "03_农房民宿_NF", "04_田园农场_TN", "05_农业设施_SS", "06_流转求购_XQ"]):
                target_dir = parent / "01_公开多媒体素材" / "videos"
                if not target_dir.exists():
                    target_dir = parent / "04_未用高质储备资产库"
                break
        if not target_dir:
            target_dir = Path("/path/to/home/Documents/账号管理与视频分发（Agri Matrix）/03_分镜与素材资产/三大素材库专区/04_未用高质储备资产库")

        target_dir.mkdir(parents=True, exist_ok=True)

        clean_stem = re.sub(r'^(?:UNUSED_)+', '', src_p.stem)
        clean_stem = re.sub(r'_(?:head|tail)_\d+s_\d+s$', '', clean_stem)
        out_name = f"UNUSED_{clean_stem}_{slice_type}_{int(start_time)}s_{int(duration)}s.mp4"
        out_path = target_dir / out_name

        import stock_materials

        if out_path.exists() and out_path.stat().st_size > 10240:
            if not stock_materials.is_video_file_corrupted(out_path):
                return str(out_path)
            out_path.unlink(missing_ok=True)

        # 先流拷贝。重编码放到这条函数自己的超时里，调用方不要在混剪线程上干等。
        copy_cmd = [
            FFMPEG_BIN, "-y",
            "-ss", f"{start_time:.2f}",
            "-t", f"{duration:.2f}",
            "-i", str(src_p),
            "-c", "copy", "-movflags", "+faststart", "-an",
            str(out_path),
        ]
        try:
            res = subprocess.run(copy_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=12)
        except subprocess.TimeoutExpired:
            res = None
        copied = res is not None and res.returncode == 0 and out_path.exists() and out_path.stat().st_size > 10240 and not stock_materials.is_video_file_corrupted(out_path)
        if not copied:
            out_path.unlink(missing_ok=True)
            cmd = [
                FFMPEG_BIN, "-y",
                "-ss", f"{start_time:.2f}",
                "-t", f"{duration:.2f}",
                "-i", str(src_p),
                "-c:v", "libx264", "-crf", "23", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an",
                str(out_path),
            ]
            try:
                res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90)
            except subprocess.TimeoutExpired as exc:
                out_path.unlink(missing_ok=True)
                print(f"⚠️ [未用素材切片归档] 重编码超时，跳过: {exc}")
                return None
        if res is None or res.returncode != 0 or not out_path.exists() or out_path.stat().st_size <= 10240 or stock_materials.is_video_file_corrupted(out_path):
            out_path.unlink(missing_ok=True)
            return None

        # 生成伴生真实画面视觉描述侧车文件
        try:
            import stock_materials

            # 提前读取母体素材侧车与原始特征标签
            parent_sidecar = src_p.with_suffix(".json")
            parent_meta = {}
            if parent_sidecar.exists():
                try:
                    parent_meta = json.loads(parent_sidecar.read_text(encoding="utf-8"))
                except Exception:
                    pass
            prov = parent_meta.get("provider") or ""
            if not prov:
                n_low = src_p.name.lower()
                if "pexels" in n_low:
                    prov = "Pexels"
                elif "pixabay" in n_low:
                    prov = "Pixabay"
                elif "vecteezy" in n_low:
                    prov = "Vecteezy"
                elif "三大素材库" in str(src_p):
                    prov = "三大素材库"

            # 辉哥指令铁律：切片下来的截余素材在中点处采样关键帧提取特征，杜绝头尾转场黑帧与描述漂移
            midpoint_sec = max(0.5, round(duration * 0.5, 2))

            seed_meta = {
                "native_title": parent_meta.get("native_title") or parent_meta.get("tags") or "",
                "tags": parent_meta.get("tags") or "",
                "provider": prov or "三大素材库",
                "business_type": parent_meta.get("business_type") or "land_inspection",
                "business_label": parent_meta.get("business_label") or "现代农业实勘",
                "sample_sec": midpoint_sec,
                "source_parent_video": str(src_p),
                "slice_start": round(start_time, 2),
                "slice_duration": round(duration, 2),
                "slice_type": slice_type,
            }

            sidecar_meta = stock_materials.generate_stock_visual_description(
                out_path,
                meta_dict=seed_meta,
                sample_sec=midpoint_sec
            )
            sidecar_meta["source_parent_video"] = str(src_p)
            sidecar_meta["slice_start"] = round(start_time, 2)
            sidecar_meta["slice_duration"] = round(duration, 2)
            sidecar_meta["slice_type"] = slice_type
            sidecar_meta["status"] = "available"
            sidecar_meta["status_label"] = "🟢 未核销·可复用"
            sidecar_meta["written_off"] = False
            if prov:
                sidecar_meta["provider"] = prov

            tags = list(sidecar_meta.get("scene_tags") or [])
            if "三大素材库" in str(target_dir) or prov in ["Pexels", "Pixabay", "Vecteezy", "三大素材库"]:
                if "未使用三大素材库素材" not in tags:
                    tags.insert(0, "未使用三大素材库素材")
                sidecar_meta["group_label"] = f"未使用三大素材库素材 · {prov}" if prov else "未使用三大素材库素材"
            if "高质切片储备" not in tags:
                tags.append("高质切片储备")
            if "未核销·可复用" not in tags:
                tags.append("未核销·可复用")
            sidecar_meta["scene_tags"] = tags

            stock_materials.save_stock_asset_sidecar(out_path, sidecar_meta)

            # 记录入 used_stock_materials.json 库存台账
            stock_materials.register_used_stock_asset(
                url="",
                stock_id=out_path.stem,
                file_path=str(out_path),
                media_type="video",
                title=sidecar_meta.get("title", out_path.stem),
                width=int(sidecar_meta.get("width") or 0),
                height=int(sidecar_meta.get("height") or 0),
                visual_meta=sidecar_meta
            )
        except Exception as _side_err:
            print(f"[smart_mix] 侧车生成或台账记录异常: {_side_err}")

        # 注册至 media_registry.json
        try:
            import api_matrix_publish
            api_matrix_publish.register_media_path(str(out_path), kind="video")
        except Exception:
            pass

        print(f"💾 [未用素材切片归档] 成功沉淀未用高清视频切片: {out_path.name} (时长: {duration:.1f}s, 母体: {src_p.name})")
        return str(out_path)
    except Exception as e:
        print(f"⚠️ [未用素材切片归档] 切片归档异常: {e}")
        return None


_ARCHIVE_QUEUE = None
_ARCHIVE_THREAD = None
_ARCHIVE_LOCK = threading.Lock()


def _archive_worker():
    while True:
        item = _ARCHIVE_QUEUE.get()
        try:
            _archive_unused_video_slice(*item)
        except Exception as exc:
            print(f"⚠️ [未用素材切片归档] 后台任务异常: {exc}")
        finally:
            _ARCHIVE_QUEUE.task_done()


def _schedule_archive_unused_video_slice(source_video_path, start_time, duration, slice_type="tail"):
    """截余归档不占用混剪线程。单工人顺序做，避免和成片编码抢一堆 ffmpeg。"""
    global _ARCHIVE_QUEUE, _ARCHIVE_THREAD
    with _ARCHIVE_LOCK:
        if _ARCHIVE_QUEUE is None:
            _ARCHIVE_QUEUE = queue.Queue()
            _ARCHIVE_THREAD = threading.Thread(
                target=_archive_worker, name="unused-slice-archive", daemon=True,
            )
            _ARCHIVE_THREAD.start()
    _ARCHIVE_QUEUE.put((source_video_path, start_time, duration, slice_type))


def _allocate_flexible_scene_durations(materials, target_duration):
    """按口播时长为图片/视频分配展示时长，将单镜头时长严格钳制在 3.0s~4.8s（静态图片绝对上限 4.8s），
    彻底消除静止图片长达 11~13s 的严重冻结感，同时保障镜头呼吸感与大气平稳节奏。

    规则：
    1. 单镜头物理下限基准锁定为 MIN_SHOT_DURATION = 3.0s（若目标总时长更短则取 target_duration）；
    2. 静态图片上限严格钳制为 MAX_PHOTO_DURATION = 4.8s，坚决杜绝静止画面冻结；
    3. 视频镜头上限钳制为 MAX_VIDEO_DURATION = 5.8s（推荐基准 3.2s~5.5s）；
    4. 镜头容量双向自适应：
       - 素材过剩时熔断截断：max_allowed_shots = max(1, int(target / MIN_SHOT_DURATION))；
       - 素材不足时分镜循环轮播扩充：若现有素材不足以在单镜 <= 4.8s 内覆盖 target，自动通过轮转扩充镜头，
         使每个镜头均处于 3.0s~4.8s 黄金呼吸区间，并在渲染中由 photo_motion_fx 赋予不同运镜轨迹，呈现多角度实勘质感；
    5. 时长分配与微调：严格受限，各镜头总和精确对齐 target_duration。
    """
    if not materials:
        return []

    target = float(target_duration or 0.0)
    if target <= 0.0:
        return []

    MIN_SHOT_DURATION = 3.0 if target >= 3.0 else max(0.5, target)
    MAX_PHOTO_DURATION = 4.8
    MAX_VIDEO_DURATION = 5.8

    # 镜头数量容量控制：单镜头推荐区间 3.5s ~ 4.5s
    max_allowed_shots = max(1, int(target / MIN_SHOT_DURATION))
    min_required_shots = max(1, math.ceil(target / MAX_PHOTO_DURATION))
    ideal_shots = max(min_required_shots, min(max_allowed_shots, round(target / 4.0)))

    trimmed_materials = list(materials)
    # 1. 镜头过多时熔断截断，避免镜头碎片化
    if len(trimmed_materials) > max_allowed_shots:
        print(f"[_allocate_flexible_scene_durations] 🛡️ 镜头总数 {len(trimmed_materials)} 超过时长容量上限 {max_allowed_shots}（基于单镜最低 {MIN_SHOT_DURATION}s），自动截断过剩镜头，保障大气平稳镜头节奏")
        trimmed_materials = trimmed_materials[:max_allowed_shots]
    # 2. 镜头不足时循环扩充（防止单张图片被拉长至 12s 严重卡顿冻结）
    elif len(trimmed_materials) < min_required_shots and trimmed_materials:
        orig_len = len(trimmed_materials)
        cycle_idx = 0
        expanded = []
        while len(expanded) < ideal_shots:
            item = trimmed_materials[cycle_idx % orig_len]
            expanded.append(dict(item))
            cycle_idx += 1
        print(f"[_allocate_flexible_scene_durations] 🔄 原始素材 {orig_len} 个不足以覆盖目标时长 {target:.1f}s（单图上限 {MAX_PHOTO_DURATION}s），自动扩充为 {len(expanded)} 个分镜（镜头轮播与多角度运镜），彻底消除静态画面冻结")
        trimmed_materials = expanded

    rows = []
    for item in trimmed_materials:
        kind = str(item.get("type") or "").lower()
        source_duration = get_duration(item.get("path")) if kind == "video" else 0.0
        # 视频默认推荐区间 3.2s~5.5s，图片默认 4.0s
        if kind == "video":
            if source_duration > 0.1:
                base = min(max(source_duration, MIN_SHOT_DURATION), MAX_VIDEO_DURATION)
            else:
                base = 4.2
        else:
            base = min(4.2, MAX_PHOTO_DURATION)
        rows.append({
            **item,
            "source_duration": max(0.0, float(source_duration or 0.0)),
            "duration": max(MIN_SHOT_DURATION, float(base)),
            "playback_rate": 1.0,
            "timing_mode": "native" if kind == "video" else "photo_motion",
        })

    current = sum(row["duration"] for row in rows)

    if current > target:
        scale = target / current
        for row in rows:
            row["duration"] = max(MIN_SHOT_DURATION, row["duration"] * scale)
            if row["type"] == "video" and row["source_duration"] > 0:
                row["playback_rate"] = min(1.25, max(0.85, row["source_duration"] / max(0.1, row["duration"])))
                row["timing_mode"] = "trim_or_speed"
        # 兜底微调使总和精确对齐 target
        curr_sum = sum(r["duration"] for r in rows)
        if curr_sum > target and len(rows) > 1:
            diff = curr_sum - target
            for r in reversed(rows):
                reducible = max(0.0, r["duration"] - MIN_SHOT_DURATION)
                cut = min(diff, reducible)
                r["duration"] -= cut
                diff -= cut
                if diff <= 1e-6:
                    break
        elif curr_sum < target:
            diff = target - curr_sum
            for r in rows:
                cap = MAX_PHOTO_DURATION if r["type"] == "image" else MAX_VIDEO_DURATION
                addable = max(0.0, cap - r["duration"])
                add = min(diff, addable)
                r["duration"] += add
                diff -= add
                if diff <= 1e-6:
                    break
            if diff > 1e-6:
                rows[-1]["duration"] += diff
        return rows

    deficit = target - current
    images = [row for row in rows if row["type"] == "image"]
    videos = [row for row in rows if row["type"] == "video" and row["source_duration"] > 0.1]

    # 1. 图片先适度延长，但严格不可超过 MAX_PHOTO_DURATION (4.8s)
    for row in images:
        add = min(deficit, max(0.0, MAX_PHOTO_DURATION - row["duration"]))
        row["duration"] += add
        deficit -= add
        if deficit <= 1e-6:
            break

    # 2. 视频适度慢放或延展，但最高不超过 MAX_VIDEO_DURATION (5.8s)
    for row in videos:
        slow_cap = min(MAX_VIDEO_DURATION, row["source_duration"] / 0.85 if row["source_duration"] > 0.1 else MAX_VIDEO_DURATION)
        add = min(deficit, max(0.0, slow_cap - row["duration"]))
        row["duration"] += add
        deficit -= add
        if row["source_duration"] > 0.1:
            row["playback_rate"] = row["source_duration"] / max(0.1, row["duration"])
        if add > 1e-6:
            row["timing_mode"] = "slow"
        if deficit <= 1e-6:
            break

    # 3. 剩余微量 deficit 均匀分配给未达安全上限的镜头
    if deficit > 1e-6:
        for row in rows:
            cap = MAX_PHOTO_DURATION if row["type"] == "image" else MAX_VIDEO_DURATION
            addable = max(0.0, cap - row["duration"])
            add = min(deficit, addable)
            row["duration"] += add
            deficit -= add
            if deficit <= 1e-6:
                break

    # 4. 极端全视频/微量浮点差额兜底
    if deficit > 1e-6:
        row = videos[-1] if videos else rows[-1]
        row["duration"] += deficit
        row["timing_mode"] = "extended_fill"
        deficit = 0.0

    return rows


def ffmpeg_smart_mix_assemble(assets, audio_path, final_path, segment_specs=None, transitions=None, width=1080, height=1920, bgm_path=None, tts_volume=1.5, bgm_volume=0.2, cover_title=None, show_ending=True, cover_number=None, row_copywriting=None, row_topic=None, cover_cfg_override=None, sfx_list=None, sfx_volume=None, sfx_probability=None, archive_unused_slices=False):
    """Assemble a Juzhen-style smart mix: constant material switching, precise subtitle overlays, random transitions + random SFX.
    sfx_list: list of short .wav paths (or None). If None, auto random.
    sfx_volume / sfx_probability: 可调参数。
    """
    # 前置校验：素材缺失时立刻失败（同 ffmpeg_assemble，避免逐个镜头重复撞 ffmpeg）
    _missing = []
    for _item in (assets or []):
        _src = _item.get("origin") if isinstance(_item, dict) else None
        if _src and not Path(_src).exists():
            _missing.append(str(_src))
    for _extra, _label in ((audio_path, "音频"), (bgm_path, "背景音乐")):
        if _extra and not Path(_extra).exists():
            _missing.append(f"{_label}: {_extra}")
    for _sfx in (sfx_list or []):
        if _sfx and not Path(_sfx).exists():
            _missing.append(f"音效: {_sfx}")
    if _missing:
        _uniq = sorted(set(_missing))
        print(f"❌ [ffmpeg_smart_mix_assemble] 素材缺失，已中止合成：{len(_uniq)} 个文件不存在")
        for _p in _uniq[:10]:
            print(f"   - {_p}")
        if len(_uniq) > 10:
            print(f"   ... 其余 {len(_uniq) - 10} 个略")
        return False

    temp_dir = final_path.parent / f"smartmix_{uuid.uuid4().hex[:6]}"
    temp_dir.mkdir(parents=True, exist_ok=True)
    fps = 25
    
    empty_overlay = temp_dir / "empty_overlay.png"
    Image.new("RGBA", (width, height), (0,0,0,0)).save(empty_overlay)
    
    logo_path = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts/assets/logo.png")
    if not logo_path.exists():
        logo_path = Path.home() / "LivePortrait" / "agri_photo_lib" / "logo" / "logo.png"
        
    try:
        # 1. 硬去重：同一成片内同一图片/视频只出一次（路径 + resolve + 内容指纹）
        seen_paths = set()
        deduped_materials = []
        for item in assets:
            source_path = item.get("source") or item["origin"]
            keys = {str(source_path)}
            try:
                p = Path(str(source_path)).expanduser()
                keys.add(str(p))
                keys.add(str(p.resolve(strict=False)))
                if p.exists():
                    keys.add(f"{p.name}:{p.stat().st_size}")
                    # 轻量内容指纹：前 64KB + 大小
                    h = hashlib.sha256()
                    h.update(str(p.stat().st_size).encode())
                    with open(p, "rb") as f:
                        h.update(f.read(65536))
                    keys.add(h.hexdigest())
            except Exception:
                pass
            if any(k in seen_paths for k in keys):
                continue
            seen_paths.update(keys)
            deduped_materials.append({
                "type": item["type"],
                "path": item["origin"]
            })

        # 【辉哥第二条铁律】：禁止将“抽帧图片”与“原视频”在同一成片内混合使用，同源抽帧至多保留1张
        try:
            import stock_materials
            all_m_paths = [str(m["path"]) for m in deduped_materials]
            allowed_m_paths = {str(p) for p in stock_materials.enforce_keyframe_video_exclusivity(all_m_paths)}
            deduped_materials = [m for m in deduped_materials if str(m["path"]) in allowed_m_paths]
        except Exception as _ex_err:
            print(f"[smart_mix] 抽帧互斥过滤异常: {_ex_err}")

        if not deduped_materials:
            print(f"❌ [smart_mix] 互斥过滤后无可用素材，assemble 中断返回 False (原始段数={len(assets)})")
            return False
        print(f"🎬 smart_mix 唯一素材段数={len(deduped_materials)}（禁止同片复用/抽帧与原视频互斥）")
            
        # v10.9 —— 封面类型分流（支持 row 级 cover_cfg_override）
        _cover_cfg = load_cover_outro_config()
        if isinstance(cover_cfg_override, dict) and cover_cfg_override:
            _cover_cfg = {**_cover_cfg, **cover_cfg_override}
        _lane = str(_cover_cfg.get("path_lane") or "").lower()
        _is_ai = bool(_cover_cfg.get("is_ai") or (_lane == "ai"))
        _cover_type = str(_cover_cfg.get("cover_type") or ("auto" if _is_ai else "poster")).strip().lower()
        if _is_ai and _cover_type not in ("auto", "policy", "technique", "market", "experience", "none"):
            _cover_type = "auto"
        elif not _is_ai and _cover_type not in ("auto", "poster", "policy", "technique", "market", "experience", "none"):
            _cover_type = "poster"

        if _cover_type == "auto":
            if not _is_ai:
                _cover_type = "poster"
            else:
                try:
                    import api_daily_ops
                    _cover_type = api_daily_ops._auto_match_cover_type(cover_title or "", row_copywriting or "", allow_poster=False)
                except Exception:
                    _cover_type = "policy"
            _cover_cfg["cover_type"] = _cover_type
        # v10.32 —— 照片动画运镜风格（auto=多样化轮换）
        _photo_motion_style = str(_cover_cfg.get("photo_motion_style") or "auto").strip().lower()
        if _photo_motion_style in ("auto", ""):
            _photo_motion_style = None
        _cover_disabled = (_cover_type == "none")
        _is_multitheme = _cover_type in ("policy", "technique", "market", "experience")
        _use_policy_cover = (_cover_type == "policy")
        _use_poster_cover = (not _cover_disabled and not _is_multitheme and bool(cover_title))
        _has_cover = not _cover_disabled and (_is_multitheme or _use_poster_cover)
        try:
            _configured_cover_sec = float(_cover_cfg.get("cover_duration_sec", 1.2) or 1.2)
        except (TypeError, ValueError):
            _configured_cover_sec = 1.2
        _cover_dur_sec = max(0.8, min(2.0, _configured_cover_sec)) if _has_cover else 0.0

        # v10.10 —— 片尾类型分流
        _ending_type = str(_cover_cfg.get("ending_type") or ("auto" if _is_ai else "remotion")).strip().lower()
        if _is_ai and _ending_type not in ("auto", "policy", "technique", "market", "experience", "static", "none"):
            _ending_type = "auto"
        elif not _is_ai and _ending_type not in ("auto", "remotion", "policy", "technique", "market", "experience", "static", "none"):
            _ending_type = "remotion"

        if _ending_type == "auto":
            if not _is_ai:
                _ending_type = "remotion"
            else:
                try:
                    import api_daily_ops
                    _ending_type = api_daily_ops.resolve_outro_for_cover(_cover_type, allow_remotion=False)
                except Exception:
                    _ending_type = "policy" if _cover_type in ("auto", "poster") else _cover_type
            _cover_cfg["ending_type"] = _ending_type
        _ending_disabled = (_ending_type == "none")
        _ending_force_static = (_ending_type == "static")
        _platform = str(_cover_cfg.get("platform") or _cover_cfg.get("target_platform") or "douyin").strip().lower()
        _is_channels = any(k in _platform for k in ("wechat", "channels", "shipin", "视频号"))
        _dflt_ending_sec = 1.8 if _is_channels else 1.2
        try:
            if _is_channels:
                _configured_ending_sec = float(_cover_cfg.get("ending_duration_channels_sec", _cover_cfg.get("ending_duration_sec", _dflt_ending_sec)) or _dflt_ending_sec)
            else:
                _configured_ending_sec = float(_cover_cfg.get("ending_duration_douyin_sec", _cover_cfg.get("ending_duration_sec", _dflt_ending_sec)) or _dflt_ending_sec)
        except (TypeError, ValueError):
            _configured_ending_sec = _dflt_ending_sec
        _ending_dur_sec = max(0.8, min(4.0, _configured_ending_sec))
        if show_ending and _ending_disabled:
            print("🎬 ending_type=none → smart_mix 本次跳过片尾拼接")
            show_ending = False
        print(f"🎬 cover_type={_cover_type} ending_type={_ending_type} (override={'yes' if cover_cfg_override else 'no'})")

        # 2. Determine base video duration based on TTS audio
        tts_duration = get_duration(audio_path) if (audio_path and Path(audio_path).exists()) else (len(assets) * 3.5)
        # 🛡️ 辉哥铁律：口播保护期（Breath Margin）。正片画面必须完整包容口播并在末尾留出 0.8s 呼吸与字正腔圆落地缓冲，严禁被片尾抢戏截断
        vo_breath_margin = 0.8
        trans_duration = 0.45
        
        # 预估镜头容量，严格控制单镜头在 3.0s~4.8s 黄金呼吸区间，消除图片静止冻结
        target_est = tts_duration + vo_breath_margin
        min_shot_dur = 3.0 if target_est >= 3.0 else max(0.5, target_est)
        max_shots = max(1, int(target_est / min_shot_dur))
        min_shots = max(1, math.ceil(target_est / 4.6))
        ideal_shots = max(min_shots, min(max_shots, round(target_est / 3.8)))

        # 准备主素材池：若素材不足则循环扩充分镜，保障镜头在 3.0s~4.8s 呼吸区间，杜绝单图静止冻结
        pool = list(deduped_materials)
        if len(pool) > max_shots:
            selected_materials = pool[:max_shots]
        elif len(pool) < min_shots and pool:
            selected_materials = []
            cycle_idx = 0
            while len(selected_materials) < ideal_shots:
                selected_materials.append(dict(pool[cycle_idx % len(pool)]))
                cycle_idx += 1
        else:
            selected_materials = pool

        N = len(selected_materials)

        M_seg = (1 if _has_cover else 0) + (1 if show_ending else 0) + N
        K_trans = 0 if M_seg <= 1 else (M_seg - 1)
        # 正片目标时长 = 口播时长 + 呼吸缓冲 + 所有转场重叠消耗时长
        scene_target_duration = tts_duration + vo_breath_margin + K_trans * trans_duration
        scenes = _allocate_flexible_scene_durations(
            selected_materials,
            scene_target_duration,
        )
        print(
            "[smart_mix · 弹性时长] "
            f"口播={tts_duration:.2f}s 气口缓冲={vo_breath_margin}s 主素材目标={scene_target_duration:.2f}s "
            f"分配={[(s['type'], round(s['duration'], 2), s.get('timing_mode')) for s in scenes]}",
            flush=True,
        )
            
        seg_list = []
        durations = []
        
        # 3. Prepend Cover if requested (多主题封面分流: policy/technique/market/experience/poster)
        _cover_prepended = False
        if _is_multitheme:
            _total_video_sec_sm = float((tts_duration or 0.0) + (_cover_dur_sec or 0.0) + (_ending_dur_sec if show_ending else 0.0))
            _cover_cfg = infer_dynamic_cover_config(
                _cover_type,
                title=cover_title,
                copywriting=row_copywriting,
                topic=row_topic,
                cover_number=cover_number,
                base_config=_cover_cfg,
                total_video_sec=_total_video_sec_sm,
            )
            try:
                if _ending_cache is not None:
                    _cover_cfg = _apply_bg_source_before_remotion(_cover_cfg, deduped_materials, is_policy=True)
                    theme_mp4 = _ending_cache.get_or_render_cover_by_type(_cover_type, _cover_cfg, duration_sec=_cover_dur_sec, width=width, height=height, fps=fps)
                    if theme_mp4 and Path(theme_mp4).exists():
                        cover_seg_path = temp_dir / "cover_seg.mp4"
                        _cmd = [FFMPEG_BIN, "-y", "-i", str(theme_mp4),
                                "-vf", f"scale={width}:{height},fps={fps}",
                                *_SEG_X264_ARGS,
                                "-pix_fmt", "yuv420p", "-an", "-t", f"{_cover_dur_sec:.2f}",
                                str(cover_seg_path)]
                        run_cmd_monitored(_cmd, capture_output=True)
                        if cover_seg_path.exists() and cover_seg_path.stat().st_size > 5000:
                            seg_list.append(cover_seg_path)
                            dur_actual = get_duration(cover_seg_path)
                            durations.append(dur_actual if dur_actual > 0.1 else _cover_dur_sec)
                            _cover_prepended = True
                            print(f"[smart_mix cover] 使用主题封面({_cover_type}) → {theme_mp4}")
            except Exception as _e:
                print(f"[smart_mix cover] 主题封面渲染失败，回退无封面：{_e}")

        if _use_poster_cover and not _cover_prepended:
            cover_seg_path = temp_dir / "cover_seg.mp4"
            try:
                if _ending_cache is not None:
                    _poster_cfg = infer_dynamic_cover_config(
                        "poster",
                        title=cover_title,
                        copywriting=row_copywriting,
                        topic=row_topic,
                        cover_number=cover_number,
                        base_config=_cover_cfg,
                        total_video_sec=_cover_dur_sec,
                    )
                    _poster_cfg = _apply_bg_source_before_remotion(_poster_cfg, deduped_materials, is_policy=False)
                    poster_mp4 = _ending_cache.get_or_render_cover(_poster_cfg, duration_sec=_cover_dur_sec, width=width, height=height, fps=fps)
                    if poster_mp4 and Path(poster_mp4).exists():
                        _cmd = [FFMPEG_BIN, "-y", "-i", str(poster_mp4),
                                "-vf", f"scale={width}:{height},fps={fps}",
                                *_SEG_X264_ARGS,
                                "-pix_fmt", "yuv420p", "-an", "-t", f"{_cover_dur_sec:.2f}",
                                str(cover_seg_path)]
                        run_cmd_monitored(_cmd, capture_output=True)
                        if cover_seg_path.exists() and cover_seg_path.stat().st_size > 5000:
                            seg_list.append(cover_seg_path)
                            dur_actual = get_duration(cover_seg_path)
                            durations.append(dur_actual if dur_actual > 0.1 else _cover_dur_sec)
                            _cover_prepended = True
                            print(f"[smart_mix cover] 使用 Remotion 招商海报封面 → {poster_mp4}")
            except Exception as _e:
                print(f"[smart_mix cover] 招商海报 Remotion 封面失败，回退 PIL 静态封面：{_e}")

        if _use_poster_cover and not _cover_prepended:
            cover_img_path = temp_dir / "cover_slide.jpg"
            _cbs = str(_cover_cfg.get("cover_bg_source") or "first_frame").strip().lower()
            _uploaded_bg = _cover_cfg.get("cover_bg_path") or ""
            if _cbs == "upload" and _uploaded_bg and Path(_uploaded_bg).exists():
                first_bg = _uploaded_bg
            elif _cbs == "none":
                first_bg = None
            else:
                first_bg = _prefer_cover_background(scenes)
            generate_cover_slide(cover_title, first_bg, logo_path, cover_img_path, cover_number=cover_number)
            
            cover_seg_path = temp_dir / "cover_seg.mp4"
            num_frames = int(_cover_dur_sec * fps)
            cmd = [
                FFMPEG_BIN, "-y", "-loop", "1", "-i", str(cover_img_path), "-i", str(empty_overlay),
                "-filter_complex",
                f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},zoompan=z='min(zoom+0.0008,1.08)':d={num_frames}:s={width}x{height}:fps={fps}[bg];[bg][1:v]overlay=0:0[v]",
                "-map", "[v]", "-t", f"{_cover_dur_sec:.2f}", *_SEG_X264_ARGS, "-pix_fmt", "yuv420p", "-an", str(cover_seg_path)
            ]
            run_cmd_monitored(cmd, capture_output=True)
            if cover_seg_path.exists() and cover_seg_path.stat().st_size > 1000:
                seg_list.append(cover_seg_path)
                dur_actual = get_duration(cover_seg_path)
                durations.append(dur_actual if dur_actual > 0.1 else _cover_dur_sec)

        # 4. Main scenes (compile raw backgrounds without subtitles)
        for i, scene in enumerate(scenes):
            seg_dur = scene["duration"]
            seg_path = temp_dir / f"mix_seg_{i:03d}.mp4"
            if scene["type"] == "image":
                num_frames = max(1, int(seg_dur * fps))
                # 自然运镜：轻微慢推/单方向平移，一个镜头内不反向、不循环缩放
                try:
                    import photo_motion_fx as _fx
                    _mo = os.getenv("MIX_PHOTO_MOTION", "").strip() or _photo_motion_style
                    _photo_filter = _fx.build_inline_photo_filter(
                        _mo, num_frames, width, height, fps,
                        seed=f"{scene.get('path', '')}:{i}",
                    )
                except Exception:
                    _photo_filter = (
                        f"scale={width * 2}:{height * 2}:force_original_aspect_ratio=increase,"
                        f"crop={width * 2}:{height * 2},"
                        f"zoompan=z='1+0.08*on/{max(num_frames - 1, 1)}':"
                        f"d={num_frames}:s={width}x{height}:fps={fps},setsar=1"
                    )
                cmd = [
                    FFMPEG_BIN, "-y", "-loop", "1", "-i", str(scene["path"]),
                    "-filter_complex",
                    f"[0:v]{_photo_filter}[v]",
                    "-map", "[v]", "-t", f"{seg_dur:.2f}", *_SEG_X264_ARGS, "-pix_fmt", "yuv420p", "-an", str(seg_path)
                ]
            else:
                v_dur = get_duration(scene["path"])
                unused_head_dur = 0.0
                unused_tail_dur = 0.0
                unused_tail_start = 0.0
                if v_dur > seg_dur:
                    # 使用模块顶层 random；函数内 import random 会导致下方 SFX 段 UnboundLocalError
                    start = random.uniform(0, max(0.0, v_dur - seg_dur))
                    vf = build_video_canvas_filter(
                        src_path=scene["path"],
                        target_w=width,
                        target_h=height,
                        fps=fps,
                        pts_expr="PTS-STARTPTS",
                        output_tag="v",
                    )
                    cmd = [
                        FFMPEG_BIN, "-y", "-ss", f"{start:.2f}", "-t", f"{seg_dur:.2f}", "-i", str(scene["path"]),
                        "-filter_complex", vf,
                        "-map", "[v]", "-t", f"{seg_dur:.2f}", *_SEG_X264_ARGS, "-pix_fmt", "yuv420p", "-an", str(seg_path)
                    ]
                    unused_head_dur = start
                    unused_tail_start = start + seg_dur
                    unused_tail_dur = max(0.0, v_dur - unused_tail_start)
                else:
                    # 短视频只允许有限慢放；超出慢放容量后保持末帧，禁止无限循环。
                    playback_rate = max(0.85, min(1.25, float(scene.get("playback_rate") or 1.0)))
                    slowed_duration = v_dur / playback_rate if v_dur > 0.1 else seg_dur
                    hold_duration = max(0.0, seg_dur - slowed_duration)
                    extra = f",tpad=stop_mode=clone:stop_duration={hold_duration:.3f}" if hold_duration > 0.04 else ""
                    vf = build_video_canvas_filter(
                        src_path=scene["path"],
                        target_w=width,
                        target_h=height,
                        fps=fps,
                        pts_expr=f"(PTS-STARTPTS)/{playback_rate:.6f}",
                        extra_filter=extra,
                        output_tag="v",
                    )
                    cmd = [
                        FFMPEG_BIN, "-y", "-i", str(scene["path"]),
                        "-filter_complex", vf,
                        "-map", "[v]", "-t", f"{seg_dur:.2f}", *_SEG_X264_ARGS, "-pix_fmt", "yuv420p", "-an", str(seg_path)
                    ]
            r = run_cmd_monitored(cmd, capture_output=True, text=True)
            if r.returncode != 0:
                print(f"❌ [smart_mix] segment {i} failed: {r.stderr[-800:]}")
            if seg_path.exists() and seg_path.stat().st_size > 1000:
                seg_list.append(seg_path)
                dur_actual = get_duration(seg_path)
                durations.append(dur_actual if dur_actual > 0.1 else seg_dur)

                # 【辉哥最新铁律 2026-10-24】：立即跑一轮不再保留切片素材；仅显式开启 archive_unused_slices 时才归档
                if archive_unused_slices and scene["type"] == "video":
                    if unused_head_dur >= 3.8:
                        _schedule_archive_unused_video_slice(scene["path"], 0.0, unused_head_dur, "head")
                    if unused_tail_dur >= 3.8:
                        _schedule_archive_unused_video_slice(scene["path"], unused_tail_start, unused_tail_dur, "tail")

        # 5. Append Ending if requested
        if show_ending:
            ending_seg_path = temp_dir / "ending_seg.mp4"
            used_remotion = False

            # 方案A：优先复用 Remotion 缓存 mp4（支持全多主题片尾）
            if _ending_cache is not None and not _ending_force_static:
                try:
                    config_for_cache = _cover_cfg
                    _etype = str(config_for_cache.get("ending_type") or "remotion").lower()
                    cached = _ending_cache.get_or_render_ending_by_type(
                        _etype,
                        config_for_cache,
                        duration_sec=_ending_dur_sec,
                        width=width,
                        height=height,
                        fps=fps,
                    )
                    if cached and cached.exists():
                        shutil.copyfile(str(cached), str(ending_seg_path))
                        used_remotion = True
                except Exception as e:
                    print(f"⚠️ Remotion 片尾缓存失败，回退 PIL: {e}")

            if not used_remotion:
                ending_img_path = temp_dir / "ending_slide.jpg"
                generate_ending_slide(logo_path, ending_img_path)
                num_frames = int(_ending_dur_sec * fps)
                cmd = [
                    FFMPEG_BIN, "-y", "-loop", "1", "-i", str(ending_img_path), "-i", str(empty_overlay),
                    "-filter_complex",
                    f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},zoompan=z='min(zoom+0.0008,1.08)':d={num_frames}:s={width}x{height}:fps={fps}[bg];[bg][1:v]overlay=0:0[v]",
                    "-map", "[v]", "-t", f"{_ending_dur_sec:.2f}", *_SEG_X264_ARGS, "-pix_fmt", "yuv420p", "-an", str(ending_seg_path)
                ]
                run_cmd_monitored(cmd, capture_output=True)

            if ending_seg_path.exists() and ending_seg_path.stat().st_size > 1000:
                seg_list.append(ending_seg_path)
                dur_actual = get_duration(ending_seg_path)
                durations.append(dur_actual if dur_actual > 0.1 else _ending_dur_sec)

        if not seg_list:
            return False

        # 6. Build subtitle overlay specs from asset timestamps (already precise from VTT)
        cover_delay = _cover_dur_sec  # v10.9
        sub_specs = []
        for idx, asset in enumerate(assets):
            sub_specs.append({
                "path": asset["path"],
                "start": asset.get("sub_start", 0.0) + cover_delay,
                "end": asset.get("sub_end", asset.get("sub_start", 0.0) + asset["duration"]) + cover_delay
            })

        # 7. Build final ffmpeg command with video concat and precise subtitle overlays
        cmd = [FFMPEG_BIN, "-y"]
        for s in seg_list:
            cmd += ["-i", str(s)]
        for spec in sub_specs:
            cmd += ["-i", str(spec["path"])]
            
        has_tts = audio_path and Path(audio_path).exists()
        has_bgm = bgm_path and Path(bgm_path).exists()
        ending_audio_path = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts/assets/ending_audio.wav")
        has_ending_audio = show_ending and ending_audio_path.exists()
        
        config = _cover_cfg if isinstance(_cover_cfg, dict) else load_cover_outro_config()
        c_title = (cover_title or "").strip() or config.get("cover_title") or ""
        # 多主题模式（policy / technique / market / experience）或常规带标题
        has_top_header = bool(config.get("playback_header_enabled", True) and (c_title or _is_multitheme))

        sub_specs_start_idx = len(seg_list)
        top_header_idx = sub_specs_start_idx + len(sub_specs)

        if has_top_header:
            top_header_path = temp_dir / "top_header.png"
            _total_video_sec_header = float((tts_duration or 0.0) + (_cover_dur_sec or 0.0) + (_ending_dur_sec if show_ending else 0.0))
            generate_multitheme_top_header_overlay(
                _cover_type,
                config,
                top_header_path,
                cover_title=cover_title or c_title,
                copywriting=row_copywriting or "",
                topic=row_topic or "",
                cover_number=cover_number or "",
                total_video_sec=_total_video_sec_header,
            )
            cmd += ["-loop", "1", "-i", str(top_header_path)]

        try:
            inline_cta_seconds = float(config.get("inline_cta_seconds", 0.0) or 0.0)
        except (TypeError, ValueError):
            inline_cta_seconds = 0.0
        inline_cta_seconds = max(0.0, min(3.0, inline_cta_seconds))
        has_inline_cta = inline_cta_seconds > 0 and bool(str(row_copywriting or "").strip())
        cta_idx = top_header_idx + (1 if has_top_header else 0)
        if has_inline_cta:
            cta_path = temp_dir / "inline_cta.png"
            generate_inline_cta_overlay(infer_inline_cta(row_copywriting), cta_path, width=width, height=height)
            cmd += ["-loop", "1", "-i", str(cta_path)]
        
        has_watermark = bool(config.get("watermark_enabled", False))
        watermark_idx = cta_idx + (1 if has_inline_cta else 0)
        if has_watermark:
            watermark_path = temp_dir / "watermark_overlay.png"
            generate_watermark_overlay(
                watermark_path,
                width,
                height,
                text=config.get("watermark_text"),
                count=config.get("watermark_count"),
                opacity=config.get("watermark_opacity"),
                layout=config.get("watermark_layout"),
            )
            cmd += ["-loop", "1", "-i", str(watermark_path)]

        tts_idx = watermark_idx + (1 if has_watermark else 0)
        bgm_idx = tts_idx + (1 if has_tts else 0)
        ending_audio_idx = bgm_idx + (1 if has_bgm else 0)
        
        if has_tts:
            cmd += ["-i", str(audio_path)]
        if has_bgm:
            cmd += ["-stream_loop", "-1", "-i", str(bgm_path)]
        if has_ending_audio:
            cmd += ["-i", str(ending_audio_path)]

        # === RANDOM SFX (音效随机化) ===
        sfx_cfg = api_sfx.get_sfx_config_from_env()
        effective_sfx_volume = sfx_volume if sfx_volume is not None else sfx_cfg.get("volume", 0.18)
        effective_prob = sfx_probability if sfx_probability is not None else sfx_cfg.get("probability", 0.65)
        sfx_files = []
        sfx_input_indices = []
        if sfx_list is None and sfx_cfg.get("enabled", True):
            num_transitions = max(0, len(seg_list) - 1)
            # 支持情绪匹配：如果有文案则用情绪偏好挑选 SFX
            sfx_list = api_sfx.pick_sfx_for_transitions(
                num_transitions,
                probability=effective_prob,
                content_text=(row_copywriting or "")
            )
        sfx_base_idx = (ending_audio_idx + 1) if has_ending_audio else (bgm_idx + 1 if has_bgm else (tts_idx + 1 if has_tts else 0))
        sfx_idx = sfx_base_idx
        for sp in (sfx_list or []):
            if sp and Path(sp).exists():
                cmd += ["-i", str(sp)]
                sfx_files.append(str(sp))
                sfx_input_indices.append(sfx_idx)
                sfx_idx += 1
            else:
                sfx_files.append(None)
                sfx_input_indices.append(None)

        fc = []
        # Concat videos using xfade transition cascade
        trans_duration = 0.45
        if len(seg_list) == 1:
            fc.append("[0:v]settb=AVTB,fps=25,format=yuv420p[base_v]")
        else:
            # v10.13【辉哥硬要求】xfade 时基归一：见 build_final_video 同类修复
            for _i in range(len(seg_list)):
                fc.append(f"[{_i}:v]settb=AVTB,fps=25,format=yuv420p[v_n{_i}]")
            current_source = "[v_n0]"
            accumulated_dur = durations[0]
            for idx in range(1, len(seg_list)):
                trans_code = api_transitions.normalize_transition_code(
                    transitions[idx - 1] if (transitions and idx - 1 < len(transitions)) else "fade"
                )
                
                offset = accumulated_dur - trans_duration
                if offset < 0:
                    offset = 0
                
                next_source = "[base_v]" if idx == len(seg_list) - 1 else f"[v_trans_{idx}]"
                fc.append(f"{current_source}[v_n{idx}]xfade=transition={trans_code}:duration={trans_duration}:offset={offset:.2f}{next_source}")
                
                current_source = next_source
                accumulated_dur = accumulated_dur + durations[idx] - trans_duration
        
        total_duration = max(1.0, sum(durations) - max(0, len(seg_list) - 1) * trans_duration)
        cover_delay = _cover_dur_sec if _has_cover else 0.0
        # 🛡️ 辉哥铁律：口播安全边界水闸。正片必须完整容纳口播并在结尾预留至少 0.4s 缓冲，绝不容许片尾抢跑或压盖！
        tts_safe_end = cover_delay + tts_duration + 0.40
        if show_ending:
            main_end_time = max(0.0, total_duration - durations[-1])
            # 若转场重叠导致正片偏短，强制将片尾切入点推后至口播安全结束之后，并同频补充总时长！
            if main_end_time < tts_safe_end:
                shift_delta = tts_safe_end - main_end_time
                main_end_time = tts_safe_end
                total_duration += shift_delta
        else:
            main_end_time = max(total_duration, tts_safe_end)
            if total_duration < main_end_time:
                total_duration = main_end_time

        current_v = "base_v"
        if has_top_header:
            # 黄金4秒抓人：顶栏标题与红色印章在开篇抓住痛点，随后平滑渐隐淡出，全屏展示实勘画面
            header_dur = float(config.get("playback_header_duration") or 0.0)
            header_fade = bool(config.get("playback_header_fade", False))
            if header_dur > 0:
                header_end = min(main_end_time, cover_delay + header_dur)
                if header_fade and header_end > cover_delay:
                    fade_dur = min(0.5, max(0.1, (header_end - cover_delay) * 0.2))
                    fade_start = max(cover_delay, header_end - fade_dur)
                    fc.append(f"[{top_header_idx}:v]format=rgba,fade=t=out:st={fade_start:.2f}:d={fade_dur:.2f}:alpha=1[v_header_faded]")
                    fc.append(f"[{current_v}][v_header_faded]overlay=0:0:enable='between(t,{cover_delay:.2f},{header_end:.2f})'[v_header]")
                else:
                    fc.append(f"[{current_v}][{top_header_idx}:v]overlay=0:0:enable='between(t,{cover_delay:.2f},{header_end:.2f})'[v_header]")
            else:
                fc.append(f"[{current_v}][{top_header_idx}:v]overlay=0:0:enable='between(t,{cover_delay:.2f},{main_end_time:.2f})'[v_header]")
            current_v = "v_header"
            
        # Overlay subtitles at precise timings (严禁字幕跨入片尾)
        for idx, spec in enumerate(sub_specs):
            sub_input_idx = len(seg_list) + idx
            next_v = f"v_sub_{idx}"
            sub_end = min(spec['end'], main_end_time) if show_ending else spec['end']
            if sub_end > spec['start']:
                fc.append(f"[{current_v}][{sub_input_idx}:v]overlay=0:0:enable='between(t,{spec['start']:.2f},{sub_end:.2f})'[{next_v}]")
                current_v = next_v

        if has_inline_cta:
            cta_start = max(_cover_dur_sec, main_end_time - inline_cta_seconds)
            fc.append(f"[{current_v}][{cta_idx}:v]overlay=0:0:enable='between(t,{cta_start:.2f},{main_end_time:.2f})'[v_cta]")
            current_v = "v_cta"
        
        if has_watermark:
            watermark_start = _cover_dur_sec if _has_cover else 0.0
            fc.append(f"[{current_v}][{watermark_idx}:v]overlay=0:0:enable='between(t,{watermark_start:.2f},{main_end_time:.2f})'[v_wm]")
            current_v = "v_wm"
            
        # Build audio streams
        mix_inputs = []
        if has_tts:
            if _has_cover:  # v10.9
                _delay_ms = int(_cover_dur_sec * 1000)
                fc.append(f"[{tts_idx}:a]adelay={_delay_ms}|{_delay_ms},volume={tts_volume:.2f}[tts]")
            else:
                fc.append(f"[{tts_idx}:a]volume={tts_volume:.2f}[tts]")
            mix_inputs.append("[tts]")
            
        if has_ending_audio:
            # 片尾音效从片尾 xfade 起点同步进入；绝不能早于 main_end_time，严禁压盖口播！
            ending_start_time = max(main_end_time, total_duration - durations[-1])
            ending_delay_ms = int(ending_start_time * 1000)
            ending_audio_duration = max(0.1, get_duration(ending_audio_path))
            ending_target_duration = max(0.1, durations[-1] - 0.06)
            ending_tempo = _atempo_chain(ending_audio_duration / ending_target_duration)
            fc.append(
                f"[{ending_audio_idx}:a]atrim=0:{ending_audio_duration:.3f},asetpts=PTS-STARTPTS,"
                f"{ending_tempo},atrim=0:{ending_target_duration:.3f},"
                f"adelay={ending_delay_ms}|{ending_delay_ms},volume=1.0[ending_a]"
            )
            mix_inputs.append("[ending_a]")
            
        if has_bgm:
            fc.append(f"[{bgm_idx}:a]atrim=0:{total_duration:.2f},asetpts=PTS-STARTPTS,volume={bgm_volume:.2f}[bgm]")
            
        audio_label = _append_audio_mix_filters(fc, mix_inputs, bool(has_bgm))

        # === 随机音效 (SFX) 混入：按转场时机低音量触发 ===
        sfx_mix_labels = []
        if sfx_files and any(sfx_files):
            # 粗略计算转场时间点（与 xfade 逻辑一致）
            trans_dur = 0.45
            acc = durations[0] if durations else 3.0
            trans_offsets = []
            for i in range(1, len(durations)):
                off = acc - trans_dur
                trans_offsets.append(max(0, off))
                acc += durations[i] - trans_dur

            for s_i, (sfx_path, sfx_in_idx) in enumerate(zip(sfx_files, sfx_input_indices)):
                if not sfx_path or sfx_in_idx is None:
                    continue
                # 选择一个转场时机（循环或随机）
                if trans_offsets:
                    base_off = trans_offsets[s_i % len(trans_offsets)]
                    # 轻微随机偏移，避免机械感
                    jitter = random.uniform(-0.08, 0.12)
                    off_ms = int((base_off + jitter) * 1000)
                else:
                    off_ms = int((3.5 + s_i * 2.8) * 1000)

                label = f"[sfx_{s_i}]"
                # 使用可配置音量 + 短促 + 轻微淡出
                fc.append(f"[{sfx_in_idx}:a]adelay={off_ms}|{off_ms},volume={effective_sfx_volume:.3f},afade=t=out:st=0.05:d=0.25{label}")
                sfx_mix_labels.append(label)

            if sfx_mix_labels and audio_label:
                # 把所有 sfx 跟主音频混合
                all_sfx = "".join(sfx_mix_labels)
                fc.append(_build_amix_filter([audio_label, *sfx_mix_labels], "sfx_final", duration="longest"))
                audio_label = "[sfx_final]"

        if audio_label:
            # 固定增益叠加后只做峰值保护，不做随时间变化的自动增益。
            fc.append(f"{audio_label}alimiter=limit=0.95:attack=5:release=50[audio_stable]")
            audio_label = "[audio_stable]"

        if fc:
            cmd += ["-filter_complex", ";".join(fc)]
            cmd += ["-map", f"[{current_v}]"]
        else:
            cmd += ["-map", "0:v"]
            
        if audio_label:
            cmd += ["-map", audio_label, "-c:a", "aac", "-b:a", "320k"]
        else:
            cmd += ["-an"]
            
        cmd += ["-t", f"{total_duration:.2f}", *_FINAL_X264_ARGS, str(final_path)]
        r = run_cmd_monitored(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            print(f"❌ [smart_mix] assemble failed: {r.stderr[-1200:]}")
        return final_path.exists() and final_path.stat().st_size > 1000
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


# =====================================================================
# 🎥 芋灵辉 · 批量去水印底层控制接口与 ComfyUI 队列清洗（P4 重构）
# =====================================================================

def get_batch_wm_status():
    """获取批量去水印任务运行状态和进度明细"""
    from datetime import datetime
    import subprocess
    import json
    import urllib.request
    
    in_dir = Path.home() / "ComfyUI/input/去水印待处理"
    out_dir = Path.home() / "ComfyUI/output/去水印完成"

    in_count = 0
    pending_names = set()
    if in_dir.exists():
        for f in in_dir.glob("*.mp4"):
            if not f.name.startswith("_"):
                in_count += 1
                pending_names.add(f.stem)
    
    done_subdir = in_dir / "已处理"
    if done_subdir.exists():
        for f in done_subdir.glob("*.mp4"):
            pending_names.add(f.stem)

    finished = []
    if out_dir.exists():
        for f in out_dir.glob("*_去水印.mp4"):
            stem = f.stem.replace("_去水印", "")
            if stem in pending_names:
                stat = f.stat()
                finished.append({
                    "name": f.name,
                    "path": str(f),
                    "size": f"{stat.st_size / 1024 / 1024:.1f} MB",
                    "time": datetime.fromtimestamp(stat.st_mtime).strftime("%m-%d %H:%M"),
                    "mtime": stat.st_mtime
                })
    finished.sort(key=lambda x: x['mtime'], reverse=True)

    is_running = False
    current_video = ""
    try:
        pgrep = subprocess.run(["pgrep", "-f", "batch_remove.py"], capture_output=True, text=True)
        if pgrep.stdout.strip():
            is_running = True
            temp_dirs = list(in_dir.glob("_temp_*"))
            if temp_dirs:
                current_video = temp_dirs[0].name.replace("_temp_", "")
        else:
            # 检查 ComfyUI 队列
            try:
                with urllib.request.urlopen("http://127.0.0.1:8188/queue", timeout=2) as res:
                    queue_data = json.loads(res.read().decode())
                    running = queue_data.get("queue_running", [])
                    pending = queue_data.get("queue_pending", [])
                    
                    for task in running:
                        if len(task) >= 3:
                            nodes = task[2] if isinstance(task[2], dict) else {}
                            for node_id, node_info in nodes.items():
                                inputs = node_info.get("inputs", {})
                                if "video" in inputs:
                                    video_val = inputs["video"]
                                    if isinstance(video_val, str) and video_val.startswith("_batch_"):
                                        is_running = True
                                        current_video = video_val.replace("_batch_", "")
                                        break
                        
                    if not is_running:
                        for task in pending:
                            if len(task) >= 3:
                                nodes = task[2] if isinstance(task[2], dict) else {}
                                for node_id, node_info in nodes.items():
                                    inputs = node_info.get("inputs", {})
                                    if "video" in inputs:
                                        video_val = inputs["video"]
                                        if isinstance(video_val, str) and video_val.startswith("_batch_"):
                                            is_running = True
                                            current_video = f"排队中: {video_val.replace('_batch_', '')}"
                                            break
            except Exception:
                pass
    except Exception as e:
        import traceback
        traceback.print_exc()

    return {
        "success": True,
        "input_count": in_count,
        "output_count": len(finished),
        "finished_videos": finished[:20],
        "is_running": is_running,
        "current_video": current_video
    }


def start_batch_wm(ratio="16:9"):
    """拉起 ComfyUI 批量去水印异步脚本进程"""
    import sys
    import subprocess
    script_path = Path.home() / "ComfyUI/user/default/workflows/三农视频生产套件/batch_remove.py"
    if not script_path.exists():
        return {"success": False, "error": f"去水印核心工作流脚本不存在: {script_path}"}
        
    pgrep = subprocess.run(["pgrep", "-f", "batch_remove.py"], capture_output=True, text=True)
    if pgrep.stdout.strip():
        return {"success": True, "message": "批量去水印正在后台处理中..."}
        
    log_file_path = Path.home() / ".openclaw/skills/find-agri-info-workflow/scripts/batch_process.log"
    log_file_path.parent.mkdir(parents=True, exist_ok=True)
    
    try:
        log_file = open(str(log_file_path), "a")
        subprocess.Popen([sys.executable, str(script_path), "--ratio", ratio], stdout=log_file, stderr=log_file)
        return {"success": True, "message": f"去水印批量任务已拉起 ({ratio})，后台运行中。"}
    except Exception as e:
        return {"success": False, "error": f"拉起去水印进程失败: {e}"}


def stop_batch_wm():
    """终止批量去水印进程，并强力清理 ComfyUI 队列与垃圾临时文件"""
    import subprocess
    import json
    import shutil
    import urllib.request
    
    try:
        # 1. 强杀 batch_remove 进程
        subprocess.run(["pkill", "-9", "-f", "batch_remove.py"], capture_output=True)
        time.sleep(0.3)

        COMFYUI_URL = "http://127.0.0.1:8188"
        # 2. 中断 ComfyUI 任务
        try:
            req_interrupt = urllib.request.Request(f"{COMFYUI_URL}/interrupt", data=b"", method="POST")
            with urllib.request.urlopen(req_interrupt, timeout=2) as resp:
                resp.read()
        except Exception as e:
            print(f"Failed to interrupt ComfyUI: {e}")

        # 3. 清理 ComfyUI 任务队列
        try:
            payload = json.dumps({"clear": True}).encode('utf-8')
            req_clear = urllib.request.Request(f"{COMFYUI_URL}/queue", data=payload, headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req_clear, timeout=2) as resp:
                resp.read()
        except Exception as e:
            print(f"Failed to clear ComfyUI queue: {e}")

        # 4. 清理临时切片目录
        in_dir = Path.home() / "ComfyUI/input/去水印待处理"
        if in_dir.exists():
            for temp_dir in in_dir.glob("_temp_*"):
                if temp_dir.is_dir():
                    try:
                        shutil.rmtree(temp_dir)
                    except Exception:
                        pass

        # 5. 清理 input 的 _batch_ 临时前缀视频
        comfy_input = Path.home() / "ComfyUI/input"
        if comfy_input.exists():
            for f in comfy_input.glob("_batch_*"):
                try:
                    f.unlink()
                except Exception:
                    pass

        return {"success": True, "message": "已成功停止批量去水印任务并清理环境。"}
    except Exception as ex:
        return {"success": False, "error": str(ex)}

import json, os, subprocess, tempfile, base64, urllib.request
from pathlib import Path

def visual_quality_gatekeep(video_path: Path) -> dict:
    """
    Extracts frames from the video and calls a Vision LLM to score the visual quality,
    enforcing the First 3 Seconds / 60 frames quality gate (sky area <= 25%, bold text/subject start),
    and detecting AI gibberish, sensitive content, or missing policy sources.
    """
    if not video_path or not os.path.exists(video_path):
        return {"success": False, "score": 0, "error": "视频文件不存在"}

    try:
        # Extract 4 frames:
        # Frame 0: Hook frame at ~0.8s (frames 24-60) for First 3 seconds / 60 frames gate
        # Frames 1, 2, 3: at 25%, 50%, 85%
        duration_cmd = [FFPROBE_BIN, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)]
        duration_str = subprocess.check_output(duration_cmd, text=True).strip()
        duration = float(duration_str)

        frames_b64 = []
        with tempfile.TemporaryDirectory() as td:
            # 关键时间点：前3秒钩子帧(0.8s) + 视频三段关键帧
            hook_ts = min(0.8, max(0.1, duration * 0.05))
            time_points = [hook_ts, max(1.5, duration * 0.25), max(3.0, duration * 0.50), max(5.0, duration * 0.85)]
            for idx, ts in enumerate(time_points):
                out_img = os.path.join(td, f"frame_{idx}.jpg")
                actual_ts = min(max(0.0, ts), max(0.0, duration - 0.2))
                subprocess.check_call([FFMPEG_BIN, "-y", "-ss", str(actual_ts), "-autorotate", "-i", str(video_path), "-vframes", "1", "-q:v", "2", out_img], stderr=subprocess.DEVNULL)
                if os.path.exists(out_img):
                    with open(out_img, "rb") as f:
                        frames_b64.append(base64.b64encode(f.read()).decode("utf-8"))

        if not frames_b64:
            return {"success": False, "score": 0, "error": "视频抽帧失败"}

        # Use the 5-layer evaluator from api_intelligence
        import api_intelligence
        eval_result = api_intelligence.evaluate_visual_quality(frames_b64, "")

        return eval_result
            
    except Exception as e:
        import traceback
        traceback.print_exc()
        return {"success": False, "score": 0, "error": f"视觉门禁异常: {e}"}
