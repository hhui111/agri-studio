"""需求池掘客（A 模块）功能验证：话术、电话提取、来源放行、全链路落库。"""

import importlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODULE_DIR = ROOT.parent / "active_mining"
if str(MODULE_DIR) not in sys.path:
    sys.path.insert(0, str(MODULE_DIR))

from config import DEMAND_POOL_TEMPLATES  # noqa: E402
from lead_store import build_lead  # noqa: E402
from runner import (  # noqa: E402
    DEMAND_POOL_SOURCES,
    OUTREACH_ELIGIBLE_SOURCES,
    _dm_draft,
    is_outreach_eligible,
)
from source_demand_pool import _normalize  # noqa: E402


@pytest.fixture()
def isolated_lead(tmp_path, monkeypatch):
    monkeypatch.setattr("lead_store.LEADS_FILE", tmp_path / "leads.jsonl")
    monkeypatch.setattr("lead_store.RESOURCE_LEADS", tmp_path / "resource_leads.jsonl")
    monkeypatch.setattr("lead_store.WORK_DIR", tmp_path)
    return tmp_path


def test_demand_sources_are_outreach_eligible():
    assert "demand_tuliu" in OUTREACH_ELIGIBLE_SOURCES
    assert "demand_58" in OUTREACH_ELIGIBLE_SOURCES
    assert "demand_seed" in OUTREACH_ELIGIBLE_SOURCES
    assert is_outreach_eligible({"source": "demand_tuliu"})
    assert is_outreach_eligible({"source": "demand_58"})
    assert is_outreach_eligible({"source": "demand_seed"})


def test_demand_pool_templates_are_push_style():
    # 需求池话术：推资源式，不能是评论掘客的「你是转出还是想找」
    assert DEMAND_POOL_TEMPLATES
    assert any("我有" in t or "资源" in t or "我这边" in t for t in DEMAND_POOL_TEMPLATES)
    # 占位符完整
    for t in DEMAND_POOL_TEMPLATES:
        assert "{greet}" in t and "{hint}" in t


def test_dm_draft_demand_pool_uses_push_template():
    draft = _dm_draft("求租土地", video_title="求租成都50亩水田", comment="想租50亩水田种水稻", demand_pool=True)
    assert draft
    assert "你是转出还是想找" not in draft  # 不是评论掘客话术
    assert "成都" in draft or "50亩" in draft or "水田" in draft  # hint 提炼进来了


def test_normalize_extracts_phone_and_fields():
    item = _normalize(
        {
            "title": "求租成都周边50亩水田",
            "desc": "想租50亩水田种水稻，电话13812345678",
            "nickname": "张先生",
            "url": "https://www.tuliu.com/xuqiu/xxx",
        },
        "demand_seed",
    )
    assert item["contact"] == "13812345678"
    assert item["source"] == "demand_seed"
    assert item["platform"] == "demand_pool"
    assert "50亩" in item["comment"]


def test_normalize_phone_from_title_fallback():
    item = _normalize({"title": "求租鱼塘 13987654321", "desc": ""}, "demand_58")
    assert item["contact"] == "13987654321"


def test_redacted_phone_extraction():
    """土流/58 详情页电话脱敏（189****6911），必须能被抠出供人工跟进。"""
    from browser_demand_pool import _PHONE_REDACTED_RE

    m = _PHONE_REDACTED_RE.search("童先生 189****6911 查看")
    assert m and m.group(0) == "189****6911"
    m2 = _PHONE_REDACTED_RE.search("联系卖家 188***1234")
    assert m2 and m2.group(0) == "188***1234"


def test_full_pipeline_build_lead_with_extra(isolated_lead):
    """候选 → 分类 → build_lead（含 extra.contact/demand_url）全链路。"""
    from classifier import classify_comment

    clf = classify_comment("求租成都100亩大棚，想种蔬菜", video_title="求租大棚")
    assert clf.is_lead

    rec = build_lead(
        platform="demand_pool",
        account="1",
        nickname="李老板",
        comment="求租成都100亩大棚，想种蔬菜",
        classification=clf,
        source="demand_tuliu",
        video_title="求租大棚",
        video_url="https://www.tuliu.com/xuqiu/abc",
        dm_draft=_dm_draft(clf.topic, video_title="求租大棚", comment="求租成都100亩大棚，想种蔬菜", demand_pool=True),
        extra={"contact": "13712345678", "demand_url": "https://www.tuliu.com/xuqiu/abc"},
    )
    assert rec["platform"] == "demand_pool"
    assert rec["source"] == "demand_tuliu"
    assert rec["extra"]["contact"] == "13712345678"
    assert rec["extra"]["demand_url"].startswith("https://")
    assert rec["dm_draft"] and "大棚" in rec["dm_draft"]


def test_demand_pool_in_dedup_and_dm_flow():
    # 需求池商机走统一的 dedup 键结构（platform+nickname+comment+url）
    from runner import _dedup_key

    a = {"platform": "demand_pool", "nickname": "王", "comment": "求租50亩", "video_url": "https://a"}
    b = {"platform": "demand_pool", "nickname": "王", "comment": "求租50亩", "video_url": "https://a"}
    c = {"platform": "demand_pool", "nickname": "王", "comment": "求租80亩", "video_url": "https://a"}
    assert _dedup_key(a) == _dedup_key(b)
    assert _dedup_key(a) != _dedup_key(c)
