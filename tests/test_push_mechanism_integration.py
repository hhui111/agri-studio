"""测试推流算法机制规范深度注入与下游业务消费闭环。"""

import pytest
import api_daily_ops
import api_agri
import compliance_guard
from push_mechanism_integration import (
    load_current_push_mechanism,
    build_push_mechanism_prompt_injection,
    get_push_mechanism_compliance_notes,
    get_push_mechanism_application_status,
)


def test_push_mechanism_loading():
    """测试抓取推流规范数据能够正确加载或结构化降级。"""
    data = load_current_push_mechanism()
    assert isinstance(data, dict)
    assert "douyin" in data
    assert "wechat" in data
    assert "sources" in data


def test_push_mechanism_prompt_injection():
    """测试推流算法规范能正确组装为面向大模型的提示词注入。"""
    text = build_push_mechanism_prompt_injection("both")
    assert "平台官方最新推荐算法与推流规范" in text
    assert "抖音推荐加权链" in text
    assert "微信视频号分发双引擎" in text
    assert "前 3-5 秒" in text or "留存" in text


def test_daily_ops_prompt_integration():
    """测试今日编排文案生成提示词中已实装注入推流规范。"""
    context = {"topic": "测试温室番茄种植", "detail": "大棚防冻保暖技术"}
    prompt = api_daily_ops._build_generate_prompt(
        "resource", context, "【范本】", "【反面】"
    )
    assert "平台官方最新推荐算法与推流规范" in prompt
    assert "抖音推荐加权链" in prompt


def test_daily_ops_rewrite_prompt_integration():
    """测试文案体检未通过重写时已实装注入推流规范。"""
    row = {"title": "测试大棚", "copywriting": "这是口播内容"}
    qa_result = {"issues": ["疑似违规词"]}
    hits = [{"label": "禁词", "value": "绝对收益"}]
    context = {"topic": "大棚投资"}
    prompt = api_daily_ops._build_rewrite_prompt(
        row, qa_result, hits, "开头", "resource", context, "【范本】", "【反面】"
    )
    assert "平台官方最新推荐算法与推流规范" in prompt


def test_compliance_guard_integration():
    """测试合规质检在清洗提示词时动态挂载最新平台治理红线。"""
    raw_prompt = "请帮我生成一个大棚出租的营销文案"
    cleaned = compliance_guard.sanitize_prompt_for_compliance(raw_prompt)
    assert "【平台最新治理红线提示】" in cleaned


def test_application_status_schema():
    """测试推流算法在 8899 工作台的应用状态接口。"""
    status = get_push_mechanism_application_status()
    assert status.get("enabled") is True
    assert len(status.get("integrated_modules", [])) >= 3
