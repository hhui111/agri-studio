"""
Unit and integration tests for Task 8:
Exposure High-Intent Comment Lead Capture & CC Integration (2026-10-19).
"""

import json
import os
import sys
import tempfile
from pathlib import Path
import pytest

# Ensure agri_studio path in sys.path
STUDIO_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if STUDIO_DIR not in sys.path:
    sys.path.insert(0, STUDIO_DIR)

import api_client_conversion


def test_is_high_intent_comment_classification():
    # 1. High intent with phone
    comment1 = "我想求租30亩果园，租金大概多少钱？电话 13912345678 详细聊聊"
    res1 = api_client_conversion.is_high_intent_comment(comment1, speaker="老张")
    assert res1["is_high_intent"] is True
    assert res1["intent_type"] in ("contact", "demand")
    assert res1["contacts"]["phone"] == "13912345678"
    assert "求租" in res1["matched_keywords"] or "租金" in res1["matched_keywords"] or "多少钱" in res1["matched_keywords"]

    # 2. High intent with WeChat
    comment2 = "有50亩水田想出租，怎么联系？加我微信: agro_farm_88"
    res2 = api_client_conversion.is_high_intent_comment(comment2, speaker="李总")
    assert res2["is_high_intent"] is True
    assert res2["intent_type"] in ("contact", "owner")
    assert res2["contacts"]["wechat"] == "agro_farm_88"

    # 3. High intent without direct contact, purely commercial demand
    comment3 = "求租20亩养殖大棚，租金怎么算？在哪里的？"
    res3 = api_client_conversion.is_high_intent_comment(comment3, speaker="王老板")
    assert res3["is_high_intent"] is True
    assert res3["intent_type"] == "demand"

    # 4. Low intent / generic positive
    comment4 = "拍得真好，农村风景太美了，支持支持！"
    res4 = api_client_conversion.is_high_intent_comment(comment4, speaker="网友A")
    assert res4["is_high_intent"] is False
    assert res4["score"] < 2


def test_ingest_exposure_comment_lead_e2e(monkeypatch):
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_leads_file = Path(tmpdir) / "test_leads.jsonl"
        tmp_events_file = Path(tmpdir) / "test_events.jsonl"
        monkeypatch.setattr(api_client_conversion, "LEADS_FILE", tmp_leads_file)
        monkeypatch.setattr(api_client_conversion, "EVENT_LOG_FILE", tmp_events_file)

        # Ingest low-intent comment -> should not create lead
        low_res = api_client_conversion.ingest_exposure_comment_lead(
            platform="douyin",
            video_key="dy_video_001",
            comment_text="随便看看，点个赞",
            speaker="围观路人",
            video_title="宜兴市芳桥街道紫藤园",
            account_id="1",
        )
        assert low_res["success"] is True
        assert low_res["is_lead"] is False

        # Ingest high-intent comment -> should create lead
        high_res = api_client_conversion.ingest_exposure_comment_lead(
            platform="channels",
            video_key="wx_video_1002",
            comment_text="求租20亩养殖大棚，租金怎么算？联系电话 18866668888 微信同步",
            speaker="农场主老周",
            video_title="江苏常州武进区150亩现代农业大棚",
            account_id="1",
        )
        assert high_res["success"] is True
        assert high_res["is_lead"] is True
        lead_data = high_res["lead"]
        assert lead_data["platform"] == "wechat"
        assert lead_data["phone"] == "18866668888"
        assert lead_data["is_high_intent"] is True
        assert lead_data["channel"] == "exposure_wechat"

        # Verify persistence in JSONL
        assert tmp_leads_file.exists()
        with open(tmp_leads_file, "r", encoding="utf-8") as f:
            lines = [json.loads(line) for line in f if line.strip()]
        assert len(lines) == 1
        assert lines[0]["phone"] == "18866668888"
        assert lines[0]["customer_name"] == "农场主老周"


def test_exposure_lead_stats(monkeypatch):
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_leads_file = Path(tmpdir) / "test_stats_leads.jsonl"
        tmp_events_file = Path(tmpdir) / "test_events.jsonl"
        monkeypatch.setattr(api_client_conversion, "LEADS_FILE", tmp_leads_file)
        monkeypatch.setattr(api_client_conversion, "EVENT_LOG_FILE", tmp_events_file)

        # Ingest 1 douyin lead with phone
        api_client_conversion.ingest_exposure_comment_lead(
            platform="douyin",
            video_key="v1",
            comment_text="我想承包鱼塘，多少钱一亩？电话 13700001111",
            speaker="张先生",
            account_id="1",
        )
        # Ingest 1 wechat lead with wechat
        api_client_conversion.ingest_exposure_comment_lead(
            platform="channels",
            video_key="v2",
            comment_text="我有茶园想要流转，微信 wx_tea_king",
            speaker="王老板",
            account_id="1",
        )

        stats = api_client_conversion.get_exposure_lead_stats()
        assert stats["total_leads"] == 2
        assert stats["douyin_leads"] == 1
        assert stats["wechat_leads"] == 1
        assert stats["with_contact"] == 2
        assert stats["by_platform"]["douyin"] == 1
        assert stats["by_platform"]["wechat"] == 1


def test_agri_studio_rpc_actions_registered():
    import agri_studio
    # Check write action list
    assert "exposure_capture_comment_lead" in agri_studio.EXPOSURE_WRITE_ACTIONS
    assert "exposure_sync_leads_to_cc" in agri_studio.EXPOSURE_WRITE_ACTIONS
    # Check read action list
    assert "exposure_get_lead_stats" in agri_studio.PROTECTED_READ_ACTIONS
    # Check action map registration
    assert "exposure_capture_comment_lead" in agri_studio.ACTION_HANDLERS
    assert "exposure_sync_leads_to_cc" in agri_studio.ACTION_HANDLERS
    assert "exposure_get_lead_stats" in agri_studio.ACTION_HANDLERS
