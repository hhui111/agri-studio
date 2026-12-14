#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression: move refresh current tab button into global assistant header row."""
from pathlib import Path

ROOT = Path(__file__).parent.parent
INDEX = ROOT / "web" / "index.html"


def _assert(cond, msg):
    if not cond:
        raise AssertionError(msg)


def test_refresh_button_lives_in_header_assistant_row_only():
    html = INDEX.read_text(encoding="utf-8")
    _assert('id="assistantHeaderRow"' in html, "assistant header row missing")
    _assert('id="globalRefreshCurrentTabBtn"' in html, "global refresh button missing")
    _assert('onclick="refreshCurrentActiveTab()"' in html, "global refresh button not wired to active-tab refresh")
    _assert('您的全流程 AI 农业生产助手' in html, "assistant subtitle missing")
    _assert(html.count('仅刷新当前页签') == 1, "refresh button text should appear only once globally")
    _assert('const refreshHeader =' not in html, "per-tab refresh header injection should be removed")
    _assert('target.innerHTML = refreshHeader +' not in html, "tab content should not prepend refresh header")
    _assert('function refreshCurrentActiveTab()' in html, "active-tab refresh function missing")


def main():
    test_refresh_button_lives_in_header_assistant_row_only()
    print("OK: global refresh button header layout regression passed")


if __name__ == "__main__":
    main()
