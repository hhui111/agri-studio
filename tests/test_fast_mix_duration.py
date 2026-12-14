import unittest

import api_matrix_publish


class FastMixDurationTests(unittest.TestCase):
    def test_runtime_profile_prioritizes_content_time(self):
        profile = api_matrix_publish._fast_mix_runtime_profile()

        self.assertEqual(profile["cover_duration_sec"], 1.8)
        self.assertEqual(profile["inline_cta_seconds"], 0.0)
        self.assertTrue(profile["show_ending"])
        self.assertEqual(profile["ending_duration_sec"], 1.5)
        self.assertEqual(profile["tts_speed_boost_pct"], 15)

    def test_default_voiceover_preserves_the_complete_manual_script(self):
        source = "。".join(f"第{i}句农业信息用于验证口播时长和字幕节奏" for i in range(20))

        voiceover = api_matrix_publish._publish_voiceover_text(source)

        self.assertEqual(voiceover, source + "。")
        self.assertGreater(len(voiceover), 106)
        self.assertTrue(voiceover.endswith("。"))

    def test_explicit_voiceover_budget_can_still_shorten_generated_scripts(self):
        source = "。".join(f"第{i}句农业信息用于验证口播时长和字幕节奏" for i in range(20))

        voiceover = api_matrix_publish._publish_voiceover_text(source, max_chars=105)

        self.assertLessEqual(len(voiceover), 106)
        self.assertTrue(voiceover.endswith("。"))

    def test_risky_fertilizer_rewrite_is_safe_and_concise(self):
        rows, error = api_matrix_publish._normalize_fast_mix_rows([{
            "title": "别瞎买进口叶面肥！三块钱配出黄金增产肥",
            "copywriting": (
                "大家别再盲目花大价钱追进口叶面肥。"
                "五十克磷酸二氢钾加三十克尿素兑水三十斤。"
                "赶紧点赞收藏。"
            ),
        }])

        self.assertEqual(error, "")
        rewritten = rows[0]["copywriting"]
        self.assertLessEqual(len(rewritten), 100)
        self.assertIn("小范围试喷", rewritten)
        self.assertNotIn("三块钱", rewritten)
        self.assertNotIn("黄金增产肥", rewritten)


if __name__ == "__main__":
    unittest.main()
