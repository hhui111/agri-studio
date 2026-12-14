#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数字人口播 + 图片穿插合成模块（智能视频流第三线路 grok_digital_human）。

设计目标（辉哥 2026-07-20）：
  1) Grok 生成"人物半身像说话"视频素材（口播主体画面）
  2) Grok 生成"农业介绍图"（穿插切入画面）
  3) TTS 口播音频盖在整条视频上（音频权威，画面服从音频时长）
  4) 合成：数字人主画面为底，按时间轴定时切入全屏介绍图，图片用轻微 Ken Burns 运镜

素材源可插拔：本模块只消费"数字人视频片段列表 + 介绍图列表 + 口播音频"，
不关心数字人视频是 Grok 生成还是本地 LivePortrait 生成。未来换对口型数字人
只需改上游生成器，合成逻辑不动。

依赖：ffmpeg / ffprobe（api_video 已解析路径）。
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    from core_media.ffprobe import FFMPEG_BIN, FFPROBE_BIN, probe_duration
except Exception:  # pragma: no cover
    FFMPEG_BIN = os.getenv("FFMPEG_BIN", "ffmpeg")
    FFPROBE_BIN = os.getenv("FFPROBE_BIN", "ffprobe")
    probe_duration = None

try:
    import api_video  # do_tts and other compose helpers
except Exception:  # pragma: no cover
    api_video = None


def _probe_duration(path: str) -> float:
    """返回媒体时长（秒），失败返回 0。"""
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


def _run(cmd: List[str], log_fp=None) -> int:
    """跑 ffmpeg 命令，返回 returncode；stderr 写日志。"""
    try:
        r = subprocess.run(cmd, stdout=subprocess.DEVNULL,
                           stderr=(log_fp or subprocess.DEVNULL))
        return r.returncode
    except Exception as e:
        if log_fp:
            log_fp.write(f"\n[digital_human_compose] cmd 失败: {e}\n")
        return 1


def _concat_talking_segments(segments: List[str], out_path: str,
                             width: int, height: int, log_fp=None) -> bool:
    """把多段数字人视频顺序拼接为一条底轨（统一分辨率/帧率/像素格式）。"""
    segments = [s for s in segments if s and Path(s).is_file()]
    if not segments:
        return False
    # 逐段标准化到统一规格，避免 concat 因参数不一致失败
    norm_dir = Path(out_path).parent / "_dh_norm"
    norm_dir.mkdir(parents=True, exist_ok=True)
    normalized = []
    for i, seg in enumerate(segments):
        n = norm_dir / f"seg_{i:02d}.mp4"
        vf = (f"scale={width}:{height}:force_original_aspect_ratio=increase,"
              f"crop={width}:{height},setsar=1,fps=30")
        rc = _run([
            FFMPEG_BIN, "-y", "-i", str(seg),
            "-vf", vf, "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "20", "-pix_fmt", "yuv420p",
            "-an",  # 数字人原声丢弃，最终用 TTS 音频
            str(n),
        ], log_fp=log_fp)
        if rc == 0 and n.is_file():
            normalized.append(n)
    if not normalized:
        return False
    concat_list = norm_dir / "concat.txt"
    concat_list.write_text(
        "\n".join(f"file '{p.as_posix()}'" for p in normalized), encoding="utf-8"
    )
    rc = _run([
        FFMPEG_BIN, "-y", "-f", "concat", "-safe", "0",
        "-i", str(concat_list), "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "20", "-pix_fmt", "yuv420p", str(out_path),
    ], log_fp=log_fp)
    return rc == 0 and Path(out_path).is_file()


def _make_kenburns_clip(image: str, out_path: str, duration: float,
                        width: int, height: int, log_fp=None,
                        motion=None) -> bool:
    """把一张介绍图做成带缓慢运镜（Ken Burns）的短视频片段。

    辉哥硬要求（2026-07-22）：凡本地免费能实现的相机运镜（推近/拉远/左移/右移/
    缩放）一律用本地做，不再花 grok 额度让大模型做纯相机运动；同时运镜必须多样化。
    实现已抽到 photo_motion_fx，本函数保留旧签名做兼容代理。
    """
    try:
        import photo_motion_fx as fx
        return fx.make_kenburns_clip(image, out_path, duration, width, height,
                                     log_fp=log_fp, motion=motion)
    except Exception as e:
        if log_fp:
            log_fp.write(f"[digital_human_compose] photo_motion_fx 不可用，回退失败: {e}\n")
        return False


def _make_insert_clip(image: str, out_path: str, duration: float,
                      width: int, height: int, log_fp=None,
                      style=None, light_leak: bool = False) -> bool:
    """穿插介绍图 → 自然纪录片式动画片段。
    默认采用轻微慢推/单方向平移，可选叠暖色光斑，全部本地完成。"""
    try:
        import photo_motion_fx as fx
        return fx.make_photo_clip(image, out_path, duration, width, height,
                                  log_fp=log_fp, style=style, light_leak=light_leak)
    except Exception as e:
        if log_fp:
            log_fp.write(f"[digital_human_compose] make_photo_clip 失败，回退 Ken Burns: {e}\n")
        return _make_kenburns_clip(image, out_path, duration, width, height, log_fp)


def _srt_timestamp(seconds: float) -> str:
    """秒 → SRT 时间戳 HH:MM:SS,mmm"""
    if seconds < 0:
        seconds = 0
    ms = int(round((seconds - int(seconds)) * 1000))
    s = int(seconds) % 60
    m = (int(seconds) // 60) % 60
    h = int(seconds) // 3600
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def transcribe_aligned_segments(audio_path: str, log_fp=None,
                                model_size: str = "base") -> list:
    """用本地 whisper 对口播音频做逐句时间戳，返回 [{start,end,text}, ...]。

    字幕文本来自语音识别，天然与口播音画对齐（不是按字数硬切）。失败返回 []。
    """
    try:
        import whisper  # openai-whisper
    except Exception as e:
        if log_fp:
            log_fp.write(f"[subtitle] whisper 不可用: {e}\n")
        return []
    try:
        model = whisper.load_model(model_size)
        result = model.transcribe(str(audio_path), language="zh", word_timestamps=False, fp16=False)
        segs = result.get("segments") or []
        out = []
        for seg in segs:
            text = (seg.get("text") or "").strip()
            if text:
                out.append({"start": float(seg["start"]), "end": float(seg["end"]), "text": text})
        return out
    except Exception as e:
        if log_fp:
            import traceback
            log_fp.write(f"[subtitle] 转写失败: {e}\n{traceback.format_exc()}\n")
        return []


def _resolve_cjk_font(size: int):
    """解析可用中文字体（PIL）。"""
    from PIL import ImageFont
    candidates = [
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/Library/Fonts/Arial Unicode.ttf",
        "/System/Library/Fonts/STHeiti Light.ttc",
    ]
    for fp in candidates:
        if os.path.isfile(fp):
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _wrap_cjk(text: str, font, max_width: int, draw) -> list:
    """按像素宽度对中文文本折行。"""
    lines, cur = [], ""
    for ch in text:
        test = cur + ch
        w = draw.textbbox((0, 0), test, font=font)[2]
        if w > max_width and cur:
            lines.append(cur)
            cur = ch
        else:
            cur = test
    if cur:
        lines.append(cur)
    return lines


def _render_caption_png(text: str, png_path: str, width: int, height: int,
                        font_size: int, log_fp=None) -> dict:
    """用 PIL 把一条字幕渲染成透明 PNG（白字黑描边，底部居中，自动折行）。

    返回 {ok, h}（h 为图片高度，供 overlay 定位）。无 libass 依赖。
    """
    try:
        from PIL import Image, ImageDraw
        font = _resolve_cjk_font(font_size)
        max_text_w = int(width * 0.88)
        tmp = Image.new("RGBA", (width, 10), (0, 0, 0, 0))
        d0 = ImageDraw.Draw(tmp)
        lines = _wrap_cjk(text, font, max_text_w, d0)
        line_h = int(font_size * 1.35)
        pad = int(font_size * 0.35)
        img_h = line_h * len(lines) + pad * 2
        img = Image.new("RGBA", (width, img_h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        stroke = max(2, int(font_size * 0.08))
        for i, ln in enumerate(lines):
            tw = d.textbbox((0, 0), ln, font=font)[2]
            x = (width - tw) // 2
            y = pad + i * line_h
            d.text((x, y), ln, font=font, fill=(255, 255, 255, 255),
                   stroke_width=stroke, stroke_fill=(0, 0, 0, 235))
        img.save(png_path)
        return {"ok": True, "h": img_h}
    except Exception as e:
        if log_fp:
            import traceback
            log_fp.write(f"[subtitle] PNG 渲染失败: {e}\n{traceback.format_exc()}\n")
        return {"ok": False, "h": 0}


def _burn_subtitles(video_in: str, segments: list, video_out: str,
                    width: int, height: int, work_dir: str, log_fp=None) -> bool:
    """把逐句字幕（PIL 渲染的 PNG）用 ffmpeg overlay + enable 时间窗烧进视频。

    不依赖 libass/libfreetype，只用 overlay 滤镜（本机 ffmpeg 支持）。
    """
    segments = [s for s in (segments or []) if s.get("text")]
    if not segments:
        return False
    font_size = max(30, int(height * 0.040))
    cap_dir = Path(work_dir) / "_captions"
    cap_dir.mkdir(parents=True, exist_ok=True)

    inputs = ["-i", str(video_in)]
    filters = []
    prev = "0:v"
    valid = 0
    for i, seg in enumerate(segments):
        png = cap_dir / f"cap_{i:03d}.png"
        r = _render_caption_png(seg["text"], str(png), width, height, font_size, log_fp)
        if not r["ok"]:
            continue
        inputs += ["-i", str(png)]
        img_idx = valid + 1  # 输入序号（0 是视频）
        y = int(height * 0.82) - r["h"]  # 底部约 18% 处
        out_lbl = f"v{valid}"
        filters.append(
            f"[{prev}][{img_idx}:v]overlay=(W-w)/2:{y}:"
            f"enable='between(t,{seg['start']:.2f},{seg['end']:.2f})'[{out_lbl}]"
        )
        prev = out_lbl
        valid += 1
    if valid == 0:
        return False

    filter_complex = ";".join(filters)
    cmd = [FFMPEG_BIN, "-y"] + inputs + [
        "-filter_complex", filter_complex,
        "-map", f"[{prev}]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-c:a", "copy", str(video_out),
    ]
    rc = _run(cmd, log_fp=log_fp)
    return rc == 0 and Path(video_out).is_file()


def apply_lipsync_to_segment(video_path: str, audio_path: str, out_path: str,
                             log_fp=None) -> bool:
    """调用本地 Wav2Lip 把口播音频对口型贴到数字人脸上。

    失败返回 False（上游应回退到不对口型的原片，不阻断整条流程）。
    """
    wav2lip_dir = os.path.expanduser("~/Wav2Lip")
    lipsync_mod = os.path.join(wav2lip_dir, "wav2lip_lipsync.py")
    if not os.path.isfile(lipsync_mod):
        if log_fp:
            log_fp.write(f"[lipsync] 未找到 Wav2Lip: {lipsync_mod}\n")
        return False
    try:
        import sys as _sys
        if wav2lip_dir not in _sys.path:
            _sys.path.insert(0, wav2lip_dir)
        import wav2lip_lipsync as _w2l
        _w2l.apply_lipsync(str(video_path), str(audio_path), str(out_path))
        return Path(out_path).is_file() and Path(out_path).stat().st_size > 10_000
    except Exception as e:
        if log_fp:
            import traceback
            log_fp.write(f"[lipsync] Wav2Lip 失败: {e}\n{traceback.format_exc()}\n")
        return False


def add_aligned_subtitles_from_video(video_path: str, out_path: str,
                                     whisper_model: str = "base",
                                     log_path: Optional[str] = None) -> Dict[str, Any]:
    """从视频自带音轨提取口播 → whisper 逐句时间戳 → 烧对齐字幕到成片。

    用于「主播实景口播」线路：Grok 原生视频已带声音，只需把声音转成对齐字幕烧上去，
    不改音色、不重配音。返回 {success, output, subtitles, error?}
    """
    log_fp = open(log_path, "a", encoding="utf-8", errors="replace") if log_path else None
    try:
        if not video_path or not Path(video_path).is_file():
            return {"success": False, "error": "输入视频不存在"}
        # 探测分辨率（字幕字号按高度自适应）
        try:
            out = subprocess.check_output(
                [FFPROBE_BIN, "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", str(video_path)],
                text=True, stderr=subprocess.DEVNULL).strip()
            w_str, h_str = out.split("x")[:2]
            width, height = int(w_str), int(h_str)
        except Exception:
            width, height = 1080, 1920

        work = Path(out_path).parent / "_dh_sub_work"
        work.mkdir(parents=True, exist_ok=True)

        # 抽音频
        audio_wav = work / "voice.wav"
        rc = _run([
            FFMPEG_BIN, "-y", "-i", str(video_path),
            "-vn", "-ac", "1", "-ar", "16000", str(audio_wav),
        ], log_fp=log_fp)
        if rc != 0 or not audio_wav.is_file():
            # 无音轨：直接拷贝原片
            import shutil as _sh
            _sh.copy2(str(video_path), str(out_path))
            return {"success": True, "output": str(out_path), "subtitles": False,
                    "note": "视频无音轨，跳过字幕"}

        segs = transcribe_aligned_segments(str(audio_wav), log_fp, model_size=whisper_model)
        if not segs:
            import shutil as _sh
            _sh.copy2(str(video_path), str(out_path))
            return {"success": True, "output": str(out_path), "subtitles": False,
                    "note": "未识别到语音"}

        if _burn_subtitles(str(video_path), segs, str(out_path), width, height, str(work), log_fp):
            return {"success": True, "output": str(out_path), "subtitles": True, "lines": len(segs)}
        # 烧制失败回退原片
        import shutil as _sh
        _sh.copy2(str(video_path), str(out_path))
        return {"success": True, "output": str(out_path), "subtitles": False,
                "note": "字幕烧制失败，已回退无字幕成片"}
    except Exception as e:
        import traceback
        if log_fp:
            log_fp.write("\n" + traceback.format_exc() + "\n")
        return {"success": False, "error": f"{type(e).__name__}: {e}"}
    finally:
        if log_fp:
            try:
                log_fp.close()
            except Exception:
                pass


def _plan_insert_windows(total_dur: float, insert_images: List[str],
                         insert_seconds: float = 3.0,
                         head_guard: float = 3.0,
                         tail_guard: float = 2.0) -> List[Dict[str, Any]]:
    """把介绍图均匀分布到时间轴上，返回 [{image, start, dur}, ...]。

    - head_guard：开头留给数字人先出镜的秒数
    - tail_guard：结尾留给数字人收尾的秒数
    - 图片之间和数字人交替，图片不覆盖开头/结尾
    """
    imgs = [im for im in (insert_images or []) if im and Path(im).is_file()]
    if not imgs or total_dur <= (head_guard + tail_guard + insert_seconds):
        return []
    usable = total_dur - head_guard - tail_guard
    n = len(imgs)
    # 每张图占一个时隙，均匀分布
    slot = usable / n
    windows = []
    for i, im in enumerate(imgs):
        center = head_guard + slot * (i + 0.5)
        start = max(head_guard, center - insert_seconds / 2)
        dur = min(insert_seconds, total_dur - tail_guard - start)
        if dur <= 0.5:
            continue
        windows.append({"image": im, "start": round(start, 2), "dur": round(dur, 2)})
    return windows


def compose_digital_human_video(
    talking_segments: List[str],
    insert_images: List[str],
    voiceover_audio: str,
    out_path: str,
    width: int = 1080,
    height: int = 1920,
    bgm_path: Optional[str] = None,
    bgm_volume: float = 0.18,
    tts_volume: float = 1.6,
    insert_seconds: float = 3.0,
    log_path: Optional[str] = None,
    lipsync: bool = True,
    burn_subtitles: bool = True,
    whisper_model: str = "base",
) -> Dict[str, Any]:
    """核心合成：数字人主画面（对口型）+ 定时全屏切入介绍图 + TTS 口播（+可选 BGM）+ 对齐字幕。

    lipsync=True：先用 Wav2Lip 把口播音频对口型贴到数字人脸上（嘴型跟语音对齐）。
    burn_subtitles=True：用 whisper 对口播音频做逐句时间戳，生成对齐字幕并烧进成片。
    返回 {success, output, duration, inserts, lipsync, subtitles, error?}
    """
    log_fp = open(log_path, "a", encoding="utf-8", errors="replace") if log_path else None
    lipsync_applied = False
    subtitles_applied = False
    try:
        talking = [s for s in (talking_segments or []) if s and Path(s).is_file()]
        if not talking:
            return {"success": False, "error": "没有可用的数字人视频片段"}
        if not voiceover_audio or not Path(voiceover_audio).is_file():
            return {"success": False, "error": "缺少口播音频"}

        out_dir = Path(out_path).parent
        out_dir.mkdir(parents=True, exist_ok=True)
        work = out_dir / "_dh_work"
        work.mkdir(parents=True, exist_ok=True)

        # 0) 对口型：把口播音频贴到每段数字人视频上（嘴型跟语音精准对齐）
        #    这是这条线的核心——数字人真"说"出口播内容。
        if lipsync:
            synced = []
            for si, seg in enumerate(talking):
                seg_out = work / f"lipsync_{si:02d}.mp4"
                if apply_lipsync_to_segment(seg, voiceover_audio, str(seg_out), log_fp):
                    synced.append(str(seg_out))
                    lipsync_applied = True
                else:
                    synced.append(seg)  # 单段失败回退原片，不阻断
            if synced:
                talking = synced

        # 1) 数字人底轨拼接
        base_track = work / "base_talking.mp4"
        if not _concat_talking_segments(talking, str(base_track), width, height, log_fp):
            return {"success": False, "error": "数字人底轨拼接失败"}

        # 2) 音频权威：整条视频长度 = TTS 音频时长（数字人底轨循环/裁剪到该长度）
        audio_dur = _probe_duration(voiceover_audio)
        base_dur = _probe_duration(str(base_track))
        if audio_dur <= 0:
            audio_dur = base_dur
        target_dur = audio_dur

        # 底轨不足时循环补齐，超出时裁剪
        looped_base = work / "base_looped.mp4"
        if base_dur < target_dur - 0.3:
            loops = int(target_dur / max(base_dur, 0.5)) + 1
            rc = _run([
                FFMPEG_BIN, "-y", "-stream_loop", str(loops), "-i", str(base_track),
                "-t", f"{target_dur:.2f}", "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "20", "-pix_fmt", "yuv420p", "-an", str(looped_base),
            ], log_fp=log_fp)
            base_for_overlay = looped_base if (rc == 0 and looped_base.is_file()) else base_track
        else:
            rc = _run([
                FFMPEG_BIN, "-y", "-i", str(base_track), "-t", f"{target_dur:.2f}",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-pix_fmt", "yuv420p", "-an", str(looped_base),
            ], log_fp=log_fp)
            base_for_overlay = looped_base if (rc == 0 and looped_base.is_file()) else base_track

        # 3) 规划介绍图切入窗口
        windows = _plan_insert_windows(target_dur, insert_images, insert_seconds=insert_seconds)

        # 4) 为每个窗口生成 Ken Burns 片段，再用 overlay+enable 时间窗覆盖到底轨
        current_video = str(base_for_overlay)
        for wi, win in enumerate(windows):
            clip = work / f"insert_{wi:02d}.mp4"
            # 自然纪录片式慢推/平移，并叠轻微暖色光斑，全本地完成
            if not _make_insert_clip(win["image"], str(clip), win["dur"], width, height,
                                     log_fp, light_leak=True):
                continue
            overlaid = work / f"overlaid_{wi:02d}.mp4"
            start = win["start"]
            end = start + win["dur"]
            # overlay 第二输入延后 start 秒开始，用 enable 控制显示时间窗
            rc = _run([
                FFMPEG_BIN, "-y",
                "-i", current_video,
                "-itsoffset", f"{start:.2f}", "-i", str(clip),
                "-filter_complex",
                f"[1:v]setpts=PTS-STARTPTS+{start}/TB[ins];"
                f"[0:v][ins]overlay=0:0:enable='between(t,{start:.2f},{end:.2f})':eof_action=pass[v]",
                "-map", "[v]", "-t", f"{target_dur:.2f}",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-pix_fmt", "yuv420p", "-an", str(overlaid),
            ], log_fp=log_fp)
            if rc == 0 and overlaid.is_file():
                current_video = str(overlaid)

        # 5) 混音：TTS 口播（主）+ 可选 BGM（垫底）
        final_audio = work / "final_audio.m4a"
        if bgm_path and Path(bgm_path).is_file():
            rc = _run([
                FFMPEG_BIN, "-y",
                "-i", str(voiceover_audio),
                "-stream_loop", "-1", "-i", str(bgm_path),
                "-filter_complex",
                f"[0:a]volume={tts_volume}[a0];"
                f"[1:a]volume={bgm_volume}[a1];"
                f"[a0][a1]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]",
                "-map", "[aout]", "-t", f"{target_dur:.2f}",
                "-c:a", "aac", "-b:a", "192k", str(final_audio),
            ], log_fp=log_fp)
            audio_track = str(final_audio) if (rc == 0 and final_audio.is_file()) else str(voiceover_audio)
        else:
            audio_track = str(voiceover_audio)

        # 6) 合成视频（画面 + 音频）→ 若需字幕则先落临时文件，再烧字幕到 out_path
        need_sub = bool(burn_subtitles)
        merged_path = (work / "merged_no_sub.mp4") if need_sub else Path(out_path)
        rc = _run([
            FFMPEG_BIN, "-y",
            "-i", current_video,
            "-i", audio_track,
            "-map", "0:v", "-map", "1:a",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
            "-shortest", str(merged_path),
        ], log_fp=log_fp)
        if rc != 0 or not Path(merged_path).is_file():
            return {"success": False, "error": "最终合成失败，见日志"}

        # 7) 字幕：whisper 逐句时间戳（与语音对齐）→ PIL 渲染 PNG → overlay 烧进成片
        if need_sub:
            segs = transcribe_aligned_segments(voiceover_audio, log_fp, model_size=whisper_model)
            if segs and _burn_subtitles(str(merged_path), segs, str(out_path), width, height, str(work), log_fp):
                subtitles_applied = True
            if not subtitles_applied:
                # 字幕失败：直接用无字幕成片，不阻断
                try:
                    import shutil as _sh
                    _sh.copy2(str(merged_path), str(out_path))
                except Exception:
                    pass
        if not Path(out_path).is_file():
            return {"success": False, "error": "成片落地失败，见日志"}

        return {
            "success": True,
            "output": str(out_path),
            "duration": round(_probe_duration(str(out_path)), 2),
            "inserts": len(windows),
            "talking_segments": len(talking),
            "lipsync": lipsync_applied,
            "subtitles": subtitles_applied,
        }
    except Exception as e:
        import traceback
        if log_fp:
            log_fp.write("\n" + traceback.format_exc() + "\n")
        return {"success": False, "error": f"{type(e).__name__}: {e}"}
    finally:
        if log_fp:
            try:
                log_fp.close()
            except Exception:
                pass


if __name__ == "__main__":
    import sys
    # 自测：python digital_human_compose.py <manifest.json>
    # manifest: {talking_segments, insert_images, voiceover_audio, out_path, bgm_path?}
    if len(sys.argv) < 2:
        print("用法: python digital_human_compose.py <manifest.json>")
        sys.exit(1)
    cfg = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    res = compose_digital_human_video(
        talking_segments=cfg.get("talking_segments", []),
        insert_images=cfg.get("insert_images", []),
        voiceover_audio=cfg.get("voiceover_audio", ""),
        out_path=cfg.get("out_path", ""),
        bgm_path=cfg.get("bgm_path"),
        log_path=cfg.get("log_path"),
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
