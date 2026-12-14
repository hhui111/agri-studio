import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import api_matrix_publish


class FastMixReviewRerunTests(unittest.TestCase):
    def test_only_local_technical_failure_is_rerenderable(self):
        result = {
            "results": [
                {
                    "publish_eligible": False,
                    "review": {"visual": {"fallback": True, "reason": "检测到1段持续黑帧"}},
                },
                {
                    "publish_eligible": False,
                    "review": {"visual": {"fallback": False, "reason": "人物手指畸形"}},
                },
                {
                    "publish_eligible": False,
                    "review": {"visual": {"fallback": True, "reason": "本地终审通过，但脚本过短"}},
                },
            ]
        }
        failures = api_matrix_publish._local_technical_failures(result)
        self.assertEqual(1, len(failures))
        self.assertEqual(0, failures[0]["result_index"])

    def test_rerun_updates_mix_job_result_and_uses_original_script(self):
        with tempfile.TemporaryDirectory() as td:
            jobs_file = Path(td) / "mix_jobs.json"
            jobs_file.write_text(json.dumps({
                "job_test": {
                    "id": "job_test",
                    "status": "completed",
                    "result": {
                        "results": [{
                            "title": "户口迁城，老家宅基地还保得住吗",
                            "description": "这是原始口播文案。",
                            "video_path": "/tmp/test.mp4",
                            "target_account_id": "1",
                            "review_required": True,
                            "review": {"review_id": "rv_old"},
                        }]
                    },
                }
            }, ensure_ascii=False), encoding="utf-8")

            new_review = {
                "review_id": "rv_new",
                "success": True,
                "score": 88,
                "status": "✅ 评审通过 (88分)",
                "consolidated": {"success": True, "score": 88, "reason": "通过"},
            }
            with patch.object(api_matrix_publish, "MIX_JOBS_FILE", jobs_file), \
                 patch("api_video_review.review_final_video", return_value=new_review) as mocked_review:
                result = api_matrix_publish.rerun_mix_result_review("job_test", 0)

            self.assertTrue(result["success"])
            mocked_review.assert_called_once()
            self.assertEqual(mocked_review.call_args.kwargs["script_text"], "这是原始口播文案。")
            saved = json.loads(jobs_file.read_text(encoding="utf-8"))
            item = saved["job_test"]["result"]["results"][0]
            self.assertEqual(item["review"]["review_id"], "rv_new")
            self.assertTrue(item["publish_eligible"])
            self.assertFalse(item["review_required"])

    def test_fast_mix_ui_has_visible_refresh_and_per_video_rerun(self):
        root = Path(__file__).resolve().parents[1]
        html = (root / "web/tabs/ai_fast_mix.html").read_text(encoding="utf-8")
        js = (root / "web/static/js/tabs/matrix_publish.js").read_text(encoding="utf-8")
        self.assertIn('onclick="fastMixLoadPublishSummary(this)"', html)
        self.assertIn("刷新任务", html)
        self.assertIn('data-action="rerun-review"', js)
        self.assertIn("matrix_rerun_result_review", js)
        self.assertIn("fastMixRenderLatestCompletedJob();", js)
        self.assertIn("function fastMixRenderLatestCompletedJob()", js)


if __name__ == "__main__":
    unittest.main()
