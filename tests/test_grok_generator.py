import base64
import inspect
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from grok_generator import (
    find_scene_image,
    parse_best_candidate_index,
    resolve_grok_browser_executable,
    run_grok_automation,
    save_data_url,
)


class GrokGeneratorDataUrlTests(unittest.TestCase):
    def test_saves_base64_data_url(self):
        payload = b"grok-generated-media"
        source = "data:image/jpeg;base64," + base64.b64encode(payload).decode("ascii")

        with tempfile.TemporaryDirectory() as tmp_dir:
            target = Path(tmp_dir) / "scene.jpg"
            written = save_data_url(source, target)

            self.assertEqual(written, len(payload))
            self.assertEqual(target.read_bytes(), payload)

    def test_rejects_malformed_or_non_base64_data_url(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            target = Path(tmp_dir) / "scene.jpg"
            self.assertEqual(save_data_url("https://example.com/a.jpg", target), 0)
            self.assertEqual(save_data_url("data:image/jpeg,plain-text", target), 0)
            self.assertFalse(target.exists())

    def test_prefers_ai_selected_scene_image_over_candidates(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            output_dir = Path(tmp_dir)
            candidate = output_dir / "scene_01_candidate_4.jpg"
            selected = output_dir / "scene_01_selected.jpg"
            candidate.write_bytes(b"candidate")
            selected.write_bytes(b"selected")

            self.assertEqual(find_scene_image(output_dir, 1), selected)

    def test_parses_vlm_candidate_choice_with_one_based_index(self):
        content = '{"best_index": 3, "reason": "主体和番茄温室最贴合"}'
        self.assertEqual(parse_best_candidate_index(content, 4), 2)

    def test_rejects_invalid_candidate_choice(self):
        self.assertIsNone(parse_best_candidate_index('{"best_index": 5}', 4))
        self.assertIsNone(parse_best_candidate_index('not-json', 4))

    def test_browser_executable_honors_valid_override(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            executable = Path(tmp_dir) / "chrome"
            executable.write_text("#!/bin/sh\n", "utf-8")
            executable.chmod(0o755)
            with patch.dict(os.environ, {"GROK_BROWSER_EXECUTABLE": str(executable)}):
                self.assertEqual(resolve_grok_browser_executable(), str(executable))

    def test_browser_executable_rejects_invalid_override(self):
        with patch.dict(os.environ, {"GROK_BROWSER_EXECUTABLE": "/missing/grok-browser"}):
            with self.assertRaisesRegex(RuntimeError, "不可执行"):
                resolve_grok_browser_executable()

    def test_setting_detection_uses_aria_checked_not_hover_class(self):
        source = inspect.getsource(run_grok_automation)
        self.assertIn("ariaChecked !== null", source)
        self.assertNotIn("cls.includes('text-primary')", source)

    def test_generator_closes_promptly_after_auto_download(self):
        source = inspect.getsource(run_grok_automation)
        self.assertNotIn("await asyncio.sleep(60)", source)
        self.assertIn('raise RuntimeError("未能确认 Grok 视频 720p/10s 设置")', source)
        self.assertIn("await reset_imagine_home(page", source)
        self.assertIn("select_best_scene_candidate", source)
        self.assertIn("已有有效视频", source)
        self.assertIn("跳过并续跑下一分镜", source)

    def test_asr_backend_requires_real_mp4_outputs(self):
        backend = (Path(__file__).parents[1] / "agri_studio.py").read_text("utf-8")
        media_backend = (Path(__file__).parents[1] / "api_matrix_publish.py").read_text("utf-8")
        self.assertIn('(out_dir / "DONE").unlink(missing_ok=True)', backend)
        self.assertIn('DONE").write_text("failed_grok_video")', backend)
        self.assertIn('DONE").write_text("failed_no_prompts")', backend)
        self.assertIn("len(valid_videos) < expected_videos", backend)
        self.assertNotIn("for idx in range(1, 4):\n                        vid_dir", backend)
        self.assertIn('home / "csMVP" / "output"', media_backend)
        self.assertIn("_resume_incomplete_asr_media_on_boot", backend)


if __name__ == "__main__":
    unittest.main()
