#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import argparse
import json
import sys
import traceback

sys.path.insert(0, "/teamspace/studios/this_studio")
from wan_video_service import WanVideoService  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True)
    args = parser.parse_args()
    job = json.load(open(args.job, encoding="utf-8"))
    try:
        service = WanVideoService(model_id=job.get("model_id") or "Wan-AI/Wan2.1-I2V-14B-720P-Diffusers")
        path = service.generate(
            image=job["image"],
            prompt=job.get("prompt") or "",
            num_frames=int(job.get("num_frames") or 49),
            fps=int(job.get("fps") or 16),
            num_inference_steps=int(job.get("steps") or 20),
            seed=job.get("seed"),
            out_path=job.get("out"),
        )
        print("SUCCESS:" + path, flush=True)
        return 0
    except Exception:
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
