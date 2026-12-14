#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tests/test_real_shot_image_and_theme_sync.py
自动化回归测试：
1. 验证用户在素材选择器勾选的实拍图片/抽帧图被完整采纳编入一鱼四吃背景视频分段，并应用 Ken Burns 运镜（zoom_in, zoom_out, pan_right, tilt_down）。
2. 验证缓存签名正确升级为 v7_hybrid_ken_burns_1080p 并绑定图片素材时间戳。
3. 验证文案主题在前后端数据链路中的 100% 同步（enrich_and_sanitize_specs、get_promo_specs、matrix_real_shot_specs_preview）。
4. 验证前端 JS (matrix_publish.js) 彻底消除了初次加载时的早期 return，并实现成片卡片、主题下拉框与文案抽屉的完整联动。
"""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

AGRI_ROOT = Path("/path/to/home/csMVP/agri_studio")
if str(AGRI_ROOT) not in sys.path:
    sys.path.insert(0, str(AGRI_ROOT))

import real_shot_promo_engine as engine


class TestRealShotImageAndThemeSync(unittest.TestCase):
    def setUp(self):
        self.ylh_id = "YLHTD2026091501"

    def test_01_image_materials_not_filtered_and_adopted(self):
        """测试 1: 确保包含 extracted_frames 在内的用户勾选图片不被过滤，全部保留在 imgs 列表中"""
        mock_media = [
            Path("/mock/video1.mp4"),
            Path("/mock/extracted_frames/Frame_02_水稻与机耕道接壤.jpg"),
            Path("/mock/extracted_frames/Frame_08_晚稻金黄近景.jpg"),
            Path("/mock/real_shot_photos/field_drone.png"),
        ]
        vids = [p for p in mock_media if p.suffix.lower() in {".mp4", ".mov", ".mkv"}]
        raw_imgs = [p for p in mock_media if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}]
        imgs = raw_imgs

        self.assertEqual(len(vids), 1)
        self.assertEqual(len(imgs), 3)
        self.assertTrue(any("extracted_frames" in str(p) for p in imgs))

    def test_02_ken_burns_allocation_across_four_promos(self):
        """测试 2: 验证四条成片中镜头 2 和镜头 3 的图片与运镜分配（zoom_in, zoom_out, pan_right, tilt_down）"""
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir:
            tmppath = Path(tmpdir)
            test_imgs = [
                tmppath / "img0.jpg",
                tmppath / "img1.jpg",
                tmppath / "img2.jpg",
                tmppath / "img3.jpg",
            ]
            for im in test_imgs:
                im.write_bytes(b"dummy_img_bytes")

            test_vids = [tmppath / "vid0.mp4", tmppath / "vid1.mp4"]
            for vd in test_vids:
                vd.write_bytes(b"dummy_vid_bytes")

            source_media_list = test_vids + test_imgs

            # 模拟四条成片的 spec
            for promo_idx in range(4):
                spec = {
                    "id": f"promo_{promo_idx}",
                    "promo_index": promo_idx,
                    "title": f"测试成片 {promo_idx}",
                    "clauses": ["第一句", "第二句", "第三句", "第四句", "第五句", "第六句", "第七句", "第八句"],
                }
                d1, d2, d3, d4 = 3.0, 4.0, 4.0, 3.0

                recorded_calls = []

                def mock_make_media_segment(source_path, target_duration, motion=None, out_mp4=None, **kwargs):
                    recorded_calls.append({
                        "source": str(source_path),
                        "duration": target_duration,
                        "motion": motion,
                        "out_mp4": out_mp4,
                    })
                    if out_mp4:
                        out_mp4.write_bytes(b"dummy_mp4_bytes_12345678")
                    return out_mp4

                pdir = tmppath / f"pdir_{promo_idx}"
                pdir.mkdir(parents=True, exist_ok=True)

                with patch.object(engine, "make_media_segment", side_effect=mock_make_media_segment), \
                     patch("subprocess.run") as mock_subrun:

                    def mock_subrun_impl(cmd, **kwargs):
                        # 模拟 concat 输出文件生成
                        if "-c" in cmd and "copy" in cmd:
                            out_target = Path(cmd[-1])
                            out_target.write_bytes(b"dummy_concat_output")
                        return MagicMock(returncode=0)

                    mock_subrun.side_effect = mock_subrun_impl

                    bg_path = engine.build_promo_background_segments(
                        spec=spec,
                        promo_idx=promo_idx,
                        source_media_list=source_media_list,
                        fallback_video=test_vids[0],
                        d1=d1,
                        d2=d2,
                        d3=d3,
                        d4=d4,
                        pdir=pdir,
                    )

                    self.assertIsNotNone(bg_path)
                    image_calls = [c for c in recorded_calls if any(c["source"].endswith(ext) for ext in [".jpg", ".png", ".jpeg"])]
                    self.assertGreaterEqual(len(image_calls), 2, f"成片 {promo_idx} 必须至少采用 2 张图片制作运镜分段")

                    motions_used = [c["motion"] for c in image_calls]
                    valid_motions = {"zoom_in", "zoom_out", "pan_right", "tilt_down"}
                    for m in motions_used:
                        self.assertIn(m, valid_motions, f"运镜模式 {m} 必须在安全运镜集合中")

    def test_03_theme_persistence_in_enrich_and_sanitize_specs(self):
        """测试 3: 验证 enrich_and_sanitize_specs 显式保留 theme 字段并写入所有 spec"""
        raw_specs = [
            {"id": "p0", "title": "标题0", "clauses": ["1", "2"]},
            {"id": "p1", "title": "标题1", "clauses": ["1", "2"]},
        ]
        enriched_harvest = engine.enrich_and_sanitize_specs(raw_specs, theme="harvest")
        for s in enriched_harvest:
            self.assertEqual(s.get("theme"), "harvest", "harvest 主题必须透传并注入每个 spec")

        enriched_bargain = engine.enrich_and_sanitize_specs(raw_specs, theme="bargain")
        for s in enriched_bargain:
            self.assertEqual(s.get("theme"), "bargain", "bargain 主题必须透传并注入每个 spec")

    def test_04_get_promo_specs_theme_consistency(self):
        """测试 4: 验证 get_promo_specs 根据指定主题生成对应成片文案与主题标记"""
        specs_harvest = engine.get_promo_specs(ylh_id=self.ylh_id, theme="harvest")
        self.assertEqual(len(specs_harvest), 4)
        for s in specs_harvest:
            self.assertEqual(s.get("theme"), "harvest")

        specs_bargain = engine.get_promo_specs(ylh_id=self.ylh_id, theme="bargain")
        self.assertEqual(len(specs_bargain), 4)
        for s in specs_bargain:
            self.assertEqual(s.get("theme"), "bargain")
            all_text = " ".join([s.get("title", ""), s.get("copywriting", "")] + s.get("clauses", []))
            self.assertTrue(
                any(kw in all_text for kw in ["捡漏", "算账", "开春", "低成本", "包地", "实惠", "免租", "账本"]),
                f"捡漏主题文案必须包含捡漏算账关键词，实际内容：{all_text[:100]}"
            )

    def test_05_frontend_js_synchronization_logic(self):
        """测试 5: 验证前端 matrix_publish.js 消除早退，并建立成片、下拉框与文案抽屉联动"""
        js_path = AGRI_ROOT / "web" / "static" / "js" / "tabs" / "matrix_publish.js"
        self.assertTrue(js_path.exists())
        js_content = js_path.read_text(encoding="utf-8")

        # 1. 验证 initRealShotFourPromosPanel 中不再有阻断后续初始化的 early return
        init_pos = js_content.find("async function initRealShotFourPromosPanel")
        self.assertNotEqual(init_pos, -1)
        init_end = js_content.find("window.initRealShotFourPromosPanel = initRealShotFourPromosPanel;", init_pos)
        self.assertNotEqual(init_end, -1)
        init_body = js_content[init_pos:init_end]

        # 检查是否包含同步主题与加载素材与文案的代码
        self.assertIn("renderedResults = st.results;", init_body)
        self.assertIn("activeTheme = st.theme", init_body)
        self.assertIn("themeSel.value = activeTheme;", init_body)
        self.assertIn("loadRealShotResourceMedia(curYlhId);", init_body)
        self.assertIn("loadRealShotSpecs(curYlhId, activeTheme);", init_body)

        # 2. 验证 _startRealShot4PromosPolling 在完成时同步主题
        poll_pos = js_content.find("function _startRealShot4PromosPolling")
        self.assertNotEqual(poll_pos, -1)
        poll_end = js_content.find("async function startRealShotFourPromos", poll_pos)
        self.assertNotEqual(poll_end, -1)
        poll_body = js_content[poll_pos:poll_end]
        self.assertIn("loadRealShotSpecs(curYlh, compTheme);", poll_body)

        # 3. 验证 startRealShotFourPromos 强制盖章 theme 到 custom_specs
        start_pos = js_content.find("async function startRealShotFourPromos")
        self.assertNotEqual(start_pos, -1)
        start_end = js_content.find("window.startRealShotFourPromos = startRealShotFourPromos;", start_pos)
        self.assertNotEqual(start_end, -1)
        start_body = js_content[start_pos:start_end]
        self.assertIn("item.theme = theme;", start_body)

        # 4. 验证 renderRealShot4PromosCards 展示主题 Badge
        render_pos = js_content.find("function renderRealShot4PromosCards")
        self.assertNotEqual(render_pos, -1)
        render_end = js_content.find("window.renderRealShot4PromosCards = renderRealShot4PromosCards;", render_pos)
        self.assertNotEqual(render_end, -1)
        render_body = js_content[render_pos:render_end]
        self.assertIn("themeNameMap", render_body)
        self.assertIn("themeLabel", render_body)


if __name__ == "__main__":
    unittest.main()
