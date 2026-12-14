import os
import socket
import unittest
from pathlib import Path
from unittest import mock

import call_doubao


class PrimaryLlmRoutingTests(unittest.TestCase):
    def test_core_video_pipeline_has_no_deepseek_import(self):
        root = Path(__file__).resolve().parents[1]
        for name in (
            "api_daily_ops.py", "api_video_eval.py", "api_video_review.py",
            "api_matrix_publish.py", "api_video.py", "api_agri.py",
        ):
            text = (root / name).read_text(encoding="utf-8")
            self.assertNotIn("from call_deepseek import", text, name)

    def test_startup_uses_correct_pool_port_but_disables_broken_pool(self):
        root = Path(__file__).resolve().parents[1]
        text = (root / "start_8899.sh").read_text(encoding="utf-8")
        self.assertIn("127.0.0.1:18889/v1/chat/completions", text)
        self.assertIn('ARK_POOL_ENABLED="${ARK_POOL_ENABLED:-0}"', text)
        self.assertIn('VIDEO_REVIEW_LOCAL_ONLY="${VIDEO_REVIEW_LOCAL_ONLY:-1}"', text)
        self.assertIn('MATRIX_ADVISORY_DISABLE="${MATRIX_ADVISORY_DISABLE:-1}"', text)

    def test_disabled_pool_is_not_called(self):
        with mock.patch.dict(os.environ, {
            "ARK_POOL_ENABLED": "0",
            "ARK_POOL_URL": "http://127.0.0.1:18889/v1/chat/completions",
            "ARK_CODING_BASE_URL": "http://127.0.0.1:9/v1",
            "ARK_API_KEY": "test",
        }, clear=False), mock.patch.object(socket, "create_connection") as pool_probe, \
             mock.patch("llm_router.complete", return_value={"success": False, "text": "", "error": "三级链均不可用"}):
            result = call_doubao.call_doubao("测试")
        addresses = [call.args[0] for call in pool_probe.call_args_list if call.args]
        self.assertNotIn(("127.0.0.1", 18889), addresses)
        self.assertIn("模型调用失败", result)

    def test_startup_passes_cliapi_ollama_google_keys(self):
        root = Path(__file__).resolve().parents[1]
        text = (root / "start_8899.sh").read_text(encoding="utf-8")
        self.assertIn("CLIPROXYAPI_KEY", text)
        self.assertIn("OLLAMA_CLOUD_KEYS", text)
        self.assertIn("GEMINI_KEYS", text)
        self.assertIn("CLI API → Ollama Cloud → Google AI Studio", text)


if __name__ == "__main__":
    unittest.main()
