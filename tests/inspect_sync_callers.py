from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
with open(STUDIO_DIR / "real_shot_promo_engine.py", "r", encoding="utf-8") as f:
    text = f.read()

import re
matches = [m.start() for m in re.finditer(r"sync_results_to_workbench", text)]
for pos in matches:
    start = max(0, pos - 200)
    end = min(len(text), pos + 300)
    print("--- Match ---")
    print(text[start:end])
