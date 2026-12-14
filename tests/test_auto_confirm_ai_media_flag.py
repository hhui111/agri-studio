#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试每日自动运行勾选后自动确认AI素材配置逻辑。"""
import unittest
from unittest.mock import patch
import api_content_loop


class TestAutoConfirmAiMediaFlag(unittest.TestCase):
    def test_default_config_require_ai_media_confirmation_is_false(self):
        self.assertFalse(api_content_loop.DEFAULT_CONFIG.get("require_ai_media_confirmation"))

    def test_save_config_forces_false_when_enabled(self):
        # 1. enabled = True 时，无论 patch 为何，强制 require_ai_media_confirmation = False
        res = api_content_loop.save_config({
            "enabled": True,
            "require_ai_media_confirmation": True,  # 传入 True 也应被覆盖为 False
        })
        self.assertTrue(res.get("success"))
        self.assertFalse(res["config"].get("require_ai_media_confirmation"))

    def test_save_config_honors_explicit_patch_when_disabled(self):
        # 2. enabled = False 时，允许显式自定义
        res = api_content_loop.save_config({
            "enabled": False,
            "require_ai_media_confirmation": True,
        })
        self.assertTrue(res.get("success"))
        self.assertTrue(res["config"].get("require_ai_media_confirmation"))

        # 3. 再次勾选 enabled = True，自动收敛为 False
        res2 = api_content_loop.save_config({
            "enabled": True,
        })
        self.assertTrue(res2.get("success"))
        self.assertFalse(res2["config"].get("require_ai_media_confirmation"))

    def test_path_config_in_run_cycle_sets_false(self):
        cfg = api_content_loop.load_config()
        self.assertFalse(cfg.get("require_ai_media_confirmation"))


if __name__ == "__main__":
    unittest.main()
