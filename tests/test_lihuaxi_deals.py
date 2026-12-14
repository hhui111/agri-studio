"""梨花溪 YLHTD2026091801 四条成交片：口播、事实门禁、锁定画面。

不写生成台账，不合成，不发布。
运行：/opt/miniconda3/bin/python -m pytest tests/test_lihuaxi_deals.py -q
"""
import os
import sys
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

import land_facts
import lihuaxi_deals
import lihuaxi_scene_packs
import real_shot_dedup
import real_shot_promo_engine as engine
import resource_batches

YLH = lihuaxi_deals.YLH
FORBIDDEN = (
    "赠送配套农地", "赠送", "无抵押", "随时过户", "拎包入住", "大车直达",
    "青白江", "包地创业", "水电路全通", "档案", "带货把式",
)
MUST = ("350", "2600", "1494", "3.5", "毛坯", "抵押", "续租")
VOICES = (
    "sichuan_real_platform",
    "sichuan_real_master",
    "sichuan_real_policy",
    "sichuan_real_platform",
)


def _blob(spec):
    return " ".join(str(spec.get(k) or "") for k in (
        "title", "copywriting", "first_comment", "hook_line1", "hook_line2",
        "topic", "wx_title", "wx_copywriting", "clauses", "top_pill", "shot2_badges",
    ))


def test_scripts_keep_prices_and_drop_forbidden_claims():
    specs = engine.get_promo_specs(YLH, "harvest", ai=False)
    assert len(specs) == 4
    assert [s["voice"] for s in specs] == list(VOICES)
    assert [s["theme"] for s in specs] == ["lihua_deals"] * 4
    assert all(s.get("locked_copy") for s in specs)
    joined = "\n".join(_blob(s) for s in specs)
    for word in FORBIDDEN:
        assert word not in joined, word
    for word in MUST:
        assert word in joined, word
    assert not land_facts.check_specs(specs, YLH)
    assert not engine._ai_fact_issues(specs, YLH)
    hooks = [s["hook_line1"][:4] for s in specs]
    assert len(set(hooks)) == 4
    for spec in specs:
        assert spec["hook_line2"] not in spec["hook_line1"]
        assert len(spec["wx_title"]) <= 22
        assert len(spec["clauses"]) == 8
        assert len(real_shot_dedup.parse_tags(spec["topic"])) == 5


def test_four_farmland_theme_names_do_not_call_the_model(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("四条成交不应调用模型")

    monkeypatch.setattr(engine, "generate_theme_ai_specs", boom)
    for theme in ("lihua_deals", "harvest", "bargain", "risk_control", "greenhouse"):
        specs = engine.get_promo_specs(YLH, theme, ai=True)
        assert specs[0]["theme"] == "lihua_deals"
        assert "三百五十万" in specs[0]["clauses"][0]


def test_sixteen_stays_separate_and_a_non_deal_batch_still_calls_the_model(monkeypatch):
    called = []

    def fake(ylh, theme, **_k):
        called.append(theme)
        return engine.build_resource_tailored_specs(ylh, "harvest")

    monkeypatch.setattr(engine, "generate_theme_ai_specs", fake)
    matrix = engine.get_promo_specs(YLH, "all_16", ai=False)
    assert len(matrix) == 16
    assert all(not s.get("locked_copy") for s in matrix)
    assert called == []
    monkeypatch.setattr(lihuaxi_deals, "is_deal_batch", lambda *_a, **_k: False)
    monkeypatch.setattr(lihuaxi_scene_packs, "is_scene_batch", lambda *_a, **_k: False)
    monkeypatch.setattr(
        resource_batches, "batch_angle",
        lambda *_a, **_k: {"name": "未核对", "brief": "测试用", "cuts": [], "elements": []},
    )
    batch = engine.get_promo_specs(YLH, "batch_09", ai=True)
    assert called == ["batch_09"]
    assert batch[0].get("theme") != "lihua_deals"


def test_selecting_a_deal_batch_uses_that_deals_script_and_four_shots(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("选中核对过的批次不应调用模型")

    monkeypatch.setattr(engine, "generate_theme_ai_specs", boom)
    manifest = resource_batches.load_manifest(YLH)
    batches = manifest["batches"]
    assert [b["id"] for b in batches[:4]] == ["batch_01", "batch_02", "batch_03", "batch_04"]
    assert all(b.get("curated") and b.get("deal_index") is not None for b in batches[:4])

    # 默认暂缓保护：batch_01 (deal_index == 0) 必须被拦截，不允许触发预览与压片
    assert lihuaxi_deals.ALLOW_WHOLE_PARK_RENT is False
    assert lihuaxi_deals.is_deal_paused("batch_01") is True
    assert lihuaxi_deals.is_deal_paused(0) is True
    for paused_check in (
        lambda: lihuaxi_deals.pack_batch("batch_01"),
        lambda: engine.get_promo_specs(YLH, "batch_01", ai=True),
    ):
        try:
            paused_check()
        except RuntimeError as exc:
            assert "暂缓" in str(exc)
        else:
            raise AssertionError("batch_01 默认处于暂缓保护时必须拦截报错")

    # batch_02 / batch_03 / batch_04 必须保持正常可用
    # 2026-12-07 辉哥拍板：视频里不报价格，首句改为讲条件（十栋毛坯对湖 / 六号加七号净地）
    opened_active = [
        ("batch_02", "十栋毛坯", "DJI_0263__0.0s"),
        ("batch_03", "六号加七号", "IMG_4569__0.0s"),
        ("batch_04", "玻璃咖啡厅", "IMG_4545__4.5s"),
    ]
    for batch_id, words, first_needle in opened_active:
        assert lihuaxi_deals.is_deal_paused(batch_id) is False
        specs = engine.get_promo_specs(YLH, batch_id, ai=True)
        assert len(specs) == 1
        spec = specs[0]
        assert spec["locked_copy"] is True
        assert spec["theme"] == "lihua_deals"
        assert words in spec["clauses"][0]
        assert len(spec["_pinned_media"]) == 4
        names = [os.path.basename(p) for p in spec["_pinned_media"]]
        assert first_needle in names[0]
        allowed = resource_batches.batch_media_paths(YLH, batch_id)
        assert all(p in allowed for p in spec["_pinned_media"])

    # 放开开关后 batch_01 可按需恢复（验证可回滚）
    monkeypatch.setattr(lihuaxi_deals, "ALLOW_WHOLE_PARK_RENT", True)
    assert lihuaxi_deals.is_deal_paused("batch_01") is False
    resumed = engine.get_promo_specs(YLH, "batch_01", ai=True)
    assert len(resumed) == 1
    assert "三百五十万" in resumed[0]["clauses"][0]
    assert "IMG_4572__0.0s" in os.path.basename(resumed[0]["_pinned_media"][0])


def test_pinned_shots_stay_inside_each_deal_batch_and_do_not_overlap():
    specs = engine.get_promo_specs(YLH, "lihua_deals", ai=False)
    used = []
    for spec, shots in zip(specs, lihuaxi_deals._SHOTS):
        pinned = spec["_pinned_media"]
        assert len(pinned) == 4
        for path, options in zip(pinned, shots):
            name = os.path.basename(path)
            assert real_shot_dedup.SLICE_RE.match(name)
            matched = False
            for batch_id, needle in options:
                allowed = set(resource_batches.batch_media_paths(YLH, batch_id))
                if needle in name and path in allowed:
                    matched = True
                    break
            assert matched, path
            span = lihuaxi_deals._span(Path(path), engine.probe_duration)
            assert span
            assert not any(real_shot_dedup._overlaps(span, other) for other in used)
            used.append(span)
    conflicts = real_shot_dedup.check_specs(specs, {"records": [], "materials": []})
    assert not [c for c in conflicts if c["field"] != "topic"], conflicts


def test_shuffle_keeps_the_script_and_moves_the_shots():
    first = engine.get_promo_specs(YLH, "lihua_deals", ai=False, shuffle=False)
    second = engine.get_promo_specs(YLH, "lihua_deals", ai=False, shuffle=True)
    assert [s["clauses"] for s in first] == [s["clauses"] for s in second]
    assert [s["voice"] for s in first] == [s["voice"] for s in second]
    assert [s["_pinned_media"] for s in first] != [s["_pinned_media"] for s in second]


def test_theme_menu_offers_deals_before_the_sixteen():
    themes = engine.list_available_themes(YLH)
    assert [t["id"] for t in themes] == ["lihua_deals", "all_16", "ai_dynamic"]


def test_scene_batches_mix_photos_and_videos_without_the_model(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("混剪批次不应调用模型")

    monkeypatch.setattr(engine, "generate_theme_ai_specs", boom)
    manifest = resource_batches.load_manifest(YLH)
    scene = [b for b in manifest["batches"] if b.get("scene_pack")]
    assert len(scene) == 94
    assert [b["id"] for b in scene] == [f"batch_{n:02d}" for n in range(5, 99)]
    mixes = []
    names = []
    deal_names = {it["name"] for b in manifest["batches"][:4] for it in b["items"]}
    for batch in scene:
        pack = batch["scene_pack"]
        clips = photos = 0
        for item in batch["items"]:
            assert item["name"] not in deal_names
            names.append(item["name"])
            if item["kind"] == "slice":
                clips += 1
            else:
                photos += 1
        assert (pack["kind"], clips, photos) == (pack["kind"], pack["clips"], pack["photos"])
        assert clips + photos == 4 and clips >= 1 and photos >= 1 and clips <= 3
        mixes.append((pack["kind"], clips, photos))
    assert mixes.count(("air", 3, 1)) == 53
    assert mixes.count(("air", 1, 3)) == 12
    assert mixes.count(("ground", 2, 2)) == 20
    assert mixes.count(("ground", 1, 3)) == 9
    assert len(names) == len(set(names)) == 376
    specs = engine.get_promo_specs(YLH, "batch_05", ai=True)
    assert len(specs) == 1
    assert specs[0]["locked_copy"] is True
    assert specs[0]["theme"] == "lihua_scene"
    pinned = specs[0]["_pinned_media"]
    assert len(pinned) == 4
    suffixes = {os.path.splitext(p)[1].lower() for p in pinned}
    assert suffixes & {".mp4", ".mov"} and suffixes & {".jpg", ".jpeg", ".png", ".webp"}


def test_scene_pack_topic_pool_removes_whole_rent_and_keeps_capacity():
    assert "整租合作" not in lihuaxi_scene_packs._SUBJECTS
    assert "整租" in lihuaxi_scene_packs._BAD_TAG
    pool = lihuaxi_scene_packs._topic_pool()
    assert len(pool) >= 376
    assert not any("整租" in tag for tag in pool)

    manifest = resource_batches.load_manifest(YLH)
    scene = [b for b in manifest["batches"] if b.get("scene_pack")]
    assert len(scene) == 94
    for b in scene:
        idx = int(b["scene_pack"]["index"])
        spec = lihuaxi_scene_packs.build_spec(
            int(b["no"]), b["scene_pack"], lihuaxi_scene_packs._tags_for(idx, pool)
        )
        assert "整租" not in spec["topic"]
        assert "整租" not in spec["wx_topic"]
        assert len(real_shot_dedup.parse_tags(spec["topic"])) == 5


# ---------------------------------------------------------------- 视频禁讲红线（2026-12-07 辉哥拍板）
# 视频里只讲条件、面积、现状、通行、水电燃气；金额、抵押、债务、承债方式一律不进画面。
VIDEO_BANNED = ("万", "抵押", "解押", "债务", "税费", "净得", "报价")
VIDEO_FIELDS = ("clauses", "card_rows", "top_pill", "hook_line1", "hook_line2", "shot2_badges")


def _video_blob(spec):
    parts = []
    for key in VIDEO_FIELDS:
        val = spec.get(key)
        if isinstance(val, (list, tuple)):
            for item in val:
                parts.append(" ".join(str(x) for x in item) if isinstance(item, (list, tuple)) else str(item))
        else:
            parts.append(str(val or ""))
    return " ".join(parts)


def test_deal02_and_deal03_video_copy_has_no_price_or_debt_words():
    """2 号现房与 6/7 号净地的口播、数据卡、角标、钩子大字不得出现金额与债务表述。"""
    by_id = {s["id"]: s for s in lihuaxi_deals.build_specs()}
    for deal_id in ("promo_02", "promo_03"):
        blob = _video_blob(by_id[deal_id])
        hits = [w for w in VIDEO_BANNED if w in blob]
        assert hits == [], (deal_id, hits, blob)


def test_deal02_and_deal03_keep_condition_facts():
    """删金额不能顺手把面积、栋数、亩数、通行宽度、水电燃气等条件信息删掉。"""
    by_id = {s["id"]: s for s in lihuaxi_deals.build_specs()}
    d2 = _video_blob(by_id["promo_02"])
    for word in ("十栋", "三千六百平", "毛坯", "地下室", "燃气", "水电", "旅游大巴"):
        assert word in d2, (word, d2)
    d3 = _video_blob(by_id["promo_03"])
    for word in ("十一点九亩", "二点二亩", "九点七亩", "三米五", "大车进不去", "半山台地", "集体建设用地"):
        assert word in d3, (word, d3)


def test_deal01_still_paused_and_out_of_scope():
    """整园出租仍按周总指示暂缓，本次不动它的口播。"""
    assert lihuaxi_deals.ALLOW_WHOLE_PARK_RENT is False
    assert lihuaxi_deals.is_deal_paused("batch_01") is True
    deal01 = lihuaxi_deals.build_specs()[0]
    assert "整园" in deal01["card_title"]
