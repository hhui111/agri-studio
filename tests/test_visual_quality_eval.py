import json
import os
import unittest
from unittest.mock import patch

import api_intelligence


class _FakeResponse:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self):
        return json.dumps({
            "choices": [{
                "message": {
                    "content": json.dumps({
                        "score": 86,
                        "details": {"visual_quality": 86},
                        "veto_triggered": False,
                        "reason": "画面正常",
                    }, ensure_ascii=False)
                }
            }]
        }, ensure_ascii=False).encode("utf-8")


class VisualQualityEvalTests(unittest.TestCase):
    def test_visual_eval_uses_llm_chain(self):
        with patch("llm_router.complete_vision", return_value={
            "success": True,
            "text": json.dumps({
                "score": 86,
                "details": {"visual_quality": 86},
                "veto_triggered": False,
                "reason": "画面正常",
            }, ensure_ascii=False),
            "provider": "cliapi",
            "model": "gemini-3-flash",
        }):
            result = api_intelligence.evaluate_visual_quality(["ZmFrZS1pbWFnZQ=="], "测试脚本")

        self.assertTrue(result["success"])
        self.assertEqual(86, result["score"])
        self.assertEqual("gemini-3-flash", result["model"])


if __name__ == "__main__":
    unittest.main()
