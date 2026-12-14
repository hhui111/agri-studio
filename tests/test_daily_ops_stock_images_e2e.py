import sys
import os
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

# Ensure agri_studio is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import api_daily_ops


class TestDailyOpsStockImagesE2E(unittest.TestCase):
    def test_daily_ops_stock_images_workflow(self):
        """端到端验证每日内容循环中调用三大素材库 API 拉取 30% 图片与视频的流程。"""
        fake_rows = [
            {
                "account_key": "douyin_main",
                "title": "江西高产水稻夏粮收割丰收现场实录",
                "copywriting": "江南水稻基地的金黄稻谷全面开镰收割。大型收割机正在高标准农田作业。粮仓丰盈硕果累累。",
                "raw": {
                    "account_plan_key": "douyin_main",
                    "estimated_voiceover_duration": 25.0,
                }
            }
        ]

        import tempfile
        tmp_dir = Path(os.environ.get("TMPDIR") or tempfile.gettempdir())
        tmp_img = str(tmp_dir / "test_daily_stock_img_01.jpg")
        tmp_vid1 = str(tmp_dir / "test_daily_stock_vid_01.mp4")
        tmp_vid2 = str(tmp_dir / "test_daily_stock_vid_02.mp4")
        tmp_vid3 = str(tmp_dir / "test_daily_stock_vid_03.mp4")
        for p in (tmp_img, tmp_vid1, tmp_vid2, tmp_vid3):
            Path(p).touch()

        mock_stock_summary = {
            "total_videos": 3,
            "total_images": 1,
            "total_video_duration": 18.0,
            "row_results": [
                {
                    "account_key": "douyin_main",
                    "paths": [tmp_vid1, tmp_img, tmp_vid2, tmp_vid3],
                    "total_visual_duration": 22.0,
                }
            ]
        }

        # 模拟 pull_six_video_stock_assets 执行，并回填 row['raw']
        def mock_pull(*args, **kwargs):
            self.assertAlmostEqual(kwargs.get("image_ratio"), 0.30, places=2)
            for r in kwargs.get("rows", []):
                r_raw = r.get("raw") or {}
                r_raw["material_paths"] = [tmp_vid1, tmp_img, tmp_vid2, tmp_vid3]
                r_raw["material_slots"] = [
                    {"slot_ordinal": 1, "path": tmp_vid1, "type": "video", "media_type": "video", "shot_type": "正俯视航拍", "subject": "水稻田收割"},
                    {"slot_ordinal": 2, "path": tmp_img, "type": "image", "media_type": "image", "shot_type": "特写", "subject": "饱满稻穗"},
                    {"slot_ordinal": 3, "path": tmp_vid2, "type": "video", "media_type": "video", "shot_type": "中景", "subject": "收割机穿梭"},
                    {"slot_ordinal": 4, "path": tmp_vid3, "type": "video", "media_type": "video", "shot_type": "全景", "subject": "丰收大地"},
                ]
                r_raw["estimated_voiceover_duration"] = 25.0
                r_raw["accumulated_video_duration"] = 18.0
                r_raw["total_visual_duration"] = 22.0
                r_raw["duration_matched"] = True
                r["raw"] = r_raw
            return mock_stock_summary

        with patch("api_daily_ops._daily_material_mode", return_value="stock_library"), \
             patch("stock_materials.pull_six_video_stock_assets", side_effect=mock_pull), \
             patch("api_daily_ops.api_matrix_publish.register_media_path", return_value={"success": True, "media_id": "m1", "url": "/m1"}):

            res = api_daily_ops._generate_ai_media_for_rows(fake_rows)
            self.assertIn("items", res)
            self.assertEqual(len(res["items"]), 4)

            # 验证生成的槽位结构
            items = res["items"]
            self.assertEqual(items[0]["type"], "video")
            self.assertEqual(items[1]["type"], "image")
            self.assertEqual(items[2]["type"], "video")
            self.assertEqual(items[3]["type"], "video")

            # 验证 row raw 中的 ai_media_generation
            row_raw = fake_rows[0]["raw"]
            gen_info = row_raw["ai_media_generation"]
            self.assertTrue(gen_info["success"])
            self.assertEqual(gen_info["image_count"], 1)
            self.assertEqual(gen_info["video_count"], 3)
            self.assertEqual(gen_info["planned_images"], 1)
            self.assertEqual(gen_info["planned_videos"], 3)

            # 验证 _daily_ai_media_contract_details 合同质检门禁通过 (无不达标项)
            contract_details = api_daily_ops._daily_ai_media_contract_details(fake_rows)
            self.assertEqual(len(contract_details), 0, f"质量门禁不应有拦截项: {contract_details}")
            print(f"✅ 端到端质检门禁成功通过: details={contract_details}")


if __name__ == "__main__":
    unittest.main()
