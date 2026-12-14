"""
Remotion 缓存 · 通用渲染器（支持 Cover + Ending）
=========================================
辉哥的核心诉求：封面/片尾内容基本固化，Remotion 首次渲染 10-15s，之后永久命中缓存。

工作流：
1. 根据 cover_outro_config.json 里所有相关字段计算 hash
2. hash → assets/ending_cache/{cover|ending}_<hash>.mp4
3. 命中 → 直接返回路径（0 秒开销）
4. 未命中 → 后台调 npx remotion render → 落盘
5. 渲染失败 → 返回 None，调用方回退到 PIL 静态图路径
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent
REMOTION_DIR = PROJECT_ROOT / "remotion_ending"
CACHE_DIR = PROJECT_ROOT / "assets" / "ending_cache"
REMOTION_FPS = 30
CACHE_SCHEMA_VERSION = 3

# 参与 ENDING hash 的字段（改动其一 → 缓存失效）
_ENDING_HASH_KEYS = (
    "platform",
    "target_platform",
    "ending_title",
    "ending_subtitle",
    "ending_guide",
    "ending_bg_color1",
    "ending_bg_color2",
    "ending_title_color",
    "ending_subtitle_color",
    "ending_guide_color",
    "ending_ring_color",
    "ending_title_size",
    "ending_subtitle_size",
    "ending_guide_size",
    "ending_title_bold",
    "ending_subtitle_bold",
    "ending_guide_bold",
    "ending_logo_enabled",
    "ending_logo_path",
    "ending_audio_enabled",
    "ending_audio_volume",
    "ending_show_safe_guide",
)

# 参与 COVER hash 的字段
_COVER_HASH_KEYS = (
    "video_title",
    "title",
    "cover_badge",
    "cover_fixed_title",
    "cover_number_text",
    "cover_subtitle",
    "cover_fixed_title_size",
    "cover_number_size",
    "cover_subtitle_size",
    "cover_badge_size",
    "cover_title_size",
    "cover_title_color",
    "cover_title_bold",
    "cover_title_y",
    "cover_badge_color",
    "cover_badge_bg",
    "cover_badge_bold",
    "cover_card_border",
    "cover_card_bg",
    "cover_fixed_title_color",
    "cover_fixed_title_bold",
    "cover_number_color",
    "cover_number_bold",
    "cover_subtitle_color",
    "cover_subtitle_bold",
    "cover_theme_main",
    "cover_theme_accent",
    "cover_theme_highlight",
    "cover_bg_path",
    "cover_bg_enabled",
    "cover_logo_enabled",
    "cover_logo_path",
    "cover_show_safe_guide",
    "cover_title",
)

# v10.7 参与 COVER_POLICY hash 的字段（政策解读/干货分享封面）
_COVER_POLICY_HASH_KEYS = (
    "policy_category_tag",
    "policy_main_title",
    "policy_key_point",
    "policy_bullet1",
    "policy_bullet2",
    "policy_bullet3",
    "policy_source_text",
    "policy_issue_no",
    "policy_theme_main",
    "policy_theme_accent",
    "policy_theme_highlight",
    "policy_tag_y",
    "policy_main_title_y",
    "policy_key_point_y",
    "policy_tag_size",
    "policy_tag_color",
    "policy_tag_bold",
    "policy_main_title_size",
    "policy_main_title_color",
    "policy_main_title_bold",
    "policy_key_point_size",
    "policy_key_point_color",
    "policy_key_point_bold",
    "cover_card_border",
    "cover_card_bg",
    "policy_bg_path",
    "policy_bg_enabled",
    "policy_logo_enabled",
    "policy_logo_path",
    "policy_show_safe_guide",

    "cover_fixed_title",
    "cover_title",
    "cover_subtitle",
)

# 农技实操封面 hash 字段
_COVER_TECHNIQUE_HASH_KEYS = (
    "technique_category_tag",
    "technique_main_title",
    "technique_key_point",
    "technique_source_text",
    "technique_issue_no",
    "technique_theme_main",
    "technique_theme_accent",
    "technique_theme_highlight",
    "policy_bg_path",
    "policy_bg_enabled",
    "policy_logo_enabled",
    "policy_logo_path",
    "show_safe_guide",

    "cover_fixed_title",
    "cover_title",
    "cover_subtitle",
)

# 市场行情封面 hash 字段
_COVER_MARKET_HASH_KEYS = (
    "market_category_tag",
    "market_main_title",
    "market_key_point",
    "market_source_text",
    "market_issue_no",
    "market_theme_main",
    "market_theme_accent",
    "market_theme_highlight",
    "policy_bg_path",
    "policy_bg_enabled",
    "policy_logo_enabled",
    "policy_logo_path",
    "show_safe_guide",

    "cover_fixed_title",
    "cover_title",
    "cover_subtitle",
)

# 避坑实录封面 hash 字段
_COVER_EXPERIENCE_HASH_KEYS = (
    "experience_category_tag",
    "experience_main_title",
    "experience_key_point",
    "experience_source_text",
    "experience_issue_no",
    "experience_theme_main",
    "experience_theme_accent",
    "experience_theme_highlight",
    "policy_bg_path",
    "policy_bg_enabled",
    "policy_logo_enabled",
    "policy_logo_path",
    "show_safe_guide",

    "cover_fixed_title",
    "cover_title",
    "cover_subtitle",
)

# 专属政策解读/AI知识片尾参与 hash 的字段
_ENDING_POLICY_HASH_KEYS = (
    "platform",
    "target_platform",
    "ending_policy_title",
    "ending_policy_subtitle",
    "ending_policy_guide",
    "ending_policy_tag_text",
    "ending_policy_hook_text",
    "ending_policy_theme_main",
    "ending_policy_theme_main_dark",
    "ending_policy_theme_accent",
    "ending_policy_theme_highlight",
    "ending_policy_title_color",
    "ending_policy_subtitle_color",
    "ending_policy_guide_color",
    "ending_policy_title_size",
    "ending_policy_subtitle_size",
    "ending_policy_guide_size",
    "ending_policy_title_bold",
    "ending_policy_subtitle_bold",
    "ending_policy_guide_bold",
    "ending_policy_logo_enabled",
    "ending_policy_logo_path",
    "ending_policy_audio_enabled",
    "ending_policy_audio_volume",
    "ending_policy_show_safe_guide",

    "ending_title",
    "ending_subtitle",
    "ending_guide",
    "ending_title_size",
    "ending_subtitle_size",
    "ending_guide_size",
    "ending_title_bold",
    "ending_subtitle_bold",
    "ending_guide_bold",
    "ending_title_color",
    "ending_subtitle_color",
    "ending_guide_color",
    "ending_ring_color",
    "ending_bg_color1",
    "ending_bg_color2",
    "ending_show_safe_guide",
)

# 农技实操片尾 hash 字段
_ENDING_TECHNIQUE_HASH_KEYS = (
    "platform",
    "target_platform",
    "ending_technique_title",
    "ending_technique_subtitle",
    "ending_technique_guide",
    "ending_technique_tag_text",
    "ending_technique_hook_text",
    "ending_technique_theme_main",
    "ending_technique_theme_accent",
    "ending_technique_theme_highlight",
    "ending_technique_title_color",
    "ending_technique_subtitle_color",
    "ending_technique_guide_color",
    "ending_technique_title_size",
    "ending_technique_subtitle_size",
    "ending_technique_guide_size",
    "ending_technique_title_bold",
    "ending_technique_subtitle_bold",
    "ending_technique_guide_bold",
    "ending_policy_logo_enabled",
    "ending_policy_logo_path",
    "ending_policy_audio_enabled",
    "ending_policy_audio_volume",
    "ending_technique_show_safe_guide",

    "ending_title",
    "ending_subtitle",
    "ending_guide",
    "ending_title_size",
    "ending_subtitle_size",
    "ending_guide_size",
    "ending_title_bold",
    "ending_subtitle_bold",
    "ending_guide_bold",
    "ending_title_color",
    "ending_subtitle_color",
    "ending_guide_color",
    "ending_ring_color",
    "ending_bg_color1",
    "ending_bg_color2",
    "ending_show_safe_guide",
)

# 市场行情片尾 hash 字段
_ENDING_MARKET_HASH_KEYS = (
    "platform",
    "target_platform",
    "ending_market_title",
    "ending_market_subtitle",
    "ending_market_guide",
    "ending_market_tag_text",
    "ending_market_hook_text",
    "ending_market_theme_main",
    "ending_market_theme_accent",
    "ending_market_theme_highlight",
    "ending_market_title_color",
    "ending_market_subtitle_color",
    "ending_market_guide_color",
    "ending_market_title_size",
    "ending_market_subtitle_size",
    "ending_market_guide_size",
    "ending_market_title_bold",
    "ending_market_subtitle_bold",
    "ending_market_guide_bold",
    "ending_policy_logo_enabled",
    "ending_policy_logo_path",
    "ending_policy_audio_enabled",
    "ending_policy_audio_volume",
    "ending_market_show_safe_guide",

    "ending_title",
    "ending_subtitle",
    "ending_guide",
    "ending_title_size",
    "ending_subtitle_size",
    "ending_guide_size",
    "ending_title_bold",
    "ending_subtitle_bold",
    "ending_guide_bold",
    "ending_title_color",
    "ending_subtitle_color",
    "ending_guide_color",
    "ending_ring_color",
    "ending_bg_color1",
    "ending_bg_color2",
    "ending_show_safe_guide",
)

# 避坑实录片尾 hash 字段
_ENDING_EXPERIENCE_HASH_KEYS = (
    "platform",
    "target_platform",
    "ending_experience_title",
    "ending_experience_subtitle",
    "ending_experience_guide",
    "ending_experience_tag_text",
    "ending_experience_hook_text",
    "ending_experience_theme_main",
    "ending_experience_theme_accent",
    "ending_experience_theme_highlight",
    "ending_experience_title_color",
    "ending_experience_subtitle_color",
    "ending_experience_guide_color",
    "ending_experience_title_size",
    "ending_experience_subtitle_size",
    "ending_experience_guide_size",
    "ending_experience_title_bold",
    "ending_experience_subtitle_bold",
    "ending_experience_guide_bold",
    "ending_policy_logo_enabled",
    "ending_policy_logo_path",
    "ending_policy_audio_enabled",
    "ending_policy_audio_volume",
    "ending_experience_show_safe_guide",

    "ending_title",
    "ending_subtitle",
    "ending_guide",
    "ending_title_size",
    "ending_subtitle_size",
    "ending_guide_size",
    "ending_title_bold",
    "ending_subtitle_bold",
    "ending_guide_bold",
    "ending_title_color",
    "ending_subtitle_color",
    "ending_guide_color",
    "ending_ring_color",
    "ending_bg_color1",
    "ending_bg_color2",
    "ending_show_safe_guide",
)

CACHE_DIR.mkdir(parents=True, exist_ok=True)


# ========================================
# 通用工具
# ========================================

def is_ready() -> bool:
    return (REMOTION_DIR / "node_modules" / "remotion").exists()


def _compute_hash(config: dict, keys: tuple, duration_sec: float, width: int, height: int, extra_mtime_files: tuple = ()) -> str:
    payload = {k: config.get(k) for k in keys}
    payload["_cache_schema"] = CACHE_SCHEMA_VERSION
    payload["_duration"] = round(float(duration_sec), 2)
    payload["_size"] = f"{width}x{height}"
    # 动态将 ending_cache.py 本身修改时间纳入 hash，确保 Python 层逻辑变动（如防幻觉兜底、标题提取改动）自动导致历史 Remotion 缓存失效
    try:
        py_file = Path(__file__).resolve()
        if py_file.exists():
            payload["_py_mtime"] = int(py_file.stat().st_mtime)
    except Exception:
        pass
    # 动态把关联资产文件(如 Logo、背景图)的修改时间与大小纳入 hash，确保文件发生替换/上传时能够立即感知并重烘焙
    asset_keys = ("ending_logo_path", "cover_logo_path", "cover_bg_path", "policy_bg_path", "ending_policy_logo_path")
    asset_fingerprints = []
    for ak in asset_keys:
        val = str(config.get(ak) or "").strip("'\"")
        if val and Path(val).exists():
            try:
                st = Path(val).stat()
                asset_fingerprints.append(f"{ak}:{int(st.st_mtime)}:{st.st_size}")
            except Exception:
                pass
    if asset_fingerprints:
        payload["_assets"] = "|".join(sorted(asset_fingerprints))
    try:
        stat_bits = []
        for f in extra_mtime_files:
            p = REMOTION_DIR / f
            if p.exists():
                stat_bits.append(int(p.stat().st_mtime))
        payload["_src_mtime"] = sum(stat_bits) if stat_bits else 0
    except Exception:
        payload["_src_mtime"] = 0
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _copy_binary(src_path: str, dst: Path) -> bool:
    """安全拷贝 — 规避 launchd 沙盒下 Desktop 触发的 EDEADLK / TCC。"""
    src_path = str(src_path).strip("'\"")
    if not src_path or not Path(src_path).exists():
        dst.unlink(missing_ok=True)
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(src_path, "rb") as fsrc:
            data = fsrc.read()
        with open(dst, "wb") as fdst:
            fdst.write(data)
        return True
    except Exception as e:
        log.warning(f"[remotion_cache] 拷贝失败({e}) src={src_path}")
        dst.unlink(missing_ok=True)
        return False


def _render_composition(
    composition_id: str,
    out_path: Path,
    props_json: str,
    duration_frames: int,
    width: int,
    height: int,
    timeout: int = 180,
) -> bool:
    """底层 remotion render 调用。返回 True/False。"""
    # launchd/后台进程 PATH 常缺 node — 显式补齐 (优先采用 LTS 稳定版 node)
    node_dirs = []
    for cand in (
        str(Path.home() / ".local" / "bin"),
        str(Path.home() / ".nvm" / "versions" / "node" / "v24.18.0" / "bin"),
        "/opt/homebrew/bin",
        "/usr/local/bin",
    ):
        if Path(cand).exists():
            node_dirs.append(cand)
    prepend = ":".join(node_dirs)
    npx = (
        shutil.which("npx", path=prepend)
        or (str(Path.home() / ".local" / "bin" / "npx") if (Path.home() / ".local" / "bin" / "npx").exists() else None)
        or shutil.which("npx")
        or "/opt/homebrew/bin/npx"
    )
    render_env = {**os.environ, "REMOTION_CHROME_MODE": "chrome-for-testing"}
    existing_path = render_env.get("PATH", "")
    if prepend:
        render_env["PATH"] = f"{prepend}:{existing_path}" if existing_path else prepend

    cmd = [
        npx, "remotion", "render",
        "src/index.ts", composition_id,
        str(out_path),
        f"--props={props_json}",
        f"--frames=0-{duration_frames - 1}",
        "--codec=h264",
        "--crf=18",
        f"--width={width}",
        f"--height={height}",
        "--concurrency=1",
        "--log=error",
    ]
    log.info(f"[remotion_cache] 首次渲染 {composition_id} frames={duration_frames}")
    try:
        r = subprocess.run(
            cmd,
            cwd=str(REMOTION_DIR),
            capture_output=True,
            text=True,
            timeout=timeout,
            env=render_env,
        )
        if r.returncode != 0:
            log.error(f"[remotion_cache] {composition_id} 渲染失败 rc={r.returncode}: {r.stderr[-500:]}")
            return False
        if not out_path.exists() or out_path.stat().st_size < 5000:
            log.error(f"[remotion_cache] {composition_id} 输出过小或缺失")
            return False
        log.info(f"[remotion_cache] {composition_id} 渲染成功 → {out_path} ({out_path.stat().st_size} bytes)")
        return True
    except subprocess.TimeoutExpired:
        log.error(f"[remotion_cache] {composition_id} 渲染超时 ({timeout}s)")
        return False
    except Exception as e:
        log.error(f"[remotion_cache] {composition_id} 渲染异常: {e}")
        return False


# ========================================
# ENDING
# ========================================

def _copy_logo_to_public(config: dict) -> bool:
    """把 ending logo 拷进 public/logo.png"""
    return _copy_binary(config.get("ending_logo_path") or "", REMOTION_DIR / "public" / "logo.png")


def _wav_duration_seconds(path: Path) -> float:
    try:
        with wave.open(str(path), "rb") as wav_file:
            return wav_file.getnframes() / float(wav_file.getframerate())
    except Exception:
        return 0.0


_THEME_DEFAULT_TITLES = {
    "remotion": "芋灵辉 · 懂地更懂你",
    "policy": "芋灵辉 · 懂政策更懂农业",
    "technique": "芋灵辉 · 田间地头农技参谋",
    "market": "芋灵辉 · 产销直联情报中枢",
    "experience": "芋灵辉 · 农业创业避坑指南",
}
_THEME_DEFAULT_SUBTITLES = {
    "remotion": "科学种植 · 科技兴农",
    "policy": "—— 政策算清 · 投资不踩雷 ——",
    "technique": "—— 科学种植管护 · 农事少走弯路 ——",
    "market": "—— 紧盯产地走势 · 掌握一手货源 ——",
    "experience": "—— 算透真实成本 · 守住血汗老本 ——",
}
_THEME_DEFAULT_GUIDES = {
    "remotion": "✦ 点赞 · 收藏 · 关注 ✦",
    "policy": "✦ 关注防坑 · 科学种粮 ✦",
    "technique": "✦ 关注学实操 · 稳产多增收 ✦",
    "market": "✦ 每日行情播报 · 买卖不踩空 ✦",
    "experience": "✦ 听行家大实话 · 创业不交学费 ✦",
}


def _detect_platform(config: dict) -> str:
    """识别目标平台：channels (微信视频号) vs douyin (抖音)"""
    p = str(config.get("platform") or config.get("target_platform") or "douyin").strip().lower()
    if any(k in p for k in ("wechat", "channels", "shipin", "视频号")):
        return "channels"
    return "douyin"


_PLATFORM_THEME_GUIDES = {
    "douyin": {
        "remotion": "✦ 点赞 · 收藏 · 关注 ✦",
        "poster": "✦ 点赞 · 收藏 · 关注 ✦",
        "policy": "✦ 关注防坑 · 评论领表 ✦",
        "technique": "✦ 关注学实操 · 评论领手册 ✦",
        "market": "✦ 关注看行情 · 评论进渠道 ✦",
        "experience": "✦ 关注避雷 · 评论领账本 ✦",
    },
    "channels": {
        "remotion": "✦ 转发好友 · 关注主页 ✦",
        "poster": "✦ 转发好友 · 关注主页 ✦",
        "policy": "✦ 点击主页 · 查验政策原件 ✦",
        "technique": "✦ 转发同行 · 进主页看实操 ✦",
        "market": "✦ 转发合伙人 · 主页看供求 ✦",
        "experience": "✦ 点击主页 · 查验真实实勘 ✦",
    },
}

_PLATFORM_THEME_HOOKS = {
    "douyin": {
        "remotion": "👇 主页看更多 · 评论区聊需求",
        "poster": "👇 主页看更多 · 评论区聊需求",
        "policy": "👇 评论区回复【资料】· 领补贴测算表",
        "technique": "👇 评论区回复【农技】· 领全套病虫害防治手册",
        "market": "👇 评论区回复【行情】· 进入产地直供对接群",
        "experience": "👇 评论区回复【账本】· 领农业真实投资测算模型",
    },
    "channels": {
        "remotion": "👇 点击主页查验现场视频 · 微信私域直联",
        "poster": "👇 点击主页查验现场视频 · 微信私域直联",
        "policy": "👇 点击主页查验政策核验文档与合规清单",
        "technique": "👇 点击主页查验田间技术实勘档案与技术库",
        "market": "👇 点击主页查验产销直供档案与一手供求",
        "experience": "👇 点击主页查验宗地实勘与权属排雷白皮书",
    },
}


def _resolve_ending_hook_text(config: dict, theme: str, default_val: str = "") -> str:
    """根据目标平台智能解析专属行动号召钩子"""
    platform = _detect_platform(config)
    norm_theme = "remotion" if theme in ("remotion", "poster") else theme
    explicit = (
        config.get(f"ending_{theme}_hook_text_{platform}")
        or config.get(f"ending_{norm_theme}_hook_text_{platform}")
        or config.get(f"ending_{theme}_hook_text")
        or config.get(f"ending_{norm_theme}_hook_text")
        or config.get(f"ending_hook_text_{platform}")
        or config.get("ending_hook_text")
    )
    if explicit and str(explicit).strip():
        return str(explicit).strip()
    return _PLATFORM_THEME_HOOKS.get(platform, {}).get(theme) or _PLATFORM_THEME_HOOKS.get(platform, {}).get(norm_theme, default_val)


def _resolve_ending_text(config: dict, theme: str, field: str, default_val: str) -> str:
    """
    智能解析片尾文字：
    1. 优先专属字段 ending_{theme}_{field} 或按平台 ending_{theme}_{field}_{platform}
    2. 其次通用字段 ending_{field}，但如果通用字段的值是其他主题的默认文案，则舍弃
    3. 兜底当前主题的默认文案 default_val（若 field 为 guide，按平台自适应分流）
    """
    platform = _detect_platform(config)
    norm_theme = "remotion" if theme in ("remotion", "poster") else theme
    if field == "guide":
        platform_dflt = _PLATFORM_THEME_GUIDES.get(platform, {}).get(theme) or _PLATFORM_THEME_GUIDES.get(platform, {}).get(norm_theme)
        if platform_dflt:
            default_val = platform_dflt

    explicit = config.get(f"ending_{theme}_{field}_{platform}") or config.get(f"ending_{theme}_{field}")
    if explicit and str(explicit).strip():
        return str(explicit).strip()
    generic = config.get(f"ending_{field}_{platform}") or config.get(f"ending_{field}")
    if generic and str(generic).strip():
        val = str(generic).strip()
        defaults_map = (
            _THEME_DEFAULT_TITLES if field == "title"
            else (_THEME_DEFAULT_SUBTITLES if field == "subtitle" else _THEME_DEFAULT_GUIDES)
        )
        other_defaults = {v.strip() for k, v in defaults_map.items() if k != theme}
        for p_guides in _PLATFORM_THEME_GUIDES.values():
            other_defaults.update({v.strip() for k, v in p_guides.items() if k != theme})
        # 如果不是其他主题残留的默认文案，且 (当前选中的是本主题 或 与本主题默认相同 或 是自定义文案)
        if val not in other_defaults:
            is_cur = str(config.get("ending_type", "")).strip().lower() in (theme, "poster" if theme == "remotion" else "")
            all_known = {v.strip() for v in defaults_map.values()}
            for p_guides in _PLATFORM_THEME_GUIDES.values():
                all_known.update({v.strip() for v in p_guides.values()})
            if is_cur or val == default_val.strip() or val not in all_known:
                return val
    return default_val


def _resolve_ending_size(config: dict, theme: str, field: str, default_val: int) -> int:
    val = config.get(f"ending_{theme}_{field}_size") or config.get(f"ending_{field}_size")
    if val is not None:
        try:
            return int(val)
        except (ValueError, TypeError):
            pass
    return default_val


def _resolve_ending_bold(config: dict, theme: str, field: str, default_val: bool) -> bool:
    specific = config.get(f"ending_{theme}_{field}_bold")
    if specific is not None:
        return bool(specific)
    generic = config.get(f"ending_{field}_bold")
    if generic is not None:
        return bool(generic)
    return default_val


def _resolve_ending_color(config: dict, theme: str, field: str, default_val: str) -> str:
    specific = config.get(f"ending_{theme}_{field}_color")
    if specific and str(specific).strip():
        return str(specific).strip()
    generic = config.get(f"ending_{field}_color")
    if generic and str(generic).strip():
        return str(generic).strip()
    return default_val


def _build_ending_props_json(
    config: dict,
    duration_frames: int,
    duration_sec: float,
    logo_ok: bool = True,
) -> str:
    logo_enabled_cfg = bool(config.get("ending_logo_enabled", True))
    audio_ok = (REMOTION_DIR / "public" / "ending_audio.wav").exists()
    audio_enabled_cfg = bool(config.get("ending_audio_enabled", True))
    try:
        audio_volume = float(config.get("ending_audio_volume", 1.0))
    except (TypeError, ValueError):
        audio_volume = 1.0
    audio_duration = _wav_duration_seconds(REMOTION_DIR / "public" / "ending_audio.wav")
    # AAC 会产生约 20-40ms 编码尾垫；主体提前 60ms 收住，容器仍严格落在目标时长内。
    audio_target_sec = max(0.1, float(duration_sec) - 0.06)
    audio_playback_rate = max(0.5, min(4.0, audio_duration / audio_target_sec)) if audio_duration else 1.0
    props: dict[str, Any] = {
        "title": _resolve_ending_text(config, "remotion", "title", "芋灵辉 · 懂地更懂你"),
        "subtitle": _resolve_ending_text(config, "remotion", "subtitle", "科学种植 · 科技兴农"),
        "guide": _resolve_ending_text(config, "remotion", "guide", "✦ 点赞 · 收藏 · 关注 ✦"),
        "bgColor1": config.get("ending_bg_color1") or "#faecc4",
        "bgColor2": config.get("ending_bg_color2") or "#f7dfae",
        "titleColor": _resolve_ending_color(config, "remotion", "title", "#c62828"),
        "subtitleColor": _resolve_ending_color(config, "remotion", "subtitle", "#5c4020"),
        "guideColor": _resolve_ending_color(config, "remotion", "guide", "#b8860b"),
        "ringColor": config.get("ending_ring_color") or "#c62828",
        "titleSize": _resolve_ending_size(config, "remotion", "title", 82),
        "subtitleSize": _resolve_ending_size(config, "remotion", "subtitle", 42),
        "guideSize": _resolve_ending_size(config, "remotion", "guide", 48),
        "titleBold": _resolve_ending_bold(config, "remotion", "title", True),
        "subtitleBold": _resolve_ending_bold(config, "remotion", "subtitle", False),
        "guideBold": _resolve_ending_bold(config, "remotion", "guide", True),
        "logoEnabled": logo_enabled_cfg and logo_ok,
        "logoPath": "logo.png" if logo_ok else "",
        "audioEnabled": audio_enabled_cfg and audio_ok,
        "audioPath": "ending_audio.wav" if audio_ok else "",
        "audioVolume": audio_volume,
        "audioPlaybackRate": audio_playback_rate,
        "durationFrames": int(duration_frames),
        "showSafeGuide": bool(config.get("ending_show_safe_guide", False)),
    }
    return json.dumps(props, ensure_ascii=False)


def get_or_render_ending(
    config: dict,
    duration_sec: float = 3.0,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    timeout: int = 180,
    force: bool = False,
    **kwargs,
) -> Path | None:
    if not is_ready():
        log.info("[remotion_cache] Remotion 未安装，跳过 → 回退 PIL")
        return None
    h = _compute_hash(
        config, _ENDING_HASH_KEYS, duration_sec, width, height,
        extra_mtime_files=("src/Ending.tsx", "src/Root.tsx", "remotion.config.ts", "public/ending_audio.wav"),
    )
    out_path = CACHE_DIR / f"ending_{h}.mp4"
    if not force and out_path.exists() and out_path.stat().st_size > 5000:
        log.info(f"[remotion_cache] Ending 命中 → {out_path.name}")
        return out_path
    logo_ok = _copy_logo_to_public(config)
    # Composition 固定 30fps；调用方的 25fps 只用于最终 FFmpeg 成片。
    # 这里必须按 Remotion 自身 fps 算帧数，否则 1.5 秒只会渲染约 1.27 秒。
    duration_frames = max(1, int(round(duration_sec * REMOTION_FPS)))
    props_json = _build_ending_props_json(
        config,
        duration_frames,
        duration_sec=duration_sec,
        logo_ok=logo_ok,
    )
    if _render_composition("Ending", out_path, props_json, duration_frames, width, height, timeout):
        return out_path
    return None


# ========================================
# COVER
# ========================================

def _copy_cover_bg_to_public(config: dict) -> bool:
    """封面背景图拷贝到 public/cover_bg.jpg
    v10.5.10：cover_bg_enabled=True 但 path 空时，自动扫描 assets/branding/cover_bg.{jpg,jpeg,png,webp}
    """
    dst = REMOTION_DIR / "public" / "cover_bg.jpg"
    if not bool(config.get("cover_bg_enabled", False)):
        dst.unlink(missing_ok=True)
        return False
    src = config.get("cover_bg_path") or ""
    if not src or not Path(src).exists():
        branding = Path(__file__).parent / "assets" / "branding"
        for ext in ("jpg", "jpeg", "png", "webp"):
            candidate = branding / f"cover_bg.{ext}"
            if candidate.exists():
                src = str(candidate)
                break
    if not src or not Path(src).exists():
        dst.unlink(missing_ok=True)
        return False
    return _copy_binary(src, dst)


def _copy_cover_logo_to_public(config: dict) -> bool:
    """封面 logo → public/cover_logo.png
    v10.5.7：优先使用同目录下 cover_logo_transparent.png（去白底透明版），fallback 到普通版
    """
    dst = REMOTION_DIR / "public" / "cover_logo.png"
    # 优先透明版
    transparent = Path(config.get("ending_logo_path", "")).parent / "cover_logo_transparent.png"
    candidates = [
        str(transparent) if transparent.exists() else "",
        config.get("cover_logo_path") or "",
        config.get("ending_logo_path") or "",
    ]
    for src in candidates:
        src = str(src).strip("'\"")
        if src and Path(src).exists():
            return _copy_binary(src, dst)
    dst.unlink(missing_ok=True)
    return False


def _pick_valid_title(config: dict, theme_key: str, default_title: str) -> str:
    """提取首个有效非占位标题，严格过滤'出租'、'默认标题'等脏数据。"""
    invalid = {"出租", "默认标题", "视频混剪", "主标题", "标题", "封面标题"}
    candidates = [
        config.get(theme_key),
        config.get("cover_title"),
        config.get("cover_fixed_title"),
        config.get("fixed_title"),
        config.get("main_title"),
        config.get("video_title"),
        config.get("title"),
        config.get("publish_title"),
    ]
    for c in candidates:
        if c:
            s = str(c).strip()
            if s and s not in invalid:
                return s
    return default_title


def _build_cover_props_json(config: dict, bg_ok: bool, logo_ok: bool) -> str:
    # 🎯 辉哥铁律：副标题要简洁清晰，严格在8个字以内（含标点符号严格<=8字）；标的编号统一规范
    raw_sub = str(config.get("cover_subtitle") or config.get("subtitle") or "").strip()
    # 过滤掉死板默认文案
    if raw_sub in {"现场实勘随时交付", "现场实勘·随时交地", "现场实勘", "随时交地", "随时交付"}:
        raw_sub = ""
    clean_sub = __import__("re").sub(r"[✦★#\s\-，,。！!/、]+", " ", raw_sub).strip()
    if not clean_sub or "精品资源" in clean_sub or "现场直拍" in clean_sub:
        final_subtitle = ""
    else:
        # 支持中间有个点或者空格，不粗暴截断
        final_subtitle = raw_sub[:10]

    # 🎯 辉哥铁律：编号严格以真实传入为准！严禁在未传时伪造冒充特定资产编号
    raw_num = str(config.get("cover_number_text") or config.get("number") or "").strip()
    if not raw_num:
        final_number = ""
    elif not raw_num.startswith("编号："):
        final_number = f"编号：{raw_num}"
    else:
        final_number = raw_num

    raw_fixed = config.get("cover_fixed_title") or config.get("fixed_title")
    if raw_fixed and str(raw_fixed).strip() in {"出租", "默认标题", "视频混剪", "主标题", "标题", "封面标题"}:
        raw_fixed = None
    valid_title = _pick_valid_title(config, "poster_main_title", "乡村产业优质资源")
    fixed_title_val = raw_fixed or valid_title
    props: dict[str, Any] = {
        "badge": config.get("cover_badge") or config.get("badge") or "芋灵辉·农业招商",
        "videoTitle": valid_title,
        "fixedTitle": fixed_title_val,
        "number": final_number,
        "subtitle": final_subtitle,
        "themeMain": config.get("cover_theme_main") or "#faecc4",
        "themeAccent": config.get("cover_theme_accent") or "#c62828",
        "themeHighlight": config.get("cover_theme_highlight") or "#b8860b",
        "fixedTitleSize": int(config.get("cover_fixed_title_size") or 54),
        "numberSize": int(config.get("cover_number_size") or 36),
        "subtitleSize": int(config.get("cover_subtitle_size") or 60),
        "badgeSize": int(config.get("cover_badge_size") or 42),
        "badgeColor": config.get("cover_badge_color") or "#ffffff",
        "badgeBg": config.get("cover_badge_bg") or config.get("cover_theme_accent") or "#c62828",
        "badgeBold": bool(config.get("cover_badge_bold", True)),
        "cardBg": config.get("cover_card_bg") or "",
        "cardBorder": config.get("cover_card_border") or config.get("cover_theme_highlight") or "#b8860b",
        "titleColor": config.get("cover_title_color") or "#ffe066",
        "titleBold": bool(config.get("cover_title_bold", True)),
        "fixedTitleColor": config.get("cover_fixed_title_color") or "#ffffff",
        "fixedTitleBold": bool(config.get("cover_fixed_title_bold", True)),
        "numberColor": config.get("cover_number_color") or "#5c4020",
        "numberBold": bool(config.get("cover_number_bold", True)),
        "subtitleColor": config.get("cover_subtitle_color") or config.get("cover_theme_accent") or "#c62828",
        "subtitleBold": bool(config.get("cover_subtitle_bold", True)),
        "bgPath": "cover_bg.jpg" if bg_ok else "",
        "bgEnabled": bg_ok,
        "logoPath": "cover_logo.png" if logo_ok else "",
        # v10.5.3：logo 文件成功拷贝就自动启用（不依赖 cover_logo_enabled 开关，简化辉哥操作）
        "logoEnabled": logo_ok and bool(config.get("cover_logo_enabled", True)),
        "showSafeGuide": bool(config.get("cover_show_safe_guide", False)),
    }
    return json.dumps(props, ensure_ascii=False)


def get_or_render_cover(
    config: dict,
    duration_sec: float = 4.0,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    timeout: int = 180,
    force: bool = False,
    **kwargs,
) -> Path | None:
    if not is_ready():
        log.info("[remotion_cache] Remotion 未安装，跳过 → 回退 PIL")
        return None
    h = _compute_hash(
        config, _COVER_HASH_KEYS, duration_sec, width, height,
        extra_mtime_files=("src/Cover.tsx", "src/Root.tsx", "remotion.config.ts"),
    )
    out_path = CACHE_DIR / f"cover_{h}.mp4"
    if not force and out_path.exists() and out_path.stat().st_size > 5000:
        log.info(f"[remotion_cache] Cover 命中 → {out_path.name}")
        return out_path
    bg_ok = _copy_cover_bg_to_public(config)
    logo_ok = _copy_cover_logo_to_public(config)
    duration_frames = max(1, int(round(duration_sec * fps)))
    props_json = _build_cover_props_json(config, bg_ok, logo_ok)
    if _render_composition("Cover", out_path, props_json, duration_frames, width, height, timeout):
        return out_path
    return None


# ========================================
# COVER POLICY (v10.7 政策解读/干货分享封面)
# ========================================

def _copy_policy_bg_to_public(config: dict) -> bool:
    """政策封面背景图 → public/policy_bg.jpg"""
    dst = REMOTION_DIR / "public" / "policy_bg.jpg"
    if not bool(config.get("policy_bg_enabled", False)):
        dst.unlink(missing_ok=True)
        return False
    src = config.get("policy_bg_path") or ""
    if src and Path(str(src).strip("'\"")).exists():
        return _copy_binary(src, dst)
    # 智能兜底：assets/branding/policy_bg.{jpg,jpeg,png,webp}
    branding_dir = Path("/path/to/home/csMVP/agri_studio/assets/branding")
    for ext in ("jpg", "jpeg", "png", "webp"):
        p = branding_dir / f"policy_bg.{ext}"
        if p.exists():
            return _copy_binary(str(p), dst)
    dst.unlink(missing_ok=True)
    return False


def _copy_policy_logo_to_public(config: dict) -> bool:
    """政策封面 logo → public/policy_logo.png（复用透明 logo 逻辑，与 cover_logo 共享）"""
    dst = REMOTION_DIR / "public" / "policy_logo.png"
    # 优先透明版 cover_logo（与主封面共享 logo）
    transparent = Path("/path/to/home/csMVP/agri_studio/assets/branding/cover_logo_transparent.png")
    if transparent.exists():
        return _copy_binary(str(transparent), dst)
    for k in ("policy_logo_path", "cover_logo_path", "ending_logo_path"):
        src = config.get(k) or ""
        if src and Path(str(src).strip("'\"")).exists():
            return _copy_binary(src, dst)
    dst.unlink(missing_ok=True)
    return False


def _build_policy_props_json(config: dict, bg_ok: bool, logo_ok: bool) -> str:
    raw_main = _pick_valid_title(config, "policy_main_title", "三农政策红利与申报指南·行家权威拆解")

    props: dict[str, Any] = {
        "categoryTag": config.get("policy_category_tag") or "📢 强农惠农 · 政策速览",
        "mainTitle": raw_main,
        "keyPoint": config.get("policy_key_point") or "研判申报条件·明晰扶持边界",
        "bullet1": config.get("policy_bullet1") or "① 申报主体：家庭农场 · 农民合作社 · 种养大户",
        "bullet2": config.get("policy_bullet2") or "② 扶持标准：依属地最新正式文件核准执行",
        "bullet3": config.get("policy_bullet3") or "③ 办理方式：向乡镇农业综合服务中心咨询备案",
        "sourceText": config.get("policy_source_text") or "来源：芋灵辉三农政策研究中心",
        "issueNo": config.get("policy_issue_no") or "强农惠农政策解读专刊",
        "themeMain": config.get("policy_theme_main") or "#0d2b4e",
        "themeAccent": config.get("policy_theme_accent") or "#d4a24c",
        "themeHighlight": config.get("policy_theme_highlight") or "#c62828",
        "bgPath": "policy_bg.jpg" if bg_ok else None,
        "bgEnabled": bool(bg_ok),
        "logoPath": "policy_logo.png" if logo_ok else None,
        "logoEnabled": bool(logo_ok),
        "showSafeGuide": bool(config.get("policy_show_safe_guide", False)),
    }
    return json.dumps(props, ensure_ascii=False)


def get_or_render_cover_policy(
    config: dict,
    duration_sec: float = 4.0,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    timeout: int = 180,
    force: bool = False,
    **kwargs,
) -> Path | None:
    if not is_ready():
        log.info("[remotion_cache] Remotion 未安装，跳过")
        return None
    h = _compute_hash(
        config, _COVER_POLICY_HASH_KEYS, duration_sec, width, height,
        extra_mtime_files=("src/CoverPolicy.tsx", "src/titleWrap.ts", "src/Cover.tsx", "src/Root.tsx", "remotion.config.ts"),
    )
    out_path = CACHE_DIR / f"policy_{h}.mp4"
    if not force and out_path.exists() and out_path.stat().st_size > 5000:
        log.info(f"[remotion_cache] CoverPolicy 命中 → {out_path.name}")
        return out_path
    bg_ok = _copy_policy_bg_to_public(config)
    logo_ok = _copy_policy_logo_to_public(config)
    duration_frames = max(1, int(round(duration_sec * fps)))
    props_json = _build_policy_props_json(config, bg_ok, logo_ok)
    if _render_composition("CoverPolicy", out_path, props_json, duration_frames, width, height, timeout):
        return out_path
    return None


# ========================================
# ENDING POLICY (政策解读/AI知识专属片尾)
# ========================================

def _build_ending_policy_props_json(
    config: dict,
    duration_frames: int,
    duration_sec: float,
    logo_ok: bool = True,
) -> str:
    logo_enabled_cfg = bool(config.get("ending_policy_logo_enabled", True))
    audio_ok = (REMOTION_DIR / "public" / "ending_audio.wav").exists()
    audio_enabled_cfg = bool(config.get("ending_policy_audio_enabled", True))
    try:
        audio_volume = float(config.get("ending_policy_audio_volume", 1.0))
    except (TypeError, ValueError):
        audio_volume = 1.0
    audio_duration = _wav_duration_seconds(REMOTION_DIR / "public" / "ending_audio.wav")
    audio_target_sec = max(0.1, float(duration_sec) - 0.06)
    audio_playback_rate = max(0.5, min(4.0, audio_duration / audio_target_sec)) if audio_duration else 1.0
    props: dict[str, Any] = {
        "title": _resolve_ending_text(config, "policy", "title", "芋灵辉 · 懂政策更懂农业"),
        "subtitle": _resolve_ending_text(config, "policy", "subtitle", "—— 政策算清 · 投资不踩雷 ——"),
        "guide": _resolve_ending_text(config, "policy", "guide", "✦ 关注防坑 · 科学种粮 ✦"),
        "tagText": config.get("ending_policy_tag_text") or "干货分享 · 权威解读",
        "hookText": _resolve_ending_hook_text(config, "policy", "👇 评论区回复【资料】· 领补贴测算表"),
        "themeMain": config.get("ending_policy_theme_main") or "#0d2b4e",
        "themeMainDark": config.get("ending_policy_theme_main_dark") or "#061a30",
        "themeAccent": config.get("ending_policy_theme_accent") or "#d4a24c",
        "themeHighlight": config.get("ending_policy_theme_highlight") or "#c62828",
        "titleColor": _resolve_ending_color(config, "policy", "title", "#ffffff"),
        "subtitleColor": _resolve_ending_color(config, "policy", "subtitle", "#e0c080"),
        "guideColor": _resolve_ending_color(config, "policy", "guide", "#d4a24c"),
        "titleSize": _resolve_ending_size(config, "policy", "title", 60),
        "subtitleSize": _resolve_ending_size(config, "policy", "subtitle", 36),
        "guideSize": _resolve_ending_size(config, "policy", "guide", 46),
        "titleBold": _resolve_ending_bold(config, "policy", "title", True),
        "subtitleBold": _resolve_ending_bold(config, "policy", "subtitle", False),
        "guideBold": _resolve_ending_bold(config, "policy", "guide", True),
        "logoEnabled": logo_enabled_cfg and logo_ok,
        "logoPath": "policy_logo.png" if (REMOTION_DIR / "public" / "policy_logo.png").exists() else ("logo.png" if logo_ok else ""),
        "audioEnabled": audio_enabled_cfg and audio_ok,
        "audioPath": "ending_audio.wav" if audio_ok else "",
        "audioVolume": audio_volume,
        "audioPlaybackRate": audio_playback_rate,
        "durationFrames": int(duration_frames),
        "showSafeGuide": bool(config.get("ending_policy_show_safe_guide", False)),
    }
    return json.dumps(props, ensure_ascii=False)


def get_or_render_ending_policy(
    config: dict,
    duration_sec: float = 3.0,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    timeout: int = 180,
    force: bool = False,
    **kwargs,
) -> Path | None:
    if not is_ready():
        log.info("[remotion_cache] Remotion 未安装，跳过")
        return None
    h = _compute_hash(
        config, _ENDING_POLICY_HASH_KEYS, duration_sec, width, height,
        extra_mtime_files=("src/EndingPolicy.tsx", "src/Root.tsx", "remotion.config.ts", "public/ending_audio.wav"),
    )
    out_path = CACHE_DIR / f"ending_policy_{h}.mp4"
    if not force and out_path.exists() and out_path.stat().st_size > 5000:
        log.info(f"[remotion_cache] EndingPolicy 命中 → {out_path.name}")
        return out_path
    logo_ok = _copy_policy_logo_to_public(config)
    _copy_logo_to_public(config)
    duration_frames = max(1, int(round(duration_sec * REMOTION_FPS)))
    props_json = _build_ending_policy_props_json(
        config,
        duration_frames,
        duration_sec=duration_sec,
        logo_ok=logo_ok,
    )
    if _render_composition("EndingPolicy", out_path, props_json, duration_frames, width, height, timeout):
        return out_path
    return None


# ========================================
# 农技实操体系 (Technique)
# ========================================

def _build_technique_cover_props_json(config: dict, bg_ok: bool, logo_ok: bool) -> str:
    raw_main = _pick_valid_title(config, "technique_main_title", "高产种植管护技术指南·田间精细实操")

    kp = config.get("technique_key_point") or config.get("cover_subtitle")
    if not kp or str(kp).strip() in {"出租", "默认标题", "视频混剪", "主标题", "标题", "封面标题"}:
        kp = "看清长势对症·精准水肥管护"

    props: dict[str, Any] = {
        "categoryTag": config.get("technique_category_tag") or "🌱 农技实操 · 田间必读",
        "mainTitle": raw_main,
        "keyPoint": str(kp).strip(),
        "sourceText": config.get("technique_source_text") or "来源：芋灵辉农技实战中心",
        "issueNo": config.get("technique_issue_no") or "田间管护技术实操专刊",
        "themeMain": config.get("technique_theme_main") or "#092e1b",
        "themeAccent": config.get("technique_theme_accent") or "#84cc16",
        "themeHighlight": config.get("technique_theme_highlight") or "#059669",
        "bgPath": "policy_bg.jpg" if bg_ok else None,
        "bgEnabled": bool(bg_ok),
        "logoPath": "policy_logo.png" if logo_ok else None,
        "logoEnabled": bool(logo_ok),
        "showSafeGuide": bool(config.get("show_safe_guide", False)),
    }
    return json.dumps(props, ensure_ascii=False)


def get_or_render_cover_technique(config: dict, duration_sec: float = 4.0, width: int = 1080, height: int = 1920, fps: int = 30, timeout: int = 180, force: bool = False, **kwargs) -> Path | None:
    if not is_ready():
        return None
    h = _compute_hash(config, _COVER_TECHNIQUE_HASH_KEYS, duration_sec, width, height,
                      extra_mtime_files=("src/CoverTechnique.tsx", "src/titleWrap.ts", "src/Root.tsx", "remotion.config.ts"))
    out_path = CACHE_DIR / f"cover_technique_{h}.mp4"
    if not force and out_path.exists() and out_path.stat().st_size > 5000:
        log.info(f"[remotion_cache] CoverTechnique 命中 → {out_path.name}")
        return out_path
    bg_ok = _copy_policy_bg_to_public(config)
    logo_ok = _copy_policy_logo_to_public(config)
    duration_frames = max(1, int(round(duration_sec * fps)))
    props_json = _build_technique_cover_props_json(config, bg_ok, logo_ok)
    if _render_composition("CoverTechnique", out_path, props_json, duration_frames, width, height, timeout):
        return out_path
    return None


def _build_technique_ending_props_json(config: dict, duration_frames: int, duration_sec: float, logo_ok: bool) -> str:
    audio_ok = (REMOTION_DIR / "public" / "ending_audio.wav").exists()
    audio_duration = _wav_duration_seconds(REMOTION_DIR / "public" / "ending_audio.wav")
    audio_target_sec = max(0.1, float(duration_sec) - 0.06)
    audio_playback_rate = max(0.5, min(4.0, audio_duration / audio_target_sec)) if audio_duration else 1.0
    props: dict[str, Any] = {
        "title": _resolve_ending_text(config, "technique", "title", "芋灵辉 · 田间地头农技参谋"),
        "subtitle": _resolve_ending_text(config, "technique", "subtitle", "—— 科学种植管护 · 农事少走弯路 ——"),
        "guide": _resolve_ending_text(config, "technique", "guide", "✦ 关注学实操 · 稳产多增收 ✦"),
        "tagText": config.get("ending_technique_tag_text") or "农技实操 · 科学管护",
        "hookText": _resolve_ending_hook_text(config, "technique", "👇 评论区回复【农技】· 领全套病虫害防治手册"),
        "themeMain": config.get("ending_technique_theme_main") or "#092e1b",
        "themeMainDark": "#04170d",
        "themeAccent": config.get("ending_technique_theme_accent") or "#84cc16",
        "themeHighlight": config.get("ending_technique_theme_highlight") or "#10b981",
        "titleColor": _resolve_ending_color(config, "technique", "title", "#ffffff"),
        "subtitleColor": _resolve_ending_color(config, "technique", "subtitle", "#dcfce7"),
        "guideColor": _resolve_ending_color(config, "technique", "guide", "#a3e635"),
        "titleSize": _resolve_ending_size(config, "technique", "title", 54),
        "subtitleSize": _resolve_ending_size(config, "technique", "subtitle", 34),
        "guideSize": _resolve_ending_size(config, "technique", "guide", 46),
        "titleBold": _resolve_ending_bold(config, "technique", "title", True),
        "subtitleBold": _resolve_ending_bold(config, "technique", "subtitle", False),
        "guideBold": _resolve_ending_bold(config, "technique", "guide", True),
        "logoEnabled": bool(logo_ok),
        "logoPath": "policy_logo.png" if (REMOTION_DIR / "public" / "policy_logo.png").exists() else ("logo.png" if logo_ok else ""),
        "audioEnabled": audio_ok,
        "audioPath": "ending_audio.wav" if audio_ok else "",
        "audioVolume": 1.0,
        "audioPlaybackRate": audio_playback_rate,
        "durationFrames": int(duration_frames),
        "showSafeGuide": bool(config.get("ending_technique_show_safe_guide", False)),
    }
    return json.dumps(props, ensure_ascii=False)


def get_or_render_ending_technique(config: dict, duration_sec: float = 3.0, width: int = 1080, height: int = 1920, fps: int = 30, timeout: int = 180, force: bool = False, **kwargs) -> Path | None:
    if not is_ready():
        return None
    h = _compute_hash(config, _ENDING_TECHNIQUE_HASH_KEYS, duration_sec, width, height,
                      extra_mtime_files=("src/EndingTechnique.tsx", "src/Root.tsx", "remotion.config.ts", "public/ending_audio.wav"))
    out_path = CACHE_DIR / f"ending_technique_{h}.mp4"
    if not force and out_path.exists() and out_path.stat().st_size > 5000:
        log.info(f"[remotion_cache] EndingTechnique 命中 → {out_path.name}")
        return out_path
    logo_ok = _copy_policy_logo_to_public(config) or _copy_logo_to_public(config)
    duration_frames = max(1, int(round(duration_sec * REMOTION_FPS)))
    props_json = _build_technique_ending_props_json(config, duration_frames, duration_sec, logo_ok)
    if _render_composition("EndingTechnique", out_path, props_json, duration_frames, width, height, timeout):
        return out_path
    return None


# ========================================
# 市场行情体系 (Market)
# ========================================

def _build_market_cover_props_json(config: dict, bg_ok: bool, logo_ok: bool) -> str:
    raw_main = _pick_valid_title(config, "market_main_title", "全国农产品产销动态·一手供求行情")

    kp = config.get("market_key_point") or config.get("cover_subtitle")
    if not kp or str(kp).strip() in {"出租", "默认标题", "视频混剪", "主标题", "标题", "封面标题"}:
        kp = "紧盯一手产销·防止盲目跟风"

    props: dict[str, Any] = {
        "categoryTag": config.get("market_category_tag") or "📊 产地行情 · 供求预警",
        "mainTitle": raw_main,
        "keyPoint": str(kp).strip(),
        "sourceText": config.get("market_source_text") or "来源：全国重点批发市场价格监测网",
        "issueNo": config.get("market_issue_no") or "产地农贸行情监测专刊",
        "themeMain": config.get("market_theme_main") or "#0b0f19",
        "themeAccent": config.get("market_theme_accent") or "#f59e0b",
        "themeHighlight": config.get("market_theme_highlight") or "#ef4444",
        "bgPath": "policy_bg.jpg" if bg_ok else None,
        "bgEnabled": bool(bg_ok),
        "logoPath": "policy_logo.png" if logo_ok else None,
        "logoEnabled": bool(logo_ok),
        "showSafeGuide": bool(config.get("show_safe_guide", False)),
    }
    return json.dumps(props, ensure_ascii=False)


def get_or_render_cover_market(config: dict, duration_sec: float = 4.0, width: int = 1080, height: int = 1920, fps: int = 30, timeout: int = 180, force: bool = False, **kwargs) -> Path | None:
    if not is_ready():
        return None
    h = _compute_hash(config, _COVER_MARKET_HASH_KEYS, duration_sec, width, height,
                      extra_mtime_files=("src/CoverMarket.tsx", "src/titleWrap.ts", "src/Root.tsx", "remotion.config.ts"))
    out_path = CACHE_DIR / f"cover_market_{h}.mp4"
    if not force and out_path.exists() and out_path.stat().st_size > 5000:
        log.info(f"[remotion_cache] CoverMarket 命中 → {out_path.name}")
        return out_path
    bg_ok = _copy_policy_bg_to_public(config)
    logo_ok = _copy_policy_logo_to_public(config)
    duration_frames = max(1, int(round(duration_sec * fps)))
    props_json = _build_market_cover_props_json(config, bg_ok, logo_ok)
    if _render_composition("CoverMarket", out_path, props_json, duration_frames, width, height, timeout):
        return out_path
    return None


def _build_market_ending_props_json(config: dict, duration_frames: int, duration_sec: float, logo_ok: bool) -> str:
    audio_ok = (REMOTION_DIR / "public" / "ending_audio.wav").exists()
    audio_duration = _wav_duration_seconds(REMOTION_DIR / "public" / "ending_audio.wav")
    audio_target_sec = max(0.1, float(duration_sec) - 0.06)
    audio_playback_rate = max(0.5, min(4.0, audio_duration / audio_target_sec)) if audio_duration else 1.0
    props: dict[str, Any] = {
        "title": _resolve_ending_text(config, "market", "title", "芋灵辉 · 产销直联情报中枢"),
        "subtitle": _resolve_ending_text(config, "market", "subtitle", "—— 紧盯产地走势 · 掌握一手货源 ——"),
        "guide": _resolve_ending_text(config, "market", "guide", "✦ 每日行情播报 · 买卖不踩空 ✦"),
        "tagText": config.get("ending_market_tag_text") or "产销行情 · 供求情报",
        "hookText": _resolve_ending_hook_text(config, "market", "👇 评论区回复【行情】· 进入产地采购直供对接群"),
        "themeMain": config.get("ending_market_theme_main") or "#0b0f19",
        "themeMainDark": "#05070d",
        "themeAccent": config.get("ending_market_theme_accent") or "#f59e0b",
        "themeHighlight": config.get("ending_market_theme_highlight") or "#ef4444",
        "titleColor": _resolve_ending_color(config, "market", "title", "#ffffff"),
        "subtitleColor": _resolve_ending_color(config, "market", "subtitle", "#fef3c7"),
        "guideColor": _resolve_ending_color(config, "market", "guide", "#fbbf24"),
        "titleSize": _resolve_ending_size(config, "market", "title", 54),
        "subtitleSize": _resolve_ending_size(config, "market", "subtitle", 34),
        "guideSize": _resolve_ending_size(config, "market", "guide", 46),
        "titleBold": _resolve_ending_bold(config, "market", "title", True),
        "subtitleBold": _resolve_ending_bold(config, "market", "subtitle", False),
        "guideBold": _resolve_ending_bold(config, "market", "guide", True),
        "logoEnabled": bool(logo_ok),
        "logoPath": "policy_logo.png" if (REMOTION_DIR / "public" / "policy_logo.png").exists() else ("logo.png" if logo_ok else ""),
        "audioEnabled": audio_ok,
        "audioPath": "ending_audio.wav" if audio_ok else "",
        "audioVolume": 1.0,
        "audioPlaybackRate": audio_playback_rate,
        "durationFrames": int(duration_frames),
        "showSafeGuide": bool(config.get("ending_market_show_safe_guide", False)),
    }
    return json.dumps(props, ensure_ascii=False)


def get_or_render_ending_market(config: dict, duration_sec: float = 3.0, width: int = 1080, height: int = 1920, fps: int = 30, timeout: int = 180, force: bool = False, **kwargs) -> Path | None:
    if not is_ready():
        return None
    h = _compute_hash(config, _ENDING_MARKET_HASH_KEYS, duration_sec, width, height,
                      extra_mtime_files=("src/EndingMarket.tsx", "src/Root.tsx", "remotion.config.ts", "public/ending_audio.wav"))
    out_path = CACHE_DIR / f"ending_market_{h}.mp4"
    if not force and out_path.exists() and out_path.stat().st_size > 5000:
        log.info(f"[remotion_cache] EndingMarket 命中 → {out_path.name}")
        return out_path
    logo_ok = _copy_policy_logo_to_public(config) or _copy_logo_to_public(config)
    duration_frames = max(1, int(round(duration_sec * REMOTION_FPS)))
    props_json = _build_market_ending_props_json(config, duration_frames, duration_sec, logo_ok)
    if _render_composition("EndingMarket", out_path, props_json, duration_frames, width, height, timeout):
        return out_path
    return None


# ========================================
# 避坑实录体系 (Experience)
# ========================================

def _build_experience_cover_props_json(config: dict, bg_ok: bool, logo_ok: bool) -> str:
    raw_main = _pick_valid_title(config, "experience_main_title", "农业创业投资避坑指南·算清核心底账")

    kp = config.get("experience_key_point") or config.get("cover_subtitle")
    if not kp or str(kp).strip() in {"出租", "默认标题", "视频混剪", "主标题", "标题", "封面标题"}:
        kp = "账目算透核清·切忌盲目投资"

    props: dict[str, Any] = {
        "categoryTag": config.get("experience_category_tag") or "⚠️ 农业投资 · 血泪避坑",
        "mainTitle": raw_main,
        "keyPoint": str(kp).strip(),
        "sourceText": config.get("experience_source_text") or "来源：芋灵辉农业投资避坑实战库",
        "issueNo": config.get("experience_issue_no") or "农业投资排雷实战专刊",
        "themeMain": config.get("experience_theme_main") or "#181214",
        "themeAccent": config.get("experience_theme_accent") or "#facc15",
        "themeHighlight": config.get("experience_theme_highlight") or "#e11d48",
        "bgPath": "policy_bg.jpg" if bg_ok else None,
        "bgEnabled": bool(bg_ok),
        "logoPath": "policy_logo.png" if logo_ok else None,
        "logoEnabled": bool(logo_ok),
        "showSafeGuide": bool(config.get("show_safe_guide", False)),
    }
    return json.dumps(props, ensure_ascii=False)


def get_or_render_cover_experience(config: dict, duration_sec: float = 4.0, width: int = 1080, height: int = 1920, fps: int = 30, timeout: int = 180, force: bool = False, **kwargs) -> Path | None:
    if not is_ready():
        return None
    h = _compute_hash(config, _COVER_EXPERIENCE_HASH_KEYS, duration_sec, width, height,
                      extra_mtime_files=("src/CoverExperience.tsx", "src/titleWrap.ts", "src/Root.tsx", "remotion.config.ts"))
    out_path = CACHE_DIR / f"cover_experience_{h}.mp4"
    if not force and out_path.exists() and out_path.stat().st_size > 5000:
        log.info(f"[remotion_cache] CoverExperience 命中 → {out_path.name}")
        return out_path
    bg_ok = _copy_policy_bg_to_public(config)
    logo_ok = _copy_policy_logo_to_public(config)
    duration_frames = max(1, int(round(duration_sec * fps)))
    props_json = _build_experience_cover_props_json(config, bg_ok, logo_ok)
    if _render_composition("CoverExperience", out_path, props_json, duration_frames, width, height, timeout):
        return out_path
    return None


def _build_experience_ending_props_json(config: dict, duration_frames: int, duration_sec: float, logo_ok: bool) -> str:
    audio_ok = (REMOTION_DIR / "public" / "ending_audio.wav").exists()
    audio_duration = _wav_duration_seconds(REMOTION_DIR / "public" / "ending_audio.wav")
    audio_target_sec = max(0.1, float(duration_sec) - 0.06)
    audio_playback_rate = max(0.5, min(4.0, audio_duration / audio_target_sec)) if audio_duration else 1.0
    props: dict[str, Any] = {
        "title": _resolve_ending_text(config, "experience", "title", "芋灵辉 · 农业创业避坑指南"),
        "subtitle": _resolve_ending_text(config, "experience", "subtitle", "—— 算透真实成本 · 守住血汗老本 ——"),
        "guide": _resolve_ending_text(config, "experience", "guide", "✦ 听行家大实话 · 创业不交学费 ✦"),
        "tagText": config.get("ending_experience_tag_text") or "投资底账 · 避坑指南",
        "hookText": _resolve_ending_hook_text(config, "experience", "👇 评论区回复【账本】· 领农业真实投资测算模型"),
        "themeMain": config.get("ending_experience_theme_main") or "#181214",
        "themeMainDark": "#0d0708",
        "themeAccent": config.get("ending_experience_theme_accent") or "#facc15",
        "themeHighlight": config.get("ending_experience_theme_highlight") or "#e11d48",
        "titleColor": _resolve_ending_color(config, "experience", "title", "#ffffff"),
        "subtitleColor": _resolve_ending_color(config, "experience", "subtitle", "#ffe4e6"),
        "guideColor": _resolve_ending_color(config, "experience", "guide", "#fef08a"),
        "titleSize": _resolve_ending_size(config, "experience", "title", 54),
        "subtitleSize": _resolve_ending_size(config, "experience", "subtitle", 34),
        "guideSize": _resolve_ending_size(config, "experience", "guide", 46),
        "titleBold": _resolve_ending_bold(config, "experience", "title", True),
        "subtitleBold": _resolve_ending_bold(config, "experience", "subtitle", False),
        "guideBold": _resolve_ending_bold(config, "experience", "guide", True),
        "logoEnabled": bool(logo_ok),
        "logoPath": "policy_logo.png" if (REMOTION_DIR / "public" / "policy_logo.png").exists() else ("logo.png" if logo_ok else ""),
        "audioEnabled": audio_ok,
        "audioPath": "ending_audio.wav" if audio_ok else "",
        "audioVolume": 1.0,
        "audioPlaybackRate": audio_playback_rate,
        "durationFrames": int(duration_frames),
        "showSafeGuide": bool(config.get("ending_experience_show_safe_guide", False)),
    }
    return json.dumps(props, ensure_ascii=False)


def get_or_render_ending_experience(config: dict, duration_sec: float = 3.0, width: int = 1080, height: int = 1920, fps: int = 30, timeout: int = 180, force: bool = False, **kwargs) -> Path | None:
    if not is_ready():
        return None
    h = _compute_hash(config, _ENDING_EXPERIENCE_HASH_KEYS, duration_sec, width, height,
                      extra_mtime_files=("src/EndingExperience.tsx", "src/Root.tsx", "remotion.config.ts", "public/ending_audio.wav"))
    out_path = CACHE_DIR / f"ending_experience_{h}.mp4"
    if not force and out_path.exists() and out_path.stat().st_size > 5000:
        log.info(f"[remotion_cache] EndingExperience 命中 → {out_path.name}")
        return out_path
    logo_ok = _copy_policy_logo_to_public(config) or _copy_logo_to_public(config)
    duration_frames = max(1, int(round(duration_sec * REMOTION_FPS)))
    props_json = _build_experience_ending_props_json(config, duration_frames, duration_sec, logo_ok)
    if _render_composition("EndingExperience", out_path, props_json, duration_frames, width, height, timeout):
        return out_path
    return None


# ========================================
# 路径 C · 找地需求封面 (Demand)
# ========================================

_DEMAND_COVER_FIELDS = ("tag", "method", "area", "usage", "region", "condition", "cta", "footer")


def _build_demand_cover_props_json(config: dict, bg_ok: bool) -> str:
    d = config.get("demand_cover") if isinstance(config.get("demand_cover"), dict) else {}
    props: dict[str, Any] = {k: str(d.get(k) or "").strip() for k in _DEMAND_COVER_FIELDS}
    props["tag"] = props["tag"] or "找地 · 客户需求"
    props["method"] = props["method"] or "求租"
    props["footer"] = props["footer"] or "芋灵辉 · 找地对接"
    props["bgPath"] = "policy_bg.jpg" if bg_ok else None
    props["bgEnabled"] = bool(bg_ok)
    return json.dumps(props, ensure_ascii=False)


def get_or_render_cover_demand(config: dict, duration_sec: float = 4.0, width: int = 1080, height: int = 1920, fps: int = 30, timeout: int = 180, force: bool = False, **kwargs) -> Path | None:
    if not is_ready():
        return None
    bg_ok = _copy_policy_bg_to_public(config)
    props_json = _build_demand_cover_props_json(config, bg_ok)
    h = _compute_hash({"_props": props_json, "policy_bg_path": config.get("policy_bg_path"),
                       "policy_bg_enabled": config.get("policy_bg_enabled")},
                      ("_props", "policy_bg_path", "policy_bg_enabled"), duration_sec, width, height,
                      extra_mtime_files=("src/CoverDemand.tsx", "src/Root.tsx", "remotion.config.ts"))
    out_path = CACHE_DIR / f"cover_demand_{h}.mp4"
    if not force and out_path.exists() and out_path.stat().st_size > 5000:
        log.info(f"[remotion_cache] CoverDemand 命中 → {out_path.name}")
        return out_path
    duration_frames = max(1, int(round(duration_sec * fps)))
    if _render_composition("CoverDemand", out_path, props_json, duration_frames, width, height, timeout):
        return out_path
    return None


# ========================================
# 统一多主题分发调度函数
# ========================================

def get_or_render_cover_by_type(cover_type: str, config: dict, duration_sec: float = 4.0, **kwargs) -> Path | None:
    t = str(cover_type or "").strip().lower()
    if t == "none":
        return None
    # 路径 C 需求视频：带 demand_cover 字段时走专属找地封面，其余主题不受影响
    if isinstance(config.get("demand_cover"), dict) and config.get("demand_cover"):
        return get_or_render_cover_demand(config, duration_sec=duration_sec, **kwargs)
    try:
        from api_video import infer_dynamic_cover_config
        config = infer_dynamic_cover_config(
            cover_type=t,
            title=config.get("title") or config.get("cover_title") or "",
            copywriting=config.get("copywriting") or config.get("row_copywriting") or "",
            topic=config.get("topic") or config.get("row_topic") or "",
            cover_number=config.get("cover_number") or config.get("cover_number_text") or "",
            base_config=config,
            total_video_sec=float(config.get("total_video_sec") or duration_sec),
        )
    except Exception as _ex:
        pass

    if t == "policy":
        return get_or_render_cover_policy(config, duration_sec=duration_sec, **kwargs)
    elif t == "technique":
        return get_or_render_cover_technique(config, duration_sec=duration_sec, **kwargs)
    elif t == "market":
        return get_or_render_cover_market(config, duration_sec=duration_sec, **kwargs)
    elif t == "experience":
        return get_or_render_cover_experience(config, duration_sec=duration_sec, **kwargs)
    else:  # poster (默认)
        return get_or_render_cover(config, duration_sec=duration_sec, **kwargs)


_DEMAND_ENDING_TEXT = {
    "douyin": {
        "guide": "✦ 有地就留言 · 帮您对接 ✦",
        "hook_text": "👇 评论区回复【有地】+ 地区和面积",
    },
    "channels": {
        "guide": "✦ 转给有地的朋友 · 私信对接 ✦",
        "hook_text": "👇 有地请私信 · 留下地区和面积",
    },
}


def build_demand_ending_config(config: dict) -> dict:
    """路径 C 找地需求片尾：沿用 EndingExperience 版式，文字全部换成找地对接，不再出现"账本/避坑"。"""
    d = config.get("demand_cover") if isinstance(config.get("demand_cover"), dict) else {}
    platform = _detect_platform(config)
    need = "".join(str(d.get(k) or "").strip() for k in ("method", "area", "usage"))
    texts = {
        "title": "芋灵辉 · 找地对接",
        "subtitle": f"—— {need} ——" if need else "—— 有地的业主 · 直接对接 ——",
        "tag_text": "客户需求 · 找地对接",
        **_DEMAND_ENDING_TEXT.get(platform, _DEMAND_ENDING_TEXT["douyin"]),
    }
    out = dict(config)
    for k, v in texts.items():
        out[f"ending_experience_{k}"] = v
        out[f"ending_experience_{k}_{platform}"] = v
    return out


def get_or_render_ending_by_type(ending_type: str, config: dict, duration_sec: float = 3.0, **kwargs) -> Path | None:
    t = str(ending_type or "").strip().lower()
    # 路径 C 需求视频：带 demand_cover 字段时走找地对接片尾
    if isinstance(config.get("demand_cover"), dict) and config.get("demand_cover") and t not in ("none", "static"):
        return get_or_render_ending_experience(build_demand_ending_config(config), duration_sec=duration_sec, **kwargs)
    if t == "policy":
        return get_or_render_ending_policy(config, duration_sec=duration_sec, **kwargs)
    elif t == "technique":
        return get_or_render_ending_technique(config, duration_sec=duration_sec, **kwargs)
    elif t == "market":
        return get_or_render_ending_market(config, duration_sec=duration_sec, **kwargs)
    elif t == "experience":
        return get_or_render_ending_experience(config, duration_sec=duration_sec, **kwargs)
    elif t == "none":
        return None
    else:  # remotion / poster (默认)
        return get_or_render_ending(config, duration_sec=duration_sec, **kwargs)


# ========================================
# 缓存失效
# ========================================

def invalidate_cache(kind: str = "all") -> int:
    """一键失效。kind: 'all' | 'ending' | 'cover' | 'policy' | 'ending_policy'"""
    n = 0
    patterns = []
    if kind in ("all", "ending"):
        patterns.append("ending_*.mp4")
    if kind in ("all", "cover"):
        patterns.append("cover_*.mp4")
    if kind in ("all", "cover", "policy"):
        patterns.append("policy_*.mp4")
    if kind in ("all", "ending", "ending_policy"):
        patterns.append("ending_policy_*.mp4")
    if kind in ("all", "cover", "technique"):
        patterns.append("cover_technique_*.mp4")
    if kind in ("all", "ending", "technique"):
        patterns.append("ending_technique_*.mp4")
    if kind in ("all", "cover", "market"):
        patterns.append("cover_market_*.mp4")
    if kind in ("all", "ending", "market"):
        patterns.append("ending_market_*.mp4")
    if kind in ("all", "cover", "experience"):
        patterns.append("cover_experience_*.mp4")
    if kind in ("all", "cover", "demand"):
        patterns.append("cover_demand_*.mp4")
    if kind in ("all", "ending", "experience"):
        patterns.append("ending_experience_*.mp4")
    for pat in patterns:
        for f in CACHE_DIR.glob(pat):
            try:
                f.unlink()
                n += 1
            except Exception:
                pass
    if n:
        log.info(f"[remotion_cache] 已清空 {n} 个缓存 (kind={kind})")
    return n
