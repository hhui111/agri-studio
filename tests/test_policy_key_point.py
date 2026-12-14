import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import api_video


class PolicyKeyPointTests(unittest.TestCase):
    def test_land_transfer_stamp_is_actionable_conclusion(self):
        result = api_video.infer_policy_key_point(
            "土地流转签合同前，先把地类合同权属核清楚",
            "先核对权属、地类和合同退出条款",
            "#土地流转",
        )
        self.assertEqual("权属不清·先别签", result)

    def test_greenhouse_stamp_matches_scene_risk(self):
        result = api_video.infer_policy_key_point(
            "大棚项目先看这3点",
            "重点核验水源、电力、道路和棚体年限",
            "#农业项目",
        )
        self.assertEqual("水电路不清·先别租", result)

    def test_generic_ai_hook_is_replaced_by_real_conclusion(self):
        result = api_video.normalize_policy_key_point(
            "3分钟看懂能不能领",
            title="农业项目能不能做",
            copywriting="先核验投入来源、合同边界和退出方式",
            topic="#农业项目",
        )
        self.assertEqual("三项没核清·先别投", result)

    def test_stamp_is_short_enough_for_single_line_seal(self):
        result = api_video.normalize_policy_key_point(
            "这是一个特别特别长而且没有明确判断价值的结论印章内容",
            title="种植项目别盲目跟风",
            copywriting="先算投入和销售渠道",
        )
        self.assertLessEqual(len(result), 16)


if __name__ == "__main__":
    unittest.main()
