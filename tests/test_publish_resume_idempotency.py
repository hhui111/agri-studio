import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import api_browser_publish
import api_matrix_publish


class PublishResumeIdempotencyTests(unittest.TestCase):
    def test_successful_video_account_pair_is_detected_after_refresh(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            video = Path(tmpdir) / "video.mp4"
            video.write_bytes(b"video")
            log = Path(tmpdir) / "records.jsonl"
            log.write_text(json.dumps({
                "platform": "wechat",
                "slot": "2",
                "video_path": str(video),
                "success": True,
            }, ensure_ascii=False) + "\n", encoding="utf-8")
            with patch.object(api_browser_publish, "BROWSER_PUBLISH_LOG", log):
                self.assertTrue(api_browser_publish.has_successful_publish(
                    "wechat_channels", "2", str(video)
                ))
                self.assertFalse(api_browser_publish.has_successful_publish(
                    "wechat_channels", "3", str(video)
                ))

    def test_backend_skips_already_published_bound_account(self):
        account = {
            "id": "acc_wechat_2",
            "platform": "wechat_channels",
            "slot": "2",
            "nickname": "视频号2",
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            video = Path(tmpdir) / "video.mp4"
            video.write_bytes(b"video")
            with patch.object(api_matrix_publish, "_read_json", return_value=[account]), \
                 patch.object(api_matrix_publish, "_log"), \
                 patch.object(api_matrix_publish, "_gemini_visual_audit_video", return_value=(True, "ok")), \
                 patch.object(api_matrix_publish, "_stale_review_for_video", return_value=""), \
                 patch("api_browser_publish.is_engine_ready", return_value=True), \
                 patch("api_browser_publish.has_successful_publish", return_value=True), \
                 patch("api_browser_publish.publish_video") as publish:
                result = api_matrix_publish.browser_publish_video(
                    str(video), "测试视频", account_ids=[account["id"]],
                    confirmed_account_name="视频号2",
                )
        self.assertTrue(result["success"])
        self.assertTrue(result["results"][0]["already_published"])
        publish.assert_not_called()


if __name__ == "__main__":
    unittest.main()
