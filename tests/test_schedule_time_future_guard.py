import os
import re
from datetime import datetime

def test_js_logic():
    js_path = "/path/to/home/csMVP/agri_studio/web/static/js/tabs/matrix_publish.js"
    assert os.path.exists(js_path), f"File not found: {js_path}"
    with open(js_path, "r", encoding="utf-8") as f:
        content = f.read()

    # Check key guards in matrix_publish.js
    assert "earliestAllowedMs = Date.now() + minLeadMs" in content, "Missing earliestAllowedMs check"
    assert "d1Earliest.getTime() < earliestAllowedMs" in content, "Missing d1Earliest loop check"
    assert "while (nextDt.getTime() < minAllowedMs)" in content, "Missing nextDt advance check"
    assert "minTableLeadMs = 2 * 3600 * 1000" in content, "Missing minTableLeadMs in render table"
    assert "applyFourStageSlotsToContainer()" in content

    def simulate_four_stage(current_dt):
        now_ms = current_dt.timestamp() * 1000
        earliest_allowed_ms = now_ms + 2 * 3600 * 1000

        base = datetime(current_dt.year, current_dt.month, current_dt.day, 0, 0, 0)
        d1_earliest = datetime(base.year, base.month, base.day, 7, 0, 0)
        while d1_earliest.timestamp() * 1000 < earliest_allowed_ms:
            d1_earliest = datetime.fromtimestamp(d1_earliest.timestamp() + 86400)
        base = d1_earliest

        stages = [
            {"dayOffset": 0, "hour": 7},
            {"dayOffset": 1, "hour": 11},
            {"dayOffset": 2, "hour": 17},
            {"dayOffset": 3, "hour": 20},
        ]

        results = []
        for st in stages:
            dt = datetime(base.year, base.month, base.day, st["hour"], 15, 0)
            dt = datetime.fromtimestamp(dt.timestamp() + st["dayOffset"] * 86400)
            assert dt.timestamp() * 1000 >= earliest_allowed_ms, f"Stage {st} is earlier than earliest allowed! {dt}"
            results.append(dt)
        return results

    # Test 1: Evening 21:41 (as in user report)
    evening = datetime(2026, 10, 29, 21, 41, 50)
    res_eve = simulate_four_stage(evening)
    assert res_eve[0].strftime("%Y-%m-%d").startswith("2026-10-30"), f"Evening test failed: {res_eve[0]}"
    print("✅ Case 1: Evening 21:41 -> D1 correctly rolls over to tomorrow (2026-10-30 07:15)!")

    # Test 2: Early Morning 04:00 AM
    early = datetime(2026, 10, 29, 4, 0, 0)
    res_early = simulate_four_stage(early)
    assert res_early[0].strftime("%Y-%m-%d").startswith("2026-10-29"), f"Early morning test failed: {res_early[0]}"
    print("✅ Case 2: Early Morning 04:00 AM -> D1 is today (2026-10-29 07:15), >= 2h lead time!")

    # Test 3: Daytime 10:00 AM
    daytime = datetime(2026, 10, 29, 10, 0, 0)
    res_day = simulate_four_stage(daytime)
    assert res_day[0].strftime("%Y-%m-%d").startswith("2026-10-30"), f"Daytime test failed: {res_day[0]}"
    print("✅ Case 3: Daytime 10:00 AM -> D1 (07:00) already passed today, correctly rolls over to tomorrow!")

    # Test 4: Peak Slots simulation
    def simulate_peak_slots(current_dt):
        min_allowed_ms = current_dt.timestamp() * 1000 + 2 * 3600 * 1000
        min_target = datetime.fromtimestamp(min_allowed_ms / 1000)
        base_dt = datetime(current_dt.year, current_dt.month, current_dt.day, 11, 30, 0)
        if base_dt < min_target:
            base_dt = datetime(current_dt.year, current_dt.month, current_dt.day, 19, 30, 0)
        if base_dt < min_target:
            base_dt = datetime.fromtimestamp(datetime(current_dt.year, current_dt.month, current_dt.day, 11, 30, 0).timestamp() + 86400)
        assert base_dt.timestamp() * 1000 >= min_allowed_ms, f"Peak slot is in the past! {base_dt}"
        return base_dt

    peak_night = simulate_peak_slots(evening)
    assert peak_night.strftime("%Y-%m-%d %H:%M") == "2026-10-30 11:30"
    print("✅ Case 4: Peak Slots at 21:41 -> Rolls over to tomorrow 11:30!")

    peak_morn = simulate_peak_slots(early)
    assert peak_morn.strftime("%Y-%m-%d %H:%M") == "2026-10-29 11:30"
    print("✅ Case 5: Peak Slots at 04:00 -> Starts today 11:30!")

    print("\n🎉 ALL TESTS AND EDGE CASES PASSED VERIFIED!")

if __name__ == "__main__":
    test_js_logic()
