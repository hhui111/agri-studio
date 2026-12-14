#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression checks for merging watermark removal tab into agri-tech tab."""
from pathlib import Path

ROOT = Path(__file__).parent.parent


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def _assert(cond, msg):
    if not cond:
        raise AssertionError(msg)


def test_watermark_content_is_inside_agri_tab():
    agri = _read("web/tabs/agri.html")
    required = [
        'id="agriWatermarkMergedWorkflow"',
        'id="btnSwitchAgriWatermark"',
        '智能批量去水印',
        'id="wm-input-count"',
        'id="wm-output-count"',
        'id="btn-start-wm"',
        'id="btn-stop-wm"',
        'id="wm-status-panel"',
        'id="wm-finished-list"',
        'startBatchWM()',
    ]
    for token in required:
        _assert(token in agri, f"missing merged watermark token in agri.html: {token}")


def test_index_removes_standalone_watermark_but_keeps_script():
    index = _read("web/index.html")
    _assert('data-tab="watermark-removal"' not in index, "standalone watermark nav should be removed")
    _assert('id="watermark-removal"' not in index, "standalone watermark container should be removed")
    _assert("/tabs/watermark.html" not in index, "standalone watermark fragment should not be loaded")
    _assert("/static/js/tabs/watermark.js" in index, "watermark.js must remain loaded for merged agri section")


def test_core_and_agri_js_route_watermark_inside_agri():
    core = _read("web/static/js/core.js")
    agri_js = _read("web/static/js/tabs/agri.js")
    _assert("'watermark-removal'" not in core and '"watermark-removal"' not in core, "core switch list should not include standalone watermark tab")
    _assert("agriWatermarkMergedWorkflow" in agri_js, "agri switch should reference merged watermark workflow")
    _assert("initWatermarkTab" in agri_js, "agri init should initialize merged watermark module")
    _assert("switchAgriMode('watermark')" in agri_js or 'switchAgriMode("watermark")' in agri_js, "watermark mode should be switchable")


def main():
    test_watermark_content_is_inside_agri_tab()
    test_index_removes_standalone_watermark_but_keeps_script()
    test_core_and_agri_js_route_watermark_inside_agri()
    print("OK: watermark workflow merged into agri regressions passed")


if __name__ == "__main__":
    main()
