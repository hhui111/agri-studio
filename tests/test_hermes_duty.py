#!/usr/bin/env python3
"""Hermes 值班表：产出契约、假成功、Loop 全景不再写死百分比。"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import hermes_duty

TZ = timezone(timedelta(hours=8))


@pytest.fixture()
def isolated_cron(tmp_path, monkeypatch):
    cron = tmp_path / "cron"
    output = cron / "output"
    output.mkdir(parents=True)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(hermes_duty, "CRON_DIR", cron)
    monkeypatch.setattr(hermes_duty, "HOME", home)
    monkeypatch.setenv("AGRI_CREATOR_DIR", str(tmp_path / "creator"))
    monkeypatch.setattr(hermes_duty, "_process_alive", lambda needle: False)
    monkeypatch.setattr(hermes_duty, "_plist_loaded", lambda label: label == "com.csmvp.agri.studio")
    hermes_duty._CACHE["payload"] = None
    hermes_duty._CACHE["ts"] = 0
    return {"cron": cron, "output": output, "home": home, "creator": tmp_path / "creator"}


def _write_jobs(cron_dir: Path, jobs):
    (cron_dir / "jobs.json").write_text(json.dumps({"jobs": jobs}, ensure_ascii=False), encoding="utf-8")


def _write_output(output_dir: Path, job_id: str, name: str, body: str, when: datetime):
    folder = output_dir / job_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{when.strftime('%Y-%m-%d_%H-%M-%S')}.md"
    path.write_text(body, encoding="utf-8")
    ts = when.timestamp()
    os_utime = __import__("os").utime
    os_utime(path, (ts, ts))
    return path


def _agent_output(job_id: str, when: datetime, response: str) -> str:
    return (
        f"# Cron Job: demo\n\n**Job ID:** {job_id}\n**Run Time:** {when.isoformat()}\n\n"
        "## Prompt\n\n[IMPORTANT: You are running as a scheduled cron job. DELIVERY: x]\n\n任务本体\n\n"
        f"## Response\n\n{response}\n"
    )


def test_prompt_dump_is_false_success(isolated_cron):
    run_at = datetime.now(TZ) - timedelta(minutes=20)
    job_id = "f9a2da7f6fe"
    _write_jobs(isolated_cron["cron"], [{
        "id": job_id,
        "name": "AI行业前沿技术",
        "enabled": True,
        "state": "running",
        "last_status": "ok",
        "last_run_at": run_at.isoformat(),
        "schedule_display": "30 6 * * *",
    }])
    dump = (
        f"# Cron Job\n**Job ID:** {job_id}\n\n## Prompt\n\n"
        "[IMPORTANT: You are running as a scheduled cron job. DELIVERY: x]\n\n只有提示词没有回答\n"
    )
    _write_output(isolated_cron["output"], job_id, "AI", dump, run_at)
    board = hermes_duty.duty_board(force=True)
    row = next(item for item in board["jobs"] if item["id"] == job_id)
    assert row["verdict"] == "false_success"
    assert any("Prompt dump" in r for r in row["reasons"])


def test_agent_prose_without_artifact_is_narrative(isolated_cron):
    run_at = datetime.now(TZ) - timedelta(hours=2)
    job_id = "956384a78a3"
    _write_jobs(isolated_cron["cron"], [{
        "id": job_id,
        "name": "短视频爆款拆解与创作建议",
        "enabled": True,
        "state": "running",
        "last_status": "ok",
        "last_run_at": run_at.isoformat(),
        "schedule_display": "0 5 * * *",
    }])
    response = "签发：九万\n" + ("爆款拆解正文，含脚本结构与钩子。" * 20)
    _write_output(isolated_cron["output"], job_id, "viral", _agent_output(job_id, run_at, response), run_at)
    board = hermes_duty.duty_board(force=True)
    row = next(item for item in board["jobs"] if item["id"] == job_id)
    assert row["verdict"] == "narrative"
    assert row["verdict_label"] == "只有叙述"
    assert row["last_status"] == "ok"
    assert any("没有产物文件" in r for r in row["reasons"])
    assert board["summary"]["narrative"] == 1
    assert board["summary"]["ok"] == 0


def test_script_output_and_artifact_after_run_is_ok(isolated_cron):
    run_at = datetime.now(TZ) - timedelta(minutes=10)
    job_id = "12cf145d0470"
    _write_jobs(isolated_cron["cron"], [{
        "id": job_id,
        "name": "短视频运营助手·发布复盘调度",
        "enabled": True,
        "state": "running",
        "last_status": "ok",
        "last_run_at": run_at.isoformat(),
        "script": "creator_review_2h_24h_72h.sh",
        "schedule_display": "every 60m",
    }])
    body = (
        "# Cron Job: 发布复盘\n**Mode:** no_agent (script)\n\n---\n\n"
        "[creator_review] processed=0 total=47\n"
    )
    _write_output(isolated_cron["output"], job_id, "review", body, run_at)
    sched = isolated_cron["creator"] / "output" / "assistant" / "review_schedule.jsonl"
    sched.parent.mkdir(parents=True)
    sched.write_text("{}\n", encoding="utf-8")
    __import__("os").utime(sched, (run_at.timestamp(), run_at.timestamp()))
    board = hermes_duty.duty_board(force=True)
    row = next(item for item in board["jobs"] if item["id"] == job_id)
    assert row["verdict"] == "ok"
    assert board["summary"]["false_success"] == 0


def test_script_without_artifact_still_counts_the_output_file(isolated_cron):
    run_at = datetime.now(TZ) - timedelta(minutes=10)
    job_id = "18f7036c0a14"
    _write_jobs(isolated_cron["cron"], [{
        "id": job_id,
        "name": "断更自愈",
        "enabled": True,
        "state": "running",
        "last_status": "ok",
        "last_run_at": run_at.isoformat(),
        "script": "gap_heal.sh",
    }])
    _write_output(
        isolated_cron["output"], job_id, "gap",
        "断更检查完成\n" + ("status=ok\n" * 12),
        run_at,
    )
    board = hermes_duty.duty_board(force=True)
    row = next(item for item in board["jobs"] if item["id"] == job_id)
    assert row["verdict"] == "ok"


def test_paused_job_is_not_counted_as_enabled(isolated_cron):
    _write_jobs(isolated_cron["cron"], [{
        "id": "cac7cef0402",
        "name": "总裁办-小芋-军团审计",
        "enabled": False,
        "state": "paused",
        "last_status": "ok",
        "last_run_at": datetime(2026, 9, 1, 8, 0, tzinfo=TZ).isoformat(),
    }])
    board = hermes_duty.duty_board(force=True)
    assert board["summary"]["enabled"] == 0
    assert board["summary"]["paused"] == 1
    assert board["jobs"][0]["verdict"] == "paused"


def test_job_briefs_use_live_verdict(isolated_cron):
    run_at = datetime.now(TZ) - timedelta(minutes=10)
    job_id = "12cf145d0470"
    _write_jobs(isolated_cron["cron"], [{
        "id": job_id,
        "name": "发布复盘调度",
        "enabled": True,
        "state": "running",
        "last_status": "ok",
        "last_run_at": run_at.isoformat(),
        "script": "creator_review_2h_24h_72h.sh",
    }])
    _write_output(
        isolated_cron["output"], job_id, "x",
        "# Cron Job: 发布复盘调度\n**Mode:** no_agent (script)\n\n---\n\n[creator_review] processed=0 total=47\n",
        run_at,
    )
    sched = isolated_cron["creator"] / "output" / "assistant" / "review_schedule.jsonl"
    sched.parent.mkdir(parents=True)
    sched.write_text("{}\n", encoding="utf-8")
    __import__("os").utime(sched, (run_at.timestamp(), run_at.timestamp()))
    briefs = hermes_duty.job_briefs()
    by_id = {row["id"]: row for row in briefs}
    assert by_id[job_id]["verdict"] == "ok"
    assert by_id["305e3e3f831a"]["verdict"] == "unknown"


def test_action_is_registered():
    import agri_studio
    assert "hermes_duty_status" in agri_studio.ACTION_HANDLERS
    assert "hermes_duty_status" in agri_studio.PROTECTED_READ_ACTIONS


def test_loop_map_html_has_no_hardcoded_percent():
    html = (ROOT / "web" / "tabs" / "loop_map.html").read_text(encoding="utf-8")
    assert 'data-loop-score="0"' in html
    assert ">95%</div>" not in html
    assert ">90%</div>" not in html
    assert ">92%</div>" not in html


def test_creator_assistant_frontend_does_not_hardcode_cron_ok():
    js = (ROOT / "web" / "static" / "js" / "tabs" / "creator_assistant.js").read_text(encoding="utf-8")
    assert "✅ ${esc(name)}" not in js
    assert "cron_jobs" in js
    assert "false_success" in js


def test_daily_ops_calls_hermes_duty_action():
    js = (ROOT / "web" / "static" / "js" / "tabs" / "daily_ops.js").read_text(encoding="utf-8")
    assert "hermes_duty_status" in js
    assert "hermes_duty_control" in js
    assert "hermes_lineage_query" in js
    html = (ROOT / "web" / "tabs" / "daily_ops.html").read_text(encoding="utf-8")
    assert "hermesDutyBoard" in html
    assert "hermesCalendar" in html


def test_control_rejects_unknown_action_and_job(isolated_cron):
    _write_jobs(isolated_cron["cron"], [{
        "id": "12cf145d0470", "name": "复盘", "enabled": True, "state": "running",
        "last_status": "ok", "last_run_at": datetime.now(TZ).isoformat(),
    }])
    bad = hermes_duty.control_job("12cf145d0470", "delete")
    assert bad["success"] is False
    missing = hermes_duty.control_job("not-a-real-job-id", "pause")
    assert missing["success"] is False
    traversal = hermes_duty.control_job("../etc/passwd", "pause")
    assert traversal["success"] is False
    dry = hermes_duty.control_job("12cf145d0470", "pause", dry_run=True)
    assert dry["success"] is True and dry["dry_run"] is True


def test_control_pause_uses_hermes_cli(isolated_cron, monkeypatch):
    _write_jobs(isolated_cron["cron"], [{
        "id": "12cf145d0470", "name": "复盘", "enabled": True, "state": "running",
        "last_status": "ok", "last_run_at": datetime.now(TZ).isoformat(),
    }])
    calls = []

    def fake_run(action, job_id):
        calls.append((action, job_id))
        return {"ok": True, "stdout": "paused"}

    monkeypatch.setattr(hermes_duty, "_run_hermes_cron", fake_run)
    res = hermes_duty.control_job("12cf145d0470", "pause")
    assert res["success"] is True
    assert calls == [("pause", "12cf145d0470")]
    log = (isolated_cron["cron"] / "studio_control.jsonl").read_text(encoding="utf-8")
    assert "12cf145d0470" in log and "pause" in log


def test_next_cron_fires_daily_and_every():
    now = datetime(2026, 9, 17, 22, 10, tzinfo=TZ)
    daily = hermes_duty.next_cron_fires("0 5 * * *", now=now, horizon_hours=24)
    assert daily and daily[0].hour == 5 and daily[0].day == 18
    hourly = hermes_duty.next_cron_fires("every 60m", now=now, horizon_hours=3)
    assert len(hourly) >= 2


def test_calendar_and_trace_and_lineage(isolated_cron):
    run_at = datetime.now(TZ) - timedelta(minutes=10)
    job_id = "12cf145d0470"
    _write_jobs(isolated_cron["cron"], [{
        "id": job_id,
        "name": "短视频运营助手·发布复盘调度",
        "enabled": True,
        "state": "running",
        "last_status": "ok",
        "last_run_at": run_at.isoformat(),
        "next_run_at": (run_at + timedelta(hours=1)).isoformat(),
        "script": "creator_review_2h_24h_72h.sh",
        "schedule_display": "every 60m",
    }])
    _write_output(
        isolated_cron["output"], job_id, "x",
        "# Cron Job: 发布复盘调度\n**Mode:** no_agent (script)\n\n---\n\n[creator_review] processed=0 total=47\n",
        run_at,
    )
    sched = isolated_cron["creator"] / "output" / "assistant" / "review_schedule.jsonl"
    sched.parent.mkdir(parents=True)
    sched.write_text("{}\n", encoding="utf-8")
    __import__("os").utime(sched, (run_at.timestamp(), run_at.timestamp()))
    board = hermes_duty.duty_board(force=True)
    row = next(item for item in board["jobs"] if item["id"] == job_id)
    assert row["trace_id"].startswith("h:12cf145d0470:")
    assert row["can_pause"] is True
    cal = board["calendar"]
    assert cal["sources"]
    assert any(src["id"] == "8900" and src["alive"] is False for src in cal["sources"])
    assert any(src["id"] == "hermes" for src in cal["sources"])
    linked = hermes_duty.query_lineage(row["trace_id"])
    assert linked["success"] is True
    assert any(item.get("kind") == "hermes_job" for item in linked["links"])


def test_control_and_lineage_actions_registered():
    import agri_studio
    assert "hermes_duty_control" in agri_studio.ACTION_HANDLERS
    assert "hermes_duty_control" in agri_studio.DAILY_WRITE_ACTIONS
    assert "hermes_lineage_query" in agri_studio.PROTECTED_READ_ACTIONS
