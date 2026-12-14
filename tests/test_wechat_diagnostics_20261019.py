#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verification of WeChat Channels 5-dim scoring and platform-adaptive diagnostic logic."""
import json
import pytest
import sys
from pathlib import Path

STUDIO_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_DIR))

import api_creator_assistant


def test_wechat_accounts_diagnostics_live_or_mock():
    """Verify all 3 WeChat accounts return valid verdicts and 5-dim scores."""
    for acc in ("1", "2", "3"):
        diag = api_creator_assistant._diagnose_account("wechat", acc)
        assert diag["success"] is True
        assert diag["platform"] == "wechat"
        assert diag["account_id"] == acc
        assert "verdicts" in diag
        assert len(diag["verdicts"]) >= 1
        assert "five_dims" in diag
        assert len(diag["five_dims"]) == 5
        assert "开头停留" in diag["five_dims"]
        assert "内容留存" in diag["five_dims"]
        assert "互动质量" in diag["five_dims"]
        assert "主页转化" in diag["five_dims"]
        assert "业务线索" in diag["five_dims"]
        assert "total_score" in diag
        assert 0 <= diag["total_score"] <= 100
        assert "business_layers" in diag
        assert "L1_基础" in diag["business_layers"]
        assert "L2_意向" in diag["business_layers"]
        assert "L3_转化" in diag["business_layers"]


def test_wechat_score_five_dims_platform_adaptive():
    """Verify platform=wechat scoring branch evaluates Channels metrics."""
    metrics = {
        "当日新增播放": 186.0,
        "近期推荐次数": 3.0,
        "总关注者": 150.0,
        "总视频数": 64.0,
        "当日新增互动": 1.0,
        "当日新增评论": 0.0,
        "净增关注": 2.0,
    }
    baseline = {}
    dims = api_creator_assistant._score_five_dims(metrics, baseline, platform="wechat")
    assert "播粉比" in dims["内容留存"]["metric"]
    assert "日增播放" in dims["开头停留"]["metric"]
    assert "转粉率" in dims["主页转化"]["metric"]
    assert "底池" in dims["业务线索"]["metric"]
    assert dims["内容留存"]["score"] > 70  # 186/150 = 124% >> 8%基准


if __name__ == "__main__":
    test_wechat_accounts_diagnostics_live_or_mock()
    test_wechat_score_five_dims_platform_adaptive()
    print("All WeChat diagnostic tests passed successfully.")
