#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""短视频运营助手：发布基线、增量复盘、账号学习闭环。"""
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import api_creator_assistant


class CreatorGrowthLearningTests(unittest.TestCase):
    def test_growth_score_rewards_business_conversion(self):
        result = api_creator_assistant._review_growth_score(
            {"total_score": 40},
            {"total_score": 46},
            {"click_rate": 0.08, "leads": 2, "paid_orders": 1},
            "24h",
        )
        self.assertEqual(result["band"], "high")
        self.assertIn("付费订单达标", result["reasons"])

    def test_72h_without_increment_cannot_be_high_performance(self):
        result = api_creator_assistant._review_growth_score(
            {},
            {},
            {},
            "72h",
        )
        self.assertLess(result["score"], 50)
        self.assertEqual(result["band"], "neutral")

    def test_due_review_writes_baseline_delta_learning(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            schedule = root / "review_schedule.jsonl"
            playbook = root / "six_account_playbook.json"
            playbook.write_text(json.dumps({
                "douyin_1": {},
                "learnings": {"high_performance": {}, "low_performance": {}},
            }, ensure_ascii=False), "utf-8")
            past = datetime.now() - timedelta(hours=30)
            entry = {
                "id": "review-1",
                "platform": "douyin",
                "account_id": "1",
                "video_title": "土地大棚现场核验",
                "published_at": past.isoformat(timespec="seconds"),
                "review_2h_at": (past + timedelta(hours=2)).isoformat(timespec="seconds"),
                "review_24h_at": (past + timedelta(hours=24)).isoformat(timespec="seconds"),
                "review_72h_at": (past + timedelta(hours=72)).isoformat(timespec="seconds"),
                "reviews": {"2h": {"done": True}, "24h": None, "72h": None},
                "baseline": {"total_score": 40},
                "publish_metrics": {"leads": 2, "paid_orders": 1},
            }
            schedule.write_text(json.dumps(entry, ensure_ascii=False) + "\n", "utf-8")
            diag = {
                "success": True,
                "total_score": 48,
                "metrics_snapshot": {},
                "primary_verdict": {"rule": {"label": "健康"}},
            }
            with patch.object(api_creator_assistant, "ASSISTANT_DIR", root), \
                 patch.object(api_creator_assistant, "PLAYBOOK_FILE", playbook), \
                 patch("api_creator_assistant._diagnose_account", return_value=diag), \
                 patch("api_creator_assistant._review_note", return_value="复盘完成"):
                result = api_creator_assistant.run_due_reviews()

            self.assertEqual(result["processed"], 1)
            stored = json.loads(playbook.read_text("utf-8"))
            rows = stored["learnings"]["high_performance"]["douyin_1"]
            self.assertEqual(rows[0]["review_window"], "24h")
            self.assertIn("付费订单达标", rows[0]["growth_reasons"])


if __name__ == "__main__":
    unittest.main()
