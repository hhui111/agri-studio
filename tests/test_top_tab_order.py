#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression checks for workflow tabs, header tools, and child subtabs."""
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
INDEX = ROOT / "web" / "index.html"
CORE = ROOT / "web" / "static" / "js" / "core.js"

# Header tools (top left) + Main tab bar
EXPECTED_HEADER_BUTTONS = [
    ("brainstorm-ai", "风暴AI"),
    ("advanced-tools", "高级工具"),
]

EXPECTED_MAIN_BUTTONS = [
    ("daily-ops", "今日经营"),
    ("resource-commodity", "农业产业资源管理（AR）"),
    ("content-acquisition", "短视频矩阵（AM）"),
    ("client-conversion", "微信客户维护（CC）"),
    ("foreign-trade-growth", "外贸经营管理（FT）"),
    ("short-drama-studio", "产业短剧平台（SD）"),
    ("video-ops-assistant", "短视频运营助手（VO）"),
    ("labor-budget-manager", "老程·劳务预算（LB）"),
]

EXPECTED_ALL_TOP_BUTTONS = EXPECTED_HEADER_BUTTONS + EXPECTED_MAIN_BUTTONS
EXPECTED_TOP_IDS = [x[0] for x in EXPECTED_ALL_TOP_BUTTONS]

EXPECTED_CONTAINER_IDS = [
    "daily-ops",
    "resource-commodity",
    "content-acquisition",
    "client-conversion",
    "foreign-trade-growth",
    "short-drama-studio",
    "video-ops-assistant",
    "labor-budget-manager",
    "brainstorm-ai",
    "advanced-tools",
]

EXPECTED_CONFIG_TOP_IDS = [
    "daily-ops",
    "resource-commodity",
    "content-acquisition",
    "client-conversion",
    "foreign-trade-growth",
    "short-drama-studio",
    "video-ops-assistant",
    "labor-budget-manager",
    "brainstorm-ai",
    "advanced-tools",
]

EXPECTED_SUB_IDS = [
    "ops-cockpit",
    "resource-management",
    "mini-program",
    "active-mining",
    "content-router",
    "content-planning-hub",
    "asr-video-pipeline",
    "ai-fast-mix",
    "hotspot-collection",
    "agri-tech",
    "promo-workflow",
    "wechat-automation",
    "resource-loop",
    "matrix-social",
    "v2r-land",
    "ft-selection",
    "ft-content",
    "ft-distribution",
    "ft-leads",
    "ft-followup",
    "ft-deal",
    "ft-delivery",
    "ft-review",
    "sd-script",
    "sd-actors",
    "sd-prompts",
    "sd-qa",
    "voa-account-ops",
    "voa-exposure",
    "brainstorm-chat",
    "knowledge-base",
    "audit-qa",
    "audit-video-review",
    "audit-recovery",
    "audit-cost",
    "audit-evolution",
    "loop-map-view",
]


def _assert(cond, msg):
    if not cond:
        raise AssertionError(msg)


def _extract_between(text, start, end):
    i = text.index(start)
    j = text.index(end, i)
    return text[i:j]


def test_tab_button_order_matches_required_order():
    html = INDEX.read_text(encoding="utf-8")
    found = re.findall(r'<button[^>]*class="tab-btn[^>]*data-tab="([^"]+)"[^>]*>([^<]+)</button>', html)
    ids = [x[0] for x in found]
    labels = [re.sub(r'^[^\\w\\u4e00-\\u9fff]+\\s*', '', x[1]).strip() for x in found]
    _assert(ids == EXPECTED_TOP_IDS, f"tab button ids order mismatch: {ids}")
    for expected_label, actual_label in zip([x[1] for x in EXPECTED_ALL_TOP_BUTTONS], labels):
        _assert(expected_label in actual_label, f"label mismatch: expected {expected_label}, got {actual_label}")


def test_tab_container_order_matches_required_order():
    html = INDEX.read_text(encoding="utf-8")
    container = _extract_between(html, '<div id="tab-container">', '</div>\n  </div>')
    ids = re.findall(r'<div id="([^"]+)" class="[^"]*\btab-content\b[^"]*"', container)
    _assert(ids == EXPECTED_CONTAINER_IDS, f"tab container order mismatch: {ids}")


def test_tabs_config_order_matches_required_order():
    core = CORE.read_text(encoding="utf-8")
    config = _extract_between(core, 'const TABS_CONFIG = [', '];')
    ids = re.findall(r"id:\s*'([^']+)'", config)
    top_ids = [item for item in ids if item in EXPECTED_CONFIG_TOP_IDS]
    sub_ids = [item for item in ids if item in EXPECTED_SUB_IDS]
    _assert(top_ids == EXPECTED_CONFIG_TOP_IDS, f"TABS_CONFIG top order mismatch: {top_ids}")
    _assert(sub_ids == EXPECTED_SUB_IDS, f"TABS_CONFIG child order mismatch: {sub_ids}")


def test_core_switch_order_matches_required_order():
    core = CORE.read_text(encoding="utf-8")
    for old_id in EXPECTED_SUB_IDS:
        # Sub-tab ID should appear somewhere in core.js (TABS_CONFIG, switch map, or handler)
        _assert(f"'{old_id}'" in core, f"child tab missing from core: {old_id}")
    for top_id in EXPECTED_CONFIG_TOP_IDS:
        _assert(f"'{top_id}'" in core, f"top tab missing from core: {top_id}")


def main():
    test_tab_button_order_matches_required_order()
    test_tab_container_order_matches_required_order()
    test_tabs_config_order_matches_required_order()
    test_core_switch_order_matches_required_order()
    print("OK: top tab order regression passed")


if __name__ == "__main__":
    main()
