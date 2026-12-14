import unittest

import api_ai_media_generation
import api_daily_ops


class TokenWasteGuardTests(unittest.TestCase):
    def test_negated_fatal_words_do_not_reject_image(self):
        safe_phrases = [
            "未出现畸形问题",
            "虽非畸形但完整手指未全部展示",
            "无残肢，无水印，未发现乱码",
            "并非同一张脸",
        ]
        for phrase in safe_phrases:
            with self.subTest(phrase=phrase):
                self.assertFalse(api_ai_media_generation._is_fatal_audit_issue(phrase))

    def test_real_fatal_words_still_reject_image(self):
        for phrase in ("手指出现畸形", "画面有乱码", "存在水印", "两人是同一张脸"):
            with self.subTest(phrase=phrase):
                self.assertTrue(api_ai_media_generation._is_fatal_audit_issue(phrase))

    def test_grok_browser_circuit_is_process_visible(self):
        api_daily_ops._GROK_BROWSER_CIRCUIT.clear()
        self.assertFalse(api_daily_ops._GROK_BROWSER_CIRCUIT.is_set())
        api_daily_ops._GROK_BROWSER_CIRCUIT.set()
        self.assertTrue(api_daily_ops._GROK_BROWSER_CIRCUIT.is_set())
        api_daily_ops._GROK_BROWSER_CIRCUIT.clear()

    def test_nonretryable_image_errors_trip_circuit(self):
        for error in (
            "400 InvalidSubscription",
            "401 Unauthorized",
            "QuotaExceeded",
            "InsufficientBalance",
        ):
            with self.subTest(error=error):
                self.assertTrue(api_daily_ops._is_nonretryable_image_error(error))
        self.assertFalse(api_daily_ops._is_nonretryable_image_error("视觉审计未通过"))


if __name__ == "__main__":
    unittest.main()
