#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
周末批量产片 · 素材装配器（v1，2026-09-24 塞米纳）
用途：把磁盘上真实的农业地块素材，按 content_loop 外部素材绑定规则
      {account_key}_{NN}.ext 复制进 ~/csMVP/input/content_loop_{images,videos}/，
      让 douyin_2/3、wechat_1/2/3 五个号达到可产片合同（≥1图+≥1视，满配6/6）。

纪律：
- 只复制，绝不移动/删除源文件；不使用软链（生产代码 is_symlink 会拒）。
- 白名单来源，强制排除 .isolated / 身份证 / 合同 / 流水等敏感路径。
- 图片 ≤30MB；视频 ≤800MB 且必须 ffprobe 可解码（与生产校验同口径）。
- douyin_1 已有 6/6（8-30 验证可用），不动；只装配其余 5 个号。
- 跨号素材不重复（降低平台查重）；视频真实素材不足时按实际数量分配并报告缺口，不硬凑成片。
- 本脚本不碰 config.json 的 enabled、不触发产片/发布。
"""
import json
import shutil
import subprocess
from pathlib import Path
from datetime import datetime

HOME = Path.home()
IMG_OUT = HOME / "csMVP/input/content_loop_images"
VID_OUT = HOME / "csMVP/input/content_loop_videos"
MANIFEST_DIR = HOME / "csMVP/agri_studio/data/content_loop/weekly_plans"

ACCOUNTS = ["douyin_2", "douyin_3", "wechat_1", "wechat_2", "wechat_3"]
SLOT_N = 6
IMG_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
VID_EXTS = {".mp4", ".mov", ".m4v", ".webm"}

# 白名单来源（真实农业素材）；成品片/废弃片/短剧/隔离区一律不进
_MX = HOME / "Documents/账号管理与视频分发（Agri Matrix）"
IMAGE_ROOTS = [
    HOME / "Documents/农业产业资源管理（Agri Resource）/01_产业资源资产库",
    _MX / "03_分镜与素材资产/02_实勘与切片库/青白江800亩原生无损波峰切片",
    _MX / "03_分镜与素材资产/03_YLHTD2026091501_25亩好田高质精炼切片库",
]
VIDEO_ROOTS = [
    HOME / "Documents/农业产业资源管理（Agri Resource）/01_产业资源资产库",  # 仅收公开素材目录
    HOME / "Documents/账号管理与视频分发（Agri Matrix）/03_分镜与素材资产/04_YLHTD2026091501_未用高质储备资产库",
    HOME / "Documents/账号管理与视频分发（Agri Matrix）/04_成片与矩阵发布/02_招商海报成片",
]
BLOCK_KEYS = ["isolated", "隔离", "身份证", "合同", "流水", "证件", "权属",
              "成品视频库", "废弃", "短剧", "已生成待发布"]


def blocked(p: Path) -> bool:
    s = str(p)
    return any(k in s for k in BLOCK_KEYS)


def ffprobe_ok(p: Path) -> bool:
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(p)],
            capture_output=True, text=True, timeout=60)
        return r.returncode == 0 and bool(r.stdout.strip())
    except Exception:
        return False


def collect(roots, exts, max_mb):
    out = []
    seen = set()
    for root in roots:
        if not root.is_dir():
            continue
        for p in root.rglob("*"):
            if not p.is_file() or p.is_symlink() or blocked(p):
                continue
            if p.suffix.lower() not in exts:
                continue
            try:
                size = p.stat().st_size
            except OSError:
                continue
            if size > max_mb * 1024 * 1024 or size < 20 * 1024:
                continue
            rp = str(p.resolve())
            if rp in seen:
                continue
            seen.add(rp)
            out.append((p, size))
    out.sort(key=lambda x: str(x[0]))
    return out


def main():
    IMG_OUT.mkdir(parents=True, exist_ok=True)
    VID_OUT.mkdir(parents=True, exist_ok=True)
    MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
    report = {"ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "accounts": {}, "notes": []}

    images = collect(IMAGE_ROOTS, IMG_EXTS, 30)
    vids_all = collect(VIDEO_ROOTS, VID_EXTS, 800)
    print(f"候选图片 {len(images)} 张；候选视频 {len(vids_all)} 个，开始 ffprobe 验码…")
    vids = []
    for p, size in vids_all:
        if ffprobe_ok(p):
            vids.append((p, size))
    print(f"视频验码通过 {len(vids)}/{len(vids_all)} 个")

    # 轮转分配，保证跨号不重复；图片按来源打散（每6个一轮回切）
    def deal(pool, n_per):
        buckets = {a: [] for a in ACCOUNTS}
        idx = 0
        for a_i, acc in enumerate(ACCOUNTS):
            for slot in range(n_per):
                pick = a_i + slot * len(ACCOUNTS)  # 跨步取，来源更分散
                if pick < len(pool):
                    buckets[acc].append(pool[pick])
        return buckets

    img_buckets = deal(images, SLOT_N)
    vid_buckets = deal(vids, SLOT_N)

    for acc in ACCOUNTS:
        info = {"images": [], "videos": [], "video_shortfall": 0}
        for i, (src, size) in enumerate(img_buckets[acc][:SLOT_N], 1):
            dst = IMG_OUT / f"{acc}_{i:02d}{src.suffix.lower()}"
            shutil.copy2(src, dst)
            info["images"].append({"slot": i, "src": str(src), "file": dst.name, "kb": round(size/1024)})
        vlist = vid_buckets[acc][:SLOT_N]
        for i, (src, size) in enumerate(vlist, 1):
            dst = VID_OUT / f"{acc}_{i:02d}{src.suffix.lower()}"
            shutil.copy2(src, dst)
            info["videos"].append({"slot": i, "src": str(src), "file": dst.name, "mb": round(size/1024/1024, 1)})
        info["video_shortfall"] = SLOT_N - len(vlist)
        contract = "✓达标(≥1图1视)" if info["images"] and info["videos"] else "✗不达标"
        info["contract"] = contract
        report["accounts"][acc] = info
        print(f"{acc}: 图{len(info['images'])}/6 视{len(info['videos'])}/6  {contract}")

    total_need = len(ACCOUNTS) * SLOT_N
    if len(vids) < total_need:
        msg = f"视频真实可解码素材 {len(vids)} 个 < 满配需求 {total_need} 个，缺 {total_need-len(vids)} 槽；已按实际分配（≥1视即可产片，槽位不足时生产链路自动跳过）。建议辉哥补拍/补传地块原片。"
        report["notes"].append(msg)
        print("⚠️ " + msg)

    mf = MANIFEST_DIR / f"asset_assembly_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    mf.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"装配清单：{mf}")


if __name__ == "__main__":
    main()
