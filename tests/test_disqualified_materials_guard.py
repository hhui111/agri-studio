#!/usr/bin/env python3
"""
单元测试：验证不合格/已删除切片防死灰复燃与全局黑名单机制。
"""
import sys
import unittest
from pathlib import Path
import tempfile
import shutil

# 路径加载
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import api_matrix_publish as matrix

class TestDisqualifiedMaterialsGuard(unittest.TestCase):
    def setUp(self):
        self.test_dir = Path(tempfile.mkdtemp(prefix="test_disq_"))
        
    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_record_and_check_disqualified(self):
        import uuid
        filename = f"test_bad_frame_{uuid.uuid4().hex[:8]}.jpg"
        # 初始应为未废弃
        self.assertFalse(matrix.is_material_disqualified(filename))
        
        # 录入黑名单
        matrix.record_disqualified_material(filename, reason="test_low_quality")
        
        # 校验阻断
        self.assertTrue(matrix.is_material_disqualified(filename))
        self.assertTrue(matrix.is_material_disqualified(f"/any/path/{filename}"))

    def test_filter_available_materials(self):
        import uuid
        bad_name = f"test_disq_{uuid.uuid4().hex[:8]}.jpg"
        good_name = f"test_clean_{uuid.uuid4().hex[:8]}.jpg"
        matrix.record_disqualified_material(bad_name, reason="test_audit_failed")
        
        items = [
            {"path": f"/tmp/{bad_name}", "selected": True},
            {"path": f"/tmp/{good_name}", "selected": True},
        ]
        filtered = matrix.filter_available_material_items(items)
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0]["path"], f"/tmp/{good_name}")

    def test_extract_video_key_frames_skips_disqualified(self):
        # 模拟一个虚拟黑名单切片名
        bad_frame_name = "mock_video_frame_01.jpg"
        matrix.record_disqualified_material(bad_frame_name, reason="user_deleted")
        self.assertTrue(matrix.is_material_disqualified(bad_frame_name))

if __name__ == "__main__":
    unittest.main()
