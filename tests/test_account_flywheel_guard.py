#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""选题岗位门和视频号缺比率诊断。"""
import unittest
from unittest.mock import patch

import api_content_loop
import api_creator_assistant
import api_daily_ops


class AccountFlywheelGuardTests(unittest.TestCase):
    def test_metric_header_is_not_a_video_title(self):
        data = {
            "video_tables": [{
                "data": [
                    ["周期内投稿量 | 39", "条均点击率 | 0%"],
                    ["周期内投稿量条均点击率播放量中位数", "12", "3"],
                    ["1", "176", "新都30亩大棚先核排水 #实地核验", "2", "现场把排水走了一遍"],
                ],
            }],
        }
        titles = [item["title"] for item in api_creator_assistant._extract_top_videos(data)]
        self.assertTrue(any("新都30亩大棚" in title for title in titles))
        self.assertFalse(any(api_creator_assistant._is_metric_header_title(title) for title in titles))

    def test_wechat_missing_rates_are_insufficient_not_no_recommend(self):
        payload = {
            "account_info": {"username": "视频号2"},
            "follower_growth": {"总关注者": "100", "新增播放": "223", "新增评论": "0"},
            "video_metrics": {"评论": "弹幕", "净增关注": "0"},
            "video_tables": [],
        }
        with patch.object(api_creator_assistant, "_load_latest", return_value=payload), \
             patch.object(api_creator_assistant, "_load_baseline", return_value=[]):
            diag = api_creator_assistant._diagnose_account("wechat", "2")
        self.assertEqual(diag["primary_verdict"]["id"], "insufficient_data")
        self.assertNotIn("没进入推荐", diag["primary_verdict"]["label"])
        self.assertEqual(diag["metrics_snapshot"]["当日新增播放"], 223)
        self.assertEqual(diag["metrics_snapshot"]["播放量中位数"], "未采集")
        self.assertEqual(diag["metrics_snapshot"]["条均点击率"], "未采集")

    def test_recent_videos_do_not_invent_finish_rate(self):
        metrics = api_creator_assistant._extract_account_metrics({
            "recent_videos": [{"title": "一块地", "play": 80, "likes": 1, "comments": 0}],
        })
        self.assertEqual(metrics["播放量中位数"], 80)
        self.assertNotIn("条均5s完播率", metrics)
        self.assertNotIn("条均点击率", metrics)
        self.assertNotIn("条均2s跳出率", metrics)

    def test_rag_title_without_focus_falls_back_to_on_site_check(self):
        proposed = {
            "candidates": [{
                "title": "【周期内投稿量】农业专家共识水稻麦茬高产打浆施肥",
                "hook_first3s": "结论放开头",
                "source_signal": "📚 RAG 命中",
            }],
        }
        with patch("api_content_loop.api_creator_assistant.topic_propose3", return_value=proposed), \
             patch("api_content_loop.is_title_used", return_value=False), \
             patch("api_content_loop._resource_candidate_for_account", return_value=None):
            candidate = api_content_loop._pick_candidate("douyin_1", {}, set())
        self.assertEqual(candidate["title"], "新都30亩大棚，先核排水再谈租金")
        self.assertNotIn("避坑", candidate["title"])
        self.assertIn("评论区留地区和所需面积", candidate["structure"])

    def test_publishable_profile_outranks_rag_for_resource_accounts(self):
        api_content_loop._RESOURCE_YLH_USED.clear()
        profile = {
            "ylh_id": "YLH-001",
            "address": "新都",
            "area": "30亩",
            "resource_fields": {"排水": "有"},
            "growth_score": 10,
        }
        proposed = {"candidates": [{"title": "农业专家共识水稻高产", "hook_first3s": "先说结论"}]}
        with patch("api_resource_management.list_profiles", return_value=[profile]), \
             patch("api_resource_management.profile_has_public_media", return_value=True), \
             patch("api_content_loop.is_title_used", return_value=False), \
             patch("api_content_loop.api_creator_assistant.topic_propose3", return_value=proposed):
            first = api_content_loop._pick_candidate("douyin_1", {}, set())
            second = api_content_loop._pick_candidate("wechat_1", {}, set())
        self.assertEqual(first["ylh_id"], "YLH-001")
        self.assertEqual(first["content_kind"], "resource")
        self.assertNotIn("水稻", first["title"])
        self.assertFalse(second.get("ylh_id"))
        self.assertNotEqual(second.get("content_kind"), "resource")
        api_content_loop._RESOURCE_YLH_USED.clear()

    def test_douyin_2_title_leads_with_a_region(self):
        proposed = {
            "candidates": [{
                "title": "农产品供应缺口今天谁来接",
                "hook_first3s": "先抛供需缺口",
                "structure": "结论到行动",
            }],
        }
        with patch("api_content_loop.api_creator_assistant.topic_propose3", return_value=proposed), \
             patch("api_content_loop.is_title_used", return_value=False), \
             patch("api_content_loop._resource_candidate_for_account", return_value=None):
            candidate = api_content_loop._pick_candidate("douyin_2", {}, set())
        self.assertTrue(candidate["title"].startswith("成都"))
        self.assertIn("成都", candidate["hook_first3s"][:20])

    def test_douyin_3_cover_puts_benefit_in_the_first_eight_characters(self):
        cover = api_daily_ops._viral_cover_title(
            "今天先把这件事说清楚，补贴红线在第三行",
            "",
            "douyin_3",
        )
        self.assertIn("补贴", cover[:8])

    def test_douyin_1_ending_is_area_and_region(self):
        copy = api_daily_ops._account_variant_copy_with_evidence(
            "这块大棚先把排水走一遍。",
            "芋灵辉",
            "douyin",
            None,
            {"target_account_key": "douyin_1"},
        )
        self.assertIn("评论区留地区和所需面积。", copy)


if __name__ == "__main__":
    unittest.main()
