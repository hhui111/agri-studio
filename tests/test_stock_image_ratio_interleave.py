import sys
import os
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

# Ensure agri_studio is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stock_materials import (
    compute_interleaved_image_indices,
    plan_slots_for_video_row,
    pull_six_video_stock_assets,
)
import api_daily_ops


class TestStockImageRatioInterleave(unittest.TestCase):
    def test_compute_interleaved_image_indices(self):
        """测试动静交错槽位分布算法，严格验证黄金开场前3秒(Slot 0)非图片，无相邻图片。"""
        cases = [
            (5, 1),
            (6, 2),
            (7, 2),
            (8, 2),
            (9, 3),
            (10, 3),
            (12, 4),
        ]
        for total_slots, img_count in cases:
            img_indices = compute_interleaved_image_indices(total_slots, img_count)
            self.assertEqual(len(img_indices), img_count, f"图片数量不符合预期: total={total_slots}, img={img_count}")
            self.assertNotIn(0, img_indices, f"Slot 0 必须为动态视频，不可为图片: total={total_slots}, img={img_count}")
            # 验证无相邻图片
            sorted_indices = sorted(img_indices)
            for i in range(len(sorted_indices) - 1):
                self.assertGreater(
                    sorted_indices[i + 1] - sorted_indices[i], 1,
                    f"存在相邻图片槽位: {sorted_indices[i]} 和 {sorted_indices[i + 1]} in total={total_slots}"
                )
            # 打印槽位节奏示意
            slots_repr = ["IMG" if i in img_indices else "VID" for i in range(total_slots)]
            ratio = len(img_indices) / total_slots
            print(f"槽位节奏 [总数={total_slots:2d}, 图={img_count}]: {' -> '.join(slots_repr)} (图片占比 {ratio:.1%})")

    def test_daily_stock_image_ratio_defaults(self):
        """验证环境变量配置解析及默认 30% 比例。"""
        with patch.dict(os.environ, {}, clear=False):
            if "DAILY_STOCK_IMAGE_RATIO" in os.environ:
                del os.environ["DAILY_STOCK_IMAGE_RATIO"]
            self.assertAlmostEqual(api_daily_ops._daily_stock_image_ratio(), 0.30, places=2)

        with patch.dict(os.environ, {"DAILY_STOCK_IMAGE_RATIO": "0.25"}):
            self.assertAlmostEqual(api_daily_ops._daily_stock_image_ratio(), 0.25, places=2)

        with patch.dict(os.environ, {"DAILY_STOCK_IMAGE_RATIO": "0.40"}):
            self.assertAlmostEqual(api_daily_ops._daily_stock_image_ratio(), 0.40, places=2)

    def test_plan_slots_for_video_row_with_images(self):
        """验证分镜规划中的图片槽位设置。"""
        fake_row = {
            "account_key": "douyin_main",
            "title": "江西高产水稻夏粮收割丰收现场实录",
            "copywriting": "这里是江南水乡的水稻种植基地。金黄的稻穗沉甸甸地压弯了枝头。大型收割机在稻田里来回穿梭。",
            "raw": {
                "estimated_voiceover_duration": 32.0,
            }
        }
        slots = plan_slots_for_video_row(fake_row, account_key="douyin_main", needed_slots=7, image_count=2)
        self.assertEqual(len(slots), 7)
        # 首镜头 Slot 0 必须为视频
        self.assertEqual(slots[0]["slot_ordinal"], 1)
        self.assertEqual(slots[0]["media_type"], "video")

        image_slots = [s for s in slots if s.get("media_type") == "image"]
        video_slots = [s for s in slots if s.get("media_type") == "video"]
        self.assertEqual(len(image_slots), 2)
        self.assertEqual(len(video_slots), 5)
        for s in image_slots:
            self.assertEqual(s["media_type"], "image")
            self.assertGreater(s["slot_ordinal"], 1, "图片槽位序号必须大于1 (Slot 0 保视频)")
            print(f"图片槽位 #{s['slot_ordinal']}: 主检索词='{s['primary_query']}' | 台词='{s.get('anchor_sentence')}'")

    def test_pull_six_video_stock_assets_interleave_assembly(self):
        """验证物料拉取与交错编排管线。"""
        fake_row = {
            "account_key": "kuaishou_sub",
            "title": "高效现代温室大棚蔬菜标准化水肥一体化管理",
            "copywriting": "现代农业温室大棚内部温度恒定。工人们正在检查水肥一体化管道。西红柿长势喜人挂满枝头。",
            "raw": {
                "estimated_voiceover_duration": 28.0,
            }
        }

        # 模拟下载和本地搜索行为
        with patch("stock_materials.search_local_stock_materials", return_value=[]), \
             patch("stock_materials.search_stock_images") as mock_search_img, \
             patch("stock_materials.search_stock_videos") as mock_search_vid, \
             patch("stock_materials.download_stock_asset", return_value=True), \
             patch("stock_materials.probe_duration", return_value=6.0), \
             patch("stock_materials.stage_single_stock_asset", return_value=True), \
             patch("stock_materials.stage_stock_assets_for_run", return_value=True):

            mock_search_img.return_value = [
                {"id": "img1", "download_url": "http://example.com/img1.jpg", "provider": "Pexels", "title": "Greenhouse photo"}
            ]
            mock_search_vid.return_value = [
                {"id": f"vid{i}", "download_url": f"http://example.com/vid{i}.mp4", "duration": 6.0, "provider": "Pexels", "title": f"Greenhouse clip {i}"}
                for i in range(1, 10)
            ]

            summary = pull_six_video_stock_assets(
                rows=[fake_row],
                image_ratio=0.30,
                video_count=4,
                match_copywriting_duration=True
            )

            row_res = summary["row_results"][0]
            mat_slots = row_res["material_slots"]
            self.assertGreater(len(mat_slots), 0)

            # 验证首槽位必须为视频
            first_slot = mat_slots[0]
            self.assertEqual(first_slot.get("media_type", first_slot.get("type")), "video", "Slot 0 必须为视频！")

            # 统计视频和图片
            vid_count = sum(1 for s in mat_slots if s.get("media_type") == "video" or s.get("type") == "video")
            img_count = sum(1 for s in mat_slots if s.get("media_type") == "image" or s.get("type") == "image")
            self.assertGreater(img_count, 0, "应拉取至少 1 张高质量静态图片")
            self.assertGreater(vid_count, 0, "应拉取动态视频")

            total_vis_dur = row_res["total_visual_duration"]
            est_vo_dur = row_res["estimated_voiceover_duration"]
            self.assertGreaterEqual(total_vis_dur, est_vo_dur, "视觉素材总时长(视频+图片动效)必须覆盖口播预估时长")
            self.assertTrue(row_res["duration_matched"], "时长应标记为匹配")

            print("\n成片分镜交错编排详情:")
            for s in mat_slots:
                print(f" - 槽位 #{s['slot_ordinal']:02d} [{s.get('media_type', s.get('type')).upper()}]: "
                      f"时长 {s['duration']}s | 景别={s.get('shot_type')} | 主体={s.get('subject')} | 检索词={s.get('query')}")


if __name__ == "__main__":
    unittest.main()
