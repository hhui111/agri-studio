import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import api_video_review


class VideoReviewActualScoreEvolutionTests(unittest.TestCase):
    def test_local_script_scores_are_content_sensitive(self):
        vague = api_video_review._local_script_review(
            "这类项目情况很多，相关问题要注意，具体情况具体分析，大家自己判断。",
            "谁在问这类项目",
        )
        grounded = api_video_review._local_script_review(
            "签字前先核对经营主体，再查看书面合同中的期限、违约责任和退出机制。"
            "具体以当地农业农村主管部门现行通知和现场核验为准。",
            "农业合同核验",
        )
        self.assertNotEqual(vague["score"], grounded["score"])
        self.assertIn("verifiability", grounded["dimensions"])
        self.assertGreater(grounded["score"], vague["score"])

    def test_every_review_writes_evolution_lesson(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            log = Path(tmpdir) / "evolution.jsonl"
            record = {
                "timestamp": 1,
                "review_id": "rv_test",
                "title": "测试视频",
                "platform": "douyin",
                "account_id": "1",
                "score": 76,
                "script": {
                    "score": 68,
                    "dimensions": {"authenticity": 6, "localization": 4, "length": 100},
                    "advice": ["明确地区"],
                },
                "visual": {"score": 92},
            }
            with patch.object(api_video_review, "EVOLUTION_LOG", log):
                api_video_review._feed_review_evolution_back(record, "测试口播")
            lesson = json.loads(log.read_text(encoding="utf-8").strip())
            self.assertEqual(lesson["actual_score"], 76)
            self.assertEqual(lesson["outcome"], "needs_improvement")
            self.assertEqual(lesson["weak_dimensions"][0]["dimension"], "localization")


if __name__ == "__main__":
    unittest.main()
