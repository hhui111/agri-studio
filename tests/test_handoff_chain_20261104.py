"""派单→认领→回执链路：不重开、不顺延、不代交付、入库必须落 8899。"""
import importlib
import json
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]


@pytest.fixture
def planner(tmp_path, monkeypatch):
    import service_plane

    monkeypatch.setattr(service_plane, "_root", lambda: tmp_path)
    module = importlib.import_module("xiaoyu_daily_planner")
    monkeypatch.setattr(module, "H", tmp_path)
    return module, service_plane


def rows(service_plane):
    return service_plane.list_handoffs()["handoffs"]


def goal_row(sp, hid, status="待办", deadline="2026-11-01", **extra):
    sp._write_json(sp._root() / "handoffs.json", [{
        "id": hid, "owner": "resource-officer", "owner_label": "资源",
        "goal": f"【验收单督办·截止 {deadline}】补齐入库", "evidence": "e", "done_when": "d",
        "forbidden": "f", "status": status, "created_at": "2026-11-01T08:00:00", **extra,
    }])


def run_with_item(module, sp, now, deadline):
    item = {
        "id": "h-ticket-T1", "owner": "resource-officer",
        "goal": f"【验收单督办·截止 {deadline}】补齐入库", "evidence": "e",
        "done_when": "d", "forbidden": "f", "status": "待办",
    }
    return module.sync_desired_handoffs(now, [item])


def test_open_ticket_keeps_deadline(planner):
    module, sp = planner
    goal_row(sp, "h-a")
    run_with_item(module, sp, datetime(2026, 11, 5, 8, 50), "2026-11-06")
    assert rows(sp)[0]["goal"].startswith("【验收单督办·截止 2026-11-01】")
    assert len(rows(sp)) == 1


def test_receipted_ticket_not_reopened_same_day_and_new_on_recurrence(planner):
    module, sp = planner
    goal_row(sp, "h-ticket-T1", status="完成", receipt={"by": "resource-officer", "evidence": "/x", "at": "2026-11-05T09:00:00"})
    run_with_item(module, sp, datetime(2026, 11, 5, 18, 0), "2026-11-06")
    assert [r["status"] for r in rows(sp)] == ["完成"]
    run_with_item(module, sp, datetime(2026, 11, 6, 8, 50), "2026-11-07")
    by_id = {r["id"]: r for r in rows(sp)}
    assert by_id["h-ticket-T1"]["status"] == "完成"
    assert by_id["h-ticket-T1"]["receipt"]
    assert by_id["h-ticket-T1-20261106"]["status"] == "待办"


def test_unreceipted_done_not_reopened(planner):
    module, sp = planner
    goal_row(sp, "h-old", status="完成")
    run_with_item(module, sp, datetime(2026, 11, 6, 8, 50), "2026-11-07")
    assert [r["status"] for r in rows(sp)] == ["完成"]


def test_overdue_and_unverified_flags(planner):
    module, _ = planner
    row = {"goal": "【督办·截止 2026-11-01】x", "receipt_status": "待核实"}
    assert module.handoff_flags(row, datetime(2026, 11, 4)) == "（已逾期、待核实）"
    assert module.handoff_flags({"goal": "【截止 2026-11-09】"}, datetime(2026, 11, 4)) == ""


def test_dispatcher_disabled():
    import handoff_dispatcher

    with pytest.raises(RuntimeError):
        handoff_dispatcher.run_all()
    with pytest.raises(RuntimeError):
        handoff_dispatcher.sync_and_close_handoffs({"jack": "x"})


def test_wake_view_is_read_only_and_lists_open(planner):
    _, sp = planner
    goal_row(sp, "h-a", status="待回执", receipt_status="待核实")
    before = (sp._root() / "handoffs.json").read_text(encoding="utf-8")
    bots = sp.wake_view()["bots"]
    assert bots[0]["owner"] == "resource-officer" and "h-a" in bots[0]["prompt"] and "待核实" in bots[0]["prompt"]
    assert (sp._root() / "handoffs.json").read_text(encoding="utf-8") == before


def test_receipt_clears_unverified(planner):
    _, sp = planner
    goal_row(sp, "h-a", status="待回执", receipt_status="待核实")
    res = sp.submit_receipt({"id": "h-a", "by": "resource-officer", "evidence": "https://example.com/x", "note": "n"})
    assert res["success"], res
    assert res["handoff"]["status"] == "完成" and "receipt_status" not in res["handoff"]


def test_resource_entry_gate(tmp_path, monkeypatch):
    import record_robot_ops as ops

    store = tmp_path / "p.jsonl"
    store.write_text(json.dumps({"ylh_id": "YLHTD2026110301"}), encoding="utf-8")
    monkeypatch.setattr(ops, "RESOURCE_PROFILE_FILE", store)
    check = lambda **k: ops._resource_entry_error(
        k.get("module", "resource_ingest"), k.get("stage", "S1_ingest"), k.get("subject", "【入库】x"),
        k.get("details", ""), None, k.get("artifacts"), None)
    assert "必须写" in check()
    assert "不在 8899" in check(details="YLHTD2099010101")
    assert check(details="YLHTD2026110301") == ""
    assert check(subject="【入库】今日无增量") == ""
    assert check(module="asset_dedup") == ""


class FakeHarness:
    sent = []
    running = False

    def sessions(self):
        return {sid: {"sessionId": sid, "running": type(self).running} for sid in _wake().SESSIONS.values()}

    def send(self, session_id, text, rid):
        type(self).sent.append({"session": session_id, "text": text, "rid": rid})


def _wake():
    return importlib.import_module("handoff_wake")


@pytest.fixture
def wake(tmp_path, monkeypatch):
    import service_plane

    monkeypatch.setattr(service_plane, "_root", lambda: tmp_path)
    FakeHarness.sent, FakeHarness.running = [], False
    goal_row(service_plane, "h-1")
    return _wake(), service_plane


def test_wake_sends_new_ticket_with_no_external_instruction(wake):
    module, _ = wake
    plan = module.run(client_factory=FakeHarness, now=datetime(2026, 11, 4, 9))
    assert [row["result"] for row in plan] == ["sent"]
    sent = FakeHarness.sent[0]
    assert sent["session"] == "session-agent-11-resource-officer"
    assert "h-1" in sent["text"] and "不要对外发送" in sent["text"] and "--bot resource-officer" in sent["text"]


def test_wake_does_not_repeat_before_reminder_time(wake):
    module, _ = wake
    module.run(client_factory=FakeHarness, now=datetime(2026, 11, 4, 9))
    plan = module.run(client_factory=FakeHarness, now=datetime(2026, 11, 4, 20))
    assert plan[0]["result"] == "nothing_due" and len(FakeHarness.sent) == 1


def test_wake_stops_at_cap(wake):
    module, _ = wake
    for day in range(4, 10):
        module.run(client_factory=FakeHarness, now=datetime(2026, 11, day, 9))
    assert len(FakeHarness.sent) == 3
    assert len({row["rid"] for row in FakeHarness.sent}) == 3


def test_wake_busy_session_is_retried_later(wake):
    module, _ = wake
    FakeHarness.running = True
    assert module.run(client_factory=FakeHarness, now=datetime(2026, 11, 4, 9))[0]["result"] == "busy"
    assert not FakeHarness.sent
    FakeHarness.running = False
    assert module.run(client_factory=FakeHarness, now=datetime(2026, 11, 4, 9, 15))[0]["result"] == "sent"


def test_wake_failed_send_is_not_recorded(wake):
    module, _ = wake

    class Broken(FakeHarness):
        def send(self, session_id, text, rid):
            raise RuntimeError("boom")

    assert module.run(client_factory=Broken, now=datetime(2026, 11, 4, 9))[0]["result"] == "failed"
    assert module.run(client_factory=FakeHarness, now=datetime(2026, 11, 4, 9, 15))[0]["result"] == "sent"


def test_wake_skips_receipted_disabled_and_unlisted(wake):
    module, sp = wake
    goal_row(sp, "h-2", owner="jack")
    assert module.run(client_factory=FakeHarness, now=datetime(2026, 11, 4, 9))[0]["result"] == "not_enabled"
    assert not FakeHarness.sent
    goal_row(sp, "h-3", receipt={"by": "resource-officer", "evidence": "/tmp/x"})
    assert module.run(client_factory=FakeHarness, now=datetime(2026, 11, 4, 9)) == []
    sp._write_json(sp._root() / "handoff_wake_config.json", {"enabled": False})
    assert module.run(client_factory=FakeHarness, now=datetime(2026, 11, 4, 9)) == [{"result": "disabled"}]
    assert not FakeHarness.sent


def test_wake_coalesces_new_ticket_during_cooldown(wake):
    module, sp = wake
    module.run(client_factory=FakeHarness, now=datetime(2026, 11, 4, 9))
    rows_now = sp._read_json(sp._root() / "handoffs.json", [])
    rows_now.append({**rows_now[0], "id": "h-2"})
    sp._write_json(sp._root() / "handoffs.json", rows_now)
    assert module.run(client_factory=FakeHarness, now=datetime(2026, 11, 4, 9, 15))[0]["result"] == "cooling"
    assert module.run(client_factory=FakeHarness, now=datetime(2026, 11, 4, 9, 30))[0]["result"] == "sent"
    assert "h-2" in FakeHarness.sent[-1]["text"] and "h-1" not in FakeHarness.sent[-1]["text"]


def _receipt_on(sp, evidence):
    return sp.submit_receipt({"id": "h-1", "by": "resource-officer", "evidence": str(evidence), "note": "n"})


def _with_file(tmp_path, name, when):
    import os

    path = tmp_path / name
    path.write_text("x", encoding="utf-8")
    os.utime(path, (when.timestamp(), when.timestamp()))
    return path


def test_receipt_rejects_file_older_than_ticket(wake, tmp_path):
    _, sp = wake
    result = _receipt_on(sp, _with_file(tmp_path, "旧产出.md", datetime(2026, 10, 31, 8)))
    assert not result["success"] and "早于开单" in result["error"]
    assert sp.list_handoffs()["handoffs"][0]["status"] == "待办"


def test_receipt_rejects_input_file_and_ledger(wake, tmp_path):
    _, sp = wake
    source = _with_file(tmp_path, "输入.md", datetime(2026, 11, 2, 8))
    rows_now = sp._read_json(sp._root() / "handoffs.json", [])
    rows_now[0]["input_loc"] = str(source)
    sp._write_json(sp._root() / "handoffs.json", rows_now)
    assert "输入文件" in _receipt_on(sp, source)["error"]
    assert "台账" in _receipt_on(sp, _with_file(tmp_path, "ft_ops.json", datetime(2026, 11, 2, 8)))["error"]


def test_receipt_allows_new_handover_named_deliverable(wake, tmp_path):
    _, sp = wake
    assert _receipt_on(sp, _with_file(tmp_path, "排产交接单.md", datetime(2026, 11, 2, 8)))["success"]


def test_receipt_accepts_file_made_after_ticket(wake, tmp_path):
    _, sp = wake
    assert _receipt_on(sp, _with_file(tmp_path, "产出.md", datetime(2026, 11, 2, 8)))["success"]


def test_receipt_timezone_aware_created_at(wake, tmp_path):
    _, sp = wake
    rows_now = sp._read_json(sp._root() / "handoffs.json", [])
    rows_now[0]["created_at"] = "2026-11-01T08:00:00+08:00"
    sp._write_json(sp._root() / "handoffs.json", rows_now)
    assert not _receipt_on(sp, _with_file(tmp_path, "旧.md", datetime(2026, 10, 31, 8)))["success"]
    assert _receipt_on(sp, _with_file(tmp_path, "新.md", datetime(2026, 11, 2, 8)))["success"]


def test_save_handoff_applies_same_evidence_rule(wake, tmp_path):
    _, sp = wake
    row = sp.list_handoffs()["handoffs"][0]
    body = {**row, "status": "完成", "receipt": {
        "by": "resource-officer", "evidence": str(_with_file(tmp_path, "旧.md", datetime(2026, 10, 31, 8))), "note": "n"}}
    result = sp.save_handoff(body)
    assert not result["success"] and "早于开单" in result["error"]
