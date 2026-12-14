import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import api_daily_ops

def test_extra_occupied():
    base_time = datetime(2026, 10, 16, 22, 0, 0)
    acc_key = "douyin_3"

    # Video 1
    t1 = api_daily_ops.resolve_safe_publish_time(
        account_key=acc_key,
        base_time=base_time,
        avoid_conflicts=False
    )
    print(f"Video 1: {t1}")

    dt1 = datetime.strptime(t1, "%Y-%m-%d %H:%M:%S")
    # Video 2 with extra_occupied_dts
    # Let's simulate what resolve_safe_publish_time with extra_occupied_dts would do
    earliest_safe = base_time + timedelta(minutes=130)
    slots = api_daily_ops.ACCOUNT_PEAK_SLOTS[acc_key]

    extra = [dt1]
    daily_load = {"2026-10-17": 1}
    # If we allocate slot 2
    cand2 = datetime.strptime("2026-10-17 20:30:00", "%Y-%m-%d %H:%M:%S")
    extra.append(cand2)
    daily_load["2026-10-17"] = 2

    print(f"Video 2: {cand2}")
    print(f"Daily load for 2026-10-17 is now 2. Next should roll to 2026-10-18 15:30:00.")

if __name__ == "__main__":
    test_extra_occupied()
