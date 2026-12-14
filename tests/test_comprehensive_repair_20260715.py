#!/usr/bin/env python3
"""2026-07-15 全面修复回归：经营口径、域路由、隐私、质量门禁与 Loop 导航。"""
from pathlib import Path
import sys
import tempfile
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import api_resource_management
from growth import converter


def test_public_resource_profile_masks_private_fields():
    raw = {
        "id": "p1",
        "customer_name": "张三",
        "phone": "13812345678",
        "wechat_id": "wechat_private_01",
        "id_card": "510100199001011234",
        "raw_chat_text": "聊天原文包含 13812345678",
        "media_files": [{"path": "/tmp/id.jpg", "classification": "sensitive_id", "is_sensitive": True}],
    }
    public = api_resource_management.public_profile(raw)
    assert public["phone"] == "138****5678"
    assert public["wechat_id"].startswith("we") and "private" not in public["wechat_id"]
    assert public["id_card"] == ""
    assert public["raw_chat_text"] == ""
    assert public["media_files"] == []
    assert public["private_fields_masked"] is True


def test_resource_update_allows_clear_and_future_fields_but_blocks_system_fields():
    rows = [{"id": "p1", "ylh_id": "YLHTD001", "title": "旧标题", "future_score": 1, "resource_fields": {"旧": "值"}}]
    written = {}
    with mock.patch.object(api_resource_management, "_read_jsonl", return_value=rows), \
         mock.patch.object(api_resource_management, "_write_jsonl", side_effect=lambda path, value: written.setdefault("rows", value)):
        result = api_resource_management.update_profile("p1", {
            "title": "", "future_score": 99, "resource_fields": {}, "id": "attack", "ylh_id": "attack",
        })
    assert result["success"] is True
    updated = written["rows"][0]
    assert updated["title"] == ""
    assert updated["future_score"] == 99
    assert updated["resource_fields"] == {}
    assert updated["id"] == "p1" and updated["ylh_id"] == "YLHTD001"


def test_domain_router_is_reachable_from_main_dispatch():
    import agri_studio

    for action in ("growth.order_stats", "land.profile_stats", "content.publish_state"):
        result = agri_studio._dispatch_domain_action(action, {})
        assert result.get("success") is True, (action, result)


def test_daily_ops_uses_real_miniprogram_status_and_health_risk():
    import agri_studio

    creator = {
        "success": True,
        "accounts_health": {
            "douyin_1": {"account_name": "账号1", "login_state": "last_known_ok", "risk": "low", "data_freshness": "fresh"},
            "douyin_2": {"account_name": "账号2", "login_state": "last_known_ok", "risk": "medium", "data_freshness": "stale_yellow", "issues": ["数据过期"]},
        },
    }
    with mock.patch.object(agri_studio.api_wechat, "get_today_sales_metrics", return_value={
        "membershipRevenue": 2, "infoFeeRevenue": 3, "leadsCount": 4, "ordersCount": 5,
        "newResourcesCount": 1, "source_status": "healthy", "error": "",
    }), mock.patch.object(agri_studio.api_wechat, "get_miniprogram_sync_status", return_value={
        "success": True, "resource_count": 2, "requirement_count": 1, "public_asset_count": 2,
        "sensitive_filtered": 0, "last_synced_at": "2026-07-15T00:00:00+00:00", "error": "",
    }), mock.patch.object(agri_studio.api_creator, "_creator_accounts_health_only", return_value=creator), \
         mock.patch.object(agri_studio.api_creator, "_creator_build_data_response", return_value=creator):
        # force 绕过 45s 短缓存，保证单测稳定
        result = agri_studio.handle_daily_ops_status({"force": True})

    status = result["status"]
    assert status["core_assets"]["total_listed_resources"] == 2
    assert status["monetization"]["total_revenue"] == 5
    assert status["accounts"][0]["state"] == "正常"
    assert status["accounts"][1]["state"] == "预警"


def test_private_resource_endpoint_requires_local_origin_and_write_token():
    import agri_studio

    client = agri_studio.app.test_client()
    assert client.get("/api/write_token").status_code == 403
    token_response = client.get("/api/write_token", headers={"Referer": "http://127.0.0.1:8899/"})
    assert token_response.status_code == 200
    token = token_response.get_json()["token"]

    denied = client.post("/api", json={"action": "resource_profile_private", "id": "p1"})
    assert denied.status_code == 403
    with mock.patch.object(agri_studio.api_resource_management, "get_profile", return_value={"id": "p1", "phone": "13812345678"}):
        allowed = client.post(
            "/api",
            json={"action": "resource_profile_private", "id": "p1", "_token": token},
            headers={"Referer": "http://127.0.0.1:8899/", "X-Agri-Studio-Token": token},
        )
    assert allowed.status_code == 200
    assert allowed.get_json()["profile"]["phone"] == "13812345678"


def test_quality_gate_source_has_no_mock_or_infra_auto_pass():
    source = (ROOT / "api_matrix_publish.py").read_text(encoding="utf-8")
    assert "Script eval skipped (no upstream data)" not in source
    assert "视觉打分接口异常自动放行" not in source
    assert "publish_eligible" in source
    assert "待人工复核" in source


def test_loop_map_uses_current_parent_ids_and_live_health():
    source = (ROOT / "web/static/js/tabs/loop_map.js").read_text(encoding="utf-8")
    for old_id in ("content-factory", "matrix-publish", "growth-conversion", "knowledge-review", "audit-center"):
        assert f"tab: '{old_id}'" not in source
    assert "loop_health_status" in source
    assert "health: 95" not in source


def test_member_total_spent_uses_paid_jsonl_orders():
    from growth import crm

    with tempfile.TemporaryDirectory() as td, \
         mock.patch.object(converter, "ORDERS_FILE", Path(td) / "orders.jsonl"), \
         mock.patch.object(converter, "MEMBERS_FILE", Path(td) / "members.jsonl"), \
         mock.patch.object(crm, "CUSTOMERS_FILE", Path(td) / "customers.jsonl"), \
         mock.patch.object(crm, "NOTES_FILE", Path(td) / "notes.jsonl"):
        customer = crm.create_customer("测试客户")
        paid = converter.create_order(customer["customer_id"], "R1", amount=19.9)
        converter.mark_order_paid(paid["order_id"])
        refunded = converter.create_order(customer["customer_id"], "R2", amount=99)
        converter.mark_order_paid(refunded["order_id"])
        converter.refund_order(refunded["order_id"])

        converter.create_member(customer["customer_id"], amount=30)
        assert crm.get_customer(customer["customer_id"])["total_spent"] == 49.9


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_") and callable(value)]
    for test in tests:
        test()
    print(f"OK: {len(tests)} comprehensive repair regressions passed")
