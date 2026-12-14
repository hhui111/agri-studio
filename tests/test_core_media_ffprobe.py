import unittest
from pathlib import Path
from unittest import mock

from core_media.ffprobe import probe_duration, resolve_bin
import api_video
import digital_human_compose
import photo_motion_fx
import video_daemon


class CoreMediaFfprobeTests(unittest.TestCase):
    def test_missing_file_uses_caller_default(self):
        missing = "/tmp/definitely-missing-media-8899.mp4"
        self.assertEqual(probe_duration(missing, default=0.0), 0.0)
        self.assertEqual(api_video.get_duration(missing), 5.0)
        self.assertEqual(digital_human_compose._probe_duration(missing), 0.0)
        self.assertEqual(photo_motion_fx._probe_duration(missing), 0.0)
        self.assertEqual(video_daemon.get_duration(Path(missing)), 15.0)

    def test_resolve_bin_returns_name_when_nothing_exists(self):
        self.assertEqual(resolve_bin("no-such-bin-xyz", ["/no/such/path"]), "/no/such/path")

    def test_api_video_still_exports_bins_and_resolve_alias(self):
        self.assertTrue(hasattr(api_video, "FFMPEG_BIN"))
        self.assertTrue(hasattr(api_video, "FFPROBE_BIN"))
        self.assertEqual(api_video._resolve_bin("no-such-bin-xyz", ["/no/such/path"]), "/no/such/path")

    def test_probe_duration_parses_stdout(self):
        fake = mock.Mock()
        fake.stdout = "12.5\n"
        with mock.patch("core_media.ffprobe.subprocess.run", return_value=fake):
            self.assertEqual(probe_duration("/any.mp4", default=0.0), 12.5)

    def test_zero_duration_is_kept_not_replaced(self):
        fake = mock.Mock()
        fake.stdout = "0\n"
        with mock.patch("core_media.ffprobe.subprocess.run", return_value=fake):
            self.assertEqual(probe_duration("/any.mp4", default=5.0), 0.0)


class AsrRagLearningInjectionTests(unittest.TestCase):
    def test_generate_scripts_injects_learning_block(self):
        import asr_rag_script

        rag = [{
            "score": 0.9,
            "text": "叶面肥兑水喷施",
            "metadata": {
                "author": "植语农场",
                "crop": "番茄",
                "region": "四川",
                "publish_date": "2026-01-01",
                "quality_avg": 8,
            },
        }]

        class FakeResp:
            def raise_for_status(self):
                return None

            def json(self):
                return {
                    "choices": [{
                        "message": {
                            "content": '[{"hook":"钩子","body":"正文动作剂量时机","cta":"关注","provenance":"植语农场","triplet":{"动作":"喷","剂量":"1","时机":"早"},"region_tag":"四川","compliance_check":{"合规":true,"问题":""}}]'
                        }
                    }]
                }

        captured = {}

        def fake_post(url, headers=None, json=None, timeout=None):
            captured["prompt"] = json["messages"][0]["content"]
            return FakeResp()

        with mock.patch.object(asr_rag_script, "search_rag", return_value=rag), \
             mock.patch.object(asr_rag_script, "_load_action_templates", return_value=[]), \
             mock.patch.object(asr_rag_script.httpx, "post", side_effect=fake_post), \
             mock.patch("asr_learning.build_prompt_injection", return_value="【避雷通则 · 测试注入】"):
            result = asr_rag_script.generate_scripts("叶面肥", region="四川", want_count=1)

        self.assertTrue(result.get("success"))
        self.assertIn("【避雷通则 · 测试注入】", captured["prompt"])
        self.assertTrue(result["scripts"][0]["compliance_check"]["合规"])


if __name__ == "__main__":
    unittest.main()
