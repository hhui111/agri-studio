#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""语音配置回归测试：豆包 TTS 2.0 不再接入混剪口播音色库。"""

import unittest

import api_matrix_publish
import api_video
import api_voice_roles


class SpeechConfigTests(unittest.TestCase):
    def test_legacy_speech_config_keeps_doubao_status_readonly(self):
        cfg = api_video.doubao_speech_config_status()
        self.assertTrue(cfg["success"])
        self.assertEqual(cfg["tts"]["model"], "doubao-seed-tts-2.0")
        self.assertEqual(cfg["tts"]["resource_id"], "seed-tts-2.0")
        self.assertEqual(cfg["tts"]["engine"], "auto")
        self.assertIn("未接入混剪口播音色库", cfg["asr"]["note"])
        self.assertNotIn("config_file", cfg["tts"])

    def test_matrix_state_no_longer_exposes_doubao_speech_config(self):
        state = api_matrix_publish.list_state()
        self.assertTrue(state["success"])
        self.assertNotIn("speech_config", state)
        roles = state["voice_roles"]
        self.assertGreaterEqual(len(roles), 20)
        self.assertFalse(any("tts_model" in role for role in roles))
        self.assertFalse(any("tts_resource_id" in role for role in roles))

    def test_voice_roles_return_original_edge_and_sovits_metadata(self):
        role = api_voice_roles.get_voice_role("mandarin_female_host")
        self.assertEqual(role["edge_voice"], "zh-CN-XiaoxiaoNeural")
        self.assertNotIn("tts_engine", role)
        self.assertNotIn("tts_provider", role)
        self.assertNotIn("tts_model", role)
        self.assertNotIn("tts_resource_id", role)

    def test_speech_config_does_not_expose_secret_values(self):
        cfg = api_video.doubao_speech_config_status()
        payload = str(cfg)
        self.assertNotIn("Bearer ", payload)
        self.assertNotIn("api_key", payload.lower())
        self.assertNotIn("token", payload.lower())


if __name__ == "__main__":
    unittest.main()
