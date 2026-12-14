import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

# 确保引入当前项目根路径
project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))

import stock_materials
from stock_materials import (
    estimate_voiceover_duration,
    pull_six_video_stock_assets,
    auto_pull_stock_for_video_row
)
import api_daily_ops


class TestVoiceoverDurationMatching(unittest.TestCase):

    def test_estimate_voiceover_duration_basic(self):
        # 1. 空文案返回兜底
        self.assertEqual(estimate_voiceover_duration(""), 30.0)
        self.assertEqual(estimate_voiceover_duration("   "), 30.0)
        self.assertEqual(estimate_voiceover_duration(None, default_duration=25.0), 25.0)

        # 2. 正常中文文案
        text_short = "大家好，今天给大家分享水稻高产栽培核心技术。"
        dur_short = estimate_voiceover_duration(text_short)
        self.assertGreaterEqual(dur_short, 5.0)
        self.assertLessEqual(dur_short, 15.0)

        # 3. 包含标点与数字的长口播文案（约160字三农政策与种植讲解）
        text_long = (
            "【全国高标准农田建设政策深度解读】"
            "2026年中央一号文件再次明确：严守18亿亩耕地红线，全方位夯实粮食安全根基！"
            "在川西平原与江汉平原，每亩高标准农田改造补贴提升至3000元以上。"
            "重点支持土壤改良、节水灌溉、农田防护林网建设，以及智能化无人农机作业通道升级。"
            "家庭农场和合作社如果连片承包超过200亩，还可叠加享受现代农机购置专项补贴与绿色种养循环奖补。"
            "想要抓住政策红利的种粮大户，务必在春耕前准备好土地流转合同与立项申报材料！"
        )
        dur_long = estimate_voiceover_duration(text_long)
        # 160字正常口播大约在 45秒 到 60秒 之间
        self.assertGreaterEqual(dur_long, 40.0)
        self.assertLessEqual(dur_long, 65.0)

        # 4. 语速加成测试
        dur_fast = estimate_voiceover_duration(text_long, speed_boost_pct=20.0)
        self.assertLess(dur_fast, dur_long)

    def test_auto_pull_stock_needed_count_expansion(self):
        long_script = "水稻种植技术。" * 40  # 约280字，时长约75s
        with patch("stock_materials.search_local_stock_materials", return_value=[]), \
             patch("stock_materials.pull_stock_materials_by_business_type") as mock_pull:
            mock_pull.return_value = {"items": []}
            auto_pull_stock_for_video_row(
                title="水稻高产栽培",
                copywriting=long_script,
                topic="水稻种植",
                needed_count=4
            )
            # 验证 needed_count 被动态扩充（应大于4）
            call_kwargs = mock_pull.call_args[1]
            actual_count = call_kwargs.get("count")
            self.assertGreater(actual_count, 10)

    def test_pull_six_video_stock_assets_dynamic_duration(self):
        # 模拟 2 行测试数据：一行短文案，一行长文案
        test_rows = [
            {
                "title": "短视频_短文案",
                "copywriting": "大家好，这是极短文案。",
                "raw": {
                    "account_plan_key": "douyin_1",
                    "title": "短视频_短文案"
                }
            },
            {
                "title": "短视频_长文案",
                "copywriting": (
                    "2026年最新高标准农田建设补贴全面发放，川西平原核心示范区，"
                    "每亩补贴高达3000元，支持节水灌溉与智慧农机作业，"
                    "连片种植超过500亩的专业合作社享受绿色直补通道！"
                    "赶快点赞收藏，跟上现代智慧农业高质量发展大潮！"
                ),
                "raw": {
                    "account_plan_key": "wechat_1",
                    "title": "短视频_长文案"
                }
            }
        ]

        # 模拟下载和探测函数
        cand_idx = [0]
        def mock_search_videos(*args, **kwargs):
            cand_idx[0] += 1
            cid = f"cand_{cand_idx[0]}"
            return [{
                "id": cid,
                "url": f"https://example.com/{cid}.mp4",
                "download_url": f"https://example.com/{cid}.mp4",
                "duration": 6.5
            }]

        with patch("stock_materials.search_stock_videos", side_effect=mock_search_videos), \
             patch("stock_materials.download_stock_asset", return_value=True), \
             patch("stock_materials.probe_duration", return_value=6.5), \
             patch("stock_materials.is_stock_asset_used", return_value=False), \
             patch("pathlib.Path.exists", return_value=True):

            test_out_dir = Path(tempfile.gettempdir()) / "test_stock_assets"
            test_out_dir.mkdir(parents=True, exist_ok=True)
            summary = pull_six_video_stock_assets(
                rows=test_rows,
                image_count=0,
                video_count=4,
                out_root=test_out_dir
            )

            self.assertTrue(summary["success"])
            self.assertEqual(len(summary["row_results"]), 2)
            self.assertTrue(summary["all_duration_matched"])

            row1 = test_rows[0]["raw"]
            row2 = test_rows[1]["raw"]

            # 验证 row2 (长文案) 的素材时长满足口播时长
            self.assertGreaterEqual(row2["accumulated_video_duration"], row2["estimated_voiceover_duration"])
            self.assertTrue(row2["duration_matched"])
            self.assertGreaterEqual(row2["accumulated_video_duration"], 25.0)

            # 验证分镜视频数量动态拉足
            self.assertGreaterEqual(len(row2["material_paths"]), 4)

    def test_api_daily_ops_import(self):
        # 验证 api_daily_ops 编译和函数正常
        self.assertTrue(callable(api_daily_ops._generate_ai_media_for_rows))


if __name__ == "__main__":
    unittest.main()
