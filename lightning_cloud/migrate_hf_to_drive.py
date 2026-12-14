#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 HuggingFace 模型从 Studio 盘迁到 Lightning 托管 S3 Drive，Studio 瘦身。"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time

FOLDER = os.environ.get("LIGHTNING_HF_DRIVE_FOLDER", "hf-models")
STUDIO_HF = "/teamspace/studios/this_studio/.cache/huggingface"
DRIVE_ROOT = f"/teamspace/s3_folders/{FOLDER}"
DRIVE_HF = f"{DRIVE_ROOT}/huggingface"


def log(msg: str) -> None:
    print(msg, flush=True)


def create_drive() -> None:
    from lightning_sdk.lightning_cloud.utils.data_connection import create_s3_folder

    log(f"CREATE_DRIVE {FOLDER}")
    log(f"PROJECT={os.getenv('LIGHTNING_CLOUD_PROJECT_ID')} CLUSTER={os.getenv('LIGHTNING_CLUSTER_ID')}")
    create_s3_folder(FOLDER, create_timeout=180)
    deadline = time.time() + 180
    while time.time() < deadline:
        if os.path.isdir(DRIVE_ROOT):
            log(f"DRIVE_READY {DRIVE_ROOT}")
            return
        time.sleep(3)
    raise RuntimeError(f"S3 folder 未挂载: {DRIVE_ROOT}")


def migrate() -> None:
    os.makedirs(DRIVE_HF, exist_ok=True)
    if os.path.islink(STUDIO_HF):
        log(f"ALREADY_LINK {STUDIO_HF} -> {os.readlink(STUDIO_HF)}")
        return
    if not os.path.isdir(STUDIO_HF):
        log("NO_STUDIO_HF, skip copy")
        os.symlink(DRIVE_HF, STUDIO_HF)
        return

    log("COPY_START studio HF -> Drive")
    if shutil.which("rsync"):
        cmd = ["rsync", "-a", f"{STUDIO_HF}/", f"{DRIVE_HF}/"]
    else:
        cmd = ["cp", "-a", f"{STUDIO_HF}/.", DRIVE_HF]
    proc = subprocess.run(cmd, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"copy failed rc={proc.returncode} cmd={cmd}")
    log("COPY_DONE")

    hub_drive = os.path.join(DRIVE_HF, "hub")
    if not os.path.isdir(hub_drive):
        raise RuntimeError("Drive hub 目录不存在，中止删除 Studio 缓存")
    names = os.listdir(hub_drive)
    log(f"DRIVE_HUB_MODELS {names}")
    if "models--Tongyi-MAI--Z-Image-Turbo" not in names and "models--Wan-AI--Wan2.1-I2V-14B-720P" not in names:
        raise RuntimeError("Drive 上没看到预期模型，中止删除")

    log("REMOVE_STUDIO_HF")
    shutil.rmtree(STUDIO_HF)
    os.makedirs(os.path.dirname(STUDIO_HF), exist_ok=True)
    os.symlink(DRIVE_HF, STUDIO_HF)
    log(f"LINKED {STUDIO_HF} -> {DRIVE_HF}")


def report() -> None:
    for path in (STUDIO_HF, DRIVE_HF, "/teamspace/studios/this_studio"):
        if os.path.exists(path) or os.path.islink(path):
            log(f"PATH {path} link={os.path.islink(path)} target={os.readlink(path) if os.path.islink(path) else '-'}")
    subprocess.run(["du", "-sh", "/teamspace/studios/this_studio", DRIVE_ROOT], check=False)


def main() -> int:
    create_drive()
    migrate()
    report()
    log("MIGRATE_DONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
