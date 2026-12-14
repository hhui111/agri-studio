#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""老照片 AI 修复流水线（本地运行，不调付费接口）。

必须用独立环境运行：~/csMVP/photo_restore_env/bin/python photo_restore_ai.py ...
（ModelScope 依赖只装在这个环境里，不污染 Studio 的 conda 环境）

流程：划痕检测并补洞 → 去噪 → GPEN 人脸修复并整图放大 2 倍 → （可选）DDColor 上色
模型首次运行会从 modelscope.cn 下载到 ~/.cache/modelscope（约 2GB）。

用法：
  photo_restore_ai.py 输入图 输出图 [--max-side 1600] [--colorize auto|yes|no] [--no-scratch]
成功时最后一行打印 JSON：{"ok": true, "width":..., "height":..., "colorized":..., "scratch_pixels":..., "seconds":...}
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

os.environ.setdefault("OMP_NUM_THREADS", "4")
os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "4")

import cv2
import numpy as np


def is_monochrome(img: np.ndarray) -> bool:
    """黑白或泛黄单色照片：有颜色的像素色相几乎一致。
    实测：泛黄样图色相离散度 1.5，彩照 41。"""
    small = cv2.resize(img, (400, int(400 * img.shape[0] / img.shape[1])), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV).astype(np.float32)
    sat = hsv[..., 1]
    colored = hsv[..., 0][sat > 40]
    if colored.size < 0.05 * sat.size:
        return True
    return float(np.std(colored)) < 10.0


def _accelerate(enh) -> None:
    """把 GPEN 的人脸模型和放大模型搬到 Mac GPU（MPS），放大分块做，防止显存爆。"""
    import torch
    import torch.nn.functional as F

    if not torch.backends.mps.is_available():
        return
    mps = torch.device("mps")
    enh.face_enhancer.to(mps)
    enh.sr_model.to(mps)
    enh.device = mps  # img2tensor 只给人脸模型用；检测和质量评估模型各自留在 CPU

    def sr_tiled(img, tile=384, pad=16):
        x = torch.from_numpy(np.transpose(img.astype(np.float32) / 255.0, (2, 0, 1))).unsqueeze(0)
        _, _, h, w = x.shape
        out = torch.zeros((1, 3, h * 2, w * 2))
        enh.sr_model.eval()
        with torch.no_grad():
            for y0 in range(0, h, tile):
                for x0 in range(0, w, tile):
                    y1, x1 = min(y0 + tile, h), min(x0 + tile, w)
                    py0, px0 = max(y0 - pad, 0), max(x0 - pad, 0)
                    py1, px1 = min(y1 + pad, h), min(x1 + pad, w)
                    patch = x[:, :, py0:py1, px0:px1]
                    ph, pw = patch.shape[2], patch.shape[3]
                    patch = F.pad(patch, (0, pw % 2, 0, ph % 2), "reflect")
                    res = enh.sr_model(patch.to(mps)).float().cpu()
                    oy, ox = (y0 - py0) * 2, (x0 - px0) * 2
                    out[:, :, y0 * 2:y1 * 2, x0 * 2:x1 * 2] = res[:, :, oy:oy + (y1 - y0) * 2, ox:ox + (x1 - x0) * 2]
        o = out.squeeze(0).clamp_(0, 1).numpy()
        o = np.transpose(o[[2, 1, 0], :, :], (1, 2, 0))
        return (o * 255.0).round().astype(np.uint8)

    enh.sr_process = sr_tiled


def _thin_line(m: np.ndarray, x0, y0, x1, y1, off: int = 5) -> bool:
    """直线是不是划痕：线上大多亮，两侧 off 像素处大多不亮（排除书脊、旗袍滚边这类粗边）。"""
    h, w = m.shape
    L = float(np.hypot(x1 - x0, y1 - y0))
    if L < 1:
        return False
    nx, ny = -(y1 - y0) / L, (x1 - x0) / L
    t = np.linspace(0, 1, max(int(L), 2))
    xs, ys = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t

    def hit(dx, dy, r=1):
        cx = np.clip(np.round(xs + dx).astype(int), 0, w - 1)
        cy = np.clip(np.round(ys + dy).astype(int), 0, h - 1)
        best = np.zeros(cx.shape, bool)
        for d in range(-r, r + 1):  # 线上允许 ±1 像素偏差
            best |= m[np.clip(cy + int(round(d * ny)), 0, h - 1), np.clip(cx + int(round(d * nx)), 0, w - 1)] > 0
        return best

    on = hit(0, 0).mean()
    side = (hit(nx * off, ny * off, 0) | hit(-nx * off, -ny * off, 0)).mean()
    return on > 0.6 and side < 0.25


def scratch_mask(gray: np.ndarray) -> np.ndarray:
    """找细长的亮划痕和暗折痕，返回需要补的区域。"""
    h, w = gray.shape
    k = max(9, int(min(h, w) / 80) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
    bright = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, kernel)
    dark = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, kernel)
    mask = np.zeros_like(gray)
    min_len = max(25, min(h, w) // 25)
    for resp, thr in ((bright, 22), (dark, 40)):
        _, m = cv2.threshold(resp, thr, 255, cv2.THRESH_BINARY)
        # 第一遍：原图里本来就连续的细长线
        n, labels, stats, _ = cv2.connectedComponentsWithStats(m, 8)
        for i in range(1, n):
            x, y, bw, bh, area = stats[i]
            length = max(bw, bh)
            # 只留细长的线：够长，且面积相对外框很小（排除眼睛、纽扣这类块状细节）
            if length >= min_len and area <= 0.25 * bw * bh + 1 and area / max(length, 1) < 6:
                mask[labels == i] = 255
        # 第二遍：虚线状的断续划痕，先连起来再判断，补的时候只补原来亮/暗的像素
        joined = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
        n, labels, stats, _ = cv2.connectedComponentsWithStats(joined, 8)
        for i in range(1, n):
            x, y, bw, bh, area = stats[i]
            length = max(bw, bh)
            if length >= min_len and area <= 0.2 * bw * bh + 1 and area / max(length, 1) < 9:
                mask[(labels == i) & (m > 0)] = 255
        # 第三遍：划痕穿过花纹时会和花纹粘成一大块，上面两遍都会放过；划痕是直的，用直线检测把它单独挑出来
        lines = cv2.HoughLinesP(m, 1, np.pi / 360, threshold=max(30, min_len), minLineLength=min_len * 3, maxLineGap=8)
        if lines is not None:
            band = np.zeros_like(gray)
            for x0, y0, x1, y1 in lines[:, 0]:
                if _thin_line(m, x0, y0, x1, y1):
                    cv2.line(band, (int(x0), int(y0)), (int(x1), int(y1)), 255, 5)
            mask[(band > 0) & (m > 0)] = 255
    mask = cv2.dilate(mask, np.ones((3, 3), np.uint8), iterations=2)
    return mask


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--max-side", type=int, default=1600, help="送进人脸修复前的长边，输出约为两倍")
    ap.add_argument("--colorize", choices=["auto", "yes", "no"], default="auto")
    ap.add_argument("--no-scratch", action="store_true")
    ap.add_argument("--color-strength", type=float, default=0.65, help="上色饱和度，0~1")
    args = ap.parse_args()

    t0 = time.time()
    img = cv2.imread(args.src, cv2.IMREAD_COLOR)
    if img is None:
        print(json.dumps({"ok": False, "error": "无法读取图片"}, ensure_ascii=False))
        return 2

    h, w = img.shape[:2]
    s = min(1.0, args.max_side / max(h, w))
    if s < 1.0:
        img = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)

    mono = is_monochrome(img)
    do_color = args.colorize == "yes" or (args.colorize == "auto" and mono)

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    if mono:
        # 拉开对比，去掉泛黄后的灰蒙；划痕检测仍用拉对比之前的灰度，CLAHE 会把划痕压淡
        work = cv2.cvtColor(cv2.createCLAHE(clipLimit=1.5, tileGridSize=(8, 8)).apply(gray), cv2.COLOR_GRAY2BGR)
    else:
        work = img

    scratch_px = 0
    if not args.no_scratch:
        m = scratch_mask(gray)
        scratch_px = int(np.count_nonzero(m))
        if scratch_px:
            work = cv2.inpaint(work, m, 5, cv2.INPAINT_TELEA)

    work = cv2.fastNlMeansDenoisingColored(work, None, 5, 5, 7, 21)

    from modelscope.pipelines import pipeline
    from modelscope.utils.constant import Tasks

    tmp = args.dst + ".stage.png"
    cv2.imwrite(tmp, work)
    enh = pipeline(Tasks.image_portrait_enhancement, model="damo/cv_gpen_image-portrait-enhancement")
    _accelerate(enh)
    out = enh(tmp)["output_img"]
    del enh

    if do_color:
        cv2.imwrite(tmp, out)
        col = pipeline(Tasks.image_colorization, model="iic/cv_ddcolor_image-colorization")
        colored = col(tmp)["output_img"]
        if colored.shape[:2] != out.shape[:2]:
            colored = cv2.resize(colored, (out.shape[1], out.shape[0]), interpolation=cv2.INTER_CUBIC)
        # 明暗用修复后的原图，颜色取模型结果并压到 65% 饱和，避免背景发红发艳
        base = cv2.cvtColor(out, cv2.COLOR_BGR2LAB)
        lab = cv2.cvtColor(colored, cv2.COLOR_BGR2LAB).astype(np.float32)
        ab = (lab[..., 1:] - 128.0) * args.color_strength + 128.0
        base[..., 1:] = np.clip(ab, 0, 255).astype(np.uint8)
        out = cv2.cvtColor(base, cv2.COLOR_LAB2BGR)

    try:
        os.remove(tmp)
    except OSError:
        pass

    cv2.imwrite(args.dst, out, [cv2.IMWRITE_JPEG_QUALITY, 95])
    print(json.dumps({
        "ok": True,
        "width": int(out.shape[1]),
        "height": int(out.shape[0]),
        "colorized": bool(do_color),
        "scratch_pixels": scratch_px,
        "seconds": round(time.time() - t0, 1),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
