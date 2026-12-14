"""事实闸门回归测试。只读：不写台账、不发布、不连飞书。
运行：python3 tests/test_land_facts.py
"""
import json
import logging
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
logging.disable(logging.CRITICAL)

import api_first_comment as comment  # noqa: E402
import land_facts as facts  # noqa: E402
import real_shot_promo_engine as engine  # noqa: E402

SANGYUAN = "YLHTD2026110301"
DEMAND = "YLHXQ2026091701"
THEMES = ("harvest", "bargain", "risk_control", "greenhouse")
OLD_WRONG = "我们实地核验了这块地，成都周边25亩打谷净地，水电路全齐，租金900元，大货车直达。"


def test_old_wrong_comment_is_caught():
    assert len(facts.check_text(OLD_WRONG, SANGYUAN)) >= 3


def test_no_profile_never_falls_back_to_qingbaijiang():
    for bad in ("", "YLHTD9999"):
        for fn in (engine.build_16_specs_for_resource, engine.build_resource_tailored_specs):
            try:
                fn(bad)
            except ValueError:
                continue
            raise AssertionError(f"{fn.__name__}({bad!r}) 应当报错")
    try:
        engine.sanitize_ylh_id("")
    except ValueError:
        pass
    else:
        raise AssertionError("空编号不应变成默认地块")
    assert engine.list_resource_media("")["success"] is False


def test_resolve_id_from_video_path():
    path = f"/素材/{SANGYUAN}_桑园/04_混剪成片/a.mp4"
    assert facts.resolve_ylh_id("", path) == SANGYUAN
    assert facts.resolve_ylh_id("", "/素材/无编号/a.mp4") == ""


def test_generated_comments_clean_on_every_land():
    for row in facts._load_profiles():
        ylh = row["ylh_id"]
        for account, title in (("douyin_1", "实勘看地"), ("douyin_2", "算账"), ("douyin_3", "合同"), ("", "普通")):
            text = comment.generate_strong_correlation_comment(title, "", ylh_id=ylh, account_key=account)["first_comment"]
            assert not facts.check_text(text, ylh), (ylh, title, facts.check_text(text, ylh))
            assert len(text) <= 250


def test_specs_and_cards_clean_on_every_land():
    for row in facts._load_profiles():
        ylh = row["ylh_id"]
        if "XQ" in ylh:
            continue
        for theme in THEMES:
            specs = engine.get_promo_specs(ylh, theme, ai=False)
            assert not facts.check_specs(specs, ylh), (ylh, theme, facts.check_specs(specs, ylh)[:5])
            for i in range(4):
                title, rows = engine.build_dynamic_hud_card(row, theme, ylh, i)
                found = facts.check_text(title + json.dumps(rows, ensure_ascii=False), ylh)
                assert not found, (ylh, theme, i, found)


def test_demand_is_stopped_by_gate():
    assert facts.check_specs(engine.get_promo_specs(DEMAND, "harvest", ai=False), DEMAND)


def test_land_without_folder_does_not_borrow_media():
    media = engine.list_resource_media(DEMAND)
    assert not media.get("all_paths") and media["success"] is False, media
    try:
        engine.resolve_source_media_list(ylh_id=DEMAND)
    except ValueError:
        return
    raise AssertionError("没有素材的资源不应拿到其他地块素材")


def test_village_address_does_not_leak():
    for theme in THEMES:
        blob = json.dumps(engine.get_promo_specs("YLHTD2026091501", theme), ensure_ascii=False)
        assert "绣川河" not in blob and "双石桥" not in blob, theme


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("PASS", name)
            except AssertionError as exc:
                failed += 1
                print("FAIL", name, str(exc)[:300])
    sys.exit(1 if failed else 0)
