#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在免费 CPU Studio 上预拉 Wan 权重，避免 GPU 计费时段下载。"""
import os
import sys
from huggingface_hub import snapshot_download

MODEL_ID = os.environ.get("WAN_PREFETCH_MODEL", "Wan-AI/Wan2.1-I2V-14B-720P-Diffusers")


def main() -> int:
    print(f"PREFETCH_START {MODEL_ID}", flush=True)
    path = snapshot_download(MODEL_ID)
    print(f"PREFETCH_DONE {path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
