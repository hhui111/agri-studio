#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ops_discipline
import api_matrix_publish
import api_creator_assistant
import api_video


class OpsDisciplineTests(unittest.TestCase):
    def test_confirm_account_name_must_match(self):
        ok, err = ops_discipline.confirm_account_name("芋灵辉·农业信息咨询中心", "芋灵辉·农业信息咨询中心")
        self.assertTrue(ok)
        ok, err = ops_discipline.confirm_account_name("芋灵辉·农业信息咨询中心", "芋灵辉")
        self.assertFalse(ok)
        self.assertIn("不一致", err)

    def test_stale_review_when_sha_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            video = Path(td) / "a.mp4"
            video.write_bytes(b"old")
            review = {"content_sha256": "deadbeef", "success": True}
            ok, reason = ops_discipline.review_bound_to_file(review, video)
            self.assertFalse(ok)
            item = ops_discipline.invalidate_stale_mix_item({
                "video_path": str(video),
                "publish_eligible": True,
                "review": review,
                "status": "生成成功·质检通过",
            })
            self.assertFalse(item["publish_eligible"])
            self.assertTrue(item["review_required"])

    def test_review_matches_current_file(self):
        with tempfile.TemporaryDirectory() as td:
            video = Path(td) / "a.mp4"
            video.write_bytes(b"same-bytes")
            digest = ops_discipline.file_sha256(video)
            ok, _ = ops_discipline.review_bound_to_file({"content_sha256": digest}, video)
            self.assertTrue(ok)

    def test_safe_area_stops_out_of_range_text(self):
        with self.assertRaises(ops_discipline.SafeAreaError):
            ops_discipline.validate_center_text(540, 80, 54, 1, 756, "播放标题")
        ops_discipline.validate_center_text(540, 400, 54, 1, 720, "播放标题")

    def test_cta_overlay_default_is_inside_safe_area(self):
        src = Path(api_video.__file__).read_text("utf-8")
        self.assertIn("left, top, right, bottom = 96, 1288, width - 96, 1400", src)

    def test_account_identity_differs_by_slot(self):
        d1 = ops_discipline.identity_for_account("douyin_1")
        d3 = ops_discipline.identity_for_account("douyin_3")
        self.assertNotEqual(d1.get("opening"), d3.get("opening"))
        self.assertEqual(d3.get("cover_type"), "policy")
        lines = ops_discipline.identity_prompt_lines("douyin_1", {
            "next_experiment": {"variable": "开头", "keep": ["选题", "结尾"], "reason": "只改开头"}
        })
        self.assertTrue(any("只改一个变量：开头" in line for line in lines))

    def test_restricted_event_is_isolated(self):
        entry = {"video_title": "签约要点", "platform_notice": "本作品限制自己可见"}
        review = {"growth_score": 80, "review_window": "24h", "growth_reasons": ["点击率达标"]}
        decision = ops_discipline.learning_decision(entry, review, "24h")
        self.assertTrue(decision["restricted"])
        self.assertTrue(decision["skip"])

    def test_same_window_only_and_single_variable(self):
        review = {"growth_score": 20, "review_window": "24h", "growth_reasons": ["5秒完播未达标"]}
        decision = ops_discipline.learning_decision({"video_title": "核验"}, review, "24h")
        self.assertEqual(decision["tier"], "low_performance")
        self.assertEqual(decision["experiment"]["variable"], "开头")
        skipped = ops_discipline.learning_decision({"video_title": "核验"}, review, "72h")
        self.assertTrue(skipped["skip"])

    def test_browser_publish_requires_account_name(self):
        with tempfile.TemporaryDirectory() as td:
            video = Path(td) / "v.mp4"
            video.write_bytes(b"video")
            accounts = [{"id": "acc-1", "nickname": "账号1", "platform": "douyin"}]
            with mock.patch.object(api_matrix_publish, "_read_json", return_value=accounts), \
                 mock.patch.object(api_matrix_publish, "_gemini_visual_audit_video", return_value=(True, "ok")), \
                 mock.patch.object(api_matrix_publish, "_stale_review_for_video", return_value=""), \
                 mock.patch("api_browser_publish.is_engine_ready", return_value=True), \
                 mock.patch("api_browser_publish.has_successful_publish", return_value=False), \
                 mock.patch("api_browser_publish.publish_video") as publish:
                result = api_matrix_publish.browser_publish_video(
                    str(video), "标题", account_ids=["acc-1"], confirmed_account_name=""
                )
        self.assertTrue(result["results"][0].get("skipped"))
        self.assertIn("账号原名", result["results"][0]["message"])
        publish.assert_not_called()

    def test_interrupted_mix_job_blocks_auto_retry(self):
        src = Path(api_matrix_publish.__file__).read_text("utf-8")
        self.assertIn('job["auto_retry_blocked"] = True', src)
        self.assertIn("禁止自动重发", src)

    def test_attention_payload_has_deep_link(self):
        item = ops_discipline._item(
            "mix:job1:0:review", "warning", "待审核", "请审", "ai-fast-mix", "去审核这条成片",
            target_kind="mix_job", target_id="job1",
        )
        self.assertEqual(item["target_tab"], "ai-fast-mix")
        self.assertEqual(item["target_id"], "job1")
        self.assertEqual(item["action_label"], "去审核这条成片")

    def test_frontend_deep_link_and_name_gate(self):
        root = Path(__file__).resolve().parents[1]
        daily_js = (root / "web/static/js/tabs/daily_ops.js").read_text("utf-8")
        core_js = (root / "web/static/js/core.js").read_text("utf-8")
        mix_js = (root / "web/static/js/tabs/matrix_publish.js").read_text("utf-8")
        html = (root / "web/tabs/daily_ops.html").read_text("utf-8")
        self.assertIn("现在需要我做什么", html)
        self.assertIn("applyStudioFocus", daily_js)
        self.assertIn("function applyStudioFocus", core_js)
        self.assertIn("confirmed_account_names", mix_js)
        self.assertIn("data-job-id=", mix_js)

    def test_playbook_prompt_contains_identity(self):
        src = Path(__file__).resolve().parents[1] / "api_daily_ops.py"
        text = src.read_text("utf-8")
        self.assertIn("identity_prompt_lines", text)
        self.assertIn("identity_for_account", text)


class RestrictedLearningWriteTests(unittest.TestCase):
    def test_restricted_goes_to_isolated_bucket(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            playbook = Path(tmpdir) / "six_account_playbook.json"
            playbook.write_text(json.dumps({
                "douyin_1": {},
                "learnings": {"high_performance": {}, "low_performance": {}},
            }, ensure_ascii=False), "utf-8")
            entry = {
                "platform": "douyin",
                "account_id": "1",
                "video_title": "签约前必核对",
                "platform_status": "本作品限制自己可见",
                "reviews": {"24h": {
                    "review_window": "24h",
                    "growth_score": 88,
                    "growth_reasons": ["点击率达标"],
                }},
            }
            with mock.patch.object(api_creator_assistant, "PLAYBOOK_FILE", playbook):
                api_creator_assistant._update_playbook_learnings_from_review(
                    entry, {"primary_verdict": {"rule": {"label": "受限"}}}, "24h"
                )
            stored = json.loads(playbook.read_text("utf-8"))
            self.assertIn("restricted_events", stored["learnings"])
            self.assertTrue(stored["learnings"]["restricted_events"]["douyin_1"])
            self.assertEqual(stored["learnings"]["high_performance"], {})


if __name__ == "__main__":
    unittest.main()
