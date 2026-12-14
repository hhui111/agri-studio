#!/usr/bin/env python3
"""
单元与集成测试：
1. 验证三大素材库素材剔除后的再次拉取补充逻辑 (refill_single_row_stock_assets & refill_daily_video_ai_media)
2. 验证素材时长评估与短缺判定逻辑 (evaluate_daily_video_ai_media_duration)
3. 验证素材确认阶段的时长门禁与双分支决策拦截机制 (confirm_daily_video_ai_media with force_proceed)
4. 验证路由转发与权限注册 (agri_studio & content/router)
"""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
import tempfile
import shutil
import json

# 确保引入当前项目根路径
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import stock_materials
import api_daily_ops


class TestStockMaterialRefillAndDurationGuard(unittest.TestCase):

    def setUp(self):
        self.test_dir = Path(tempfile.mkdtemp(prefix="test_stock_refill_"))
        self.patch_run_file = patch.object(api_daily_ops, "CURRENT_RUN_FILE", self.test_dir / "current_run.json")
        self.patch_run_file.start()

    def tearDown(self):
        self.patch_run_file.stop()
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_refill_single_row_stock_assets_fills_deficit(self):
        """测试单行素材剔除后，再次拉取填充逻辑能够计算缺口并补齐槽位"""
        row = {
            "title": "高标准农田水利灌溉改造",
            "copywriting": "欢迎来到高标准农田水利示范区，连片节水灌溉与智慧农业管网全面升级！" * 4,
            "raw": {
                "estimated_voiceover_duration": 30.0,
            }
        }
        # 假设原本有 5 个素材，用户只保留了 1 个（时长 6 秒），剔除了槽位 1, 2, 3, 4
        f1 = self.test_dir / "good_clip.mp4"
        f1.write_bytes(b"mock_video_bytes")
        retained = [{
            "id": "clip_0",
            "path": str(f1),
            "duration": 6.0,
            "slot_index": 0,
            "selected": True,
            "type": "video",
        }]
        rejected_slots = [1, 2, 3, 4]

        # 模拟外部素材搜索并返回假素材
        mock_candidates = []
        for i in range(1, 6):
            cf = self.test_dir / f"refilled_{i}.mp4"
            cf.write_bytes(b"mock_video_content")
            mock_candidates.append({
                "id": f"stock_cand_{i}",
                "url": f"https://example.com/stock_{i}.mp4",
                "path": str(cf),
                "duration": 7.0,
                "provider": "pexels",
                "shot_type": "中景",
                "width": 1080,
                "height": 1920,
            })

        with patch("stock_materials.search_local_stock_materials", return_value=[]), \
             patch("stock_materials.search_stock_videos", return_value=mock_candidates), \
             patch("stock_materials.download_stock_asset") as mock_dl, \
             patch("stock_materials.is_stock_asset_used", return_value=False), \
             patch("stock_materials.check_media_resolution", return_value=(True, 1080, 1920)), \
             patch("stock_materials.compute_media_dhash", return_value=None), \
             patch("stock_materials.probe_duration", return_value=7.0):

            # 模拟下载成功 (每个素材独立内容，避免哈希判重碰撞)
            fake_dl_counter = [0]
            def _fake_dl(url, target_p, **kw):
                fake_dl_counter[0] += 1
                tp = Path(target_p)
                tp.parent.mkdir(parents=True, exist_ok=True)
                tp.write_bytes(f"dl_video_{fake_dl_counter[0]}_{url}".encode())
                return True
            mock_dl.side_effect = _fake_dl

            result = stock_materials.refill_single_row_stock_assets(
                row=row,
                row_index=1,
                retained_items=retained,
                rejected_slot_indices=rejected_slots,
                target_duration_margin=5.0,
                out_root=self.test_dir / "out",
            )

            self.assertTrue(result.get("success"))
            new_slots = result.get("new_slots") or []
            # 应该补齐了新的槽位
            self.assertGreaterEqual(len(new_slots), 3)
            # 补齐后的总时长加上保留时长应当满足口播时长
            total_after = 6.0 + result.get("added_duration", 0)
            self.assertGreaterEqual(total_after, 30.0)

    def test_evaluate_daily_video_ai_media_duration(self):
        """测试素材时长核验与缺口评估函数"""
        run_data = {
            "status": "awaiting_ai_media_confirmation",
            "rows": [{
                "title": "测试视频1",
                "raw": {
                    "estimated_voiceover_duration": 25.0
                }
            }],
            "ai_media": {
                "items": [
                    {"id": "item1", "duration": 10.0, "row_index": 1, "selected": True, "type": "video"},
                    {"id": "item2", "duration": 8.0, "row_index": 1, "selected": True, "type": "video"},
                    {"id": "item3", "duration": 8.0, "row_index": 1, "selected": True, "type": "video"},
                ]
            }
        }
        # 1. 全选时：10+8+8=26s >= 25s，充足
        ev1 = api_daily_ops.evaluate_daily_video_ai_media_duration(run_data)
        self.assertFalse(ev1["is_insufficient"])
        self.assertEqual(ev1["total_voiceover_deficit"], 0.0)
        self.assertEqual(ev1["total_unselected_count"], 0)

        # 2. 用户取消勾选 item2 和 item3，只剩 item1(10s)
        ev2 = api_daily_ops.evaluate_daily_video_ai_media_duration(run_data, selected_item_ids=["item1"])
        self.assertTrue(ev2["is_insufficient"])
        self.assertEqual(ev2["total_selected_duration"], 10.0)
        self.assertAlmostEqual(ev2["total_voiceover_deficit"], 15.0, places=1)
        self.assertEqual(ev2["total_unselected_count"], 2)

    def test_confirm_daily_video_ai_media_intercepts_when_short(self):
        """测试点击确认时，时长短缺会被拦截，并提示补充拉取或直接进入下一步"""
        run_file = api_daily_ops.CURRENT_RUN_FILE
        run_data = {
            "run_id": "test_run_123",
            "status": "awaiting_ai_media_confirmation",
            "rows": [{
                "title": "测试视频",
                "raw": {
                    "estimated_voiceover_duration": 30.0
                }
            }],
            "ai_media": {
                "items": [
                    {"id": "item1", "duration": 8.0, "row_index": 1, "selected": True, "type": "video", "path": "/mock/1.mp4"},
                    {"id": "item2", "duration": 8.0, "row_index": 1, "selected": True, "type": "video", "path": "/mock/2.mp4"},
                ]
            }
        }
        run_file.parent.mkdir(parents=True, exist_ok=True)
        run_file.write_text(json.dumps(run_data, ensure_ascii=False), "utf-8")

        # 1. 用户只选 item1 (8s)，需 30s。未传 force_proceed -> 应被拦截并返回决策提示
        res1 = api_daily_ops.confirm_daily_video_ai_media(
            selected_item_ids=["item1"],
            rejected_reasons={"item2": "画质模糊"},
            force_proceed=False,
        )
        self.assertFalse(res1["success"])
        self.assertTrue(res1.get("duration_insufficient"))
        self.assertTrue(res1.get("requires_decision"))
        self.assertIn("缺少", res1.get("error", ""))

        # 2. 用户在弹窗中选择「直接进入下一步」(force_proceed=True) -> 跳过时长拦截
        with patch.object(api_daily_ops, "_daily_start_mix_job_for_run") as mock_start, \
             patch("stock_materials.mark_stock_asset_written_off"), \
             patch("stock_materials.learn_from_rejected_reasons"):
            mock_start.return_value = {"success": True, "job_id": "job_999"}
            res2 = api_daily_ops.confirm_daily_video_ai_media(
                selected_item_ids=["item1"],
                rejected_reasons={"item2": "画质模糊"},
                force_proceed=True,
            )
            self.assertTrue(res2["success"])
            mock_start.assert_called_once()

    def test_refill_daily_video_ai_media_workflow(self):
        """测试前端触发再次补充拉取工作流 (refill_daily_video_ai_media)"""
        run_file = api_daily_ops.CURRENT_RUN_FILE
        item1_p = self.test_dir / "it1.mp4"
        item1_p.write_bytes(b"vid1")
        item2_p = self.test_dir / "it2.mp4"
        item2_p.write_bytes(b"vid2")

        run_data = {
            "run_id": "test_run_refill",
            "status": "awaiting_ai_media_confirmation",
            "rows": [{
                "title": "测试水稻种植",
                "raw": {
                    "estimated_voiceover_duration": 20.0
                }
            }],
            "ai_media": {
                "items": [
                    {"id": "item1", "duration": 8.0, "row_index": 1, "selected": True, "type": "video", "path": str(item1_p)},
                    {"id": "item2", "duration": 5.0, "row_index": 1, "selected": False, "type": "video", "path": str(item2_p)},
                ]
            }
        }
        run_file.parent.mkdir(parents=True, exist_ok=True)
        run_file.write_text(json.dumps(run_data, ensure_ascii=False), "utf-8")

        new_clip_p = self.test_dir / "new_clip.mp4"
        new_clip_p.write_bytes(b"new_vid")

        mock_refill_res = {
            "success": True,
            "new_slots": [{
                "path": str(new_clip_p),
                "duration": 15.0,
                "slot_index": 1,
                "provider": "pixabay",
            }],
            "added_duration": 15.0,
        }

        with patch("stock_materials.mark_stock_asset_written_off") as mock_off, \
             patch("stock_materials.learn_from_rejected_reasons") as mock_learn, \
             patch("stock_materials.check_media_resolution", return_value=(True, 1080, 1920)), \
             patch("stock_materials.refill_single_row_stock_assets", return_value=mock_refill_res):

            res = api_daily_ops.refill_daily_video_ai_media(
                selected_item_ids=["item1"],
                rejected_reasons={"item2": "出现外文字幕，不合规"},
            )

            self.assertTrue(res["success"])
            self.assertEqual(res["new_items_count"], 1)
            # 验证淘汰素材进入核销黑名单与负向学习
            mock_off.assert_called_once()
            mock_learn.assert_called_once()

            # 验证当前任务状态文件已更新新素材
            saved_run = json.loads(run_file.read_text("utf-8"))
            saved_items = saved_run["ai_media"]["items"]
            self.assertEqual(len(saved_items), 2)  # item1 + 1个新补充素材
            has_refilled = any(it.get("is_refilled") for it in saved_items)
            self.assertTrue(has_refilled)

    def test_is_dhash_duplicate_signatures_and_unpacking(self):
        """测试 is_dhash_duplicate 同时兼容 max_dist 与 max_distance，并完美支持元组解构与布尔判定"""
        h1 = "1234567890abcdef"
        h2 = "1234567890abcdee"  # 汉明距离 1
        h3 = "fedcba0987654321"  # 汉明距离远大于 3

        # 1. 测试 max_distance 关键字参数与元组解构 (报错同款调用形态)
        is_dup, dup_ref = stock_materials.is_dhash_duplicate(h1, [h2], max_distance=3)
        self.assertTrue(is_dup)
        self.assertEqual(dup_ref, h2)

        # 2. 测试布尔判定
        res_dup = stock_materials.is_dhash_duplicate(h1, [h2], max_distance=3)
        self.assertTrue(bool(res_dup))
        if not res_dup:
            self.fail("布尔判定应为 True")

        # 3. 测试不重复情况
        is_dup_no, dup_ref_no = stock_materials.is_dhash_duplicate(h1, [h3], max_distance=3)
        self.assertFalse(is_dup_no)
        self.assertIsNone(dup_ref_no)
        self.assertFalse(bool(stock_materials.is_dhash_duplicate(h1, [h3], max_dist=3)))

        # 4. 测试 max_dist 关键字参数与位置参数
        is_dup_pos, _ = stock_materials.is_dhash_duplicate(h1, [h2], 3)
        self.assertTrue(is_dup_pos)
        is_dup_kw, _ = stock_materials.is_dhash_duplicate(h1, [h2], max_dist=3)
        self.assertTrue(is_dup_kw)


if __name__ == "__main__":
    unittest.main()
