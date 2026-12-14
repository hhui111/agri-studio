#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression checks for matrix social tab inside client-conversion tab."""
from pathlib import Path

ROOT = Path(__file__).parent.parent


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def _assert(cond, msg):
    if not cond:
        raise AssertionError(msg)


def test_matrix_social_content_is_inside_client_conversion():
    social = _read("web/tabs/matrix_social.html")
    required = [
        'id="matrix-social"',
        '串行窗口回复',
        'id="statDouyinPatrol"',
        'id="statWechatPatrol"',
        'id="socialNextWindow"',
        'id="btnStartDouyin1"',
        'id="btnStartWechat1"',
        'id="replyGuardHealthTableBody"',
        'id="leadsTable"',
        'id="leadsLedgerSummary"',
    ]
    for token in required:
        _assert(token in social, f"missing matrix social token in matrix_social.html: {token}")


def test_index_and_core_route_matrix_social_under_client_conversion():
    index = _read("web/index.html")
    core = _read("web/static/js/core.js")
    _assert('id="client-conversion"' in index, "client-conversion container must exist in index.html")
    _assert('/tabs/matrix_social.html' in core, "matrix_social.html fragment must be loaded from core.js")
    _assert('/static/js/tabs/social.js' in index, "social.js script must be loaded in index.html")
    _assert("'matrix-social'" in core, "matrix-social tab must be configured in core.js")
    _assert("'client-conversion'" in core, "client-conversion must be configured in core.js")


def main():
    test_matrix_social_content_is_inside_client_conversion()
    test_index_and_core_route_matrix_social_under_client_conversion()
    print("OK: matrix social under client conversion regressions passed")


if __name__ == "__main__":
    main()
