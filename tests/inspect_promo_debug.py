#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import sys
import json
from pathlib import Path

AGRI_STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio").resolve()
sys.path.insert(0, str(AGRI_STUDIO_DIR))

import real_shot_promo_engine

print("=== ACTIVE PROMO STATE ===")
st = real_shot_promo_engine.get_real_shot_promo_status()
print("status:", st.get("status"))
print("message:", st.get("message"))
print("job_id:", st.get("job_id"))
print("results count:", len(st.get("results") or []))
for r in (st.get("results") or []):
    print("  title:", r.get("title"))
    print("  video_path:", r.get("video_path"))
    print("  created_at:", r.get("created_at") or r.get("synthesized_at"))

state_file = real_shot_promo_engine.PROMO_STATE_FILE
if state_file.exists():
    print(f"\n=== PROMO STATE FILE ({state_file}) ===")
    data = json.loads(state_file.read_text(encoding="utf-8"))
    print("status:", data.get("status"))
    print("message:", data.get("message"))
    print("updated_at:", data.get("updated_at"))
    for r in (data.get("results") or []):
        print("  file result title:", r.get("title"))
