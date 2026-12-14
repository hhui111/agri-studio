#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
knowledge_video_builder.py — 农业知识型长视频专业合成引擎 (Route B 生产级实现)

【核心定位】
针对农业知识合集系列（KNOWLEDGE_COLLECTION_SERIES 5大合集）与 AI 选题四维矩阵（AI_TOPIC_SERIES_MATRIX 4大维度），
提供工业级、广播级（1080x1920 竖屏 9:16, 30fps）全自动化合成能力。

【技术架构与质检标准】
1. 视觉底座：
   - 彻底修复 Pillow 半透明通道冲孔缺陷（改用实心 Slate-800 与 Slate-900 磨砂深色底板，零背景掏空）；
   - 纯文字色块标牌（「权威依据」「工程标杆」「真实账本」「合规红线」「核算资料」），零 Emoji；
   - 顶部常驻权威背书条，动态渲染国家标准（GB/T、NY/T、部委公文）；
   - 四套分段干货数据浮层卡片，精准对齐语音叙事节点；
2. 语音与字幕：
   - 支持 Edge-TTS 异步语音生成与离线语音缓存双水闸；
   - 标点二次切分（12~14 字安全短句），居中安全区（x=540, y=1520），高亮描边大字，零两端出屏；
3. 实景素材调度：
   - 智能扫描与调度三大素材库真实高画质实景（农田航拍、现代化温室施工、排灌水利、农机作业）；
   - 自动按语音总时长切分拼接为竖屏统一帧率基底；
4. 音频双轨混音：
   - 人声口播轨 (volume=1.0) + 背景音乐轨 (BGM volume=0.12, 智能避让 Ducking -18dB ~ -22dB)。
"""

import storage_paths
import os
import re
import sys
import json
import time
import shutil
import asyncio
import subprocess
import logging
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple, Callable
from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger("knowledge_video_builder")

# 基础路径配置
STUDIO_DIR = Path(__file__).resolve().parent
STOCK_DIR = storage_paths.STOCK_MATRIX_ROOT
# 【方案A严格执行】：路径B严格限定100%纯三大素材库（Pexels / Pixabay），彻底封禁任何本地地块储备资产混入
BGM_DIR = Path("/path/to/home/LivePortrait/materials/bgm")
VOICE_CACHE_DIR = STUDIO_DIR / "assets" / "voice_cache"
OUTPUT_DIR = STUDIO_DIR / "output" / "knowledge_videos"
STATIC_DIR = STUDIO_DIR / "web" / "static" / "knowledge_videos"
ATTACHMENTS_DIR = STUDIO_DIR / "output" / "knowledge_attachments"
MATRIX_COVER_DIR = storage_paths.MATRIX_COVER_DIR

# 杜绝张冠李戴：彻底封禁非农及异域干扰素材（骆驼、火烈鸟、大洋货轮、欧元、风车、别墅、城市出租车、外国奶酪超市、法律书籍、废弃棚屋路标等）
BANNED_STOCK_KEYWORDS = [
    "camel", "flamingo", "ship", "cargo", "euro", "currency", "windmill", "villa", "pool", "office",
    "taxi", "traffic", "city", "car", "cheese", "supermarket", "grocery", "shopping", "lawyer", "attorney",
    "court", "regulation", "street", "road", "sign", "turkey", "france", "night", "hike", "hiking",
    "abandoned", "derelict", "decay", "shed"
]


def is_valid_agri_media(p: Path) -> bool:
    """严格杜绝张冠李戴：彻底封禁非农及异域干扰素材，双重检查文件名及关联元数据。"""
    name_lower = p.name.lower()
    if any(bw in name_lower for bw in BANNED_STOCK_KEYWORDS):
        return False
    jf = p.with_suffix(".json")
    if jf.exists():
        try:
            meta = json.loads(jf.read_text(encoding="utf-8"))
            native_title = str(meta.get("native_title", "")).lower()
            if any(bw in native_title for bw in BANNED_STOCK_KEYWORDS):
                return False
        except Exception:
            pass
    return True

DATA_DIR = STUDIO_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
KNOWLEDGE_USED_STOCK_LEDGER_PATH = DATA_DIR / "knowledge_used_stock_ledger.json"

_KNOWLEDGE_USED_LEDGER_CACHE: Optional[Dict[str, Any]] = None

def load_knowledge_used_stock_ledger() -> Dict[str, Any]:
    """读取或初始化路径B知识视频三大素材库全局已用台账（严格排他·终身不复用）。"""
    global _KNOWLEDGE_USED_LEDGER_CACHE
    if _KNOWLEDGE_USED_LEDGER_CACHE is not None:
        return _KNOWLEDGE_USED_LEDGER_CACHE
    ledger = {
        "version": "1.0.0",
        "description": "路径B工业级知识视频三大素材库全局已用台账（严格排他·终身不复用）",
        "last_updated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "used_paths": [],
        "used_filenames": [],
        "used_hashes": [],
        "records": []
    }
    if KNOWLEDGE_USED_STOCK_LEDGER_PATH.exists():
        try:
            data = json.loads(KNOWLEDGE_USED_STOCK_LEDGER_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                ledger["used_paths"] = list(data.get("used_paths") or [])
                ledger["used_filenames"] = list(data.get("used_filenames") or [])
                ledger["used_hashes"] = list(data.get("used_hashes") or [])
                ledger["records"] = list(data.get("records") or [])
        except Exception as e:
            logger.warning(f"读取路径B素材去重账本异常: {e}")
    _KNOWLEDGE_USED_LEDGER_CACHE = ledger
    return ledger

def save_knowledge_used_stock_ledger(ledger: Dict[str, Any]) -> None:
    """持久化保存路径B知识视频素材已用台账。"""
    global _KNOWLEDGE_USED_LEDGER_CACHE
    ledger["last_updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
    _KNOWLEDGE_USED_LEDGER_CACHE = ledger
    try:
        KNOWLEDGE_USED_STOCK_LEDGER_PATH.write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        logger.error(f"保存路径B素材去重账本失败: {e}")

def is_knowledge_stock_asset_used(media_path: Any) -> bool:
    """
    【辉哥绝对去重铁律】：
    判断三大素材库中的某个素材是否已经被使用过。
    只要被路径B知识视频（或全局素材库）使用过一次，绝对终身排他，不可再次复用！
    """
    try:
        p = Path(media_path).resolve()
    except Exception:
        return False
    fname = p.name
    fname_lower = fname.lower()
    p_str = str(p)

    ledger = load_knowledge_used_stock_ledger()
    used_filenames = set(f.lower() for f in (ledger.get("used_filenames") or []))
    if fname_lower in used_filenames:
        return True

    used_paths = set(ledger.get("used_paths") or [])
    if p_str in used_paths:
        return True

    # 跨模块排他：联动 stock_materials 全局核销账本与已用账本判定
    try:
        import stock_materials
        if stock_materials.is_stock_asset_written_off(file_path=p_str):
            return True
        if stock_materials.is_stock_asset_used(file_path=p_str, for_online_download=False):
            return True
    except Exception:
        pass

    return False

def record_knowledge_used_stock_assets(
    clips: List[Tuple[Path, float, float]],
    topic_info: Optional[Dict[str, Any]] = None,
    output_video: Optional[Path] = None
) -> int:
    """
    【辉哥素材防重闭环】：
    在成片生成成功后，将本次使用的全部独立素材（视频和图片）持久化写入已使用台账。
    """
    if not clips:
        return 0
    import hashlib
    ledger = load_knowledge_used_stock_ledger()
    used_paths = set(ledger.get("used_paths") or [])
    used_filenames = set(ledger.get("used_filenames") or [])
    used_hashes = set(ledger.get("used_hashes") or [])

    new_assets = []
    recorded_count = 0
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")

    unique_paths = list(dict.fromkeys([Path(c[0]).resolve() for c in clips]))
    for p in unique_paths:
        if not p.is_file():
            continue
        p_str = str(p)
        fname = p.name
        sha = ""
        try:
            h = hashlib.sha256()
            with open(p, "rb") as f:
                while chunk := f.read(65536):
                    h.update(chunk)
            sha = h.hexdigest()
        except Exception:
            pass

        used_paths.add(p_str)
        used_filenames.add(fname)
        if sha:
            used_hashes.add(sha)

        new_assets.append({
            "file_name": fname,
            "file_path": p_str,
            "sha256": sha,
            "size_bytes": p.stat().st_size if p.exists() else 0,
            "type": "image" if p.suffix.lower() in [".jpg", ".jpeg", ".png"] else "video"
        })
        recorded_count += 1

        # 同时通知 stock_materials 注册已用
        try:
            import stock_materials
            stock_materials.register_used_stock_asset(
                url="",
                stock_id=fname,
                file_path=p_str,
                media_type="image" if p.suffix.lower() in [".jpg", ".jpeg", ".png"] else "video",
                title=(topic_info or {}).get("title", "")
            )
        except Exception:
            pass

    record_entry = {
        "used_at": now_str,
        "video_path": str(output_video.resolve()) if output_video else "",
        "video_name": output_video.name if output_video else "",
        "series_id": (topic_info or {}).get("series_id", ""),
        "series_title": (topic_info or {}).get("series_title", ""),
        "episode_index": (topic_info or {}).get("episode_index", 1),
        "title": (topic_info or {}).get("title", ""),
        "assets_count": len(new_assets),
        "assets": new_assets
    }
    ledger["records"] = ledger.get("records", []) + [record_entry]
    ledger["used_paths"] = list(used_paths)
    ledger["used_filenames"] = list(used_filenames)
    ledger["used_hashes"] = list(used_hashes)
    save_knowledge_used_stock_ledger(ledger)

    logger.info(f"🌾 [路径B素材防重] 成功登记 {recorded_count} 个素材至全局已用台账，永久不可再次复用！")
    return recorded_count


try:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    OUTPUT_DIR = Path("/tmp/agri_studio_knowledge_output")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
try:
    STATIC_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    STATIC_DIR = Path("/tmp/agri_studio_knowledge_static")
    STATIC_DIR.mkdir(parents=True, exist_ok=True)
try:
    VOICE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    VOICE_CACHE_DIR = Path("/tmp/agri_studio_voice_cache")
    VOICE_CACHE_DIR.mkdir(parents=True, exist_ok=True)

FFMPEG_BIN = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
FFPROBE_BIN = shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"
FONT_PATH = "/System/Library/Fonts/STHeiti Medium.ttc"
if not Path(FONT_PATH).exists():
    FONT_PATH = "/System/Library/Fonts/PingFang.ttc"


# ─────────────────────────────────────────────────────────────
# 一、标准卡片渲染器 (Solid Slate-800 & Slate-900，无冲孔、无Emoji)
# ─────────────────────────────────────────────────────────────

class KnowledgeCardRenderer:
    """专业数据浮层卡片渲染器（安全边距：宽度 930px，右侧预留 150px 避让互动栏，高度处于 [340, 1100] 安全视域）。"""

    def __init__(self, font_path: str = FONT_PATH):
        self.font_path = font_path
        # 针对 50+ 受众视力优化的大字号体系（严守杜绝小于 26pt 字体）
        self.f_h_badge = ImageFont.truetype(self.font_path, 26)
        self.f_h_code = ImageFont.truetype(self.font_path, 26)
        self.f_h_title = ImageFont.truetype(self.font_path, 34)
        self.f_title = ImageFont.truetype(self.font_path, 34)
        self.f_tag = ImageFont.truetype(self.font_path, 26)
        self.f_body = ImageFont.truetype(self.font_path, 30)
        self.f_bold = ImageFont.truetype(self.font_path, 32)
        self.f_small = ImageFont.truetype(self.font_path, 26)
        self.f_mini = ImageFont.truetype(self.font_path, 24)
        self.f_xl = ImageFont.truetype(self.font_path, 36)

    def wrap_text(self, draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: int) -> List[str]:
        """根据像素宽度动态折行，彻底杜绝 [:24] 等硬截断导致字词丢失。"""
        if not text:
            return []
        lines = []
        cur_line = ""
        for char in str(text):
            test_line = cur_line + char
            b = draw.textbbox((0, 0), test_line, font=font)
            if (b[2] - b[0]) <= max_width:
                cur_line = test_line
            else:
                if cur_line:
                    lines.append(cur_line)
                cur_line = char
        if cur_line:
            lines.append(cur_line)
        return lines

    def fit_title_font(self, draw: ImageDraw.ImageDraw, title: str, start_size: int = 34, min_size: int = 26, max_width: int = 640) -> Tuple[ImageFont.FreeTypeFont, List[str]]:
        """动态测量标题自适应降级字号，若降至min_size仍超宽则自动折行。"""
        for sz in range(start_size, min_size - 1, -2):
            f = ImageFont.truetype(self.font_path, sz)
            b = draw.textbbox((0, 0), title, font=f)
            if (b[2] - b[0]) <= max_width:
                return f, [title]
        f_min = ImageFont.truetype(self.font_path, min_size)
        return f_min, self.wrap_text(draw, title, f_min, max_width)

    def render_header(self, series_title: str, authority_doc: str, out_png: Path) -> Path:
        """渲染常驻顶部权威依据条（避让灵动岛与状态栏 y>=220px，右侧避开搜索推荐栏）。"""
        img = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        # 背景微透磨砂底板（透明度 68% 透气，避免死黑遮挡实景）
        draw.rounded_rectangle((70, 220, 930, 335), radius=18, fill=(15, 23, 42, 175), outline=(56, 189, 248, 200), width=2)
        # 权威依据红色色块标牌
        draw.rounded_rectangle((95, 236, 230, 276), radius=8, fill=(220, 38, 38, 240))
        draw.text((106, 243), "权威依据", font=self.f_h_badge, fill=(255, 255, 255, 255))
        # 权威标准文号（自适应字号测宽，严禁截断）
        clean_doc = authority_doc if authority_doc else "农业农村部标准规范 · 行业官方权威发布"
        doc_font = self.f_h_code
        for sz in (26, 24, 22, 20):
            test_f = ImageFont.truetype(self.font_path, sz) if sz != 26 else self.f_h_code
            b_doc = draw.textbbox((0, 0), clean_doc, font=test_f)
            if (b_doc[2] - b_doc[0]) <= 665:
                doc_font = test_f
                break
        draw.text((245, 243), clean_doc, font=doc_font, fill=(203, 213, 225, 255), stroke_fill=(0, 0, 0, 200), stroke_width=1)
        # 系列主标题（自适应测宽降级，安全宽度 815px）
        t_font = self.f_h_title
        for sz in (34, 32, 30, 28, 26):
            test_f = ImageFont.truetype(self.font_path, sz) if sz != 34 else self.f_h_title
            b_t = draw.textbbox((0, 0), series_title, font=test_f)
            if (b_t[2] - b_t[0]) <= 815:
                t_font = test_f
                break
        draw.text((95, 285), series_title, font=t_font, fill=(254, 240, 138, 255), stroke_fill=(0, 0, 0, 220), stroke_width=2)
        img.save(out_png)
        return out_png

    def render_card_0_hook(self, data: Dict[str, Any], out_png: Path) -> Path:
        """卡片0：黄金3秒强吸引力开场排雷钩子卡片（半透明透气黑金/警红底板，动态自适应高度，严禁硬截断）。"""
        img = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        badge_colors = data.get("badge_colors") or {}
        fill_b = badge_colors.get("fill", (220, 38, 38, 240))
        border_b = badge_colors.get("border", (254, 240, 138, 240))
        tag_text = data.get("tag", "核心预警")
        title = data.get("title", "核心风险排雷 · 严防重大损失")

        card_top = 350
        # 测量标题高度
        t_font, t_lines = self.fit_title_font(draw, title, start_size=34, min_size=26, max_width=640)
        t_h = len(t_lines) * 40
        header_h = max(68, t_h + 20)

        # 测量 items 高度
        items = data.get("items") or [
            {"label": "① 触碰三类红线：", "value": "依法收回承包地", "note": "（村集体依规强制收回，承包权灭失）", "color": (248, 113, 113, 255)},
            {"label": "② 设施补偿归零：", "value": "一分钱都拿不到", "note": "（投入几十上百万大棚喷灌分文不赔）", "color": (250, 204, 21, 255)},
            {"label": "③ 2026全国整省：", "value": "政策推进动真格", "note": "（长久不变大稳定，违规翻盖无缓冲）", "color": (56, 189, 248, 255)},
        ]
        item_layouts = []
        cur_y = card_top + 18 + header_h + 18
        for it in items:
            lbl = it.get("label") or it.get("key") or ""
            val = it.get("value") or it.get("val") or ""
            note = it.get("note") or it.get("desc") or ""
            note_lines = self.wrap_text(draw, note, self.f_small, 770)
            note_h = len(note_lines) * 32
            block_h = 42 + note_h + 12
            item_layouts.append((lbl, val, note_lines, it.get("color", (250, 204, 21, 255)), block_h))
            cur_y += block_h

        # 测量底部预警框
        warning_tag = data.get("warning_tag", "避雷提醒")
        warning_head = data.get("warning_head", "三大收地雷区必须提前排查封账！")
        warning_desc = data.get("warning_desc", "严守「大稳定、小调整」法理防线，杜绝资产重大损失！")
        w_head_lines = self.wrap_text(draw, warning_head, self.f_body, 640)
        w_desc_lines = self.wrap_text(draw, warning_desc, self.f_small, 770)
        warn_box_h = 24 + len(w_head_lines) * 38 + len(w_desc_lines) * 32 + 16

        total_h = (cur_y - card_top) + warn_box_h + 30
        card_bottom = max(890, min(1120, card_top + total_h))

        # Pass 2: 绘制
        draw.rounded_rectangle((75, card_top, 930, card_bottom), radius=22, fill=(15, 23, 42, 180), outline=border_b, width=3)
        h_box_bottom = card_top + 18 + header_h
        draw.rounded_rectangle((95, card_top + 18, 910, h_box_bottom), radius=14, fill=fill_b, outline=border_b, width=2)
        draw.rounded_rectangle((112, card_top + 28, 230, card_top + 28 + 44), radius=6, fill=(15, 23, 42, 240))
        draw.text((124, card_top + 36), tag_text[:4], font=self.f_tag, fill=border_b)
        for idx, tl in enumerate(t_lines):
            draw.text((246, card_top + 26 + idx * 38), tl, font=t_font, fill=(255, 255, 255, 255), stroke_fill=(0, 0, 0, 220), stroke_width=2)

        y = h_box_bottom + 18
        for lbl, val, note_lines, col, block_h in item_layouts:
            draw.text((105, y), lbl, font=self.f_body, fill=(241, 245, 249, 255), stroke_fill=(0, 0, 0, 220), stroke_width=2)
            b_val = draw.textbbox((0, 0), val, font=self.f_xl)
            vw = b_val[2] - b_val[0]
            val_x = max(420, 895 - vw)
            draw.text((val_x, y - 4), val, font=self.f_xl, fill=col, stroke_fill=(0, 0, 0, 240), stroke_width=2)
            ny = y + 40
            for nl in note_lines:
                draw.text((105, ny), nl, font=self.f_small, fill=(203, 213, 225, 255), stroke_fill=(0, 0, 0, 200), stroke_width=1)
                ny += 32
            y += block_h

        warn_top = y + 10
        warn_bottom = min(card_bottom - 20, warn_top + warn_box_h)
        draw.rounded_rectangle((95, warn_top, 910, warn_bottom), radius=14, fill=(45, 15, 15, 180), outline=(239, 68, 68, 200), width=2)
        draw.rounded_rectangle((112, warn_top + 14, 225, warn_top + 52), radius=6, fill=(239, 68, 68, 240))
        draw.text((122, warn_top + 20), warning_tag, font=self.f_tag, fill=(255, 255, 255, 255))
        wy = warn_top + 16
        for whl in w_head_lines:
            draw.text((240, wy), whl, font=self.f_body, fill=(254, 202, 202, 255), stroke_fill=(0, 0, 0, 220), stroke_width=2)
            wy += 36
        wy += 6
        for wdl in w_desc_lines:
            draw.text((115, wy), wdl, font=self.f_small, fill=(254, 226, 226, 255), stroke_fill=(0, 0, 0, 200), stroke_width=1)
            wy += 30

        img.save(out_png)
        return out_png

    def render_card_1_metrics(self, data: Dict[str, Any], out_png: Path) -> Path:
        """卡片1：核心技术与工程标杆指标（动态自适应高度，无缝自动折行与自愈补齐）。"""
        img = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        card_top = 350
        title = data.get("title", "核心参数与行业规范指标")

        # 智能动态标签：根据主题特征匹配，绝不张冠李戴
        tag = data.get("tag")
        if not tag:
            if "补贴" in title or "粮食" in title:
                tag = "四大通道"
            elif "延包" in title or "承包" in title:
                tag = "政策红线"
            elif "农机" in title:
                tag = "作业标准"
            elif "防灾" in title or "气象" in title:
                tag = "应急处置"
            else:
                tag = "工程标杆"

        t_font, t_lines = self.fit_title_font(draw, title, start_size=34, min_size=26, max_width=640)
        t_h = len(t_lines) * 40
        header_h = max(68, t_h + 20)

        items = data.get("items") or [
            {"label": "① 承重钢材壁厚：", "value": "≥ 2.0 mm", "note": "（低于1.8mm遇暴雪必塌）", "color": (248, 113, 113, 255)},
            {"label": "② 热浸镀锌层厚：", "value": "≥ 45 μm", "note": "（防锈防腐保证 15 年以上）", "color": (52, 211, 153, 255)},
            {"label": "③ 单棚推荐跨度：", "value": "8 ~ 12 米", "note": "（抗风≥8级，雪载≥0.35kN/㎡）", "color": (56, 189, 248, 255)},
        ]
        item_layouts = []
        cur_y = card_top + 18 + header_h + 16
        for it_idx, it in enumerate(items, 1):
            lbl = it.get("label") or it.get("key") or it.get("head") or ""
            val = it.get("value") or it.get("val") or ""
            note = it.get("note") or it.get("desc") or ""

            # 核心自愈水闸：绝不允许左侧键名为空！若有值无键，自动补齐数字序号标牌
            if not lbl and val:
                circ = ["①", "②", "③", "④", "⑤"][min(it_idx - 1, 4)]
                lbl = f"{circ} 核心项目："

            note_lines = self.wrap_text(draw, note, self.f_small, 770)
            note_h = len(note_lines) * 32
            block_h = 42 + note_h + 10
            col = it.get("color") or ((52, 211, 153, 255) if it_idx == 1 else (56, 189, 248, 255) if it_idx == 2 else (250, 204, 21, 255) if it_idx == 3 else (248, 113, 113, 255))
            item_layouts.append((lbl, val, note_lines, col, block_h))
            cur_y += block_h

        warning_tag = data.get("warning_tag")
        if not warning_tag:
            warning_tag = "避坑警示" if ("大棚" in title or "温室" in title) else "申报底线"

        warning_head = data.get("warning_head") or data.get("warning")
        warning_desc = data.get("warning_desc") or data.get("warning_note")

        if not warning_head:
            if "补贴" in title or "粮食" in title:
                warning_head = "政策铁律：谁种粮谁受益，绝不落空！"
                warning_desc = warning_desc or "依据财政部财农〔2023〕24号通知，全面自查合规足额领齐！"
            elif "延包" in title or "承包" in title:
                warning_head = "法理红线：承包地长久不变，严防违规收回！"
                warning_desc = warning_desc or "严格执行农村土地承包法，杜绝随意调地毁约！"
            elif "大棚" in title or "温室" in title:
                warning_head = "严禁偷工减料替代合格材料！"
                warning_desc = warning_desc or "劣质材料遇恶劣天气引发垮塌，工程队失联由投资人自担全损！"
            else:
                warning_head = "合规红线：严格对照国家行业标准，杜绝违规！"
                warning_desc = warning_desc or "严格遵守业务技术规程与验收要求，确保资产权益！"
        elif not warning_desc:
            warning_desc = data.get("warning_note") or "严格遵守业务技术规程与验收要求，确保合规与资产安全！"

        w_head_lines = self.wrap_text(draw, warning_head, self.f_body, 640)
        w_desc_lines = self.wrap_text(draw, warning_desc, self.f_small, 770)
        warn_box_h = 24 + len(w_head_lines) * 38 + len(w_desc_lines) * 32 + 16

        total_h = (cur_y - card_top) + warn_box_h + 30
        card_bottom = max(890, min(1120, card_top + total_h))

        draw.rounded_rectangle((75, card_top, 930, card_bottom), radius=22, fill=(15, 23, 42, 175), outline=(245, 158, 11, 230), width=3)
        h_box_bottom = card_top + 18 + header_h
        draw.rounded_rectangle((95, card_top + 18, 910, h_box_bottom), radius=14, fill=(30, 41, 59, 180), outline=(245, 158, 11, 180), width=2)
        draw.rounded_rectangle((112, card_top + 28, 230, card_top + 28 + 44), radius=6, fill=(245, 158, 11, 240))
        draw.text((124, card_top + 36), tag[:4], font=self.f_tag, fill=(15, 23, 42, 255))
        for idx, tl in enumerate(t_lines):
            draw.text((246, card_top + 26 + idx * 38), tl, font=t_font, fill=(255, 255, 255, 255), stroke_fill=(0, 0, 0, 220), stroke_width=2)

        y = h_box_bottom + 16
        for lbl, val, note_lines, col, block_h in item_layouts:
            draw.text((105, y), lbl, font=self.f_body, fill=(241, 245, 249, 255), stroke_fill=(0, 0, 0, 220), stroke_width=2)
            b_val = draw.textbbox((0, 0), val, font=self.f_xl)
            vw = b_val[2] - b_val[0]
            val_x = max(420, 895 - vw)
            draw.text((val_x, y - 4), val, font=self.f_xl, fill=col, stroke_fill=(0, 0, 0, 240), stroke_width=2)
            ny = y + 40
            for nl in note_lines:
                draw.text((105, ny), nl, font=self.f_small, fill=(203, 213, 225, 255), stroke_fill=(0, 0, 0, 200), stroke_width=1)
                ny += 32
            y += block_h

        warn_top = y + 10
        warn_bottom = min(card_bottom - 20, warn_top + warn_box_h)
        draw.rounded_rectangle((95, warn_top, 910, warn_bottom), radius=14, fill=(45, 15, 15, 180), outline=(239, 68, 68, 200), width=2)
        draw.rounded_rectangle((112, warn_top + 14, 225, warn_top + 52), radius=6, fill=(239, 68, 68, 240))
        draw.text((122, warn_top + 20), warning_tag, font=self.f_tag, fill=(255, 255, 255, 255))
        wy = warn_top + 16
        for whl in w_head_lines:
            draw.text((240, wy), whl, font=self.f_body, fill=(254, 202, 202, 255), stroke_fill=(0, 0, 0, 220), stroke_width=2)
            wy += 36
        wy += 6
        for wdl in w_desc_lines:
            draw.text((115, wy), wdl, font=self.f_small, fill=(254, 226, 226, 255), stroke_fill=(0, 0, 0, 200), stroke_width=1)
            wy += 30

        img.save(out_png)
        return out_png

    def render_card_2_costs(self, data: Dict[str, Any], out_png: Path) -> Path:
        """卡片2：真实造价账本与成本测算（动态高度，自适应换行，彻底杜绝文字溢出）。"""
        img = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        card_top = 350
        tag = data.get("tag", "真实账本")
        title = data.get("title", "真实造价基准 · 官方核算指导")

        t_font, t_lines = self.fit_title_font(draw, title, start_size=34, min_size=26, max_width=640)
        t_h = len(t_lines) * 40
        header_h = max(68, t_h + 20)

        cost_lines = data.get("cost_lines") or data.get("items") or [
            {"type": "普通简易单拱冷棚：", "cost": "35 ~ 48 元/㎡", "suit": "(西瓜/叶菜)"},
            {"type": "砖墙双拱日光温室：", "cost": "85 ~ 125 元/㎡", "suit": "(北方越冬保暖)"},
            {"type": "全自动连体智能温室：", "cost": "160 ~ 240 元/㎡", "suit": "(外遮阳+风机)"},
        ]
        cost_layouts = []
        cur_y = card_top + 18 + header_h + 16
        for cl in cost_lines:
            tp = cl.get("type") or cl.get("label") or cl.get("key") or cl.get("head") or ""
            cst = cl.get("cost") or cl.get("value") or cl.get("val") or ""
            suit = cl.get("suit") or cl.get("note") or cl.get("desc") or ""
            if not tp and cst:
                tp = "• 测算科目："
            suit_lines = self.wrap_text(draw, suit, self.f_small, 770)
            suit_h = len(suit_lines) * 32
            block_h = 42 + suit_h + 10
            cost_layouts.append((tp, cst, suit_lines, block_h))
            cur_y += block_h

        sub_tag = data.get("sub_tag") or ("收益归属" if ("补贴" in title or "粮食" in title) else ("延包衔接" if ("延包" in title or "承包" in title) else "动工注意"))
        sub_title = data.get("sub_title") or data.get("hidden_cost") or ("土地流转合同必须写明补贴收益归属：" if ("补贴" in title or "粮食" in title) else "这三笔隐性工程开支极易被低估漏算：")
        hidden_items = data.get("hidden_items")
        if not hidden_items:
            if data.get("hidden_cost") and not data.get("sub_title"):
                hidden_items = [f"• {data['hidden_cost']}"]
            elif "补贴" in title or "粮食" in title:
                hidden_items = [
                    "• 土地流转合同原件务必明确实际种粮人享有补贴",
                    "• 村委会清册盖章确认，防止补贴打入原承包农户",
                    "• 规模达到当地门槛即可申报大户叠加奖补",
                ]
            else:
                hidden_items = [
                    "• 变压器扩容入户：3 ~ 6 万元（50kVA以上专门报装）",
                    "• 排灌水泥硬化渠：约 120 元/米（雨季排水防淹核心资产）",
                    "• 水肥一体化管网：800 ~ 1200 元/亩（降本增效必备）",
                ]
        sub_title_lines = self.wrap_text(draw, sub_title, self.f_body, 640)
        h_item_lines = []
        for hi in hidden_items:
            h_lines = self.wrap_text(draw, hi, self.f_small, 770)
            h_item_lines.append(h_lines)
        total_sub_text_h = len(sub_title_lines) * 38 + sum(len(lines) * 32 for lines in h_item_lines)
        sub_box_h = 24 + total_sub_text_h + 20

        total_h = (cur_y - card_top) + sub_box_h + 30
        card_bottom = max(890, min(1120, card_top + total_h))

        draw.rounded_rectangle((75, card_top, 930, card_bottom), radius=22, fill=(15, 23, 42, 175), outline=(56, 189, 248, 230), width=3)
        h_box_bottom = card_top + 18 + header_h
        draw.rounded_rectangle((95, card_top + 18, 910, h_box_bottom), radius=14, fill=(30, 41, 59, 180), outline=(56, 189, 248, 180), width=2)
        draw.rounded_rectangle((112, card_top + 28, 230, card_top + 28 + 44), radius=6, fill=(56, 189, 248, 240))
        draw.text((124, card_top + 36), tag[:4], font=self.f_tag, fill=(15, 23, 42, 255))
        for idx, tl in enumerate(t_lines):
            draw.text((246, card_top + 26 + idx * 38), tl, font=t_font, fill=(255, 255, 255, 255), stroke_fill=(0, 0, 0, 220), stroke_width=2)

        y = h_box_bottom + 16
        for tp, cst, suit_lines, block_h in cost_layouts:
            draw.text((105, y), tp, font=self.f_body, fill=(241, 245, 249, 255), stroke_fill=(0, 0, 0, 220), stroke_width=2)
            b_cst = draw.textbbox((0, 0), cst, font=self.f_xl)
            cw = b_cst[2] - b_cst[0]
            cst_x = max(440, 895 - cw)
            draw.text((cst_x, y - 4), cst, font=self.f_xl, fill=(250, 204, 21, 255), stroke_fill=(0, 0, 0, 240), stroke_width=2)
            sy = y + 40
            for sl in suit_lines:
                draw.text((105, sy), sl, font=self.f_small, fill=(203, 213, 225, 255), stroke_fill=(0, 0, 0, 200), stroke_width=1)
                sy += 32
            y += block_h

        sub_top = y + 10
        sub_bottom = min(card_bottom - 20, sub_top + sub_box_h)
        draw.rounded_rectangle((95, sub_top, 910, sub_bottom), radius=14, fill=(30, 41, 59, 180), outline=(245, 158, 11, 180), width=1)
        draw.rounded_rectangle((112, sub_top + 14, 225, sub_top + 52), radius=6, fill=(245, 158, 11, 240))
        draw.text((122, sub_top + 20), sub_tag[:4], font=self.f_tag, fill=(15, 23, 42, 255))
        sy = sub_top + 16
        for stl in sub_title_lines:
            draw.text((240, sy), stl, font=self.f_body, fill=(253, 224, 71, 255), stroke_fill=(0, 0, 0, 220), stroke_width=2)
            sy += 36
        sy += 8
        for lines in h_item_lines:
            for l in lines:
                draw.text((115, sy), l, font=self.f_small, fill=(241, 245, 249, 255), stroke_fill=(0, 0, 0, 200), stroke_width=1)
                sy += 32

        img.save(out_png)
        return out_png

    def render_card_3_compliance(self, data: Dict[str, Any], out_png: Path) -> Path:
        """卡片3：合规红线与防强拆铁律（动态自适应高度，无缝自动折行）。"""
        img = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        card_top = 350
        title = data.get("title", "设施农业用地合规防强拆三大铁律")
        tag = data.get("badge_text") or data.get("tag") or ("硬性要件" if ("补贴" in title or "粮食" in title) else ("权属自检" if ("延包" in title or "承包" in title) else "合规红线"))

        t_font, t_lines = self.fit_title_font(draw, title, start_size=34, min_size=26, max_width=640)
        t_h = len(t_lines) * 40
        header_h = max(68, t_h + 20)

        rules = data.get("rules") or data.get("items") or [
            {"head": "① 动工前必备要件：", "val": "《设施农业用地备案表》", "note": "经乡镇人民政府审核并报县自规局严格备案！", "color": (254, 240, 138, 255)},
            {"head": "② 严禁非农化硬化：", "val": "地面硬化严禁超 5%", "note": "除作业通道外严禁大面积打水泥破坏耕作层！", "color": (248, 113, 113, 255)},
            {"head": "③ 看护房面积红线：", "val": "单层占地 ≤ 15 ㎡", "note": "严禁超标搭私家庄园，否则直接按大棚房拆除！", "color": (52, 211, 153, 255)},
        ]
        rule_layouts = []
        cur_y = card_top + 18 + header_h + 16
        for r in rules:
            hd = r.get("head") or r.get("label") or r.get("key") or ""
            vl = r.get("val") or r.get("value") or ""
            note = r.get("note") or r.get("desc") or ""
            if not hd and vl:
                hd = "合规红线："
            note_lines = self.wrap_text(draw, note, self.f_small, 770)
            note_h = len(note_lines) * 32
            block_h = 44 + note_h + 12
            rule_layouts.append((hd, vl, note_lines, r.get("color", (255, 255, 255, 255)), block_h))
            cur_y += block_h

        footer_text = data.get("footer_text") or data.get("legal_note") or ("三套凭证严密闭环，审计抽查账实相符，补贴足额稳妥落袋！" if ("补贴" in title or "粮食" in title) else "请转给合伙人核对！杜绝大额投资因违规被整改强拆！")
        f_lines = self.wrap_text(draw, footer_text, self.f_body, 770)
        foot_box_h = 24 + len(f_lines) * 38 + 14

        total_h = (cur_y - card_top) + foot_box_h + 30
        card_bottom = max(890, min(1120, card_top + total_h))

        draw.rounded_rectangle((75, card_top, 930, card_bottom), radius=22, fill=(15, 23, 42, 175), outline=(239, 68, 68, 230), width=3)
        h_box_bottom = card_top + 18 + header_h
        draw.rounded_rectangle((95, card_top + 18, 910, h_box_bottom), radius=14, fill=(30, 41, 59, 180), outline=(239, 68, 68, 180), width=2)
        draw.rounded_rectangle((112, card_top + 28, 230, card_top + 28 + 44), radius=6, fill=(220, 38, 38, 240))
        draw.text((124, card_top + 36), tag[:4], font=self.f_tag, fill=(255, 255, 255, 255))
        for idx, tl in enumerate(t_lines):
            draw.text((246, card_top + 26 + idx * 38), tl, font=t_font, fill=(255, 255, 255, 255), stroke_fill=(0, 0, 0, 220), stroke_width=2)

        y = h_box_bottom + 16
        for hd, vl, note_lines, col, block_h in rule_layouts:
            draw.text((105, y), hd, font=self.f_body, fill=(241, 245, 249, 255), stroke_fill=(0, 0, 0, 220), stroke_width=2)
            b_vl = draw.textbbox((0, 0), vl, font=self.f_bold)
            vw = b_vl[2] - b_vl[0]
            vl_x = max(420, 895 - vw)
            draw.text((vl_x, y - 4), vl, font=self.f_bold, fill=col, stroke_fill=(0, 0, 0, 240), stroke_width=2)
            ny = y + 42
            for nl in note_lines:
                draw.text((105, ny), nl, font=self.f_small, fill=(203, 213, 225, 255), stroke_fill=(0, 0, 0, 200), stroke_width=1)
                ny += 32
            y += block_h

        foot_top = y + 10
        foot_bottom = min(card_bottom - 20, foot_top + foot_box_h)
        draw.rounded_rectangle((95, foot_top, 910, foot_bottom), radius=14, fill=(45, 15, 15, 180), outline=(239, 68, 68, 200), width=2)
        fy = foot_top + 18
        for fl in f_lines:
            draw.text((115, fy), fl, font=self.f_body, fill=(254, 202, 202, 255), stroke_fill=(0, 0, 0, 220), stroke_width=2)
            fy += 38

        img.save(out_png)
        return out_png

    def render_card_4_toolkit(self, data: Dict[str, Any], out_png: Path) -> Path:
        """卡片4：核算资料与行动工具包申领（动态高度，自适应换行，引导点击）。"""
        img = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        card_top = 350
        title = data.get("title", "避坑工具包 · 底稿清册免费申领")
        tag = data.get("badge_text") or data.get("tag") or ("领取资料" if ("补贴" in title or "粮食" in title) else ("实操工具" if ("延包" in title or "承包" in title) else "核算资料"))

        t_font, t_lines = self.fit_title_font(draw, title, start_size=34, min_size=26, max_width=640)
        t_h = len(t_lines) * 40
        header_h = max(68, t_h + 20)

        tools = data.get("tools") or data.get("items") or [
            {"head": "【清册一】《大棚平米造价核算明细表 (Excel)》", "desc": "• 包含热镀锌管、薄膜、水肥一体化各环节造价公式", "color": (254, 240, 138, 255)},
            {"head": "【清册二】《设施用地备案材料清册及避坑范本》", "desc": "• 进场签约与动工申报必须逐项核验的合规红线", "color": (56, 189, 248, 255)},
        ]
        tool_layouts = []
        cur_y = card_top + 18 + header_h + 16
        for t in tools:
            hd = t.get("head") or t.get("title") or t.get("label") or t.get("key") or ""
            desc = t.get("desc") or t.get("note") or t.get("value") or ""
            if not hd and desc:
                hd = "【交付资料】"
            hd_lines = self.wrap_text(draw, hd, self.f_bold, 770)
            desc_lines = self.wrap_text(draw, desc, self.f_small, 770)
            block_h = len(hd_lines) * 42 + len(desc_lines) * 32 + 14
            tool_layouts.append((hd_lines, desc_lines, t.get("color", (255, 255, 255, 255)), block_h))
            cur_y += block_h

        cta_keyword = data.get("cta_keyword") or ("补贴" if ("补贴" in title or "粮食" in title) else ("延包" if ("延包" in title or "承包" in title) else "大棚"))
        cta_desc = data.get("cta_desc") or ("先对照政策自查核算底账，合规申报不漏领！" if ("补贴" in title or "粮食" in title) else "先核算清楚真实底账，再去施工队签约签字！")
        cta_action = data.get("cta_action")
        if cta_action:
            cta_head = cta_action
        else:
            cta_head = f"评论区留言回复「{cta_keyword}」直接获取完整资料包"
        c_head_lines = self.wrap_text(draw, cta_head, self.f_bold, 770)
        c_desc_lines = self.wrap_text(draw, cta_desc, self.f_body, 770)
        cta_box_h = 24 + len(c_head_lines) * 44 + len(c_desc_lines) * 38 + 16

        total_h = (cur_y - card_top) + cta_box_h + 30
        card_bottom = max(890, min(1120, card_top + total_h))

        draw.rounded_rectangle((75, card_top, 930, card_bottom), radius=22, fill=(15, 23, 42, 175), outline=(16, 185, 129, 230), width=3)
        h_box_bottom = card_top + 18 + header_h
        draw.rounded_rectangle((95, card_top + 18, 910, h_box_bottom), radius=14, fill=(30, 41, 59, 180), outline=(16, 185, 129, 180), width=2)
        draw.rounded_rectangle((112, card_top + 28, 230, card_top + 28 + 44), radius=6, fill=(16, 185, 129, 240))
        draw.text((124, card_top + 36), tag[:4], font=self.f_tag, fill=(15, 23, 42, 255))
        for idx, tl in enumerate(t_lines):
            draw.text((246, card_top + 26 + idx * 38), tl, font=t_font, fill=(255, 255, 255, 255), stroke_fill=(0, 0, 0, 220), stroke_width=2)

        y = h_box_bottom + 16
        for hd_lines, desc_lines, col, block_h in tool_layouts:
            hy = y
            for hdl in hd_lines:
                draw.text((105, hy), hdl, font=self.f_bold, fill=col, stroke_fill=(0, 0, 0, 240), stroke_width=2)
                hy += 42
            for dsl in desc_lines:
                draw.text((105, hy), dsl, font=self.f_small, fill=(203, 213, 225, 255), stroke_fill=(0, 0, 0, 200), stroke_width=1)
                hy += 32
            y += block_h

        cta_top = y + 10
        cta_bottom = min(card_bottom - 20, cta_top + cta_box_h)
        draw.rounded_rectangle((95, cta_top, 910, cta_bottom), radius=14, fill=(6, 78, 59, 180), outline=(16, 185, 129, 220), width=2)
        cy = cta_top + 18
        for chl in c_head_lines:
            draw.text((115, cy), chl, font=self.f_bold, fill=(110, 231, 183, 255), stroke_fill=(0, 0, 0, 240), stroke_width=2)
            cy += 44
        cy += 4
        for cdl in c_desc_lines:
            draw.text((115, cy), cdl, font=self.f_body, fill=(255, 255, 255, 255), stroke_fill=(0, 0, 0, 200), stroke_width=1)
            cy += 38

        img.save(out_png)
        return out_png

    def render_card_5_summary(self, data: Dict[str, Any], out_png: Path) -> Path:
        """
        卡片5：一张图归纳本集所有内容·全集核心知识大盘点（高反差、高密度截屏保存备忘录）。
        屏幕垂直安全视域：[340, 1080]，避让顶部常驻条 (220~335) 与底部字幕 (1340~1420)。
        若传入 four_blocks 则渲染全景四板块大盘点；若传入普通 summary_points 则执行动态测高折行。
        """
        img = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        card_top = 340

        four_blocks = data.get("four_blocks")
        if four_blocks:
            card_bottom = 1080
            draw.rounded_rectangle((75, card_top, 930, card_bottom), radius=22, fill=(15, 23, 42, 190), outline=(245, 158, 11, 240), width=3)

            guide_text = data.get("guide_text", "【全景截屏备忘】长按暂停 · 保存种粮补贴全景核验卡")
            draw.rounded_rectangle((95, card_top + 16, 910, card_top + 66), radius=10, fill=(220, 38, 38, 240), outline=(254, 240, 138, 220), width=2)
            bbox_g = draw.textbbox((0, 0), guide_text, font=self.f_bold)
            gw = bbox_g[2] - bbox_g[0]
            gx = 95 + (815 - gw) // 2
            draw.text((gx, card_top + 23), guide_text, font=self.f_bold, fill=(255, 255, 255, 255), stroke_fill=(0, 0, 0, 240), stroke_width=2)

            cur_by = card_top + 76
            for blk in four_blocks[:4]:
                btag = blk.get("tag", "核心板块")
                btitle = blk.get("title", "")
                blines = blk.get("lines", [])
                bcol = blk.get("color", (56, 189, 248, 240))
                outcol = blk.get("outline", (56, 189, 248, 180))
                b_h = 104 if len(blines) <= 1 else (116 if len(blines) == 2 else 156)

                draw.rounded_rectangle((95, cur_by, 910, cur_by + b_h), radius=12, fill=(30, 41, 59, 175), outline=outcol, width=1)
                draw.rounded_rectangle((108, cur_by + 8, 235, cur_by + 42), radius=6, fill=bcol)
                draw.text((118, cur_by + 13), btag[:4], font=self.f_tag, fill=(15, 23, 42, 255) if bcol != (220, 38, 38, 240) else (255, 255, 255, 255))
                draw.text((246, cur_by + 10), btitle, font=self.f_bold, fill=blk.get("title_color", (254, 240, 138, 255)), stroke_fill=(0, 0, 0, 220), stroke_width=2)

                ly = cur_by + 48
                for l_item in blines:
                    l_txt = l_item.get("text") if isinstance(l_item, dict) else str(l_item)
                    l_col = l_item.get("color", (241, 245, 249, 255)) if isinstance(l_item, dict) else (241, 245, 249, 255)
                    wrapped = self.wrap_text(draw, l_txt, self.f_small, 770)
                    for wl in wrapped:
                        draw.text((115, ly), wl, font=self.f_small, fill=l_col, stroke_fill=(0, 0, 0, 200), stroke_width=1)
                        ly += 32
                cur_by += b_h + 10

            foot_y = 1010
            draw.rounded_rectangle((95, foot_y, 910, foot_y + 56), radius=10, fill=(15, 23, 42, 220), outline=(245, 158, 11, 180), width=1)
            footer_txt = data.get("footer", "建议长按屏幕暂停截屏，转给合伙人共同核对！")
            f_lines = self.wrap_text(draw, footer_txt, self.f_small, 770)
            fy = foot_y + 14
            for fl in f_lines:
                draw.text((115, fy), fl, font=self.f_small, fill=(253, 224, 71, 255), stroke_fill=(0, 0, 0, 200), stroke_width=1)
                fy += 32

            img.save(out_png)
            return out_png

        # 默认模式：按条目测算并动态折行
        title = data.get("title", "本期核心知识总览与避坑备忘录")
        t_font, t_lines = self.fit_title_font(draw, title, start_size=34, min_size=26, max_width=770)

        summary_points = data.get("summary_points") or [
            {"head": "① 技术指标：", "desc": "严守国标厚度与选型标准，拒绝以次充好", "color": (56, 189, 248, 255)},
            {"head": "② 真实造价：", "desc": "摸清造价指导区间，提前预留排灌电网隐性成本", "color": (250, 204, 21, 255)},
            {"head": "③ 合规防雷：", "desc": "依法办理设施农用地备案，坚决不超5%硬化红线", "color": (248, 113, 113, 255)},
            {"head": "④ 行动资料：", "desc": "评论区领取核算明细底表与规范合同范本", "color": (110, 231, 183, 255)},
        ]
        point_layouts = []
        cur_y = card_top + 20 + 56 + 18 + len(t_lines) * 40 + 12
        for pt in summary_points[:4]:
            hd = pt.get("head", "")
            desc = pt.get("desc", "")
            desc_lines = self.wrap_text(draw, desc, self.f_small, 770)
            box_h = 42 + len(desc_lines) * 32 + 10
            point_layouts.append((hd, desc_lines, pt.get("color", (255, 255, 255, 255)), box_h))
            cur_y += box_h + 10

        footer = data.get("footer", "建议转发给投资合伙人共同核对，安全守护农业资本！")
        f_lines = self.wrap_text(draw, footer, self.f_small, 770)
        foot_h = 24 + len(f_lines) * 32 + 12

        total_h = (cur_y - card_top) + foot_h + 20
        card_bottom = max(890, min(1080, card_top + total_h))

        draw.rounded_rectangle((75, card_top, 930, card_bottom), radius=22, fill=(15, 23, 42, 175), outline=(245, 158, 11, 240), width=3)
        guide_text = "【截屏备忘】建议长按屏幕暂停 · 截图保存备用"
        draw.rounded_rectangle((95, card_top + 18, 910, card_top + 70), radius=10, fill=(220, 38, 38, 240), outline=(254, 240, 138, 220), width=2)
        bbox_g = draw.textbbox((0, 0), guide_text, font=self.f_bold)
        gw = bbox_g[2] - bbox_g[0]
        gx = 95 + (815 - gw) // 2
        draw.text((gx, card_top + 26), guide_text, font=self.f_bold, fill=(255, 255, 255, 255), stroke_fill=(0, 0, 0, 240), stroke_width=2)

        ty = card_top + 84
        for tl in t_lines:
            draw.text((115, ty), tl, font=t_font, fill=(254, 240, 138, 255), stroke_fill=(0, 0, 0, 240), stroke_width=2)
            ty += 38

        py = ty + 12
        for hd, desc_lines, col, box_h in point_layouts:
            draw.rounded_rectangle((95, py, 910, py + box_h), radius=12, fill=(30, 41, 59, 175), outline=(71, 85, 105, 180), width=1)
            draw.text((115, py + 8), hd, font=self.f_bold, fill=col, stroke_fill=(0, 0, 0, 220), stroke_width=2)
            dy = py + 42
            for dl in desc_lines:
                draw.text((115, dy), dl, font=self.f_small, fill=(241, 245, 249, 255), stroke_fill=(0, 0, 0, 200), stroke_width=1)
                dy += 32
            py += box_h + 10

        foot_top = min(card_bottom - foot_h - 14, py + 4)
        draw.rounded_rectangle((95, foot_top, 910, foot_top + foot_h), radius=10, fill=(15, 23, 42, 210), outline=(245, 158, 11, 180), width=1)
        fy = foot_top + 16
        for fl in f_lines:
            draw.text((120, fy), fl, font=self.f_small, fill=(253, 224, 71, 255), stroke_fill=(0, 0, 0, 200), stroke_width=1)
            fy += 32

        img.save(out_png)
        return out_png


# ─────────────────────────────────────────────────────────────
# 二、安全字幕渲染器 (自然断句·标点隐藏·y=1380安全天窗·50+大字版)
# ─────────────────────────────────────────────────────────────

def render_subtitle_png(text: str, out_png: Path, font_path: str = FONT_PATH) -> Path:
    """渲染居中底部单句纯净字幕 PNG（按安全天窗 y=1380 居中，剔除所有标点符号，50+特大字版，自适应字号防溢出）。"""
    img = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # 彻底剔除展示文本中的各类标点符号，仅留纯净大字
    clean_txt = re.sub(r'[，,。！!？?；;：:、~·…—"\'“”‘’《》〈〉（）()\[\]\s]', '', text.strip())
    if not clean_txt:
        img.save(out_png)
        return out_png

    # 针对 50+ 受众放大字号至 40~42pt，长句按标点分段后自适应缩放（26~42pt），确保不溢出安全天窗 (tw <= 880px)
    if len(clean_txt) <= 8:
        f_sz = 42
    elif len(clean_txt) <= 12:
        f_sz = 40
    elif len(clean_txt) <= 16:
        f_sz = 36
    elif len(clean_txt) <= 20:
        f_sz = 32
    else:
        f_sz = 28

    font = ImageFont.truetype(font_path, f_sz)
    bbox = draw.textbbox((0, 0), clean_txt, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]

    # 自适应向下微调字号，严防超长专业术语出屏
    while tw > 880 and f_sz > 22:
        f_sz -= 2
        font = ImageFont.truetype(font_path, f_sz)
        bbox = draw.textbbox((0, 0), clean_txt, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]

    cx = 540
    pad_x = 28
    bx0 = max(60, cx - tw // 2 - pad_x)
    bx1 = min(1020, cx + tw // 2 + pad_x)
    # 避开底部短视频平台 1460~1920 交互层，居于 1380 安全天窗区
    by0 = 1380
    by1 = by0 + th + 28

    # 绘制高对比度防溢出半透明黑底金边药丸框
    draw.rounded_rectangle([(bx0, by0), (bx1, by1)], radius=16, fill=(10, 15, 28, 220), outline=(245, 158, 11, 200), width=2)
    # 纯白大字加 4px 黑色重描边，在任何复杂农田高亮背景下均 100% 清晰可见，50岁长辈无需老花镜轻松认读
    draw.text((cx - tw // 2, by0 + 10), clean_txt, font=font, fill=(255, 255, 255, 255), stroke_fill=(0, 0, 0, 240), stroke_width=4)
    img.save(out_png)
    return out_png


def refine_vtt_subtitles(vtt_file: Path, max_chars: int = 14) -> List[Tuple[float, float, str]]:
    """严格按标点符号自然划分字幕（保障语义完整与气口节奏），在输出画面文字中剔除标点符号。"""
    if not vtt_file.exists():
        return []
    raw_lines = vtt_file.read_text(encoding="utf-8").splitlines()
    entries = []
    i = 0
    while i < len(raw_lines):
        line = raw_lines[i].strip()
        if "-->" in line:
            parts = line.split("-->")
            st = float(parts[0].split(":")[0]) * 3600 + float(parts[0].split(":")[1]) * 60 + float(parts[0].split(":")[2].replace(",", "."))
            et = float(parts[1].split(":")[0]) * 3600 + float(parts[1].split(":")[1]) * 60 + float(parts[1].split(":")[2].replace(",", "."))
            i += 1
            txt = ""
            while i < len(raw_lines) and raw_lines[i].strip() and not ("-->" in raw_lines[i]):
                txt += raw_lines[i].strip()
                i += 1
            if txt:
                entries.append((st, et, txt))
        else:
            i += 1

    # 消除原始 cues 间的细微重叠（防止 ffconcat 串联时累积时间偏移导致音画不同步）
    for idx in range(len(entries) - 1):
        if entries[idx][1] > entries[idx + 1][0]:
            entries[idx] = (entries[idx][0], max(entries[idx][0] + 0.05, entries[idx + 1][0]), entries[idx][2])

    # 按标点符号切分（保护小数如 2.0、1.5 及标准代号，按中文句逗严格断句，禁止按顿号、机械对半硬切破坏专有名词）
    punct_split_regex = re.compile(
        r'(?:[，。！？!?；;\n]+|(?<!\d)[,：:](?!\d)|(?<!\d)\.(?!\d))+'
    )
    new_entries = []

    for st, et, full_txt in entries:
        dur = et - st
        raw_chunks = punct_split_regex.split(full_txt)
        raw_chunks = [c.strip() for c in raw_chunks if c.strip()]
        if not raw_chunks:
            continue

        # 针对过短片段（<4字符，如“第一”、“第二”、“第一步”等序数短语）向后合并，彻底消除亚秒闪烁
        chunks = []
        prefix = ""
        for c in raw_chunks:
            clean_c = re.sub(r'[\s，,。！!？?；;：:、~·…—"\'“”‘’《》〈〉（）()\[\]]', '', c)
            if prefix:
                combined = prefix + " " + c
                clean_comb = re.sub(r'[\s，,。！!？?；;：:、~·…—"\'“”‘’《》〈〉（）()\[\]]', '', combined)
                if len(clean_comb) >= 4:
                    chunks.append(combined)
                    prefix = ""
                else:
                    prefix = combined
            else:
                if len(clean_c) < 4:
                    prefix = c
                else:
                    chunks.append(c)
        if prefix:
            if chunks:
                chunks[-1] = chunks[-1] + " " + prefix
            else:
                chunks.append(prefix)

        # 剔除展示文本中的标点符号，仅用于字数权重与时长计算
        total_len = sum(max(1, len(re.sub(r'[\s，,。！!？?；;：:、~·…—"\'“”‘’《》〈〉（）()\[\]]', '', c))) for c in chunks)
        curr_t = st
        for idx, ch in enumerate(chunks):
            # 纯文本去除标点展示
            clean_display = re.sub(r'[，,。！!？?；;：:、~·…—"\'“”‘’《》〈〉（）()\[\]]', '', ch).strip()
            if not clean_display:
                continue
            ch_clean_len = max(1, len(clean_display))
            ratio = ch_clean_len / max(1, total_len)
            ch_dur = dur * ratio
            ch_st = curr_t
            ch_et = curr_t + ch_dur
            if idx == len(chunks) - 1:
                ch_et = et
            new_entries.append((ch_st, ch_et, clean_display))
            curr_t = ch_et

    return new_entries


def get_media_duration(file_path: Path) -> float:
    """使用 ffprobe 获取音视频文件真实时长（秒）。"""
    try:
        cmd = [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(file_path)
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        return float(res.stdout.strip())
    except Exception:
        return 0.0


# ─────────────────────────────────────────────────────────────
# 三、知识视频装配与合成引擎 (KnowledgeVideoBuilder)
# ─────────────────────────────────────────────────────────────


def synthesize_deep_knowledge_script(topic_info: Dict[str, Any], cards: Dict[str, Any]) -> str:
    """
    工业级知识视频口播长文案智能熔炼器：
    当原始文案缺失或字数不足时，将 card0~card4 的结构化数据深度熔炼为
    一篇 750~900 字、符合国家公文口吻、实战性极强的深度口播长文案。
    """
    title = topic_info.get("title", "")
    doc_no = topic_info.get("doc_no") or topic_info.get("standard_no") or topic_info.get("authority_code") or ""
    hook = topic_info.get("hook") or f"政策落地看细则，主体申报有抓手。今天带大家深度解读：{title}！"
    
    c1 = cards.get("card1_data") or {}
    c2 = cards.get("card2_data") or {}
    c3 = cards.get("card3_data") or {}
    c4 = cards.get("card4_data") or {}

    # 1. 黄金开场与权威定调 (约 100~120 字)
    p1 = f"{hook}"
    if doc_no:
        p1 += f" 依据权威主管部门发布的【{doc_no}】文件指导规范，今天为大家全流程拆解关键执行细则与核心硬指标。"
    else:
        p1 += " 依据国家农业农村部及相关行业权威技术标准，今天为大家全流程拆解关键执行细则与核心硬指标。"

    # 2. 第一板块：准入准营与核心指标拆解 (约 180~200 字)
    c1_title = c1.get("title", "准入条件与关键技术指标")
    c1_items = []
    for k, v in [("k1", "v1"), ("k2", "v2"), ("k3", "v3"), ("k4", "v4")]:
        key_name = c1.get(k)
        val_name = c1.get(v)
        if key_name and val_name:
            c1_items.append(f"{key_name}明确为{val_name}")
    c1_joined = "；".join(c1_items) if c1_items else "各项准入技术指标均有明确量化标准"
    warn1 = c1.get("warning_text") or "前期资质不健全盲目动工，将面临验收不予通过的直接风险。"
    p2 = f"首先看第一核心板块：{c1_title}。根据文件硬性要求：{c1_joined}。大家一定要高度警惕：{warn1}"

    # 3. 第二板块：真实成本与核算账本 (约 180~200 字)
    c2_title = c2.get("title", "成本测算与综合账本")
    c2_items = []
    for k, v in [("k1", "v1"), ("k2", "v2"), ("k3", "v3"), ("k4", "v4")]:
        key_name = c2.get(k)
        val_name = c2.get(v)
        if key_name and val_name:
            c2_items.append(f"{key_name}约为{val_name}")
    c2_joined = "；".join(c2_items) if c2_items else "各项核算指标清晰透明"
    warn2 = c2.get("hidden_cost_warn") or "算账不能只看表面数字，必须把折旧、运维等各项隐性开支彻底厘清。"
    p3 = f"第二看关键核算账本：{c2_title}。在真实成本与财务测算上：{c2_joined}。老铁们千万注意避坑：{warn2}"

    # 4. 第三板块：风控红线与合规防雷 (约 180~200 字)
    c3_title = c3.get("title", "合规风控与防雷红线")
    c3_items = []
    for k, v in [("k1", "v1"), ("k2", "v2"), ("k3", "v3"), ("k4", "v4")]:
        key_name = c3.get(k)
        val_name = c3.get(v)
        if key_name and val_name:
            c3_items.append(f"{key_name}严格遵循{val_name}")
    c3_joined = "；".join(c3_items) if c3_items else "全流程严格执行规范化风控门禁"
    step3 = c3.get("compliance_step") or "全流程必须留存完整台账记录与书面备查证据，确保经得起审计复核。"
    p4 = f"第三看风控门禁与合规排雷：{c3_title}。监管细则明确要求：{c3_joined}。合规操作铁律是：{step3}"

    # 5. 第四板块：申报必备卷宗与行动号召 (约 120~150 字)
    c4_title = c4.get("title", "申报必备卷宗五件套")
    c4_items = []
    for k, v in [("k1", "v1"), ("k2", "v2"), ("k3", "v3"), ("k4", "v4")]:
        key_name = c4.get(k)
        val_name = c4.get(v)
        if key_name and val_name:
            c4_items.append(f"{key_name}包含{val_name}")
    c4_joined = "；".join(c4_items) if c4_items else "必须准备齐全规范的申报申报卷宗"
    cta = c4.get("cta_action") or "想要领取本期政策申报实操指引与避坑指南的朋友，在评论区留言对应关键词免费获取！"
    p5 = f"最后，在申报落地实操方面：{c4_title}。经营主体必须提前准备好以下关键凭据：{c4_joined}。{cta}"

    return f"{p1}\n\n{p2}\n\n{p3}\n\n{p4}\n\n{p5}"


def resolve_cards_data_for_topic(info: Dict[str, Any]) -> Dict[str, Any]:
    """根据选题元数据（合集系列 ID、四维矩阵维度、核验事实卡）自动组装四张高保真卡片数据。"""
    sid = str(info.get("series_id") or "").strip()
    dim = str(info.get("dimension") or info.get("series_dimension") or "").strip()
    auth = info.get("authority_name") or "农业农村部标准规范"
    std = info.get("standard_no") or info.get("doc_no") or info.get("policy_doc_no") or ""
    evidence = info.get("evidence_summary") or ""
    title = str(info.get("title") or info.get("series_title") or "").strip()

    c0 = info.get("card0_data")
    c1 = info.get("card1_data")
    c2 = info.get("card2_data")
    c3 = info.get("card3_data")
    c4 = info.get("card4_data")
    c5 = info.get("card5_data")
    card_timings = info.get("card_timings")
    hook_timings = info.get("hook_timings")

    if not c0:
        try:
            import smart_hook_adapter
            ep_idx = info.get("episode_index") or info.get("episode") or 1
            pref = info.get("preferred_scheme") or info.get("hook_scheme")
            c0 = smart_hook_adapter.build_card_0_data(sid, int(ep_idx), info, pref)
        except Exception as e:
            c0 = None

    # 1. 五大知识合集专属卡片
    if sid == "series_greenhouse_cost_accounting" or "大棚" in title or "温室" in title:
        if not c1:
            c1 = {
                "tag": "工程标杆",
                "title": "日光温室承重钢骨架 · 三大工程红线",
                "items": [
                    {"label": "① 钢管材质壁厚：", "value": "≥ 2.0 mm", "note": "（低于1.8mm遇暴雪必塌）", "color": (239, 68, 68, 255)},
                    {"label": "② 热浸镀锌层厚：", "value": "≥ 45 μm", "note": "（防锈防腐保证 15 年以上）", "color": (52, 211, 153, 255)},
                    {"label": "③ 单棚推荐跨度：", "value": "8 ~ 12 米", "note": "（抗风≥8级，雪载≥0.35kN/㎡）", "color": (56, 189, 248, 255)},
                ],
                "warning_tag": "避坑警示",
                "warning_head": "严禁使用低价冷镀管替代热浸镀锌管！",
                "warning_desc": "冷镀锌管遇潮2年返锈穿孔，工程队跑路业主自担全损！",
            }
        if not c2:
            c2 = {
                "tag": "真实账本",
                "title": "设施大棚平米真实造价 · 2026指导基准",
                "cost_lines": [
                    {"type": "普通简易单拱冷棚：", "cost": "35 ~ 48 元/㎡", "suit": "(适合西瓜/叶菜)"},
                    {"type": "砖墙双拱日光温室：", "cost": "85 ~ 125 元/㎡", "suit": "(北方越冬保暖)"},
                    {"type": "全自动连体智能温室：", "cost": "160 ~ 240 元/㎡", "suit": "(电动外遮阳+风机)"},
                ],
                "sub_tag": "动工注意",
                "sub_title": "这三笔隐性工程开支极易被低估漏算：",
                "hidden_items": [
                    "• 变压器扩容入户：3 ~ 6 万元（50kVA以上需专门报装）",
                    "• 排灌水泥硬化渠：约 120 元/米（雨季排水防淹核心资产）",
                    "• 水肥一体化主副管网：800 ~ 1200 元/亩（降本增效必备）",
                ],
            }
        if not c3:
            c3 = {
                "tag": "合规红线",
                "title": "设施农用地合规防强拆三大铁律",
                "rules": [
                    {"head": "① 动工前必备要件：", "val": "《设施农业用地备案表》", "note": "必须经乡镇人民政府审核并报县级自规局严格备案！", "color": (254, 240, 138, 255)},
                    {"head": "② 严禁非农化硬化：", "val": "地面硬化严禁超 5%", "note": "除作业通道外严禁大面积打水泥地面破坏耕作层！", "color": (239, 68, 68, 255)},
                    {"head": "③ 看护房面积红线：", "val": "单层占地 ≤ 15 ㎡", "note": "严禁超标搭建私家庄园，否则直接按大棚房违建拆除！", "color": (52, 211, 153, 255)},
                ],
                "footer_text": "请转给投资合伙人核对！杜绝大额投资因违规建设被勒令整改强拆！",
            }
        if not c4:
            c4 = {
                "tag": "核算资料",
                "title": "避坑工具包 · 底稿清册免费申领",
                "tools": [
                    {"head": "【清册一】《连体大棚平米造价核算明细表 (Excel)》", "desc": "• 包含热镀锌管、薄膜、水肥一体化各环节造价公式", "color": (254, 240, 138, 255)},
                    {"head": "【清册二】《设施农业用地备案材料清册及避坑范本》", "desc": "• 进场签约与动工申报必须逐项核验的合规红线", "color": (56, 189, 248, 255)},
                ],
                "cta_keyword": "大棚",
                "cta_desc": "先核算清楚真实底账，再去施工队签约签字！",
            }
        if not c5:
            c5 = {
                "title": "日光温室与大棚造价避坑备忘录",
                "summary_points": [
                    {"head": "① 钢材选型：", "desc": "壁厚≥2.0mm，热浸镀锌≥45μm，拒绝冷镀管", "color": (56, 189, 248, 255)},
                    {"head": "② 造价基准：", "desc": "冷棚35-48元，日光温室85-125元，连体160-240元", "color": (250, 204, 21, 255)},
                    {"head": "③ 合规用地：", "desc": "取得设施用地备案表，硬化不超5%，看护房≤15㎡", "color": (248, 113, 113, 255)},
                    {"head": "④ 避坑资料：", "desc": "评论区回复「大棚」领平米造价底表与备案清册", "color": (110, 231, 183, 255)},
                ],
                "footer": "建议长按屏幕暂停截屏，转给合伙人共同核对！",
            }

    elif sid == "series_land_extension_30y" or "延包" in title:
        ep_idx = int(info.get("episode_index") or info.get("episode") or 1)
        land_timings_map = {
            1: [(27.03, 55.43), (55.52, 93.50), (93.60, 121.16), (121.26, 134.95), (135.05, 148.82)],
            2: [(28.31, 61.79), (61.89, 86.94), (87.04, 114.58), (114.68, 127.08), (127.18, 140.4)],
            3: [(26.0, 58.0), (58.1, 86.0), (86.1, 112.0), (112.1, 126.0), (126.1, 138.8)],
            4: [(25.0, 55.0), (55.1, 84.0), (84.1, 110.0), (110.1, 125.0), (125.1, 136.2)],
            5: [(26.0, 56.0), (56.1, 85.0), (85.1, 112.0), (112.1, 127.0), (127.1, 142.3)],
            6: [(25.0, 54.0), (54.1, 83.0), (83.1, 111.0), (111.1, 126.0), (126.1, 138.3)],
        }
        if ep_idx >= 2:
            try:
                from episodes_2_to_6_card_data import EPISODES_CARD_PACKAGES
                ep_pkg = EPISODES_CARD_PACKAGES.get(ep_idx, {})
                if ep_pkg:
                    if not c1:
                        c1 = ep_pkg.get("card1_data", {})
                    if not c2:
                        c2 = ep_pkg.get("card2_data", {})
                    if not c3:
                        c3 = ep_pkg.get("card3_data", {})
                    if not c4:
                        c4 = ep_pkg.get("card4_data", {})
                    if not c5:
                        c5 = ep_pkg.get("card5_data", {})
            except Exception as e:
                print(f"[KnowledgeVideoBuilder] ⚠️ 读取二轮延包第 {ep_idx} 集卡片包异常: {e}")

        if not card_timings:
            card_timings = land_timings_map.get(ep_idx, [(27.03, 55.43), (55.52, 93.50), (93.60, 121.16), (121.26, 134.95), (135.05, 148.82)])
        if not c1:
            c1 = {
                "tag": "政策基石",
                "title": "第二轮土地延包30年 · 三大法理红线",
                "items": [
                    {"label": "① 总体承包原则：", "value": "大稳定·小调整", "note": "（保持稳定绝不得随意打乱重分）", "color": (52, 211, 153, 255)},
                    {"label": "② 进城人员权益：", "value": "不得强迫退出", "note": "（自愿有偿流转或代耕托管）", "color": (56, 189, 248, 255)},
                    {"label": "③ 经营面积核实：", "value": "精准实测对账", "note": "（四至界址争议提前调处封账）", "color": (250, 204, 21, 255)},
                ],
                "warning_tag": "法理底线",
                "warning_head": "任何组织不得违规收回合法承包地！",
                "warning_desc": "家庭联产承包权受国家法律刚性保护，违规强收必担法律责任！",
            }
        if not c2:
            c2 = {
                "tag": "落地流程",
                "title": "土地延包落地四步法定程序",
                "cost_lines": [
                    {"type": "第一步：村集体核对底账：", "cost": "第1轮确权大台账", "suit": "(摸清人地对应关系)"},
                    {"type": "第二步：入户实地勘测调查：", "cost": "面积核算与界址拉尺", "suit": "(纠正历史测绘误差)"},
                    {"type": "第三步：村务栏连续公示：", "cost": "不少于 15 天", "suit": "(无异议后签字按手印)"},
                ],
                "sub_tag": "必备要件",
                "sub_title": "申报换发新证必须备齐以下四件套材料：",
                "hidden_items": [
                    "• 家庭户主与共有人身份证、户籍簿原件复印件",
                    "• 第一轮农村土地承包合同书原件",
                    "• 土地承包经营权证书及地块四至界址示意图",
                ],
            }
        if not c3:
            c3 = {
                "tag": "流转衔接",
                "title": "流转大户防毁约平移续签红线",
                "rules": [
                    {"head": "① 合同期限衔接：", "val": "自动平移顺延", "note": "承包方延包后流转合同约定继续履行条款合法有效！", "color": (52, 211, 153, 255)},
                    {"head": "② 租金调价基准：", "val": "按原合同递增幅度", "note": "村民不得以延包为由单方面无理强制大幅涨租！", "color": (254, 240, 138, 255)},
                    {"head": "③ 地上设施补偿：", "val": "设立清算免责条款", "note": "大棚喷灌等固定资产须白纸黑字明确归属与赔偿！", "color": (239, 68, 68, 255)},
                ],
                "footer_text": "建议在延包前签署补充平移协议，村集体鉴证盖章加固防线！",
            }
        if not c4:
            c4 = {
                "tag": "申报工具",
                "title": "第二轮延包避坑申报备忘清册",
                "tools": [
                    {"head": "【工具一】《延包政策法条对照与申报自查表》", "desc": "• 逐条对照政策红线，防止权证失效被动失地", "color": (254, 240, 138, 255)},
                    {"head": "【工具二】《土地流转延包防违约平移补充协议范本》", "desc": "• 流转大户保护大额投资不可或缺的法律防火墙", "color": (56, 189, 248, 255)},
                ],
                "cta_keyword": "延包",
                "cta_desc": "提前加固流转合同，确保承包权与经营权双安全！",
            }
        if not c5:
            c5 = {
                "title": "第二轮土地延包30年 · 权属自检备忘录",
                "summary_points": [
                    {"head": "① 承包原则：", "desc": "大稳定小调整，严禁收回进城农户合法承包地", "color": (56, 189, 248, 255)},
                    {"head": "② 延包程序：", "desc": "村集体核底账、入户实测拉尺、村务栏公示≥15天", "color": (250, 204, 21, 255)},
                    {"head": "③ 流转衔接：", "desc": "大户合同自动平移顺延，租金按原约定递增不随涨", "color": (248, 113, 113, 255)},
                    {"head": "④ 防坑工具：", "desc": "评论区回复「延包」领政策对照表与补充协议范本", "color": (110, 231, 183, 255)},
                ],
                "footer": "建议长按屏幕暂停截屏，转给合伙人共同核对！",
            }

    elif sid == "series_grain_subsidy_handbook" or "补贴" in title:
        ep_idx = int(info.get("episode_index") or info.get("episode") or 1)
        if ep_idx == 1:
            if not hook_timings:
                hook_timings = [(0.10, 22.50)]
            if not card_timings:
                card_timings = [(22.80, 52.54), (52.64, 81.60), (81.70, 105.93), (106.03, 119.03), (119.13, 133.61)]
            if not c1:
                c1 = {
                    "tag": "四大通道",
                    "title": "国家种粮大户四大核心扶持资金通道",
                    "items": [
                        {"label": "① 耕地地力保护补贴：", "value": "普惠按面积直发", "note": "（谁种归谁享，弃耕撂荒超2年停发）", "color": (52, 211, 153, 255)},
                        {"label": "② 实际种粮一次性补贴：", "value": "平抑农资成本", "note": "（针对化肥农药柴油涨价动态发放）", "color": (56, 189, 248, 255)},
                        {"label": "③ 规模大户专项奖补：", "value": "大户叠加追加", "note": "（流转超当地门槛如50/100亩专享）", "color": (250, 204, 21, 255)},
                        {"label": "④ 粮油单产提升工程：", "value": "以奖代补支持", "note": "（良种良法配套，达标高产攻关）", "color": (248, 113, 113, 255)},
                    ],
                    "warning_tag": "申报底线",
                    "warning_head": "政策铁律：谁种粮谁受益，绝不落空！",
                    "warning_desc": "依照财政部财农〔2023〕24号通知，全面自查合规足额领齐！",
                }
            if not c2:
                c2 = {
                    "tag": "真实账本",
                    "title": "种粮大户每亩真金白银补贴测算表",
                    "cost_lines": [
                        {"type": "地力保护补贴：", "cost": "80 ~ 140 元/亩", "suit": "(以各县财政核准直补为准)"},
                        {"type": "农资平抑一次性补贴：", "cost": "15 ~ 35 元/亩", "suit": "(视当季化肥涨幅动态补)"},
                        {"type": "规模主体专项奖补：", "cost": "50 ~ 150 元/亩", "suit": "(大户核心叠加增量收益)"},
                    ],
                    "sub_tag": "收益归属",
                    "sub_title": "土地流转合同必须写明补贴收益归属：",
                    "hidden_items": [
                        "• 土地流转合同原件务必明确实际种粮人享有补贴",
                        "• 村委会清册盖章确认，防止补贴打入原承包农户",
                        "• 规模达到当地50亩/100亩门槛即可申报大户叠加奖补",
                    ],
                }
            if not c3:
                c3 = {
                    "tag": "硬性要件",
                    "title": "大户申报审核三大凭证（缺一不可）",
                    "rules": [
                        {"head": "① 规范流转合同：", "val": "村委会核实盖章", "note": "合同必须明确补贴收益归属实际种粮大户，经村委三级核实！", "color": (52, 211, 153, 255)},
                        {"head": "② 农资采购发票：", "val": "对齐银行对公流水", "note": "种子化肥农药发票抬头与支付对公流水一致，证明真实投入！", "color": (56, 189, 248, 255)},
                        {"head": "③ 售粮出库过磅单：", "val": "产粮销售产销闭环", "note": "售粮凭证、称重过磅单与申报面积产量严格匹配，经得起审计抽验！", "color": (250, 204, 21, 255)},
                    ],
                    "footer_text": "三套凭证严密闭环，审计抽查账实相符，补贴足额稳妥落袋！",
                }
            if not c4:
                c4 = {
                    "tag": "领取资料",
                    "title": "种粮大户补贴申报与合规自检工具包",
                    "tools": [
                        {"head": "【资料一】《全国重点省份种粮大户补贴标准与申请资格名录》", "desc": "• 各省门槛、直补金额、追加奖补时间节点全归集", "color": (254, 240, 138, 255)},
                        {"head": "【资料二】《种粮补贴三套硬性凭证合规模板与自查表》", "desc": "• 流转合同标准条款、发票账册与过磅单产销闭环范本", "color": (56, 189, 248, 255)},
                    ],
                    "cta_keyword": "补贴",
                    "cta_desc": "评论区回复「补贴」领取名录及凭证合规模板，合规申报不漏领！",
                }
            if not c5:
                c5 = {
                    "title": "国家种粮补贴全景申报与核验备忘录",
                    "guide_text": "【全景截屏备忘】长按暂停 · 保存种粮补贴全景核验卡",
                    "four_blocks": [
                        {
                            "tag": "四大通道",
                            "title": "国家种粮大户四大核心扶持资金通道",
                            "color": (56, 189, 248, 240),
                            "outline": (56, 189, 248, 180),
                            "lines": [
                                "• 耕地地力补贴(面积直发)  • 实际种粮补贴(农资调控)",
                                "• 规模大户奖补(达标追加)  • 粮油单产提升(以奖代补)",
                            ]
                        },
                        {
                            "tag": "真实账本",
                            "title": "每亩真金白银补贴基准与法定归属铁律",
                            "color": (250, 204, 21, 240),
                            "outline": (250, 204, 21, 180),
                            "lines": [
                                "• 地力:80~140元/亩  • 农资:15~35元/亩  • 规模:50~150元/亩",
                                "★ 核心铁律: 谁种粮谁受益，土地流转合同必须写明补贴归属！",
                            ]
                        },
                        {
                            "tag": "审核要件",
                            "title": "申报审核三大凭证（缺一不可·产销闭环）",
                            "color": (220, 38, 38, 240),
                            "outline": (239, 68, 68, 180),
                            "lines": [
                                "① 规范流转合同: 村委会核实盖章，明确实际种粮人享有补贴",
                                "② 农资采购发票: 种子化肥农药发票抬头与银行对公流水一致",
                                "③ 出库售粮过磅单: 产粮销售凭证与申报面积形成产销闭环",
                            ]
                        },
                        {
                            "tag": "领取资料",
                            "title": "评论区回复「补贴」领取全国重点省份标准名录",
                            "color": (16, 185, 129, 240),
                            "outline": (16, 185, 129, 220),
                            "lines": [
                                "附赠《种粮补贴合规申报自查对照表》及三单闭环合规模板，合规落袋！"
                            ]
                        }
                    ],
                    "footer": "依据财农〔2023〕24号通知 · 规范申报 · 建议转发合伙人核对！",
                }
        else:
            if not card_timings:
                grain_timings_map = {
                    2: [(25.0, 56.19), (56.29, 85.78), (85.88, 113.06), (113.16, 126.23), (126.33, 140.23)],
                    3: [(25.0, 54.28), (54.38, 80.33), (80.43, 107.04), (107.14, 119.67), (119.77, 133.66)],
                    4: [(22.73, 53.19), (53.29, 81.29), (81.39, 109.12), (109.22, 121.85), (121.95, 136.85)],
                }
                card_timings = grain_timings_map.get(ep_idx, [(25.0, 52.54), (52.64, 81.60), (81.70, 105.93), (106.03, 119.03), (119.13, 133.61)])
            if not c1:
                c1 = {
                    "tag": "补贴目录",
                    "title": "国家种粮核心补贴三大准入标准",
                    "items": [
                        {"label": "① 耕地地力保护补贴：", "value": "谁种归谁享", "note": "（弃耕撂荒超2年一律停发）", "color": (52, 211, 153, 255)},
                        {"label": "② 实际种粮者补贴：", "value": "向大户倾斜", "note": "（流转协议必须明确补贴受益主体）", "color": (56, 189, 248, 255)},
                        {"label": "③ 稻谷小麦最低收购价：", "value": "托市收购托底", "note": "（执行国家挂牌质检收储）", "color": (250, 204, 21, 255)},
                    ],
                    "warning_tag": "申报底线",
                    "warning_head": "严禁非耕地或违法用地冒领补贴！",
                    "warning_desc": "涉农补贴建立一卡通阳光发放与全链条审计，骗补追责必罚！",
                }
            if not c2:
                c2 = {
                    "tag": "测算账本",
                    "title": "规模种粮经营主体补贴申报参考表",
                    "cost_lines": [
                        {"type": "地力保护补贴：", "cost": "80 ~ 140 元/亩", "suit": "(以当地财政局核准为准)"},
                        {"type": "实际种粮一次性补贴：", "cost": "15 ~ 35 元/亩", "suit": "(视农资价格波动动态发放)"},
                        {"type": "粮油单产提升补助：", "cost": "100 ~ 200 元/亩", "suit": "(高产创建核心示范方)"},
                    ],
                    "sub_tag": "申报要件",
                    "sub_title": "大户申报必须备齐的三份硬性凭证：",
                    "hidden_items": [
                        "• 土地流转合同原件及村委会清册盖章确认表",
                        "• 种子化肥农药采购正规发票与对公支付凭据",
                        "• 粮食收储企业收购过磅单据或销售合同",
                    ],
                }
            if not c3:
                c3 = {
                    "tag": "合规审计",
                    "title": "先建后补项目申报验收三大铁律",
                    "rules": [
                        {"head": "① 严禁未批先建：", "val": "以批复方案为准", "note": "必须严格按批复内容实施，不得擅自变更地点！", "color": (239, 68, 68, 255)},
                        {"head": "② 凭证真实严谨：", "val": "合同发票对账一致", "note": "工程采购与资金流水严密对应，严禁虚报投资额！", "color": (52, 211, 153, 255)},
                        {"head": "③ 资产管护建档：", "val": "铭牌标识长效运行", "note": "设施设备必须打标上牌，接受县市两级不定期飞行抽检！", "color": (254, 240, 138, 255)},
                    ],
                    "footer_text": "吃透申报规程，让国家强农惠农政策红利合规高效落袋！",
                }
            if not c4:
                c4 = {
                    "tag": "申报工具",
                    "title": "种粮大户补贴申报与验收自检工具包",
                    "tools": [
                        {"head": "【资料一】《2026年粮食类重点补贴申报指南与日历》", "desc": "• 掌握国家与省市申报窗口期，防止漏报过期", "color": (254, 240, 138, 255)},
                        {"head": "【资料二】《先建后补农业项目验收审计全套资料清单》", "desc": "• 施工现场拍照、设备铭牌归集与财务自查对照表", "color": (56, 189, 248, 255)},
                    ],
                    "cta_keyword": "补贴",
                    "cta_desc": "对照清单备齐材料，申报国家补贴合规更有底气！",
                }
            if not c5:
                c5 = {
                    "title": "种粮补贴申领与先建后补备忘录",
                    "summary_points": [
                        {"head": "① 申领准则：", "desc": "谁种归谁享，撂荒弃耕超2年一律停发地力补贴", "color": (56, 189, 248, 255)},
                        {"head": "② 资格凭证：", "desc": "流转合同村委盖章，农资采购发票与银行对公流水齐全", "color": (250, 204, 21, 255)},
                        {"head": "③ 先建后补：", "desc": "严格按批复方案实施，严禁未批先建、虚报投资额", "color": (248, 113, 113, 255)},
                        {"head": "④ 申报自检：", "desc": "评论区回复「补贴」领取2026申报日历与验收资料清单", "color": (110, 231, 183, 255)},
                    ],
                    "footer": "建议长按屏幕暂停截屏，转给合伙人共同核对！",
                }

    elif sid == "series_socialized_machinery_services" or "农机" in title or "田保姆" in title:
        if not c1:
            c1 = {
                "tag": "行业标杆",
                "title": "现代农机作业与社会化服务三大标准",
                "items": [
                    {"label": "① 机耕整地作业深度：", "value": "≥ 25 cm", "note": "（深松整地打破犁底层硬壳）", "color": (52, 211, 153, 255)},
                    {"label": "② 机播作业漏播率：", "value": "≤ 1.5 %", "note": "（北斗导航自动驾驶直线对齐）", "color": (56, 189, 248, 255)},
                    {"label": "③ 联合机收损失率：", "value": "小麦≤1.2% 玉米≤3%", "note": "（降损就是增产增收）", "color": (250, 204, 21, 255)},
                ],
                "warning_tag": "作业警示",
                "warning_head": "严禁违规操作农机进入未平整地块！",
                "warning_desc": "机手违规超速作业导致漏播跑墒，必须按协议承担减产赔偿！",
            }
        if not c2:
            c2 = {
                "tag": "服务账本",
                "title": "农业社会化服务全托管亩均指导价",
                "cost_lines": [
                    {"type": "耕种管收单环节托管：", "cost": "45 ~ 90 元/亩·次", "suit": "(按需下单单次机作业)"},
                    {"type": "多环节综合委托服务：", "cost": "280 ~ 450 元/亩·季", "suit": "(含种肥机全包托管)"},
                    {"type": "农机购置大额补贴：", "cost": "定额补贴 15%~30%", "suit": "(以各省农机补贴公告为准)"},
                ],
                "sub_tag": "防坑要领",
                "sub_title": "签订社会化托管合同必核的三大要件：",
                "hidden_items": [
                    "• 双方关于自然灾害减产免责条款的清晰约定",
                    "• 作业质量验收标准及第三方农艺人员评定机制",
                    "• 托管服务保证金返还节点与尾款结算方式",
                ],
            }
        if not c3:
            c3 = {
                "tag": "合规避险",
                "title": "农机购置与服务补贴申领三大风控准则",
                "rules": [
                    {"head": "① 一机一码人机合一：", "val": "出厂铭牌北斗拓印", "note": "严禁倒买倒卖套取农机补贴，违者列入黑名单！", "color": (239, 68, 68, 255)},
                    {"head": "② 服务面积精准核算：", "val": "北斗终端作业轨迹", "note": "社会化服务作业补贴严格以轨迹实测面积结算！", "color": (52, 211, 153, 255)},
                    {"head": "③ 安全作业第一责任：", "val": "持证上岗机具有检", "note": "拖拉机收割机必须年检合格，机手按规程操作！", "color": (254, 240, 138, 255)},
                ],
                "footer_text": "规范农机作业合同，构建紧密型产业共同体！",
            }
        if not c4:
            c4 = {
                "tag": "实务资料",
                "title": "农业社会化服务合同与农机作业避坑包",
                "tools": [
                    {"head": "【资料一】《农业生产托管服务规范合同范本及质量验收表》", "desc": "• 涵盖耕、种、防、收全流程责权利界定条款", "color": (254, 240, 138, 255)},
                    {"head": "【资料二】《农机作业亩均油耗成本与折旧速算工具表》", "desc": "• 经营农机合作社必算的盈亏平衡分析底稿", "color": (56, 189, 248, 255)},
                ],
                "cta_keyword": "农机",
                "cta_desc": "规范签约明确责权，让田保姆服务更放心更增效！",
            }

    elif sid == "series_disaster_prevention_weather" or "防灾" in title or "气象" in title:
        if not c1:
            c1 = {
                "tag": "应急防线",
                "title": "农业极端气象灾害应急防御三大指标",
                "items": [
                    {"label": "① 预警响应时限：", "value": "发布后 2 小时内", "note": "（迅速启动大棚加固与沟渠疏通）", "color": (239, 68, 68, 255)},
                    {"label": "② 倒春寒防冻阈值：", "value": "夜温跌破 2 ℃", "note": "（紧急开启烟熏防霜或叶面喷防冻剂）", "color": (56, 189, 248, 255)},
                    {"label": "③ 农田排涝排水指标：", "value": "24小时降至耐受线", "note": "（避免作物根系缺氧沤根烂根）", "color": (52, 211, 153, 255)},
                ],
                "warning_tag": "风控底线",
                "warning_head": "严禁麻痹大意忽视气象灾害预警！",
                "warning_desc": "农业投资靠天吃饭必须未雨绸缪，早防一天避免全季绝收！",
            }
        if not c2:
            c2 = {
                "tag": "减灾账本",
                "title": "设施与农田防灾应急投入参考表",
                "cost_lines": [
                    {"type": "大棚加固压膜线与卡槽：", "cost": "2.5 ~ 4.5 元/米", "suit": "(大风暴雪加固必备)"},
                    {"type": "农田机动应急排灌泵：", "cost": "1200 ~ 2800 元/台", "suit": "(备战汛期强降雨内涝)"},
                    {"type": "政策性农业保险保费：", "cost": "自缴 15 ~ 30 元/亩", "suit": "(政府补贴保费70%~80%)"},
                ],
                "sub_tag": "灾后恢复",
                "sub_title": "灾后 72 小时关键抢救实务举措：",
                "hidden_items": [
                    "• 尽快开沟排水排渍，清洗叶面附着泥沙",
                    "• 及时喷施磷酸二氢钾及芸苔素内酯促进生根复壮",
                    "• 立即向承保保险公司报案勘查定损登记现场",
                ],
            }
        if not c3:
            c3 = {
                "tag": "理赔避坑",
                "title": "农业保险定损理赔三大实务红线",
                "rules": [
                    {"head": "① 报案时限要快：", "val": "灾后 24 小时内报案", "note": "超出有效现场勘验时间容易引起定损争议！", "color": (239, 68, 68, 255)},
                    {"head": "② 物证留存要全：", "val": "全景远景特写三结合", "note": "拍照录像带定位水印，保留受灾真实历史记录！", "color": (52, 211, 153, 255)},
                    {"head": "③ 面积界址要准：", "val": "与投保清单完全对齐", "note": "出险地块四至界址必须与投保标的一一对应！", "color": (254, 240, 138, 255)},
                ],
                "footer_text": "科学防灾加保险托底，为农业生产构筑双重安全屏障！",
            }
        if not c4:
            c4 = {
                "tag": "应急工具",
                "title": "现代农业防灾减灾与保单理赔资料包",
                "tools": [
                    {"head": "【资料一】《农业气象灾害应急预案实操规程手册》", "desc": "• 旱、涝、霜冻、冰雹分灾种处置行动指南", "color": (254, 240, 138, 255)},
                    {"head": "【资料二】《农业保险索赔报案与定损证据留存核查表》", "desc": "• 确保定损公正、赔款足额迅速赔付到位的自检清单", "color": (56, 189, 248, 255)},
                ],
                "cta_keyword": "防灾",
                "cta_desc": "提前加固防范未然，让农业抗风险能力大大提升！",
            }

    # 2. 四维矩阵维度专属卡片
    elif dim == "customer_concerns" or "签约" in title or "流转" in title or "合同" in title:
        if not c1:
            c1 = {
                "tag": "避坑标杆",
                "title": "农业经营流转签约三大核心红线",
                "items": [
                    {"label": "① 流转地类核验：", "value": "严禁违规占用", "note": "（不得占用永久基本农田从事非农经营）", "color": (239, 68, 68, 255)},
                    {"label": "② 排灌水利权属：", "value": "明文界定权责", "note": "（汛期排水与旱季灌溉必须约定清晰）", "color": (52, 211, 153, 255)},
                    {"label": "③ 租金支付周期：", "value": "按年先付后种", "note": "（设立履约保证金与违约退出机制）", "color": (56, 189, 248, 255)},
                ],
                "warning_tag": "法务警示",
                "warning_head": "切勿使用口头协议或非规范示范文本！",
                "warning_desc": "一旦产生毁约纠纷，缺乏法定凭证将导致全额投资无法追偿！",
            }
        if not c2:
            c2 = {
                "tag": "真实账本",
                "title": "流转投资经营成本参考核算表",
                "cost_lines": [
                    {"type": "农田租金基准：", "cost": "400 ~ 900 元/亩·年", "suit": "(平原连片适度规模经营)"},
                    {"type": "基础设施维护：", "cost": "80 ~ 150 元/亩·年", "suit": "(水利渠系/机耕道修缮)"},
                    {"type": "农业生产保险：", "cost": "15 ~ 35 元/亩·年", "suit": "(政策性补贴后自缴部分)"},
                ],
                "sub_tag": "隐性成本",
                "sub_title": "投资签约前必须现场实勘的三大要件：",
                "hidden_items": [
                    "• 雨季低洼积水情况与历史最高涝水水位实地走访",
                    "• 农业变压器容量负荷与电价是否享受农业用电",
                    "• 土地流转前历史欠缴税费与承包农户确认签字",
                ],
            }
        if not c3:
            c3 = {
                "tag": "合规红线",
                "title": "农业农村部流转示范合同防坑三律",
                "rules": [
                    {"head": "① 合同主体核实：", "val": "村集体及农户双签", "note": "避免个别人私自代签导致合同被判定无效！", "color": (52, 211, 153, 255)},
                    {"head": "② 违约责任量化：", "val": "明确双倍赔偿标准", "note": "对单方面强行涨租毁约设立高额违约金防线！", "color": (254, 240, 138, 255)},
                    {"head": "③ 到期设施处置：", "val": "折价补偿或自行移走", "note": "固定资产投资处置原则提前写入附件！", "color": (239, 68, 68, 255)},
                ],
                "footer_text": "规范签约守护资本安全，让农业实体投资省心更踏实！",
            }
        if not c4:
            c4 = {
                "tag": "实操工具",
                "title": "土地流转避坑与签约全套资料包",
                "tools": [
                    {"head": "【清册一】《农村土地经营权流转规范合同范本及避坑指引》", "desc": "• 严格依据农业农村部示范文本编制的标准条款", "color": (254, 240, 138, 255)},
                    {"head": "【清册二】《农业流转项目进场实地勘测核查表》", "desc": "• 水电路、排灌、地力及法务权属 20 项自查清单", "color": (56, 189, 248, 255)},
                ],
                "cta_keyword": "流转",
                "cta_desc": "先核查清楚真实底账，再去签约交租金！",
            }

    elif dim == "policy_timeliness" or "政策" in title or "申报" in title:
        if not c1:
            c1 = {
                "tag": "政策基石",
                "title": "国家强农惠农政策申报三大准入红线",
                "items": [
                    {"label": "① 申报主体资质：", "value": "规范经营主体", "note": "（依法注册家庭农场/合作社且年审合规）", "color": (52, 211, 153, 255)},
                    {"label": "② 专款专用红线：", "value": "严禁截留挤占", "note": "（补贴项目资金须设专账核算接受审计）", "color": (239, 68, 68, 255)},
                    {"label": "③ 绩效验收标准：", "value": "实地查验建账", "note": "（先建后补项目严格按工程量实测核发）", "color": (56, 189, 248, 255)},
                ],
                "warning_tag": "审计红线",
                "warning_head": "严禁虚假包装项目套取国家财政补助！",
                "warning_desc": "财政资金全流程可追溯审计，违规套取全额追回并追究责任！",
            }
        if not c2:
            c2 = {
                "tag": "申报要领",
                "title": "涉农重点扶持项目申报参考基准",
                "cost_lines": [
                    {"type": "高标准农田建设补助：", "cost": "1500 ~ 3000 元/亩", "suit": "(平原丘陵不同区位补助)"},
                    {"type": "农机购置与应用补贴：", "cost": "按补贴目录 15%~30%", "suit": "(先进智能装备定额补贴)"},
                    {"type": "农业产业强镇示范项目：", "cost": "以项目申报批复为准", "suit": "(主导产业全链条融合发展)"},
                ],
                "sub_tag": "申报步骤",
                "sub_title": "申报项目必须提前归集的核心申报材料：",
                "hidden_items": [
                    "• 土地流转备案证明及规范流转合同（租期≥5年）",
                    "• 项目实施方案、规划设计图及投资预算明细表",
                    "• 经营主体财务报表、银行对公流水及自筹资金证明",
                ],
            }
        if not c3:
            c3 = {
                "tag": "合规审计",
                "title": "项目验收与资金拨付三大风控准则",
                "rules": [
                    {"head": "① 招投标合规性：", "val": "依法组织工程采购", "note": "达标项目必须严格履行比选或招投标程序！", "color": (52, 211, 153, 255)},
                    {"head": "② 凭证真实完整：", "val": "发票合同流水三对齐", "note": "严禁使用白条或关联交易虚增工程投资！", "color": (254, 240, 138, 255)},
                    {"head": "③ 资产管护长效：", "val": "明确资产权属移交", "note": "建成设施必须建立长效管护机制防荒废毁损！", "color": (239, 68, 68, 255)},
                ],
                "footer_text": "严格遵照申报规程实施，确保国家扶持红利合规安全落袋！",
            }
        if not c4:
            c4 = {
                "tag": "申报资料",
                "title": "国家农业扶持政策申报与避坑工具包",
                "tools": [
                    {"head": "【资料一】《2026年度农业重点项目申报指南与日历》", "desc": "• 汇总国家与部委最新支持重点及申报时间窗口", "color": (254, 240, 138, 255)},
                    {"head": "【资料二】《先建后补项目验收材料准备清单与自查手册》", "desc": "• 财务台账、施工凭证、验收报告一站式对照模板", "color": (56, 189, 248, 255)},
                ],
                "cta_keyword": "政策",
                "cta_desc": "吃透政策法规红线，申报国家扶持更有底气！",
            }

    elif dim == "industrial_features" or "设施" in title or "工程" in title or "灌溉" in title:
        if not c1:
            c1 = {
                "tag": "技术标杆",
                "title": "现代设施农业工程建设三大关键指标",
                "items": [
                    {"label": "① 水肥一体化首部压力：", "value": "≥ 0.25 MPa", "note": "（保证末端滴头出水均匀度≥85%）", "color": (52, 211, 153, 255)},
                    {"label": "② 机耕道硬化宽度：", "value": "≥ 3.5 米", "note": "（承载大型农机通行会车转弯）", "color": (56, 189, 248, 255)},
                    {"label": "③ 产地冷藏保鲜库温：", "value": "0 ~ 4 ℃ / -18 ℃", "note": "（预冷保鲜大幅降低田头损耗）", "color": (250, 204, 21, 255)},
                ],
                "warning_tag": "施工警示",
                "warning_head": "切勿贪图便宜使用非标劣质管材！",
                "warning_desc": "劣质PE管埋地遇水锤效应爆管破损，开挖维修成本翻倍！",
            }
        if not c2:
            c2 = {
                "tag": "基建账本",
                "title": "高标准农田基础设施造价核算表",
                "cost_lines": [
                    {"type": "高效节水滴灌系统：", "cost": "800 ~ 1500 元/亩", "suit": "(含过滤首部与主副管网)"},
                    {"type": "田间水泥机耕道路：", "cost": "180 ~ 260 元/米", "suit": "(厚度≥18cm抗压抗磨损)"},
                    {"type": "产地果蔬节能冷库：", "cost": "1200 ~ 2000 元/m³", "suit": "(聚氨酯保温板+制冷机组)"},
                ],
                "sub_tag": "隐性维保",
                "sub_title": "设施日常运维极易忽视的三大开销：",
                "hidden_items": [
                    "• 滴灌系统酸洗除钙清淤与过滤网定期更换费用",
                    "• 雨季防汛排涝渠系清淤除杂与塌方抢修备用金",
                    "• 农业变压器基础电费与动力用电分时计价成本",
                ],
            }
        if not c3:
            c3 = {
                "tag": "合规验收",
                "title": "设施农业工程达标验收三大底线",
                "rules": [
                    {"head": "① 设施用地合规审查：", "val": "取得乡镇备案证明", "note": "未取得设施用地备案文件一律不得动工！", "color": (239, 68, 68, 255)},
                    {"head": "② 隐蔽工程影像留存：", "val": "全流程开挖管网拍照", "note": "管网隐蔽工程验收必须有完整影像佐证！", "color": (52, 211, 153, 255)},
                    {"head": "③ 试运行水压测试：", "val": "持续保压不少于24小时", "note": "通水调试无漏点后方可签署工程移交单！", "color": (254, 240, 138, 255)},
                ],
                "footer_text": "严格遵照国家工程规范施工，打造经得起检验的长效资产！",
            }
        if not c4:
            c4 = {
                "tag": "实务工具",
                "title": "现代设施农业工程施工与验收工具包",
                "tools": [
                    {"head": "【资料一】《高标准设施农业工程量核算与报价明细表》", "desc": "• 涵盖滴灌、机耕道、大棚各环节工程量清单", "color": (254, 240, 138, 255)},
                    {"head": "【资料二】《农田水利与设施隐蔽工程验收记录范本》", "desc": "• 施工队交工验收必须签字盖章的质量把关表格", "color": (56, 189, 248, 255)},
                ],
                "cta_keyword": "设施",
                "cta_desc": "先核算清楚真实底账，再与施工单位签约！",
            }

    # 3. 兜底通用专业农业卡片
    if not c1:
        c1 = {
            "tag": "权威依据",
            "title": f"{auth} · 核心技术规范",
            "items": [
                {"label": "① 权威发布主体：", "value": auth[:12], "note": "（行业标准与技术归口部门）", "color": (52, 211, 153, 255)},
                {"label": "② 执行依据标准：", "value": (std or "国家农业技术标准")[:14], "note": "（依法合规准则）", "color": (56, 189, 248, 255)},
                {"label": "③ 核心审查要旨：", "value": (evidence or "全流程实务核验")[:14], "note": "（标准操作指引）", "color": (250, 204, 21, 255)},
            ],
            "warning_tag": "实操警示",
            "warning_head": "切勿脱离技术规程盲目粗放经营！",
            "warning_desc": "遵循国家农业标准实施，科学规避经营风险与经济损失！",
        }
    if not c2:
        c2 = {
            "tag": "真实账本",
            "title": "农业生产经营投入产出核算基准",
            "cost_lines": [
                {"type": "基础农资投入：", "cost": "300 ~ 600 元/亩", "suit": "(良种化肥有机肥配施)"},
                {"type": "机械与人工：", "cost": "200 ~ 400 元/亩", "suit": "(社会化服务机耕机收)"},
                {"type": "水利与能耗：", "cost": "80 ~ 150 元/亩", "suit": "(精准滴灌节水节电)"},
            ],
            "sub_tag": "核算要领",
            "sub_title": "核算真实成本不可忽视的隐性损耗：",
            "hidden_items": [
                "• 极端天气物候灾害带来的减产减收风险溢价",
                "• 农机折旧维护与机耕道路排灌沟渠清淤费用",
                "• 农产品集中采收期人工紧缺与时令工价上涨",
            ],
        }
    if not c3:
        c3 = {
            "tag": "合规红线",
            "title": "农业经营合规发展三大底线",
            "rules": [
                {"head": "① 严守耕地红线：", "val": "坚决遏制非农化", "note": "任何经营不得违规破坏耕作层或擅自改变用途！", "color": (239, 68, 68, 255)},
                {"head": "② 绿色生态红线：", "val": "化肥农药减量增效", "note": "科学安全用药，严格执行安全间隔期制度！", "color": (52, 211, 153, 255)},
                {"head": "③ 质量安全红线：", "val": "建立生产管理台账", "note": "农产品可追溯管理，守护老百姓舌尖上的安全！", "color": (254, 240, 138, 255)},
            ],
            "footer_text": "守牢生态与质量底线，做高品质现代农业实干家！",
        }
    if not c4:
        c4 = {
            "tag": "实操工具",
            "title": "现代农业实务操作指南与资料包",
            "tools": [
                {"head": "【资料一】《现代农业规范化生产管理实操清册》", "desc": "• 标准化种植与科学投入品核对底表", "color": (254, 240, 138, 255)},
                {"head": "【资料二】《农业经营风险自查与合规对照要点》", "desc": "• 土地、合同、补贴、用工 15 项自检清单", "color": (56, 189, 248, 255)},
            ],
            "cta_keyword": "指南",
            "cta_desc": "先核算清楚真实底账，再做投资决策！",
        }

    if not c5:
        c5 = {
            "title": f"本期核心知识与避坑备忘录",
            "summary_points": [
                {"head": "① 标杆参数：", "desc": "严守国标厚度与选型标准，拒绝偷工减料以次充好", "color": (56, 189, 248, 255)},
                {"head": "② 真实造价：", "desc": "摸清真实造价指导区间，提前预留排灌电网隐性成本", "color": (250, 204, 21, 255)},
                {"head": "③ 合规底线：", "desc": "依法办理备案审查手续，严守耕地红线与法定程序", "color": (248, 113, 113, 255)},
                {"head": "④ 行动资料：", "desc": "评论区申领本期完整核算底表与规范合同范本", "color": (110, 231, 183, 255)},
            ],
            "footer": "建议长按屏幕暂停截屏，转给合伙人共同核对！",
        }

    res = {
        "card0_data": c0,
        "card1_data": c1,
        "card2_data": c2,
        "card3_data": c3,
        "card4_data": c4,
        "card5_data": c5,
    }
    if card_timings:
        res["card_timings"] = card_timings
    if hook_timings:
        res["hook_timings"] = hook_timings
    return res




# ─────────────────────────────────────────────────────────────
# 路径B 工业级知识视频专属封面渲染引擎 (1080x1920 双平台合规)
# ─────────────────────────────────────────────────────────────
# 路径B 工业级合规专属封面渲染引擎 (1080×1920，对齐路径A规范，双平台安全区)
# ─────────────────────────────────────────────────────────────

FONT_BOLD_CANDIDATES = [
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
]
FONT_REG_CANDIDATES = [
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
]

def _kb_load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    candidates = FONT_BOLD_CANDIDATES if bold else FONT_REG_CANDIDATES
    for fp in candidates:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                continue
    return ImageFont.load_default()

def _kb_fit_font_to_width(draw: ImageDraw.ImageDraw, text: str, max_text_w: int, start_size: int, min_size: int = 18, bold: bool = True):
    sz = start_size
    while sz >= min_size:
        font = _kb_load_font(sz, bold=bold)
        bb = draw.textbbox((0, 0), text, font=font)
        tw = bb[2] - bb[0]
        th = bb[3] - bb[1]
        if tw <= max_text_w or sz == min_size:
            return font, tw, th
        sz -= 2
    font = _kb_load_font(min_size, bold=bold)
    bb = draw.textbbox((0, 0), text, font=font)
    return font, bb[2] - bb[0], bb[3] - bb[1]

def _kb_draw_side_triangles(draw: ImageDraw.ImageDraw, tx0: int, tx1: int, cy: int, color_rgb: Tuple[int, int, int]):
    draw.polygon([(tx0 - 22, cy - 8), (tx0 - 22, cy + 8), (tx0 - 10, cy)], fill=(*color_rgb, 255))
    draw.polygon([(tx1 + 22, cy - 8), (tx1 + 22, cy + 8), (tx1 + 10, cy)], fill=(*color_rgb, 255))

def select_knowledge_cover_background(
    series_info: Optional[Dict[str, Any]] = None,
    canvas_w: int = 1080,
    canvas_h: int = 1920
) -> Tuple[Optional[Image.Image], Optional[Path], Tuple[int, int, int], Tuple[int, int, int], Tuple[int, int, int]]:
    """
    【辉哥素材防重铁律 · 封面背景专属排他选图引擎】：
    1. 根据知识合集选题（粮食补贴、二轮延包、设施大棚、农机装备、防灾减灾等）定向匹配三大素材库专属子目录。
    2. 严格执行全局已用台账过滤，终身排他绝不复用，彻底杜绝多个成片封面背景相同问题！
    3. 支持自愈保障：若当前专属子目录全新可用图片不足 2 张，自动调用三大素材库在线 API（Pexels/Pixabay）实时抓取补齐。
    4. 自动提取未烘焙文字的纯净超高清农业原图，按中心安全区裁切为 1080x1920 高清画布。
    5. 返回 (base_image, chosen_asset_path, theme_color, accent_color, sub_accent)，
       保证每集封面底图 100% 独立非重且高度契合行业视觉！
    """
    series_info = series_info or {}
    sid = str(series_info.get("series_id") or series_info.get("id") or "").lower()
    dimension = str(series_info.get("dimension") or "").lower()
    stitle = str(series_info.get("series_title") or "").lower()
    ttitle = str(series_info.get("title") or "").lower()
    combined = f"{sid} {dimension} {stitle} {ttitle}"
    ep_idx = int(series_info.get("episode_index") or 1)

    # 1. 行业视觉主题色与素材子目录匹配
    if any(k in combined for k in ["subsidy", "补贴", "粮"]):
        sub_name = "粮食补贴专属"
        biz_type = "grain_field"
        custom_kws = "大田粮油 粮食丰收 小麦水稻 联合收割机"
        custom_queries = [
            "golden wheat field harvest combine harvester",
            "rice paddy harvest combine agricultural drone",
            "Asian farmer harvesting rice field agriculture",
            "corn harvest field agricultural machinery drone",
            "wheat field drone aerial agriculture landscape"
        ]
        theme_color = (217, 119, 6)    # Amber / Harvest Gold
        accent_color = (254, 240, 138)  # Warm Gold
        sub_accent = (253, 224, 71)    # Light Gold
    elif any(k in combined for k in ["30y", "land", "延包", "确权", "合同"]):
        sub_name = "二轮延包专属"
        biz_type = "land_inspection"
        custom_kws = "中国农田 农田流转 农业实勘 乡村田野"
        custom_queries = [
            "Asian farmland landscape drone view",
            "Asian rice terrace aerial drone landscape",
            "farmland aerial drone countryside inspection",
            "paddy field countryside landscape aerial",
            "green agricultural fields irrigation drone"
        ]
        theme_color = (16, 185, 129)   # Emerald
        accent_color = (254, 240, 138)  # Warm Gold
        sub_accent = (56, 189, 248)    # Cyan
    elif any(k in combined for k in ["greenhouse", "大棚", "温室"]):
        sub_name = "设施大棚专属"
        biz_type = "greenhouse"
        custom_kws = "现代温室大棚 蔬菜大棚 设施农业 智能温室"
        custom_queries = [
            "modern greenhouse interior agricultural vegetable",
            "agricultural greenhouse construction drone",
            "greenhouse vegetables modern farming technology",
            "smart greenhouse irrigation agriculture"
        ]
        theme_color = (14, 165, 233)   # Sky Blue
        accent_color = (254, 240, 138)
        sub_accent = (125, 211, 252)
    elif any(k in combined for k in ["machinery", "农机", "田保姆"]):
        sub_name = "农机服务专属"
        biz_type = "farm_machinery"
        custom_kws = "现代农机 联合收割机 拖拉机深耕"
        custom_queries = [
            "combine harvester field agriculture Asian",
            "tractor plowing field agriculture drone",
            "agricultural machinery modern farm"
        ]
        theme_color = (234, 88, 12)    # Machinery Orange
        accent_color = (254, 240, 138)
        sub_accent = (251, 146, 60)
    elif any(k in combined for k in ["weather", "防灾", "减灾", "气象"]):
        sub_name = "农业防灾专属"
        biz_type = "land_inspection"
        custom_kws = "农田水利 排涝抗旱 农田灌溉"
        custom_queries = [
            "irrigation canal farmland water agricultural",
            "farmland irrigation water canal agriculture Asian",
            "agricultural drainage irrigation field"
        ]
        theme_color = (79, 70, 229)    # Indigo
        accent_color = (254, 240, 138)
        sub_accent = (165, 180, 252)
    else:
        sub_name = "三农通用专属"
        biz_type = "land_inspection"
        custom_kws = "中国农田 田园风光 现代农业"
        custom_queries = [
            "Asian farmland landscape drone view",
            "Asian agriculture farm landscape"
        ]
        theme_color = (16, 185, 129)
        accent_color = (254, 240, 138)
        sub_accent = (56, 189, 248)

    # 2. 从三大素材库专属目录检索全新、未使用的图片素材
    target_dir = STOCK_DIR / sub_name
    target_dir.mkdir(parents=True, exist_ok=True)

    def _get_unused_images(d: Path) -> List[Path]:
        if not d.exists():
            return []
        res = []
        for ext in ("*.jpg", "*.jpeg", "*.png"):
            for p in sorted(d.glob(ext)):
                if p.is_file() and p.stat().st_size > 50 * 1024 and is_valid_agri_media(p):
                    if not is_knowledge_stock_asset_used(p):
                        res.append(p)
        return res

    candidates = _get_unused_images(target_dir)

    # 3. 自愈机制：若本选题全新可用图片不足 2 张，自动调用在线 API 抓取
    if len(candidates) < 2:
        try:
            import stock_materials
            logger.info(f"🌾 [封面素材排他自愈] 检测到 '{sub_name}' 全新可用图片储备不足 ({len(candidates)} < 2)，触发在线抓取补充...")
            res_pull = stock_materials.pull_stock_materials_by_business_type(
                business_type=biz_type,
                custom_keywords=custom_kws,
                media_type="image",
                count=6,
                target_dir=target_dir,
                custom_queries=custom_queries
            )
            candidates = _get_unused_images(target_dir)
        except Exception as e:
            logger.warning(f"⚠️ [封面素材排他自愈] 在线抓取补充封面原图异常: {e}")

    # 4. 备选方案：04_未用高质储备资产库
    if not candidates:
        reserve_dir = STOCK_DIR / "04_未用高质储备资产库"
        candidates = _get_unused_images(reserve_dir)

    # 5. 跨目录备选方案：整个 STOCK_DIR 未用图片
    if not candidates and STOCK_DIR.exists():
        for ext in ("*.jpg", "*.jpeg", "*.png"):
            for p in sorted(STOCK_DIR.rglob(ext)):
                if p.is_file() and p.stat().st_size > 50 * 1024 and is_valid_agri_media(p):
                    if not is_knowledge_stock_asset_used(p) and p not in candidates:
                        candidates.append(p)

    chosen_path: Optional[Path] = None
    base_img: Optional[Image.Image] = None

    if candidates:
        # 确定性挑选本集专属素材（优先顺位）
        chosen_path = candidates[0]
        try:
            im = Image.open(chosen_path).convert("RGBA")
            w, h = im.size
            scale = max(canvas_w / w, canvas_h / h)
            nw, nh = int(w * scale), int(h * scale)
            im = im.resize((nw, nh), Image.Resampling.LANCZOS)
            x0 = (nw - canvas_w) // 2
            y0 = (nh - canvas_h) // 2
            base_img = im.crop((x0, y0, x0 + canvas_w, y0 + canvas_h))
        except Exception as e:
            logger.warning(f"处理封面背景图异常: {e}")
            base_img = None
            chosen_path = None

    # 6. 若仍无纯净原图，尝试从未用实拍视频抽一帧纯净无字幕底图
    if not base_img and STOCK_DIR.exists():
        unused_vids = []
        for sv in sorted(target_dir.glob("*.mp4")):
            if sv.is_file() and sv.stat().st_size > 1024 * 1024 and not is_knowledge_stock_asset_used(sv):
                unused_vids.append(sv)
        if not unused_vids:
            for sv in sorted(STOCK_DIR.rglob("*.mp4")):
                if sv.is_file() and sv.stat().st_size > 1024 * 1024 and not is_knowledge_stock_asset_used(sv):
                    unused_vids.append(sv)

        if unused_vids:
            sel_vid = unused_vids[0]
            tmp_frame = STUDIO_DIR / "scratch" / f"cov_frame_{os.getpid()}_{int(time.time()*1000)}.png"
            try:
                cmd = [FFMPEG_BIN, "-y", "-ss", "2.5", "-i", str(sel_vid), "-frames:v", "1", str(tmp_frame)]
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
                if tmp_frame.exists() and tmp_frame.stat().st_size > 1000:
                    im = Image.open(tmp_frame).convert("RGBA")
                    w, h = im.size
                    scale = max(canvas_w / w, canvas_h / h)
                    nw, nh = int(w * scale), int(h * scale)
                    im = im.resize((nw, nh), Image.Resampling.LANCZOS)
                    x0 = (nw - canvas_w) // 2
                    y0 = (nh - canvas_h) // 2
                    base_img = im.crop((x0, y0, x0 + canvas_w, y0 + canvas_h))
                    tmp_frame.unlink(missing_ok=True)
                    chosen_path = sel_vid
            except Exception:
                pass

    if not base_img:
        base_img = Image.new("RGBA", (canvas_w, canvas_h), (15, 23, 42, 255))

    return base_img, chosen_path, theme_color, accent_color, sub_accent

def render_knowledge_cover(
    video_path: Optional[Path] = None,
    series_info: Optional[Dict[str, Any]] = None,
    cards_data: Optional[Dict[str, Any]] = None,
    out_cover_path: Optional[Path] = None,
    out_static_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """生成路径B工业级知识视频专属 1080x1920 高清封面图（完全对齐路径A规范，双平台安全区合规，100%素材不重复）。"""
    series_info = series_info or {}
    cards_data = cards_data or {}
    MATRIX_COVER_DIR.mkdir(parents=True, exist_ok=True)
    STATIC_DIR.mkdir(parents=True, exist_ok=True)

    series_id = series_info.get("series_id") or ""
    dimension = series_info.get("dimension") or ""
    episode_index = int(series_info.get("episode_index") or 1)
    topic_title = series_info.get("title") or "工业级农业技术标准与合规规程"
    series_title = series_info.get("series_title") or "农业农村行业技术规程 · 权威深度解读"
    doc_no = series_info.get("doc_no") or series_info.get("standard_no") or "农业农村部标准规范 · 行业官方权威发布"

    # 规范封面文件名
    clean_stem = ""
    if video_path and Path(video_path).exists():
        clean_stem = Path(video_path).stem
    if not clean_stem:
        if series_id:
            clean_stem = f"knowledge_{series_id}_ep{episode_index}"
        elif dimension:
            clean_stem = f"knowledge_dim_{dimension}_ep{episode_index}"
        else:
            clean_stem = f"knowledge_b_{int(time.time())}"

    cover_filename = f"{clean_stem}_封面.jpg"
    final_cover = out_cover_path or (MATRIX_COVER_DIR / cover_filename)
    final_static = out_static_path or (STATIC_DIR / cover_filename)

    canvas_w, canvas_h = 1080, 1920
    draw_cx = 540
    draw_x_min, draw_x_max = 184, 896
    draw_max_w = draw_x_max - draw_x_min

    # 1. 【辉哥素材防重铁律】：严格从三大素材库抽取全新、绝对排他的高质量农业原图作为背景（绝不重复使用）
    base, chosen_asset_path, theme_color, accent_color, sub_accent = select_knowledge_cover_background(
        series_info, canvas_w, canvas_h
    )

    # 叠加深色半透明遮罩增强文本对比度与高级感
    overlay = Image.new("RGBA", (canvas_w, canvas_h), (10, 15, 28, 120))
    base = Image.alpha_composite(base, overlay)
    draw = ImageDraw.Draw(base)

    # 智能清洗并拆分标题（支持 ？ ? ： : 空格 标点切分）
    clean_t = re.sub(r"【.*?】", "", topic_title).strip()
    hook_l1, hook_l2 = "", ""
    for sep in ["？", "?", "：", ":", " "]:
        if sep in clean_t:
            pts = clean_t.split(sep, 1)
            hook_l1 = pts[0].strip() + (sep if sep in ("？", "?") else "")
            hook_l2 = pts[1].strip()
            break
    if not hook_l1:
        hook_l1 = clean_t[:16]
        hook_l2 = clean_t[16:32] if len(clean_t) > 16 else "法理红线与承包期底线"

    # ═════════ 1. 顶部合集分集胶囊 (y=210..264) ═════════
    short_series = series_title.replace("第二轮", "二轮").replace("全解读", "合集").replace("指南", "合集").replace("手册", "合集")
    if "合集" not in short_series:
        short_series = short_series[:6] + "合集"
    badge_text = f"◆ {short_series} · 第 {episode_index} 集 ◆"
    f_pill, pw, ph = _kb_fit_font_to_width(draw, badge_text, max_text_w=draw_max_w - 40, start_size=26, min_size=20, bold=True)
    pill_w = min(draw_max_w, pw + 54)
    px0 = draw_cx - pill_w // 2
    px1 = draw_cx + pill_w // 2
    py0, py1 = 210, 210 + ph + 24

    draw.rounded_rectangle([(px0, py0), (px1, py1)], radius=18, fill=(15, 23, 42, 235), outline=(*theme_color, 245), width=2)
    draw.text((px0 + (pill_w - pw) // 2, py0 + 10), badge_text, font=f_pill, fill=(*sub_accent, 255))

    # ═════════ 2. 本集主标题第1行 (y=285..365) ═════════
    f_h1, w1, h1 = _kb_fit_font_to_width(draw, hook_l1, max_text_w=draw_max_w - 40, start_size=42, min_size=26, bold=True)
    half_w1 = min(draw_max_w // 2, w1 // 2 + 24)
    h1_x0, h1_x1 = draw_cx - half_w1, draw_cx + half_w1
    h1_y0 = py1 + 14
    h1_y1 = h1_y0 + h1 + 22

    draw.rounded_rectangle([(h1_x0, h1_y0), (h1_x1, h1_y1)], radius=16, fill=(10, 15, 28, 220), outline=(255, 255, 255, 120), width=1)
    draw.text((draw_cx - w1 // 2, h1_y0 + 8), hook_l1, font=f_h1, fill=(255, 255, 255, 255))

    # ═════════ 3. 本集主标题第2行高亮胶囊 (y=375..445) ═════════
    f_h2, w2, h2 = _kb_fit_font_to_width(draw, hook_l2, max_text_w=draw_max_w - 50, start_size=32, min_size=22, bold=True)
    half_w2 = min(draw_max_w // 2, w2 // 2 + 24)
    bx0, bx1 = draw_cx - half_w2, draw_cx + half_w2
    by0 = h1_y1 + 12
    by1 = by0 + h2 + 20

    draw.rounded_rectangle([(bx0, by0), (bx1, by1)], radius=16, fill=(*theme_color, 240), outline=(255, 255, 255, 230), width=2)
    draw.text((draw_cx - w2 // 2, by0 + 8), hook_l2, font=f_h2, fill=(*accent_color, 255))

    # ═════════ 4. 核心底牌与内容总体概括 HUD 卡片 (y=490..1240) ═════════
    cx0, cy0 = draw_x_min, by1 + 24
    cx1, cy1 = draw_x_max, cy0 + 720

    # 卡片外框与阴影
    draw.rounded_rectangle([(cx0 + 4, cy0 + 6), (cx1 + 4, cy1 + 6)], radius=26, fill=(0, 0, 0, 120))
    draw.rounded_rectangle([(cx0, cy0), (cx1, cy1)], radius=26, fill=(15, 23, 42, 236), outline=(*theme_color, 248), width=3)

    # 卡片顶部标题横条
    draw.rounded_rectangle([(cx0, cy0), (cx1, cy0 + 68)], radius=26, fill=(*theme_color, 242))
    draw.rectangle([(cx0, cy0 + 40), (cx1, cy0 + 68)], fill=(*theme_color, 242))

    card_header_text = "◆ 本集核心要点与法规底牌概括 ◆"
    f_ctitle, tw, _ = _kb_fit_font_to_width(draw, card_header_text, max_text_w=(cx1 - cx0) - 60, start_size=28, min_size=20, bold=True)
    tx0 = (cx0 + cx1 - tw) // 2
    draw.text((tx0, cy0 + 17), card_header_text, font=f_ctitle, fill=(255, 255, 255, 255))

    # 优先解析 4 条核心概括要点
    if not cards_data.get("card1_data") and not cards_data.get("card0_data"):
        try:
            resolved = resolve_cards_data_for_topic(series_info)
            cards_data["card0_data"] = resolved.get("card0_data")
            cards_data["card1_data"] = resolved.get("card1_data")
        except Exception:
            pass

    card1 = cards_data.get("card1_data") or cards_data.get("card0_data") or {}
    items = card1.get("items") or []

    rows = []
    for it in items[:4]:
        lbl = it.get("label", "").replace("：", "").strip()
        lbl = re.sub(r"^[①②③④\d\.\s]+", "", lbl)
        val = it.get("value", "").strip()
        note = it.get("note", "").replace("（", "").replace("）", "").strip()
        rows.append((lbl, val, note))

    if len(rows) < 4:
        warn_h = card1.get("warning_head") or series_info.get("controversy") or "严格对照部委标准规程落地落实"
        rows.append(("落地指导", "对照指标执行", warn_h[:24]))

    f_tag = _kb_load_font(21, bold=True)
    f_label = _kb_load_font(24, bold=True)

    start_ry = cy0 + 86
    row_h = 108
    for idx, (label, val, note) in enumerate(rows[:4]):
        ry = start_ry + idx * (row_h + 14)
        rx0 = cx0 + 18
        rx1 = cx1 - 18

        draw.rounded_rectangle([(rx0, ry), (rx1, ry + row_h)], radius=16, fill=(30, 41, 59, 215))

        # 序号小方块
        num_str = f"0{idx + 1}"
        draw.rounded_rectangle([(rx0 + 14, ry + 16), (rx0 + 62, ry + 58)], radius=10, fill=(*theme_color, 245))
        nb = draw.textbbox((0, 0), num_str, font=f_tag)
        draw.text((rx0 + 14 + (48 - (nb[2] - nb[0])) // 2, ry + 24), num_str, font=f_tag, fill=(*accent_color, 255))

        # 标签名称
        lbl_x = rx0 + 76
        draw.text((lbl_x, ry + 22), label, font=f_label, fill=(226, 232, 240, 255))
        lb_box = draw.textbbox((0, 0), label, font=f_label)
        lbl_w = lb_box[2] - lb_box[0]

        # 核心定性结论值 (高亮金黄色)
        max_val_w = (rx1 - 20) - (lbl_x + lbl_w + 16)
        f_val, vw, _ = _kb_fit_font_to_width(draw, val, max_text_w=max(160, max_val_w), start_size=24, min_size=18, bold=True)
        draw.text((rx1 - 20 - vw, ry + 22), val, font=f_val, fill=(*accent_color, 255))

        # 注解明细行 (第2行小字，用 - 替代 unicode 箭头，彻底杜绝方框豆腐块)
        note_text = f"- {note}" if note else f"- 对照{doc_no[:12]}规范细则"
        f_note, nw, _ = _kb_fit_font_to_width(draw, note_text, max_text_w=(rx1 - rx0 - 40), start_size=19, min_size=15, bold=False)
        draw.text((rx0 + 20, ry + 68), note_text, font=f_note, fill=(148, 163, 184, 255))

    # 卡片底部警示/依据条
    warn_box_y0 = cy1 - 92
    warn_box_y1 = cy1 - 18
    draw.rounded_rectangle([(cx0 + 18, warn_box_y0), (cx1 - 18, warn_box_y1)], radius=12, fill=(69, 10, 10, 200), outline=(239, 68, 68, 220), width=2)
    f_warn_t, wt_w, _ = _kb_fit_font_to_width(draw, f"权威依据：{doc_no}", max_text_w=(cx1 - cx0 - 64), start_size=20, min_size=15, bold=True)
    draw.text((cx0 + 28, warn_box_y0 + 12), f"权威依据：{doc_no}", font=f_warn_t, fill=(254, 202, 202, 255))
    warn_sub = card1.get("warning_desc") or "坚守政策红线与技术规程，依法依规推进项目实施"
    f_warn_s, ws_w, _ = _kb_fit_font_to_width(draw, f"合规底线：{warn_sub}", max_text_w=(cx1 - cx0 - 64), start_size=18, min_size=14, bold=False)
    draw.text((cx0 + 28, warn_box_y0 + 40), f"合规底线：{warn_sub}", font=f_warn_s, fill=(252, 165, 165, 255))

    # ═════════ 5. 底部行动引导胶囊 (y=1280..1380) ═════════
    cta_y0, cta_y1 = cy1 + 24, cy1 + 120
    draw.rounded_rectangle([(cx0, cta_y0), (cx1, cta_y1)], radius=24, fill=(15, 23, 42, 236), outline=(*accent_color, 250), width=3)
    cta_text = "部委标准与造价深度长视频 · 建议收藏备用"
    f_cta, cw, ch = _kb_fit_font_to_width(draw, cta_text, max_text_w=(cx1 - cx0 - 80), start_size=28, min_size=20, bold=True)
    cta_tx = cx0 + (cx1 - cx0 - cw) // 2
    draw.text((cta_tx, cta_y0 + 30), cta_text, font=f_cta, fill=(*accent_color, 255))
    _kb_draw_side_triangles(draw, cta_tx, cta_tx + cw, cta_y0 + 30 + ch // 2, accent_color)

    # 6. 保存高质量 JPG 并同步到 static 预览目录
    base.convert("RGB").save(final_cover, quality=95)
    try:
        shutil.copy2(final_cover, final_static)
    except Exception:
        pass

    # 【辉哥素材防重铁律】：封面底图立即登记入全局已用台账，终身排他绝不复用！
    if chosen_asset_path and Path(chosen_asset_path).exists():
        try:
            record_knowledge_used_stock_assets(
                [(Path(chosen_asset_path), 0.0, 0.0)],
                topic_info=series_info,
                output_video=final_cover
            )
            logger.info(f"🌾 [路径B封面防重] 封面专属底图 {chosen_asset_path.name} 已永久登记入全局已用素材台账！")
        except Exception as e:
            logger.warning(f"登记封面底图素材台账异常: {e}")

    ts = int(time.time())
    cover_url = f"/static/knowledge_videos/{final_static.name}?t={ts}"
    return {
        "success": True,
        "cover_path": str(final_cover.resolve()),
        "cover_url": cover_url,
        "poster_url": cover_url,
        "filename": final_cover.name,
        "size_bytes": final_cover.stat().st_size,
        "used_bg_asset": str(chosen_asset_path.resolve()) if chosen_asset_path else ""
    }


class KnowledgeVideoBuilder:
    """全功能知识型长视频装配与压制管线。"""

    def __init__(self, output_dir: Optional[Path] = None):
        self.output_dir = output_dir or OUTPUT_DIR
        self.static_dir = STATIC_DIR
        self.renderer = KnowledgeCardRenderer()

    def ensure_stock_assets_for_topic(
        self,
        topic_info: Dict[str, Any],
        min_fresh_videos: int = 16,
        min_fresh_images: int = 16,
        auto_pull: bool = True
    ) -> Dict[str, Any]:
        """
        三大素材库在线智能保障机制（方案A：100% 纯三大素材库免版权保障）：
        根据当前知识合集类型（二轮延包、设施大棚、粮食补贴、农机服务、防灾减灾等），
        智能检测对应专属子目录及全库的【全新未用 (Fresh)】素材量。
        若全新未用素材不足（视频 < min_fresh_videos 或 图片 < min_fresh_images），
        自动调用三大素材库在线 API（Pexels / Pixabay）进行定向高画质补充，
        杜绝非农张冠李戴、画面枯竭，并从源头保证素材绝对不重复使用！
        """
        series_id = str(topic_info.get("series_id") or topic_info.get("id") or "").strip()
        title = str(topic_info.get("series_title") or topic_info.get("title") or "").strip()
        evidence = str(topic_info.get("evidence_summary") or "").strip()
        combined = f"{series_id} {title} {evidence}".lower()
        sid = series_id.lower()

        if "subsidy" in sid or "补贴" in combined or "粮" in combined:
            sub_name = "粮食补贴专属"
            biz_type = "grain_field"
            custom_kws = "大田粮油 粮食丰收 小麦水稻 联合收割机"
            custom_queries = [
                "golden wheat field harvest combine harvester",
                "rice paddy harvest combine agricultural drone",
                "Asian farmer harvesting rice field agriculture",
                "combine harvester unloading wheat grain tractor",
                "corn harvest field agricultural machinery drone",
                "wheat field drone aerial agriculture landscape"
            ]
        elif "30y" in sid or "land" in sid or "延包" in combined:
            sub_name = "二轮延包专属"
            biz_type = "land_inspection"
            custom_kws = "中国农田 农田流转 农业实勘 乡村田野"
            custom_queries = [
                "Asian farmland landscape drone view",
                "Asian rice terrace aerial drone landscape",
                "farmland aerial drone countryside inspection",
                "paddy field countryside landscape aerial",
                "green agricultural fields irrigation drone"
            ]
        elif "greenhouse" in sid or "大棚" in combined or "温室" in combined:
            sub_name = "设施大棚专属"
            biz_type = "greenhouse"
            custom_kws = "现代温室大棚 蔬菜大棚 设施农业 智能温室"
            custom_queries = [
                "modern greenhouse interior agricultural vegetable",
                "agricultural greenhouse construction drone",
                "greenhouse vegetables modern farming technology",
                "smart greenhouse irrigation agriculture"
            ]
        elif "农机" in combined or "machinery" in combined or "田保姆" in combined:
            sub_name = "农机服务专属"
            biz_type = "farm_machinery"
            custom_kws = "现代农机 联合收割机 拖拉机深耕"
            custom_queries = [
                "combine harvester field agriculture Asian",
                "tractor plowing field agriculture drone",
                "agricultural machinery modern farm"
            ]
        elif "防灾" in combined or "气象" in combined or "weather" in combined:
            sub_name = "农业防灾专属"
            biz_type = "land_inspection"
            custom_kws = "农田水利 排涝抗旱 农田灌溉"
            custom_queries = [
                "irrigation canal farmland water agricultural",
                "farmland irrigation water canal agriculture Asian",
                "agricultural drainage irrigation field"
            ]
        else:
            sub_name = "三农通用专属"
            biz_type = "land_inspection"
            custom_kws = "中国农田 田园风光 现代农业"
            custom_queries = [
                "Asian farmland landscape drone view",
                "Asian agriculture farm landscape"
            ]

        target_dir = STOCK_DIR / sub_name
        target_dir.mkdir(parents=True, exist_ok=True)

        existing_videos = [v for v in target_dir.glob("*.mp4") if v.is_file() and v.stat().st_size > 1024 * 1024 and is_valid_agri_media(v) and get_media_duration(v) > 1.0]
        existing_images = [img for ext in ("*.jpg", "*.jpeg", "*.png") for img in target_dir.glob(ext) if img.is_file() and img.stat().st_size > 50 * 1024 and is_valid_agri_media(img)]

        # 【辉哥去重铁律】：严格按【全新未使用】的素材计算真实缺口
        fresh_videos = [v for v in existing_videos if not is_knowledge_stock_asset_used(v)]
        fresh_images = [img for img in existing_images if not is_knowledge_stock_asset_used(img)]

        needed_videos = max(0, min_fresh_videos - len(fresh_videos))
        needed_images = max(0, min_fresh_images - len(fresh_images))

        pulled_assets = []
        if auto_pull and (needed_videos > 0 or needed_images > 0):
            try:
                import stock_materials
                logger.info(f"🌾 [三大素材库100%全新未用保障] 检测到 '{sub_name}' 全新可用素材储备 (全新视频: {len(fresh_videos)}/{min_fresh_videos}, 全新图片: {len(fresh_images)}/{min_fresh_images})，触发在线 API 自动抓取全新素材...")

                # 补充专属高清视频（多拉 2 段作为安全冗余）
                if needed_videos > 0:
                    res_v = stock_materials.pull_stock_materials_by_business_type(
                        business_type=biz_type,
                        custom_keywords=custom_kws,
                        media_type="video",
                        count=needed_videos + 2,
                        target_dir=target_dir,
                        custom_queries=custom_queries
                    )
                    items_v = res_v.get("items") or res_v.get("downloaded_assets") or []
                    pulled_assets.extend(items_v)

                # 补充专属高清图片（多拉 2 张作为安全冗余）
                if needed_images > 0:
                    res_img = stock_materials.pull_stock_materials_by_business_type(
                        business_type=biz_type,
                        custom_keywords=custom_kws,
                        media_type="image",
                        count=needed_images + 2,
                        target_dir=target_dir,
                        custom_queries=custom_queries
                    )
                    items_i = res_img.get("items") or res_img.get("downloaded_assets") or []
                    pulled_assets.extend(items_i)
            except Exception as e:
                logger.warning(f"⚠️ [三大素材库在线保障] 自动在线补充素材遇到非致命异常: {e}")

        final_videos = [v for v in target_dir.glob("*.mp4") if v.is_file() and v.stat().st_size > 1024 * 1024 and is_valid_agri_media(v) and get_media_duration(v) > 1.0]
        final_images = [img for ext in ("*.jpg", "*.jpeg", "*.png") for img in target_dir.glob(ext) if img.is_file() and img.stat().st_size > 50 * 1024 and is_valid_agri_media(img)]

        final_fresh_v = [v for v in final_videos if not is_knowledge_stock_asset_used(v)]
        final_fresh_i = [img for img in final_images if not is_knowledge_stock_asset_used(img)]

        return {
            "sub_name": sub_name,
            "target_dir": target_dir,
            "video_count": len(final_videos),
            "image_count": len(final_images),
            "fresh_video_count": len(final_fresh_v),
            "fresh_image_count": len(final_fresh_i),
            "pulled_count": len(pulled_assets)
        }

    def get_stock_video_pool(self, topic_info: Optional[Dict[str, Any]] = None) -> List[Path]:
        """检索素材库中所有可用的 MP4 实景视频（【方案A】100% 纯三大素材库免版权高清视频，严格过滤已使用素材）。"""
        pool = []
        topic_sub_dir = None
        if topic_info:
            sid = str(topic_info.get('series_id', '')).lower()
            combined = f"{topic_info.get('series_title', '')} {topic_info.get('title', '')}".lower()
            if "subsidy" in sid or "补贴" in combined or "粮" in combined:
                topic_sub_dir = STOCK_DIR / "粮食补贴专属"
            elif "30y" in sid or "land" in sid or "延包" in combined:
                topic_sub_dir = STOCK_DIR / "二轮延包专属"
            elif "greenhouse" in sid or "大棚" in combined or "温室" in combined:
                topic_sub_dir = STOCK_DIR / "设施大棚专属"
            elif "machinery" in sid or "农机" in combined:
                topic_sub_dir = STOCK_DIR / "农机服务专属"
            elif "weather" in sid or "防灾" in combined:
                topic_sub_dir = STOCK_DIR / "农业防灾专属"

        # 0. 极高优先级：如果存在当前选题专属子目录，优先引入专属三大素材库镜头（严格过滤已使用素材）
        if topic_sub_dir and topic_sub_dir.exists():
            for v in sorted(topic_sub_dir.glob("*.mp4")):
                if v.is_file() and v.stat().st_size > 1024 * 1024 and is_valid_agri_media(v) and get_media_duration(v) > 1.0:
                    if is_knowledge_stock_asset_used(v):
                        continue
                    if v not in pool:
                        pool.append(v)

        # 1. 【方案A铁律】：100% 纯三大素材库，只引入三大素材库专区中其他高质量农业实景视频（严格过滤已使用素材）
        if STOCK_DIR.exists():
            for v in sorted(STOCK_DIR.rglob("*.mp4")):
                if v.is_file() and v.stat().st_size > 1024 * 1024:
                    if not is_valid_agri_media(v) or get_media_duration(v) <= 1.0:
                        continue
                    if is_knowledge_stock_asset_used(v):
                        continue
                    if v not in pool:
                        pool.append(v)
        return pool

    def get_stock_image_pool(self, topic_info: Optional[Dict[str, Any]] = None) -> List[Path]:
        """检索三大素材库专区中所有高清晰度农田、农耕、大棚及乡村土地实景图片（【方案A】100% 纯三大素材库免版权图片，严格过滤已使用素材）。"""
        img_pool = []
        topic_sub_dir = None
        if topic_info:
            sid = str(topic_info.get('series_id', '')).lower()
            combined = f"{topic_info.get('series_title', '')} {topic_info.get('title', '')}".lower()
            if "subsidy" in sid or "补贴" in combined or "粮" in combined:
                topic_sub_dir = STOCK_DIR / "粮食补贴专属"
            elif "30y" in sid or "land" in sid or "延包" in combined:
                topic_sub_dir = STOCK_DIR / "二轮延包专属"
            elif "greenhouse" in sid or "大棚" in combined or "温室" in combined:
                topic_sub_dir = STOCK_DIR / "设施大棚专属"
            elif "machinery" in sid or "农机" in combined:
                topic_sub_dir = STOCK_DIR / "农机服务专属"
            elif "weather" in sid or "防灾" in combined:
                topic_sub_dir = STOCK_DIR / "农业防灾专属"

        # 0. 极高优先级：选题专属高清图片（严格过滤已使用素材）
        if topic_sub_dir and topic_sub_dir.exists():
            for ext in ("*.jpg", "*.jpeg", "*.png"):
                for img in sorted(topic_sub_dir.glob(ext)):
                    if img.is_file() and img.stat().st_size > 50 * 1024 and is_valid_agri_media(img):
                        if is_knowledge_stock_asset_used(img):
                            continue
                        if img not in img_pool:
                            img_pool.append(img)

        # 1. 【方案A铁律】：100% 纯三大素材库，只从 STOCK_DIR (三大素材库专区) 获取免版权图片（严格过滤已使用素材）
        if STOCK_DIR.exists():
            for ext in ("*.jpg", "*.jpeg", "*.png"):
                for img in sorted(STOCK_DIR.rglob(ext)):
                    if img.is_file() and img.stat().st_size > 50 * 1024:
                        if not is_valid_agri_media(img):
                            continue
                        if is_knowledge_stock_asset_used(img):
                            continue
                        if img not in img_pool:
                            img_pool.append(img)
        return img_pool

    def select_clips_for_duration(self, target_duration: float, topic_info: Optional[Dict[str, Any]] = None) -> List[Tuple[Path, float, float]]:
        """为目标时长智能挑选高画质片段（对应合集三大素材库专属视频+图片，【辉哥铁律】绝对不重复使用任何素材，单集零自重，跨集跨视频终身排他）。"""
        needed_target = target_duration + 5.0  # 预留5秒余量

        # 1. 动态精算当前视频所需全新独立素材数量（平均每个视频片段 6.0s，图片 5.0s）
        est_clips = max(20, int(needed_target / 5.5) + 4)
        needed_v_cnt = max(10, est_clips // 2 + 2)
        needed_i_cnt = max(10, est_clips // 2 + 2)

        # 2. 检查全新可用储备并触发自动在线补充
        if topic_info:
            try:
                self.ensure_stock_assets_for_topic(topic_info, min_fresh_videos=needed_v_cnt, min_fresh_images=needed_i_cnt)
            except Exception as e:
                logger.warning(f"⚠️ 在线检查全新素材储备异常: {e}")

        # 3. 提取 100% 全新、绝无重复的视频池与图片池（已在 get_stock_*_pool 内严格剔除全局已用素材）
        video_pool = self.get_stock_video_pool(topic_info=topic_info)
        img_pool = self.get_stock_image_pool(topic_info=topic_info)

        if not video_pool and not img_pool:
            logger.error("❌ 未在三大素材库中检索到任何全新未使用的实景素材！")
            return []

        # 4. 区分当前选题专属全新素材与通用全新素材
        topic_sub_dir = None
        if topic_info:
            sid = str(topic_info.get('series_id', '')).lower()
            combined = f"{topic_info.get('series_title', '')} {topic_info.get('title', '')}".lower()
            if "subsidy" in sid or "补贴" in combined or "粮" in combined:
                topic_sub_dir = STOCK_DIR / "粮食补贴专属"
            elif "30y" in sid or "land" in sid or "延包" in combined:
                topic_sub_dir = STOCK_DIR / "二轮延包专属"
            elif "greenhouse" in sid or "大棚" in combined or "温室" in combined:
                topic_sub_dir = STOCK_DIR / "设施大棚专属"
            elif "machinery" in sid or "农机" in combined:
                topic_sub_dir = STOCK_DIR / "农机服务专属"
            elif "weather" in sid or "防灾" in combined:
                topic_sub_dir = STOCK_DIR / "农业防灾专属"

        topic_v_fresh = [v for v in video_pool if topic_sub_dir and v.is_relative_to(topic_sub_dir)]
        other_v_fresh = [v for v in video_pool if v not in topic_v_fresh]
        # 专属优先排序
        avail_videos = topic_v_fresh + other_v_fresh

        topic_i_fresh = [img for img in img_pool if topic_sub_dir and img.is_relative_to(topic_sub_dir)]
        other_i_fresh = [img for img in img_pool if img not in topic_i_fresh]
        avail_images = topic_i_fresh + other_i_fresh

        clips = []
        cur_dur = 0.0
        used_in_this_video = set()

        # 5. 黄金开场片段选择（必须是全新未用镜头）
        opening_clip = None
        if avail_videos:
            opening_clip = avail_videos.pop(0)
            used_in_this_video.add(opening_clip)
            act_dur = get_media_duration(opening_clip)
            dur0 = min(max(3.5, act_dur - 0.2), 8.0)
            clips.append((opening_clip, 0.0, dur0))
            cur_dur += dur0

        # 6. 动静交替编排（视频 5~8s + Ken Burns 动效图片 5s 交替），单集自身绝对零自重，每个素材只取一次！
        step = 0
        while cur_dur < needed_target:
            if step % 2 == 0 and avail_images:
                img = avail_images.pop(0)
                used_in_this_video.add(img)
                dur = 5.0
                clips.append((img, 0.0, dur))
                cur_dur += dur
            elif avail_videos:
                vid = avail_videos.pop(0)
                used_in_this_video.add(vid)
                act_dur = get_media_duration(vid)
                dur = min(max(4.0, act_dur - 0.2), 8.0)
                clips.append((vid, 0.0, dur))
                cur_dur += dur
            elif avail_images:
                img = avail_images.pop(0)
                used_in_this_video.add(img)
                dur = 5.0
                clips.append((img, 0.0, dur))
                cur_dur += dur
            else:
                # 极端情况下若素材池刚好用尽，尝试在线即时拉取补充全新素材
                if topic_info:
                    logger.info(f"🌾 [动态增量拉取] 拼装当前视频需要更多全新素材，触发在线补充 (当前已选 {len(clips)} 个，累计 {cur_dur:.1f}s)...")
                    try:
                        self.ensure_stock_assets_for_topic(topic_info, min_fresh_videos=len(video_pool) + 6, min_fresh_images=len(img_pool) + 6)
                        more_v = [v for v in self.get_stock_video_pool(topic_info) if v not in used_in_this_video]
                        more_i = [img for img in self.get_stock_image_pool(topic_info) if img not in used_in_this_video]
                        avail_videos.extend(more_v)
                        avail_images.extend(more_i)
                    except Exception as e:
                        logger.warning(f"⚠️ 动态补充拉取异常: {e}")
                if not avail_videos and not avail_images:
                    logger.warning(f"⚠️ 全新未用素材已全部消耗完毕，已拼装 {len(clips)} 个不重复镜头 (时长 {cur_dur:.1f}s)，坚决杜绝循环复用！")
                    break
            step += 1

        logger.info(f"🌾 [路径B素材防重] 本集成功挑选 {len(clips)} 个 100% 独立全新的三大素材库镜头 (时长 {cur_dur:.1f}s, 目标 {target_duration:.1f}s)！")
        return clips


    def assemble_background_video(
        self,
        clips: List[Tuple[Path, float, float]],
        out_mp4: Path,
        work_dir: Path,
        progress_callback: Optional[Callable[[int, str], None]] = None,
    ) -> Path:
        """多段实景与 Ken Burns 动效图片无缝缩放、居中裁剪至 1080x1920 竖屏 30fps 并快速流拷贝/拼接。"""
        concat_list = work_dir / "concat_list.txt"
        concat_lines = []
        total_clips = len(clips)
        for idx, (vp, st_sec, dur_sec) in enumerate(clips, 1):
            if progress_callback:
                pct = 52 + int((idx / max(1, total_clips)) * 22)
                progress_callback(pct, f"正在切片与校准实景背景 ({idx}/{total_clips})...")
            chunk_mp4 = work_dir / f"bg_chunk_{idx:02d}.mp4"
            if not chunk_mp4.exists():
                if vp.suffix.lower() in [".jpg", ".jpeg", ".png"]:
                    # 消除亚像素截断抖动与缩放猝停：采用 2x 超采样(2160x3840)画布 + 基于总帧数的连续平滑时间缩放 + Lanczos 高质下采样
                    total_frames = max(1, int(dur_sec * 30))
                    cmd = [
                        FFMPEG_BIN, "-y",
                        "-loop", "1",
                        "-framerate", "30",
                        "-i", str(vp),
                        "-vf", (
                            f"scale=2160:3840:force_original_aspect_ratio=increase,crop=2160:3840,"
                            f"zoompan=z='1.0+0.065*(on/{total_frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={total_frames}:s=2160x3840:fps=30,"
                            f"scale=1080:1920:flags=lanczos"
                        ),
                        "-t", f"{dur_sec:.2f}",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                        str(chunk_mp4)
                    ]
                else:
                    # 实景视频居中裁剪并统一转码为标准 1080x1920 30fps yuv420p
                    cmd = [
                        FFMPEG_BIN, "-y",
                        "-ss", f"{st_sec:.2f}",
                        "-t", f"{dur_sec:.2f}",
                        "-i", str(vp),
                        "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30",
                        "-an",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                        str(chunk_mp4)
                    ]
                subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            concat_lines.append(f"file '{chunk_mp4.resolve()}'")

        concat_list.write_text("\n".join(concat_lines), encoding="utf-8")
        if progress_callback:
            progress_callback(75, "实景切片校准完成，正在执行高精平滑拼接 (Ultrafast 30fps)...")

        # 核心时间戳防护水闸：
        # 绝不使用 -c copy 拼接跨文件源切片！因为多段切片源的时间基准与B帧序列各异，-c copy 会产生上千次 PTS 倒退与时间戳跳变，
        # 进而导致下游 FFmpeg overlay 滤镜误判到达流末尾 (EOF)，造成视频后半段卡片与字幕全部丢失。
        # 此处采用 libx264 ultrafast 转码拼接，仅耗时 8-10 秒，输出 100% 单调递增、零时间戳倒退的标准 30fps 背景基底。
        cmd_concat = [
            FFMPEG_BIN, "-y",
            "-f", "concat", "-safe", "0",
            "-i", str(concat_list),
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-pix_fmt", "yuv420p",
            str(out_mp4)
        ]
        subprocess.run(cmd_concat, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return out_mp4

    def build_topic_cards(self, series_info: Dict[str, Any], work_dir: Path) -> Dict[str, Path]:
        """根据合集或四维选题元数据构建高保真图层卡片（含开场 Card 0 钩子卡片与片尾总览备忘录截图卡）。"""
        header_png = work_dir / "overlay_header.png"
        card0_png = work_dir / "overlay_card0.png"
        card1_png = work_dir / "overlay_card1.png"
        card2_png = work_dir / "overlay_card2.png"
        card3_png = work_dir / "overlay_card3.png"
        card4_png = work_dir / "overlay_card4.png"
        card5_png = work_dir / "overlay_card5.png"

        series_title = series_info.get("series_title") or series_info.get("title") or "设施大棚造价真实账本与防坑指南"
        doc_no = series_info.get("doc_no") or series_info.get("standard_no") or "农业农村部标准规范 · 行业官方权威发布"

        # 1. Header 权威依据顶部条（避开 0~200px 顶部遮挡层）
        self.renderer.render_header(series_title, doc_no, header_png)

        # 2. 自动智能组装 Card 0 ~ 5 结构化数据（支持外部微调参数优先注入）
        resolved = resolve_cards_data_for_topic(series_info)
        c0_data = series_info.get("card0_data") or resolved.get("card0_data")
        c1_data = series_info.get("card1_data") or resolved.get("card1_data")
        c2_data = series_info.get("card2_data") or resolved.get("card2_data")
        c3_data = series_info.get("card3_data") or resolved.get("card3_data")
        c4_data = series_info.get("card4_data") or resolved.get("card4_data")
        c5_data = series_info.get("card5_data") or resolved.get("card5_data")

        has_c0 = False
        if c0_data:
            try:
                self.renderer.render_card_0_hook(c0_data, card0_png)
                has_c0 = card0_png.exists() and card0_png.stat().st_size > 1000
            except Exception as e:
                print(f"[KnowledgeVideoBuilder] ⚠️ Card 0 钩子卡片渲染跳过: {e}")
                has_c0 = False

        self.renderer.render_card_1_metrics(c1_data, card1_png)
        self.renderer.render_card_2_costs(c2_data, card2_png)
        self.renderer.render_card_3_compliance(c3_data, card3_png)
        self.renderer.render_card_4_toolkit(c4_data, card4_png)
        self.renderer.render_card_5_summary(c5_data, card5_png)

        return {
            "header": header_png,
            "card0": card0_png if has_c0 else None,
            "card1": card1_png,
            "card2": card2_png,
            "card3": card3_png,
            "card4": card4_png,
            "card5": card5_png,
            "card_timings": series_info.get("card_timings") or resolved.get("card_timings"),
            "hook_timings": series_info.get("hook_timings") or resolved.get("hook_timings"),
        }

    def _auto_heal_voice_and_vtt(self, series_id: str, episode_idx: int, topic_info: Dict[str, Any]):
        """自愈机制：当合集专属音频或字幕缺失时，调用工作台内置官方专家音色库自动生成，杜绝防串车报错中断"""
        import topic_series_engine as tse
        import smart_hook_adapter
        import api_video

        VOICE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        out_mp3 = VOICE_CACHE_DIR / f"{series_id}_ep{episode_idx}.mp3"
        out_vtt = VOICE_CACHE_DIR / f"{series_id}_ep{episode_idx}.vtt"

        if out_mp3.exists() and out_vtt.exists():
            return

        # 1. 尝试从合集蓝图中找到该集配置
        series_cfg = tse.KNOWLEDGE_COLLECTION_SERIES.get(series_id, {})
        episodes = series_cfg.get("episodes", [])
        ep_cfg = None
        for ep in episodes:
            if int(ep.get("episode", 1)) == episode_idx:
                ep_cfg = ep
                break

        # 2. 构造黄金开场文案
        opening_script = ""
        try:
            adapted_hook = smart_hook_adapter.build_adapted_opening_script(
                series_id=series_id,
                episode_index=episode_idx
            )
            opening_script = adapted_hook.get("full_opening", "")
        except Exception as e:
            print(f"[KnowledgeVideoBuilder] ⚠️ 自愈钩子构造跳过: {e}")

        # 3. 收集正文段落（优先采用 750~850 字深度长口播文案，杜绝 20 秒短残视频）
        script_text = (
            (ep_cfg.get("copywriting") if ep_cfg else None)
            or topic_info.get("copywriting")
        )
        if not script_text or len(script_text.strip()) < 400:
            content_paras = (ep_cfg.get("paragraphs") if ep_cfg else None) or topic_info.get("paragraphs")
            if content_paras and sum(len(p) for p in content_paras) >= 500:
                paragraphs = []
                if opening_script:
                    paragraphs.append(opening_script)
                paragraphs.extend(content_paras)
                script_text = "\n\n".join(paragraphs)
            else:
                cards_for_synth = {
                    "card1_data": (ep_cfg.get("card1_data") if ep_cfg else None) or topic_info.get("card1_data"),
                    "card2_data": (ep_cfg.get("card2_data") if ep_cfg else None) or topic_info.get("card2_data"),
                    "card3_data": (ep_cfg.get("card3_data") if ep_cfg else None) or topic_info.get("card3_data"),
                    "card4_data": (ep_cfg.get("card4_data") if ep_cfg else None) or topic_info.get("card4_data"),
                }
                script_text = synthesize_deep_knowledge_script(topic_info, cards_for_synth)

        full_text = script_text.strip()
        if not full_text.strip():
            print(f"[KnowledgeVideoBuilder] ⚠️ 自愈文本为空，跳过自愈")
            return

        # 4. 调用工作台官方播音角色库
        print(f"[KnowledgeVideoBuilder] 🎙️ [内生自愈] 调用工作台官方播音角色 (mandarin_male_expert) 补齐音频与标点字幕: {out_mp3.name}")
        api_video.do_tts(
            text=full_text,
            out_path=out_mp3,
            voice_role_id="mandarin_male_expert",
            speed_boost_pct=0
        )

    def generate(
        self,
        topic_info: Dict[str, Any],
        voice_path: Optional[Path] = None,
        vtt_path: Optional[Path] = None,
        bgm_name: str = "neutral_policy_deep_dive.mp3",
        custom_output_filename: Optional[str] = None,
        custom_output_path: Optional[Path] = None,
        progress_callback: Optional[Callable[[int, str], None]] = None,
    ) -> Dict[str, Any]:
        """全流程知识视频合成调度入口。"""
        start_time = time.time()
        session_id = f"kv_{int(time.time())}_{os.getpid()}"
        work_dir = self.output_dir / f"work_{session_id}"
        work_dir.mkdir(parents=True, exist_ok=True)

        print(f"[KnowledgeVideoBuilder] 🚀 启动全量知识视频合成: {topic_info.get('title', '未知标题')}")
        if progress_callback:
            progress_callback(32, "正在准备专属口播音频与字幕 VTT 对齐...")

        # 1. 准备口播音频与字幕 VTT（严格合集隔离与防串车强校验）
        series_id = topic_info.get("series_id") or ""
        episode_idx = topic_info.get("episode_index") or topic_info.get("episode") or 1

        voice_file = voice_path or (Path(topic_info["voice_path"]) if topic_info.get("voice_path") else None)
        vtt_file = vtt_path or (Path(topic_info["vtt_path"]) if topic_info.get("vtt_path") else None)

        # 优先从合集专属缓存中解析 {series_id}_ep{episode_idx}.mp3 / {series_id}.mp3
        if not voice_file or not voice_file.exists():
            if series_id:
                ep_candidates = [
                    VOICE_CACHE_DIR / f"{series_id}_ep{episode_idx}.mp3",
                    VOICE_CACHE_DIR / f"{series_id}.mp3",
                    VOICE_CACHE_DIR / f"{series_id}_voice.mp3",
                ]
                for cand in ep_candidates:
                    if cand.exists():
                        cand_dur = get_media_duration(cand)
                        if cand_dur < 60.0:
                            print(f"[KnowledgeVideoBuilder] ⚠️ 发现残缺口播音频缓存: {cand.name} (时长仅 {cand_dur:.1f}s < 60s)，坚决丢弃并重新合成工业级足额音频...")
                            try:
                                cand.unlink(missing_ok=True)
                                cand.with_suffix(".vtt").unlink(missing_ok=True)
                            except Exception:
                                pass
                            continue
                        voice_file = cand
                        break

        if not vtt_file or not vtt_file.exists():
            if series_id:
                ep_vtt_candidates = [
                    VOICE_CACHE_DIR / f"{series_id}_ep{episode_idx}.vtt",
                    VOICE_CACHE_DIR / f"{series_id}.vtt",
                    VOICE_CACHE_DIR / f"{series_id}_voice.vtt",
                ]
                for cand in ep_vtt_candidates:
                    if cand.exists():
                        vtt_file = cand
                        break

        # 1.1 若音频或字幕缺失且指定了合集 series_id，触发内生自愈补齐机制（杜绝防串车异常中断）
        if (not voice_file or not voice_file.exists() or not vtt_file or not vtt_file.exists()) and series_id:
            try:
                print(f"[KnowledgeVideoBuilder] 🎙️ [防串车隔离] 触发合集 '{series_id}' 第{episode_idx}集口播音频与字幕内生自愈生成...")
                self._auto_heal_voice_and_vtt(series_id, int(episode_idx), topic_info)
                cand_mp3 = VOICE_CACHE_DIR / f"{series_id}_ep{episode_idx}.mp3"
                cand_vtt = VOICE_CACHE_DIR / f"{series_id}_ep{episode_idx}.vtt"
                if cand_mp3.exists() and (not voice_file or not voice_file.exists()):
                    voice_file = cand_mp3
                if cand_vtt.exists() and (not vtt_file or not vtt_file.exists()):
                    vtt_file = cand_vtt
            except Exception as e:
                print(f"[KnowledgeVideoBuilder] ⚠️ [内生自愈] 自动补齐专属音频字幕异常: {e}")

        # 兜底逻辑必须受到严格的主题范围限制，严禁跨合集串车！
        if not voice_file or not voice_file.exists():
            is_greenhouse = (series_id == "series_greenhouse_cost_accounting") or ("大棚" in topic_info.get("title", ""))
            if is_greenhouse:
                cached_audio = VOICE_CACHE_DIR / "sample_knowledge_voice.mp3"
                if cached_audio.exists():
                    voice_file = cached_audio
            else:
                raise FileNotFoundError(
                    f"[防串车拦截] 合集 '{series_id}' (第{episode_idx}集) 未找到专属口播音频 (期望: {VOICE_CACHE_DIR}/{series_id}_ep{episode_idx}.mp3)！"
                    f"已严格拦截以避免与大棚造价等其他主题音频串车。"
                )

        if not vtt_file or not vtt_file.exists():
            is_greenhouse = (series_id == "series_greenhouse_cost_accounting") or ("大棚" in topic_info.get("title", ""))
            if is_greenhouse:
                cached_vtt = VOICE_CACHE_DIR / "sample_knowledge.vtt"
                if cached_vtt.exists():
                    vtt_file = cached_vtt
            else:
                raise FileNotFoundError(
                    f"[防串车拦截] 合集 '{series_id}' (第{episode_idx}集) 未找到专属字幕 VTT (期望: {VOICE_CACHE_DIR}/{series_id}_ep{episode_idx}.vtt)！"
                )

        # 测算音频总时长
        ffprobe_cmd = [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(voice_file)
        ]
        res_probe = subprocess.run(ffprobe_cmd, capture_output=True, text=True)
        try:
            total_duration = float(res_probe.stdout.strip())
        except Exception:
            total_duration = 111.0

        # 2. 渲染 5 套高清数据浮层卡片
        if progress_callback:
            progress_callback(38, "正在渲染 Slate-800 工业级实色数据卡片与片尾备忘录...")
        cards = self.build_topic_cards(topic_info, work_dir)

        # 3. 提取并渲染二次切分安全字幕，并通过 ffconcat 串联成单一低内存透明字幕轨
        if progress_callback:
            progress_callback(46, "正在切分次级安全区字幕 (y=1520) 并构建字幕串联流...")
        sub_entries = refine_vtt_subtitles(vtt_file, max_chars=14)
        blank_png = work_dir / "sub_blank.png"
        Image.new("RGBA", (1080, 1920), (0, 0, 0, 0)).save(blank_png)

        sub_png_info = []
        for idx, (st, et, txt) in enumerate(sub_entries, 1):
            spng = work_dir / f"sub_{idx:03d}.png"
            render_subtitle_png(txt, spng)
            sub_png_info.append((spng, st, et, txt))

        sub_concat_file = work_dir / "subs_concat.txt"
        concat_lines = ["ffconcat version 1.0"]
        curr_t = 0.0
        for spng, st, et, txt in sub_png_info:
            gap = st - curr_t
            if gap > 0.03:
                concat_lines.append(f"file '{blank_png.resolve()}'")
                concat_lines.append(f"duration {gap:.3f}")
            dur = max(0.04, et - st)
            concat_lines.append(f"file '{spng.resolve()}'")
            concat_lines.append(f"duration {dur:.3f}")
            curr_t = et
        if total_duration > curr_t:
            tail_gap = total_duration - curr_t
            concat_lines.append(f"file '{blank_png.resolve()}'")
            concat_lines.append(f"duration {tail_gap:.3f}")
        # 显式补齐尾部哨兵节点，防止 FFmpeg concat demuxer 截断末尾字幕条目
        concat_lines.append(f"file '{blank_png.resolve()}'")
        concat_lines.append("duration 1.000")
        concat_lines.append(f"file '{blank_png.resolve()}'")
        sub_concat_file.write_text("\n".join(concat_lines), encoding="utf-8")

        # 4. 准备背景实景视频（传入 topic_info 触发在线智能素材补充与专属实景优先调度）
        clips = self.select_clips_for_duration(total_duration, topic_info=topic_info)
        if not clips:
            raise RuntimeError("未在三大素材库中发现有效 MP4 实景素材！")
        bg_video = work_dir / "bg_video.mp4"
        self.assemble_background_video(clips, bg_video, work_dir, progress_callback=progress_callback)

        # 5. 背景音乐 BGM（路径安全净化 P1-19，禁止目录遍历）
        safe_bgm = Path(str(bgm_name or "neutral_policy_deep_dive.mp3")).name
        safe_bgm = re.sub(r"[^\w\.-]", "_", safe_bgm)
        if not safe_bgm or not (safe_bgm.endswith(".mp3") or safe_bgm.endswith(".wav") or safe_bgm.endswith(".m4a")):
            safe_bgm = "neutral_policy_deep_dive.mp3"
        bgm_file = (BGM_DIR / safe_bgm).resolve()
        if not bgm_file.exists():
            local_bgm = (STUDIO_DIR / "assets" / "bgm" / safe_bgm).resolve()
            if local_bgm.exists():
                bgm_file = local_bgm
            else:
                alt_bgm = (
                    list(BGM_DIR.glob("neutral_*.mp3"))
                    + list(BGM_DIR.glob("calm_*.mp3"))
                    + list((STUDIO_DIR / "assets" / "bgm").glob("*.mp3"))
                )
                if alt_bgm:
                    bgm_file = alt_bgm[0]
                else:
                    raise FileNotFoundError(f"未找到可用背景音乐: {safe_bgm}")

        # 6. 构建轻量工业级滤镜链 (仅 7 个 Overlay 节点，含片尾知识总览备忘录，彻底杜绝 OOM)
        # 输出路径净化防穿越 (P1-19)
        if custom_output_filename:
            safe_out_name = Path(str(custom_output_filename)).name
            safe_out_name = re.sub(r"[^\w\.-]", "_", safe_out_name)
            if not safe_out_name.endswith(".mp4"):
                safe_out_name += ".mp4"
            out_filename = safe_out_name
        else:
            out_filename = f"knowledge_{series_id}_ep{episode_idx}_{int(time.time())}.mp4" if series_id else f"knowledge_video_{int(time.time())}.mp4"

        if custom_output_path:
            resolved_out = Path(custom_output_path).resolve()
            # 严格约束在安全业务输出目录内部
            if resolved_out.is_relative_to(self.output_dir.resolve()) or resolved_out.is_relative_to(self.static_dir.resolve()):
                final_mp4 = resolved_out
            else:
                print(f"[KnowledgeVideoBuilder] ⚠️ 警告: custom_output_path 跳出安全输出目录，重定向回标准输出目录")
                final_mp4 = self.output_dir / out_filename
        else:
            final_mp4 = self.output_dir / out_filename
        final_mp4.parent.mkdir(parents=True, exist_ok=True)
        final_static_mp4 = self.static_dir / out_filename

        # 测算卡片显示时间戳区间（优先采用精准语音节点，若未提供则按总时长自适应比例分布）
        card_timings = cards.get("card_timings") or topic_info.get("card_timings")
        if card_timings and len(card_timings) >= 5:
            t_c1_start, t_c1_end = card_timings[0]
            t_c2_start, t_c2_end = card_timings[1]
            t_c3_start, t_c3_end = card_timings[2]
            t_c4_start, t_c4_end = card_timings[3]
            t_c5_start, t_c5_end = card_timings[4]
            print(f"[KnowledgeVideoBuilder] 🎯 采用语音精准对齐时间戳: C1({t_c1_start:.2f}-{t_c1_end:.2f}s), C2({t_c2_start:.2f}-{t_c2_end:.2f}s), C3({t_c3_start:.2f}-{t_c3_end:.2f}s), C4({t_c4_start:.2f}-{t_c4_end:.2f}s), C5({t_c5_start:.2f}-{t_c5_end:.2f}s)")
        else:
            t_c5_dur = min(15.0, max(12.0, total_duration * 0.14))  # 片尾留存 12~15 秒供用户暂停截屏备忘
            t_c5_start = max(total_duration * 0.84, total_duration - t_c5_dur)
            t_c5_end = total_duration

            t_c1_start = max(3.0, total_duration * 0.12)
            t_c1_end = total_duration * 0.36
            t_c2_start = t_c1_end
            t_c2_end = total_duration * 0.60
            t_c3_start = t_c2_end
            t_c3_end = total_duration * 0.76
            t_c4_start = t_c3_end
            t_c4_end = t_c5_start

        # 构建单一时序卡片流 (cards_concat.txt)，彻底避免多路 -loop 1 在级联 overlay 中引起内存爆炸 (P0 级优化)
        card_schedule = []
        if cards.get("card0") and cards["card0"].exists():
            hook_timings = cards.get("hook_timings") or topic_info.get("hook_timings")
            if hook_timings:
                if isinstance(hook_timings[0], (list, tuple)) and len(hook_timings[0]) >= 2:
                    t_c0_st, t_c0_et = float(hook_timings[0][0]), float(hook_timings[0][1])
                elif len(hook_timings) >= 2 and isinstance(hook_timings[0], (int, float)):
                    t_c0_st, t_c0_et = float(hook_timings[0]), float(hook_timings[1])
                else:
                    t_c0_st = 0.10
                    t_c0_et = min(22.50, max(5.0, t_c1_start - 0.3))
            else:
                t_c0_st = 0.10
                t_c0_et = min(22.50, max(5.0, t_c1_start - 0.3))
            card_schedule.append((t_c0_st, t_c0_et, cards["card0"]))
            print(f"[KnowledgeVideoBuilder] 🎯 接入开场黄金3秒排雷钩子卡片: Card 0 ({t_c0_st:.2f}-{t_c0_et:.2f}s)")

        card_schedule.extend([
            (t_c1_start, t_c1_end, cards["card1"]),
            (t_c2_start, t_c2_end, cards["card2"]),
            (t_c3_start, t_c3_end, cards["card3"]),
            (t_c4_start, t_c4_end, cards["card4"]),
            (t_c5_start, t_c5_end, cards["card5"]),
        ])
        card_schedule.sort(key=lambda x: x[0])

        card_concat_file = work_dir / "cards_concat.txt"
        card_lines = ["ffconcat version 1.0"]
        c_curr_t = 0.0
        for c_st, c_et, c_png in card_schedule:
            gap = c_st - c_curr_t
            if gap > 0.03:
                card_lines.append(f"file '{blank_png.resolve()}'")
                card_lines.append(f"duration {gap:.3f}")
            dur = max(0.04, c_et - c_st)
            card_lines.append(f"file '{c_png.resolve()}'")
            card_lines.append(f"duration {dur:.3f}")
            c_curr_t = c_et
        if total_duration > c_curr_t:
            tail_gap = total_duration - c_curr_t
            card_lines.append(f"file '{blank_png.resolve()}'")
            card_lines.append(f"duration {tail_gap:.3f}")
        # 显式补齐尾部哨兵节点，防止 FFmpeg concat demuxer 截断末尾卡片条目
        card_lines.append(f"file '{blank_png.resolve()}'")
        card_lines.append("duration 1.000")
        card_lines.append(f"file '{blank_png.resolve()}'")
        card_concat_file.write_text("\n".join(card_lines), encoding="utf-8")

        inputs = [
            "-i", str(bg_video),                                                   # Input 0: 背景实景 (30fps)
            "-loop", "1", "-r", "30", "-i", str(cards["header"]),                  # Input 1: 顶部依据 (30fps 锁帧)
            "-f", "concat", "-safe", "0", "-i", str(card_concat_file),             # Input 2: 串联卡片流
            "-f", "concat", "-safe", "0", "-i", str(sub_concat_file),              # Input 3: 串联透明字幕流
            "-i", str(voice_file),                                                 # Input 4: 口播人声
            "-stream_loop", "-1", "-i", str(bgm_file),                             # Input 5: 背景音乐
        ]

        fc_video = [
            f"[2:v]fps=30[v_cards]",
            f"[3:v]fps=30[v_subs]",
            f"[0:v][1:v]overlay=0:0:eof_action=pass[v0]",
            f"[v0][v_cards]overlay=0:0:eof_action=pass[v1]",
            f"[v1][v_subs]overlay=0:0:eof_action=pass[v_final]",
        ]

        # 人声音量 1.0，BGM 音量 0.12 (Ducking 约 -18dB)
        fc_audio = [
            f"[4:a]volume=1.0[a_voice]",
            f"[5:a]volume=0.12[a_bgm]",
            f"[a_voice][a_bgm]amix=inputs=2:duration=first:dropout_transition=2[a_out]"
        ]

        filter_complex_str = ";".join(fc_video + fc_audio)

        cmd_render = [
            FFMPEG_BIN, "-y",
            *inputs,
            "-filter_complex", filter_complex_str,
            "-map", "[v_final]",
            "-map", "[a_out]",
            "-t", f"{total_duration:.2f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
            str(final_mp4)
        ]

        print(f"[KnowledgeVideoBuilder] 🎬 正在执行多图层 FFmpeg 渲染 (时长 {total_duration:.1f}s)...")
        if progress_callback:
            progress_callback(80, f"正在执行多图层 FFmpeg 渲染与动态音频避让 (时长 {total_duration:.1f}s)...")
        res = subprocess.run(cmd_render, capture_output=True, text=True)
        if res.returncode != 0:
            print("[KnowledgeVideoBuilder] ❌ FFmpeg 渲染失败:\n", res.stderr[-2000:])
            raise RuntimeError(f"FFmpeg composite failed with code {res.returncode}")

        # 拷贝至静态预览服务目录
        if progress_callback:
            progress_callback(92, "成片渲染完成，正在同步静态预览服务...")
        shutil.copy2(final_mp4, final_static_mp4)
        cost_time = time.time() - start_time

        # 像路径A一样，自动生成 1080x1920 双平台合规封面
        if progress_callback:
            progress_callback(95, "成片渲染完毕，正在生成 1080×1920 工业级合规专属封面...")
        cov_res = {}
        try:
            resolved_cards = resolve_cards_data_for_topic(topic_info)
            cov_res = render_knowledge_cover(
                video_path=final_mp4,
                series_info=topic_info,
                cards_data={
                    "card0_data": topic_info.get("card0_data") or resolved_cards.get("card0_data"),
                    "card1_data": topic_info.get("card1_data") or resolved_cards.get("card1_data"),
                    "card2_data": topic_info.get("card2_data") or resolved_cards.get("card2_data"),
                    "card3_data": topic_info.get("card3_data") or resolved_cards.get("card3_data"),
                    "card4_data": topic_info.get("card4_data") or resolved_cards.get("card4_data"),
                    "card5_data": topic_info.get("card5_data") or resolved_cards.get("card5_data"),
                },
            )
        except Exception as e:
            print(f"[KnowledgeVideoBuilder] ⚠️ 路径B封面生成异常: {e}")
            import traceback
            traceback.print_exc()

        cover_path = cov_res.get("cover_path", "")
        cover_url = cov_res.get("cover_url", "")
        poster_url = cov_res.get("poster_url") or cover_url

        # 【辉哥素材防重铁律闭环】：登记本次消耗的全部素材至全局已用台账，永久不可再次复用
        try:
            rec_cnt = record_knowledge_used_stock_assets(clips, topic_info=topic_info, output_video=final_mp4)
            print(f"[KnowledgeVideoBuilder] 🌾 已将本次使用的 {rec_cnt} 个全新三大素材库镜头永久登记至已用台账，后续视频绝对排他！")
        except Exception as e:
            print(f"[KnowledgeVideoBuilder] ⚠️ 登记已用素材台账异常: {e}")

        # 清理临时工作目录（保留最终成品）
        try:
            shutil.rmtree(work_dir)
        except Exception:
            pass

        print(f"[KnowledgeVideoBuilder] 🎉 渲染成功: {final_mp4} 专属封面: {cover_path} (耗时: {cost_time:.1f}s)")

        return {
            "success": True,
            "video_path": str(final_mp4),
            "video_url": f"/static/knowledge_videos/{out_filename}",
            "cover_path": cover_path,
            "cover_url": cover_url,
            "poster_url": poster_url,
            "filename": out_filename,
            "duration": total_duration,
            "render_cost_seconds": round(cost_time, 2),
            "title": topic_info.get("title", ""),
            "authority_doc": topic_info.get("doc_no") or topic_info.get("standard_no") or "",
            "series_id": series_id or topic_info.get("series_id", ""),
            "episode_index": int(episode_idx),
            "attachments_dir": str((STUDIO_DIR / "output" / "knowledge_attachments" / f"{series_id}_ep{episode_idx}").resolve()) if series_id else "",
        }


# ─────────────────────────────────────────────────────────────
# 四、对外业务函数 (供 agri_studio API 及外部直接调用)
# ─────────────────────────────────────────────────────────────

def generate_knowledge_video_from_topic(
    series_id: Optional[str] = None,
    dimension: Optional[str] = None,
    episode_index: int = 1,
    account_key: str = "douyin_2",
    custom_title: Optional[str] = None,
) -> Dict[str, Any]:
    """根据 series_id 或 dimension 自动组装元数据并调用合成引擎。"""
    try:
        import topic_series_engine as tse
    except ImportError:
        sys.path.insert(0, str(STUDIO_DIR))
        import topic_series_engine as tse

    topic_info = {}

    try:
        import gdrive_knowledge_series_engine as gse
        all_series = gse.get_all_merged_knowledge_series()
    except Exception:
        all_series = tse.KNOWLEDGE_COLLECTION_SERIES

    if series_id and series_id in all_series:
        scfg = all_series[series_id]
        episodes = scfg.get("episodes", [])
        ep_data = next((e for e in episodes if e["episode"] == episode_index), episodes[0] if episodes else {})
        topic_info = {
            "series_id": series_id,
            "series_title": scfg.get("series_title", ""),
            "episode_index": episode_index,
            "title": ep_data.get("title") or f"【{scfg.get('series_title')}】第{episode_index}集",
            "doc_no": ep_data.get("doc_no") or "",
            "authority_name": ep_data.get("authority_source") or "农业农村部标准规范",
            "narrative_focus": ep_data.get("narrative_focus") or "",
            "hook": ep_data.get("hook") or "",
            "cta_toolkit": ep_data.get("cta_toolkit") or "",
        }

        # 针对 5 套不同合集自动定制卡片结构化数据
        if series_id == "series_greenhouse_cost_accounting":
            topic_info["card1_data"] = {
                "tag": "工程标杆",
                "title": "日光温室承重钢骨架 · 三大工程红线",
                "items": [
                    {"label": "① 钢管材质壁厚：", "value": "≥ 2.0 mm", "note": "（低于1.8mm遇暴雪必塌）", "color": (239, 68, 68, 255)},
                    {"label": "② 热浸镀锌层厚：", "value": "≥ 45 μm", "note": "（防锈防腐保证 15 年以上）", "color": (52, 211, 153, 255)},
                    {"label": "③ 单棚推荐跨度：", "value": "8 ~ 12 米", "note": "（抗风≥8级，雪载≥0.35kN/㎡）", "color": (56, 189, 248, 255)},
                ],
                "warning_tag": "避坑警示",
                "warning_head": "严禁使用低价冷镀管替代热浸镀锌管！",
                "warning_desc": "冷镀锌管遇潮2年返锈穿孔，工程队跑路业主自担全损！",
            }
            topic_info["card2_data"] = {
                "tag": "真实账本",
                "title": "设施大棚平米真实造价 · 2026指导基准",
                "cost_lines": [
                    {"type": "普通简易单拱冷棚：", "cost": "35 ~ 48 元/㎡", "suit": "(适合西瓜/叶菜)"},
                    {"type": "砖墙双拱日光温室：", "cost": "85 ~ 125 元/㎡", "suit": "(北方越冬保暖)"},
                    {"type": "全自动连体智能温室：", "cost": "160 ~ 240 元/㎡", "suit": "(电动外遮阳+风机)"},
                ],
                "sub_tag": "动工注意",
                "sub_title": "这三笔隐性工程开支极易被低估漏算：",
                "hidden_items": [
                    "• 变压器扩容入户：3 ~ 6 万元（50kVA以上需专门报装）",
                    "• 排灌水泥硬化渠：约 120 元/米（雨季排水防淹核心资产）",
                    "• 水肥一体化主副管网：800 ~ 1200 元/亩（降本增效必备）",
                ],
            }
            topic_info["card3_data"] = {
                "tag": "合规红线",
                "title": "设施农用地合规防强拆三大铁律",
                "rules": [
                    {"head": "① 动工前必备要件：", "val": "《设施农业用地备案表》", "note": "必须经乡镇人民政府审核并报县级自规局严格备案！", "color": (254, 240, 138, 255)},
                    {"head": "② 严禁非农化硬化：", "val": "地面硬化严禁超 5%", "note": "除作业通道外严禁大面积打水泥地面破坏耕作层！", "color": (239, 68, 68, 255)},
                    {"head": "③ 看护房面积红线：", "val": "单层占地 ≤ 15 ㎡", "note": "严禁超标搭建私家庄园，否则直接按大棚房违建拆除！", "color": (52, 211, 153, 255)},
                ],
                "footer_text": "请转给投资合伙人核对！杜绝大额投资因违规建设被勒令整改强拆！",
            }
            topic_info["card4_data"] = {
                "tag": "核算资料",
                "title": "避坑工具包 · 底稿清册免费申领",
                "tools": [
                    {"head": "【清册一】《连体大棚平米造价核算明细表 (Excel)》", "desc": "• 包含热镀锌管、薄膜、水肥一体化各环节造价公式", "color": (254, 240, 138, 255)},
                    {"head": "【清册二】《设施农业用地备案材料清册及避坑范本》", "desc": "• 进场签约与动工申报必须逐项核验的合规红线", "color": (56, 189, 248, 255)},
                ],
                "cta_keyword": "大棚",
                "cta_desc": "先核算清楚真实底账，再去施工队签约签字！",
            }

        elif series_id == "series_land_extension_30y":
            ep_idx = int(topic_info.get("episode_index") or episode_index or 1)
            land_timings_map = {
                1: [(27.03, 55.43), (55.52, 93.50), (93.60, 121.16), (121.26, 134.95), (135.05, 148.82)],
                2: [(28.31, 61.79), (61.89, 86.94), (87.04, 114.58), (114.68, 127.08), (127.18, 140.4)],
                3: [(26.0, 58.0), (58.1, 86.0), (86.1, 112.0), (112.1, 126.0), (126.1, 138.8)],
                4: [(25.0, 55.0), (55.1, 84.0), (84.1, 110.0), (110.1, 125.0), (125.1, 136.2)],
                5: [(26.0, 56.0), (56.1, 85.0), (85.1, 112.0), (112.1, 127.0), (127.1, 142.3)],
                6: [(25.0, 54.0), (54.1, 83.0), (83.1, 111.0), (111.1, 126.0), (126.1, 138.3)],
            }
            if ep_idx >= 2:
                try:
                    from episodes_2_to_6_card_data import EPISODES_CARD_PACKAGES
                    ep_pkg = EPISODES_CARD_PACKAGES.get(ep_idx, {})
                    if ep_pkg:
                        if ep_pkg.get("title") and not custom_title:
                            topic_info["title"] = ep_pkg["title"]
                        if ep_pkg.get("doc_no"):
                            topic_info["doc_no"] = ep_pkg["doc_no"]
                        topic_info["card1_data"] = ep_pkg.get("card1_data", {})
                        topic_info["card2_data"] = ep_pkg.get("card2_data", {})
                        topic_info["card3_data"] = ep_pkg.get("card3_data", {})
                        topic_info["card4_data"] = ep_pkg.get("card4_data", {})
                        topic_info["card5_data"] = ep_pkg.get("card5_data", {})
                except Exception as e:
                    print(f"[KnowledgeVideoBuilder] ⚠️ 读取二轮延包第 {ep_idx} 集卡片包异常: {e}")
            else:
                topic_info["card1_data"] = {
                    "tag": "政策基石",
                    "title": "第二轮土地延包30年 · 三大法理红线",
                    "items": [
                        {"label": "① 总体承包原则：", "value": "大稳定·小调整", "note": "（保持稳定绝不得随意打乱重分）", "color": (52, 211, 153, 255)},
                        {"label": "② 进城人员权益：", "value": "不得强迫退出", "note": "（自愿有偿流转或代耕托管）", "color": (56, 189, 248, 255)},
                        {"label": "③ 经营面积核实：", "value": "精准实测对账", "note": "（四至界址争议提前调处封账）", "color": (250, 204, 21, 255)},
                    ],
                    "warning_tag": "法理底线",
                    "warning_head": "任何组织不得违规收回合法承包地！",
                    "warning_desc": "家庭联产承包权受国家法律刚性保护，违规强收必担法律责任！",
                }
                topic_info["card2_data"] = {
                    "tag": "落地流程",
                    "title": "土地延包落地四步法定程序",
                    "cost_lines": [
                        {"type": "第一步：村集体核对底账：", "cost": "第1轮确权大台账", "suit": "(摸清人地对应关系)"},
                        {"type": "第二步：入户实地勘测调查：", "cost": "面积核算与界址拉尺", "suit": "(纠正历史测绘误差)"},
                        {"type": "第三步：村务栏连续公示：", "cost": "不少于 15 天", "suit": "(无异议后签字按手印)"},
                    ],
                    "sub_tag": "必备要件",
                    "sub_title": "申报换发新证必须备齐以下四件套材料：",
                    "hidden_items": [
                        "• 家庭户主与共有人身份证、户籍簿原件复印件",
                        "• 第一轮农村土地承包合同书原件",
                        "• 土地承包经营权证书及地块四至界址示意图",
                    ],
                }
                topic_info["card3_data"] = {
                    "tag": "流转衔接",
                    "title": "流转大户防毁约平移续签红线",
                    "rules": [
                        {"head": "① 合同期限衔接：", "val": "自动平移顺延", "note": "承包方延包后流转合同约定继续履行条款合法有效！", "color": (52, 211, 153, 255)},
                        {"head": "② 租金调价基准：", "val": "按原合同递增幅度", "note": "村民不得以延包为由单方面无理强制大幅涨租！", "color": (254, 240, 138, 255)},
                        {"head": "③ 地上设施补偿：", "val": "设立清算免责条款", "note": "大棚喷灌等固定资产须白纸黑字明确归属与赔偿！", "color": (239, 68, 68, 255)},
                    ],
                    "footer_text": "建议在延包前签署补充平移协议，村集体鉴证盖章加固防线！",
                }
                topic_info["card4_data"] = {
                    "tag": "申报工具",
                    "title": "第二轮延包避坑申报备忘清册",
                    "tools": [
                        {"head": "【工具一】《延包政策法条对照与申报自查表》", "desc": "• 逐条对照政策红线，防止权证失效被动失地", "color": (254, 240, 138, 255)},
                        {"head": "【工具二】《土地流转延包防违约平移补充协议范本》", "desc": "• 流转大户保护大额投资不可或缺的法律防火墙", "color": (56, 189, 248, 255)},
                    ],
                    "cta_keyword": "延包",
                    "cta_desc": "提前加固流转合同，确保承包权与经营权双安全！",
                }
                topic_info["card5_data"] = {
                    "title": "第二轮土地延包30年 · 权属自检备忘录",
                    "summary_points": [
                        {"head": "① 承包原则：", "desc": "大稳定小调整，严禁收回进城农户合法承包地", "color": (56, 189, 248, 255)},
                        {"head": "② 延包程序：", "desc": "村集体核底账、入户实测拉尺、村务栏公示≥15天", "color": (250, 204, 21, 255)},
                        {"head": "③ 流转衔接：", "desc": "大户合同自动平移顺延，租金按原约定递增不随涨", "color": (248, 113, 113, 255)},
                        {"head": "④ 防坑工具：", "desc": "评论区回复「延包」领政策对照表与补充协议范本", "color": (110, 231, 183, 255)},
                    ],
                    "footer": "建议长按屏幕暂停截屏，转给合伙人共同核对！",
                }
            if not topic_info.get("card_timings"):
                topic_info["card_timings"] = land_timings_map.get(ep_idx, land_timings_map[1])

        elif series_id == "series_grain_subsidy_handbook":
            topic_info["card1_data"] = {
                "tag": "补贴红线",
                "title": "国家种粮补贴申报三大刚性红线",
                "items": [
                    {"label": "① 受益对象原则：", "value": "谁种粮谁受益", "note": "（补贴直接发放至实际耕种大户一卡通）", "color": (52, 211, 153, 255)},
                    {"label": "② 撂荒抛荒限制：", "value": "一律取消补贴", "note": "（抛荒超两年村集体依法代耕代种）", "color": (239, 68, 68, 255)},
                    {"label": "③ 非农化一票否决：", "value": "严禁违规占用", "note": "（违规种树挖塘直接取消一切农补资格）", "color": (239, 68, 68, 255)},
                ],
                "warning_tag": "申报警示",
                "warning_head": "严禁虚报冒领、截留套取国家补贴！",
                "warning_desc": "虚报种植面积追缴全额资金并计入征信，严重者追究刑责！",
            }
            topic_info["card2_data"] = {
                "tag": "标准基准",
                "title": "三大核心主粮补贴测算参考标准",
                "cost_lines": [
                    {"type": "耕地地力保护补贴：", "cost": "80 ~ 125 元/亩", "suit": "(按计税耕地实际耕种核发)"},
                    {"type": "实际种粮一次性补贴：", "cost": "15 ~ 30 元/亩", "suit": "(农资化肥价格涨幅调节补贴)"},
                    {"type": "稻谷/玉米小麦专项：", "cost": "40 ~ 90 元/亩", "suit": "(按主产省份具体方案核发)"},
                ],
                "sub_tag": "申报要领",
                "sub_title": "大户申报必须严格把关以下三项核验程序：",
                "hidden_items": [
                    "• 种植面积实地 GPS 打点核实与遥感卫星比对",
                    "• 村务公开栏集中张榜公示 7 天无异议",
                    "• 财政惠农惠民补贴资金一卡通直接打卡到户",
                ],
            }
            topic_info["card3_data"] = {
                "tag": "合规审计",
                "title": "种粮大户补贴申报自查三大要件",
                "rules": [
                    {"head": "① 土地流转合同：", "val": "完备流转协议", "note": "合同必须明确补贴资金归实际种植者所有！", "color": (52, 211, 153, 255)},
                    {"head": "② 农资购买发票：", "val": "种子化肥凭证", "note": "必须保留真实农资购销发票与入库领料清单备查！", "color": (254, 240, 138, 255)},
                    {"head": "③ 粮食收购凭证：", "val": "出库售粮磅单", "note": "售粮结算凭证与种植面积产出逻辑完全闭环！", "color": (56, 189, 248, 255)},
                ],
                "footer_text": "规范留存农资与售粮凭证，迎检审计底气十足不心虚！",
            }
            topic_info["card4_data"] = {
                "tag": "申领工具",
                "title": "种粮大户补贴申报避坑指南工具包",
                "tools": [
                    {"head": "【工具一】《全国粮食补贴政策申报指南与时间表》", "desc": "• 各省申报节点与材料清册全归集，防止逾期漏报", "color": (254, 240, 138, 255)},
                    {"head": "【工具二】《种粮大户流转合同补贴归属补充条款范本》", "desc": "• 白纸黑字约定补贴权益，杜绝原房东争抢补贴款", "color": (56, 189, 248, 255)},
                ],
                "cta_keyword": "补贴",
                "cta_desc": "合规申报享受国家扶持，守护种粮大户合法收益！",
            }
            if not topic_info.get("card5_data"):
                topic_info["card5_data"] = {
                    "title": "种粮补贴申领与先建后补备忘录",
                    "summary_points": [
                        {"head": "① 申领准则：", "desc": "谁种归谁享，撂荒弃耕超2年一律停发地力补贴", "color": (56, 189, 248, 255)},
                        {"head": "② 资格凭证：", "desc": "流转合同村委盖章，农资采购发票与银行对公流水齐全", "color": (250, 204, 21, 255)},
                        {"head": "③ 先建后补：", "desc": "严格按批复方案实施，严禁未批先建、虚报投资额", "color": (248, 113, 113, 255)},
                        {"head": "④ 申报自检：", "desc": "评论区回复「补贴」领取2026申报日历与验收资料清单", "color": (110, 231, 183, 255)},
                    ],
                    "footer": "建议长按屏幕暂停截屏，转给合伙人共同核对！",
                }
            ep_idx = int(topic_info.get("episode_index") or topic_info.get("episode") or 1)
            grain_timings_map = {
                1: [(25.0, 52.54), (52.64, 81.60), (81.70, 105.93), (106.03, 119.03), (119.13, 133.61)],
                2: [(25.0, 56.19), (56.29, 85.78), (85.88, 113.06), (113.16, 126.23), (126.33, 140.23)],
                3: [(25.0, 54.28), (54.38, 80.33), (80.43, 107.04), (107.14, 119.67), (119.77, 133.66)],
                4: [(22.73, 53.19), (53.29, 81.29), (81.39, 109.12), (109.22, 121.85), (121.95, 136.85)],
            }
            if not topic_info.get("card_timings"):
                topic_info["card_timings"] = grain_timings_map.get(ep_idx, [(25.0, 52.54), (52.64, 81.60), (81.70, 105.93), (106.03, 119.03), (119.13, 133.61)])

        elif series_id == "series_socialized_machinery_services":
            topic_info["card1_data"] = {
                "tag": "作业标杆",
                "title": "农机社会化服务三大作业质量红线",
                "items": [
                    {"label": "① 旋耕深松深度：", "value": "≥ 25 cm", "note": "（破除坚硬犁底层促作物生根）", "color": (52, 211, 153, 255)},
                    {"label": "② 机播对齐均匀度：", "value": "漏播率 < 1%", "note": "（北斗导航自动辅助驾驶直线作业）", "color": (56, 189, 248, 255)},
                    {"label": "③ 联合机收损失率：", "value": "≤ 2.0 %", "note": "（严格调节脱粒间隙颗粒归仓）", "color": (239, 68, 68, 255)},
                ],
                "warning_tag": "作业警示",
                "warning_head": "抢进度开快车作业导致严重漏割漏播！",
                "warning_desc": "机手未经培训违规粗暴作业，亩均减产上百斤由谁担责！",
            }
            topic_info["card2_data"] = {
                "tag": "服务基准",
                "title": "全程机械化托管服务指导价",
                "cost_lines": [
                    {"type": "机械深松整地：", "cost": "50 ~ 70 元/亩", "suit": "(打破土壤板结改善墒情)"},
                    {"type": "精量机播或机械插秧：", "cost": "45 ~ 65 元/亩", "suit": "(株距均匀苗齐苗壮)"},
                    {"type": "植保无人机飞防：", "cost": "8 ~ 15 元/亩·次", "suit": "(高效省水省药无碾压)"},
                ],
                "sub_tag": "成本算盘",
                "sub_title": "全程托管较自购农机单亩可节省成本：",
                "hidden_items": [
                    "• 免除重资产购机资金占用，年折旧费节省约 150 元/亩",
                    "• 集中采购种子化肥规模折扣，农资成本降低 10% ~ 15%",
                    "• 标准化农机作业提高出苗率，亩均增产 8% ~ 12%",
                ],
            }
            topic_info["card3_data"] = {
                "tag": "合同避坑",
                "title": "农机托管合同三大免责防护条款",
                "rules": [
                    {"head": "① 验收质量标准：", "val": "作业后现场取样", "note": "双方实地测量深松度与损失率，达标签字确认！", "color": (52, 211, 153, 255)},
                    {"head": "② 灾害不可抗力：", "val": "极端天气顺延约定", "note": "暴雨导致进地陷车或延误的作业责任明确划分！", "color": (254, 240, 138, 255)},
                    {"head": "③ 飞防漂移药害：", "val": "相邻作物漂移免责", "note": "风速超3级严禁起飞，邻田敏感作物必须设立隔离带！", "color": (239, 68, 68, 255)},
                ],
                "footer_text": "白纸黑字签好农机服务协议，作业高质高效不扯皮！",
            }
            topic_info["card4_data"] = {
                "tag": "托管资料",
                "title": "农机社会化服务与托管全套工具包",
                "tools": [
                    {"head": "【资料一】《农业全程机械化作业服务标准合同范本》", "desc": "• 涵盖耕、种、管、收各环节作业质量验收指标", "color": (254, 240, 138, 255)},
                    {"head": "【资料二】《农机社会化服务作业补贴申报清册》", "desc": "• 合作社及服务主体申报国家农机作业补贴必备指南", "color": (56, 189, 248, 255)},
                ],
                "cta_keyword": "农机",
                "cta_desc": "专业农机服务助力规模化种植，省工省钱稳增产！",
            }

        elif series_id == "series_disaster_prevention_weather":
            topic_info["card1_data"] = {
                "tag": "防汛标杆",
                "title": "大棚果园防汛排涝三大工程硬指标",
                "items": [
                    {"label": "① 主排渠高差标高：", "value": "低于棚底 ≥ 30 cm", "note": "（防止积水倒灌浸泡根系）", "color": (52, 211, 153, 255)},
                    {"label": "② 外环防护排水沟：", "value": "沟深 ≥ 60 cm", "note": "（快速截留并导出山洪客水）", "color": (56, 189, 248, 255)},
                    {"label": "③ 强排泵站保障：", "value": "备用电源双回路", "note": "（暴雨雷击断电下仍可强排）", "color": (239, 68, 68, 255)},
                ],
                "warning_tag": "灾害警示",
                "warning_head": "地势低洼又无自流落差的大棚基地必淹！",
                "warning_desc": "夏季连续强降雨根系缺氧沤烂，抢排不及时几天内绝产！",
            }
            topic_info["card2_data"] = {
                "tag": "应急账本",
                "title": "防汛排涝抢险应急成本测算",
                "cost_lines": [
                    {"type": "小型挖机紧急疏浚开沟：", "cost": "1200 ~ 1600 元/天", "suit": "(抢挖临时排水泄洪通道)"},
                    {"type": "大功率移动柴油抽水泵：", "cost": "200 ~ 350 元/台·天", "suit": "(低洼地带积水机械强排)"},
                    {"type": "灾后喷施叶面营养解毒：", "cost": "35 ~ 55 元/亩·次", "suit": "(磷酸二氢钾+芸苔素内酯)"},
                ],
                "sub_tag": "急救要领",
                "sub_title": "洪水退去后必须在黄金48小时内抢抓：",
                "hidden_items": [
                    "• 立即使用清水冲洗附着在茎叶上的泥浆淤泥",
                    "• 及时浅中耕划锄散墒破除地表板结，恢复土壤透气",
                    "• 严禁立即重施高浓度化肥，避免二次烧根伤苗",
                ],
            }
            topic_info["card3_data"] = {
                "tag": "保险理赔",
                "title": "农业灾害保险快速定损理赔要件",
                "rules": [
                    {"head": "① 报案时限红线：", "val": "灾后24小时内报案", "note": "第一时间拨打保险公司客服并拍照留存受灾全景！", "color": (239, 68, 68, 255)},
                    {"head": "② 现场查勘定损：", "val": "多点多角度取样", "note": "受灾植株根系发黑受损细节与地面积水标尺拍照！", "color": (254, 240, 138, 255)},
                    {"head": "③ 赔付凭据归集：", "val": "气象局极端天气证明", "note": "属地气象灾害监测记录与村组证明材料闭环！", "color": (52, 211, 153, 255)},
                ],
                "footer_text": "投保政策性农业保险，给农业大额投资系牢安全带！",
            }
            topic_info["card4_data"] = {
                "tag": "防灾资料",
                "title": "极端天气防汛抗旱自救实战手册",
                "tools": [
                    {"head": "【清册一】《大棚果园防汛排涝自救五步法检查清单》", "desc": "• 暴雨来临前对照清单逐项排除地表排涝隐患", "color": (254, 240, 138, 255)},
                    {"head": "【清册二】《政策性农业保险索赔与定损维权指引》", "desc": "• 规范收集理赔证据，确保受灾赔付足额快速到账", "color": (56, 189, 248, 255)},
                ],
                "cta_keyword": "防灾",
                "cta_desc": "有备无患抗大灾，科学减损保住农业全年丰收底盘！",
            }
        else:
            # ☁️ 谷歌云盘动态专题合集：自动承接云端知识库深度解析的专业卡片数据
            if ep_data.get("card0_data"): topic_info["card0_data"] = ep_data["card0_data"]
            if ep_data.get("card1_data"): topic_info["card1_data"] = ep_data["card1_data"]
            if ep_data.get("card2_data"): topic_info["card2_data"] = ep_data["card2_data"]
            if ep_data.get("card3_data"): topic_info["card3_data"] = ep_data["card3_data"]
            if ep_data.get("card4_data"): topic_info["card4_data"] = ep_data["card4_data"]
            if ep_data.get("card5_data"): topic_info["card5_data"] = ep_data["card5_data"]

    elif dimension and dimension in tse.AI_TOPIC_SERIES_MATRIX:
        dim_cfg = tse.AI_TOPIC_SERIES_MATRIX[dimension]
        blueprints = dim_cfg.get("blueprints", [])
        bp = blueprints[0] if blueprints else {}
        topic_info = {
            "dimension": dimension,
            "dimension_name": dim_cfg.get("name", ""),
            "title": bp.get("title", f"【{dim_cfg.get('name')}】行业实操深度透视"),
            "doc_no": bp.get("standard_no") or bp.get("policy_doc_no") or "国家农业农村部行业技术标准",
            "authority_name": bp.get("authority_name") or "全国农业技术推广服务中心",
            "hook": bp.get("hook", ""),
            "cta_toolkit": bp.get("cta_toolkit", ""),
        }
    else:
        topic_info = {
            "title": custom_title or "【设施大棚合集·第1集】平米造价真实账本与防坑指南",
            "series_title": "设施大棚平米造价与防坑账本",
            "doc_no": "农业农村部规划设计院 · GB/T 30600-2022",
            "authority_name": "农业农村部规划设计研究院",
        }

    builder = KnowledgeVideoBuilder()
    return builder.generate(topic_info)


# ==============================================================================
# 五、8899 工作台路径B专属异步任务管理器与交互接口
# ==============================================================================
import threading
from datetime import datetime

TMP_DIR = STUDIO_DIR / "output"
KNOWLEDGE_STATE_FILE = STUDIO_DIR / "output" / "knowledge_video_active_state.json"
_ACTIVE_KNOWLEDGE_LOCK = threading.Lock()
_ACTIVE_KNOWLEDGE_WORKER_THREAD: Optional[threading.Thread] = None


def is_knowledge_worker_alive() -> bool:
    global _ACTIVE_KNOWLEDGE_WORKER_THREAD
    return _ACTIVE_KNOWLEDGE_WORKER_THREAD is not None and _ACTIVE_KNOWLEDGE_WORKER_THREAD.is_alive()


_ACTIVE_KNOWLEDGE_STATE: Dict[str, Any] = {
    "status": "idle",  # idle | running | completed | failed
    "progress": 0,
    "message": "就绪：可随时一键生成路径B工业级知识视频",
    "job_id": "",
    "started_at": "",
    "updated_at": "",
    "result": None,
    "error": "",
}


def find_existing_knowledge_video(
    series_id: str = "",
    dimension: str = "",
    episode_index: int = 1,
    topic_title: str = "",
) -> Optional[Dict[str, Any]]:
    """检测当前合集与集数是否已有完成的成片（优先检索 static 与 output 目录）。"""
    STATIC_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    candidates = []
    patterns = []
    if series_id:
        patterns.append(f"knowledge_{series_id}_ep{episode_index}_")
        patterns.append(f"knowledge_{series_id}_ep{episode_index}.")
        if series_id == "series_land_extension_30y" or "延包" in series_id:
            patterns.append(f"二轮延包_第0{episode_index}集")
            patterns.append(f"二轮延包_第{episode_index}集")
            patterns.append(f"延包_第0{episode_index}集")
            patterns.append(f"延包_第{episode_index}集")
        elif series_id == "series_greenhouse_cost_accounting" or "大棚" in series_id:
            patterns.append(f"大棚_第0{episode_index}集")
            patterns.append(f"大棚_第{episode_index}集")
            patterns.append(f"温室_第0{episode_index}集")
            patterns.append(f"温室_第{episode_index}集")
    elif dimension:
        patterns.append("knowledge_video_")
        patterns.append("knowledge_")

    for d in [STATIC_DIR, OUTPUT_DIR]:
        if not d.exists():
            continue
        for f in d.glob("*.mp4"):
            name = f.name
            for pat in patterns:
                if pat in name:
                    candidates.append(f)
                    break

    if not candidates:
        return None

    # 优先选用标准英文字名前缀（避免浏览器 URL 中文转义），其次按修改时间倒序排列
    def _rank_candidate(p: Path):
        is_clean_ascii = p.name.startswith(f"knowledge_{series_id}") if series_id else p.name.startswith("knowledge_")
        return (1 if is_clean_ascii else 0, p.stat().st_mtime)

    candidates.sort(key=_rank_candidate, reverse=True)
    chosen_file = candidates[0]

    # 确保 static 目录下有一份可供前端 HTML5 <video> 标签直链播放
    static_dest = STATIC_DIR / chosen_file.name
    if not static_dest.exists() or static_dest.stat().st_size != chosen_file.stat().st_size:
        try:
            shutil.copy2(chosen_file, static_dest)
            chosen_file = static_dest
        except Exception:
            pass

    dur = 60.0
    try:
        cmd = [
            FFPROBE_BIN, "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(chosen_file)
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        if res.returncode == 0 and res.stdout.strip():
            dur = float(res.stdout.strip())
    except Exception:
        pass

    sz_mb = round(chosen_file.stat().st_size / (1024 * 1024), 2)
    cover_name = f"{chosen_file.stem}_封面.jpg"
    final_cover = MATRIX_COVER_DIR / cover_name
    static_cover = STATIC_DIR / cover_name

    # 像路径A一样，若成片缺少封面，自动自愈生成！
    if not final_cover.exists() or final_cover.stat().st_size < 1000:
        try:
            render_knowledge_cover(
                video_path=chosen_file,
                series_info={
                    "series_id": series_id,
                    "dimension": dimension,
                    "episode_index": episode_index,
                    "title": topic_title,
                },
                cards_data={},
                out_cover_path=final_cover,
                out_static_path=static_cover,
            )
        except Exception as e:
            print(f"[KnowledgeVideoBuilder] 自愈生成成片封面异常: {e}")

    cover_url = f"/static/knowledge_videos/{cover_name}" if static_cover.exists() else ""

    return {
        "success": True,
        "video_path": str(chosen_file.resolve()),
        "video_url": f"/static/knowledge_videos/{chosen_file.name}",
        "cover_path": str(final_cover.resolve()) if final_cover.exists() else "",
        "cover_url": cover_url,
        "poster_url": cover_url,
        "filename": chosen_file.name,
        "duration": round(dur, 2),
        "file_size_mb": sz_mb,
        "series_id": series_id or "",
        "episode_index": int(episode_index),
        "attachments_dir": str((STUDIO_DIR / "output" / "knowledge_attachments" / f"{series_id}_ep{episode_index}").resolve()) if series_id else "",
    }


def _save_knowledge_state():
    try:
        KNOWLEDGE_STATE_FILE.write_text(json.dumps(_ACTIVE_KNOWLEDGE_STATE, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _load_knowledge_state():
    if KNOWLEDGE_STATE_FILE.exists():
        try:
            data = json.loads(KNOWLEDGE_STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                # 🛡️ 自愈守护水闸：若持久化状态显示为 running 但当前并没有存活的后台线程，说明前序任务因进程重启已中断，自动释放死锁
                if data.get("status") == "running" and not is_knowledge_worker_alive():
                    data["status"] = "failed"
                    data["error"] = "前序制作任务因服务重启中断，系统已自动重置释放死锁"
                    data["message"] = "⚠️ 检测到前序任务已随服务重启中断，已自动释放锁。随时可重新一键制作。"
                    try:
                        KNOWLEDGE_STATE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                    except Exception:
                        pass
                _ACTIVE_KNOWLEDGE_STATE.update(data)
        except Exception:
            pass


def reset_knowledge_video_state() -> Dict[str, Any]:
    """强制重置路径B知识视频生成状态至 idle，彻底清除任何死锁或残留状态。"""
    global _ACTIVE_KNOWLEDGE_WORKER_THREAD
    with _ACTIVE_KNOWLEDGE_LOCK:
        now_iso = datetime.now().isoformat(timespec="seconds")
        _ACTIVE_KNOWLEDGE_WORKER_THREAD = None
        _ACTIVE_KNOWLEDGE_STATE.clear()
        _ACTIVE_KNOWLEDGE_STATE.update({
            "status": "idle",
            "progress": 0,
            "message": "就绪：可随时一键生成路径B工业级知识视频",
            "job_id": "",
            "started_at": "",
            "updated_at": now_iso,
            "result": None,
            "error": "",
        })
        _save_knowledge_state()
        return {"success": True, **dict(_ACTIVE_KNOWLEDGE_STATE)}


def list_knowledge_topics() -> Dict[str, Any]:
    """返回路径B知识体系所有专题合集（基础 5 大标杆 + 谷歌云盘知识库动态扩展专题）和 4 大 AI 智库维度的结构化树形清单。"""
    try:
        import topic_series_engine as tse
    except ImportError:
        sys.path.insert(0, str(STUDIO_DIR))
        import topic_series_engine as tse

    all_series = {}
    try:
        import gdrive_knowledge_series_engine as gse
        all_series = gse.get_all_merged_knowledge_series()
    except Exception as e:
        logger.warning(f"获取云端知识库专题合集异常，自愈回退: {e}")

    if not all_series:
        all_series = dict(getattr(tse, "KNOWLEDGE_COLLECTION_SERIES", {}))
        try:
            import gdrive_knowledge_series_engine as gse
            all_series.update(gse.load_dynamic_knowledge_series())
        except Exception:
            pass

    series_list = []
    for sid, scfg in all_series.items():
        series_list.append({
            "series_id": sid,
            "series_title": scfg.get("series_title", ""),
            "tag": scfg.get("tag", "政策规范"),
            "target_account": scfg.get("target_account", ""),
            "gdrive_synced": bool(scfg.get("gdrive_synced", False)),
            "total_episodes": len(scfg.get("episodes", [])),
            "episodes": [
                {
                    "episode": ep.get("episode", 1),
                    "title": ep.get("title", ""),
                    "doc_no": ep.get("doc_no", ""),
                    "authority_source": ep.get("authority_source", "农业农村部标准规范"),
                    "narrative_focus": ep.get("narrative_focus", ""),
                    "hook": ep.get("hook", ""),
                    "cta_toolkit": ep.get("cta_toolkit", ""),
                    "tags": ep.get("tags", []),
                    "has_video": find_existing_knowledge_video(series_id=sid, episode_index=ep.get("episode", 1)) is not None,
                }
                for ep in scfg.get("episodes", [])
            ]
        })

    dimension_list = []
    for dim_key, dim_cfg in tse.AI_TOPIC_SERIES_MATRIX.items():
        dimension_list.append({
            "dimension": dim_key,
            "name": dim_cfg.get("name", ""),
            "tag": dim_cfg.get("tag", "行业智库"),
            "target_account": dim_cfg.get("target_account", ""),
            "blueprints": [
                {
                    "id": bp.get("id", ""),
                    "title": bp.get("title", ""),
                    "standard_no": bp.get("standard_no") or bp.get("policy_doc_no") or "",
                    "authority_name": bp.get("authority_name") or "全国农业技术推广服务中心",
                    "hook": bp.get("hook", ""),
                    "cta_toolkit": bp.get("cta_toolkit", ""),
                }
                for bp in dim_cfg.get("blueprints", [])
            ]
        })

    return {
        "success": True,
        "series_list": series_list,
        "dimension_list": dimension_list,
    }


def _merge_custom_card(official: Dict[str, Any], custom: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """安全合并用户前端微调的卡片数据与官方标准卡片数据，确保不丢权威字段、角标、警示与行内note。"""
    if not custom or not isinstance(custom, dict):
        return dict(official or {})
    if not official:
        return dict(custom)

    merged = dict(official)

    # 1. 标题与副标题
    if custom.get("title") and str(custom["title"]).strip():
        merged["title"] = str(custom["title"]).strip()
    if custom.get("subtitle") and str(custom["subtitle"]).strip():
        merged["sub"] = str(custom["subtitle"]).strip()
    elif custom.get("sub") and str(custom["sub"]).strip():
        merged["sub"] = str(custom["sub"]).strip()

    # 2. 警示 / 法律红线 / 行动指引
    for key in ("warning", "warning_head", "hidden_cost", "legal_note", "cta_action", "cta_keyword", "cta_desc"):
        if custom.get(key) and str(custom[key]).strip():
            merged[key] = str(custom[key]).strip()
            if key == "warning":
                merged["warning_head"] = str(custom[key]).strip()

    # 3. 标签/徽标（非空才覆盖）
    if custom.get("tag") and str(custom["tag"]).strip():
        merged["tag"] = str(custom["tag"]).strip()
    if custom.get("badge") and str(custom["badge"]).strip():
        merged["badge"] = str(custom["badge"]).strip()

    # 4. 列表条目合并（Card 1: items, Card 2: cost_lines, Card 3: rules, Card 4: tools）
    # Card 1 items
    if "items" in official and isinstance(official["items"], list):
        custom_items = custom.get("items") or []
        new_items = []
        for idx, off_it in enumerate(official["items"]):
            cust_it = custom_items[idx] if idx < len(custom_items) and isinstance(custom_items[idx], dict) else {}
            item_copy = dict(off_it)
            k_val = cust_it.get("label") or cust_it.get("key") or cust_it.get("head")
            v_val = cust_it.get("value") or cust_it.get("val") or cust_it.get("cost")
            if k_val and str(k_val).strip():
                item_copy["label"] = str(k_val).strip()
            if v_val and str(v_val).strip():
                item_copy["value"] = str(v_val).strip()
            new_items.append(item_copy)
        if len(custom_items) > len(official["items"]):
            for extra in custom_items[len(official["items"]):]:
                if isinstance(extra, dict) and (extra.get("label") or extra.get("key") or extra.get("value")):
                    new_items.append(extra)
        merged["items"] = new_items

    # Card 2 cost_lines
    if "cost_lines" in official and isinstance(official["cost_lines"], list):
        custom_lines = custom.get("cost_lines") or custom.get("items") or []
        new_lines = []
        for idx, off_ln in enumerate(official["cost_lines"]):
            cust_ln = custom_lines[idx] if idx < len(custom_lines) and isinstance(custom_lines[idx], dict) else {}
            line_copy = dict(off_ln)
            t_val = cust_ln.get("type") or cust_ln.get("key") or cust_ln.get("label")
            c_val = cust_ln.get("cost") or cust_ln.get("value") or cust_ln.get("val")
            s_val = cust_ln.get("suit")
            if t_val and str(t_val).strip():
                line_copy["type"] = str(t_val).strip()
            if c_val and str(c_val).strip():
                line_copy["cost"] = str(c_val).strip()
            if s_val and str(s_val).strip():
                line_copy["suit"] = str(s_val).strip()
            new_lines.append(line_copy)
        if len(custom_lines) > len(official["cost_lines"]):
            for extra in custom_lines[len(official["cost_lines"]):]:
                if isinstance(extra, dict):
                    new_lines.append(extra)
        merged["cost_lines"] = new_lines

    # Card 3 rules
    if "rules" in official and isinstance(official["rules"], list):
        custom_rules = custom.get("rules") or custom.get("items") or []
        new_rules = []
        for idx, off_rl in enumerate(official["rules"]):
            cust_rl = custom_rules[idx] if idx < len(custom_rules) and isinstance(custom_rules[idx], dict) else {}
            rule_copy = dict(off_rl)
            h_val = cust_rl.get("head") or cust_rl.get("key") or cust_rl.get("label")
            v_val = cust_rl.get("val") or cust_rl.get("value")
            n_val = cust_rl.get("note")
            if h_val and str(h_val).strip():
                rule_copy["head"] = str(h_val).strip()
            if v_val and str(v_val).strip():
                rule_copy["val"] = str(v_val).strip()
            if n_val and str(n_val).strip():
                rule_copy["note"] = str(n_val).strip()
            new_rules.append(rule_copy)
        if len(custom_rules) > len(official["rules"]):
            for extra in custom_rules[len(official["rules"]):]:
                if isinstance(extra, dict):
                    new_rules.append(extra)
        merged["rules"] = new_rules

    # Card 4 tools
    if "tools" in official and isinstance(official["tools"], list):
        custom_tools = custom.get("tools") or custom.get("items") or []
        new_tools = []
        for idx, off_tl in enumerate(official["tools"]):
            cust_tl = custom_tools[idx] if idx < len(custom_tools) and isinstance(custom_tools[idx], dict) else {}
            tool_copy = dict(off_tl)
            h_val = cust_tl.get("head") or cust_tl.get("title") or cust_tl.get("key") or cust_tl.get("label")
            d_val = cust_tl.get("desc") or cust_tl.get("note") or cust_tl.get("value") or cust_tl.get("val")
            if h_val and str(h_val).strip():
                tool_copy["head"] = str(h_val).strip()
            if d_val and str(d_val).strip():
                tool_copy["desc"] = str(d_val).strip()
            new_tools.append(tool_copy)
        if len(custom_tools) > len(official["tools"]):
            for extra in custom_tools[len(official["tools"]):]:
                if isinstance(extra, dict):
                    new_tools.append(extra)
        merged["tools"] = new_tools

    return merged


def get_knowledge_specs_preview(params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """解析指定 series_id 或 dimension 的当前集元数据、文案与 4 张 Slate-800 卡片结构化数据。"""
    params = params or {}
    series_id = params.get("series_id")
    dimension = params.get("dimension")
    episode_index = int(params.get("episode_index") or 1)
    custom_title = params.get("title")

    try:
        import topic_series_engine as tse
    except ImportError:
        sys.path.insert(0, str(STUDIO_DIR))
        import topic_series_engine as tse

    topic_info = {
        "series_id": series_id or "",
        "dimension": dimension or "",
        "episode_index": episode_index,
        "title": custom_title or "",
        "doc_no": params.get("doc_no") or "",
        "authority_name": params.get("authority_name") or "",
        "hook": params.get("hook") or "",
        "cta_toolkit": params.get("cta_toolkit") or "",
        "copywriting": params.get("copywriting") or "",
    }

    try:
        import gdrive_knowledge_series_engine as gse
        all_series = gse.get_all_merged_knowledge_series()
    except Exception:
        all_series = tse.KNOWLEDGE_COLLECTION_SERIES

    if series_id and series_id in all_series:
        scfg = all_series[series_id]
        episodes = scfg.get("episodes", [])
        ep_data = next((e for e in episodes if e.get("episode") == episode_index), episodes[0] if episodes else {})
        topic_info["series_title"] = scfg.get("series_title", "")
        if not topic_info["title"]:
            topic_info["title"] = ep_data.get("title") or f"【{scfg.get('series_title')}】第{episode_index}集"
        if not topic_info["doc_no"]:
            topic_info["doc_no"] = ep_data.get("doc_no") or "农业农村部标准规范"
        if not topic_info["authority_name"]:
            topic_info["authority_name"] = ep_data.get("authority_source") or "农业农村部标准规范 · 权威发布"
        if not topic_info["hook"]:
            topic_info["hook"] = ep_data.get("hook") or ""
        if not topic_info["cta_toolkit"]:
            topic_info["cta_toolkit"] = ep_data.get("cta_toolkit") or ""
        topic_info["narrative_focus"] = ep_data.get("narrative_focus") or ""

    elif dimension and dimension in tse.AI_TOPIC_SERIES_MATRIX:
        dim_cfg = tse.AI_TOPIC_SERIES_MATRIX[dimension]
        blueprints = dim_cfg.get("blueprints", [])
        bp = blueprints[0] if blueprints else {}
        topic_info["dimension_name"] = dim_cfg.get("name", "")
        if not topic_info["title"]:
            topic_info["title"] = bp.get("title", f"【{dim_cfg.get('name')}】行业实操深度透视")
        if not topic_info["doc_no"]:
            topic_info["doc_no"] = bp.get("standard_no") or bp.get("policy_doc_no") or "国家农业农村部行业技术标准"
        if not topic_info["authority_name"]:
            topic_info["authority_name"] = bp.get("authority_name") or "全国农业技术推广服务中心"
        if not topic_info["hook"]:
            topic_info["hook"] = bp.get("hook") or ""
        if not topic_info["cta_toolkit"]:
            topic_info["cta_toolkit"] = bp.get("cta_toolkit") or ""

    # 解析四张卡片的初始数据结构
    resolved = resolve_cards_data_for_topic(topic_info)

    # 智能判定：仅当用户在前端显式修改过卡片，才进行安全微调合并；否则 100% 采用官方标准规范卡片
    user_edited = bool(params.get("cards_user_edited"))
    if user_edited:
        card1 = _merge_custom_card(resolved.get("card1_data") or {}, params.get("card1_data"))
        card2 = _merge_custom_card(resolved.get("card2_data") or {}, params.get("card2_data"))
        card3 = _merge_custom_card(resolved.get("card3_data") or {}, params.get("card3_data"))
        card4 = _merge_custom_card(resolved.get("card4_data") or {}, params.get("card4_data"))
        card5 = _merge_custom_card(resolved.get("card5_data") or {}, params.get("card5_data"))
    else:
        card1 = resolved.get("card1_data") or {}
        card2 = resolved.get("card2_data") or {}
        card3 = resolved.get("card3_data") or {}
        card4 = resolved.get("card4_data") or {}
        card5 = resolved.get("card5_data") or {}

    card_timings = params.get("card_timings") or resolved.get("card_timings")
    if card_timings:
        topic_info["card_timings"] = card_timings

    # 组装默认口播文案（如果入参未指定或字数不足 500 字，自动熔炼 750~900 字工业级口播长文案）
    if not topic_info.get("copywriting") or len(topic_info["copywriting"].strip()) < 500:
        topic_info["copywriting"] = synthesize_deep_knowledge_script(topic_info, {
            "card1_data": card1,
            "card2_data": card2,
            "card3_data": card3,
            "card4_data": card4,
        })

    cards_dict = {
        "card1_data": card1,
        "card2_data": card2,
        "card3_data": card3,
        "card4_data": card4,
        "card5_data": card5,
    }
    if card_timings:
        cards_dict["card_timings"] = card_timings

    # 检索当前选中集数是否存在已生成成片
    existing_vid = find_existing_knowledge_video(
        series_id=series_id or "",
        dimension=dimension or "",
        episode_index=episode_index,
        topic_title=topic_info.get("title", ""),
    )
    if existing_vid:
        existing_vid["title"] = topic_info.get("title", "")
        existing_vid["authority_doc"] = topic_info.get("doc_no") or topic_info.get("standard_no") or ""
        existing_vid["series_id"] = series_id or ""
        existing_vid["episode_index"] = episode_index
        if series_id:
            ep_attach_dir = STUDIO_DIR / "output" / "knowledge_attachments" / f"{series_id}_ep{episode_index}"
            existing_vid["attachments_dir"] = str(ep_attach_dir.resolve())
        # 确保现有成片具有封面
        if not existing_vid.get("cover_path") or not Path(existing_vid["cover_path"]).exists():
            try:
                cov_res = render_knowledge_cover(
                    video_path=Path(existing_vid["video_path"]),
                    series_info=topic_info,
                    cards_data=cards_dict,
                )
                existing_vid["cover_path"] = cov_res["cover_path"]
                existing_vid["cover_url"] = cov_res["cover_url"]
                existing_vid["poster_url"] = cov_res["poster_url"]
            except Exception as e:
                print(f"[KnowledgeVideoBuilder] 渲染现有成片封面异常: {e}")

    # 全量解析当前合集所有集数的成片状态，供前端下拉框打标
    episodes_status = {}
    if series_id and series_id in tse.KNOWLEDGE_COLLECTION_SERIES:
        scfg = tse.KNOWLEDGE_COLLECTION_SERIES[series_id]
        for ep in scfg.get("episodes", []):
            ep_idx = int(ep.get("episode", 1))
            ev = find_existing_knowledge_video(series_id=series_id, episode_index=ep_idx)
            episodes_status[ep_idx] = {
                "episode": ep_idx,
                "title": ep.get("title", ""),
                "has_video": ev is not None,
                "video_url": ev.get("video_url") if ev else None,
                "duration": ev.get("duration") if ev else None,
                "file_size_mb": ev.get("file_size_mb") if ev else None,
            }

    return {
        "success": True,
        "topic_info": topic_info,
        "cards": cards_dict,
        "existing_video": existing_vid,
        "episodes_status": episodes_status,
    }


def start_knowledge_video_job(body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """在后台线程异步启动路径B工业级知识视频生成，支持卡片微调参数注入。"""
    body = body or {}
    series_id = body.get("series_id") or ""
    dimension = body.get("dimension") or ""
    episode_index = int(body.get("episode_index") or 1)
    custom_title = body.get("title") or ""
    raw_bgm = body.get("bgm_name") or "neutral_policy_deep_dive.mp3"
    bgm_name = Path(str(raw_bgm)).name
    bgm_name = re.sub(r"[^\w\.-]", "_", bgm_name) or "neutral_policy_deep_dive.mp3"

    force = bool(body.get("force", False))

    with _ACTIVE_KNOWLEDGE_LOCK:
        if _ACTIVE_KNOWLEDGE_STATE.get("status") == "running" and is_knowledge_worker_alive() and not force:
            return {
                "success": True,
                "already_running": True,
                **dict(_ACTIVE_KNOWLEDGE_STATE),
            }
        now_iso = datetime.now().isoformat(timespec="seconds")
        job_id = f"job_kb_{int(time.time())}"
        _ACTIVE_KNOWLEDGE_STATE.update({
            "status": "running",
            "progress": 5,
            "message": f"🚀 正在启动路径B知识视频生成: {custom_title or series_id or dimension}...",
            "job_id": job_id,
            "started_at": now_iso,
            "updated_at": now_iso,
            "result": None,
            "error": "",
        })
        _save_knowledge_state()

    def _update_prog(pct: int, msg: str):
        now_s = datetime.now().isoformat(timespec="seconds")
        with _ACTIVE_KNOWLEDGE_LOCK:
            _ACTIVE_KNOWLEDGE_STATE["progress"] = int(pct)
            _ACTIVE_KNOWLEDGE_STATE["message"] = msg
            _ACTIVE_KNOWLEDGE_STATE["updated_at"] = now_s
            _save_knowledge_state()

    def _worker():
        try:
            _update_prog(15, "正在组装知识选题标准元数据与卡片微调配置...")
            preview_data = get_knowledge_specs_preview(body)
            topic_info = preview_data.get("topic_info") or {}
            cards = preview_data.get("cards") or {}

            # 注入卡片数据（已经由 get_knowledge_specs_preview 结合 cards_user_edited 安全合并与保真）
            for k in ("card1_data", "card2_data", "card3_data", "card4_data", "card5_data", "card_timings"):
                if cards.get(k):
                    topic_info[k] = cards[k]

            # 自动解析传入或合集缓存绑定的专属口播音频与字幕（防跨合集串车）
            voice_path = Path(body["voice_path"]) if body.get("voice_path") else None
            vtt_path = Path(body["vtt_path"]) if body.get("vtt_path") else None
            if not voice_path and series_id:
                cand_voice = VOICE_CACHE_DIR / f"{series_id}_ep{episode_index}.mp3"
                if cand_voice.exists():
                    voice_path = cand_voice
            if not vtt_path and series_id:
                cand_vtt = VOICE_CACHE_DIR / f"{series_id}_ep{episode_index}.vtt"
                if cand_vtt.exists():
                    vtt_path = cand_vtt

            _update_prog(30, "正在调度 40 部高清农业通识素材库并构建音画基底...")
            builder = KnowledgeVideoBuilder()

            res = builder.generate(
                topic_info=topic_info,
                voice_path=voice_path,
                vtt_path=vtt_path,
                bgm_name=bgm_name,
                progress_callback=_update_prog,
            )

            _update_prog(95, "正在写入 8899 工作台成片台账与短视频发布任务...")
            now_iso = datetime.now().isoformat(timespec="seconds")
            video_path = Path(res["video_path"])
            video_url = res.get("video_url") or f"/static/knowledge_videos/{video_path.name}"
            file_size_mb = video_path.stat().st_size / (1024 * 1024) if video_path.exists() else 0.0

            try:
                import api_matrix_publish
                jobs = api_matrix_publish._read_json(api_matrix_publish.MIX_JOBS_FILE, {})
                tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])

                kb_cover_p = res.get("cover_path") or ""
                kb_cover_u = res.get("cover_url") or ""
                kb_poster_u = res.get("poster_url") or kb_cover_u or api_matrix_publish.get_video_poster_url(str(video_path))

                task_item = {
                    "id": f"pub_kb_{int(time.time())}_dy",
                    "title": topic_info.get("title", ""),
                    "video_path": str(video_path),
                    "video_url": video_url,
                    "cover_path": kb_cover_p,
                    "cover_url": kb_cover_u,
                    "poster_url": kb_poster_u,
                    "target_account_name": "乡村资产观察 (抖音)",
                    "target_account_id": "douyin_2",
                    "status": "待发布",
                    "created_at": now_iso,
                    "updated_at": now_iso,
                    "publish_eligible": True,
                    "quality_confirmed": True,
                    "materials_written_off": True,
                    "lane": "ai",
                    "path_lane": "ai",
                    "daily_slot_type": "knowledge_collection_episode",
                    "duration": res.get("duration", 0),
                    "file_size_mb": round(file_size_mb, 2),
                    "copywriting": topic_info.get("copywriting", "") or topic_info.get("hook", ""),
                    "topic": " ".join(topic_info.get("tags") or ["#农业智库", "#政策解读", "#芋灵辉"]),
                }
                # 同账号同标题已有未发布任务时只更新成片，不再新增一条。
                norm_title = api_matrix_publish._norm_title_key(task_item["title"])
                existing_task = next(
                    (
                        t for t in tasks
                        if t.get("status") in ("pending", "待发布")
                        and (t.get("target_account_id") or t.get("account_id")) == task_item["target_account_id"]
                        and api_matrix_publish._norm_title_key(t.get("title", "")) == norm_title
                    ),
                    None,
                )
                if existing_task is not None:
                    for field in ("video_path", "video_url", "cover_path", "cover_url", "poster_url", "duration", "file_size_mb", "quality_confirmed", "materials_written_off", "status"):
                        existing_task[field] = task_item.get(field, "")
                    existing_task["updated_at"] = now_iso
                    task_item = existing_task
                else:
                    tasks.insert(0, task_item)

                results_entry = {
                    "name": topic_info.get("title", ""),
                    "title": topic_info.get("title", ""),
                    "video_path": str(video_path),
                    "video_url": video_url,
                    "cover_path": kb_cover_p,
                    "cover_url": kb_cover_u,
                    "poster_url": kb_poster_u,
                    "duration": res.get("duration", 0),
                    "file_size_mb": round(file_size_mb, 2),
                    "success": True,
                    "quality_confirmed": True,
                    "materials_written_off": True,
                    "publish_eligible": True,
                    "is_verified_published": False,
                    "is_platform_scheduled": False,
                    "synthesized_at": now_iso,
                    "authority_doc": topic_info.get("doc_no") or "",
                    "copywriting": topic_info.get("copywriting", "") or topic_info.get("hook", ""),
                    "topic": " ".join(topic_info.get("tags") or ["#农业智库", "#政策解读", "#芋灵辉"]),
                }

                jobs[job_id] = {
                    "id": job_id,
                    "source": "knowledge_b_workbench",
                    "status": "completed",
                    "progress": 100,
                    "created_at": now_iso,
                    "updated_at": now_iso,
                    "message": f"路径B知识视频《{topic_info.get('title')}》生成完成（含1080×1920专属封面）",
                    "params": {
                        "source": "knowledge_b_workbench",
                        "title": topic_info.get("title", ""),
                        "rows": [{
                            "title": topic_info.get("title", ""),
                            "copywriting": topic_info.get("copywriting", "") or topic_info.get("hook", ""),
                            "topic": " ".join(topic_info.get("tags") or ["#农业智库", "#政策解读", "#芋灵辉"]),
                            "raw": {
                                "source_type": "knowledge_b",
                                "path_lane": "ai",
                                "quality_confirmed": True,
                                "materials_written_off": True,
                                "material_paths": [str(video_path)],
                            }
                        }]
                    },
                    "result": {
                        "success": True,
                        "results": [results_entry],
                        "video_path": str(video_path),
                        "video_url": video_url,
                        "cover_path": kb_cover_p,
                        "cover_url": kb_cover_u,
                        "poster_url": kb_poster_u,
                        "duration": res.get("duration", 0),
                        "file_size_mb": round(file_size_mb, 2),
                        "title": topic_info.get("title", ""),
                        "authority_doc": topic_info.get("doc_no") or "",
                    }
                }
                api_matrix_publish._write_json(api_matrix_publish.MIX_JOBS_FILE, jobs)
                api_matrix_publish._write_json(api_matrix_publish.TASKS_FILE, tasks)
            except Exception as e:
                print(f"[KnowledgeVideoBuilder] 写入 matrix_publish 台账异常 (不影响视频输出): {e}")

            now_s = datetime.now().isoformat(timespec="seconds")
            with _ACTIVE_KNOWLEDGE_LOCK:
                _ACTIVE_KNOWLEDGE_STATE.update({
                    "status": "completed",
                    "progress": 100,
                    "message": f"🎉 路径B工业级知识视频《{topic_info.get('title')}》生成完成！",
                    "updated_at": now_s,
                    "result": {
                        "success": True,
                        "video_path": str(video_path),
                        "video_url": video_url,
                        "cover_path": kb_cover_p,
                        "cover_url": kb_cover_u,
                        "poster_url": kb_poster_u,
                        "duration": res.get("duration", 0),
                        "file_size_mb": round(file_size_mb, 2),
                        "title": topic_info.get("title", ""),
                        "authority_doc": topic_info.get("doc_no") or "",
                        "series_id": series_id,
                        "episode_index": episode_index,
                        "attachments_dir": str(resolve_attachments_dir(series_id, episode_index)),
                    },
                    "error": "",
                })
                _save_knowledge_state()
        except Exception as exc:
            now_s = datetime.now().isoformat(timespec="seconds")
            with _ACTIVE_KNOWLEDGE_LOCK:
                _ACTIVE_KNOWLEDGE_STATE.update({
                    "status": "failed",
                    "progress": 0,
                    "message": f"❌ 知识视频生成异常: {exc}",
                    "updated_at": now_s,
                    "error": str(exc),
                })
                _save_knowledge_state()

    global _ACTIVE_KNOWLEDGE_WORKER_THREAD
    _ACTIVE_KNOWLEDGE_WORKER_THREAD = threading.Thread(target=_worker, daemon=True)
    _ACTIVE_KNOWLEDGE_WORKER_THREAD.start()
    with _ACTIVE_KNOWLEDGE_LOCK:
        return {"success": True, **dict(_ACTIVE_KNOWLEDGE_STATE)}


def get_knowledge_video_status() -> Dict[str, Any]:
    """获取当前正在执行或最近一次完成的路径B知识视频生成状态。"""
    with _ACTIVE_KNOWLEDGE_LOCK:
        _load_knowledge_state()
        if _ACTIVE_KNOWLEDGE_STATE.get("status") == "running" and not is_knowledge_worker_alive():
            _ACTIVE_KNOWLEDGE_STATE["status"] = "failed"
            _ACTIVE_KNOWLEDGE_STATE["error"] = "后台渲染线程已中断"
            _ACTIVE_KNOWLEDGE_STATE["message"] = "⚠️ 渲染任务意外中断，已自动释放锁，随时可重新启动。"
            _save_knowledge_state()
        return {"success": True, **dict(_ACTIVE_KNOWLEDGE_STATE)}


def get_knowledge_batch_preview(body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    【合集文案全景审核】
    提取该合集下全部剧集的完整文案、黄金3秒Hook、核心讲解重点、争议痛点以及4张卡片指标预览，
    供辉哥在批量一键制片前进行全景审核与微调。
    """
    body = body or {}
    series_id = body.get("series_id") or "series_land_extension_30y"

    try:
        import topic_series_engine as tse
    except ImportError:
        sys.path.insert(0, str(STUDIO_DIR))
        import topic_series_engine as tse

    all_series = {}
    try:
        import gdrive_knowledge_series_engine as gse
        all_series = gse.get_all_merged_knowledge_series()
    except Exception:
        pass
    if not all_series:
        all_series = dict(getattr(tse, "KNOWLEDGE_COLLECTION_SERIES", {}))
        try:
            import gdrive_knowledge_series_engine as gse
            all_series.update(gse.load_dynamic_knowledge_series())
        except Exception:
            pass

    series_cfg = all_series.get(series_id) or {}
    series_title = series_cfg.get("series_title") or "农业工业级知识专题"
    tag = series_cfg.get("tag") or "政策规范"
    description = series_cfg.get("description") or ""
    episodes_raw = series_cfg.get("episodes") or []

    episodes_preview = []
    for ep in episodes_raw:
        ep_num = int(ep.get("episode") or 1)
        try:
            spec = get_knowledge_specs_preview({"series_id": series_id, "episode_index": ep_num})
            topic_info = spec.get("topic_info") or {}
            cards = spec.get("cards") or {}
            existing_vid = spec.get("existing_video")
        except Exception as e:
            logger.warning(f"获取分集 {ep_num} 预览配置异常: {e}")
            topic_info = ep
            cards = {}
            existing_vid = None

        episodes_preview.append({
            "episode": ep_num,
            "title": topic_info.get("title") or ep.get("title") or f"第{ep_num}集",
            "doc_no": topic_info.get("doc_no") or ep.get("doc_no") or "",
            "authority_source": topic_info.get("authority_source") or ep.get("authority_source") or "农业农村部标准规范",
            "hook": topic_info.get("hook") or ep.get("hook") or "",
            "narrative_focus": topic_info.get("narrative_focus") or ep.get("narrative_focus") or "",
            "controversy": topic_info.get("controversy") or ep.get("controversy") or "",
            "cta_toolkit": topic_info.get("cta_toolkit") or ep.get("cta_toolkit") or "",
            "tags": topic_info.get("tags") or ep.get("tags") or [],
            "cards": cards,
            "existing_video": existing_vid,
            "has_video": existing_vid is not None,
        })

    return {
        "success": True,
        "series_id": series_id,
        "series_title": series_title,
        "tag": tag,
        "description": description,
        "total_episodes": len(episodes_preview),
        "episodes": episodes_preview
    }


def start_knowledge_batch_job(body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    【一键制作合集全部视频】
    在审核全部文案内容后，异步在后台一键制作当前合集内的全部视频！
    按序连续生产各分集，自动注入专属口播、4张实色Slate-800工业卡片、100%排他素材与专属1080×1920封面，
    并自动入库矩阵待发布列表。
    """
    body = body or {}
    series_id = body.get("series_id") or "series_land_extension_30y"
    raw_bgm = body.get("bgm_name") or "neutral_policy_deep_dive.mp3"
    bgm_name = Path(str(raw_bgm)).name
    bgm_name = re.sub(r"[^\w\.-]", "_", bgm_name) or "neutral_policy_deep_dive.mp3"
    skip_existing = bool(body.get("skip_existing", False))
    episodes_override = body.get("episodes_override") or []

    preview = get_knowledge_batch_preview({"series_id": series_id})
    episodes = preview.get("episodes") or []
    if not episodes:
        return {"success": False, "error": f"未找到专题合集 {series_id} 的分集配置"}

    series_title = preview.get("series_title") or series_id

    force = bool(body.get("force", False))

    with _ACTIVE_KNOWLEDGE_LOCK:
        if _ACTIVE_KNOWLEDGE_STATE.get("status") == "running" and is_knowledge_worker_alive() and not force:
            return {
                "success": True,
                "already_running": True,
                **dict(_ACTIVE_KNOWLEDGE_STATE),
            }
        now_iso = datetime.now().isoformat(timespec="seconds")
        batch_job_id = f"batch_kb_{int(time.time())}"
        _ACTIVE_KNOWLEDGE_STATE.update({
            "status": "running",
            "mode": "batch",
            "series_id": series_id,
            "series_title": series_title,
            "total_episodes": len(episodes),
            "current_episode_index": 1,
            "current_episode_title": episodes[0].get("title", ""),
            "completed_episodes": [],
            "progress": 2,
            "message": f"🚀 正在启动合集《{series_title}》全部 {len(episodes)} 集一键批量制作...",
            "job_id": batch_job_id,
            "started_at": now_iso,
            "updated_at": now_iso,
            "result": None,
            "error": "",
        })
        _save_knowledge_state()

    def _batch_worker():
        completed_list = []
        failed_episodes = []
        total_eps = len(episodes)
        override_map = {item.get("episode"): item for item in episodes_override if isinstance(item, dict)}

        for idx, ep_data in enumerate(episodes, start=1):
            ep_num = int(ep_data.get("episode") or idx)
            ep_title = ep_data.get("title") or f"第{ep_num}集"

            # 检查是否跳过已有成片
            if skip_existing and ep_data.get("has_video"):
                now_s = datetime.now().isoformat(timespec="seconds")
                vid_info = ep_data.get("existing_video") or {}
                completed_list.append({
                    "episode": ep_num,
                    "title": ep_title,
                    "video_path": vid_info.get("video_path"),
                    "video_url": vid_info.get("video_url"),
                    "cover_path": vid_info.get("cover_path"),
                    "cover_url": vid_info.get("cover_url"),
                    "duration": vid_info.get("duration", 0),
                    "skipped": True
                })
                with _ACTIVE_KNOWLEDGE_LOCK:
                    _ACTIVE_KNOWLEDGE_STATE["completed_episodes"] = list(completed_list)
                    _ACTIVE_KNOWLEDGE_STATE["progress"] = int((idx / total_eps) * 100)
                    _ACTIVE_KNOWLEDGE_STATE["message"] = f"第 {idx}/{total_eps} 集《{ep_title}》已有成片，已跳过"
                    _ACTIVE_KNOWLEDGE_STATE["updated_at"] = now_s
                    _save_knowledge_state()
                continue

            base_pct = int(((idx - 1) / total_eps) * 100)
            step_chunk = max(1, int(100 / total_eps))

            def _inner_prog(pct: int, msg: str):
                cur_overall = min(99, base_pct + int((pct / 100.0) * step_chunk))
                now_s = datetime.now().isoformat(timespec="seconds")
                with _ACTIVE_KNOWLEDGE_LOCK:
                    _ACTIVE_KNOWLEDGE_STATE["status"] = "running"
                    _ACTIVE_KNOWLEDGE_STATE["mode"] = "batch"
                    _ACTIVE_KNOWLEDGE_STATE["series_id"] = series_id
                    _ACTIVE_KNOWLEDGE_STATE["series_title"] = series_title
                    _ACTIVE_KNOWLEDGE_STATE["progress"] = cur_overall
                    _ACTIVE_KNOWLEDGE_STATE["current_episode_index"] = ep_num
                    _ACTIVE_KNOWLEDGE_STATE["current_episode_title"] = ep_title
                    _ACTIVE_KNOWLEDGE_STATE["message"] = f"[{idx}/{total_eps}集] 《{ep_title}》: {msg}"
                    _ACTIVE_KNOWLEDGE_STATE["updated_at"] = now_s
                    _save_knowledge_state()

            try:
                _inner_prog(10, "正在组装本集文案与卡片微调参数...")
                ep_override = override_map.get(ep_num) or {}
                spec_body = {"series_id": series_id, "episode_index": ep_num}
                if ep_override.get("cards"):
                    spec_body["cards_user_edited"] = ep_override["cards"]
                if ep_override.get("title"):
                    spec_body["title"] = ep_override["title"]

                preview_data = get_knowledge_specs_preview(spec_body)
                topic_info = preview_data.get("topic_info") or {}
                cards = preview_data.get("cards") or {}

                for k in ("card1_data", "card2_data", "card3_data", "card4_data", "card5_data", "card_timings"):
                    if cards.get(k):
                        topic_info[k] = cards[k]

                cand_voice = VOICE_CACHE_DIR / f"{series_id}_ep{ep_num}.mp3"
                voice_path = cand_voice if cand_voice.exists() else None
                cand_vtt = VOICE_CACHE_DIR / f"{series_id}_ep{ep_num}.vtt"
                vtt_path = cand_vtt if cand_vtt.exists() else None

                _inner_prog(25, "正在调度三大素材库并排他选取高清镜头...")
                builder = KnowledgeVideoBuilder()
                res = builder.generate(
                    topic_info=topic_info,
                    voice_path=voice_path,
                    vtt_path=vtt_path,
                    bgm_name=bgm_name,
                    progress_callback=_inner_prog
                )

                _inner_prog(90, "正在生成专属工业封面并入库待发布台账...")
                video_path = Path(res["video_path"])
                video_url = res.get("video_url") or f"/static/knowledge_videos/{video_path.name}"
                file_size_mb = video_path.stat().st_size / (1024 * 1024) if video_path.exists() else 0.0
                kb_cover_p = res.get("cover_path") or ""
                kb_cover_u = res.get("cover_url") or ""

                try:
                    import api_matrix_publish
                    tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
                    now_iso_t = datetime.now().isoformat(timespec="seconds")
                    task_item = {
                        "id": f"pub_kb_{int(time.time())}_{ep_num}",
                        "title": topic_info.get("title", ""),
                        "video_path": str(video_path),
                        "video_url": video_url,
                        "cover_path": kb_cover_p,
                        "cover_url": kb_cover_u,
                        "poster_url": kb_cover_u,
                        "target_account_name": "乡村资产观察 (抖音)",
                        "target_account_id": "douyin_2",
                        "status": "待发布",
                        "created_at": now_iso_t,
                        "updated_at": now_iso_t,
                        "publish_eligible": True,
                        "quality_confirmed": True,
                        "materials_written_off": True,
                        "lane": "ai",
                        "path_lane": "ai",
                        "daily_slot_type": "knowledge_collection_episode",
                        "duration": res.get("duration", 0),
                        "file_size_mb": round(file_size_mb, 2),
                        "copywriting": topic_info.get("copywriting", "") or topic_info.get("hook", ""),
                        "topic": " ".join(topic_info.get("tags") or ["#农业智库", "#政策解读", "#芋灵辉"]),
                    }
                    norm_title = api_matrix_publish._norm_title_key(task_item["title"])
                    existing_task = next(
                        (t for t in tasks if t.get("status") in ("pending", "待发布") and api_matrix_publish._norm_title_key(t.get("title", "")) == norm_title),
                        None
                    )
                    if existing_task is not None:
                        for field in ("video_path", "video_url", "cover_path", "cover_url", "poster_url", "duration", "file_size_mb", "status"):
                            existing_task[field] = task_item.get(field, "")
                        existing_task["updated_at"] = now_iso_t
                    else:
                        tasks.insert(0, task_item)
                    api_matrix_publish._write_json(api_matrix_publish.TASKS_FILE, tasks)
                except Exception as e:
                    logger.warning(f"登记发布台账异常: {e}")

                completed_list.append({
                    "episode": ep_num,
                    "title": ep_title,
                    "video_path": str(video_path),
                    "video_url": video_url,
                    "cover_path": kb_cover_p,
                    "cover_url": kb_cover_u,
                    "duration": res.get("duration", 0),
                    "file_size_mb": round(file_size_mb, 2),
                })
                with _ACTIVE_KNOWLEDGE_LOCK:
                    _ACTIVE_KNOWLEDGE_STATE["completed_episodes"] = list(completed_list)
                    _save_knowledge_state()

            except Exception as ep_err:
                import traceback
                err_detail = traceback.format_exc()
                print(f"[KnowledgeVideoBuilder] ❌ 批量制作第 {ep_num} 集异常: {ep_err}\n{err_detail}", flush=True)
                logger.error(f"批量制作第 {ep_num} 集异常: {ep_err}\n{err_detail}")
                failed_episodes.append({
                    "episode": ep_num,
                    "title": ep_title,
                    "error": str(ep_err)
                })

        now_fin = datetime.now().isoformat(timespec="seconds")
        all_success = (len(completed_list) == total_eps) and not failed_episodes
        with _ACTIVE_KNOWLEDGE_LOCK:
            final_status = "completed" if all_success else ("failed" if not completed_list else "completed_partial")
            if all_success:
                msg = f"🎉 合集《{series_title}》全部 {total_eps} 集视频与专属封面已批量制作完成！已全量入库待发布队列。"
            elif completed_list:
                failed_eps_str = "、".join([f"第{x['episode']}集" for x in failed_episodes])
                msg = f"⚠️ 合集《{series_title}》已制作完成 {len(completed_list)}/{total_eps} 集！{failed_eps_str}制作遇阻已记录。"
            else:
                msg = f"❌ 合集《{series_title}》批量制作失败: {failed_episodes[0]['error'] if failed_episodes else '未知异常'}"

            _ACTIVE_KNOWLEDGE_STATE.update({
                "status": final_status,
                "mode": "batch",
                "progress": 100 if all_success else int((len(completed_list) / max(1, total_eps)) * 100),
                "message": msg,
                "updated_at": now_fin,
                "result": {
                    "batch_completed": all_success,
                    "series_id": series_id,
                    "series_title": series_title,
                    "total_episodes": total_eps,
                    "completed_count": len(completed_list),
                    "completed_episodes": completed_list,
                    "failed_episodes": failed_episodes,
                },
                "error": failed_episodes[0]["error"] if failed_episodes else "",
            })
            _save_knowledge_state()

    global _ACTIVE_KNOWLEDGE_WORKER_THREAD
    _ACTIVE_KNOWLEDGE_WORKER_THREAD = threading.Thread(target=_batch_worker, daemon=True)
    _ACTIVE_KNOWLEDGE_WORKER_THREAD.start()
    with _ACTIVE_KNOWLEDGE_LOCK:
        return {"success": True, **dict(_ACTIVE_KNOWLEDGE_STATE)}


def resolve_attachments_dir(series_id: str = "", episode_index: int = 1, custom_path: str = "") -> Path:
    if custom_path:
        p = Path(custom_path)
        if p.exists() and p.is_dir():
            return p
    target_name = f"{series_id}_ep{episode_index}" if series_id else "general"
    p = ATTACHMENTS_DIR / target_name
    p.mkdir(parents=True, exist_ok=True)
    return p


def open_attachments_directory(params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    params = params or {}
    series_id = params.get("series_id", "series_land_extension_30y")
    ep_idx = int(params.get("episode_index") or 2)
    p = resolve_attachments_dir(series_id, ep_idx)
    try:
        subprocess.Popen(["open", str(p)])
        return {"success": True, "path": str(p), "message": f"已在访达中打开附件目录: {p.name}"}
    except Exception as e:
        return {"success": False, "error": str(e), "path": str(p)}


def copy_attachments_path(params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    params = params or {}
    series_id = params.get("series_id", "series_land_extension_30y")
    ep_idx = int(params.get("episode_index") or 2)
    p = resolve_attachments_dir(series_id, ep_idx)
    path_str = str(p.resolve())
    try:
        subprocess.run(["pbcopy"], input=path_str.encode("utf-8"), check=False, timeout=2)
    except Exception:
        pass
    return {"success": True, "path": path_str, "message": f"已成功复制附件目录路径: {path_str}"}



def generate_knowledge_cover_api(params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """独立生成/重新生成路径B知识视频专属 1080×1920 封面，支持卡片微调参数实时反映在封面上。"""
    params = params or {}
    preview_data = get_knowledge_specs_preview(params)
    topic_info = preview_data.get("topic_info") or {}
    if params.get("title"):
        topic_info["title"] = params.get("title")

    # 优先使用前端传入的卡片数据（即用户可能实时微调过的指标数据）
    cards_data = {
        "card0_data": params.get("card0_data") or (preview_data.get("cards") or {}).get("card0_data"),
        "card1_data": params.get("card1_data") or (preview_data.get("cards") or {}).get("card1_data"),
        "card2_data": params.get("card2_data") or (preview_data.get("cards") or {}).get("card2_data"),
        "card3_data": params.get("card3_data") or (preview_data.get("cards") or {}).get("card3_data"),
        "card4_data": params.get("card4_data") or (preview_data.get("cards") or {}).get("card4_data"),
    }

    existing_vid = preview_data.get("existing_video") or {}
    video_path = Path(existing_vid.get("video_path")) if existing_vid.get("video_path") else None

    res = render_knowledge_cover(
        video_path=video_path,
        series_info=topic_info,
        cards_data=cards_data,
    )

    # 同步更新发布台账 tasks.json 与 mix_jobs.json
    try:
        import api_matrix_publish
        norm_title = api_matrix_publish._norm_title_key(topic_info.get("title", ""))
        tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, default=[])
        if isinstance(tasks, list):
            updated = False
            for t in tasks:
                if api_matrix_publish._norm_title_key(t.get("title", "")) == norm_title or (video_path and t.get("video_path") == str(video_path)):
                    t["cover_path"] = res["cover_path"]
                    t["cover_url"] = res["cover_url"]
                    t["poster_url"] = res["poster_url"]
                    updated = True
            if updated:
                api_matrix_publish._write_json(api_matrix_publish.TASKS_FILE, tasks)

        jobs = api_matrix_publish._read_json(api_matrix_publish.MIX_JOBS_FILE, default={})
        if isinstance(jobs, dict):
            j_updated = False
            for jid, j in jobs.items():
                if jid.startswith("job_kb"):
                    j_res = j.get("result") or {}
                    if (video_path and j_res.get("video_path") == str(video_path)) or api_matrix_publish._norm_title_key(j_res.get("title", "")) == norm_title:
                        j_res["cover_path"] = res["cover_path"]
                        j_res["cover_url"] = res["cover_url"]
                        j_res["poster_url"] = res["poster_url"]
                        for r in (j_res.get("results") or []):
                            r["cover_path"] = res["cover_path"]
                            r["cover_url"] = res["cover_url"]
                            r["poster_url"] = res["poster_url"]
                        j_updated = True
            if j_updated:
                api_matrix_publish._write_json(api_matrix_publish.MIX_JOBS_FILE, jobs)
    except Exception as e:
        print(f"[KnowledgeVideoBuilder] 更新台账封面字段异常: {e}")

    return {
        "success": True,
        "message": "1080×1920 工业级合规专属封面已生成并与视频绑定",
        **res,
    }
