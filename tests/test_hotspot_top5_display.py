#!/usr/bin/env python3
"""Static regression checks for hotspot TOP5 dashboard display."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOTSPOT_JS = ROOT / "web/static/js/tabs/hotspot.js"
HOTSPOT_HTML = ROOT / "web/tabs/hotspot.html"


def test_hotspot_frontend_limits_visible_ranking_to_top5():
    js = HOTSPOT_JS.read_text(encoding="utf-8")
    assert "filtered = filtered.slice(0, 5);" in js
    assert "filtered = filtered.slice(0, 20);" not in js


def test_hotspot_title_says_top5_not_top20():
    html = HOTSPOT_HTML.read_text(encoding="utf-8")
    assert "🔥 实时热点榜单 TOP 5" in html
    assert "🔥 实时热点榜单 TOP 20" not in html
