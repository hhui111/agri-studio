import json
from pathlib import Path

work_dir = Path("/tmp/real_shot_4promos_ylhtd2026091501")
for p in ["promo_01", "promo_02", "promo_03", "promo_04"]:
    sig_file = work_dir / p / "bg_sig.txt"
    if sig_file.exists():
        print(f"=== {p} bg_sig.txt ===")
        print(sig_file.read_text(encoding="utf-8"))

    # 看有没有其他相关文件，比如 concat 列表
    for f in (work_dir / p).glob("*.txt"):
        if f.name != "bg_sig.txt":
            print(f"--- {p} {f.name} ---")
            print(f.read_text(encoding="utf-8"))
