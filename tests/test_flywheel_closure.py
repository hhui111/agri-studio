#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""飞轮三处闭合：队列绑定、按视频计分、未命中咨询次日变答疑。只读写临时文件。"""
import datetime
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import api_client_conversion
import api_content_loop
import api_resource_management


class FlywheelClosureTests(unittest.TestCase):
    def test_queue_binding_takes_one_per_slot_and_holds_blocked_items(self):
        items = [
            {"id": "d2a", "status": "queued", "platform": "douyin", "account_id": "2", "title": "旱地改种玉米先看墒情", "ylh_id": ""},
            {"id": "d2b", "status": "queued", "platform": "douyin", "account_id": "2", "title": "第二题继续排队", "ylh_id": ""},
            {"id": "d2c", "status": "queued", "platform": "douyin", "account_id": "2", "title": "第三题继续排队", "ylh_id": ""},
            {"id": "d1ylh", "status": "queued", "platform": "douyin", "account_id": "1", "title": "这块地适合流转", "ylh_id": "YLH-NO-MEDIA"},
            {"id": "d1empty", "status": "queued", "platform": "douyin", "account_id": "1", "title": "   ", "ylh_id": ""},
        ]
        chosen, holds = api_content_loop.select_queue_bindings(
            ["douyin_1", "douyin_2"],
            items,
            lambda ylh: False,
        )
        self.assertEqual(chosen["douyin_2"]["id"], "d2a")
        self.assertIsNone(chosen["douyin_1"])
        self.assertIn("d1ylh", holds)
        self.assertIn("d1empty", holds)
        self.assertNotIn("d2b", holds)
        self.assertNotIn("d2c", holds)

    def test_zero_inquiries_are_not_boost_and_two_are(self):
        quiet = api_resource_management.growth_from_business_signals({
            "comment_hits": 0, "dm_hits": 0, "miniprogram_leads": 0, "inquiry_count": 0,
        })
        self.assertEqual(quiet["score"], 46)
        self.assertEqual(quiet["band"], "normal")
        self.assertFalse(quiet["is_boost"])
        one = api_resource_management.growth_from_business_signals({
            "comment_hits": 1, "dm_hits": 0, "miniprogram_leads": 0,
        })
        self.assertEqual(one["score"], 64)
        self.assertFalse(one["is_boost"])
        hot = api_resource_management.growth_from_business_signals({
            "comment_hits": 1, "dm_hits": 1, "miniprogram_leads": 0,
        })
        self.assertEqual(hot["band"], "boost")
        self.assertGreaterEqual(hot["score"], 82)
        self.assertTrue(hot["is_boost"])

    def test_legacy_account_score_without_business_signals_still_boosts(self):
        prof = {"id": "p-test", "ylh_id": "YLHTEST", "resource_fields": {}}
        captured = {}

        def fake_update(pid, updates):
            captured.update(updates)
            return {"success": True}

        with patch("api_resource_management.find_profile_by_ylh_id", return_value=prof), \
             patch("api_resource_management.update_profile", side_effect=fake_update), \
             patch("api_client_conversion.append_event", return_value=None):
            res = api_resource_management.record_resource_review_feedback(
                "YLHTEST",
                "24h",
                {"score": 92, "band": "normal"},
                {"primary_verdict": {"rule": {"label": "稳健运营"}}},
                entry={},
            )
        self.assertTrue(res["is_hot_asset"])
        self.assertEqual(captured["growth_score"], 92)
        self.assertEqual(captured["growth_status"], "boost")

    def test_review_schedule_path_points_at_assistant_output(self):
        path = str(api_resource_management.review_schedule_file())
        self.assertTrue(path.endswith("output/assistant/review_schedule.jsonl"))

    def test_yesterday_unmatched_lead_becomes_faq_topic(self):
        yesterday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat() + "T08:00:00"
        today = datetime.date.today().isoformat() + "T09:00:00"
        rows = [
            {
                "id": "lead_yesterday",
                "ts": yesterday,
                "speaker": "农户甲",
                "message": "这块旱地能不能改种玉米",
                "matched": False,
                "topic_enqueued": False,
                "status": "未命中资源·次日答疑",
            },
            {
                "id": "lead_today",
                "ts": today,
                "speaker": "农户乙",
                "message": "今天刚问的先不要入队",
                "matched": False,
                "topic_enqueued": False,
                "status": "未命中资源·次日答疑",
            },
        ]
        captured = {}

        def fake_send(body):
            captured.update(body or {})
            return {"success": True, "topic_id": "topic_test_faq"}

        with tempfile.TemporaryDirectory() as tmp:
            leads = Path(tmp) / "leads.jsonl"
            leads.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
            with patch.object(api_client_conversion, "LEADS_FILE", leads), \
                 patch.object(api_client_conversion, "import_recent_events_as_leads", return_value=0), \
                 patch("api_creator_assistant.send_topic_to_production", side_effect=fake_send):
                res = api_client_conversion.enqueue_due_faq_topics(limit=3)
            saved = [json.loads(line) for line in leads.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(res["queued"], 1)
        self.assertTrue(str(captured.get("title") or "").startswith("农户答疑："))
        self.assertEqual(captured.get("source"), "community_faq.lead")
        self.assertEqual(captured.get("ylh_id"), "")
        by_id = {row["id"]: row for row in saved}
        self.assertTrue(by_id["lead_yesterday"]["topic_enqueued"])
        self.assertEqual(by_id["lead_yesterday"]["topic_id"], "topic_test_faq")
        self.assertFalse(by_id["lead_today"]["topic_enqueued"])

    def test_knowledge_queue_item_keeps_ylh_empty(self):
        cand = api_content_loop._candidate_from_queue_item({
            "id": "topic_know",
            "title": "农户答疑：旱地能不能改种玉米",
            "source": "community_faq.lead",
            "ylh_id": "",
        })
        self.assertEqual(cand["content_kind"], "knowledge")
        self.assertEqual(cand["ylh_id"], "")

    def test_public_media_requires_business_visible_path(self):
        self.assertFalse(api_resource_management.profile_has_public_media({
            "media_files": [{"classification": "business", "public_visible": False, "path": "/tmp/a.jpg"}],
        }))
        self.assertTrue(api_resource_management.profile_has_public_media({
            "media_files": [{"classification": "business", "public_visible": True, "path": "/tmp/a.jpg"}],
        }))


if __name__ == "__main__":
    unittest.main()
