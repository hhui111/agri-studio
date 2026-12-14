"""SOP 门禁 Gate 3 市政供水与污水管网判定隔离单测（h-bdfc40ef）。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "scripts"
sys.path[:0] = [str(SCRIPTS_DIR), str(ROOT)]

import agri_sop_gate_checker as checker  # noqa: E402


def test_gate3_passes_municipal_tap_water_and_sewage_network():
    ctx = "园区总变压器630kVA 380V动力电；供水：园区全部接入市政自来水；排水：接入市政污水管网；沥青环线主干道水泥路通车；免租30天"
    res = checker.audit_gate_3_infrastructure({}, ctx)
    assert res["score"] == 100
    assert res["status"] == "PASS"
    assert any("已接入市政供水管网" in c and "市政供水" in c for c in res["checks"])
    assert any("市政污水管网" in c for c in res["checks"])
    assert not any("未明确常年灌溉水源" in w for w in res["warnings"])


def test_gate3_rejects_pure_dry_land_with_only_rainwater():
    ctx = "纯旱地坡地，无水井无河渠，未接入市政供水，仅靠雨水收集，无排水设施，220V照明电，无硬化路"
    res = checker.audit_gate_3_infrastructure({}, ctx)
    assert res["status"] == "WARNING"
    assert res["score"] < 80
    assert any("未明确常年灌溉水源" in w for w in res["warnings"])
    assert not any("已接入市政供水管网" in c for c in res["checks"])
    assert not any("灌溉水源完备" in c for c in res["checks"])


def test_gate3_does_not_misjudge_drainage_only_as_water_supply():
    ctx = "380V动力电，具备排水许可与污水管网，但无市政供水且无灌溉水源，水泥路通车，免租15天"
    res = checker.audit_gate_3_infrastructure({}, ctx)
    assert any("未明确常年灌溉水源" in w for w in res["warnings"])
    assert any("排水与排污接入明确" in c for c in res["checks"])
    assert res["score"] == 80


def test_gate3_keeps_traditional_agri_irrigation_and_drainage_working():
    data = {
        "soil_and_water": "一级极高肥力黑沙土，靠秀川河水源充足，自流与提灌排灌通畅，通三相动力电",
        "traffic_access": "水泥路通连机耕便道，大货车直达田头",
        "rent_free_period": "支持15~30天翻耕整地免租期",
    }
    res = checker.audit_gate_3_infrastructure(data, "")
    assert res["score"] == 100
    assert res["status"] == "PASS"
    assert any("灌溉水源完备" in c for c in res["checks"])
    assert any("排灌" in c for c in res["checks"])
