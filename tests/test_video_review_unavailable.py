import json
import unittest
from unittest import mock

import api_intelligence
import api_video_eval
import api_video_review


VALID_RESULT = {
    "total_score": 86,
    "veto_reason": "",
    "dimensions": {},
    "advice": [],
    "answers_to_core_questions": {},
}


class VideoReviewUnavailableTests(unittest.TestCase):
    def setUp(self):
        api_video_review._REVIEW_CIRCUIT.update({"script": "", "visual": ""})
        self.local_only = mock.patch.dict("os.environ", {"VIDEO_REVIEW_LOCAL_ONLY": "0"})
        self.local_only.start()

    def tearDown(self):
        self.local_only.stop()

    def test_script_evaluation_retries_once_after_invalid_model_output(self):
        with mock.patch("call_doubao.call_doubao", side_effect=["not-json", json.dumps(VALID_RESULT)]) as call:
            result = api_video_eval.evaluate_video_script("有效农业脚本", "1", "douyin", "测试标题")

        self.assertEqual(call.call_count, 2)
        self.assertEqual(result["total_score"], 86)
        self.assertEqual(result["review_status"], "auto_pass")

    def test_model_outage_is_not_content_veto(self):
        with mock.patch("call_doubao.call_doubao", side_effect=RuntimeError("temporary timeout")):
            result = api_video_eval.evaluate_video_script("有效农业脚本", "1", "douyin", "测试标题")

        self.assertTrue(result["evaluation_unavailable"])
        self.assertEqual(result["veto_reason"], "")
        self.assertEqual(result["review_status"], "retry_required")

    def test_unavailable_script_review_is_held_without_one_vote_veto(self):
        unavailable = {
            "total_score": 0,
            "veto_reason": "",
            "evaluation_unavailable": True,
            "unavailable_reason": "大模型评审接口暂不可用",
        }
        with mock.patch.object(api_video_eval, "evaluate_video_script", return_value=unavailable):
            script = api_video_review._safe_call_script_eval("有效农业脚本", "1", "douyin", "测试标题")

        consolidated = api_intelligence.consolidate_5_layer_score(
            script,
            {"success": True, "score": 80, "veto": False, "skipped": True},
            platform="douyin",
        )

        self.assertFalse(script["veto"])
        self.assertTrue(script["unavailable"])
        self.assertFalse(consolidated["success"])
        self.assertTrue(consolidated["unavailable"])
        self.assertNotIn("一票否决", consolidated["reason"])

    def test_visual_auth_failure_is_fail_closed(self):
        visual = api_video_review._visual_auth_failure()
        consolidated = api_intelligence.consolidate_5_layer_score(
            {"success": True, "score": 92, "veto": False},
            visual,
            platform="douyin",
        )

        self.assertFalse(visual["success"])
        self.assertEqual(visual["score"], 0)
        self.assertTrue(visual["unavailable"])
        self.assertFalse(consolidated["success"])
        self.assertTrue(consolidated["unavailable"])
        self.assertIn("待人工复核", consolidated["reason"])

    def test_visual_infrastructure_failure_opens_circuit_and_uses_local_review(self):
        local_pass = {
            "success": True, "score": 92, "veto": False,
            "fallback": True, "zero_token": True, "reason": "本地成片技术终审通过",
        }
        with mock.patch("api_video.visual_quality_gatekeep", return_value={
            "success": False, "error": "HTTP 500 Total Strategic Fallback Failure",
        }) as remote, mock.patch.object(
            api_video_review, "_local_visual_review", return_value=local_pass
        ) as local:
            first = api_video_review._safe_call_visual_eval(mock.Mock())
            second = api_video_review._safe_call_visual_eval(mock.Mock())

        self.assertEqual(first, local_pass)
        self.assertEqual(second, local_pass)
        self.assertEqual(remote.call_count, 1)
        self.assertEqual(local.call_count, 2)
        self.assertTrue(api_video_review._review_circuit_reason("visual"))

    def test_script_circuit_skips_repeated_model_calls(self):
        unavailable = {
            "total_score": 0,
            "veto_reason": "",
            "evaluation_unavailable": True,
            "unavailable_reason": "HTTP 401 Unauthorized",
        }
        with mock.patch.object(api_video_eval, "evaluate_video_script", return_value=unavailable) as remote:
            first = api_video_review._safe_call_script_eval("这是一段足够长度的农业口播内容，重点说明现场核验条件以及风险边界。", "1", "douyin", "标题")
            second = api_video_review._safe_call_script_eval("这是一段足够长度的农业口播内容，重点说明现场核验条件以及风险边界。", "1", "douyin", "标题")

        self.assertEqual(remote.call_count, 1)
        self.assertTrue(first["fallback"])
        self.assertTrue(second["zero_token"])


if __name__ == "__main__":
    unittest.main()
