from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
with open(STUDIO_DIR / "real_shot_promo_engine.py", "r", encoding="utf-8") as f:
    lines = f.readlines()

for i, l in enumerate(lines[3320:3360], 3321):
    print(f"{i}: {l}", end="")
