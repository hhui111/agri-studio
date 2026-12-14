#!/usr/bin/env python3
"""晨报只收已开启的钟；交接四项必填；封闭判断不改原结论。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import hermes_duty
import service_plane


@pytest.fixture()
def plane(tmp_path, monkeypatch):
    monkeypatch.setenv("AGRI_SERVICE_PLANE_DIR", str(tmp_path / "plane"))
    monkeypatch.delenv("JEV_API_KEY", raising=False)
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    monkeypatch.setenv("JEV_ENV_FILE", str(tmp_path / "missing.env"))
    return tmp_path


def test_morning_brief_skips_paused_jobs(tmp_path, monkeypatch):
    cron = tmp_path / "cron"
    (cron / "output").mkdir(parents=True)
    monkeypatch.setattr(hermes_duty, "CRON_DIR", cron)
    monkeypatch.setattr(hermes_duty, "HOME", tmp_path / "home")
    monkeypatch.setattr(hermes_duty, "_process_alive", lambda needle: False)
    monkeypatch.setattr(hermes_duty, "_plist_loaded", lambda label: False)
    hermes_duty._CACHE["payload"] = None
    hermes_duty._CACHE["ts"] = 0
    (cron / "jobs.json").write_text(json.dumps({"jobs": [
        {"id": "on-job", "name": "开着的钟", "enabled": True, "state": "running", "last_status": "ok", "schedule_display": "0 8 * * *"},
        {"id": "off-job", "name": "关着的钟", "enabled": False, "state": "paused", "last_status": "ok"},
    ]}, ensure_ascii=False), encoding="utf-8")
    brief = hermes_duty.morning_brief(force=True)
    assert brief["enabled"] == 1
    assert any("开着的钟" in line for line in brief["lines"])
    assert all("关着的钟" not in line for line in brief["lines"])
    assert brief["paused_omitted"] == 1


def test_handoff_requires_four_fields_and_known_owner(plane):
    missing = service_plane.save_handoff({"owner": "xiaoyu", "goal": "只写了目标"})
    assert missing["success"] is False
    rejected = service_plane.save_handoff({
        "owner": "semina",
        "goal": "公司单",
        "evidence": "8899",
        "done_when": "做完",
        "forbidden": "外发",
    })
    assert rejected["success"] is False
    saved = service_plane.save_handoff({
        "owner": "matrix-officer",
        "goal": "今天三条资源片进待发",
        "evidence": "8899 短视频矩阵",
        "done_when": "待发队列里看得到三条",
        "forbidden": "不点赞、不实发",
    })
    assert saved["success"] is True
    assert saved["handoff"]["owner_label"] == "矩阵官"
    assert saved["handoff"]["status"] == "待办"


def test_judgment_bands_do_not_rewrite_regex(plane):
    assert service_plane.effect_for(service_plane.band_for(0.2, "block")) == "keep"
    assert service_plane.effect_for(service_plane.band_for(0.5, "hold")) == "review"
    assert service_plane.effect_for(service_plane.band_for(0.95, "unclear")) == "review"
    assert service_plane.effect_for(service_plane.band_for(0.9, "pass")) == "suggest"

    case_id = service_plane.note_case("script", "这块地在青白江，可以看现场。", "pass", subject="青白江")
    again = service_plane.note_case("script", "这块地在青白江，可以看现场。", "pass", subject="青白江")
    assert case_id == again

    def transport(payload):
        return {"answers": {"verdict": {
            "type": "choice",
            "choice": "unclear",
            "confidence": 0.91,
            "probabilities": {"pass": 0.2, "block": 0.1, "unclear": 0.7},
        }}}

    result = service_plane.run_pending(limit=3, transport=transport)
    assert result["ran"] == 1
    view = service_plane.judgment_view()
    assert view["writeback"] is False
    assert view["review"][0]["regex_label"] == "pass"
    assert view["review"][0]["judgment"]["effect"] == "review"


def test_script_check_keeps_regex_and_queues_shadow(plane):
    import compliance_guard
    checked = compliance_guard.check_and_sanitize_script("青白江地块", "现场可以看，面积以实测为准。", auto_fix=True)
    assert checked["passed"] is True
    rows = json.loads((plane / "plane" / "judgments.json").read_text(encoding="utf-8"))
    assert rows[0]["kind"] == "script"
    assert rows[0]["regex_label"] == "pass"
    assert "closed_judgment" not in checked
