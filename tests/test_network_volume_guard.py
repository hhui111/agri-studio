"""h-cbd28334：网络卷挂载态识别、台账写入拒绝、考核三态分流。

不碰真实 NAS、不写任何业务台账：全部用 tmp_path 造软链与假挂载点。
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT)]

import network_volume_guard as guard  # noqa: E402


@pytest.fixture
def nas(tmp_path, monkeypatch):
    """造一个「挂载点 + 软链目标」的假网络卷环境。"""
    point = tmp_path / "MacDisk"
    (point / "业务目录" / "07_运行台账与过程记录").mkdir(parents=True)
    ledger = point / "业务目录" / "07_运行台账与过程记录" / "matrix_ops.json"
    ledger.write_text('{"records": []}', encoding="utf-8")

    docs = tmp_path / "Documents"
    docs.mkdir()
    link = docs / "业务目录"
    link.symlink_to(point / "业务目录")

    monkeypatch.setattr(guard, "KNOWN_NETWORK_MOUNTPOINTS", (point,))
    return {"point": point, "docs": docs, "link": link, "ledger": ledger}


def _pretend_mounted(monkeypatch, point):
    monkeypatch.setattr(guard, "_parse_mount_table", lambda: [(str(point), "smbfs")])


def _pretend_unmounted(monkeypatch):
    monkeypatch.setattr(guard, "_parse_mount_table", lambda: [])


def test_identifies_network_volume_by_lexical_path(nas, monkeypatch):
    _pretend_unmounted(monkeypatch)
    target = nas["docs"] / "业务目录" / "07_运行台账与过程记录" / "matrix_ops.json"
    assert guard.network_volume_for(target) == nas["point"]


def test_unmounted_volume_reported_as_infrastructure(nas, monkeypatch):
    _pretend_unmounted(monkeypatch)
    target = nas["docs"] / "业务目录" / "07_运行台账与过程记录" / "matrix_ops.json"
    status = guard.mount_status(target)
    assert status == guard.STATUS_NETWORK_UNMOUNTED
    assert "网络卷未挂载" in guard.describe(status, target, nas["point"])
    assert "不是文件缺失" in guard.describe(status, target, nas["point"])


def test_mounted_volume_with_file_is_readable(nas, monkeypatch):
    _pretend_mounted(monkeypatch, nas["point"])
    target = nas["docs"] / "业务目录" / "07_运行台账与过程记录" / "matrix_ops.json"
    assert guard.mount_status(target) == guard.STATUS_MOUNTED


def test_local_missing_file_still_missing(nas, monkeypatch):
    _pretend_mounted(monkeypatch, nas["point"])
    local = nas["docs"] / "不存在的台账.json"
    assert guard.mount_status(local) == guard.STATUS_MISSING


def test_mounted_volume_but_file_gone_is_missing(nas, monkeypatch):
    """卷挂着但文件真没了 —— 这才是真实缺失，仍要判 missing。"""
    _pretend_mounted(monkeypatch, nas["point"])
    (nas["point"] / "业务目录" / "07_运行台账与过程记录" / "matrix_ops.json").unlink()
    target = nas["docs"] / "业务目录" / "07_运行台账与过程记录" / "matrix_ops.json"
    assert guard.mount_status(target) == guard.STATUS_MISSING


def test_record_ops_refuses_when_volume_unmounted(nas, monkeypatch):
    """台账写入器：网络卷未挂载时明确失败，不生成影子文件。"""
    import record_robot_ops as rec

    _pretend_unmounted(monkeypatch)
    monkeypatch.setattr(rec, "DOCS_DIR", nas["docs"])
    monkeypatch.setattr(
        rec, "BOT_CONFIGS",
        {"matrix-officer": {"folder": "业务目录", "file": "matrix_ops.json",
                            "default_op": "矩阵官", "modules": ["daily_plan"]}},
    )
    result = rec.record_operation(
        bot_id="matrix-officer", module="daily_plan", stage="test",
        subject="测试写入", details="断链测试",
    )
    assert result.get("rejected") is True
    assert result.get("volume_unmounted") is True
    assert "网络卷未挂载" in "；".join(result["reasons"])
    # 关键：台账文件一个字节都没被改动（没有写进影子台账）
    shadow = nas["point"] / "业务目录" / "07_运行台账与过程记录" / "matrix_ops.json"
    assert shadow.read_text(encoding="utf-8") == '{"records": []}'


def test_record_ops_still_writes_when_volume_mounted(nas, monkeypatch):
    import record_robot_ops as rec

    _pretend_mounted(monkeypatch, nas["point"])
    monkeypatch.setattr(rec, "DOCS_DIR", nas["docs"])
    monkeypatch.setattr(
        rec, "BOT_CONFIGS",
        {"matrix-officer": {"folder": "业务目录", "file": "matrix_ops.json",
                            "default_op": "矩阵官", "modules": ["daily_plan"]}},
    )
    result = rec.record_operation(
        bot_id="matrix-officer", module="daily_plan", stage="test",
        subject="挂载正常测试", details="应正常写入",
    )
    assert not result.get("rejected")
    assert result["subject"] == "挂载正常测试"
