"""路径 C 需求视频文案检查（check_demand_copy / build_demand_topics / build_demand_fallback_copy）单元测试。

纯函数测试：只用下方虚构档案，不读写任何台账、不调用 LLM、不碰飞书。
运行：/opt/miniconda3/bin/python3 -I -m pytest tests/test_demand_copy_check.py -q
（需在 agri_studio 目录下运行）
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import json  # noqa: E402
import pytest  # noqa: E402

import api_daily_ops as do  # noqa: E402

PROFILE = {
    "ylh_id": "YLHXQ_TEST_0001",
    "category": "demand",
    "customer_name": "黄建国",
    "resource_fields": {
        "期望区域": "四川雅安汉源",
        "需求面积": "50-100亩",
        "产业类型": "果蔬种植需求",
        "种植品类": "适合种植果树",
        "海拔要求": "海拔1200米以上",
        "水源保障": "有灌溉水源",
        "联系电话": "13812345678",
    },
}


@pytest.fixture(scope="module")
def base():
    fb = do.build_demand_fallback_copy(PROFILE, "douyin_1")
    return fb["title"], fb["copywriting"], fb["topic"]


def _check(title, copy, account_key="douyin_1", topic=""):
    return do.check_demand_copy(PROFILE, title, copy, account_key=account_key, topic=topic)


def test_fallback_passes_both_accounts():
    for key in ("douyin_1", "wechat_1"):
        fb = do.build_demand_fallback_copy(PROFILE, key)
        assert _check(fb["title"], fb["copywriting"], key, fb["topic"]) == [], key
        assert "13812345678" not in fb["copywriting"]
        assert "黄" not in fb["title"] + fb["copywriting"]


def test_fallback_wording_is_natural():
    fb = do.build_demand_fallback_copy(PROFILE, "douyin_1")
    assert "的地的地" not in fb["copywriting"]
    assert "种植方向为适合" not in fb["copywriting"]


@pytest.mark.parametrize(
    "mutate, keyword",
    [
        (lambda c: c.replace("50-100亩", "上百亩"), "模糊亩数"),
        (lambda c: c.replace("50-100亩", "57-100亩"), "数字一致"),
        (lambda c: "黄总" + c, "隐私"),
        (lambda c: c + "电话13812345678", "手机号"),
        (lambda c: c + "加V详聊。", "导流"),
        (lambda c: c + "本地块现对外出租。", "口吻"),
        (lambda c: c + "我们已实勘过。", "实勘"),
        (lambda c: c + "下期再讲。", "禁用语"),
        (lambda c: c + "要求权属清晰支持流转备案。", "事实违规"),
        (lambda c: c + "还有补贴。", "事实违规"),
        (lambda c: c + "这块地绝对稳赚。", "平台合规"),
    ],
)
def test_bad_copy_is_rejected(base, mutate, keyword):
    title, copy, _ = base
    issues = _check(title, mutate(copy))
    assert any(keyword in i for i in issues), issues


def test_title_rules(base):
    title, copy, _ = base
    assert any("标题" in i for i in _check("", copy))
    assert any("超长" in i for i in _check("求租" + "很" * 40, copy))
    assert any("禁用语" in i for i in _check("【实勘档案】" + title, copy))
    assert any("#" in i for i in _check(title + "#土地流转", copy))


def test_cta_per_platform(base):
    title, copy, _ = base
    no_cta = copy.replace("评论区", "").replace("私信", "")
    assert any("行动号召" in i for i in _check(title, no_cta, "douyin_1"))
    wechat = do.build_demand_fallback_copy(PROFILE, "wechat_1")
    assert any("行动号召" in i for i in _check(wechat["title"], wechat["copywriting"].replace("转", "发"), "wechat_1"))


def test_too_short():
    assert any("长度" in i for i in _check("求租｜汉源找50-100亩果蔬地", "有客户找地。私信。"))


def test_promise_word_allowed_when_in_profile(base):
    title, copy, _ = base
    prof = {**PROFILE, "resource_fields": {**PROFILE["resource_fields"], "设施要求": "要求权属清晰"}}
    issues = do.check_demand_copy(prof, title, copy + "要求权属清晰。", account_key="douyin_1")
    assert not any("事实违规" in i for i in issues), issues


def test_demand_topics():
    t = do.build_demand_topics("#农业避坑 #大棚改造 #三农", "求租｜汉源找果蔬地", "配套水电路")
    tags = t.split()
    assert 4 <= len(tags) <= 5
    assert "#找地对接" in tags and "#土地流转" in tags
    assert "#农业避坑" not in tags and "#大棚改造" not in tags
    assert tags[-1] == "#芋灵辉"
    t2 = do.build_demand_topics("", "求租大棚", "找连栋大棚")
    assert "#找地对接" in t2.split()


@pytest.mark.parametrize(
    "brief, expect",
    [
        (
            {"region": "川西江油至大邑一带（海拔1200~3000米）", "area": "200亩以上（意向300~500亩）",
             "usage": "高山冷凉反季节蔬菜种植", "method": "求租"},
            "求租｜川西江油至大邑找200亩以上高山冷凉反季节蔬菜种植用地",
        ),
        (
            {"region": "四川雅安汉源", "area": "50-100亩", "usage": "种养场地", "method": "求租"},
            "求租｜四川雅安汉源找50-100亩种养场地",
        ),
    ],
)
def test_demand_title_fits_30_without_cut(brief, expect):
    t = do.build_demand_title(brief)
    assert t == expect
    assert len(t) <= 30


def test_demand_title_always_within_30():
    long_brief = {
        "region": "四川省凉山彝族自治州会理市至攀枝花市米易县仁和区一带",
        "area": "1000亩以上",
        "usage": "高标准设施农业现代化智能温室大棚育苗基地建设",
        "method": "求租/求购",
    }
    t = do.build_demand_title(long_brief)
    assert len(t) <= 30
    assert t.startswith("求租｜") and t.endswith("大棚地")
    assert "1000亩" in t


def test_fallback_title_within_30_for_long_profile():
    prof = {"category": "demand", "resource_fields": {
        "期望区域": "四川省凉山彝族自治州会理市至攀枝花市米易县一带",
        "需求面积": "1000亩以上",
        "产业类型": "高山冷凉反季节蔬菜规模化种植需求",
    }}
    fb = do.build_demand_fallback_copy(prof, "douyin_1")
    assert len(fb["title"]) <= 30
    assert fb["title"].endswith("地")


def test_demand_cover_fields_from_profile_only():
    brief = {"region": "川西江油至大邑一带（海拔1200~3000米）", "area": "200亩以上（意向300~500亩）",
             "usage": "高山冷凉反季节蔬菜种植", "method": "求租", "altitude": "海拔1200~3000米",
             "water": "", "road": "", "facilities": ""}
    d = do.build_demand_cover_fields(brief, "douyin_1")
    assert d["method"] == "求租" and d["area"] == "200亩以上"
    assert d["usage"] == "高山蔬菜地"
    assert d["region"] == "川西江油—大邑一带"
    assert d["condition"] == "要求：海拔1200~3000米"
    assert "评论区" in d["cta"]
    w = do.build_demand_cover_fields(brief, "wechat_1")
    assert "私信" in w["cta"] and "评论区" not in w["cta"]


def test_demand_cover_fields_no_private_info():
    d = do.build_demand_cover_fields(do._demand_brief_public(PROFILE), "douyin_1")
    blob = "".join(d.values())
    assert "13812345678" not in blob and "黄" not in blob
    assert d["area"] == "50-100亩"
    assert d["condition"].startswith("要求：海拔1200米以上")
    assert len(d["region"]) <= 14


# ---- 找地需求首评与片尾（2026-11-11）----
_FIELDS = {"method": "求租", "area": "200亩以上", "usage": "高山蔬菜地",
           "region": "川西江油—大邑一带", "condition": "要求：海拔1200~3000米"}


def test_demand_comment_per_platform():
    import api_first_comment as fc
    assert fc._is_demand_target("YLHXQ2026111101", "") and not fc._is_demand_target("YLH2026010101", "")
    dy = fc.build_demand_comment("YLHXQ_TEST", "douyin_1", fields=_FIELDS)
    wx = fc.build_demand_comment("YLHXQ_TEST", "wechat_1", fields=_FIELDS)
    for c in (dy, wx):
        fcmt = c["first_comment"]
        assert c["lead_keyword"] == "【有地】" and "【有地】" in fcmt
        assert len(fcmt) <= 250
        assert "求租200亩以上高山蔬菜地" in fcmt and "川西江油—大邑一带" in fcmt
        assert "实勘" not in fcmt + c["private_message_lead"] and "账本" not in fcmt
        assert "这块地" not in fcmt
    assert "评论区回复【有地】" in dy["first_comment"]
    assert "私信" in wx["first_comment"] and "转给" in wx["first_comment"]


def test_demand_comment_no_private_info():
    import api_first_comment as fc
    d = do.build_demand_cover_fields(do._demand_brief_public(PROFILE), "douyin_1")
    c = fc.build_demand_comment("YLHXQ_TEST_0001", "douyin_1", fields=d)
    blob = c["first_comment"] + c["private_message_lead"]
    assert "13812345678" not in blob and "黄" not in blob


def test_demand_ending_texts():
    import ending_cache as ec
    for plat, must in (("douyin", "评论区回复【有地】"), ("wechat", "私信")):
        cfg = ec.build_demand_ending_config({"demand_cover": _FIELDS, "platform": plat,
                                            "ending_experience_hook_text_douyin": "旧钩子"})
        props = json.loads(ec._build_experience_ending_props_json(cfg, 36, 1.2, False))
        blob = "".join(str(props[k]) for k in ("title", "subtitle", "guide", "tagText", "hookText"))
        assert must in props["hookText"], props["hookText"]
        assert "账本" not in blob and "避坑" not in blob and "旧钩子" not in blob
        assert "求租200亩以上高山蔬菜地" in props["subtitle"]
