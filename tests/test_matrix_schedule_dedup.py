# -*- coding: utf-8 -*-
"""Unit tests for matrix publishing same-platform deduplication."""
import sys
import unittest
from unittest import mock
import tempfile
import shutil
import json
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent
if str(STUDIO_ROOT) not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT))

import api_matrix_publish


class TestMatrixScheduleDedup(unittest.TestCase):
    def setUp(self):
        self.test_dir = Path(tempfile.mkdtemp(prefix="test_dedup_"))
        self.orig_tasks_file = api_matrix_publish.TASKS_FILE
        self.orig_accounts_file = api_matrix_publish.ACCOUNTS_FILE
        self.test_tasks_file = self.test_dir / "tasks.json"
        self.test_accounts_file = self.test_dir / "accounts.json"
        api_matrix_publish.TASKS_FILE = self.test_tasks_file
        api_matrix_publish.ACCOUNTS_FILE = self.test_accounts_file

        self.mock_accounts = [
            {"id": "dy_1", "nickname": "抖音1号", "platform": "douyin", "slot": "1"},
            {"id": "dy_2", "nickname": "抖音2号", "platform": "douyin", "slot": "2"},
            {"id": "wx_1", "nickname": "视频号1号", "platform": "wechat", "slot": "1"},
            {"id": "wx_2", "nickname": "视频号2号", "platform": "wechat", "slot": "2"},
        ]
        self.test_accounts_file.write_text(json.dumps(self.mock_accounts, ensure_ascii=False), encoding="utf-8")
        self.test_tasks_file.write_text("[]", encoding="utf-8")

        # Create dummy video files
        self.video_files = []
        for i in range(4):
            v_file = self.test_dir / f"video_{i+1}.mp4"
            v_file.write_bytes(f"dummy-video-bytes-{i+1}".encode("utf-8"))
            self.video_files.append(v_file)

    def tearDown(self):
        api_matrix_publish.TASKS_FILE = self.orig_tasks_file
        api_matrix_publish.ACCOUNTS_FILE = self.orig_accounts_file
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_norm_platform(self):
        """测试平台名称归一化"""
        self.assertEqual(api_matrix_publish._norm_platform("douyin"), "douyin")
        self.assertEqual(api_matrix_publish._norm_platform("DY_account"), "douyin")
        self.assertEqual(api_matrix_publish._norm_platform("抖音官方"), "douyin")
        self.assertEqual(api_matrix_publish._norm_platform("wechat"), "wechat")
        self.assertEqual(api_matrix_publish._norm_platform("wechat_channels"), "wechat")
        self.assertEqual(api_matrix_publish._norm_platform("微信视频号"), "wechat")
        self.assertEqual(api_matrix_publish._norm_platform("kuaishou"), "kuaishou")

    def test_task_plan_rejects_same_video_to_same_platform(self):
        """测试用户传入排期计划时，严禁同一视频发布到同一平台的多个账号"""
        task_plan = [
            {
                "video_path": str(self.video_files[0]),
                "media_id": "test_mid_1",
                "title": "测试成片1",
                "account_id": "dy_1",
                "platform": "douyin",
                "publish_time": "2026-10-30 10:00:00"
            },
            {
                "video_path": str(self.video_files[0]),  # 相同的视频
                "media_id": "test_mid_1",
                "title": "测试成片1",
                "account_id": "dy_2",                  # 相同的平台（抖音2号）
                "platform": "douyin",
                "publish_time": "2026-10-31 10:00:00"
            }
        ]

        res = api_matrix_publish.create_direct_publish_tasks(
            account_ids=["dy_1", "dy_2"],
            task_plan=task_plan,
            allow_published=True
        )
        self.assertFalse(res.get("success"), "同平台分配相同视频必须被风控拦截！")
        self.assertIn("风控拦截", res.get("error", ""))
        self.assertIn("不能发布到同一平台", res.get("error", ""))

    def test_task_plan_allows_cross_platform(self):
        """测试不同平台（如抖音+视频号）允许发布同一部成片"""
        task_plan = [
            {
                "video_path": str(self.video_files[0]),
                "media_id": "test_mid_1",
                "title": "测试成片1",
                "account_id": "dy_1",
                "platform": "douyin",
                "publish_time": "2026-10-30 10:00:00"
            },
            {
                "video_path": str(self.video_files[0]),  # 相同的视频
                "media_id": "test_mid_1",
                "title": "测试成片1",
                "account_id": "wx_1",                  # 不同的平台（视频号1号）
                "platform": "wechat",
                "publish_time": "2026-10-30 10:00:00"
            }
        ]

        res = api_matrix_publish.create_direct_publish_tasks(
            account_ids=["dy_1", "wx_1"],
            task_plan=task_plan,
            allow_published=True
        )
        self.assertTrue(res.get("success"), f"跨平台发布相同视频应放行，却报错: {res.get('error')}")
        tasks = json.loads(self.test_tasks_file.read_text(encoding="utf-8"))
        self.assertEqual(len(tasks), 2)

    def test_fallback_mode_staggers_same_platform_accounts(self):
        """测试直接批量发布时（4部视频 × 2个同平台抖音号），每部视频只分配1个账号（共4个任务）"""
        videos = [
            {"video_path": str(vf), "title": f"成片_{i+1}", "media_id": f"m_{i+1}"}
            for i, vf in enumerate(self.video_files)
        ]

        res = api_matrix_publish.create_direct_publish_tasks(
            account_ids=["dy_1", "dy_2"],
            videos=videos,
            allow_published=True
        )
        self.assertTrue(res.get("success"), f"创建失败: {res.get('error')}")
        self.assertEqual(res.get("created_count"), 4, "4部视频在同平台2个账号间轮换分配，总任务数应为4")

        tasks = json.loads(self.test_tasks_file.read_text(encoding="utf-8"))
        self.assertEqual(len(tasks), 4)

        # 验证每个视频在抖音上只出现一次
        video_to_accs = {}
        for t in tasks:
            v_path = t["video_path"]
            acc = t["account_id"]
            video_to_accs.setdefault(v_path, []).append(acc)

        for v_path, accs in video_to_accs.items():
            self.assertEqual(len(accs), 1, f"视频 {v_path} 在抖音被分配了多次: {accs}")

        # 验证两个账号都分到了任务（各2部）
        dy1_count = sum(1 for t in tasks if t["account_id"] == "dy_1")
        dy2_count = sum(1 for t in tasks if t["account_id"] == "dy_2")
        self.assertEqual(dy1_count, 2)
        self.assertEqual(dy2_count, 2)

    def test_create_publish_tasks_single_video_dedup(self):
        """测试单视频发布接口多选同平台账号时自动去重"""
        video_item = {
            "title": "单视频测试",
            "media_id": "mock_mid_single",
            "video_path": str(self.video_files[0])
        }
        with mock.patch("api_matrix_publish.resolve_media_id", return_value=str(self.video_files[0])):
            res = api_matrix_publish.create_publish_tasks(
                account_ids=["dy_1", "dy_2", "wx_1"],
                video_item=video_item,
                publish_time="2026-10-30 12:00:00"
            )
            self.assertTrue(res.get("success"), f"单视频创建失败: {res.get('error')}")
            tasks = res.get("tasks", [])
            # dy_1 和 dy_2 是同平台，应该只有 dy_1；wx_1 是跨平台，应该保留
            # 总共 2 个任务（1个抖音，1个视频号）
            self.assertEqual(len(tasks), 2)
            plats = [t["platform"] for t in tasks]
            self.assertIn("douyin", plats)
            self.assertIn("wechat", plats)


if __name__ == "__main__":
    unittest.main()
