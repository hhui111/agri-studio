"""路径A「四个主题按角度 AI 生成」。模型全部打桩，台账用临时目录，不碰线上数据。"""
import json
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import api_agri
import real_shot_dedup as dedup
import real_shot_promo_engine as engine

YLH = "YLHSS2026070301"
THEMES = ["harvest", "bargain", "risk_control", "greenhouse"]


def _words(rng, n):
    return "".join(chr(rng.randint(0x4e00, 0x9000)) for _ in range(n))


def _payload(seed):
    """每次调用文字都不同，模拟模型正常写出新内容。"""
    rng = random.Random(seed)
    return json.dumps({"specs": [{
        "title": _words(rng, 24),
        "copywriting": _words(rng, 110) + " #成都土地流转",
        "topic": "#农业创业 #农村租地 #找地种植 #芋灵辉农业 #土地流转",
        "first_comment": _words(rng, 20),
        "hook_line1": _words(rng, 12),
        "hook_line2": _words(rng, 12),
        "clauses": [_words(rng, 12) for _ in range(8)],
    } for _ in range(4)]}, ensure_ascii=False)


@pytest.fixture
def llm(monkeypatch, tmp_path):
    monkeypatch.setattr(dedup, "LEDGER_FILE", tmp_path / "ledger.json")
    monkeypatch.setattr(dedup, "DATA_DIR", tmp_path)
    engine._AI_THEME_CACHE.clear()
    prompts = []

    def fake(prompt, **kwargs):
        prompts.append({"prompt": prompt, "cache": kwargs.get("cache")})
        return _payload(len(prompts))

    monkeypatch.setattr(api_agri, "call_llm", fake)
    return prompts


def test_only_resources_without_templates_use_ai():
    assert engine._theme_uses_ai(YLH)
    assert not engine._theme_uses_ai(engine.DEFAULT_YLH_ID)
    assert not engine._theme_uses_ai(engine.SILKWORM_TEMPLATE_YLH)


def test_each_theme_gets_its_own_angle_and_text(llm):
    results = {t: engine.get_promo_specs(YLH, t) for t in THEMES}
    for theme, prompt in zip(THEMES, llm):
        assert engine.THEME_ANGLES[theme]["name"] in prompt["prompt"]
        assert prompt["cache"] is False
    for theme, specs in results.items():
        assert {s["theme"] for s in specs} == {theme}
    texts = [s["copywriting"] for t in THEMES for s in results[t]]
    assert len(set(texts)) == 16


def test_preview_reuses_result_and_shuffle_rewrites(llm):
    first = engine.get_promo_specs(YLH, "bargain")
    assert engine.get_promo_specs(YLH, "bargain")[0]["title"] == first[0]["title"]
    assert len(llm) == 1
    assert engine.get_promo_specs(YLH, "bargain", shuffle=True)[0]["title"] != first[0]["title"]
    assert len(llm) == 2


def test_cache_dropped_once_text_is_used(llm, monkeypatch):
    first = engine.get_promo_specs(YLH, "harvest")
    used = [{"title": first[0]["title"], "copy": "", "text": first[0]["title"], "tags": []}]
    real_check = dedup.check_specs
    monkeypatch.setattr(dedup, "check_specs", lambda specs, history, *a, **k: (
        [{"field": "title", "message": "用过"}] if specs and specs[0]["title"] == used[0]["title"]
        else real_check(specs, history, *a, **k)
    ))
    assert engine.get_promo_specs(YLH, "harvest")[0]["title"] != first[0]["title"]


def test_conflicted_result_not_regenerated_on_page_reload(llm, monkeypatch):
    monkeypatch.setattr(dedup, "check_specs", lambda *a, **k: [{"field": "title", "message": "重复"}])
    engine.get_promo_specs(YLH, "greenhouse")
    assert len(llm) == 3
    engine.get_promo_specs(YLH, "greenhouse")
    assert len(llm) == 3
    engine.get_promo_specs(YLH, "greenhouse", shuffle=True)
    assert len(llm) == 6


@pytest.mark.parametrize("address,expected", [
    ("四川省绵阳市江油市武马路（窦圌山4A级景区旁）", ["江油", "绵阳", "四川"]),
    ("四川省成都市新津区永商镇九莲村（4A级梨花溪文化旅游区核心区）", ["新津", "成都", "四川"]),
    ("四川省成都市青白江区城厢镇秀川河社区8组", ["青白江", "成都", "四川"]),
])
def test_topic_places_only_from_admin_prefix(monkeypatch, address, expected):
    import api_resource_management
    monkeypatch.setattr(api_resource_management, "find_profile_by_ylh_id", lambda _y: {"address": address})
    assert engine._dedup_topic_context("YLHTD2026000001")[0] == expected


def test_ai_copy_has_no_inline_hashtags(llm):
    specs = engine.get_promo_specs(YLH, "greenhouse")
    assert all("#" not in s["copywriting"] for s in specs)
    assert all(s["topic"] for s in specs)


def test_internal_words_rejected_before_viewers_see_them():
    spec = {"title": "水源档案未写", "copywriting": "", "hook_line1": "", "hook_line2": "", "clauses": []}
    assert any("内部用语" in issue for issue in engine._ai_fact_issues([spec], YLH))


@pytest.mark.parametrize("theme,pill,card", [
    ("risk_control", "现场实勘核验", "现场实勘硬核交底"),
    ("bargain", "包地投入算账", "启动资金省钱账本"),
    ("greenhouse", "设施农业专选", "合作流转条件"),
])
def test_badge_and_card_follow_theme_on_all_four(llm, theme, pill, card):
    for spec in engine.get_promo_specs(YLH, theme):
        assert pill in spec["top_pill"]
        assert card in spec["card_title"]


def test_llm_failure_fails_closed_without_template(llm, monkeypatch):
    def boom(prompt, **kwargs):
        llm.append({"prompt": prompt})
        raise RuntimeError("模型挂了")
    monkeypatch.setattr(api_agri, "call_llm", boom)
    with pytest.raises(engine.AiSpecsError):
        engine.get_promo_specs(YLH, "risk_control")
    assert len(llm) == 3


def test_incomplete_output_is_rejected_not_padded(llm, monkeypatch):
    bad = json.loads(_payload(1))
    bad["specs"][2]["clauses"] = bad["specs"][2]["clauses"][:5]
    monkeypatch.setattr(api_agri, "call_llm", lambda prompt, **k: json.dumps(bad, ensure_ascii=False))
    with pytest.raises(engine.AiSpecsError, match="不足 8 句"):
        engine.get_promo_specs(YLH, "harvest")


def test_invented_numbers_are_sent_back(llm, monkeypatch):
    calls = []

    def fake(prompt, **kwargs):
        calls.append(prompt)
        data = json.loads(_payload(len(calls)))
        if len(calls) == 1:
            data["specs"][0]["title"] = "只要九十九万元就能接手"
        return json.dumps(data, ensure_ascii=False)

    monkeypatch.setattr(api_agri, "call_llm", fake)
    specs = engine.generate_ai_dynamic_specs(YLH, theme="bargain")
    assert len(calls) == 2 and "九十九万" in calls[1]
    assert "九十九万" not in specs[0]["title"]


def test_unsupported_numbers():
    known = "租金800元/亩/年，面积二百四十六亩，转让费5万元"
    assert engine._unsupported_numbers("租金800元，二百四十六亩，5万元", known) == []
    assert engine._unsupported_numbers("每亩一年，246亩", known) == []
    assert engine._unsupported_numbers("八百一亩，五万元", known) == []
    assert engine._unsupported_numbers("千万别急，几十亩", known) == []
    assert engine._unsupported_numbers("二十七点一六亩", "27.16亩") == []
    assert engine._unsupported_numbers("三十二亩", "32.6亩") == ["三十二亩"]
    assert engine._unsupported_numbers("年赚30万元，租金900元", known) == ["30万元", "900元"]
    pay = "首期付转让费5万+押金1.5万"
    assert engine._unsupported_numbers("首期一共6.5万", pay) == []
    assert engine._unsupported_numbers("首期一共7万", pay) == ["7万"]


def test_cards_sent_at_compose_do_not_call_llm(llm):
    cards = engine.get_promo_specs(YLH, "harvest")
    cards[0]["title"] = "改过的标题"
    count = len(llm)
    merged = engine.get_promo_specs(YLH, "harvest", custom_specs=cards)
    assert len(llm) == count
    assert merged[0]["title"] == "改过的标题"


def test_internal_scan_never_calls_llm(llm):
    assert engine.get_promo_specs(YLH, "harvest", ai=False)
    assert llm == []


def test_templates_stay_on_handwritten_resources(llm):
    assert engine.get_promo_specs(engine.DEFAULT_YLH_ID, "harvest")
    assert llm == []


def test_start_job_generates_outside_task_lock_and_fails_closed(llm, monkeypatch):
    held = []

    def boom(prompt, **kwargs):
        got = engine._ACTIVE_PROMO_LOCK.acquire(blocking=False)
        held.append(got)
        if got:
            engine._ACTIVE_PROMO_LOCK.release()
        raise RuntimeError("模型挂了")

    monkeypatch.setattr(api_agri, "call_llm", boom)
    monkeypatch.setattr(engine, "_promo_worker_alive", lambda: False)
    out = engine.start_real_shot_promo_job({"ylh_id": YLH, "theme": "greenhouse"})
    assert out["success"] is False and "AI 文案生成失败" in out["error"]
    assert held == [True, True, True]


def test_overlay_text_drops_emoji_that_render_as_tofu():
    import real_shot_promo_engine as engine
    assert engine.clean_display_text("🛡️ 现场实勘核验 | 成都 · 新津") == "现场实勘核验 | 成都·新津"
    assert engine.clean_display_text("💰 包地投入算账") == "包地投入算账"
    assert engine.clean_display_text("新津27.16亩 · 交底") == "新津27.16亩·交底"


# ---------------------------------------------------------------- 口播偏短时补到 25 秒

def test_short_voice_gets_longer_pauses_first():
    pause, ratio = engine.plan_voice_stretch(23.0, 8)  # 23 + 7×0.08 + 0.45 = 24.01
    assert ratio == 1.0 and 0.08 < pause <= 0.35
    assert 23.0 + 7 * pause + 0.45 >= engine.MIN_PROMO_DURATION


def test_very_short_voice_slows_down_but_not_too_much():
    pause, ratio = engine.plan_voice_stretch(19.0, 8)
    assert pause == 0.35 and 0.85 <= ratio < 1.0
    assert (19.0 + 7 * pause) / ratio + 0.45 >= engine.MIN_PROMO_DURATION - 0.01
    assert engine.plan_voice_stretch(8.0, 8)[1] == 0.85  # 再短也只放慢 15%


def test_normal_voice_untouched():
    assert engine.plan_voice_stretch(26.0, 8) == (0.08, 1.0)
