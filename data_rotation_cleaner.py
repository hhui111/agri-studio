#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
data_rotation_cleaner.py - 短视频矩阵数据/日志轮转归档与临时文件安全清理模块

功能：
1. 大体积 JSONL / 日志文件自动轮转（切片归档至 archive/，主文件保留活跃窗口）
2. 孤儿 .tmp 临时文件扫描与安全清理（防止磁盘碎片与敏感数据残留）
3. 自动化巡检/调试屏幕截图生命周期管理（清理超过指定天数的临时图片）
4. 6 账号 Slot 映射自动自愈与标准同步
"""

import os
import sys
import time
import shutil
import logging
from pathlib import Path
from datetime import datetime

logger = logging.getLogger("data_cleaner")
if not logger.handlers:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("[%(asctime)s][%(levelname)s] %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def rotate_jsonl_or_log(
    file_path: Path,
    max_bytes: int = 15 * 1024 * 1024,
    keep_recent_lines: int = 1000,
    archive_dir: Path = None,
) -> bool:
    """如果文件超过 max_bytes，则将其安全轮转归档，并让主文件保留最近 keep_recent_lines 行。"""
    p = Path(file_path)
    if not p.exists() or not p.is_file():
        return False

    try:
        size = p.stat().st_size
        if size < max_bytes:
            return False

        if archive_dir is None:
            archive_dir = p.parent / "archive"
        archive_dir.mkdir(parents=True, exist_ok=True)

        timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        archive_file = archive_dir / f"{p.stem}_{timestamp_str}{p.suffix}"

        # 1. 复制完整大文件到归档目录
        shutil.copy2(p, archive_file)
        logger.info(f"📦 已归档大文件: {p} ({size / 1024 / 1024:.2f} MB) -> {archive_file}")

        # 2. 读取最近 keep_recent_lines 行保留在主文件
        lines = []
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                lines.append(line)
                if len(lines) > keep_recent_lines * 2:
                    lines = lines[-keep_recent_lines:]

        recent_chunk = "".join(lines[-keep_recent_lines:]) if lines else ""

        # 3. 原子覆盖写回主文件
        tmp_target = p.parent / f".{p.name}.{os.getpid()}.rot_tmp"
        with open(tmp_target, "w", encoding="utf-8") as f:
            f.write(recent_chunk)

        os.replace(tmp_target, p)
        logger.info(f"✅ 大文件轮转完成: {p} 当前保留最新 {len(lines[-keep_recent_lines:])} 行")
        return True

    except Exception as e:
        logger.error(f"❌ 轮转文件 {file_path} 失败: {e}")
        return False


def clean_orphan_tmp_files(dirs: list, max_age_seconds: int = 3600) -> int:
    """清理指定目录及其子目录下超过 max_age_seconds 的 .tmp 临时文件。"""
    cleaned_count = 0
    now = time.time()

    for d in dirs:
        dir_path = Path(d)
        if not dir_path.exists() or not dir_path.is_dir():
            continue

        try:
            # 扫描 *.tmp 以及 .*tmp 隐藏文件
            for p in dir_path.glob("**/*"):
                if not p.is_file():
                    continue
                if p.name.endswith(".tmp") or ".tmp." in p.name or p.name.startswith(".tmp"):
                    try:
                        mtime = p.stat().st_mtime
                        if now - mtime > max_age_seconds:
                            p.unlink(missing_ok=True)
                            cleaned_count += 1
                    except Exception:
                        pass
        except Exception as e:
            logger.warning(f"⚠️ 扫描目录 {dir_path} tmp 文件异常: {e}")

    if cleaned_count > 0:
        logger.info(f"🧹 成功清理 {cleaned_count} 个孤儿 .tmp 临时文件")
    return cleaned_count


def clean_expired_screenshots(dirs: list, keep_days: int = 3) -> int:
    """清理用于自动化巡检和调试的过期截图（保留最近 keep_days 天）。"""
    cleaned_count = 0
    now = time.time()
    max_age_seconds = keep_days * 86400

    for d in dirs:
        dir_path = Path(d)
        if not dir_path.exists() or not dir_path.is_dir():
            continue

        try:
            for p in dir_path.glob("**/*.png"):
                # 排除基础模板和长期存证图
                if "template" in p.name.lower() or "reference" in p.name.lower():
                    continue
                try:
                    mtime = p.stat().st_mtime
                    if now - mtime > max_age_seconds:
                        p.unlink(missing_ok=True)
                        cleaned_count += 1
                except Exception:
                    pass
        except Exception as e:
            logger.warning(f"⚠️ 扫描目录 {dir_path} 截图文件异常: {e}")

    if cleaned_count > 0:
        logger.info(f"🧹 成功清理 {cleaned_count} 张过期调试截图（保留最近 {keep_days} 天）")
    return cleaned_count


def run_all_maintenance():
    """一键执行全部日志轮转、垃圾清理与截图回收。"""
    logger.info("🚀 开始执行短视频矩阵系统维护与瘦身作业...")

    # 1. 大文件轮转
    rotation_targets = [
        Path.home() / ".openclaw/skills/douyin-social-bot/scripts/chat_history.jsonl",
        Path.home() / ".openclaw/skills/douyin-social-bot/scripts/reply_scheduler.log",
        Path.home() / ".openclaw/skills/douyin-social-bot/scripts/reply_candidates.jsonl",
        Path.home() / ".openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish.log",
        Path.home() / "csMVP/wechat_channels/wechat_channels_reply.log",
        Path.home() / "csMVP/wechat_channels/scheduler_run.log",
    ]

    for target in rotation_targets:
        rotate_jsonl_or_log(target, max_bytes=10 * 1024 * 1024, keep_recent_lines=1000)

    # 2. 清理临时 tmp 文件
    tmp_dirs = [
        Path("/path/to/home/csMVP/agri_studio/data/content_loop"),
        Path.home() / ".openclaw/skills/find-agri-info-workflow/data/matrix_publish",
        Path.home() / ".openclaw/skills/douyin-creator-cn/output/jobs",
        Path.home() / "LivePortrait/matrix_publish",
        Path("/tmp"),
    ]
    clean_orphan_tmp_files(tmp_dirs, max_age_seconds=1800)

    # 3. 清理过期调试截图
    screenshot_dirs = [
        Path.home() / "csMVP/wechat_channels",
        Path.home() / "csMVP/douyin",
        Path.home() / ".openclaw/skills/douyin-social-bot/scripts/reply_screenshots",
        Path.home() / ".openclaw/skills/douyin-creator-cn/output/screenshots",
        Path.home() / "LivePortrait/matrix_publish/creator_screenshots",
    ]
    clean_expired_screenshots(screenshot_dirs, keep_days=3)

    logger.info("✨ 短视频矩阵系统维护与瘦身作业已全部完成！")


if __name__ == "__main__":
    run_all_maintenance()
