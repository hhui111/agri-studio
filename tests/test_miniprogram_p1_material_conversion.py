#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P1 regressions for WeChat Mini Program material and conversion loop."""
from pathlib import Path
from unittest import mock
import api_wechat

ROOT = Path(__file__).resolve().parent.parent
MINI_HTML = ROOT / "web" / "tabs" / "miniprogram.html"
MINI_JS = ROOT / "web" / "static" / "js" / "tabs" / "miniprogram.js"
AGRI = ROOT / "agri_studio.py"


def _assert(cond, msg):
    if not cond:
        raise AssertionError(msg)


def test_public_miniprogram_assets_only_returns_public_horizontal_business_media():
    profiles = [{
        "id": "p1",
        "ylh_id": "YLHSS2026062201",
        "customer_name": "测试客户",
        "category_label": "农业设施",
        "media_files": [
            {"path": "/tmp/public16x9.jpg", "original_filename": "public16x9.jpg", "classification": "business", "is_sensitive": False, "public_visible": True, "sync_to_public_bitable": True, "aspect_ratio": "16:9"},
            {"path": "/tmp/public6x19.jpg", "original_filename": "public6x19.jpg", "classification": "business", "is_sensitive": False, "public_visible": True, "sync_to_public_bitable": True, "aspect_ratio": "6:19"},
            {"path": "/tmp/vertical9x16.jpg", "original_filename": "vertical9x16.jpg", "classification": "business", "is_sensitive": False, "public_visible": True, "sync_to_public_bitable": True, "aspect_ratio": "9:16"},
            {"path": "/tmp/chat.jpg", "original_filename": "chat.jpg", "classification": "sensitive_chat", "is_sensitive": True, "public_visible": False, "sync_to_public_bitable": False, "aspect_ratio": "16:9"},
        ]
    }]
    with mock.patch.object(api_wechat.api_resource_management, "list_profiles", return_value=profiles):
        res = api_wechat.list_miniprogram_public_assets()
    _assert(res["success"] is True, res)
    _assert(res["total_public_assets"] == 2, res)
    _assert(res["sensitive_filtered"] == 1, res)
    _assert(res["non_horizontal_filtered"] == 1, res)
    names = [a["name"] for a in res["assets"]]
    _assert(names == ["public16x9.jpg", "public6x19.jpg"], names)


def test_resource_cards_are_public_safe_and_include_crm_fields():
    customers = [
        {"id": "lands:abc123", "ylh_id": "YLHSS2026062201", "name": "张三", "phone": "150****8183", "wechat": "wx****99", "type": "resource", "landLocation": "成都崇州", "landArea": 30, "landType": "农业设施", "description": "交通方便，水电齐全", "raw_chat_text": "电话13800000006"},
        {"id": "demand_info:def456", "name": "李四", "phone": "139****0000", "type": "requirement", "landLocation": "成都周边", "landArea": 20, "landType": "寻地需求", "description": "找大棚"},
    ]
    assets = [{"profile_id": "lands:abc123", "media_url": "/media/x", "name": "cover.jpg", "aspect_ratio": "16:9", "path": "/Users/private/cover.jpg", "file_token": "secret-token"}]
    cards = api_wechat.build_miniprogram_resource_cards(customers, assets)
    _assert(len(cards) == 1, cards)
    card = cards[0]
    forbidden = {"phone", "wechat", "customer_name", "raw_chat_text", "path", "file_token", "drive_folder_token", "feishu_record_id"}
    _assert(forbidden.isdisjoint(card.keys()), card)
    _assert(card["business_id"] == "YLHSS2026062201", card)
    _assert(card["crm_follow_status"] == "新线索", card)
    _assert(card["cta"] == "预约看地/咨询详情", card)
    _assert(card["cover_media"]["media_url"] == "/media/x", card)
    _assert(card["public_media_count"] == 1, card)
    _assert(len(card["selling_points"]) >= 2, card)


def test_sync_status_reports_cloudbase_counts_and_asset_counts():
    with mock.patch.object(api_wechat, "list_customers", return_value={"success": True, "customers": [{"type": "resource"}, {"type": "requirement"}]}), \
         mock.patch.object(api_wechat, "list_miniprogram_public_assets", return_value={"success": True, "total_public_assets": 3, "sensitive_filtered": 2, "non_horizontal_filtered": 1, "assets": []}):
        status = api_wechat.get_miniprogram_sync_status()
    _assert(status["success"] is True, status)
    _assert(status["cloudbase_status"] == "正常", status)
    _assert(status["resource_count"] == 1 and status["requirement_count"] == 1, status)
    _assert(status["public_asset_count"] == 3 and status["sensitive_filtered"] == 2, status)


def test_frontend_contains_status_asset_and_resource_card_sections():
    html = MINI_HTML.read_text(encoding="utf-8")
    js = MINI_JS.read_text(encoding="utf-8")
    _assert("miniprogramSyncStatusCards" in html, "sync status section missing")
    _assert("miniprogramPublicAssetsPanel" in html, "public assets section missing")
    _assert("miniprogramResourceCardsGrid" in html, "resource cards section missing")
    _assert("loadMiniProgramSyncStatus" in js, "sync status loader missing")
    _assert("loadMiniProgramPublicAssets" in js, "public assets loader missing")
    _assert("loadMiniProgramResourceCards" in js, "resource cards loader missing")


def test_agri_studio_exposes_p1_miniprogram_actions():
    src = AGRI.read_text(encoding="utf-8")
    for action in ["wechat_miniprogram_sync_status", "wechat_miniprogram_public_assets", "wechat_miniprogram_resource_cards"]:
        _assert(action in src, f"missing action {action}")


def main():
    test_public_miniprogram_assets_only_returns_public_horizontal_business_media()
    test_resource_cards_are_public_safe_and_include_crm_fields()
    test_sync_status_reports_cloudbase_counts_and_asset_counts()
    test_frontend_contains_status_asset_and_resource_card_sections()
    test_agri_studio_exposes_p1_miniprogram_actions()
    print("OK: miniprogram P1 material/conversion regressions passed")


if __name__ == "__main__":
    main()
