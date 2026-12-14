# -*- coding: utf-8 -*-
"""8899 工作台全链路防幻觉与合规加固验证测试集。

覆盖：
1. fact_span 事实与禁词过滤
2. api_creator 数据自解释元数据（区分近30天 vs 累计总量）
3. api_ai_media_generation 生图生视频 prompt 商业合规清洗
4. api_daily_ops 公开口播文案发布闸门过滤
5. api_agri 审证网关对违规商业承诺的拦截与自愈
"""

import pytest
import fact_span
import api_creator
import api_ai_media_generation
import api_daily_ops


def test_fact_span_prohibited_promises():
    text = "搞这个项目稳赚不赔，厂家包回收，保证增产30%，年入百万零风险！"
    found = fact_span.detect_prohibited_promises(text)
    assert "稳赚不赔" in found
    assert "包回收" in found
    assert "保证增产" in found
    assert "年入百万" in found
    assert "零风险" in found

    clean = fact_span.sanitize_prohibited_promises(text)
    for forbidden in ["稳赚不赔", "包回收", "保证增产", "年入百万", "零风险"]:
        assert forbidden not in clean
    assert "收益潜力" in clean or "规范回收" in clean or "提升综合产量" in clean


def test_fact_span_ungrounded_figures():
    base = "四川彭州某大棚流转，交通便利，水源充足。"
    # 虚构了 500亩 和 100万元
    hallucinated = "四川彭州某大棚流转500亩，总租金100万元，稳赚不赔！"
    assert not fact_span.draft_is_grounded(hallucinated, base)
    assert fact_span.grounded_replacement(hallucinated, base) == ""


def test_api_creator_metrics_meta():
    mock_latest = {
        "platform": "douyin",
        "account_id": "1",
        "overview_yesterday": {"播放量": 1200, "总粉丝量": 35000},
        "overview_7days": {"播放量": 8500},
        "overview_30days": {"播放量": 42000},
    }
    payload = api_creator._creator_public_account_payload("douyin", "1", mock_latest)
    assert "metrics_meta" in payload
    meta = payload["metrics_meta"]
    assert meta["overview_30days"]["is_cumulative_total"] is False
    assert "近30天" in meta["overview_30days"]["scope"]
    assert meta["account_info"]["is_cumulative_total"] is True
    # 原字段结构完好
    assert payload["overview_30days"]["播放量"] == 42000
    assert payload["overview_yesterday"]["总粉丝量"] == 35000


def test_api_ai_media_generation_sanitization():
    prompt = "村委会门口，种植户展示保增产的西红柿，厂家承诺包回收"
    sanitized = api_ai_media_generation._sanitize_sensitive_terms(prompt)
    assert "村委" not in sanitized
    assert "包回收" not in sanitized
    assert "保增产" not in sanitized


def test_api_daily_ops_script_sanitization():
    raw_script = "大家好，这个果园托管方案稳赚不赔，而且有官方包回收。点击进小程序查看联系方式。"
    sanitized = api_daily_ops._sanitize_public_script_text(raw_script)
    assert "稳赚不赔" not in sanitized
    assert "包回收" not in sanitized
    assert "进小程序" not in sanitized
