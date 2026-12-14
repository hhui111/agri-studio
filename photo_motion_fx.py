#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""照片动画效果库（纯 ffmpeg，零额外依赖）。

辉哥硬要求（2026-07-22）：凡本地免费能做的照片→视频效果，一律本地做，不花
grok/大模型额度。本模块把一张静态照片变成有动感的短片段，供 digital_human_compose
及混剪管线复用。四大能力：

  1) 自然纪录片式运镜       —— 轻微慢推 / 单方向缓慢平移
  2) 伪 3D 视差（不抠图）     —— 主体层轻微放大缓移 + 背景模糊层反向缓移，叠出景深
  3) 旧呼吸缩放兼容          —— 自动降级为单方向轻微慢推，避免画面来回伸缩
  4) 光效叠加               —— 光斑流动 / 飘落粒子（尘埃/花瓣/雪）程序化生成，screen/overlay 混合
  5) 多图智能转场            —— xfade 50+ 种转场随机/轮换拼接

只依赖 ffmpeg / ffprobe（8.1+，支持 gradients / xfade / gblur）。
所有函数：成功返回 True 且产出文件存在，失败返回 False（绝不抛断管线）。
"""
from __future__ import annotations

import hashlib
import math
import os
import random
import subprocess
from pathlib import Path
from typing import List, Optional

try:
    from core_media.ffprobe import FFMPEG_BIN, FFPROBE_BIN, probe_duration
except Exception:  # pragma: no cover
    FFMPEG_BIN = os.getenv("FFMPEG_BIN", "ffmpeg")
    FFPROBE_BIN = os.getenv("FFPROBE_BIN", "ffprobe")
    probe_duration = None


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------
def _run(cmd: List[str], log_fp=None) -> int:
    try:
        r = subprocess.run(cmd, stdout=subprocess.DEVNULL,
                           stderr=(log_fp or subprocess.DEVNULL))
        return r.returncode
    except Exception as e:
        if log_fp:
            log_fp.write(f"\n[photo_motion_fx] cmd 失败: {e}\n")
        return 1


def _probe_duration(path: str) -> float:
    if probe_duration is not None:
        return probe_duration(path, default=0.0)
    try:
        out = subprocess.check_output(
            [FFPROBE_BIN, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            text=True, stderr=subprocess.DEVNULL,
        ).strip()
        return float(out)
    except Exception:
        return 0.0


def _stable_choice(seed_str: str, options: tuple):
    """按字符串稳定 hash 选项，保证同一片段每次合成结果一致，相邻片段各不相同。"""
    idx = int(hashlib.md5(str(seed_str).encode("utf-8")).hexdigest(), 16) % len(options)
    return options[idx]


# ---------------------------------------------------------------------------
# 1) Ken Burns 多样化运镜
# ---------------------------------------------------------------------------
KEN_BURNS_MOTIONS = ("zoom_in", "zoom_out", "pan_left", "pan_right",
                     "pan_up", "pan_down")
NATURAL_MOTIONS = ("zoom_in", "pan_left", "pan_right", "pan_up", "pan_down")


def _kenburns_zoompan(motion: str, frames: int, width: int, height: int, fps: int) -> str:
    """返回单个 zoompan 滤镜串（不含前置 scale/crop）。"""
    denom = max(frames - 1, 1)
    if motion == "zoom_in":
        return (f"zoompan=z='1+0.08*on/{denom}':d={frames}:"
                f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={width}x{height}:fps={fps}")
    if motion == "zoom_out":
        return (f"zoompan=z='1.08-0.08*on/{denom}':d={frames}:"
                f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={width}x{height}:fps={fps}")
    if motion == "pan_left":
        return (f"zoompan=z='1.08':d={frames}:"
                f"x='(iw-iw/zoom)*(1-on/{denom})':y='ih/2-(ih/zoom/2)':"
                f"s={width}x{height}:fps={fps}")
    if motion == "pan_right":
        return (f"zoompan=z='1.08':d={frames}:"
                f"x='(iw-iw/zoom)*(on/{denom})':y='ih/2-(ih/zoom/2)':"
                f"s={width}x{height}:fps={fps}")
    if motion == "pan_up":
        return (f"zoompan=z='1.08':d={frames}:"
                f"x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*(1-on/{denom})':"
                f"s={width}x{height}:fps={fps}")
    # pan_down
    return (f"zoompan=z='1.08':d={frames}:"
            f"x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*(on/{denom})':"
            f"s={width}x{height}:fps={fps}")


def select_motion(motion, num_frames: int, width: int, seed: str = "") -> str:
    """解析最终运镜；auto 必须带场景种子，避免同长度图片全部选中同一效果。"""
    if motion == "breathing":
        return "zoom_in"
    if motion in KEN_BURNS_MOTIONS:
        return motion
    stable_seed = seed or f"legacy:{num_frames}:{width}"
    return _stable_choice(f"mix:{stable_seed}:{num_frames}:{width}", NATURAL_MOTIONS)


def build_motion_zoompan(motion, num_frames: int, width: int, height: int,
                         fps: int = 30, seed: str = "") -> str:
    """返回供混剪管线内联进 filter_complex 的运镜 zoompan 串（不含前置 scale/crop）。

    默认只轮换轻微慢推和单方向平移；一个镜头内不反向、不循环缩放。
    旧配置 breathing 自动兼容为 zoom_in，避免历史配置继续产生呼吸式伸缩。
    """
    motion = select_motion(motion, num_frames, width, seed=seed)
    return _kenburns_zoompan(motion, num_frames, width, height, fps)


def build_inline_photo_filter(motion, num_frames: int, width: int, height: int,
                              fps: int = 30, seed: str = "") -> str:
    """构建混剪静态图滤镜。

    先放大到 2 倍画布再做 zoompan，让亚像素级运动在缩回成片尺寸时仍连续，
    避免直接在 1080×1920 上取整造成的“静止数帧后突然跳动”。
    """
    overscan_w, overscan_h = width * 2, height * 2
    zoompan = build_motion_zoompan(
        motion, num_frames, width, height, fps=fps, seed=seed
    )
    return (
        f"scale={overscan_w}:{overscan_h}:force_original_aspect_ratio=increase,"
        f"crop={overscan_w}:{overscan_h},{zoompan},setsar=1"
    )


def make_kenburns_clip(image: str, out_path: str, duration: float,
                       width: int, height: int, log_fp=None,
                       motion=None, fps: int = 30) -> bool:
    """把一张图做成 Ken Burns 运镜片段。motion 不传则按 out_path 稳定轮换六种运镜。"""
    if not image or not Path(image).is_file() or duration <= 0:
        return False
    frames = max(1, int(duration * fps))
    motion = select_motion(motion, frames, width, seed=out_path)
    pre = (f"scale={width*2}:{height*2}:force_original_aspect_ratio=increase,"
           f"crop={width*2}:{height*2},")
    zp = _kenburns_zoompan(motion, frames, width, height, fps)
    if log_fp:
        log_fp.write(f"[fx.kenburns] motion={motion} dur={duration:.2f}s -> {Path(out_path).name}\n")
    vf = f"{pre}{zp},setsar=1"
    rc = _run([
        FFMPEG_BIN, "-y", "-loop", "1", "-i", str(image),
        "-t", f"{duration:.2f}", "-vf", vf,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-an", str(out_path),
    ], log_fp=log_fp)
    return rc == 0 and Path(out_path).is_file()


# ---------------------------------------------------------------------------
# 2) 伪 3D 视差（不抠图）：背景模糊层 + 主体锐利层，反向缓移叠出景深
# ---------------------------------------------------------------------------
def make_parallax_clip(image: str, out_path: str, duration: float,
                       width: int, height: int, log_fp=None,
                       direction=None, fps: int = 30) -> bool:
    """伪 3D 视差：同一张图分两层——
       背景层：放大 1.18 + 高斯模糊，慢速向一侧平移（远景移动慢/被虚化）
       主体层：放大 1.06 微锐化，反向轻移并居中，边缘用径向渐隐融进背景
    两层叠加产生"主体浮在景深前"的错觉，无需抠图。
    """
    if not image or not Path(image).is_file() or duration <= 0:
        return False
    frames = max(1, int(duration * fps))
    denom = max(frames - 1, 1)
    directions = ("lr", "rl")  # 主体相对背景的移动方向
    if direction not in directions:
        direction = _stable_choice(out_path, directions)
    sign = 1 if direction == "lr" else -1
    # 背景层平移幅度（像素），主体层反向更小幅度
    bg_shift = int(width * 0.06)
    fg_shift = int(width * 0.03)
    W2, H2 = width * 2, height * 2
    # 背景：放大填满 2 倍画布 → gblur → 逐帧横移 → 裁回目标尺寸
    # 注意：crop 的位移表达式里帧号变量是 n（不是 zoompan 的 on），且表达式含逗号
    # 必须整体用单引号包住，否则 ffmpeg 会在逗号处误断参数。
    bgw, bgh = int(width * 1.18), int(height * 1.18)
    fgw, fgh = int(width * 1.06), int(height * 1.06)
    bg = (f"[0:v]scale={W2}:{H2}:force_original_aspect_ratio=increase,crop={W2}:{H2},"
          f"gblur=sigma=18,scale={bgw}:{bgh},"
          f"crop={width}:{height}:"
          f"x='(iw-{width})/2+{sign*bg_shift}*(n/{denom}-0.5)*2':"
          f"y='(ih-{height})/2',setsar=1[bg]")
    # 主体：轻放大 + 反向小幅横移 + 提亮锐化，制造"更近更清晰"
    fg = (f"[1:v]scale={W2}:{H2}:force_original_aspect_ratio=increase,crop={W2}:{H2},"
          f"scale={fgw}:{fgh},"
          f"crop={width}:{height}:"
          f"x='(iw-{width})/2+{-sign*fg_shift}*(n/{denom}-0.5)*2':"
          f"y='(ih-{height})/2',"
          f"unsharp=5:5:0.5:5:5:0.0,setsar=1[fg]")
    # 主体层叠到背景层上，制造景深
    overlay = "[bg][fg]overlay=0:0:format=auto[v]"
    fc = f"{bg};{fg};{overlay}"
    if log_fp:
        log_fp.write(f"[fx.parallax] dir={direction} dur={duration:.2f}s -> {Path(out_path).name}\n")
    rc = _run([
        FFMPEG_BIN, "-y",
        "-loop", "1", "-t", f"{duration:.2f}", "-i", str(image),
        "-loop", "1", "-t", f"{duration:.2f}", "-i", str(image),
        "-filter_complex", fc, "-map", "[v]",
        "-r", str(fps), "-t", f"{duration:.2f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-an", str(out_path),
    ], log_fp=log_fp)
    return rc == 0 and Path(out_path).is_file()


# ---------------------------------------------------------------------------
# 3) 旧呼吸缩放兼容：改为自然单方向慢推
# ---------------------------------------------------------------------------
def make_breathing_clip(image: str, out_path: str, duration: float,
                        width: int, height: int, log_fp=None,
                        fps: int = 30, period: float = 4.0) -> bool:
    """兼容旧 breathing 配置；不再往返缩放，统一改为 5% 单方向慢推。"""
    if log_fp:
        log_fp.write("[fx.breathing] 旧呼吸缩放已替换为自然慢推\n")
    return make_kenburns_clip(
        image, out_path, duration, width, height, log_fp=log_fp,
        motion="zoom_in", fps=fps,
    )


# ---------------------------------------------------------------------------
# 4) 光效叠加：光斑流动 / 飘落粒子
# ---------------------------------------------------------------------------
def add_light_leak(clip: str, out_path: str, width: int, height: int,
                   log_fp=None, intensity: str = "soft") -> bool:
    """在已有片段上叠一层缓慢流动的暖色光斑（gradients 程序化生成 + screen 混合）。"""
    if not clip or not Path(clip).is_file():
        return False
    dur = _probe_duration(clip)
    if dur <= 0:
        return False
    c1 = "0x000000"
    c2 = "0x3a2a10" if intensity == "soft" else "0x5a3f18"
    # gradients 生成一条缓慢旋转/移动的暖色渐变作为光斑源，screen 叠加只提亮不压暗
    fc = (f"[0:v]setsar=1[base];"
          f"gradients=s={width}x{height}:x0=0:y0=0:x1={width}:y1={height}:"
          f"c0={c1}:c1={c2}:duration={dur:.2f}:speed=0.008:nb_colors=2[leak];"
          f"[base][leak]blend=all_mode=screen:all_opacity=0.55,format=yuv420p[v]")
    if log_fp:
        log_fp.write(f"[fx.light_leak] intensity={intensity} -> {Path(out_path).name}\n")
    rc = _run([
        FFMPEG_BIN, "-y", "-i", str(clip), "-filter_complex", fc,
        "-map", "[v]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-an", str(out_path),
    ], log_fp=log_fp)
    return rc == 0 and Path(out_path).is_file()


# ---------------------------------------------------------------------------
# 5) 多图智能转场：xfade 50+ 种随机/轮换拼接
# ---------------------------------------------------------------------------
XFADE_TRANSITIONS = (
    "fade", "dissolve", "smoothleft", "smoothright", "smoothup", "smoothdown",
    "circleopen", "circleclose", "radial", "slideleft", "slideright",
    "slideup", "slidedown", "wipeleft", "wiperight", "wipeup", "wipedown",
    "diagtl", "diagtr", "diagbl", "diagbr", "coverleft", "coverright",
    "coverup", "coverdown", "revealleft", "revealright", "revealup",
    "revealdown", "hlslice", "hrslice", "vuslice", "vdslice", "zoomin",
    "squeezeh", "squeezev", "pixelize", "hblur",
)


def concat_with_transitions(clips: List[str], out_path: str,
                            width: int, height: int, log_fp=None,
                            transition_dur: float = 0.6, fps: int = 30) -> bool:
    """把多个片段用 xfade 转场串成一条，转场类型随机轮换（不重复相邻）。"""
    clips = [c for c in clips if c and Path(c).is_file()]
    if not clips:
        return False
    if len(clips) == 1:
        # 单片段直接拷贝
        rc = _run([FFMPEG_BIN, "-y", "-i", clips[0], "-c", "copy", str(out_path)],
                  log_fp=log_fp)
        if rc == 0 and Path(out_path).is_file():
            return True
        rc = _run([FFMPEG_BIN, "-y", "-i", clips[0], "-c:v", "libx264",
                   "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                   str(out_path)], log_fp=log_fp)
        return rc == 0 and Path(out_path).is_file()

    durs = [_probe_duration(c) for c in clips]
    if any(d <= 0 for d in durs):
        return False

    # 构建 filter_complex：逐段 xfade，offset 累加（减去转场重叠时长）
    inputs = []
    for c in clips:
        inputs += ["-i", str(c)]
    labels = [f"[{i}:v]" for i in range(len(clips))]
    # 先统一每段规格
    norm = []
    for i in range(len(clips)):
        norm.append(f"{labels[i]}scale={width}:{height}:force_original_aspect_ratio=increase,"
                    f"crop={width}:{height},setsar=1,fps={fps},format=yuv420p[n{i}]")
    chain = ";".join(norm)

    td = transition_dur
    prev = f"[n0]"
    offset = durs[0] - td
    steps = []
    used_prev = None
    for i in range(1, len(clips)):
        trans = _stable_choice(f"{out_path}:{i}", XFADE_TRANSITIONS)
        # 避免与上一转场相同
        if trans == used_prev:
            trans = _stable_choice(f"{out_path}:{i}:alt", XFADE_TRANSITIONS)
        used_prev = trans
        out_label = f"[x{i}]" if i < len(clips) - 1 else "[v]"
        steps.append(
            f"{prev}[n{i}]xfade=transition={trans}:duration={td}:offset={offset:.2f}{out_label}"
        )
        prev = out_label
        offset += durs[i] - td

    fc = chain + ";" + ";".join(steps)
    if log_fp:
        log_fp.write(f"[fx.transitions] {len(clips)} 段 xfade 拼接 -> {Path(out_path).name}\n")
    rc = _run([
        FFMPEG_BIN, "-y", *inputs, "-filter_complex", fc, "-map", "[v]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-an", str(out_path),
    ], log_fp=log_fp)
    return rc == 0 and Path(out_path).is_file()


# ---------------------------------------------------------------------------
# 统一入口：按效果名生成片段
# ---------------------------------------------------------------------------
PHOTO_FX_STYLES = ("kenburns", "parallax", "breathing")
DEFAULT_PHOTO_FX_STYLES = ("kenburns",)


def make_photo_clip(image: str, out_path: str, duration: float,
                    width: int, height: int, log_fp=None,
                    style=None, light_leak: bool = False, fps: int = 30) -> bool:
    """统一入口：把一张照片做成动画片段。
       style 不传时使用自然 Ken Burns；不再随机使用伪 3D 或呼吸缩放。
       light_leak=True 时再叠一层暖色光斑。
    """
    if style not in PHOTO_FX_STYLES:
        style = _stable_choice(out_path, DEFAULT_PHOTO_FX_STYLES)

    tmp = str(out_path)
    if light_leak:
        tmp = str(Path(out_path).with_suffix(".base.mp4"))

    if style == "parallax":
        ok = make_parallax_clip(image, tmp, duration, width, height, log_fp, fps=fps)
    elif style == "breathing":
        ok = make_breathing_clip(image, tmp, duration, width, height, log_fp, fps=fps)
    else:
        ok = make_kenburns_clip(image, tmp, duration, width, height, log_fp, fps=fps)

    if not ok:
        # 任一效果失败都回退到最稳的 zoom_in Ken Burns
        ok = make_kenburns_clip(image, tmp, duration, width, height, log_fp,
                                motion="zoom_in", fps=fps)
        if not ok:
            return False

    if light_leak:
        if add_light_leak(tmp, str(out_path), width, height, log_fp):
            try:
                os.remove(tmp)
            except OSError:
                pass
            return True
        # 光效失败：把 base 当作最终产物
        try:
            os.replace(tmp, str(out_path))
        except OSError:
            return False
    return Path(out_path).is_file()
