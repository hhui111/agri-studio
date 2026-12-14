import tempfile
from pathlib import Path
from unittest import mock

from growth import converter, crm
from growth.router import growth_router
from land import processor, publisher
from land.router import land_router


def test_growth_router_exposes_member_and_quota_actions():
    with mock.patch.object(crm, "get_customer", return_value={"customer_id": "C1"}), \
         mock.patch.object(converter, "create_member", return_value={"member_id": "M1"}) as create, \
         mock.patch.object(converter, "use_view_quota", return_value={"success": True, "remaining": 29}) as use:
        created = growth_router("growth.create_member", {
            "customer_id": "C1", "tier": "monthly", "months": 1, "amount": 30,
        })
        consumed = growth_router("growth.use_view_quota", {"customer_id": "C1"})

    assert created["success"] is True
    assert created["member"]["member_id"] == "M1"
    create.assert_called_once()
    assert consumed == {"success": True, "remaining": 29}
    use.assert_called_once_with("C1")


def test_single_pay_order_requires_customer_and_listed_resource():
    with mock.patch.object(crm, "get_customer", return_value=None):
        result = growth_router("growth.create_order", {
            "customer_id": "missing", "resource_id": "TD0001", "amount": 9.9,
        })
    assert result == {"success": False, "error": "客户不存在"}

    with mock.patch.object(crm, "get_customer", return_value={"customer_id": "C1"}), \
         mock.patch.object(publisher, "get_listing", return_value=None):
        result = growth_router("growth.create_order", {
            "customer_id": "C1", "resource_id": "TD0001", "amount": 9.9,
        })
    assert result == {"success": False, "error": "资源不存在或未上架"}


def test_money_validation_rejects_nan_and_negative_values():
    for amount in ("NaN", -1, float("inf")):
        try:
            converter.create_order("C1", "TD0001", amount=amount)
        except ValueError:
            pass
        else:
            raise AssertionError(f"invalid amount accepted: {amount!r}")


def test_listing_route_never_exports_sensitive_images_or_full_address_by_default():
    with tempfile.TemporaryDirectory() as td, \
         mock.patch.object(processor, "PROFILE_FILE", Path(td) / "profiles.jsonl"), \
         mock.patch.object(publisher, "PROFILE_FILE", Path(td) / "profiles.jsonl"), \
         mock.patch.object(publisher, "LISTING_FILE", Path(td) / "listings.jsonl"):
        profile = processor.create_profile("land", {
            "title": "测试土地",
            "region": "浙江省杭州市",
            "address": "浙江省杭州市某村8号",
            "phone": "13800000000",
        }, sensitive_files=["/private/id-card.jpg"])
        result = land_router("land.publish_resource", {
            "ylh_id": profile["ylh_id"],
            "listing_config": {"single_pay_price": 9.9, "member_tier": "monthly"},
        })

    assert result["success"] is True
    listing = result["listing"]
    assert listing["address"] == "浙江省杭州市"
    assert "sensitive_images" not in listing
    assert "phone" not in listing
