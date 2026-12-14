#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每日 3 条视频自动工作流回归测试。"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import agri_studio  # noqa: E402
import api_daily_ops  # noqa: E402
import api_matrix_publish  # noqa: E402
import api_video  # noqa: E402


def _post(client, payload):
    token = "test-token"
    with client.session_transaction() as sess:
        sess["write_token"] = token
    return client.post(
        "/api",
        data=json.dumps(payload),
        content_type="application/json",
        headers={"Origin": "http://127.0.0.1:8899", "X-Agri-Studio-Token": token},
    )


class DailyVideoWorkflowTests(unittest.TestCase):
    def test_status_action_returns_daily_run(self):
        client = agri_studio.app.test_client()
        with patch("api_daily_ops.latest_daily_video_status", return_value={"success": True, "has_run": False, "run": {}}):
            data = _post(client, {"action": "daily_video_workflow_status"}).get_json()
        self.assertTrue(data["success"])
        self.assertFalse(data["has_run"])

    def test_start_action_uses_hotspot_list_and_workflow(self):
        client = agri_studio.app.test_client()
        fake_videos = [{"title": "三农热点", "asr_text": "农业内容", "usable_for_ai": True}]
        with patch("agri_studio.get_hotspot_list_real") as mocked_list, patch("api_daily_ops.start_daily_video_workflow") as mocked_start:
            mocked_list.return_value.get_json.return_value = fake_videos
            mocked_start.return_value = {"success": True, "run": {"run_id": "daily_video_test", "rows": []}}
            data = _post(client, {"action": "daily_video_workflow_start", "count": 9}).get_json()
        self.assertTrue(data["success"])
        mocked_start.assert_called_once()
        kwargs = mocked_start.call_args.kwargs
        self.assertEqual(kwargs["videos"], fake_videos)
        self.assertEqual(kwargs["count"], 9)

    def test_frontend_has_daily_video_panel(self):
        html = (ROOT / "web/tabs/ai_fast_mix.html").read_text(encoding="utf-8")
        js = (ROOT / "web/static/js/tabs/matrix_publish.js").read_text(encoding="utf-8")
        self.assertIn("dailyVideoWorkflowPanel", html)
        self.assertIn("dailyVideoAiMediaReview", html)
        self.assertIn("每日视频自动生产", html)
        self.assertIn("资源/需求", html)
        self.assertIn("政策/技术/补贴/知识", html)
        self.assertIn("daily_video_workflow_start", js)
        self.assertIn("daily_video_workflow_confirm_ai_media", js)
        self.assertIn("dailyVideoWorkflowStatus", js)
        self.assertIn("dailyVideoRowTypeBadge", js)
        self.assertIn("dailyVideoResumeAiBtn", html)
        self.assertIn("dailyVideoResumeAiRecovery", js)
        self.assertIn("daily_video_resume_ai_recovery", js)

    def test_confirm_ai_media_action_is_routed(self):
        client = agri_studio.app.test_client()
        with patch("api_daily_ops.confirm_daily_video_ai_media", return_value={"success": True, "run": {"run_id": "daily_video_test"}}) as mocked_confirm:
            data = _post(client, {"action": "daily_video_workflow_confirm_ai_media", "selected_item_ids": ["daily_ai_1_1_x"]}).get_json()
        self.assertTrue(data["success"])
        mocked_confirm.assert_called_once_with(selected_item_ids=["daily_ai_1_1_x"])

    def test_resume_ai_recovery_action_is_routed(self):
        client = agri_studio.app.test_client()
        with patch(
            "api_daily_ops.resume_latest_daily_ai_recovery",
            return_value={"success": True, "recoverable_count": 2},
        ) as mocked_resume:
            data = _post(client, {"action": "daily_video_resume_ai_recovery"}).get_json()
        self.assertTrue(data["success"])
        self.assertEqual(data["recoverable_count"], 2)
        mocked_resume.assert_called_once_with(date_value=None)

    def test_failed_current_run_allows_stale_composing_recovery_snapshot(self):
        snapshot = {
            "recovery_id": "daily_video_20260728_124953",
            "status": "composing",
            "rows": [{
                "title": "恢复测试",
                "copywriting": "完整口播。",
                "topic": "#三农",
                "raw": {
                    "ai_media_generation": {
                        "image_count": 1,
                        "video_count": 2,
                        "planned_images": 3,
                        "planned_videos": 2,
                        "strict_image_binding": False,
                    },
                    "material_slots": [
                        {"path": "/tmp/a.jpg", "type": "image"},
                        {"path": "/tmp/a.mp4", "type": "video"},
                        {"path": "/tmp/b.mp4", "type": "video"},
                    ],
                },
            }],
            "ai_media": {"items": []},
        }
        with patch("api_daily_ops.AI_RECOVERY_DIR") as recovery_dir, \
             patch("api_daily_ops._read_json") as read_json, \
             patch("api_daily_ops.api_matrix_publish.list_state", return_value={"materials": {"items": []}}), \
             patch("api_daily_ops.api_matrix_publish.create_fast_mix_job", return_value={"success": True, "job_id": "job_recovered"}), \
             patch("api_daily_ops._write_json"):
            recovery_dir.exists.return_value = True
            recovery_dir.glob.return_value = [Path("/tmp/daily_video_20260728_124953.json")]
            read_json.side_effect = lambda path, default: (
                {"run_id": snapshot["recovery_id"], "status": "failed"}
                if path == api_daily_ops.CURRENT_RUN_FILE else snapshot
            )
            result = api_daily_ops.resume_latest_daily_ai_recovery("20260728")

        self.assertTrue(result["success"])

    def test_resume_ai_recovery_uses_bound_text_and_materials(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            recovery_dir = root / "recovery"
            runs_dir = root / "runs"
            recovery_dir.mkdir()
            material_paths = []
            material_slots = []
            for index, kind in enumerate(["image", "image", "image", "video", "video"]):
                suffix = ".jpg" if kind == "image" else ".mp4"
                path = root / f"slot_{index}{suffix}"
                path.write_bytes(b"test-media")
                material_paths.append(str(path))
                material_slots.append({"path": str(path), "slot_index": index, "type": kind})
            row = {
                "title": "恢复标题",
                "copywriting": "这是保存完整的恢复口播文案，用于确认续合成不会重新生成素材。",
                "topic": "#土地流转 #农业信息",
                "raw": {
                    "path_lane": "ai",
                    "content_verification": {"verdict": "pass"},
                    "material_paths": material_paths,
                    "material_slots": material_slots,
                    "ai_media_generation": {
                        "complete": True,
                        "image_count": 3,
                        "video_count": 2,
                        "planned_image_count": 3,
                        "planned_video_count": 2,
                    },
                },
            }
            snapshot = {
                "recovery_id": "daily_video_20260724_120000",
                "date": "20260724",
                "status": "ready",
                "rows": [row],
                "ai_media": {"items": [{"id": "m1", "path": material_paths[0]}]},
                "pending_composition": {"template_id": "ai_speed"},
                "path_config": {"real_count": 0, "ai_count": 1},
            }
            (recovery_dir / "daily_video_20260724_120000.json").write_text(
                json.dumps(snapshot, ensure_ascii=False),
                encoding="utf-8",
            )

            def fake_start(run, material_items):
                run["status"] = "running"
                run["job_ids"] = ["recovery_job"]
                return {"success": True, "job_id": "recovery_job"}

            with patch("api_daily_ops.AI_RECOVERY_DIR", recovery_dir), \
                 patch("api_daily_ops.CURRENT_RUN_FILE", root / "current.json"), \
                 patch("api_daily_ops.RUNS_DIR", runs_dir), \
                 patch("api_daily_ops.api_matrix_publish.list_state", return_value={"materials": {"items": []}}), \
                 patch("api_daily_ops._material_summary", return_value={"valid": 0}), \
                 patch("api_daily_ops._daily_start_mix_job_for_run", side_effect=fake_start):
                result = api_daily_ops.resume_latest_daily_ai_recovery("20260724")

        self.assertTrue(result["success"])
        self.assertEqual(result["recoverable_count"], 1)
        self.assertEqual(result["run"]["rows"][0]["title"], "恢复标题")
        self.assertEqual(result["run"]["rows"][0]["topic"], "#土地流转 #农业信息")
        self.assertEqual(result["run"]["rows"][0]["raw"]["material_paths"], material_paths)

    def test_legacy_recovery_restores_asr_text_and_only_positive_images(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            passes_file = root / "passes.jsonl"
            audits_file = root / "audits.jsonl"
            grok_root = root / "daily_grok"
            recovery_dir = root / "recovery"
            mix_jobs_file = root / "mix_jobs.json"
            image_dir = root / "image" / "20260724"
            grok_dir = grok_root / "grok_video_1_120500"
            image_dir.mkdir(parents=True)
            grok_dir.mkdir(parents=True)
            recovery_dir.mkdir()
            mix_jobs_file.write_text("{}", encoding="utf-8")
            pass_ts = datetime(2026, 7, 24, 12, 0, 0).timestamp()
            passes_file.write_text(json.dumps({
                "ts": pass_ts,
                "source": "daily_ops_final",
                "title": "承包地前先算账",
                "voiceover_text": "这是从最终审证记录恢复的完整口播。",
                "topic": "承包流转地风险",
                "verdict": "warn",
            }, ensure_ascii=False) + "\n", encoding="utf-8")
            audit_lines = []
            for index, audit_type in enumerate(("positive", "negative", "positive"), 1):
                image_path = image_dir / f"20260724_12000{index}_slot.jpeg"
                image_path.write_bytes(b"image")
                audit_lines.append(json.dumps({
                    "time": f"2026-07-24 12:00:0{index}",
                    "type": audit_type,
                    "path": str(image_path),
                    "prompt": "文案原句：先算清楚。封面钩子：承包地前先算账；取景原则：严格绑定。",
                }, ensure_ascii=False))
            audits_file.write_text("\n".join(audit_lines) + "\n", encoding="utf-8")
            for index in (1, 2):
                video_path = grok_dir / f"media_{index}.mp4"
                video_path.write_bytes(b"video")
                os.utime(video_path, (pass_ts + 120, pass_ts + 120))
            (grok_dir / "prompts.json").write_text(
                json.dumps(["提示词1", "提示词2"], ensure_ascii=False),
                encoding="utf-8",
            )

            with patch("api_daily_ops.ASR_PASSES_FILE", passes_file), \
                 patch("api_daily_ops.AI_MEDIA_LEARNINGS_FILE", audits_file), \
                 patch("api_daily_ops.DAILY_GROK_ROOT", grok_root), \
                 patch("api_daily_ops.MIX_JOBS_FILE", mix_jobs_file), \
                 patch("api_daily_ops.AI_RECOVERY_DIR", recovery_dir):
                snapshot = api_daily_ops._build_legacy_daily_ai_recovery("20260724")

        self.assertIsNotNone(snapshot)
        self.assertEqual(snapshot["rows"][0]["title"], "承包地前先算账")
        self.assertEqual(snapshot["rows"][0]["copywriting"], "这是从最终审证记录恢复的完整口播。")
        self.assertEqual(snapshot["rows"][0]["raw"]["ai_media_generation"]["image_count"], 2)
        self.assertEqual(snapshot["rows"][0]["raw"]["ai_media_generation"]["video_count"], 2)
        self.assertEqual(len(snapshot["rows"][0]["raw"]["material_paths"]), 4)
        self.assertIn("#土地流转", snapshot["rows"][0]["topic"])

    def test_start_auto_confirms_ai_media_and_starts_mix_when_generated(self):
        rows = [
            *[
                {"title": f"真实资源{i}", "copywriting": "真实资源文案", "raw": {"source_type": "real_resource_profile", "allow_ai_material": False, "requires_real_material": True}}
                for i in range(1, 4)
            ],
            *[
                {"title": f"经营科普{i}", "copywriting": "经营科普文案", "raw": {"source_type": "ai_generated_general_content", "allow_ai_material": True, "requires_ai_media_review": True}}
                for i in range(1, 7)
            ],
        ]
        selected_resources = [{"id": f"profile_{i}"} for i in range(1, 4)]
        ai_item = {"id": "daily_ai_4_1_abcd", "path": "/tmp/daily_ai_seedream.png", "type": "image", "selected": True, "row_index": 4}
        with tempfile.TemporaryDirectory() as tmpdir, \
             patch("api_daily_ops.CURRENT_RUN_FILE", Path(tmpdir) / "current.json"), \
             patch("api_daily_ops.RUNS_DIR", Path(tmpdir) / "runs"), \
             patch("api_daily_ops._material_summary", return_value={"valid": 3}), \
             patch("api_daily_ops._build_daily_rows", return_value=(rows, selected_resources, [], {"total":9,"real_count":3,"ai_count":6})), \
             patch("api_daily_ops._list_douyin_accounts", return_value=[]), \
             patch("api_daily_ops._expand_rows_for_accounts", return_value=rows), \
             patch("api_daily_ops._daily_material_mode", return_value="ai_image"), \
             patch("api_daily_ops.api_matrix_publish.list_state", return_value={"materials": {"items": []}}), \
             patch("api_daily_ops._assign_library_materials_to_real_rows"), \
             patch("api_daily_ops._generate_ai_media_for_rows", return_value={"items": [ai_item], "results": [], "config": {}}), \
             patch("api_daily_ops.api_matrix_publish.create_fast_mix_job") as mocked_create:
            # _build returns (rows, selected_resources, selected_hotspots, plan_meta)
            result = api_daily_ops.start_daily_video_workflow(videos=[], resources=[], count=9)
        self.assertTrue(result["success"])
        self.assertEqual(result["run"]["target_count"], 9)
        self.assertEqual(result["run"]["daily_plan"]["real_rows"], 3)
        self.assertEqual(result["run"]["daily_plan"]["ai_rows"], 6)
        # 手工确认已取消，状态应直接进入合成或完成
        self.assertNotEqual(result["run"]["status"], "awaiting_ai_media_confirmation")
        # 自动确认合成（默认）：直接进入合成，不等待人工
        self.assertIn("双路径编排已启动", result["message"])
        mocked_create.assert_not_called()

    def test_start_backfills_ai_video_when_real_resource_missing(self):
        """没有可拍真实资源时不再因素材库条数不足整轮失败，名额改由 AI 视频补上。"""
        with patch("api_daily_ops._collect_profile_media_paths", return_value=[]):
            plan = api_daily_ops._plan_real_slot_backfill(1, 0, [])
        self.assertEqual(plan["backfill_count"], 1)
        self.assertEqual(plan["want_ai"], 1)
        self.assertIn("AI 演示视频", plan["reason"])

    def test_start_auto_fallback_when_ai_media_fails(self):
        """When AI media generation fails and DAILY_VIDEO_AUTO_FALLBACK=True, it should auto-degrade to library materials instead of blocking."""
        rows = [
            *[
                {"title": f"真实资源{i}", "copywriting": "真实资源文案", "raw": {"source_type": "real_resource_profile", "allow_ai_material": False, "requires_real_material": True}}
                for i in range(1, 4)
            ],
            *[
                {"title": f"经营科普{i}", "copywriting": "经营科普文案", "raw": {"source_type": "ai_generated_general_content", "allow_ai_material": True, "requires_ai_media_review": True}}
                for i in range(1, 7)
            ],
        ]
        selected_resources = [{"id": f"profile_{i}"} for i in range(1, 4)]
        with tempfile.TemporaryDirectory() as tmpdir, \
             patch("api_daily_ops.CURRENT_RUN_FILE", Path(tmpdir) / "current.json"), \
             patch("api_daily_ops.RUNS_DIR", Path(tmpdir) / "runs"), \
             patch("api_daily_ops._material_summary", return_value={"valid": 3}), \
             patch("api_daily_ops._build_daily_rows", return_value=(rows, selected_resources, [], {"total":9,"real_count":3,"ai_count":6})), \
             patch("api_daily_ops._list_douyin_accounts", return_value=[]), \
             patch("api_daily_ops.api_matrix_publish.list_state", return_value={"materials": {"items": []}}), \
             patch("api_daily_ops._generate_ai_media_for_rows", return_value={"items": [], "results": [], "config": {}}), \
             patch("api_daily_ops._daily_start_mix_job_for_run", return_value={"success": True, "job_id": "test_job", "job": {"status": "queued"}}), \
             patch("api_daily_ops.DAILY_VIDEO_AUTO_FALLBACK", True):
            result = api_daily_ops.start_daily_video_workflow(videos=[], resources=[], count=9)
        self.assertTrue(result["success"], f"Expected success but got: {result.get('error', 'unknown')}")
        # Auto-fallback should set fallback_reason on ai_media
        ai_media = result.get("run", {}).get("ai_media", {})
        self.assertTrue(ai_media.get("auto_fallback") or ai_media.get("fallback_reason"),
                       f"Expected auto_fallback flag in ai_media: {ai_media}")

    def test_confirm_ai_media_starts_mix_after_selection(self):
        run = {
            "run_id": "daily_video_test",
            "status": "starting",  # 手工确认已取消
            "rows": [{"title": "经营科普", "copywriting": "经营科普文案", "raw": {}}],
            "ai_media": {"items": [{"id": "daily_ai_1_1_abcd", "path": "/tmp/daily_ai_seedream.png", "type": "image", "selected": True, "row_index": 1}]},
            "pending_composition": {"account_ids": [], "schedule": False, "publish_time": ""},
        }
        with tempfile.TemporaryDirectory() as tmpdir, \
             patch("api_daily_ops.CURRENT_RUN_FILE", Path(tmpdir) / "current.json"), \
             patch("api_daily_ops.RUNS_DIR", Path(tmpdir) / "runs"), \
             patch("api_daily_ops.api_matrix_publish.list_state", return_value={"materials": {"items": []}}), \
             patch("api_daily_ops.api_matrix_publish.create_fast_mix_job", return_value={"success": True, "job_id": "job_test", "job": {"id": "job_test", "status": "queued"}}):
            api_daily_ops._ensure()
            api_daily_ops._write_json(api_daily_ops.CURRENT_RUN_FILE, run)
            result = api_daily_ops.confirm_daily_video_ai_media(["daily_ai_1_1_abcd"])
        self.assertTrue(result["success"])
        self.assertEqual(result["run"]["status"], "running")
        self.assertEqual(result["run"]["rows"][0]["raw"]["material_paths"], ["/tmp/daily_ai_seedream.png"])
        self.assertEqual(result["run"]["ai_media"]["confirmed_count"], 1)

    def test_daily_rows_use_three_real_resource_or_demand_and_six_ai_recreation(self):
        resources = [
            {
                "id": "profile_1",
                "category": "land",
                "category_label": "土地信息",
                "title": "温江120亩水浇地出租",
                "address": "成都市温江区某村",
                "area": "120亩",
                "price": "面议",
                "transaction_method": "出租合作",
                "intent": "适合粮油种植，水电路条件待现场核验，联系电话13812345678",
                "confidence": 0.9,
            },
            {
                "id": "profile_2",
                "category": "facility",
                "category_label": "农业设施",
                "title": "郫都大棚出租",
                "address": "成都郫都",
                "area": "20亩",
                "transaction_method": "出租",
                "intent": "适合蔬菜育苗",
                "confidence": 0.8,
            },
            {
                "id": "profile_3",
                "category": "demand",
                "category_label": "采购需求",
                "title": "求租成都周边大棚",
                "address": "成都周边",
                "area": "10亩起",
                "transaction_method": "求租合作",
                "intent": "需要水电齐全，联系电话13812345678",
                "confidence": 0.7,
            },
        ]
        with patch("api_daily_ops.call_deepseek", None):
            rows, selected_resources, selected_hotspots = api_daily_ops._build_daily_rows(videos=[], resources=resources, count=9)
        self.assertEqual(len(rows), 9)
        self.assertEqual([r["id"] for r in selected_resources], ["profile_1", "profile_2", "profile_3"])
        self.assertEqual(selected_hotspots, [])
        real_rows = [r for r in rows if r["raw"]["source_type"] == "real_resource_profile"]
        ai_rows = [r for r in rows if r["raw"]["source_type"] == "ai_generated_general_content"]
        self.assertEqual(len(real_rows), 3)
        self.assertEqual(len(ai_rows), 6)
        self.assertTrue(all(r["raw"]["requires_real_material"] for r in real_rows))
        self.assertTrue(all(r["raw"]["allow_ai_material"] is False for r in real_rows))
        self.assertTrue(all(r["raw"]["requires_ai_media_review"] for r in ai_rows))
        self.assertIn("真实需求", real_rows[2]["title"])
        self.assertNotIn("13812345678", rows[0]["copywriting"])

    def test_account_variants_keep_direction_and_target_accounts(self):
        base_rows = [{
            "title": "真实资源：温江120亩水浇地出租",
            "copywriting": "位置在温江。面积120亩。出租合作可沟通。请先现场核验。",
            "topic": "#农业资源 #土地流转",
            "raw": {"source_type": "real_resource_profile"},
        }]
        accounts = [
            {"id": "dy_1", "nickname": "芋灵辉农业流转", "platform": "douyin"},
            {"id": "dy_2", "nickname": "智慧农业三农专家", "platform": "douyin"},
            {"id": "dy_3", "nickname": "天府粮仓农业机械", "platform": "douyin"},
        ]
        rows = api_daily_ops._expand_rows_for_accounts(base_rows, accounts)
        self.assertEqual(len(rows), 3)
        self.assertEqual({r["raw"]["target_account_id"] for r in rows}, {"dy_1", "dy_2", "dy_3"})
        self.assertEqual(len({r["copywriting"] for r in rows}), 3)
        self.assertEqual(len({r["raw"]["campaign_group"] for r in rows}), 1)
        self.assertTrue(all(r["raw"]["same_direction_variant"] for r in rows))

    def test_ai_media_generation_uses_hotspot_doubao_config_for_ai_rows_only(self):
        rows = [
            {"title": "真实资源", "copywriting": "真实资源文案", "raw": {"source_type": "real_resource_profile", "allow_ai_material": False}},
            {"title": "经营科普", "copywriting": "经营科普文案", "raw": {"source_type": "ai_generated_general_content", "allow_ai_material": True}},
        ]
        fake_result = {
            "success": True,
            "type": "image",
            "model": "doubao-seedream-5.0-litem",
            "media": {"path": "/tmp/daily_ai_seedream.png"},
        }
        with patch("api_daily_ops.DAILY_VIDEO_MATERIAL_MODE", "ai_image"), \
             patch("api_daily_ops._daily_ai_image_count", return_value=1), \
             patch("api_daily_ops._daily_ai_video_count", return_value=0), \
             patch("api_daily_ops.api_ai_media_generation.config_status", return_value={"success": True, "image_model": "doubao-seedream-5.0-litem", "video_model": "doubao-seedance-2.0-mini"}), \
             patch("api_daily_ops.api_ai_media_generation.generate_image", return_value=fake_result) as mocked_generate, \
             patch("api_daily_ops.api_matrix_publish.register_media_path", return_value={"success": True, "media_id": "m1", "url": "/media/m1"}):
            result = api_daily_ops._generate_ai_media_for_rows(rows)
        mocked_generate.assert_called_once()
        self.assertEqual(result["items"][0]["model"], "doubao-seedream-5.0-litem")
        self.assertNotIn("material_paths", rows[0].get("raw") or {})
        self.assertEqual(rows[1]["raw"]["material_paths"], ["/tmp/daily_ai_seedream.png"])
        self.assertEqual(rows[1]["raw"]["ai_media_generation"].get("planned_images"), 1)
        self.assertEqual(rows[1]["raw"]["ai_media_generation"].get("planned_videos"), 0)

    def test_ai_media_contract_rejects_partial_three_images_two_videos(self):
        row = {
            "title": "流转地避坑",
            "copywriting": "核对地类、排水和合同。",
            "raw": {
                "ai_media_generation": {
                    "success": True,
                    "image_count": 1,
                    "video_count": 0,
                    "planned_images": 3,
                    "planned_videos": 2,
                },
                "material_slots": [{"path": "/tmp/one.jpeg", "type": "image", "slot_index": 0}],
            },
        }

        errors = api_daily_ops._daily_ai_media_contract_errors([row])

        self.assertEqual(len(errors), 1)
        self.assertIn("图片1/3、视频0/2", errors[0])

    def test_text_carrier_image_prompts_use_three_distinct_safe_scenes(self):
        meta = {
            "geo_enable": "中国乡村农业现场",
            "geo_neg": "无关城市建筑",
            "anchors": [{
                "anchor": "土地流转合同装订资料平放在木桌",
                "sentence": "签合同前核对用途、期限和退出责任。",
                "shot_type": "特写",
                "binding_terms": "土地流转合同、装订资料",
            }],
        }

        prompts = [api_daily_ops._build_variant_prompt(meta, i) for i in range(3)]

        self.assertEqual(len(set(prompts)), 3)
        self.assertIn("素色资料夹", prompts[0])
        self.assertIn("农业地块边界", prompts[1])
        self.assertIn("排水沟与通行道路", prompts[2])
        self.assertIn("禁止出现任何可识别的汉字、字母、数字", prompts[0])
        self.assertIn("文字载体禁入", prompts[1])
        self.assertIn("文字载体禁入", prompts[2])

    def test_one_image_two_videos_can_degrade_into_composition(self):
        row = {
            "title": "土地流转避坑",
            "raw": {
                "ai_media_generation": {
                    "image_count": 1,
                    "video_count": 2,
                    "planned_images": 3,
                    "planned_videos": 2,
                    "strict_image_binding": False,
                },
                "material_slots": [
                    {"path": "/tmp/one.jpeg", "type": "image"},
                    {"path": "/tmp/one.mp4", "type": "video"},
                    {"path": "/tmp/two.mp4", "type": "video"},
                ],
            },
        }

        errors = api_daily_ops._daily_ai_media_contract_errors([row])

        self.assertEqual(errors, [])
        self.assertTrue(row["raw"]["ai_media_generation"]["few_image_degraded"])

    def test_ai_media_preflight_rejects_non_plan_endpoint_before_spending_image_quota(self):
        rows = [{
            "title": "流转地避坑",
            "copywriting": "核对地类、排水和合同。",
            "raw": {"path_lane": "ai", "allow_ai_material": True},
        }]
        invalid_config = {
            "success": True,
            "video_base_valid": False,
            "video_base_url": "https://ark.cn-beijing.volces.com/api/v3",
        }

        with patch("api_daily_ops._daily_material_mode", return_value="mixed"), \
             patch("api_daily_ops.api_ai_media_generation.config_status", return_value=invalid_config), \
             patch("api_daily_ops.api_ai_media_generation.generate_image") as mocked_image, \
             patch("api_daily_ops.api_ai_media_generation.generate_video") as mocked_video:
            result = api_daily_ops._generate_ai_media_for_rows(rows)

        self.assertEqual(result["items"], [])
        self.assertFalse(rows[0]["raw"]["ai_media_generation"]["success"])
        self.assertIn("端点配置无效", rows[0]["raw"]["ai_media_generation"]["error"])
        mocked_image.assert_not_called()
        mocked_video.assert_not_called()

    def test_mix_gate_rejects_partial_ai_media_before_job_creation(self):
        row = {
            "title": "流转地避坑",
            "copywriting": "核对地类、排水和合同。",
            "raw": {
                "content_verification": {"verdict": "pass"},
                "ai_media_generation": {
                    "success": False,
                    "image_count": 1,
                    "video_count": 0,
                    "planned_images": 3,
                    "planned_videos": 2,
                },
            },
        }
        run = {"rows": [row], "pending_composition": {}}

        with patch("api_daily_ops.api_matrix_publish.create_fast_mix_job") as mocked_create:
            result = api_daily_ops._daily_start_mix_job_for_run(run, [])

        self.assertFalse(result["success"])
        self.assertIn("AI素材未完整达到计划", result["error"])
        mocked_create.assert_not_called()

    def test_mix_gate_rejects_any_rejected_platform_variant(self):
        rows = [
            {"title": "抖音版", "copywriting": "文案", "raw": {"content_verification": {"verdict": "reject"}}},
            {"title": "视频号版", "copywriting": "文案", "raw": {"content_verification": {"verdict": "pass"}}},
        ]
        run = {"rows": rows, "pending_composition": {}}

        with patch("api_daily_ops.api_matrix_publish.create_fast_mix_job") as mocked_create:
            result = api_daily_ops._daily_start_mix_job_for_run(run, [])

        self.assertFalse(result["success"])
        self.assertIn("整组选题禁止合成", result["error"])
        mocked_create.assert_not_called()

    def test_matrix_validator_enforces_declared_ai_material_counts(self):
        row = {
            "title": "流转地避坑",
            "copywriting": "核对地类、排水和合同。",
            "raw": {
                "required_material_counts": {"image": 3, "video": 2},
                "material_paths": ["/tmp/one.jpeg"],
                "material_slots": [{"path": "/tmp/one.jpeg", "type": "image", "slot_index": 0}],
            },
        }
        items = [{"path": "/tmp/one.jpeg", "selected": True}]

        with patch("api_matrix_publish._valid_material_items", return_value=items), \
             patch("api_matrix_publish._material_paths_for_row", return_value=["/tmp/one.jpeg"]):
            _, _, error = api_matrix_publish._validate_fast_mix_request([row], items)

        self.assertIn("图片1/3、视频0/2", error)

    def test_matrix_validator_accepts_one_image_with_two_videos(self):
        row = {
            "title": "弹性降级成片",
            "copywriting": "根据实际口播时长动态调整素材展示时间。",
            "raw": {
                "required_material_counts": {"image": 3, "video": 2},
                "material_paths": ["/tmp/one.jpeg", "/tmp/one.mp4", "/tmp/two.mp4"],
                "material_slots": [
                    {"path": "/tmp/one.jpeg", "type": "image", "slot_index": 0},
                    {"path": "/tmp/one.mp4", "type": "video", "slot_index": 1},
                    {"path": "/tmp/two.mp4", "type": "video", "slot_index": 2},
                ],
            },
        }
        items = [
            {"path": "/tmp/one.jpeg", "selected": True},
            {"path": "/tmp/one.mp4", "selected": True},
            {"path": "/tmp/two.mp4", "selected": True},
        ]

        with patch("api_matrix_publish._valid_material_items", return_value=items), \
             patch("api_matrix_publish._material_paths_for_row", return_value=[item["path"] for item in items]):
            normalized, _, error = api_matrix_publish._validate_fast_mix_request([row], items)

        self.assertEqual(error, "")
        self.assertEqual(len(normalized), 1)

    def test_library_video_mode_assigns_only_video_materials(self):
        rows = [
            {"title": "经营科普", "copywriting": "经营科普文案", "raw": {"source_type": "ai_generated_general_content", "allow_ai_material": True}},
        ]
        materials = [
            {"path": "/tmp/daily_photo.png", "selected": True},
            {"path": "/tmp/daily_clip.mp4", "selected": True},
        ]
        def fake_is_file(self):
            return str(self).endswith((".png", ".mp4"))
        with patch("api_daily_ops.Path.is_file", fake_is_file), \
             patch("api_daily_ops.api_matrix_publish.is_sensitive_media_path", return_value=False), \
             patch("api_daily_ops.api_matrix_publish.is_readable_media_path", return_value=True):
            ok = api_daily_ops._assign_library_materials_to_ai_rows(rows, materials, video_only=True)
        self.assertTrue(ok)
        self.assertEqual(rows[0]["raw"]["material_paths"], ["/tmp/daily_clip.mp4"])
        self.assertEqual(rows[0]["raw"]["material_source"], "matrix_video_library_only")

    def test_high_risk_hotspot_gets_traceable_cautious_copy(self):
        video = {
            "title": "自制除草配方，地里干净没杂草",
            "asr_text": "一分钱不花，效果比买的还要强，自己配置除草剂。",
            "source": "抖音",
            "author_name": "种植作者",
            "video_url": "https://www.douyin.com/video/test",
            "captured_at": "2026-06-29T05:00:00",
        }
        row = api_daily_ops._build_row(video, 1)
        card = row["raw"]["evidence_card"]
        self.assertEqual(card["review_status"], "need_human")
        self.assertIn("农药除草安全", card["risk_flags"])
        self.assertTrue(row["raw"]["needs_human_review"])
        self.assertIn("不能直接照搬结论", row["copywriting"])
        self.assertNotIn("自制除草配方，地里干净没杂草", row["copywriting"])
        self.assertNotIn("效果比买的还要强", row["copywriting"])
        self.assertNotIn("一分钱不花", row["copywriting"])

    def test_high_risk_hotspots_are_skipped_for_auto_selection(self):
        videos = [
            {"title": "自制除草配方", "asr_text": "一分钱不花自己配置除草剂", "video_url": "bad"},
            {"title": "大棚排水管理经验", "asr_text": "雨季前检查沟渠、棚膜和排水口，避免积水影响根系。", "video_url": "good"},
        ]
        selected = api_daily_ops._select_hotspots(videos, count=2)
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["video_url"], "good")

    def test_compact_publish_title_removes_hashtags_and_suffix(self):
        title = "热点二创：国家扶持15种药材，前景好种植不吃亏 #新农人 #乡村振兴｜现场条件版"
        compact = api_matrix_publish._compact_publish_title(title)
        self.assertLessEqual(len(compact), 24)
        self.assertNotIn("#", compact)
        self.assertNotIn("｜", compact)

    def test_hotspot_copy_does_not_read_original_title_or_hashtags(self):
        video = {
            "title": "共建共享农场是好事还是不好的事#向前农场日记 #三农热点话题",
            "asr_text": "共建共享农场需要看参与边界、管理责任和退出方式。",
            "source": "抖音",
            "author_name": "向前农场日记",
            "video_url": "https://www.douyin.com/video/test2",
        }
        row = api_daily_ops._build_row(video, 1)
        self.assertNotIn("#", row["copywriting"])
        self.assertNotIn("共建共享农场是好事还是不好的事", row["copywriting"])
        self.assertIn("共享农场", row["title"])

    def test_hotspot_copy_does_not_use_original_asr_voice(self):
        video = {
            "title": "返乡创业真实案例",
            "asr_text": "如果你也想返乡创业，你不妨把我这个视频听完。",
            "source": "抖音",
            "author_name": "某作者",
            "video_url": "https://www.douyin.com/video/test3",
        }
        row = api_daily_ops._build_row(video, 1)
        self.assertNotIn("我这个视频", row["copywriting"])
        self.assertNotIn("听完", row["copywriting"])
        self.assertIn("重点看", row["copywriting"])

    def test_ai_media_prompt_blurs_text_without_blank_carriers(self):
        row = {"title": "共享农场值不值", "copywriting": "查看规范合同文本", "raw": {}}
        anchors = [{"sentence": "查看规范合同文本", "anchor": "纸质合同资料", "shot_type": "特写", "key_number": ""}]
        with patch("api_daily_ops._extract_visual_anchors_from_copy", return_value=anchors):
            meta = api_daily_ops._ai_media_prompt_for_row(row)
        prompt = api_daily_ops._build_variant_prompt(meta, 0)
        self.assertIn("禁止的是清晰可读的具体汉字", prompt)
        self.assertIn("不得生成空白白纸", prompt)
        self.assertNotIn("禁止文字、字幕", prompt)
        self.assertNotIn("#", prompt)

    def test_visual_anchors_are_bound_to_voiceover_not_llm_hallucinations(self):
        copywriting = (
            "流转地别只看租金，拿错地类可能整改。"
            "先查权属资料和地类用途。"
            "再看雨后是否积水，水电路能不能正常使用。"
            "合同写清期限、设施归属、提前退出和违约责任。"
        )
        hallucinated = {
            "anchors": [
                {"sentence": "平移式适配长条形地块", "anchor": "长条形田上的平移喷灌", "shot_type": "远景"},
                {"sentence": "支轴式适配方形地块", "anchor": "方田上的中心支轴喷灌", "shot_type": "中景"},
                {"sentence": "自动喷灌更省工", "anchor": "配套自动喷灌的规整田块", "shot_type": "远景"},
                {"sentence": "查看电子说明", "anchor": "显示参数的电子屏", "shot_type": "特写"},
            ]
        }

        with patch("api_daily_ops.call_deepseek", return_value=json.dumps(hallucinated, ensure_ascii=False)):
            anchors = api_daily_ops._extract_visual_anchors_from_copy(copywriting, title="租地先看风险")

        self.assertEqual(len(anchors), 5)
        joined = " ".join(f"{a['sentence']} {a['anchor']}" for a in anchors)
        self.assertNotIn("平移式", joined)
        self.assertNotIn("支轴式", joined)
        self.assertNotIn("自动喷灌", joined)
        self.assertNotIn("电子屏", joined)
        self.assertIn("地类用途", joined)
        self.assertIn("雨后", joined)
        self.assertIn("设施归属", joined)
        self.assertTrue(all(a["sentence"] in copywriting for a in anchors))

        row = {"title": "租地先看风险", "copywriting": copywriting, "raw": {"topic_label": "土地流转"}}
        meta = api_daily_ops._ai_media_prompt_for_row(row)
        first_prompt = api_daily_ops._build_variant_prompt(meta, 0)
        self.assertNotIn("喷灌", first_prompt)
        self.assertNotIn("电子屏", first_prompt)
        self.assertNotIn("林盘", first_prompt)
        self.assertNotIn("山影", first_prompt)
        self.assertNotIn("合同、文件、证件", first_prompt)
        self.assertNotIn("四川·成都平原", first_prompt)
        self.assertIn("口播未明确地区", first_prompt)
        explicit_geo, _ = api_daily_ops._detect_geo_flags("成都流转地先看排水和合同")
        self.assertIn("口播明确地区：成都", explicit_geo)

    def test_image_slots_skip_abstract_clauses_and_use_strict_visual_binding(self):
        copywriting = (
            "今天这一条换成经营视角，重点看投入、回本和风险边界。"
            "土地流转别只盯每亩多少钱，更要看合同边界。"
            "用途能不能变更，水电路谁维护，设施归属怎么约定。"
        )
        row = {
            "title": "只用于发布的标题不能污染生图",
            "copywriting": copywriting,
            "raw": {"topic_label": "土地流转"},
        }

        meta = api_daily_ops._ai_media_prompt_for_row(row)
        image_anchors = meta["anchors"][:3]
        joined = " ".join(anchor["anchor"] for anchor in image_anchors)

        self.assertNotIn("换成经营视角", joined)
        self.assertNotIn("重点看投入", joined)
        self.assertNotIn("农业现场呈现", joined)
        self.assertTrue(all(anchor.get("binding_terms") for anchor in image_anchors))
        self.assertTrue(any("地块" in anchor["anchor"] for anchor in image_anchors))
        self.assertTrue(any("合同" in anchor["anchor"] for anchor in image_anchors))
        self.assertTrue(any("水电路" in anchor["binding_terms"] for anchor in image_anchors))

        for index, anchor in enumerate(image_anchors):
            prompt = api_daily_ops._build_variant_prompt(meta, index)
            self.assertIn("【图片严格绑定】", prompt)
            self.assertIn(anchor["anchor"], prompt)
            self.assertIn(anchor["binding_terms"], prompt)
            self.assertNotIn("文案原句", prompt)
            self.assertNotIn(row["title"], prompt)

        self.assertEqual(
            api_daily_ops._extract_visual_anchors_from_copy(
                "今天换个经营视角，重点看投入和回本，问题不在价格。"
            ),
            [],
        )

    def test_supply_demand_voiceover_maps_to_safe_concrete_scenes(self):
        copywriting = (
            "四个供需信号先看清。"
            "第一，品种最近走货是紧还是松。"
            "第二，产地采购在活跃还是观望。"
            "第三，本地资源里的冷库车队能不能对上。"
        )

        anchors = api_daily_ops._extract_visual_anchors_from_copy(
            copywriting,
            title="农业供需变化先看这个缺口",
        )

        self.assertEqual(len(anchors), 5)
        joined = " ".join(anchor["anchor"] for anchor in anchors)
        self.assertIn("农产品批发市场到货区", joined)
        self.assertIn("农产品产地装车区", joined)
        self.assertIn("农产品冷库入口", joined)
        self.assertTrue(all(anchor["strict_bindable"] for anchor in anchors))
        self.assertTrue(all("无可辨识文字" in anchor["anchor"] for anchor in anchors))

    def test_publish_voiceover_is_short(self):
        long_text = "。".join([f"第{i}句内容用于测试视频口播长度" for i in range(20)])
        shortened = api_matrix_publish._publish_voiceover_text(long_text, max_chars=120)
        self.assertLessEqual(len(shortened), 140)
        self.assertLessEqual(len([s for s in shortened.split("。") if s]), 8)

    def test_subtitle_sentences_remove_trailing_punctuation(self):
        subtitles = api_matrix_publish._subtitle_sentences("先别急。第一，看排水！第二，看合同？")
        self.assertEqual(subtitles, ["先别急", "第一，看排水", "第二，看合同"])
        self.assertEqual(api_video._display_subtitle_text("第一，看排水。"), "第一，看排水")

    def test_material_paths_for_row_deduplicates_copied_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            p1 = Path(tmp) / "a.jpg"
            p2 = Path(tmp) / "b.jpg"
            p3 = Path(tmp) / "c.jpg"
            p1.write_bytes(b"same-image-content")
            p2.write_bytes(b"same-image-content")
            p3.write_bytes(b"different-image-content")
            row = {"title": "测试", "copywriting": "先别急。看三点。", "raw": {"material_paths": [str(p1), str(p2), str(p3)]}}
            with patch("api_matrix_publish.is_readable_media_path", return_value=True):
                paths = api_matrix_publish._material_paths_for_row([], row, count=5)
        self.assertEqual(len(paths), 2)

    def test_daily_ai_fallback_rows_are_unique(self):
        with patch("api_daily_ops.call_deepseek", None):
            rows = api_daily_ops._ai_generated_topic_rows(seed_videos=[], count=6)
        self.assertEqual(len(rows), 6)
        self.assertEqual(len({r["title"] for r in rows}), 6)
        self.assertEqual(len({r["copywriting"] for r in rows}), 6)
        self.assertTrue(all(r["raw"]["requires_ai_media_review"] for r in rows))

    def test_cover_background_prefers_image_material(self):
        scenes = [
            {"type": "video", "path": "/tmp/a.mp4"},
            {"type": "image", "path": "/tmp/b.jpg"},
        ]
        self.assertEqual(api_video._prefer_cover_background(scenes), "/tmp/b.jpg")

    def test_llm_daily_row_requires_opening_hook(self):
        fallback = {"title": "备用标题", "copywriting": "先别急，先看三个问题。再判断。", "topic": "", "raw": {}}
        with patch("api_daily_ops.call_deepseek", return_value=json.dumps({
            "title": "普通标题",
            "copywriting": "农业项目需要认真判断。第一看条件。第二看成本。",
            "topic": "#三农",
        }, ensure_ascii=False)):
            row = api_daily_ops._llm_daily_row("农业经营科普", {}, fallback)
        self.assertEqual(row, fallback)


class DailyVideoQuickStartTests(unittest.TestCase):
    def test_quick_start_action_is_routed(self):
        client = agri_studio.app.test_client()
        with patch("api_daily_ops.daily_video_workflow_quick_start", return_value={"success": True, "run": {"run_id": "quick_test"}, "quick_log": ["test"]}) as mocked:
            data = _post(client, {"action": "daily_video_workflow_quick_start", "count": 9}).get_json()
        self.assertTrue(data["success"])
        mocked.assert_called_once()

    def test_auto_confirm_action_is_routed(self):
        client = agri_studio.app.test_client()
        with patch("api_daily_ops.daily_video_workflow_auto_confirm", return_value={"success": True, "run": {"run_id": "auto_confirm_test"}}) as mocked:
            data = _post(client, {"action": "daily_video_workflow_auto_confirm"}).get_json()
        self.assertTrue(data["success"])
        mocked.assert_called_once()

    def test_quick_start_scans_and_tags_materials(self):
        with tempfile.TemporaryDirectory() as tmpdir, \
             patch("api_daily_ops.CURRENT_RUN_FILE", Path(tmpdir) / "current.json"), \
             patch("api_daily_ops.RUNS_DIR", Path(tmpdir) / "runs"), \
             patch("api_daily_ops.api_matrix_publish.material_roots", return_value=[Path(tmpdir)]), \
             patch("api_daily_ops.api_matrix_publish.scan_material_folder", return_value={"success": True, "count": 5}) as mock_scan, \
             patch("api_daily_ops.api_matrix_publish.auto_tag_materials", return_value={"changed": 3}) as mock_tag, \
             patch("api_daily_ops.api_resource_management.list_profiles", return_value=[]), \
             patch("api_daily_ops.start_daily_video_workflow", return_value={"success": True, "run": {}, "message": "ok"}) as mock_start:
            result = api_daily_ops.daily_video_workflow_quick_start(videos=[], count=9)
        mock_scan.assert_called()
        mock_tag.assert_called_once()
        mock_start.assert_called_once()
        self.assertIn("quick_log", result)

    def test_frontend_has_quick_start_button(self):
        html = (ROOT / "web/tabs/ai_fast_mix.html").read_text(encoding="utf-8")
        self.assertIn("dailyVideoQuickStartBtn", html)
        self.assertIn("一键日更", html)
        self.assertIn("dailyVideoAutoConfirmBtn", html)

    def test_frontend_js_has_quick_start_function(self):
        js = (ROOT / "web/static/js/tabs/matrix_publish.js").read_text(encoding="utf-8")
        self.assertIn("dailyVideoWorkflowQuickStart", js)
        self.assertIn("dailyVideoWorkflowAutoConfirm", js)
        self.assertIn("daily_video_workflow_quick_start", js)
        self.assertIn("daily_video_workflow_auto_confirm", js)


class DailyOpsOrchestrationLockTests(unittest.TestCase):
    """单实例编排锁 + 强制重开 + 流水日志。"""

    def setUp(self):
        # 重置运行时，避免污染
        with api_daily_ops._ORCH_RUNTIME_LOCK:
            api_daily_ops._ORCH_THREAD = None
            api_daily_ops._ORCH_CANCEL.clear()
            api_daily_ops._ORCH_META.update({
                "generation": 0,
                "running": False,
                "stage": "idle",
                "stage_label": "空闲",
                "started_at": "",
                "detail": "",
                "force_stop_requested": False,
                "stop_reason": "",
            })

    def test_pipeline_log_format(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            state = Path(tmpdir) / "daily_ops_state.json"
            with patch.object(api_daily_ops, "_DAILY_OPS_STATE_FILE", state):
                line = api_daily_ops.pipeline_log("ai_media", "测试日志行", progress=60)
        self.assertIn("[AI素材]", line)
        self.assertIn("测试日志行", line)
        self.assertIn("[INFO]", line)

    def test_cli_reconcile_does_not_kill_foreign_live_state(self):
        """外部 python -c 调用 reconcile 时，不能因本脚本无线程而改写 8899 刚写入的 running。"""
        with tempfile.TemporaryDirectory() as tmpdir:
            state = Path(tmpdir) / "daily_ops_state.json"
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            # 模拟「别的 8899 进程」刚写的状态：boot 不同，心跳很新
            foreign = {
                "boot_id": "99999-foreign",
                "heartbeat_at": now,
                "orchestrator": {
                    "state": "running",
                    "stage": "topic",
                    "stage_label": "选题组稿",
                    "detail": "热点/资源组稿中",
                    "boot_id": "99999-foreign",
                    "time": "18:20:42",
                    "progress": 18,
                },
                "logs": ["[18:20:42] [INFO] [选题组稿] 进行中"],
            }
            state.write_text(json.dumps(foreign, ensure_ascii=False), encoding="utf-8")
            with patch.object(api_daily_ops, "_DAILY_OPS_STATE_FILE", state), \
                 patch.object(api_daily_ops, "CURRENT_RUN_FILE", Path(tmpdir) / "run.json"):
                # 本测试进程 boot ≠ foreign，心跳不早于 boot → 应 skip
                res = api_daily_ops.reconcile_stale_orchestration_state(
                    reason="CLI误调用", force=False
                )
            self.assertFalse(res.get("reconciled"))
            self.assertEqual(res.get("reason"), "ambiguous_owner_skip")
            after = json.loads(state.read_text(encoding="utf-8"))
            self.assertEqual(after["orchestrator"]["state"], "running")

    def test_server_boot_does_not_kill_live_foreign_owner(self):
        """重复启动 8899 时，旧服务 PID 仍活着就必须保留其运行中编排。"""
        with tempfile.TemporaryDirectory() as tmpdir:
            state = Path(tmpdir) / "daily_ops_state.json"
            foreign_boot = "99999-1784360000"
            state.write_text(json.dumps({
                "boot_id": foreign_boot,
                "orchestrator": {
                    "state": "running",
                    "stage": "script",
                    "boot_id": foreign_boot,
                },
            }, ensure_ascii=False), encoding="utf-8")
            with patch.object(api_daily_ops, "_DAILY_OPS_STATE_FILE", state), \
                 patch.object(api_daily_ops, "CURRENT_RUN_FILE", Path(tmpdir) / "run.json"), \
                 patch.object(api_daily_ops, "_orchestration_owner_pid_is_alive", return_value=True):
                res = api_daily_ops.reconcile_stale_orchestration_state(
                    reason="重复启动测试", server_boot=True
                )
            self.assertFalse(res.get("reconciled"))
            self.assertEqual(res.get("reason"), "live_owner_skip")
            after = json.loads(state.read_text(encoding="utf-8"))
            self.assertEqual(after["orchestrator"]["state"], "running")

    def test_daily_account_variant_skips_duplicate_script_eval_by_default(self):
        """默认走后置正式审证，不在账号扩展阶段重复等待大模型评分。"""
        with patch.dict(os.environ, {}, clear=False), \
             patch("api_intelligence.evaluate_script_quality") as mocked_eval:
            os.environ.pop("DAILY_VIDEO_SKIP_SCRIPT_EVAL", None)
            raw = {}
            result = api_daily_ops._account_variant_copy_with_evidence(
                "农业经营先核验来源。", "测试账号", "douyin", None, raw
            )
        self.assertIn("先核验来源", result)
        mocked_eval.assert_not_called()

    def test_account_variant_does_not_publish_internal_role_or_unverified_org(self):
        """账号画像只参与路由，不得进入公开标题/口播并触发审证。"""
        base_rows = [{
            "title": "养猪青饲草流转地怎么选",
            "copywriting": (
                "种甜象草先核对地类用途，拿不准就带权属材料问乡镇自然资源所。"
                "再看排水，雨后有长期积水的地块会增加管理风险。"
                "最后核对合同期限和设施归属，避免投入后发生争议。"
            ),
            "topic": "#土地流转 #种植管理",
            "raw": {"source_type": "ai_generated_general_content"},
        }]
        accounts = [
            {
                "id": "douyin_1",
                "nickname": "芋灵辉·农业信息咨询中心",
                "platform": "douyin",
            },
            {
                "id": "wechat_1",
                "nickname": "芋灵辉·农业信息咨询中心",
                "platform": "wechat_channels",
            },
        ]

        rows = api_daily_ops._expand_rows_for_accounts(base_rows, accounts)

        self.assertEqual(len(rows), 2)
        for row in rows:
            public_text = f"{row['title']}\n{row['copywriting']}"
            self.assertNotIn("农业信息咨询中心", public_text)
            self.assertNotIn("私域转化号", public_text)
            self.assertNotIn("主品牌转化号", public_text)
            self.assertNotIn("进小程序", public_text)
            self.assertNotIn("查看联系方式", public_text)
            self.assertIn("核对地类用途", row["copywriting"])
            self.assertIn("雨后有长期积水", row["copywriting"])

    def test_land_hotspot_builds_two_actionable_checks_before_verification(self):
        """流转地+种植选题必须在生成源头给出土地核验动作，不能等审证补写。"""
        row = api_daily_ops._build_row({
            "title": "返乡种养猪青饲草怎么选流转地，看这几点",
            "asr_text": "返乡种甜象草养猪，流转地要注意用途、排水和合同。",
            "source": "三农",
            "author_name": "作者",
        }, 1)

        self.assertEqual(row["raw"]["topic_label"], "土地流转")
        self.assertIn("权属资料", row["copywriting"])
        self.assertIn("地类用途", row["copywriting"])
        self.assertIn("雨后", row["copywriting"])
        self.assertIn("设施归属", row["copywriting"])
        self.assertLessEqual(len(row["copywriting"]), 160)

        variants = api_daily_ops._expand_rows_for_accounts([row], [
            {"id": "douyin_1", "nickname": "风险昵称·咨询中心", "platform": "douyin"},
            {"id": "wechat_1", "nickname": "风险昵称·咨询中心", "platform": "wechat_channels"},
        ])
        self.assertEqual(len(variants), 2)
        self.assertTrue(all(110 <= len(item["copywriting"]) <= 140 for item in variants))

    def test_raise_if_cancelled_on_stale_generation(self):
        api_daily_ops.set_thread_orchestration_generation(1)
        with api_daily_ops._ORCH_RUNTIME_LOCK:
            api_daily_ops._ORCH_GEN = 2
            api_daily_ops._ORCH_CANCEL.clear()
        with self.assertRaises(api_daily_ops.OrchestrationCancelled):
            api_daily_ops.raise_if_cancelled(1)

    def test_trigger_rejects_when_running_without_force(self):
        client = agri_studio.app.test_client()
        # 模拟运行中
        class FakeThread:
            def is_alive(self):
                return True
        with api_daily_ops._ORCH_RUNTIME_LOCK:
            api_daily_ops._ORCH_THREAD = FakeThread()
            api_daily_ops._ORCH_META["running"] = True
            api_daily_ops._ORCH_META["stage"] = "ai_media"
            api_daily_ops._ORCH_META["stage_label"] = "AI素材"
            api_daily_ops._ORCH_META["detail"] = "生成中"
        data = _post(client, {"action": "trigger_daily_ops", "real_count": 0, "ai_count": 1}).get_json()
        self.assertFalse(data["success"])
        self.assertTrue(data.get("already_running"))
        self.assertEqual(data.get("error_code"), "ORCHESTRATION_RUNNING")

    def test_trigger_force_restart_accepts(self):
        client = agri_studio.app.test_client()

        class FakeThread:
            def is_alive(self):
                return False
            def join(self, timeout=None):
                return None

        with api_daily_ops._ORCH_RUNTIME_LOCK:
            api_daily_ops._ORCH_THREAD = FakeThread()
            api_daily_ops._ORCH_META["running"] = True
            api_daily_ops._ORCH_META["stage"] = "ai_media"

        with patch("agri_studio._do_trigger_daily_ops", return_value={"success": True, "message": "ok", "run": {}}):
            data = _post(client, {
                "action": "trigger_daily_ops",
                "force_restart": True,
                "real_count": 0,
                "ai_count": 1,
            }).get_json()
        self.assertTrue(data.get("success"))
        self.assertTrue(data.get("accepted"))
        self.assertTrue(data.get("force_restart"))

    def test_cockpit_frontend_has_force_restart_confirm(self):
        js = (ROOT / "web/static/js/tabs/daily_ops.js").read_text(encoding="utf-8")
        html = (ROOT / "web/tabs/daily_ops.html").read_text(encoding="utf-8")
        self.assertIn("force_restart", js)
        self.assertIn("already_running", js)
        self.assertIn("startOpsLogPolling", js)
        self.assertIn("syncOpsLogsFromStatus", js)
        self.assertIn("彻底终止", js)
        self.assertIn("opsEventLogStream", html)
        self.assertIn("bizOrchStage", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
