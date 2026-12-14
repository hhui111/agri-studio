#!/usr/bin/env python3
"""P0 locks from 2026-09-17 agri resource tab audit."""
from __future__ import annotations

import csv
import importlib
import json
import sys
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parent.parent
MODULE_DIR = ROOT.parent / "active_mining"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(MODULE_DIR) not in sys.path:
    sys.path.insert(0, str(MODULE_DIR))

import api_resource_management
import runtime_config


@pytest.fixture()
def isolated_runtime(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime_config, "CONFIG_FILE", tmp_path / "runtime_config.json")
    monkeypatch.setattr(runtime_config, "WORK_DIR", tmp_path)
    monkeypatch.delenv("ACTIVE_MINING_LIVE_OUTREACH_ACCEPTED", raising=False)
    monkeypatch.delenv("ACTIVE_MINING_DRY_RUN", raising=False)
    monkeypatch.delenv("ACTIVE_MINING_AUTO_DM", raising=False)
    return tmp_path


def test_live_outreach_lock_forces_dry_run(isolated_runtime, monkeypatch):
    cfg = runtime_config.save_runtime_config({"dry_run": False, "auto_dm": True, "demand_pool_platforms": ""})
    assert cfg["dry_run"] is True
    assert cfg["auto_dm"] is False
    assert cfg["live_outreach_accepted"] is False
    env = runtime_config.config_to_env(cfg)
    assert env["ACTIVE_MINING_DRY_RUN"] == "1"
    assert env["ACTIVE_MINING_AUTO_DM"] == "0"
    assert env["ACTIVE_MINING_DEMAND_PLATFORMS"] == ""


def test_empty_platforms_do_not_fallback_to_tuliu(isolated_runtime, monkeypatch):
    monkeypatch.setenv("ACTIVE_MINING_LIVE_OUTREACH_ACCEPTED", "1")
    cfg = runtime_config.save_runtime_config({"demand_pool_platforms": "", "dry_run": True})
    env = runtime_config.config_to_env(cfg)
    assert env["ACTIVE_MINING_DEMAND_PLATFORMS"] == ""


def test_accepted_env_allows_live_config(isolated_runtime, monkeypatch):
    monkeypatch.setenv("ACTIVE_MINING_LIVE_OUTREACH_ACCEPTED", "1")
    cfg = runtime_config.save_runtime_config({"dry_run": False, "auto_dm": True})
    assert cfg["dry_run"] is False
    assert cfg["auto_dm"] is True
    env = runtime_config.config_to_env(cfg)
    assert env["ACTIVE_MINING_DRY_RUN"] == "0"
    assert env["ACTIVE_MINING_AUTO_DM"] == "1"


def test_public_profile_truncates_address_and_drops_id_card():
    raw = {
        "id": "p1",
        "customer_name": "张三",
        "phone": "13812345678",
        "wechat_id": "wechat_private_01",
        "id_card": "510100199001011234",
        "address": "四川省成都市双流区彭镇岷江村6组88号",
        "raw_chat_text": "聊天原文",
        "resource_fields": {"完整地址": "双流区彭镇岷江村6组"},
        "media_files": [{"path": "/tmp/id.jpg", "classification": "sensitive_id", "is_sensitive": True}],
    }
    public = api_resource_management.public_profile(raw)
    assert public["phone"] == "138****5678"
    assert public["id_card"] == ""
    assert public["address"] == "四川省成都市双流区彭镇"
    assert "村" not in public["resource_fields"]["完整地址"]
    assert public["raw_chat_text"] == ""
    assert public["media_files"] == []


def test_business_filename_cannot_override_id_or_contract():
    media = {"original_filename": "身份证正面.jpg", "classification": "business", "path": "/tmp/x.jpg"}
    classified = api_resource_management._apply_media_classification(dict(media), "business")
    assert classified["classification"] == "sensitive_id"
    assert classified["public_visible"] is False


def test_vision_hit_reclassifies_business(monkeypatch):
    media = {"original_filename": "land.jpg", "classification": "business", "path": "/tmp/land.jpg"}
    monkeypatch.setattr(
        api_resource_management,
        "_detect_sensitive_document",
        lambda path: {"kind": "sensitive_contract", "reason": "contract title"},
    )
    out = api_resource_management._reclassify_business_if_sensitive(dict(media))
    assert out["classification"] == "sensitive_contract"
    assert out["public_visible"] is False


def test_csv_export_masks_and_truncates(tmp_path, monkeypatch):
    rows = [{
        "ylh_id": "YLHTD1",
        "customer_name": "李四",
        "phone": "13900001111",
        "wechat_id": "wxid_secret",
        "category_label": "土地",
        "title": "农田",
        "area": "10亩",
        "price": "1000",
        "address": "成都市崇州市道明镇天民村九组",
        "intent": "出租",
        "feishu_status": "已同步",
        "updated_at": "2026-09-17",
        "id_card": "510100199001011234",
    }]
    monkeypatch.setattr(api_resource_management, "_read_jsonl", lambda path: rows)
    monkeypatch.setattr(api_resource_management, "DATA_DIR", tmp_path)
    result = api_resource_management.export_profiles_csv()
    assert result["success"] is True
    with open(result["file_path"], encoding="utf-8-sig") as f:
        exported = list(csv.DictReader(f))
    assert exported[0]["phone"] == "139****1111"
    assert "村" not in exported[0]["address"]
    assert "id_card" not in exported[0]


def test_miniprogram_push_omits_id_card_and_truncates_address():
    import sync_miniprogram_resource as sync
    updates = sync.map_profile_to_miniprogram_updates({
        "customer_name": "王五",
        "phone": "13700002222",
        "id_card": "510100199001011234",
        "address": "四川省绵阳市江油市武都镇某某村3组",
        "title": "鱼塘",
    })
    assert "idCard" not in updates
    assert "村" not in updates.get("fullAddress", "")
    assert updates["fullAddress"].endswith("镇") or "武都镇" in updates["fullAddress"]


def test_protected_read_includes_mining_actions():
    import agri_studio
    for action in (
        "get_active_mining_config",
        "get_active_mining_stats",
        "get_active_mining_logs",
        "list_active_mining_leads",
    ):
        assert action in agri_studio.PROTECTED_READ_ACTIONS


def test_dm_queue_stays_dry_without_acceptance(monkeypatch):
    dm_sender = importlib.import_module("dm_sender")
    monkeypatch.setattr(dm_sender, "live_outreach_accepted", lambda: False)
    monkeypatch.setattr(dm_sender, "load_runtime_config", lambda: {"dry_run": False, "auto_dm": True, "max_dm_per_cycle": 1})
    monkeypatch.setattr(dm_sender, "pending_dm_leads", lambda **kwargs: [{
        "id": "l1", "nickname": "n", "dm_draft": "hi", "platform": "douyin",
    }])
    updated = []
    monkeypatch.setattr(dm_sender, "update_lead", lambda lead_id, patch: updated.append(patch))
    monkeypatch.setattr(dm_sender, "should_stop", lambda: False)
    monkeypatch.setattr(dm_sender, "human_sleep", lambda a, b: None)
    monkeypatch.setattr(dm_sender, "log", lambda *a, **k: None)
    res = dm_sender.process_dm_queue(account="1", force=True)
    assert res["dry_run"] is True
    assert res["sent"] == 0
    assert updated and updated[0]["dm_status"] == "dry_run"
