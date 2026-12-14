"""路径A 镜头3毛玻璃数据卡安全区防越界 & 井号房号防误删隔离单测（h-42a26893）。"""
import json
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT.parent)]

import real_shot_promo_engine as engine  # noqa: E402


def _long_profile():
    return {
        "ylh_id": "YLHTD2026091801",
        "title": "梨花溪香秋慵也谷文旅产业用地",
        "category_label": "土地信息",
        "address": "四川省成都市新津区梨花溪",
        "area": "32.56亩（一期占地400亩，含11.9亩核心精品地块）",
        "price": "120-150万/亩 (11.9亩总价1494万 / 整盘面议)",
        "customer_name": "业主",
        "resource_fields": {
            "水源保障": "园区全部接入市政自来水；另配独立水井与湖泊水系",
            "通行条件": "园区内部沥青环线车行道全通",
        },
    }


def test_build_dynamic_hud_card_compacts_long_area_and_price():
    title, rows = engine.build_dynamic_hud_card(_long_profile(), "batch_01", "YLHTD2026091801", 0)
    assert "32.56亩" in title
    assert "一期占地400亩" not in title
    assert len(title) <= 24
    rows_text = " ".join(v for _, v, _ in rows)
    assert "120-150万/亩" in rows_text
    assert "11.9亩总价1494万" not in rows_text


def test_render_shot3_hud_card_43char_title_stays_inside_card(tmp_path):
    long_title = "成都·新津32.56亩（一期占地400亩，含11.9亩核心精品地块） · 现场实勘核心底牌"
    assert len(engine.clean_display_text(long_title)) == 43
    spec = {
        "theme_rgb": (16, 185, 129),
        "accent_rgb": (254, 240, 138),
        "card_title": long_title,
        "card_rows": [
            ("所在区域", "成都市·新津区（私信领定位）", False),
            ("资源规模", "32.56亩（一期占地400亩，含11.9亩核心精品地块） · 土地信息", True),
            ("流转租金", "120-150万/亩 (11.9亩总价1494万 / 整盘面议) · 付款方式面议", True),
            ("水电路网", "园区全部接入市政自来水；另配独立水井与湖泊水系", True),
        ],
    }
    out_png = tmp_path / "shot3_long.png"
    bbox = engine.render_shot3_hud_card_overlay(spec, out_png)
    assert bbox["x0"] >= 184
    assert bbox["x1"] <= 898
    assert bbox["y0"] >= 750
    assert bbox["y1"] <= 1201


def test_render_shot3_hud_card_extreme_unbreakable_text_stays_inside_card(tmp_path):
    spec = {
        "theme_rgb": (59, 130, 246),
        "accent_rgb": (191, 219, 254),
        "card_title": "超长无标点连续字符测试" * 6,
        "card_rows": [
            ("所在区域", "超长连续地区名称测试字段" * 5, False),
            ("资源规模", "32.56亩", True),
            ("流转租金", "120-150万/亩", True),
            ("水电路网", "园区全部接入市政自来水", True),
        ],
    }
    out_png = tmp_path / "shot3_extreme.png"
    bbox = engine.render_shot3_hud_card_overlay(spec, out_png)
    assert bbox["x0"] >= 184
    assert bbox["x1"] <= 898
    assert bbox["y0"] >= 750
    assert bbox["y1"] <= 1201


def test_strip_inline_hashtags_keeps_building_numbers():
    sample1 = "总计32.56亩红本集体建设用地，地上有2#现房约3600平，也可单看6#、7#纯建地！ #土地流转 #新津找地 #芋灵辉农业"
    res1 = engine._strip_inline_hashtags(sample1)
    assert "2#现房约3600平" in res1
    assert "6#、7#纯建地！" in res1
    assert "#土地流转" not in res1
    assert "#芋灵辉农业" not in res1

    sample2 = "也可以针对2#现房单独合作，它包含6#7#两块净地。 #文旅产业用地 #乡村研学"
    res2 = engine._strip_inline_hashtags(sample2)
    assert "针对2#现房单独合作，它包含6#7#两块净地。" in res2
    assert "#文旅产业用地" not in res2


def test_generate_ai_dynamic_specs_preserves_building_numbers_in_copy():
    fake_specs = []
    for i in range(4):
        fake_specs.append({
            "index": i + 1,
            "angle": "现房解析",
            "title": f"新津梨花溪第{i + 1}条测试标题：2#现房与6#净地全实勘",
            "copywriting": f"总计32.56亩集体建设用地，地上有2#现房约3600平，还有6#7#纯建地！第{i + 1}条实勘说明。 #土地流转 #新津找地 #芋灵辉农业",
            "topic": "#土地流转 #新津找地 #文旅用地 #乡村研学 #芋灵辉农业",
            "first_comment": f"编号 YLHTD2026091801，第{i + 1}条置顶",
            "wx_title": f"新津2#现房与6#纯建地实勘{i + 1}",
            "wx_copywriting": f"这里包含2#现房和6#纯建地，水电气全通，欢迎私信预约看地！ #新津产业用地 #文旅康养 #芋灵辉农业",
            "wx_topic": "#新津土地 #文旅用地 #芋灵辉农业",
            "wx_first_comment": "私信预约看地",
            "top_pill": "成都新津 | 业主实拍",
            "hook_line1": f"三十二亩带现房，第{i + 1}个细节曝光！",
            "hook_line2": "市政自来水与天然气全通",
            "shot2_badges": ["32.56亩建设用地", "2#现房3600平", "6#7#纯建地"],
            "card_title": "成都新津32.56亩 · 核心底牌",
            "cta_badge_line1": "评论区扣新津发定位",
            "cta_badge_line2": "直联业主随时看地",
            "clauses": [
                f"新津梨花溪这块地第{i + 1}条细节来了，",
                "总计三十二点五六亩红本建设用地，",
                "地上带有二号现房约三千六百平，",
                "另外还有六号七号纯建地净地，",
                "园区已经全部接入市政自来水，",
                "天然气管道也直接预留到地块边，",
                "想看现场的老板现在就能约看，",
                "评论区留地区我把定位发给你！",
            ],
        })

    fake_profile = _long_profile()
    with patch("api_resource_management.find_profile_by_ylh_id", return_value=fake_profile), \
         patch("api_agri.call_llm", return_value=json.dumps({"specs": fake_specs}, ensure_ascii=False)), \
         patch.object(engine, "_ai_fact_issues", return_value=[]):
        out = engine.generate_ai_dynamic_specs("YLHTD2026091801", theme="batch_01")

    assert len(out) == 4
    for sp in out:
        assert "2#现房约3600平" in sp["copywriting"]
        assert "6#7#纯建地！" in sp["copywriting"]
        assert "#土地流转" not in sp["copywriting"]
        assert "2#现房和6#纯建地" in sp["wx_copywriting"]
        assert "#新津产业用地" not in sp["wx_copywriting"]
