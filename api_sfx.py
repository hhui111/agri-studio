#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Random sound effects (SFX) library for YLH short video mixes.
Similar design to api_transitions.py.

Provides:
- pick_random_sfx(count) -> list of short .wav paths (procedural or from disk)
- Support for sfx directory: ~/LivePortrait/materials/sfx/
- Procedural whoosh / impact / click generators using ffmpeg (no external samples required)
"""

import os
import random
import subprocess
import time
from pathlib import Path
from typing import List, Optional

SFX_DIR = Path.home() / "LivePortrait" / "materials" / "sfx"
SFX_CACHE_DIR = Path.home() / ".openclaw" / "sfx_cache"
SFX_CACHE_DIR.mkdir(parents=True, exist_ok=True)

# Types of SFX we can generate or pick
SFX_TYPES = [
    "whoosh_fast",      # 快速划过（转场主力）
    "whoosh_soft",      # 柔和划过
    "impact_soft",      # 轻击（强调重点）
    "click_sharp",      # 清脆点击
    "swoosh_up",        # 上扬扫
    "swoosh_down",      # 下沉扫
    "page_turn",        # 翻页感
    "camera_shutter",   # 快门
]

# Emotion categories (same as BGM for consistency)
EMOTION_CATEGORIES = ["upbeat", "calm", "energetic", "relaxing", "dramatic", "neutral"]

# Preferred SFX types per emotion (bias selection for mood matching)
SFX_EMOTION_MAP = {
    "upbeat": ["whoosh_fast", "click_sharp", "swoosh_up", "impact_soft"],
    "energetic": ["whoosh_fast", "click_sharp", "swoosh_up", "camera_shutter"],
    "calm": ["whoosh_soft", "swoosh_down", "page_turn", "whoosh_soft"],
    "relaxing": ["whoosh_soft", "page_turn", "swoosh_down"],
    "dramatic": ["impact_soft", "camera_shutter", "whoosh_fast", "swoosh_up"],
    "neutral": SFX_TYPES,  # full pool
}

PROCEDURAL_DURATION = 0.55  # seconds for most transition SFX


def _ensure_sfx_dir():
    SFX_DIR.mkdir(parents=True, exist_ok=True)


def list_disk_sfx() -> List[Path]:
    """Return any user-provided .wav/.mp3 in the sfx directory."""
    _ensure_sfx_dir()
    files = []
    for ext in ("*.wav", "*.mp3", "*.aif", "*.aiff"):
        files.extend(SFX_DIR.glob(ext))
    return sorted(files)


def _generate_procedural_sfx(sfx_type: str, out_path: Path, duration: float = PROCEDURAL_DURATION, emotion: str = "neutral") -> bool:
    """Generate short, usable SFX using only widely-supported ffmpeg filters (robust).
    emotion can bias speed/brightness of the sound.
    """
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        dur = f"{duration:.2f}"
        # Emotion bias for generation
        e = (emotion or "neutral").lower()
        speed = 1.0
        vol_boost = 0.0
        if e in ("upbeat", "energetic"):
            speed = 1.2
            vol_boost = 0.05
        elif e in ("calm", "relaxing"):
            speed = 0.85
            vol_boost = -0.05
        elif e == "dramatic":
            speed = 1.1
            vol_boost = 0.08

        if sfx_type in ("whoosh_fast", "whoosh_soft", "swoosh_up", "swoosh_down", "page_turn"):
            base = "anoisesrc=d={d}:color=pink:amplitude=0.55".format(d=dur)
            if "page" in sfx_type:
                base = "anoisesrc=d=0.48:color=brown:amplitude=0.65"

            vol = f"{0.32 + vol_boost:.2f}" if "soft" in sfx_type or "page" in sfx_type else f"{0.38 + vol_boost:.2f}"
            lp = "lowpass=f=1600" if "soft" in sfx_type else "lowpass=f=2200"

            cmd = [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", base,
                "-filter_complex",
                f"[0:a]{lp},highpass=f=180,volume={vol},afade=t=in:st=0:d=0.06,afade=t=out:st=0.28:d=0.22[sfx]",
                "-map", "[sfx]",
                "-ac", "1", "-ar", "44100", "-t", dur, str(out_path)
            ]

        elif sfx_type in ("impact_soft", "click_sharp", "camera_shutter"):
            freq = 920 if "click" in sfx_type or "shutter" in sfx_type else 260
            short_d = "0.13" if "click" in sfx_type else "0.22"
            cmd = [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={short_d}",
                "-filter_complex",
                f"[0:a]volume={0.75 + vol_boost:.2f},highpass=f=140,lowpass=f=2800,afade=t=out:st=0.015:d=0.09[sfx]",
                "-map", "[sfx]",
                "-ac", "1", "-ar", "44100", "-t", short_d, str(out_path)
            ]

        else:
            cmd = [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", f"anoisesrc=d={dur}:color=pink:amplitude=0.5",
                "-filter_complex",
                f"[0:a]lowpass=f=1500,highpass=f=160,volume={0.30 + vol_boost:.2f},afade=t=out:st=0.08:d=0.30[sfx]",
                "-map", "[sfx]",
                "-ac", "1", "-ar", "44100", "-t", dur, str(out_path)
            ]

        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return out_path.exists() and out_path.stat().st_size > 1200
    except Exception as e:
        print(f"[SFX] Failed to generate {sfx_type}: {e}")
        return False


def get_or_generate_sfx(sfx_type: str, emotion: str = "neutral") -> Optional[str]:
    """Return path to a usable short SFX wav (generate if missing). emotion biases generation."""
    _ensure_sfx_dir()
    safe_name = sfx_type.replace("/", "_")
    cached = SFX_CACHE_DIR / f"{safe_name}.wav"

    if cached.exists() and cached.stat().st_size > 2000:
        return str(cached)

    # Try user provided first
    disk = list_disk_sfx()
    if disk:
        # Pick one that loosely matches type if possible (by name)
        for f in disk:
            if any(k in f.name.lower() for k in sfx_type.split("_")):
                return str(f)

    # Generate procedural
    if _generate_procedural_sfx(sfx_type, cached, emotion=emotion or "neutral"):
        return str(cached)

    return None


def pick_random_sfx(count: int = 6) -> List[str]:
    """
    Return a list of distinct random SFX file paths.
    Mix of procedural + any user files.
    """
    pool = []
    # User files first (they take priority if present)
    user_files = [str(p) for p in list_disk_sfx()]
    pool.extend(user_files)

    # Always ensure we have procedural variety
    needed = max(count, 4) - len(pool)
    for _ in range(max(needed, 0)):
        t = random.choice(SFX_TYPES)
        p = get_or_generate_sfx(t, emotion="neutral")
        if p:
            pool.append(p)

    # Shuffle and dedup while keeping order preference
    random.shuffle(pool)
    seen = set()
    result = []
    for p in pool:
        if p not in seen:
            seen.add(p)
            result.append(p)
        if len(result) >= count:
            break

    # Guarantee at least some whooshes for transitions
    while len(result) < count:
        extra = get_or_generate_sfx("whoosh_fast", emotion="neutral")
        if extra and extra not in result:
            result.append(extra)
        else:
            break

    return result[:count]


def pick_sfx_for_transitions(num_transitions: int, probability: float = 0.65, volume: float = 0.18) -> List[Optional[str]]:
    """Return a list of SFX paths, one per transition (or None for some).
    probability: 触发概率 (0~1)
    """
    if num_transitions <= 0:
        return []
    sfxs = pick_random_sfx(max(num_transitions, 3))
    random.shuffle(sfxs)
    out = []
    for i in range(num_transitions):
        if random.random() < probability and i < len(sfxs):
            out.append(sfxs[i])
        else:
            out.append(None)
    return out


def get_sfx_config_from_env():
    """从环境变量读取 SFX 配置，便于调优"""
    import os
    return {
        "enabled": os.getenv("DAILY_SFX_ENABLED", "1").lower() not in ("0", "false", "no"),
        "probability": float(os.getenv("DAILY_SFX_PROBABILITY", "0.65")),
        "volume": float(os.getenv("DAILY_SFX_VOLUME", "0.18")),
    }


def _analyze_emotion_for_sfx(content_text: str = "") -> str:
    """Use LLM (if available) to classify emotion for SFX selection.
    Falls back to simple keyword heuristic then 'neutral'.
    """
    text = (content_text or "").lower()
    if not text.strip():
        return "neutral"

    # Quick keyword heuristic (no LLM needed)
    if any(k in text for k in ["紧张", "风险", "危机", "必须", "马上", "大战", "激烈", "危险"]):
        return "dramatic"
    if any(k in text for k in ["平静", "悠闲", "温馨", "慢生活", "放松", "舒缓", "乡村"]):
        return "calm"
    if any(k in text for k in ["活力", "快节奏", "激情", "爆发", "热烈", "行动", "卖点"]):
        return "energetic"
    if any(k in text for k in ["欢快", "积极", "喜悦", "成功", "收获", "高兴"]):
        return "upbeat"
    if any(k in text for k in ["放松", "疗愈", "治愈", "自然", "慢"]):
        return "relaxing"

    prompt = f"""你是短视频音效情绪分类专家。
请根据下面的短视频文案，分析它最适合哪种情绪氛围的音效。
可选情绪：upbeat(欢快积极)、calm(平静舒缓)、energetic(活力动感)、relaxing(放松舒缓)、dramatic(紧张戏剧)、neutral(中性自然)。

文案内容：
{content_text}

请只回复一个词：upbeat / calm / energetic / relaxing / dramatic / neutral
不要回复其他内容。"""

    try:
        import api_llm
        emotion = api_llm.call_llm_sync(prompt).strip().lower()
        if emotion in EMOTION_CATEGORIES:
            return emotion
    except Exception:
        pass
    return "neutral"


def pick_sfx_by_emotion(emotion: str = None, content_text: str = "", count: int = 4) -> List[str]:
    """Emotion-aware SFX picker.
    - If emotion not provided but content_text is, analyze it (LLM).
    - Prefers SFX types mapped to the emotion.
    - Falls back to random pool.
    """
    if not emotion and content_text:
        emotion = _analyze_emotion_for_sfx(content_text)
    emotion = emotion or "neutral"
    if emotion not in SFX_EMOTION_MAP:
        emotion = "neutral"

    preferred = SFX_EMOTION_MAP.get(emotion, SFX_TYPES)

    pool = []
    # User files (support emotion prefix like upbeat_xxx.wav or calm_xxx)
    user_files = list_disk_sfx()
    for f in user_files:
        name = f.name.lower()
        if emotion in name or any(p in name for p in preferred):
            pool.append(str(f))
    # Fill with preferred procedural types first
    for t in preferred:
        p = get_or_generate_sfx(t, emotion=emotion)
        if p:
            pool.append(p)
    # Supplement with each finite built-in type at most once.  The old
    # ``while len(pool) < count * 2`` loop could never finish when callers
    # requested more unique effects than the eight available SFX types.
    # That left the 8899 worker spinning in cached.exists()/stat() at 100% CPU.
    for t in SFX_TYPES:
        if len(pool) >= count:
            break
        p = get_or_generate_sfx(t, emotion=emotion)
        if p and p not in pool:
            pool.append(p)

    random.shuffle(pool)
    seen = set()
    result = []
    for p in pool:
        if p not in seen:
            seen.add(p)
            result.append(p)
        if len(result) >= count:
            break
    return result[:count]


def pick_sfx_for_transitions(num_transitions: int, probability: float = 0.65, volume: float = 0.18,
                             emotion: str = None, content_text: str = "") -> List[Optional[str]]:
    """Emotion-aware version of pick for transitions.
    Uses content_text to derive emotion if not given.
    """
    if num_transitions <= 0:
        return []
    sfxs = pick_sfx_by_emotion(emotion=emotion, content_text=content_text, count=max(num_transitions, 3))
    random.shuffle(sfxs)
    out = []
    for i in range(num_transitions):
        if random.random() < probability and i < len(sfxs):
            out.append(sfxs[i])
        else:
            out.append(None)
    return out


# Convenience: clear old generated cache if desired
def clear_procedural_cache():
    for f in SFX_CACHE_DIR.glob("*.wav"):
        try:
            f.unlink()
        except Exception:
            pass


if __name__ == "__main__":
    print("SFX module self-test")
    s = pick_random_sfx(4)
    print("Picked:", s)
    print("Emotion example (upbeat):", pick_sfx_by_emotion("upbeat", count=3))
    print("For 5 transitions with calm:", pick_sfx_for_transitions(5, emotion="calm"))
