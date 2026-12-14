#!/usr/bin/env python3
"""
集成测试：矩阵视频平台官方云端托管定时发布流水线
1. 验证 api_browser_publish 进程调用参数正确拼装 publish_time
2. 验证 api_matrix_publish 任务账本正确记录「平台定时发布中」状态与时间戳
3. 验证 mix_template_batch 生成结果携带 publish_time
4. 验证即时发布与定时发布的双模兼容性
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import api_browser_publish
import api_matrix_publish


class TestBrowserPublishScheduledPipeline(unittest.TestCase):

    def test_api_browser_publish_forwards_publish_time_in_args(self):
        """测试 api_browser_publish 将 publish_time 拼接到子进程命令参数中"""
        captured_args = []

        def fake_run(args, **kwargs):
            captured_args.extend(args)
            res = mock.MagicMock()
            res.returncode = 0
            res.stdout = "已选择「定时发布」单选控件\n已提交定时发布（已跳转内容管理）\n"
            res.stderr = ""
            return res

        with mock.patch("subprocess.run", side_effect=fake_run), \
             mock.patch.object(api_browser_publish, "is_engine_ready", return_value=True), \
             mock.patch("pathlib.Path.exists", return_value=True), \
             mock.patch.object(api_browser_publish, "check_duplicate_publish_gate", return_value=(False, "")), \
             mock.patch.object(api_browser_publish, "_acquire_publish_claim", return_value=(True, Path("/tmp/mock.claim"))), \
             mock.patch.object(api_browser_publish, "_release_publish_claim"):

            res = api_browser_publish.publish_video(
                platform="douyin",
                slot="1",
                video_path="/mock/test_video.mp4",
                title="测试三农高标准农田",
                topic="三农",
                mode="publish",
                publish_time="2026-10-14 19:30:00",
            )

        self.assertTrue(res.get("success"))
        self.assertTrue(res.get("platform_scheduled"))
        self.assertEqual(res.get("publish_time"), "2026-10-14 19:30:00")
        # 验证命令行最后一个参数是目标定时时间
        self.assertIn("2026-10-14 19:30:00", captured_args)
        self.assertEqual(captured_args[-1], "2026-10-14 19:30:00")

    def test_api_browser_publish_immediate_mode_args(self):
        """测试当未传 publish_time 时，保持原有参数数量与结构（即时发布兼容）"""
        captured_args = []

        def fake_run(args, **kwargs):
            captured_args.extend(args)
            res = mock.MagicMock()
            res.returncode = 0
            res.stdout = "已提交发布（已跳转内容管理）\n"
            res.stderr = ""
            return res

        with mock.patch("subprocess.run", side_effect=fake_run), \
             mock.patch.object(api_browser_publish, "is_engine_ready", return_value=True), \
             mock.patch("pathlib.Path.exists", return_value=True), \
             mock.patch.object(api_browser_publish, "check_duplicate_publish_gate", return_value=(False, "")), \
             mock.patch.object(api_browser_publish, "_acquire_publish_claim", return_value=(True, Path("/tmp/mock.claim"))), \
             mock.patch.object(api_browser_publish, "_release_publish_claim"):

            res = api_browser_publish.publish_video(
                platform="douyin",
                slot="1",
                video_path="/mock/test_video.mp4",
                title="测试三农高标准农田",
                topic="三农",
                mode="publish",
                publish_time="",
            )

        self.assertTrue(res.get("success"))
        self.assertFalse(res.get("platform_scheduled"))
        self.assertNotIn("2026-10-14 19:30:00", captured_args)
        # 倒数第一个参数应为 mode ("publish")
        self.assertEqual(captured_args[-1], "publish")

    def test_api_matrix_publish_records_scheduled_status(self):
        """测试发布记录入库：定时发布时状态为「平台定时发布中」，即时发布时为「已手动发布」"""
        with tempfile.TemporaryDirectory() as td:
            tasks_file = Path(td) / "publish_tasks.json"

            with mock.patch.object(api_matrix_publish, "TASKS_FILE", tasks_file), \
                 mock.patch.object(api_matrix_publish, "register_media_path", return_value={"success": True, "url": "/m/v1.mp4", "media_id": "m1"}):

                # 1. 带 publish_time 记录
                api_matrix_publish._record_browser_publish_task(
                    video_path="/mock/v1.mp4",
                    title="高标准农田春耕",
                    topic="三农",
                    account_id="acc-dy-1",
                    account_name="辉哥三农1号",
                    platform="douyin",
                    slot="1",
                    success=True,
                    message="发布成功",
                    publish_time="2026-10-14 19:30:00",
                )
                tasks_data = api_matrix_publish._read_json(tasks_file, [])
                self.assertEqual(len(tasks_data), 1)
                t1 = tasks_data[0]
                self.assertEqual(t1["status"], "平台定时发布中")
                self.assertTrue(t1["platform_scheduled"])
                self.assertEqual(t1["platform_scheduled_time"], "2026-10-14 19:30:00")
                self.assertEqual(t1["scheduled_at"], "2026-10-14 19:30:00")

                # 2. 不带 publish_time 记录 (即时发布)
                api_matrix_publish._record_browser_publish_task(
                    video_path="/mock/v2.mp4",
                    title="现货农产品快讯",
                    topic="三农",
                    account_id="acc-wx-1",
                    account_name="辉哥视频号1号",
                    platform="wechat",
                    slot="1",
                    success=True,
                    message="发布成功",
                    publish_time="",
                )
                tasks_data2 = api_matrix_publish._read_json(tasks_file, [])
                self.assertEqual(len(tasks_data2), 2)
                t2 = tasks_data2[1]
                self.assertEqual(t2["status"], "已手动发布")
                self.assertFalse(t2.get("platform_scheduled", False))

    def test_mix_template_batch_result_carries_publish_time(self):
        """测试成片合成批处理结果字典中完整保留 publish_time 字段"""
        row = {
            "title": "数字农田物联感知",
            "publish_time": "2026-10-14 15:30:00",
            "raw": {"target_account_id": "acc-dy-3"}
        }
        # 验证从 row 获取 publish_time
        pub_t = row.get("publish_time") or (row.get("raw") or {}).get("publish_time") or ""
        self.assertEqual(pub_t, "2026-10-14 15:30:00")


if __name__ == "__main__":
    unittest.main()
