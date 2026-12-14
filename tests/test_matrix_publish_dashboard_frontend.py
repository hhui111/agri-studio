#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Frontend static regressions for publish review dashboard."""
from pathlib import Path
import subprocess


def _assert(cond, msg):
    if not cond:
        raise AssertionError(msg)


def test_publish_dashboard_dom_and_js_hooks_exist():
    root = Path(__file__).parent.parent
    js_path = root / "web" / "static" / "js" / "tabs" / "matrix_publish.js"
    res = subprocess.run(["node", "-c", str(js_path)], capture_output=True, text=True)
    _assert(res.returncode == 0, f"matrix_publish.js syntax error: {res.stderr}")
    html = (root / "web" / "tabs" / "ai_fast_mix.html").read_text(encoding="utf-8")
    js = (root / "web" / "static" / "js" / "tabs" / "matrix_publish.js").read_text(encoding="utf-8")
    _assert('id="fastMixPublishSummaryCards"' in html, "missing publish summary card container")
    _assert('id="fastMixTaskStatusFilter"' in html, "missing task status filter")
    _assert("function fastMixLoadPublishSummary" in js, "missing summary loader")
    _assert("matrix_publish_summary" in js, "summary API action not used")
    _assert("FAST_MIX_TASK_FILTER" in js, "task status filter state missing")
    _assert("fastMixSetTaskFilter" in js, "task filter function missing")
    _assert("fastMixRenderPublishSummary" in js, "summary render function missing")
    _assert("filter: '待核销'" in js, "pending writeoff card is not clickable")
    _assert("filter === '待核销'" in js, "pending writeoff video filter missing")
    _assert('id="headerBatchPublishBtn"' in html, "missing permanent publish button in dashboard header")
    _assert('id="headerConfirmWriteoffBtn"' in html, "missing permanent writeoff button in dashboard header")
    _assert('id="headerPublishFailedBtn"' in html, "missing permanent retry failed button in dashboard header")
    _assert("window.fastMixBatchPublishChecked" in js, "fastMixBatchPublishChecked not exposed on window")
    _assert("window.fastMixBatchConfirmWriteoff" in js, "fastMixBatchConfirmWriteoff not exposed on window")
    _assert("window.fastMixBatchPublishFailed" in js, "fastMixBatchPublishFailed not exposed on window")


def main():
    test_publish_dashboard_dom_and_js_hooks_exist()
    print("OK: publish dashboard frontend regressions passed")


if __name__ == "__main__":
    main()
