#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import argparse
import json
import os
import sys
import traceback

sys.path.insert(0, "/teamspace/studios/this_studio")
from z_image_service import ZImageService  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True)
    args = parser.parse_args()
    job = json.load(open(args.job, encoding="utf-8"))
    try:
        service = ZImageService()
        image = service.generate(
            prompt=job["prompt"],
            width=int(job.get("width") or 1024),
            height=int(job.get("height") or 576),
            num_inference_steps=int(job.get("steps") or 8),
            seed=job.get("seed"),
        )
        out = job["out"]
        os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
        image.save(out)
        print("SUCCESS:" + out, flush=True)
        return 0
    except Exception:
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
