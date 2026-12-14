#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P0 regressions for WeChat Mini Program tab security and reliability."""
from pathlib import Path
from unittest import mock
import subprocess

import api_wechat

ROOT = Path(__file__).resolve().parent.parent
BRIDGE = ROOT / "tcb_db_bridge.js"
MINI_JS = ROOT / "web" / "static" / "js" / "tabs" / "miniprogram.js"
AGRI = ROOT / "agri_studio.py"


def _assert(cond, msg):
    if not cond:
        raise AssertionError(msg)


def test_tcb_bridge_has_no_hardcoded_secret_fallbacks():
    src = BRIDGE.read_text(encoding="utf-8")
    _assert("process.env.TCB_SECRET_ID ||" not in src, "TCB_SECRET_ID must not have source-code fallback")
    _assert("process.env.TCB_SECRET_KEY ||" not in src, "TCB_SECRET_KEY must not have source-code fallback")
    _assert("AKID" not in src, "Tencent secret id pattern must not be hardcoded")
    _assert("requireEnv" in src, "bridge should fail fast when secrets are missing")


def test_tcb_bridge_allows_only_expected_collections_and_soft_delete():
    src = BRIDGE.read_text(encoding="utf-8")
    _assert("ALLOWED_COLLECTIONS" in src, "collection whitelist missing")
    _assert("lands" in src and "demand_info" in src, "allowed collections should be explicit")
    _assert("validatePrefixedId" in src, "prefixed id validation missing")
    delete_region = src[src.index("async function deleteCustomer"):src.index("async function main")]
    _assert(".remove()" not in delete_region, "deleteCustomer must soft-delete, not hard remove")
    _assert("deleted" in delete_region and "deletedAt" in delete_region, "soft delete fields missing")


def test_api_wechat_preserves_bridge_errors_and_timeout():
    with mock.patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd=["node"], timeout=15)):
        res = api_wechat.list_customers()
        _assert(res.get("success") is False, res)
        _assert(res.get("code") == "TCB_TIMEOUT", res)
    with mock.patch("subprocess.run") as fake:
        fake.return_value.returncode = 1
        fake.return_value.stdout = ""
        fake.return_value.stderr = "auth failed"
        res = api_wechat.list_customers()
        _assert(res.get("success") is False, res)
        _assert(res.get("code") == "TCB_BRIDGE_FAILED", res)


def test_agri_studio_does_not_wrap_list_failure_as_success():
    src = AGRI.read_text(encoding="utf-8")
    region = src[src.index('elif action == "wechat_miniprogram_list"'):src.index('elif action == "wechat_miniprogram_get"')]
    _assert("customers_result" in region, "route should keep full api_wechat result")
    _assert('{"success": True, "customers": customers}' not in region, "route must not force success on bridge failure")


def test_frontend_masks_phone_and_wechat_by_default():
    src = MINI_JS.read_text(encoding="utf-8")
    _assert("maskPhone" in src, "phone mask helper missing")
    _assert("maskWechat" in src, "wechat mask helper missing")
    table_region = src[src.index("function renderCustomersTable"):src.index("function filterCustomerType")]
    _assert("maskPhone(c.phone" in table_region, "table must mask phone by default")
    _assert("maskWechat(c.wechat" in table_region, "table must mask wechat by default")


def test_api_wechat_list_returns_masked_contacts_on_success():
    payload = {"success": True, "list": [{"name": "张三", "phone": "13800000006", "wechat": "wechatabc"}]}
    with mock.patch.object(api_wechat, "run_bridge", return_value=payload):
        res = api_wechat.list_customers()
        c = res["customers"][0]
        _assert(c["phone"] == "150****8183", c)
        _assert(c["wechat"] == "we****bc", c)
        _assert(c["contact_masked"] is True, c)


def main():
    test_tcb_bridge_has_no_hardcoded_secret_fallbacks()
    test_tcb_bridge_allows_only_expected_collections_and_soft_delete()
    test_api_wechat_preserves_bridge_errors_and_timeout()
    test_agri_studio_does_not_wrap_list_failure_as_success()
    test_frontend_masks_phone_and_wechat_by_default()
    test_api_wechat_list_returns_masked_contacts_on_success()
    print("OK: miniprogram P0 security regressions passed")


if __name__ == "__main__":
    main()
