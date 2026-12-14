#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""曝光审计六项修复的纯函数回归。不启动浏览器，不加载抖音字节码。"""

import datetime as dt
import json
import random
import sys
from pathlib import Path

import pytest

STUDIO_DIR = Path(__file__).resolve().parent.parent
CSMVP_DIR = STUDIO_DIR.parent
sys.path.insert(0, str(CSMVP_DIR / "douyin"))
sys.path.insert(0, str(CSMVP_DIR / "serial_main"))
sys.path.insert(0, str(STUDIO_DIR))

import exposure_decision_policy as policy
import api_client_conversion


def test_timeout_does_not_reject_consistent_transcript():
    decision = policy.decide_timeout_relevance(
        metadata_ok=True,
        metadata_reason="no strong asr topic",
        exact_hits=["养鸡"],
        same_family=False,
    )
    assert decision["relevance_class"] == "timeout_release"
    assert decision["trusted"] is True
    assert decision["comment_allowed"] is False
    assert decision["like_allowed"] is True
    assert "rejected_mismatch" not in decision["status"]


def test_social_security_versus_chicken_stays_rejected():
    reason = "ASR主题policy_social_security与标题/作者主题['chicken']冲突"
    decision = policy.decide_timeout_relevance(
        metadata_ok=False,
        metadata_reason=reason,
        exact_hits=["养鸡"],
        same_family=False,
    )
    assert decision["relevance_class"] == "topic_conflict"
    assert decision["trusted"] is False
    assert decision["status"] == "rejected_mismatch"
    assert decision["comment_allowed"] is False
    assert decision["like_allowed"] is False


def test_timeout_without_overlap_is_not_mismatch():
    decision = policy.decide_timeout_relevance(
        metadata_ok=True,
        metadata_reason="no strong asr topic",
        exact_hits=[],
        same_family=False,
    )
    assert decision["relevance_class"] == "relevance_timeout"
    assert decision["status"] == "relevance_timeout"
    assert decision["trusted"] is False
    saved = {
        "asr_status": "rejected_mismatch",
        "asr_status_reason": "标题相关性不足: 轻量模型相关性审核超过 20s，降级使用关键词证据",
        "asr_failed_reason": "asr_relevance_mismatch",
    }
    policy.reclassify_saved_visit(saved, "已经转写出来的口播")
    assert saved["asr_status"] == "relevance_timeout"
    assert saved["asr_text"] == "已经转写出来的口播"
    assert saved["asr_trusted_for_decision"] is False


def test_like_gate_blocks_untrusted_and_keeps_fresh_keyword():
    blocked = policy.apply_like_gate(
        ["like"],
        asr_text="",
        age_days=400,
        strong_keyword=True,
        min_chars=12,
    )
    assert blocked == []
    fresh = policy.apply_like_gate(
        [],
        asr_text="",
        age_days=6,
        strong_keyword=True,
        min_chars=12,
    )
    assert fresh == ["like"]
    assert policy.strong_keyword_hit(
        [{"group": "土地流转", "keyword": "土地流转"}],
        {"土地流转"},
        {"方法"},
    )


def test_timeout_release_can_like_but_not_comment():
    policy.remember_asr_policy(
        "这段口播和标题都在讲养鸡成本",
        comment_allowed=False,
        like_allowed=True,
        real_trust=False,
        relevance_class="timeout_release",
    )
    gated = policy.apply_like_gate(
        ["like", "comment", "collect"],
        asr_text="这段口播和标题都在讲养鸡成本",
        age_days=3,
        strong_keyword=False,
        min_chars=8,
    )
    assert gated == ["like"]


def test_visit_buckets_split_skip_timeout_and_conflict():
    rows = [
        {"asr_status": "skipped_no_trigger", "asr_status_reason": "未达到 ASR 触发阈值：强关键词未命中"},
        {"asr_status": "rejected_mismatch", "asr_status_reason": "轻量模型相关性审核超过 20s，降级使用关键词证据"},
        {"asr_status": "rejected_mismatch", "asr_status_reason": "ASR主题policy_social_security与标题/作者主题['chicken']冲突"},
        {"asr_status": "failed", "asr_failed_reason": "empty_or_failed_transcription"},
        {"asr_status": "trusted", "asr_text": "可信口播", "asr_trusted_for_decision": True, "actions": ["like"]},
        {"asr_status": "skipped_no_trigger", "actions": ["like"], "asr_trusted_for_decision": False},
    ]
    summary = policy.summarize_asr_rows(rows)
    assert summary["skipped_no_trigger"] == 2
    assert summary["relevance_timeout"] == 1
    assert summary["topic_mismatch"] == 1
    assert summary["asr_failed"] == 1
    assert summary["trusted"] == 1
    assert summary["untrusted_likes"] == 1
    assert policy.classify_visit_asr(rows[0]) != "transcription_failed"


def test_recency_rank_prefers_seven_days_over_likes():
    recent = policy.recency_rank_key(3, 10)
    old_viral = policy.recency_rank_key(400, 9_000_000)
    assert recent < old_viral
    assert policy.parse_card_age_days("3天前 养鸡", dt.date(2026, 10, 21)) == 3
    assert policy.parse_card_age_days("10月18日 养鸡", dt.date(2026, 10, 21)) == 3
    assert policy.boosted_like_count(10, 3) > policy.boosted_like_count(9_000_000, 400)


def test_daily_window_is_stable_and_minute_never_sixty(tmp_path):
    now = dt.datetime(2026, 10, 21, 7, 6, 0)
    path = tmp_path / "window.json"
    random.seed(1)
    start, end, created = policy.load_or_create_daily_window(
        path, now=now, start_hour=7, start_minute_span=60, end_hour=23, end_minute_max=30,
    )
    assert created is True
    assert start.minute <= 59
    assert end.minute <= 30
    assert start >= now.replace(hour=7, minute=0)
    assert start <= now.replace(hour=8, minute=0)
    again, _, created_again = policy.load_or_create_daily_window(
        path, now=now.replace(hour=12), start_hour=7, start_minute_span=60, end_hour=23, end_minute_max=30,
    )
    assert created_again is False
    assert again == start
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["date"] == "2026-10-21"


def test_window_skip_does_not_cooldown():
    assert policy.cooldown_required(0) is True
    assert policy.cooldown_required(75) is False
    assert policy.WINDOW_SKIP_CODE == 75


def test_lead_stats_ignore_non_exposure_rows(monkeypatch, tmp_path):
    leads = tmp_path / "leads.jsonl"
    events = tmp_path / "events.jsonl"
    monkeypatch.setattr(api_client_conversion, "LEADS_FILE", leads)
    monkeypatch.setattr(api_client_conversion, "EVENT_LOG_FILE", events)
    leads.write_text(
        "\n".join([
            json.dumps({"channel": "comment", "platform": "douyin", "message": "页面粘进来的标题", "phone": "18866668888"}, ensure_ascii=False),
            json.dumps({"channel": "exposure_douyin", "platform": "douyin", "message": "我想包地", "phone": ""}, ensure_ascii=False),
            json.dumps({"channel": "exposure_wechat", "platform": "wechat", "message": "茶园流转", "wechat_id": "wx_tea"}, ensure_ascii=False),
        ]) + "\n",
        encoding="utf-8",
    )
    stats = api_client_conversion.get_exposure_lead_stats()
    assert stats["total_leads"] == 2
    assert stats["douyin_leads"] == 1
    assert stats["wechat_leads"] == 1
    assert stats["with_contact"] == 1


def test_anomaly_summary_uses_visit_buckets(monkeypatch):
    import agri_studio
    rows = [
        {
            "account": "🎵 抖音1",
            "timestamp": dt.datetime.now().timestamp(),
            "asr_status": "skipped_no_trigger",
            "asr_status_reason": "未达到 ASR 触发阈值：强关键词未命中",
            "actions": ["like"],
            "asr_trusted_for_decision": False,
        },
        {
            "account": "🎵 抖音1",
            "timestamp": dt.datetime.now().timestamp(),
            "asr_status": "rejected_mismatch",
            "asr_status_reason": "轻量模型相关性审核超过 20s，降级使用关键词证据",
        },
        {
            "account": "🎵 抖音1",
            "timestamp": dt.datetime.now().timestamp(),
            "asr_status": "trusted",
            "asr_text": "可信",
            "asr_trusted_for_decision": True,
            "actions": ["comment"],
        },
    ]
    today_start = dt.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    summary = agri_studio.build_exposure_anomaly_summary(today_start, {"videos": 0, "collects": 0}, rows)
    assert summary["asr_skipped_no_trigger"] == 1
    assert summary["asr_relevance_timeout"] == 1
    assert summary["asr_trusted"] == 1
    assert summary["asr_failure_count"] == 0
    assert summary["untrusted_interaction_count"] == 1
    assert summary["channels_run_label"] == "未跑通"
    assert "无可比对" in summary["stats_mismatch_detail"]


def test_surface_comment_rejects_likes_and_agreement():
    assert policy.strip_outbound_engagement(["like", "comment", "collect"]) == ["comment"]
    assert policy.is_agreement_comment("讲得很准，确实是这个理。") is True
    assert policy.is_specific_question("这几项补贴，每亩具体能领好多？") is True
    assert policy.is_specific_question("讲得很准，每亩好多？") is False
    assert policy.surface_comment_allowed(
        age_days=10,
        fresh_comments=3,
        comment_text="每亩能领好多？",
    ) is False
    assert policy.surface_comment_allowed(
        age_days=1,
        author="芋灵辉·农业信息咨询中心",
        self_names=("芋灵辉",),
        fresh_comments=2,
        comment_text="这块地能不能交地？",
    ) is False
    assert policy.surface_comment_allowed(
        age_days=1,
        fresh_comments=0,
        comment_text="这块地能不能交地？",
    ) is False
    assert policy.surface_comment_allowed(
        age_days=1,
        fresh_comments=2,
        sent_today=2,
        comment_text="这块地能不能交地？",
    ) is False
    assert policy.surface_comment_allowed(
        age_days=1,
        fresh_comments=2,
        sent_today=1,
        comment_text="这块地能不能交地？",
    ) is True


def test_own_account_cards_require_today_and_flag_cold_median(tmp_path):
    now = dt.datetime(2026, 10, 21, 8, 0, 0)
    payload = {
        "timestamp": "2026-10-21 06:01:01",
        "account_info": {"nickname": "芋灵辉·农业信息咨询中心"},
        "overview_yesterday": {
            "播放量": "539",
            "净增粉丝": "-15",
            "作品评论": "1",
            "主页访问量": "34",
            "统计周期": "2026.10.14-2026.10.20",
        },
        "post_overview": {"播放量中位数": "39"},
    }
    (tmp_path / "douyin_1_latest.json").write_text(json.dumps(payload), encoding="utf-8")
    stale = dict(payload)
    stale["timestamp"] = "2026-10-20 06:01:01"
    stale["account_info"] = {"nickname": "旧"}
    (tmp_path / "douyin_2_latest.json").write_text(json.dumps(stale), encoding="utf-8")
    cards, missing = policy.load_own_account_cards(tmp_path, now)
    assert missing == ["2", "3"]
    assert cards[0]["collected"] is True
    assert cards[0]["plays"] == "539"
    assert cards[0]["net_fans"] == "-15"
    assert cards[0]["not_pushed"] is True
    assert cards[1]["label"] == "未采集"
    ready, detail = policy.own_account_metrics_ready(tmp_path, now)
    assert ready is False
    assert "2" in detail
