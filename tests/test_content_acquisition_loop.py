#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""内容获客流水画布：六账号每日增长循环回归测试。"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import api_content_loop
import api_daily_ops


def _matrix_accounts():
    accounts = []
    for platform, prefix in (("douyin", "dy"), ("wechat_channels", "wx")):
        for slot in ("1", "2", "3"):
            accounts.append({
                "id": f"acc-{prefix}-{slot}",
                "platform": platform,
                "slot": slot,
                "nickname": f"{prefix}-{slot}",
                "publish_auth_status": "本地已授权",
            })
    return accounts


def _creator_payload():
    accounts = {}
    for prefix in ("douyin", "wechat"):
        for slot in ("1", "2", "3"):
            key = f"{prefix}_{slot}"
            accounts[key] = {
                "account_id": slot,
                "account_info": {"username": key},
                "fan_demographics": {},
                "follower_demographics": {},
            }
    return {"accounts": accounts}


class ContentAcquisitionLoopTests(unittest.TestCase):
    def test_candidate_title_uses_public_brand_boundary(self):
        proposed = {
            "candidates": [{
                "title": "芋灵辉农业信息咨询中心教你看土地",
                "hook_first3s": "先说结论",
                "structure": "结论到行动",
            }]
        }
        proposed["candidates"][0]["title"] = "芋灵辉农业信息咨询中心教你核验这块大棚"
        with patch("api_content_loop.api_creator_assistant.topic_propose3", return_value=proposed), \
             patch("api_content_loop.is_title_used", return_value=False), \
             patch("api_content_loop._resource_candidate_for_account", return_value=None):
            candidate = api_content_loop._pick_candidate("douyin_1", {}, set())
        self.assertNotIn("咨询中心", candidate["title"])
        self.assertIn("芋灵辉农业信息", candidate["title"])

    def test_cycle_publish_records_keep_one_latest_record_per_bound_video(self):
        results = [
            {"video_path": "/out/v1.mp4", "target_account_id": "acc-1"},
            {"video_path": "/out/v2.mp4", "target_account_id": "acc-2"},
        ]
        tasks = [
            {"video_path": "/out/v1.mp4", "account_id": "acc-1", "status": "待发布"},
            {"video_path": "/out/v2.mp4", "account_id": "acc-2", "status": "待发布"},
            {"video_path": "/out/v2.mp4", "account_id": "acc-1", "status": "已手动发布"},
            {"video_path": "/out/v1.mp4", "account_id": "acc-1", "status": "浏览器发布失败"},
            {"video_path": "/out/v1.mp4", "account_id": "acc-1", "status": "已手动发布"},
        ]

        records = api_content_loop._current_cycle_publish_records(results, tasks)

        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["status"], "已手动发布")
        self.assertEqual(records[1]["status"], "待发布")
        self.assertNotIn(("v2.mp4", "acc-1"), {
            (Path(row["video_path"]).name, row["account_id"]) for row in records
        })

    def test_cycle_publish_records_fall_back_to_account_task_receipts(self):
        task = {
            "id": "publish-1",
            "video_path": "/out/history.mp4",
            "account_id": "acc-1",
            "status": "已发布",
        }
        records = api_content_loop._current_cycle_publish_records(
            [],
            [task],
            [{"publish_task_id": "publish-1", "status": "published"}],
        )
        self.assertEqual(records, [task])

    def test_review_summary_requires_real_schedule_entries(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            schedule = root / "review_schedule.jsonl"
            schedule.write_text(
                '{"video_id":"publish-1"}\n{"video_id":"unrelated"}\n',
                encoding="utf-8",
            )
            with patch("api_creator_assistant.ASSISTANT_DIR", root):
                summary = api_content_loop._review_schedule_summary([
                    {"id": "publish-1"}, {"id": "publish-2"},
                ])
        self.assertEqual(summary["scheduled"], 1)
        self.assertEqual(summary["expected"], 2)
        self.assertFalse(summary["complete"])

    def test_reconcile_releases_stale_generating_cycle_after_service_restart(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            state_file = root / "state.json"
            archive_dir = root / "archives"
            state_file.write_text(
                '{"cycle_id":"old-cycle","status":"generating","started_at":"2026-07-24 19:50:11","accounts":[]}',
                "utf-8",
            )
            with patch.object(api_content_loop, "STATE_FILE", state_file), \
                 patch.object(api_content_loop, "ARCHIVE_DIR", archive_dir), \
                 patch("api_content_loop._sync_execution_checkpoint", side_effect=lambda state: state), \
                 patch("api_content_loop.api_daily_ops.get_orchestration_runtime", return_value={"running": False}), \
                 patch("api_content_loop.api_daily_ops.latest_daily_video_status", return_value={}), \
                 patch("api_content_loop.api_matrix_publish.list_state", return_value={"mix_jobs": [], "tasks": []}):
                state = api_content_loop.reconcile_state()

        self.assertEqual(state["status"], "interrupted")
        self.assertIn("锁已释放", state["message"])

    def test_reconcile_schedules_resume_when_completed_mix_skipped_an_account(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            state_file = root / "state.json"
            archive_dir = root / "archives"
            state_file.write_text(json.dumps({
                "cycle_id": "cycle-1",
                "status": "composing",
                "started_at": "2026-08-09 08:30:00",
                "resume_status": "running",
                "resume_attempts": 0,
                "accounts": [
                    {"account_key": "douyin_1", "matrix_account_id": "a1", "status": "producing"},
                    {"account_key": "douyin_2", "matrix_account_id": "a2", "status": "producing"},
                ],
                "mix_job_ids": ["job-1"],
            }, ensure_ascii=False), "utf-8")
            matrix = {
                "mix_jobs": [{
                    "id": "job-1", "status": "completed",
                    "result": {"results": [{
                        "success": True, "publish_eligible": True,
                        "target_account_id": "a1", "video_path": "/tmp/a1.mp4",
                    }]},
                }],
                "tasks": [{
                    "id": "task-1", "account_id": "a1", "status": "待发布",
                    "created_at": "2026-08-09 09:00:00", "video_path": "/tmp/a1.mp4",
                }],
            }
            with patch.object(api_content_loop, "STATE_FILE", state_file), \
                 patch.object(api_content_loop, "ARCHIVE_DIR", archive_dir), \
                 patch("api_content_loop._sync_execution_checkpoint", side_effect=lambda state: state), \
                 patch("api_content_loop.api_daily_ops.get_orchestration_runtime", return_value={"running": False}), \
                 patch("api_content_loop.api_daily_ops.latest_daily_video_status", return_value={}), \
                 patch("api_content_loop.api_matrix_publish.list_state", return_value=matrix), \
                 patch("api_content_loop.load_config", return_value=api_content_loop.DEFAULT_CONFIG):
                state = api_content_loop.reconcile_state()

        by_key = {item["account_key"]: item for item in state["accounts"]}
        self.assertEqual(by_key["douyin_1"]["status"], "awaiting_publish")
        self.assertEqual(by_key["douyin_2"]["status"], "failed")
        self.assertEqual(state["resume_status"], "scheduled")
        self.assertEqual(state["status"], "partial_blocked")
        self.assertIn("AI素材未完整", state["resume_reason"])

    def test_builds_one_unique_plan_for_each_matrix_account(self):
        diagnoses = {
            key: {
                "total_score": 60 + index,
                "primary_verdict": {"rule": {"label": f"诊断{index}"}},
            }
            for index, key in enumerate(api_content_loop.ACCOUNT_KEYS, 1)
        }

        def propose(body):
            key = f"{body['platform']}_{body['account_id']}"
            return {
                "success": True,
                "candidates": [{
                    "title": f"{key}专属选题",
                    "hook_first3s": "先说结论",
                    "structure": "结论→依据→行动",
                }],
            }

        matrix = {
            f"{'wechat' if a['platform'] == 'wechat_channels' else 'douyin'}_{a['slot']}": a
            for a in _matrix_accounts()
        }
        with patch("api_content_loop._matrix_accounts", return_value=matrix), \
             patch("api_content_loop._diagnose_all", return_value=diagnoses), \
             patch("api_content_loop._resource_candidate_for_account", return_value=None), \
             patch("api_content_loop.api_creator_assistant.topic_propose3", side_effect=propose):
            plans, seeds = api_content_loop.build_account_plans()

        self.assertEqual(len(plans), 6)
        self.assertEqual(len(seeds), 6)
        self.assertEqual(len({p["account_key"] for p in plans}), 6)
        self.assertEqual(len({p["matrix_account_id"] for p in plans}), 6)
        self.assertEqual(len({p["title"] for p in plans}), 6)
        self.assertTrue(all(s["account_plan_key"] for s in seeds))
        self.assertTrue(all(s["usable_for_ai"] for s in seeds))
        self.assertEqual(len({p["topic"] for p in plans}), 6)

    def test_non_agricultural_or_entertainment_candidates_are_blocked(self):
        noisy = {
            "success": True,
            "candidates": [
                {"title": "跟拍：星星之火 #追风者#沈近真# 农业信息咨询怎么看"},
                {"title": "刚看到一条直播管理直播的新政，比想象中大"},
            ],
        }
        with patch("api_content_loop.api_creator_assistant.topic_propose3", return_value=noisy), \
             patch("api_content_loop._resource_candidate_for_account", return_value=None):
            candidate = api_content_loop._pick_candidate("douyin_1", {}, set())
        self.assertEqual(candidate["title"], api_content_loop.ACCOUNT_FALLBACK_TITLES["douyin_1"])

    def test_candidate_selection_uses_account_fit_instead_of_first_row(self):
        proposed = {
            "success": True,
            "candidates": [
                {
                    "rank": 1,
                    "title": "农业热点今天应该怎么看",
                    "source_signal": "🔥 热点借势",
                },
                {
                    "rank": 2,
                    "title": "土地大棚现场核验面积价格配套",
                    "hook_first3s": "先报地区、面积和价格",
                    "source_signal": "🎯 症状命中",
                },
            ],
        }
        diagnosis = {"primary_verdict": {"rule": {"id": "no_click"}}}
        with patch("api_content_loop.api_creator_assistant.topic_propose3", return_value=proposed), \
             patch("api_content_loop.api_daily_ops._load_playbook", return_value={"learnings": {}}), \
             patch("api_content_loop._resource_candidate_for_account", return_value=None):
            candidate = api_content_loop._pick_candidate("douyin_1", diagnosis, set())

        self.assertEqual(candidate["rank"], 2)
        self.assertGreater(candidate["selection_score"], 30)

    def test_matrix_uuid_replaces_legacy_account_key_for_publish(self):
        with patch("api_creator._creator_build_data_response", return_value=_creator_payload()), \
             patch("api_daily_ops.api_matrix_publish.list_state", return_value={"accounts": _matrix_accounts()}):
            accounts = api_daily_ops._creator_distribution_accounts()

        self.assertEqual(len(accounts), 6)
        self.assertEqual({a["account_key"] for a in accounts}, set(api_content_loop.ACCOUNT_KEYS))
        self.assertEqual({a["id"] for a in accounts}, {f"acc-{p}-{s}" for p in ("dy", "wx") for s in ("1", "2", "3")})

    def test_account_bound_rows_stay_six_and_keep_strict_publish_binding(self):
        accounts = []
        rows = []
        for index, key in enumerate(api_content_loop.ACCOUNT_KEYS):
            platform = "wechat_channels" if key.startswith("wechat") else "douyin"
            account_id = f"uuid-{key}"
            accounts.append({
                "id": account_id,
                "account_key": key,
                "nickname": key,
                "platform": platform,
            })
            rows.append({
                "title": f"选题{index}",
                "copywriting": f"账号{index}专属文案",
                "topic": f"#账号{index}",
                "raw": {
                    "account_plan_id": f"plan-{index}",
                    "account_plan_key": key,
                },
            })
        health = {
            key: {"score": 70, "verdict_label": "稳定", "actions": ["继续"]}
            for key in api_content_loop.ACCOUNT_KEYS
        }
        with patch("api_daily_ops._diagnose_accounts_health", return_value=health), \
             patch("api_daily_ops._account_variant_copy_with_evidence", side_effect=lambda text, *_: text), \
             patch("api_daily_ops._reshape_copy_for_account", return_value=None), \
             patch("api_daily_ops._build_content_strategy_brief", return_value={"gate_passed": True, "score": 90}):
            expanded = api_daily_ops._expand_rows_for_accounts(rows, accounts)

        self.assertEqual(len(expanded), 6)
        self.assertEqual(
            [row["raw"]["target_account_id"] for row in expanded],
            [f"uuid-{key}" for key in api_content_loop.ACCOUNT_KEYS],
        )
        self.assertEqual(len({row["raw"]["publish_time"] for row in expanded}), 6)
        self.assertTrue(all(row["raw"]["routed_by"] == "content_loop_account_plan" for row in expanded))

    def test_account_plans_survive_hotspot_evidence_filter_one_to_one(self):
        seeds = []
        for index, key in enumerate(api_content_loop.ACCOUNT_KEYS, 1):
            seeds.append({
                "title": f"农业账号选题{index}",
                "asr_text": f"这是{key}的农业内容计划，包含现场核验和经营判断。",
                "source": "三农",
                "video_url": f"content-loop://{key}",
                "usable_for_ai": True,
                "asr_clean_status": "success",
                "account_plan_key": key,
                "account_plan_id": f"plan-{key}",
                "account_plan": {"account_key": key, "plan_id": f"plan-{key}"},
            })

        def evidence_card(title="", **_kwargs):
            return {
                "review_status": "need_human" if title.endswith(("5", "6")) else "auto",
                "risk_flags": [],
                "confidence": 0.8,
            }

        with patch("api_daily_ops._content_evidence_card", side_effect=evidence_card), \
             patch("api_daily_ops._load_recent_published_keys", return_value=(set(), set())), \
             patch("api_daily_ops._ai_generated_topic_rows", return_value=[]):
            rows, _resources, selected, _meta = api_daily_ops._build_daily_rows(
                videos=seeds,
                resources=[],
                count=6,
                real_count=0,
                ai_count=6,
                path_cfg={},
            )

        self.assertEqual(len(selected), 6)
        self.assertEqual(
            [row["raw"]["account_plan_key"] for row in rows],
            list(api_content_loop.ACCOUNT_KEYS),
        )

    def test_config_is_fixed_to_six_and_rejects_invalid_time(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            with patch("api_content_loop.DATA_DIR", root), \
                 patch("api_content_loop.CONFIG_FILE", root / "config.json"), \
                 patch("api_content_loop.STATE_FILE", root / "state.json"), \
                 patch("api_content_loop.ARCHIVE_DIR", root / "archives"):
                result = api_content_loop.save_config({"enabled": True, "daily_start_time": "07:45"})
                invalid = api_content_loop.save_config({"daily_start_time": "25:90"})
                loaded = api_content_loop.load_config()

        self.assertTrue(result["success"])
        self.assertEqual(loaded["video_count"], 6)
        self.assertEqual(loaded["daily_start_time"], "07:45")
        self.assertFalse(invalid["success"])

    def test_busy_daily_orchestrator_does_not_overwrite_loop_archive(self):
        previous = {
            "cycle_id": "previous",
            "status": "completed",
            "accounts": [{"account_key": "douyin_1"}],
        }
        with patch("api_content_loop.reconcile_state", return_value=previous), \
             patch("api_content_loop.api_daily_ops.claim_orchestration_slot", return_value=None):
            result = api_content_loop.start_cycle()
        self.assertFalse(result["success"])
        self.assertTrue(result["already_running"])
        self.assertEqual(result["state"]["cycle_id"], "previous")

    def test_same_day_failed_cycle_is_not_started_from_zero_again(self):
        previous = {
            "cycle_id": "today-failed",
            "last_started_date": api_content_loop._today(),
            "status": "failed",
            "accounts": [],
        }
        with patch("api_content_loop.reconcile_state", return_value=previous), \
             patch("api_content_loop.api_daily_ops.claim_orchestration_slot") as claim:
            result = api_content_loop.start_cycle(force=False)
        self.assertFalse(result["success"])
        self.assertTrue(result["already_run_today"])
        self.assertIn("复用", result["error"])
        claim.assert_not_called()

    def test_force_cannot_punch_through_active_cycle(self):
        active = {"cycle_id": "active", "status": "generating", "accounts": []}
        with patch("api_content_loop.reconcile_state", return_value=active), \
             patch("api_content_loop.api_daily_ops.claim_orchestration_slot") as claim:
            result = api_content_loop.start_cycle(force=True)
        self.assertFalse(result["success"])
        self.assertTrue(result["already_running"])
        claim.assert_not_called()

    def test_completed_cycle_can_start_another_round(self):
        completed = {
            "cycle_id": "completed",
            "last_started_date": api_content_loop._today(),
            "status": "completed",
            "accounts": [],
        }
        with patch("api_content_loop.reconcile_state", return_value=completed), \
             patch("api_content_loop.api_daily_ops.claim_orchestration_slot", return_value=None):
            result = api_content_loop.start_cycle(force=False)
        self.assertFalse(result["success"])
        self.assertNotIn("already_run_today", result)

    def test_canvas_and_api_actions_are_wired(self):
        root = Path(__file__).resolve().parent.parent
        html = (root / "web/tabs/content_router.html").read_text(encoding="utf-8")
        js = (root / "web/static/js/tabs/content_router.js").read_text(encoding="utf-8")
        backend = (root / "agri_studio.py").read_text(encoding="utf-8")
        self.assertIn('id="crLoopControl"', html)
        self.assertIn("6账号每日内容增长循环", html)
        self.assertIn("content_loop_status", js)
        self.assertIn("content_loop_start", js)
        self.assertIn("crLoopProgressBar", js)
        self.assertIn('id="crLoopProgressBar"', html)
        self.assertIn("content_loop_save_config", backend)
        self.assertIn("api_content_loop.start_scheduler()", backend)

    def test_short_external_material_limits_to_douyin1_and_wechat1(self):
        with tempfile.TemporaryDirectory() as tmp:
            img = Path(tmp) / "images"
            vid = Path(tmp) / "videos"
            img.mkdir()
            vid.mkdir()
            for ordinal in range(1, 7):
                (img / f"douyin_1_{ordinal:02d}.jpeg").write_bytes(b"x")
                (vid / f"douyin_1_{ordinal:02d}.mp4").write_bytes(b"x")
            cfg = {"external_image_dir": str(img), "external_video_dir": str(vid)}
            self.assertEqual(
                api_content_loop.accounts_for_short_material(cfg),
                ["douyin_1", "wechat_1"],
            )

    def test_full_external_material_runs_all_six(self):
        with tempfile.TemporaryDirectory() as tmp:
            img = Path(tmp) / "images"
            vid = Path(tmp) / "videos"
            img.mkdir()
            vid.mkdir()
            for key in api_content_loop.ACCOUNT_KEYS:
                for ordinal in range(1, 7):
                    (img / f"{key}_{ordinal:02d}.jpeg").write_bytes(b"x")
                    (vid / f"{key}_{ordinal:02d}.mp4").write_bytes(b"x")
            cfg = {"external_image_dir": str(img), "external_video_dir": str(vid)}
            self.assertIsNone(api_content_loop.accounts_for_short_material(cfg))


if __name__ == "__main__":
    unittest.main()
