#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression checks for merging topic workflow into agri-tech tab."""
from pathlib import Path

ROOT = Path(__file__).parent.parent


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def _assert(cond, msg):
    if not cond:
        raise AssertionError(msg)


def test_topic_content_is_inside_agri_tab():
    agri = _read("web/tabs/agri.html")
    required = [
        'id="agriPrimaryWorkflow"',
        'id="agriTopicMergedWorkflow"',
        'id="btnSwitchAgriPrimary"',
        'id="btnSwitchAgriTopic"',
        '选题与深度文案',
        'id="topic-step-1"',
        'id="customTopicUrl"',
        'id="topicList"',
        'id="topicScriptArea"',
        'id="topicHook"',
        'id="topicContent"',
        'id="topicVideoPrompts"',
    ]
    for token in required:
        _assert(token in agri, f"missing merged topic token in agri.html: {token}")


def test_index_removes_standalone_topic_but_keeps_script():
    index = _read("web/index.html")
    _assert('data-tab="topic-workflow"' not in index, "standalone topic nav should be removed")
    _assert('id="topic-workflow"' not in index, "standalone topic container should be removed")
    _assert("/tabs/topic.html" not in index, "standalone topic fragment should not be loaded")
    _assert("/static/js/tabs/topic.js" in index, "topic.js must remain loaded for merged agri section")


def test_core_hotspot_and_agri_js_route_topic_inside_agri():
    core = _read("web/static/js/core.js")
    agri_js = _read("web/static/js/tabs/agri.js")
    hotspot_js = _read("web/static/js/tabs/hotspot.js")
    _assert("'topic-workflow'" not in core and '"topic-workflow"' not in core, "core switch list should not include standalone topic tab")
    _assert("function switchAgriMode" in agri_js, "agri submode switch function missing")
    _assert("initTopicTab" in agri_js, "agri init should initialize merged topic module")
    _assert("agriTopicMergedWorkflow" in agri_js, "agri switch should reference merged topic workflow")
    _assert('data-tab="topic-workflow"' not in hotspot_js and "[data-tab='topic-workflow']" not in hotspot_js, "hotspot should not route to removed topic tab")
    _assert("switchAgriMode('topic')" in hotspot_js or 'switchAgriMode("topic")' in hotspot_js, "hotspot should switch agri internal topic mode")


def main():
    test_topic_content_is_inside_agri_tab()
    test_index_removes_standalone_topic_but_keeps_script()
    test_core_hotspot_and_agri_js_route_topic_inside_agri()
    print("OK: topic workflow merged into agri regressions passed")


if __name__ == "__main__":
    main()
