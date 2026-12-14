import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import api_daily_ops

def test_daily_ops_extra():
    base_time = datetime(2026, 10, 16, 22, 0, 0)
    acc_key = "douyin_1"

    # Suppose we allocate 3 videos sequentially for douyin_1
    allocated = []
    for i in range(5):
        # simulate resolve with extra_occupied_dts
        earliest_safe = base_time + timedelta(minutes=130)
        slots = api_daily_ops.ACCOUNT_PEAK_SLOTS.get(acc_key, ["11:30:00", "19:30:00"])
        occupied_dts = list(allocated)
        daily_load = {}
        for d in occupied_dts:
            ds = d.strftime("%Y-%m-%d")
            daily_load[ds] = daily_load.get(ds, 0) + 1

        chosen = None
        for day_offset in range(7):
            target_date = base_time + timedelta(days=day_offset)
            d_str = target_date.strftime("%Y-%m-%d")
            if daily_load.get(d_str, 0) >= 2:
                continue

            valid_cands = []
            for s in slots:
                cand = datetime.strptime(f"{d_str} {s}", "%Y-%m-%d %H:%M:%S")
                if cand >= earliest_safe:
                    conflict = False
                    for occ in occupied_dts:
                        if abs((cand - occ).total_seconds()) < 90 * 60:
                            conflict = True
                            break
                    if not conflict:
                        valid_cands.append(cand)
            if valid_cands:
                chosen = valid_cands[0]
                break

        allocated.append(chosen)
        print(f"Video {i+1} for {acc_key} -> {chosen}")

if __name__ == "__main__":
    test_daily_ops_extra()
