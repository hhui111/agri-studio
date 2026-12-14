import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

STUDIO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(STUDIO), str(STUDIO / "scripts")]

import audit_evidence_linkback as linkback  # noqa: E402
import flywheel_truth  # noqa: E402
import flywheel_weekly_report as weekly  # noqa: E402
import handoff_cli  # noqa: E402
import record_robot_ops as ops  # noqa: E402
import service_plane  # noqa: E402


def _ticket(**over):
    body = {"owner": "jack", "goal": "目标", "evidence": "依据", "done_when": "验收", "forbidden": "禁止", "status": "待办"}
    body.update(over)
    return body


@pytest.fixture
def plane(tmp_path, monkeypatch):
    monkeypatch.setenv("AGRI_SERVICE_PLANE_DIR", str(tmp_path / "plane"))
    monkeypatch.setattr(flywheel_truth, "HANDOFFS_FILE", tmp_path / "plane" / "handoffs.json")
    proof = tmp_path / "proof.md"
    proof.write_text("x", encoding="utf-8")
    return proof


@pytest.fixture
def ledger_home(tmp_path, monkeypatch):
    monkeypatch.setattr(ops, "DOCS_DIR", tmp_path)
    monkeypatch.setattr(ops, "REJECTED_LOG", tmp_path / "_rejected.jsonl")
    return tmp_path


def test_done_requires_receipt_from_owner(plane):
    assert service_plane.save_handoff(_ticket(status="完成"))["success"] is False
    hid = service_plane.save_handoff(_ticket())["handoff"]["id"]
    wrong = service_plane.submit_receipt({"id": hid, "by": "xiaoyu", "evidence": str(plane)})
    assert wrong["success"] is False
    missing = service_plane.submit_receipt({"id": hid, "by": "jack", "evidence": "/no/such/file.md"})
    assert missing["success"] is False
    good = service_plane.submit_receipt({"id": hid, "by": "jack", "evidence": str(plane)})
    assert good["success"] is True and good["handoff"]["status"] == "完成"
    # 回执后再保存不丢回执
    again = service_plane.save_handoff({**good["handoff"]})
    assert again["success"] is True and again["handoff"]["receipt"]["by"] == "jack"


def test_closure_rate_ignores_done_without_receipt(plane):
    hid = service_plane.save_handoff(_ticket())["handoff"]["id"]
    service_plane.submit_receipt({"id": hid, "by": "jack", "evidence": str(plane)})
    rows = service_plane.list_handoffs()["handoffs"] + [{"id": "old", "owner": "jack", "status": "完成", "receipt_status": "legacy_no_receipt"}]
    result = flywheel_truth.compute_closure_rate(rows)
    assert result == {"total": 2, "closed_with_receipt": 1, "done_without_receipt": 1, "closure_rate_pct": 50.0}


def test_cli_finish_only_by_owner(plane, monkeypatch):
    monkeypatch.setattr(handoff_cli, "record_operation", lambda **kw: {"id": "x"})
    hid = service_plane.save_handoff(_ticket())["handoff"]["id"]
    assert handoff_cli.finish_ticket(hid, "xiaoyu", str(plane))["success"] is False
    assert handoff_cli.finish_ticket(hid, "jack", str(plane))["success"] is True


@pytest.mark.parametrize(
    "module,operator,subject",
    [
        ("not_a_module", "", "普通记录"),
        ("general", "", "普通记录"),
        ("pricing_quote", "冒名者", "普通记录"),
        ("ft_followup", "", "【P0商机逼单】没有证据"),
    ],
)
def test_gate_rejects(ledger_home, module, operator, subject):
    rec = ops.record_operation("jack", module, "stage", subject, "细节", operator=operator)
    assert rec["rejected"] is True and rec["id"] == "rejected"
    assert (ledger_home / "_rejected.jsonl").is_file()
    assert not list(ledger_home.glob("**/ft_ops.json"))


def test_gate_accepts_and_keeps_module(ledger_home, tmp_path):
    proof = tmp_path / "proof.md"
    proof.write_text("x", encoding="utf-8")
    rec = ops.record_operation("jack", "ft_leads", "s", "【P0商机】有证据", "细节", operator="外贸操盘手·Jack", files=[str(proof)])
    assert not rec.get("rejected") and rec["module"] == "ft_leads" and rec["operator"] == "Jack"
    # 通用模块对所有岗位可用，历史别名照常映射
    assert ops.record_operation("labor-budget", "self_audit", "s", "自检", "细节")["module"] == "self_audit"
    assert ops.record_operation("labor-budget", "cost_control", "s", "计价", "细节")["module"] == "pricing"


def test_model_cannot_write_closure_rate(ledger_home):
    rec = ops.record_operation(
        "xiaoyu", "orchestration", "s", "今日闭环率达 95%", "各岗闭环率 100%，继续", metrics={"closure_rate": 95, "其它": 1}
    )
    assert "95%" not in rec["subject"] and "100%" not in rec["details"]
    assert rec["metrics"] == {"其它": 1}


def test_linkback_flags_repeated_template(tmp_path, plane):
    now = datetime(2026, 11, 4, 12)
    rows = [
        {"happened_at": (now - timedelta(days=i)).strftime("%Y-%m-%d 09:00:00"), "subject": "【私域转化】李建国水肥跟进", "details": f"第{i}次沟通完成"}
        for i in range(3)
    ]
    rows.append({"happened_at": "2026-11-04 10:00:00", "subject": "有文件", "details": "d", "screenshots": [str(plane)]})
    rows += [
        {"happened_at": (now - timedelta(days=i)).strftime("%Y-%m-%d 08:00:00"), "subject": "曝光日报", "details": "正常", "stage": "exposure_daily_summary"}
        for i in range(4)
    ]
    ledger = tmp_path / "bot" / "07" / "x_ops.json"
    ledger.parent.mkdir(parents=True)
    ledger.write_text(json.dumps({"records": rows}, ensure_ascii=False), encoding="utf-8")
    res = linkback.audit_ledger(ledger, now=now, handoffs=[])
    assert res["file_only"] == 1 and res["business"] == 0
    assert len(res["fake_templates"]) == 1 and "李建国" in res["fake_templates"][0]["subject"]


def test_receipted_handoff_counts_as_business_link(tmp_path, plane):
    row = {"subject": "交付 h-abcd1234", "details": ""}
    good = [{"id": "h-abcd1234", "owner": "jack", "status": "完成", "receipt": {"by": "jack", "evidence": str(plane)}}]
    assert linkback.classify_record(row, tmp_path, linkback._valid_receipt_ids(good)) == "business"
    assert linkback.classify_record(row, tmp_path, linkback._valid_receipt_ids([])) == "none"


def test_flywheel_excludes_test_and_sourceless():
    leads = [
        {"id": "a", "ts": "2026-11-03 10:00:00", "speaker": "老周", "video_key": "v1", "phone": "13800000000"},
        {"id": "b", "ts": "2026-11-03 10:00:00", "speaker": "测试用户", "video_key": "v1"},
        {"id": "c", "ts": "2026-11-03 10:00:00", "speaker": "老吴"},
    ]
    deals = [
        {"customer": "老周", "closed_at": "2026-11-03", "deal_amount": 2000},
        {"customer_name": "测试用户A", "closed_at": "2026-11-03", "deal_amount": 15000},
    ]
    res = flywheel_truth.compute_flywheel_metrics(datetime(2026, 11, 1), datetime(2026, 11, 4), leads, deals)
    assert (res["real_leads"], res["excluded_test"], res["excluded_no_source"]) == (1, 1, 1)
    assert res["deals"] == 1 and res["cash"] == 2000


def test_weekly_report_has_five_numbers(tmp_path, plane, monkeypatch):
    monkeypatch.setattr(flywheel_truth, "_read_closed_deals", lambda: [])
    monkeypatch.setattr(flywheel_truth, "LEADS_FILE", tmp_path / "none.jsonl")
    path = weekly.write_report(datetime(2026, 11, 4), tmp_path / "out")
    text = path.read_text(encoding="utf-8")
    for label in ("真实线索", "有联系方式的线索", "带看", "成交", "现金"):
        assert label in text


def test_publish_status_canon_keeps_pending_distinct_from_execution():
    assert flywheel_truth.publish_status_canon("pending") == "queued"
    assert flywheel_truth.publish_status_canon("待核销") == "awaiting_verify"
    assert flywheel_truth.publish_status_canon("奇怪状态") == "unknown"
