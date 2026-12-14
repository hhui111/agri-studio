# -*- coding: utf-8 -*-
"""Unit tests for matrix publishing feedback and error tracking."""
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


class TestMatrixPublishFeedback(unittest.TestCase):
    def setUp(self):
        self.test_dir = Path(tempfile.mkdtemp(prefix="test_feedback_"))
        self.orig_tasks_file = api_matrix_publish.TASKS_FILE
        self.orig_accounts_file = api_matrix_publish.ACCOUNTS_FILE
        self.test_tasks_file = self.test_dir / "tasks.json"
        self.test_accounts_file = self.test_dir / "accounts.json"
        api_matrix_publish.TASKS_FILE = self.test_tasks_file
        api_matrix_publish.ACCOUNTS_FILE = self.test_accounts_file

        self.mock_accounts = [
            {"id": "dy_1", "nickname": "抖音1号", "platform": "douyin", "slot": "1"},
            {"id": "wx_1", "nickname": "视频号1号", "platform": "wechat", "slot": "1"},
        ]
        self.test_accounts_file.write_text(json.dumps(self.mock_accounts, ensure_ascii=False), encoding="utf-8")
        self.test_tasks_file.write_text("[]", encoding="utf-8")

        self.dummy_video = self.test_dir / "dummy_video.mp4"
        self.dummy_video.write_bytes(b"dummy-mp4-data")

    def tearDown(self):
        api_matrix_publish.TASKS_FILE = self.orig_tasks_file
        api_matrix_publish.ACCOUNTS_FILE = self.orig_accounts_file
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_update_publish_task_status(self):
        """测试任务状态就地更新函数"""
        tasks = [
            {"id": "task_1", "status": "排期中", "message": "等待执行"},
            {"id": "task_2", "status": "排期中", "message": "等待执行"},
        ]
        self.test_tasks_file.write_text(json.dumps(tasks, ensure_ascii=False), encoding="utf-8")

        ok = api_matrix_publish.update_publish_task_status("task_1", status="执行中", message="调起浏览器中")
        self.assertTrue(ok)

        saved = json.loads(self.test_tasks_file.read_text(encoding="utf-8"))
        self.assertEqual(saved[0]["status"], "执行中")
        self.assertEqual(saved[0]["message"], "调起浏览器中")
        self.assertEqual(saved[1]["status"], "排期中")

    def test_get_batch_publish_status(self):
        """测试批次状态查询与聚合反馈"""
        tasks = [
            {"id": "t_succ_1", "title": "视频A", "status": "平台定时发布中", "scheduled_at": "2026-10-31 12:00:00", "message": "已成功设置官方定时"},
            {"id": "t_skip_1", "title": "视频B", "status": "已跳过", "message": "已跳过: 同标题已在10-26发布"},
            {"id": "t_fail_1", "title": "视频C", "status": "审核拦截", "message": "Gemini风控拦截: 禁用词[天花板]"},
            {"id": "t_run_1",  "title": "视频D", "status": "执行中", "message": "正在调起浏览器发布..."},
            {"id": "t_pend_1", "title": "视频E", "status": "排队中", "message": "等待后台执行..."},
        ]
        self.test_tasks_file.write_text(json.dumps(tasks, ensure_ascii=False), encoding="utf-8")

        res = api_matrix_publish.get_batch_publish_status(
            task_ids=["t_succ_1", "t_skip_1", "t_fail_1", "t_run_1", "t_pend_1"]
        )
        self.assertTrue(res["success"])
        self.assertEqual(res["total"], 5)
        self.assertEqual(res["finished_count"], 3)
        self.assertEqual(res["running_count"], 1)
        self.assertEqual(res["pending_count"], 1)
        self.assertEqual(res["success_count"], 1)
        self.assertEqual(res["skipped_count"], 1)
        self.assertEqual(res["failed_count"], 1)
        self.assertFalse(res["is_all_finished"])

        # 检查各任务明细字段
        task_map = {t["id"]: t for t in res["tasks"]}
        self.assertTrue(task_map["t_succ_1"]["is_success"])
        self.assertTrue(task_map["t_skip_1"]["is_skipped"])
        self.assertTrue(task_map["t_fail_1"]["is_failed"])
        self.assertIn("天花板", task_map["t_fail_1"]["message"])

    def test_browser_publish_audit_interception_writeback(self):
        """测试 Gemini 风控审核拦截时，发布任务表必须回写'审核拦截'和具体拦截原因"""
        # 预先在任务表写入一个排期任务
        tasks = [
            {"id": "task_pub_999", "status": "执行中", "message": "正在发布中", "title": "违规视频测试"}
        ]
        self.test_tasks_file.write_text(json.dumps(tasks, ensure_ascii=False), encoding="utf-8")

        with mock.patch("api_browser_publish.is_engine_ready", return_value=True), \
             mock.patch.object(api_matrix_publish, "_gemini_visual_audit_video", return_value=(False, "检出违禁词: 绝对化用语[天花板]")):

            res = api_matrix_publish.browser_publish_video(
                video_path=str(self.dummy_video),
                title="违规视频测试",
                account_ids=["dy_1"],
                task_id="task_pub_999"
            )

            self.assertFalse(res.get("success"))
            self.assertIn("安全审核被拦截", res.get("error"))

            # 验证 TASKS_FILE 已被回写拦截状态与原因，绝不静默丢失
            saved = json.loads(self.test_tasks_file.read_text(encoding="utf-8"))
            matched = [t for t in saved if t.get("id") == "task_pub_999"]
            self.assertEqual(len(matched), 1)
            self.assertEqual(matched[0]["status"], "审核拦截")
            self.assertIn("天花板", matched[0]["message"])


if __name__ == "__main__":
    unittest.main()
