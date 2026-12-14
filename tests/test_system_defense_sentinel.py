#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_system_defense_sentinel.py
测试系统自卫防线：探针检测、哈希防篡改与自愈恢复闭环
"""
import unittest
import tempfile
import json
import shutil
from pathlib import Path
from unittest.mock import patch

from scripts import system_defense_sentinel as sds

class TestSystemDefenseSentinel(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.TemporaryDirectory()
        self.base_dir = Path(self.test_dir.name)
        self.orig_baseline_dir = sds.BASELINE_DIR
        self.orig_manifest_path = sds.MANIFEST_PATH
        sds.BASELINE_DIR = self.base_dir / "baseline"
        sds.MANIFEST_PATH = sds.BASELINE_DIR / "manifest.json"

    def tearDown(self):
        sds.BASELINE_DIR = self.orig_baseline_dir
        sds.MANIFEST_PATH = self.orig_manifest_path
        self.test_dir.cleanup()

    def test_audit_and_auto_heal(self):
        sds.BASELINE_DIR.mkdir(parents=True, exist_ok=True)
        live_file = self.base_dir / "live_config.yml"
        baseline_file = sds.BASELINE_DIR / "live_config.yml"

        content_orig = b"server_port: 8899\nstatus: healthy\n"
        live_file.write_bytes(content_orig)
        baseline_file.write_bytes(content_orig)

        manifest = {
            "updated_at": "2026-10-08T22:00:00Z",
            "files": {
                str(live_file): {
                    "baseline_rel": "live_config.yml",
                    "sha256": sds.calc_sha256(live_file),
                    "size": len(content_orig)
                }
            }
        }
        sds.MANIFEST_PATH.write_text(json.dumps(manifest), encoding="utf-8")

        # 1. 正常状态审计
        issues, healed = sds.audit_configs(auto_heal=False)
        self.assertEqual(len(issues), 0)
        self.assertEqual(len(healed), 0)

        # 2. 模拟配置被破坏（篡改或清空）
        live_file.write_bytes(b"corrupted content")
        issues, healed = sds.audit_configs(auto_heal=False)
        self.assertEqual(len(issues), 1)
        self.assertIn("Hash mismatch", issues[0])
        self.assertEqual(len(healed), 0)

        # 3. 触发自愈 (--heal)
        issues, healed = sds.audit_configs(auto_heal=True)
        self.assertEqual(len(issues), 1)
        self.assertEqual(len(healed), 1)
        self.assertEqual(live_file.read_bytes(), content_orig)

        # 4. 再次审计，确认完全恢复
        issues, healed = sds.audit_configs(auto_heal=False)
        self.assertEqual(len(issues), 0)

if __name__ == "__main__":
    unittest.main()
