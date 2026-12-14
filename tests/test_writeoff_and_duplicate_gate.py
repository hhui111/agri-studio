import sys
import unittest
from unittest import mock
import json
import tempfile
import shutil
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent
if str(STUDIO_ROOT) not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT))

import api_browser_publish
import api_matrix_publish
import creator_paths
import stock_materials


class TestWriteoffAndDuplicateGate(unittest.TestCase):
    def setUp(self):
        self.test_dir = Path(tempfile.mkdtemp(prefix="test_gate_"))
        self.orig_log = api_browser_publish.BROWSER_PUBLISH_LOG
        self.test_log = self.test_dir / "browser_publish_records.jsonl"
        api_browser_publish.BROWSER_PUBLISH_LOG = self.test_log

    def tearDown(self):
        api_browser_publish.BROWSER_PUBLISH_LOG = self.orig_log
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_duplicate_gate_same_platform_different_slot(self):
        """测试同一平台不同账号禁止发送同一成片视频或相同标题"""
        video_1 = self.test_dir / "test_video_1.mp4"
        video_1.write_text("dummy video content 1")

        # 模拟抖音1号已成功发布 video_1
        record = {
            "ts": "2026-10-16 10:00:00",
            "platform": "douyin",
            "slot": "1",
            "account_name": "抖音1号",
            "video_path": str(video_1.resolve()),
            "title": "测试水稻田实勘要点",
            "success": True,
        }
        self.test_log.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")

        # 1. 尝试将相同视频推送到抖音2号（同平台不同槽位）-> 必须拦截！
        is_dup, reason = api_browser_publish.check_duplicate_publish_gate(
            platform="douyin",
            slot="2",
            video_path=str(video_1),
            title="另一个标题",
        )
        self.assertTrue(is_dup, f"应拦截同平台跨账号发送同一视频，但放行了: {reason}")
        self.assertIn("同一平台严禁重复发送同一视频", reason)

        # 2. 尝试将相同标题推送到抖音3号（同平台不同槽位）-> 必须拦截！
        video_2 = self.test_dir / "test_video_2.mp4"
        video_2.write_text("dummy video content 2")
        is_dup2, reason2 = api_browser_publish.check_duplicate_publish_gate(
            platform="douyin",
            slot="3",
            video_path=str(video_2),
            title="测试水稻田实勘要点",
        )
        self.assertTrue(is_dup2, f"应拦截同平台跨账号发送相同标题，但放行了: {reason2}")
        self.assertIn("同一平台严禁重复发送", reason2)

        # 3. 尝试推送到视频号1号（不同平台）-> 且标题不重复，应放行
        is_dup3, reason3 = api_browser_publish.check_duplicate_publish_gate(
            platform="wechat",
            slot="1",
            video_path=str(video_2),
            title="水稻种植新技术",
        )
        self.assertFalse(is_dup3, f"不同平台不重名视频应放行，却被拦截了: {reason3}")

    def test_duplicate_gate_same_account(self):
        """测试同一账号绝对禁止发送重复视频或重复标题"""
        video_1 = self.test_dir / "test_video_account.mp4"
        video_1.write_text("dummy video content acc")

        record = {
            "ts": "2026-10-16 11:00:00",
            "platform": "wechat",
            "slot": "2",
            "account_name": "视频号2号",
            "video_path": str(video_1.resolve()),
            "title": "回村搞农业算清账",
            "success": True,
        }
        self.test_log.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")

        # 尝试推送到相同账号 wechat 号2 -> 必须拦截！
        is_dup, reason = api_browser_publish.check_duplicate_publish_gate(
            platform="wechat",
            slot="2",
            video_path=str(video_1),
            title="回村搞农业算清账",
        )
        self.assertTrue(is_dup)
        self.assertIn("严禁重复发送同一个账号", reason)

    def test_local_pending_queue_does_not_block_but_platform_does(self):
        """本地待发布/排期中且无平台回执放行；已上平台或正在发布继续拦截。"""
        video = self.test_dir / "pending_only.mp4"
        video.write_bytes(b"pending-video-bytes")
        other = self.test_dir / "other_cut.mp4"
        other.write_bytes(b"other-cut-bytes")
        tasks_path = self.test_dir / "publish_tasks.json"
        local_title = "门禁单测甲片本地队列还没上平台"
        platform_title = "门禁单测乙片已经写进平台定时"
        inflight_title = "门禁单测丙片浏览器正在发布"
        tasks = [
            {
                "status": "待发布",
                "platform": "douyin",
                "slot": "2",
                "account_name": "芋灵辉:农业信息",
                "video_path": str(video),
                "title": local_title,
                "message": "仅创建任务，等待人工点击浏览器发布",
                "video_id": "",
                "publish_url": "",
            },
            {
                "status": "排期中",
                "platform": "douyin",
                "slot": "2",
                "account_name": "芋灵辉:农业信息",
                "video_path": str(other),
                "title": "门禁单测排期中还没有回执",
                "video_id": "",
            },
            {
                "status": "待发布",
                "platform": "wechat",
                "slot": "3",
                "account_name": "芋灵辉.农业信息咨询",
                "video_path": str(self.test_dir / "receipt_pending.mp4"),
                "title": "门禁单测丁片待发布但已有回执",
                "video_id": "vid-already-on-platform",
            },
            {
                "status": "平台定时发布中",
                "platform": "wechat",
                "slot": "3",
                "account_name": "芋灵辉.农业信息咨询",
                "video_path": str(self.test_dir / "scheduled.mp4"),
                "title": platform_title,
                "video_id": "export/scheduled-id",
                "platform_scheduled": True,
            },
            {
                "status": "发布中",
                "platform": "douyin",
                "slot": "1",
                "account_name": "芋灵辉·农业信息咨询中心",
                "video_path": str(self.test_dir / "inflight.mp4"),
                "title": inflight_title,
            },
        ]
        (self.test_dir / "receipt_pending.mp4").write_bytes(b"receipt")
        (self.test_dir / "scheduled.mp4").write_bytes(b"scheduled")
        (self.test_dir / "inflight.mp4").write_bytes(b"inflight")
        tasks_path.write_text(json.dumps(tasks, ensure_ascii=False), encoding="utf-8")
        empty_ledger = self.test_dir / "empty_ledger.md"
        empty_ledger.write_text("# empty\n", encoding="utf-8")

        with mock.patch.object(creator_paths, "MATRIX_TASKS_FILE", tasks_path), \
             mock.patch.object(api_browser_publish, "LEDGER_MD_PATH", empty_ledger):
            ok, reason = api_browser_publish.check_duplicate_publish_gate(
                "douyin", "2", str(video), local_title
            )
            self.assertFalse(ok, reason)

            ok_sched, reason_sched = api_browser_publish.check_duplicate_publish_gate(
                "douyin", "2", str(other), "门禁单测排期中还没有回执"
            )
            self.assertFalse(ok_sched, reason_sched)

            blocked_receipt, receipt_reason = api_browser_publish.check_duplicate_publish_gate(
                "wechat", "3", str(self.test_dir / "receipt_pending.mp4"), "门禁单测丁片待发布但已有回执"
            )
            self.assertTrue(blocked_receipt, receipt_reason)
            self.assertIn("待发布", receipt_reason)

            blocked_platform, platform_reason = api_browser_publish.check_duplicate_publish_gate(
                "wechat", "3", str(self.test_dir / "fresh_same_title.mp4"), platform_title
            )
            self.assertTrue(blocked_platform, platform_reason)
            self.assertIn("平台定时发布中", platform_reason)

            blocked_inflight, inflight_reason = api_browser_publish.check_duplicate_publish_gate(
                "douyin", "1", str(self.test_dir / "inflight.mp4"), inflight_title
            )
            self.assertTrue(blocked_inflight, inflight_reason)
            self.assertIn("发布中", inflight_reason)

    def test_written_off_material_cannot_be_reused(self):
        """测试已核销素材被永久记录黑名单且不能被复用"""
        import uuid
        unique_token = str(uuid.uuid4())
        mat_file = self.test_dir / f"test_mat_{unique_token[:8]}.mp4"
        mat_file.write_text(f"sample AI video material content {unique_token}")
        mat_sha = stock_materials.get_cached_file_sha256(mat_file)

        # 核销前，素材可用
        self.assertFalse(stock_materials.is_stock_asset_written_off(
            file_path=str(mat_file), sha256_hash=mat_sha
        ))

        # 执行合格核销
        stock_materials.mark_stock_asset_written_off(
            paths=[str(mat_file)],
            hashes=[mat_sha]
        )

        # 核销后：物理文件被删除，且 SHA256 与路径均被永久黑名单封死
        self.assertFalse(mat_file.exists(), "核销后物理文件应当被清理")
        self.assertTrue(stock_materials.is_stock_asset_written_off(
            file_path=str(mat_file), sha256_hash=mat_sha
        ), "核销后必须判定为 is_stock_asset_written_off=True")

    def test_batch_confirm_mix_results_qualified(self):
        """测试批量合格核销动作"""
        import uuid
        unique_token = str(uuid.uuid4())
        fake_video = self.test_dir / f"batch_video_{unique_token[:8]}.mp4"
        fake_video.write_text("fake video content")
        fake_mat = self.test_dir / f"batch_mat_{unique_token[:8]}.mp4"
        fake_mat.write_text(f"fake mat content {unique_token}")
        
        # 构造 job 并保存到测试环境
        job_id = f"test_job_{unique_token[:8]}"
        api_matrix_publish.MIX_JOBS_FILE = self.test_dir / "mix_jobs.json"
        job_data = {
            job_id: {
                "batch_id": f"batch_{unique_token[:8]}",
                "result": {
                    "results": [
                        {
                            "name": "测试成片一键核销",
                            "video_path": str(fake_video),
                            "selected_materials": [str(fake_mat)],
                            "quality_confirmed": False,
                            "materials_written_off": False,
                        }
                    ]
                }
            }
        }
        api_matrix_publish.MIX_JOBS_FILE.write_text(json.dumps(job_data, ensure_ascii=False), encoding="utf-8")

        # 执行批量核销
        res = api_matrix_publish.batch_confirm_mix_results_qualified(job_id=job_id)
        self.assertTrue(res.get("success"))
        self.assertEqual(res.get("confirmed_count"), 1)

        # 检查核销结果
        updated_jobs = json.loads(api_matrix_publish.MIX_JOBS_FILE.read_text(encoding="utf-8"))
        row = updated_jobs[job_id]["result"]["results"][0]
        self.assertTrue(row.get("quality_confirmed"))
        self.assertTrue(row.get("materials_written_off"))


if __name__ == "__main__":
    unittest.main()

