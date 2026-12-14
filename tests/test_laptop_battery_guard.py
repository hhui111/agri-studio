import importlib.util
import unittest
from pathlib import Path


SCRIPT = Path(__file__).parents[1] / "scripts" / "laptop_battery_guard.py"
SPEC = importlib.util.spec_from_file_location("laptop_battery_guard", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class BatteryGuardTests(unittest.TestCase):
    def test_low_battery_reassertion_is_not_silenced_for_hours(self) -> None:
        self.assertEqual(MODULE.REASSERT_SECONDS, 300)

    def test_parse_battery_percent(self) -> None:
        output = "Now drawing from 'AC Power'\n -InternalBattery-0\t70%; discharging;"
        self.assertEqual(MODULE.parse_battery_percent(output), 70)

    def test_desired_action_thresholds(self) -> None:
        self.assertEqual(MODULE.desired_action(24), "on")
        self.assertEqual(MODULE.desired_action(25), "on")
        self.assertIsNone(MODULE.desired_action(26))
        self.assertIsNone(MODULE.desired_action(79))
        self.assertEqual(MODULE.desired_action(80), "off")
        self.assertEqual(MODULE.desired_action(95), "off")

    def test_reassertion_window(self) -> None:
        now = 50_000
        self.assertTrue(MODULE.should_send("on", now, {}))
        state = {"last_action": "on", "last_action_at": now - 60}
        self.assertFalse(MODULE.should_send("on", now, state))
        state["last_action_at"] = now - MODULE.REASSERT_SECONDS
        self.assertTrue(MODULE.should_send("on", now, state))


if __name__ == "__main__":
    unittest.main()
