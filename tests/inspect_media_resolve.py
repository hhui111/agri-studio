#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import sys
from pathlib import Path

AGRI_STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio").resolve()
sys.path.insert(0, str(AGRI_STUDIO_DIR))

import real_shot_promo_engine
import inspect

fn = getattr(real_shot_promo_engine, "resolve_source_media_list", None)
if fn:
    lines, start_line = inspect.getsourcelines(fn)
    print(f"resolve_source_media_list is at line {start_line} in {inspect.getfile(fn)}")
    print("".join(lines[:30]))
else:
    print("resolve_source_media_list not found in real_shot_promo_engine")
