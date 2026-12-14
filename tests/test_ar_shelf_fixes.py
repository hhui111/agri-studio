import json
from pathlib import Path

import api_client_conversion
import api_resource_management
import api_wechat


ROOT = Path(__file__).resolve().parents[1]


def test_demand_match_writes_requirement(monkeypatch):
    captured = {}
    monkeypatch.setattr(api_client_conversion, "_iter_profiles", lambda: [])
    monkeypatch.setattr(api_client_conversion.api_wechat, "list_customers", lambda: {"customers": []})

    def add(data):
        captured["data"] = data
        return {"success": True, "customer": {"id": "demand_info:test"}}

    monkeypatch.setattr(api_client_conversion.api_wechat, "add_customer", add)
    monkeypatch.setattr(
        api_client_conversion.api_agri,
        "call_llm",
        lambda *args, **kwargs: json.dumps(
            {"matched_resources": [], "matched_customers": [], "action_plan": "跟进"},
            ensure_ascii=False,
        ),
    )

    result = api_client_conversion.match_customer_demand("想租三十亩鱼塘", save_ledger=True)

    assert result["success"] is True
    assert captured["data"]["type"] == "requirement"
    assert captured["data"]["name"].startswith("需求客户-")
    assert captured["data"]["description"] == "想租三十亩鱼塘"


def test_resource_token_comes_from_bitable_url(monkeypatch):
    monkeypatch.setenv("FEISHU_BITABLE_APP_TOKEN", "CRM_TOKEN_NOT_FOR_RESOURCES")
    token = api_resource_management.resource_bitable_app_token()
    assert token
    assert token != "CRM_TOKEN_NOT_FOR_RESOURCES"
    assert token in api_resource_management.BITABLE_URL


def test_pick_table_does_not_fall_back_to_first_table(monkeypatch):
    tables = [
        {"table_id": "tbl_video", "name": "已发视频关联表"},
        {"table_id": "tbl_land", "name": "土地信息表"},
        {"table_id": "tbl_demand", "name": "需求信息表"},
    ]
    monkeypatch.setattr(
        api_resource_management,
        "get_bitable_tables",
        lambda app_token=None: {"success": True, "tables": tables},
    )

    land = api_resource_management._pick_table_for_profile("app", {"category": "land"}, "")
    missing = api_resource_management._pick_table_for_profile("app", {"category": "facility"}, "")
    preferred = api_resource_management._pick_table_for_profile("app", {"category": "land"}, "tbl_demand")
    stale_crm = api_resource_management._pick_table_for_profile("app", {"category": "demand"}, "tbl_crm_missing")

    assert land["table_id"] == "tbl_land"
    assert missing is None
    assert preferred["table_id"] == "tbl_demand"
    assert stale_crm["table_id"] == "tbl_demand"


def test_open_paths_use_agri_resource_tree(tmp_path, monkeypatch):
    asset_root = tmp_path / "01_产业资源资产库"
    target = asset_root / "01_土地流转_TD" / "YLHTD2026091501_农业用地25亩"
    target.mkdir(parents=True)
    ledger = asset_root / "农业产业资源全景管理台账.xlsx"
    ledger.write_bytes(b"xlsx")
    monkeypatch.setattr(api_resource_management, "AGRI_ASSET_ROOT", asset_root)
    monkeypatch.setattr(api_resource_management, "AGRI_LEDGER_XLSX", ledger)

    opened = api_resource_management.resolve_asset_open_path("ledger")
    asset = api_resource_management.resolve_asset_open_path("asset", "YLHTD2026091501")
    missing = api_resource_management.resolve_asset_open_path("asset", "YLHXQ2026091701")
    junk = api_resource_management.resolve_asset_open_path("asset", "../secret")

    assert opened["path"] == str(ledger)
    assert asset["path"] == str(target)
    assert missing["success"] is False
    assert junk["success"] is False
    source = (ROOT / "agri_studio.py").read_text(encoding="utf-8")
    assert "产业资源管理（Resource）" not in source
    assert "resolve_asset_open_path" in source


def test_live_ledger_and_known_asset_dir():
    ledger = api_resource_management.resolve_asset_open_path("ledger")
    asset = api_resource_management.resolve_asset_open_path("asset", "YLHTD2026091501")
    absent = api_resource_management.resolve_asset_open_path("asset", "YLHXQ2026091701")

    assert ledger["success"] is True
    assert ledger["path"].endswith("农业产业资源全景管理台账.xlsx")
    assert "农业产业资源管理（Agri Resource）" in ledger["path"]
    assert Path(ledger["path"]).is_file()
    assert asset["success"] is True
    assert Path(asset["path"]).name.startswith("YLHTD2026091501_")
    assert absent["success"] is False


def test_reclassify_moves_only_comment_demands(monkeypatch):
    customers = [
        {"id": "lands:real", "type": "resource", "name": "青白江25亩", "description": "在售"},
        {"id": "lands:blank", "type": "resource", "name": "未命名", "description": ""},
        {"id": "lands:c1", "type": "resource", "name": "需求客户-租金高了", "description": "租金高了", "phone": "13800001111"},
        {"id": "lands:c2", "type": "resource", "name": "需求客户-多少钱", "description": "多少钱一亩"},
        {"id": "demand_info:old", "type": "requirement", "name": "需求客户-多少钱", "description": "多少钱一亩"},
    ]
    added = []
    deleted = []
    monkeypatch.setattr(api_wechat, "list_customers_raw", lambda: {"success": True, "customers": customers})
    monkeypatch.setattr(
        api_wechat,
        "add_customer",
        lambda data: added.append(data) or {"success": True, "customer": {"id": "demand_info:new"}},
    )
    monkeypatch.setattr(
        api_wechat,
        "delete_customer",
        lambda customer_id: deleted.append(customer_id) or {"success": True},
    )

    result = api_wechat.reclassify_comment_demands_off_shelf()

    assert result["success"] is True
    assert result["moved"] == 2
    assert result["already_present"] == 1
    assert [row["type"] for row in added] == ["requirement"]
    assert added[0]["name"] == "需求客户-租金高了"
    assert added[0]["phone"] == "13800001111"
    assert "lands:real" not in deleted
    assert "lands:blank" not in deleted
    assert deleted == ["lands:c1", "lands:c2"]


def test_reclassify_does_not_delete_when_copy_fails(monkeypatch):
    customers = [
        {"id": "lands:c1", "type": "resource", "name": "需求客户-补贴", "description": "有补贴吗"},
    ]
    deleted = []
    monkeypatch.setattr(api_wechat, "list_customers_raw", lambda: {"success": True, "customers": customers})
    monkeypatch.setattr(api_wechat, "add_customer", lambda data: {"success": False, "error": "denied"})
    monkeypatch.setattr(
        api_wechat,
        "delete_customer",
        lambda customer_id: deleted.append(customer_id) or {"success": True},
    )

    result = api_wechat.reclassify_comment_demands_off_shelf()

    assert result["success"] is False
    assert result["moved"] == 0
    assert deleted == []
    assert result["errors"][0]["stage"] == "add"
