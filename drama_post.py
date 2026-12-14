"""短剧后期的三件事：片段内校色、色彩空间与放大、切点抽查。

做法来自 Eian 的 AI 视频全流程：
- 生成的片段越往后越暗、越冷时，按它自己的开头把颜色拉回来。只动亮度和彩度，不动色相。
- 交付标 BT.709；放大用 lanczos 加轻微锐化，不整段插帧。
- 合成后每个切点前后各取 3 帧，查黑帧、闪帧和明暗跳变。

本模块只读写传进来的路径，不碰台账。过程图放 ~/.agri_studio/cache/short-drama/。
"""
from __future__ import annotations

import re
import subprocess
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Any, Dict, List, Optional

FFMPEG = "/opt/homebrew/bin/ffmpeg"
FFPROBE = "/opt/homebrew/bin/ffprobe"
CACHE_ROOT = Path.home() / ".agri_studio" / "cache" / "short-drama" / "post_checks"

BT709_TAGS = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]

# 校色上限：片段内漂移超过这个量才修，修的幅度也有上限，避免把有意的明暗变化抹平
LUMA_DRIFT_MIN = 4.0       # 0-255
LUMA_FIX_MAX = 0.08        # eq brightness
SAT_DRIFT_MIN = 0.06       # 相对比例
SAT_FIX_RANGE = (0.85, 1.25)


def duration(path: Path) -> float:
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def _signal_series(path: Path) -> List[Dict[str, float]]:
    """逐帧取 YAVG / SATAVG（先缩小再算，够用且快）。"""
    cmd = [FFMPEG, "-hide_banner", "-nostats", "-i", str(path), "-an",
           "-vf", "scale=160:-2,signalstats,metadata=print:file=-", "-f", "null", "-"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    out: List[Dict[str, float]] = []
    cur: Dict[str, float] = {}
    for line in r.stdout.splitlines():
        m = re.search(r"pts_time:([\d.]+)", line)
        if m:
            if cur:
                out.append(cur)
            cur = {"t": float(m.group(1))}
            continue
        m = re.search(r"lavfi\.signalstats\.(YAVG|SATAVG)=([\d.]+)", line)
        if m and cur is not None:
            cur[m.group(1)] = float(m.group(2))
    if cur:
        out.append(cur)
    return [x for x in out if "YAVG" in x and "SATAVG" in x]


def measure_clip(path: Path, window: float = 1.0) -> Dict[str, Any]:
    """开头 1 秒和结尾 1 秒的平均亮度、彩度。"""
    series = _signal_series(path)
    dur = duration(path)
    if not series:
        return {"ok": False, "duration": dur}
    end_t = series[-1]["t"]
    head = [x for x in series if x["t"] <= window] or series[:1]
    tail = [x for x in series if x["t"] >= end_t - window] or series[-1:]

    def avg(rows, k):
        return sum(r[k] for r in rows) / len(rows)

    return {"ok": True, "duration": dur,
            "head_y": round(avg(head, "YAVG"), 2), "tail_y": round(avg(tail, "YAVG"), 2),
            "head_sat": round(avg(head, "SATAVG"), 2), "tail_sat": round(avg(tail, "SATAVG"), 2)}


def drift_fix_filter(m: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """片段内漂移的 eq 修正：从 0 秒不改，线性过渡到结尾把亮度 / 彩度拉回开头的水平。
    返回 {"filter": "...", "note": "..."}；漂移很小返回 None。"""
    if not m.get("ok") or m.get("duration", 0) <= 0.5:
        return None
    dy = m["head_y"] - m["tail_y"]
    sat_ratio = (m["head_sat"] / m["tail_sat"]) if m["tail_sat"] > 1 else 1.0
    fix_y = abs(dy) >= LUMA_DRIFT_MIN
    fix_s = abs(sat_ratio - 1) >= SAT_DRIFT_MIN
    if not (fix_y or fix_s):
        return None
    b1 = max(-LUMA_FIX_MAX, min(LUMA_FIX_MAX, dy / 255.0)) if fix_y else 0.0
    s1 = max(SAT_FIX_RANGE[0], min(SAT_FIX_RANGE[1], sat_ratio)) if fix_s else 1.0
    d = round(m["duration"], 3)
    flt = f"eq=eval=frame:brightness='{b1:.4f}*t/{d}':saturation='1+({s1:.4f}-1)*t/{d}'"
    note = []
    if fix_y:
        note.append(f"亮度 {m['head_y']:.0f}→{m['tail_y']:.0f}")
    if fix_s:
        note.append(f"彩度 {m['head_sat']:.0f}→{m['tail_sat']:.0f}")
    return {"filter": flt, "note": "、".join(note), "brightness_end": round(b1, 4), "saturation_end": round(s1, 4)}


def standardize_vf(width: int, height: int, fps: int, pre_filter: Optional[str] = None) -> str:
    """片段标准化：可选校色 → lanczos 缩放到目标画幅（不足补边）→ 转 BT.709 → 固定帧率。"""
    chain = []
    if pre_filter:
        chain.append(pre_filter)
    chain.append(f"scale={width}:{height}:force_original_aspect_ratio=decrease:flags=lanczos"
                 f":out_color_matrix=bt709:out_range=tv")
    chain.append(f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2")
    chain.append(f"fps={fps}")
    chain.append("format=yuv420p")
    chain.append("setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709")
    return ",".join(chain)


def upscale_1080(src: Path, dst: Path) -> bool:
    """720p 母带用 lanczos 放大到 1080×1920，加轻微锐化，不插帧。"""
    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
           "-vf", "scale=1080:1920:flags=lanczos:out_color_matrix=bt709:out_range=tv,"
                  "unsharp=5:5:0.4:5:5:0.0,format=yuv420p,"
                  "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709",
           "-c:v", "libx264", "-preset", "medium", "-crf", "18", *BT709_TAGS,
           "-c:a", "copy", "-movflags", "+faststart", str(dst)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode == 0 and dst.exists()


def tag_bt709(src: Path, dst: Path) -> bool:
    """只改色彩元数据标记，不重编码。"""
    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
           "-c", "copy", *BT709_TAGS, "-movflags", "+faststart", str(dst)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode == 0 and dst.exists()


def cut_check(assembled: Path, clip_durations: List[float], label: str, fps: int = 24) -> Dict[str, Any]:
    """在拼好的片子上，每个切点前后各取 3 帧，拼一张抽查图，并标出黑帧、闪帧和明暗跳变。"""
    from PIL import Image, ImageDraw, ImageStat

    out_dir = CACHE_ROOT / f"{label}_{datetime.now():%Y%m%d_%H%M%S}"
    out_dir.mkdir(parents=True, exist_ok=True)
    cuts = []
    acc = 0.0
    for d in clip_durations[:-1]:
        acc += d
        cuts.append(acc)
    total_frames = int(round(sum(clip_durations) * fps))
    results = []
    sheets = []
    for i, t in enumerate(cuts, 1):
        n = int(round(t * fps))
        a, b = max(0, n - 3), min(total_frames - 1, n + 2)
        tmp = out_dir / f"cut{i:02d}"
        tmp.mkdir(exist_ok=True)
        cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(assembled),
               "-vf", f"select='between(n\\,{a}\\,{b})',scale=240:-2", "-vsync", "0",
               str(tmp / "f_%02d.png")]
        subprocess.run(cmd, capture_output=True, text=True)
        frames = sorted(tmp.glob("f_*.png"))
        if not frames:
            results.append({"cut": i, "time": round(t, 2), "issues": ["没取到帧"]})
            continue
        means = []
        ims = []
        for f in frames:
            im = Image.open(f).convert("RGB")
            ims.append(im)
            means.append(ImageStat.Stat(im.convert("L")).mean[0])
        issues = []
        for k, mv in enumerate(means):
            if mv < 16:
                issues.append(f"第 {a + k} 帧接近黑帧（亮度 {mv:.0f}）")
        # 切点内侧的相邻帧不该有大跳；切点本身允许换画面，但明暗差太大要提醒
        cut_idx = n - a
        for k in range(1, len(means)):
            jump = abs(means[k] - means[k - 1])
            if k == cut_idx:
                if jump > 45:
                    issues.append(f"切点两侧明暗差 {jump:.0f}，可能显得跳")
            elif jump > 30:
                issues.append(f"第 {a + k - 1}→{a + k} 帧亮度突变 {jump:.0f}，可能闪帧或跳帧")
        w, h = ims[0].size
        sheet = Image.new("RGB", (w * len(ims) + 4 * (len(ims) - 1), h + 22), (255, 255, 255))
        dr = ImageDraw.Draw(sheet)
        for k, im in enumerate(ims):
            x = k * (w + 4)
            sheet.paste(im, (x, 22))
            dr.text((x + 4, 4), f"#{a + k}{' | cut' if k == cut_idx else ''}", fill=(200, 0, 0) if k == cut_idx else (0, 0, 0))
        sp = out_dir / f"切点{i:02d}_{t:.2f}s.jpg"
        sheet.save(sp, quality=85)
        sheets.append(str(sp))
        results.append({"cut": i, "time": round(t, 2), "frames": f"{a}-{b}",
                        "luma": [round(x, 1) for x in means], "issues": issues, "sheet": str(sp)})
    flagged = [r for r in results if r.get("issues")]
    return {"dir": str(out_dir), "cuts": results, "flagged": len(flagged), "sheets": sheets}


def project_luma_jumps(measures: List[Dict[str, Any]], threshold: float = 25.0) -> List[str]:
    """相邻两镜的结尾和开头亮度差太大时提示（不自动改：同一场该接近，换场可以不同）。"""
    notes = []
    for i in range(1, len(measures)):
        p, c = measures[i - 1], measures[i]
        if p.get("ok") and c.get("ok"):
            diff = abs(p["tail_y"] - c["head_y"])
            if diff > threshold:
                notes.append(f"第 {i} 镜结尾→第 {i + 1} 镜开头亮度差 {diff:.0f}")
    return notes


def median_or(values: List[float], default: float) -> float:
    return median(values) if values else default


def make_pushin_last_frame(
    first_frame: Path,
    dst: Path,
    zoom_ratio: float = 0.80,
    anchor_x: float = 0.50,
    anchor_y: float = 0.42,
) -> Dict[str, Any]:
    """【Eian 首尾帧铁律】：推近镜头的尾帧直接从首帧按焦点裁切并用 Lanczos 放大回原尺寸，
    100% 保证首尾帧机位角度、背景透视、光影与人物五官零漂移（避免让生图模型重画尾帧导致变成换机位）。
    """
    from PIL import Image

    if not first_frame.exists():
        return {"ok": False, "error": f"首帧文件不存在: {first_frame}"}
    r = max(0.55, min(0.92, float(zoom_ratio or 0.80)))
    ax = max(0.20, min(0.80, float(anchor_x or 0.50)))
    ay = max(0.20, min(0.80, float(anchor_y or 0.42)))
    with Image.open(first_frame) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        cw, ch = int(round(w * r)), int(round(h * r))
        cx, cy = int(round(w * ax)), int(round(h * ay))
        x0 = max(0, min(w - cw, cx - cw // 2))
        y0 = max(0, min(h - ch, cy - ch // 2))
        cropped = rgb.crop((x0, y0, x0 + cw, y0 + ch))
        upscaled = cropped.resize((w, h), Image.Resampling.LANCZOS)
        dst.parent.mkdir(parents=True, exist_ok=True)
        upscaled.save(dst, quality=95)
    return {
        "ok": True,
        "path": str(dst),
        "crop_box": [x0, y0, x0 + cw, y0 + ch],
        "zoom_ratio": r,
        "size": [w, h],
        "note": f"已从首帧按 {int(r*100)}% 画幅裁切并 Lanczos 放大生成同机位推近尾帧 ({w}×{h})",
    }


def frame_diff_overlay(first_frame: Path, last_frame: Path, dst: Path) -> Dict[str, Any]:
    """【Eian 首尾帧铁律】：把首帧与尾帧叠在一起做 50/50 半透明重影 + 差异热力图对比，
    用于直观检查背景和静物有没有偏、道具大小有没有变。
    """
    from PIL import Image, ImageChops, ImageDraw, ImageStat

    if not first_frame.exists() or not last_frame.exists():
        return {"ok": False, "error": "需要同时存在首帧与尾帧才能做叠图对比"}
    with Image.open(first_frame) as im1, Image.open(last_frame) as im2:
        a = im1.convert("RGB")
        b = im2.convert("RGB").resize(a.size, Image.Resampling.LANCZOS)
        w, h = a.size
        tw = 270
        th = max(160, int(round(h * tw / max(w, 1))))
        a_s = a.resize((tw, th), Image.Resampling.LANCZOS)
        b_s = b.resize((tw, th), Image.Resampling.LANCZOS)
        blend = Image.blend(a_s, b_s, 0.5)
        diff = ImageChops.difference(a_s, b_s)
        mean_diff = sum(ImageStat.Stat(diff).mean) / 3.0
        # 放大差异便于肉眼看清漂移区域
        diff_vis = diff.point(lambda p: min(255, int(p * 3.0)))

        # 四角背景稳定度测算（检查背景静物是否乱跑）
        bw_c, bh_c = max(20, tw // 5), max(20, th // 6)
        corner_boxes = [
            (0, 0, bw_c, bh_c),
            (tw - bw_c, 0, tw, bh_c),
            (0, th - bh_c, bw_c, th),
            (tw - bw_c, th - bh_c, tw, th),
        ]
        corner_diffs = []
        for box in corner_boxes:
            cd = ImageChops.difference(a_s.crop(box), b_s.crop(box))
            corner_diffs.append(sum(ImageStat.Stat(cd).mean) / 3.0)
        bg_drift = round(sum(corner_diffs) / len(corner_diffs), 2)

        canvas = Image.new("RGB", (tw * 4 + 12, th + 28), (18, 22, 31))
        dr = ImageDraw.Draw(canvas)
        panels = [
            (a_s, "首帧 (First)"),
            (b_s, "尾帧 (Last)"),
            (blend, "50/50 叠影对比"),
            (diff_vis, f"像素差异×3 (背景漂移 {bg_drift})"),
        ]
        for idx, (pim, label) in enumerate(panels):
            x = idx * (tw + 4)
            canvas.paste(pim, (x, 26))
            dr.text((x + 6, 6), label, fill=(226, 232, 240))
        dst.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(dst, quality=88)

    drift_warn = bg_drift > 28.0
    return {
        "ok": True,
        "path": str(dst),
        "mean_diff": round(mean_diff, 2),
        "bg_drift": bg_drift,
        "drift_warning": drift_warn,
        "note": (
            f"⚠️ 首尾帧背景四角漂移较大 ({bg_drift})，请核查是否换了机位或背景静物跑偏"
            if drift_warn
            else f"✅ 首尾帧叠影对齐良好（背景漂移 {bg_drift}，全画幅均差 {mean_diff:.1f}）"
        ),
    }


def extract_patch_frame(video_path: Path, timestamp_sec: float, dst_png: Path) -> Dict[str, Any]:
    """【Miller 穿帮处理第 2 招 · 截帧补拍】：在穿帮发生前一刻（timestamp_sec）无损截取高清静帧，
    保存为新的补拍首帧 PNG，供导演在首帧模式下只重拍后半段。
    """
    if not video_path.exists():
        return {"ok": False, "error": f"源视频不存在: {video_path}"}
    dur = duration(video_path)
    t = max(0.0, min(float(timestamp_sec or 0.0), max(0.0, dur - 0.05)))
    dst_png.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{t:.3f}", "-i", str(video_path),
        "-frames:v", "1", "-q:v", "2",
        str(dst_png),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not dst_png.exists():
        return {"ok": False, "error": f"截帧失败: {r.stderr.strip()}"}
    return {
        "ok": True,
        "path": str(dst_png),
        "timestamp_sec": round(t, 3),
        "video_duration": round(dur, 3),
        "remaining_sec": round(max(1.0, dur - t), 2),
        "note": f"已截取 {t:.2f}s 处无穿帮高清帧，建议用「首帧模式」补拍剩余 {max(1.0, dur - t):.1f}s 镜头后拼接",
    }


def overlay_reaction_cutaway(
    main_clip: Path,
    reaction_clip: Path,
    dst: Path,
    insert_start: float = 1.8,
    insert_dur: float = 1.4,
) -> bool:
    """【Miller J/L-Cut 反应镜头覆叠】：说话人的原生台词音轨全程不断，
    在 [insert_start, insert_start + insert_dur] 区间把画面切到听者的无声反应镜头上，消除长对白呆板感。
    """
    if not main_clip.exists() or not reaction_clip.exists():
        return False
    main_dur = duration(main_clip)
    if main_dur <= 1.2:
        return False
    st = max(0.4, min(float(insert_start), max(0.4, main_dur - 0.8)))
    ed = min(main_dur - 0.1, st + max(0.6, float(insert_dur)))
    if ed <= st:
        return False
    vf_complex = (
        f"[1:v]scale=720:1280:force_original_aspect_ratio=decrease:flags=lanczos,"
        f"pad=720:1280:(ow-iw)/2:(oh-ih)/2,fps=24,format=yuv420p,"
        f"setpts=PTS-STARTPTS+{st:.3f}/TB[rv];"
        f"[0:v][rv]overlay=0:0:enable='between(t,{st:.3f},{ed:.3f})'[vout]"
    )
    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(main_clip),
        "-i", str(reaction_clip),
        "-filter_complex", vf_complex,
        "-map", "[vout]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "fast", "-crf", "22", *BT709_TAGS,
        "-c:a", "copy",
        str(dst),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode == 0 and dst.exists()

