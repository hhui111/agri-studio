import io
import json
import unittest
from unittest.mock import patch
import urllib.error

import llm_router


class _Resp:
    def __init__(self, payload, status=200):
        self.status = status
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self):
        return json.dumps(self._payload).encode("utf-8")


class LlmRouterTests(unittest.TestCase):
    def _providers(self):
        return {
            "cliapi": {
                "base_url": "http://127.0.0.1:8317/v1",
                "api_keys": ["cli-key"],
                "models": ["gemini-3-flash"],
            },
            "ollama_cloud": {
                "endpoint": "https://ollama.com/api/chat",
                "api_keys": ["ollama-key"],
                "models": ["gemma4:31b"],
            },
            "google_ai_studio": {
                "endpoint": "https://generativelanguage.googleapis.com/v1beta/models/",
                "api_keys": ["google-key"],
                "models": ["gemini-2.5-flash"],
            },
        }

    def test_cliapi_is_first_success(self):
        with patch.object(llm_router, "load_providers", return_value=self._providers()), \
             patch("llm_router.urllib.request.urlopen", return_value=_Resp({
                 "choices": [{"message": {"content": "来自CLI"}}]
             })) as call:
            result = llm_router.complete("测试")
        self.assertTrue(result["success"])
        self.assertEqual("cliapi", result["provider"])
        self.assertEqual("gemini-3-flash", result["model"])
        self.assertEqual("来自CLI", result["text"])
        self.assertEqual(1, call.call_count)
        self.assertTrue(call.call_args.args[0].full_url.startswith("http://127.0.0.1:8317/v1/chat/completions"))
        self.assertNotIn("cli-key", json.dumps(result))

    def test_falls_back_cli_to_ollama_to_google(self):
        cli_err = urllib.error.HTTPError("http://127.0.0.1:8317/v1/chat/completions", 429, "limited", {}, io.BytesIO(b"limited"))
        ollama_err = urllib.error.HTTPError("https://ollama.com/api/chat", 429, "limited", {}, io.BytesIO(b"limited"))
        google_ok = _Resp({
            "candidates": [{"content": {"parts": [{"text": "来自Google"}]}}]
        })
        with patch.object(llm_router, "load_providers", return_value=self._providers()), \
             patch("llm_router.urllib.request.urlopen", side_effect=[cli_err, ollama_err, google_ok]) as call:
            result = llm_router.complete("测试")
        self.assertTrue(result["success"])
        self.assertEqual("google_ai_studio", result["provider"])
        self.assertEqual("来自Google", result["text"])
        self.assertEqual(3, call.call_count)
        self.assertTrue(call.call_args_list[1].args[0].full_url.startswith("https://ollama.com/api/chat"))
        self.assertIn("generativelanguage.googleapis.com", call.call_args_list[2].args[0].full_url)

    def test_embed_uses_google_not_doubao(self):
        payload = {"embedding": {"values": [0.1, 0.2, 0.3]}}
        with patch.object(llm_router, "EMBED_BACKEND", "google"), \
             patch.object(llm_router, "load_providers", return_value=self._providers()), \
             patch("llm_router.urllib.request.urlopen", return_value=_Resp(payload)) as call:
            result = llm_router.embed("土地流转")
        self.assertTrue(result["success"])
        self.assertEqual(3, result["dim"])
        self.assertEqual("cliapi", result["provider"])
        self.assertIn("embedContent", call.call_args.args[0].full_url)
        self.assertNotIn("doubao", call.call_args.args[0].full_url)

    def test_embed_ollama_backend_uses_local_endpoint(self):
        payload = {"embeddings": [[0.1, 0.2, 0.3, 0.4]]}
        with patch.object(llm_router, "EMBED_BACKEND", "ollama"), \
             patch("llm_router.urllib.request.urlopen", return_value=_Resp(payload)) as call:
            result = llm_router.embed("土地流转")
        self.assertTrue(result["success"])
        self.assertEqual(4, result["dim"])
        self.assertEqual("ollama", result["provider"])
        self.assertEqual(llm_router.OLLAMA_EMBED_MODEL, result["model"])
        self.assertEqual(llm_router.OLLAMA_EMBED_URL, call.call_args.args[0].full_url)

    def test_embed_ollama_failure_does_not_fall_back_to_google(self):
        with patch.object(llm_router, "EMBED_BACKEND", "ollama"), \
             patch("llm_router.urllib.request.urlopen", side_effect=OSError("connection refused")) as call:
            result = llm_router.embed("土地流转")
        self.assertFalse(result["success"])
        self.assertIsNone(result["embedding"])
        self.assertEqual(1, call.call_count)

    def test_writing_uses_gemini4_and_caps_output(self):
        with patch.object(llm_router, "load_providers", return_value=self._providers()), \
             patch("llm_router.urllib.request.urlopen", return_value=_Resp({
                 "choices": [{"message": {"content": "<think>草稿</think>青白江这块地先看水路。"}}]
             })) as call:
            result = llm_router.complete_writing("写一条口播", max_tokens=999999, json_mode=True)
        self.assertTrue(result["success"])
        self.assertEqual("gemini-3.8-flash-tiered", result["model"])
        self.assertEqual("medium", result["thinking_level"])
        self.assertEqual("青白江这块地先看水路。", result["text"])
        self.assertEqual(1, call.call_count)
        body = json.loads(call.call_args.args[0].data.decode("utf-8"))
        self.assertEqual("gemini-3.8-flash-tiered", body["model"])
        self.assertEqual(llm_router.WRITING_HARD_CAP, body["max_tokens"])
        self.assertNotIn("temperature", body)
        self.assertEqual("json_object", body["response_format"]["type"])
        self.assertEqual(["gemini-3.8-flash-tiered"], llm_router.CLI_MODELS)

    def test_writing_does_not_fall_back_to_flash(self):
        cli_err = urllib.error.HTTPError(
            "http://127.0.0.1:8317/v1/chat/completions", 429, "limited", {}, io.BytesIO(b"limited")
        )
        with patch.object(llm_router, "load_providers", return_value=self._providers()), \
             patch("llm_router.urllib.request.urlopen", side_effect=cli_err) as call:
            result = llm_router.complete_writing("写剧本")
        self.assertFalse(result["success"])
        self.assertEqual("gemini-3.8-flash-tiered", result["model"])
        self.assertEqual("", result["text"])
        self.assertEqual(1, call.call_count)

    def test_status_does_not_echo_secrets(self):
        dumped = json.dumps(llm_router.status())
        self.assertNotIn("AQ.", dumped)
        self.assertIn("cliapi", dumped)
        self.assertIn("ollama_cloud", dumped)
        self.assertIn("google_ai_studio", dumped)


if __name__ == "__main__":
    unittest.main()
