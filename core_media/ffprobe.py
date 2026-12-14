"""Single ffprobe/ffmpeg resolver and duration probe.

Callers keep their historical fallbacks via ``default=``:
  api_video.get_duration          -> 5.0
  video_daemon.get_duration       -> 15.0
  digital_human / photo_motion    -> 0.0
"""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Iterable, Optional, Union

PathLike = Union[str, os.PathLike]

_FFMPEG_FALLBACKS = ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/usr/bin/ffmpeg")
_FFPROBE_FALLBACKS = ("/opt/homebrew/bin/ffprobe", "/usr/local/bin/ffprobe", "/usr/bin/ffprobe")


def resolve_bin(name: str, fallback_paths: Optional[Iterable[str]] = None) -> str:
    """Prefer PATH, then known install dirs. Survives ``env -i`` empty PATH."""
    hit = shutil.which(name)
    if hit:
        return hit
    paths = list(fallback_paths or ())
    for p in paths:
        if p and os.path.exists(p):
            return p
    return paths[0] if paths else name


FFMPEG_BIN = resolve_bin("ffmpeg", _FFMPEG_FALLBACKS)
FFPROBE_BIN = resolve_bin("ffprobe", _FFPROBE_FALLBACKS)


def probe_duration(path: PathLike, default: float = 0.0, timeout: float = 10) -> float:
    """Return media duration in seconds, or ``default`` on any failure."""
    try:
        r = subprocess.run(
            [
                FFPROBE_BIN,
                "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        raw = (r.stdout or "").strip()
        if not raw:
            return default
        return float(raw)
    except Exception:
        return default


def probe_dimensions(path: PathLike, timeout: float = 8) -> tuple[int, int]:
    """Return (width, height) of media or (0, 0) on failure."""
    try:
        r = subprocess.run(
            [
                FFPROBE_BIN,
                "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=width,height",
                "-of", "csv=s=x:p=0",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        raw = (r.stdout or "").strip()
        if "x" in raw:
            parts = raw.split("\n")[0].split("x")
            return int(parts[0]), int(parts[1])
    except Exception:
        pass
    return (0, 0)


def build_video_canvas_filter(
    src_path: PathLike,
    target_w: int = 1080,
    target_h: int = 1920,
    fps: int = 25,
    pts_expr: str = "PTS-STARTPTS",
    extra_filter: str = "",
    overlay_input_tag: str = "",
    output_tag: str = "v",
    src_dimensions: Optional[tuple[int, int]] = None,
) -> str:
    """Build FFmpeg filter string for smart canvas adaptation.

    If the input video is horizontal (landscape), creates a vertical canvas with
    a blurred background + centered 100% sharp original video foreground.
    If the input video is already vertical, uses standard scale & center-crop.
    """
    if src_dimensions and len(src_dimensions) == 2 and src_dimensions[0] > 0 and src_dimensions[1] > 0:
        sw, sh = src_dimensions
    else:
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


