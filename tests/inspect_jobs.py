#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import sys
import json
from pathlib import Path
from datetime import datetime

AGRI_STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio").resolve()
sys.path.insert(0, str(AGRI_STUDIO_DIR))

import api_matrix_publish
import api_daily_ops

mix_jobs_path = api_matrix_publish.MIX_JOBS_FILE
if mix_jobs_path.exists():
    jobs = json.loads(mix_jobs_path.read_text(encoding="utf-8"))
    print(f"=== MIX JOBS ({len(jobs)} jobs) ===")
    for jid, jdata in jobs.items():
        if "4promo" in jid or "douyin4" in jid:
            print(f"Job: {jid}")
            print(f"  status: {jdata.get('status')}")
            print(f"  updated_at: {jdata.get('updated_at')}")
            res = jdata.get("result") or {}
            print(f"  results: {len(res.get('results', []))}")
            for r in res.get("results", []):
                print(f"    - Title: {r.get('title')}")
                print(f"      Video: {Path(r.get('video_path', '')).name}")
                print(f"      Time: {r.get('created_at') or r.get('synthesized_at')}")
