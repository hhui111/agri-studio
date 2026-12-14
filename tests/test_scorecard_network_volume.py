"""h-cbd28334：考核器对网络卷未挂载与真实缺失的三态分流。

考核脚本不在 git 仓库里，这里按文件路径加载它，只测 ledger_status 这一处
判定，不跑完整考核、不写任何报告文件。
"""
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT)]

SCORECARD = Path(
    "/path/to/home/Documents/业务统筹（Xiaoyu）/05_机器人跟踪审计/总考核/robot_quality_scorecard.py"
)

pytestmark = pytest.mark.skipif(not SCORECARD.is_file(), reason="考核脚本不在本机")


@pytest.fixture(scope="module")
def scorecard():
    # 考核器 import 同目录的 supervisor_audit，先把该目录放进 sys.path
    if str(SCORECARD.parent) not in sys.path:
        sys.path.insert(0, str(SCORECARD.parent))
    spec = importlib.util.spec_from_file_location("rqs_under_test", SCORECARD)
    module = importlib.util.module_from_spec(spec)
    sys.modules["rqs_under_test"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def nas(tmp_path, monkeypatch):
    import network_volume_guard as guard

    point = tmp_path / "MacDisk"
    (point / "业务目录" / "07_运行台账与过程记录").mkdir(parents=True)
    ledger = point / "业务目录" / "07_运行台账与过程记录" / "matrix_ops.json"
    ledger.write_text('{"records": [{"happened_at": "2026-12-10 10:00:00", "subject": "测试"}]}', encoding="utf-8")
    docs = tmp_path / "Documents"
    docs.mkdir()
    (docs / "业务目录").symlink_to(point / "业务目录")
    monkeypatch.setattr(guard, "KNOWN_NETWORK_MOUNTPOINTS", (point,))
    return {"point": point, "docs": docs, "ledger": ledger, "guard": guard}


def test_unmounted_volume_not_scored_as_missing(scorecard, nas, monkeypatch):
    # 真实掉线现场：挂载点退化成本地空壳，台账文件确实不存在
    nas["ledger"].unlink()
    monkeypatch.setattr(nas["guard"], "_parse_mount_table", lambda: [])
    target = nas["docs"] / "业务目录" / "07_运行台账与过程记录" / "matrix_ops.json"
    assert not target.exists()
    st = scorecard.ledger_status({"path": target, "label": "短视频矩阵全息台账", "max_age_h": 48, "critical": True})
    assert st["status"] == "network_unmounted"
    assert "网络卷未挂载" in st["detail"]
    assert "不计岗位扣分" in st["detail"]


def test_mounted_volume_missing_file_still_missing(scorecard, nas, monkeypatch):
    monkeypatch.setattr(nas["guard"], "_parse_mount_table", lambda: [(str(nas["point"]), "smbfs")])
    nas["ledger"].unlink()
    target = nas["docs"] / "业务目录" / "07_运行台账与过程记录" / "matrix_ops.json"
    st = scorecard.ledger_status({"path": target, "label": "短视频矩阵全息台账", "max_age_h": 48, "critical": True})
    assert st["status"] == "missing"
    assert st["detail"] == "文件不存在"


def test_mounted_volume_present_file_is_fresh(scorecard, nas, monkeypatch):
    monkeypatch.setattr(nas["guard"], "_parse_mount_table", lambda: [(str(nas["point"]), "smbfs")])
    target = nas["docs"] / "业务目录" / "07_运行台账与过程记录" / "matrix_ops.json"
    st = scorecard.ledger_status({"path": target, "label": "短视频矩阵全息台账", "max_age_h": 48, "critical": True})
    assert st["status"] not in ("missing", "network_unmounted")


def test_local_missing_file_unaffected(scorecard, nas, tmp_path, monkeypatch):
    monkeypatch.setattr(nas["guard"], "_parse_mount_table", lambda: [])
    local = tmp_path / "本机" / "不存在的台账.json"
    st = scorecard.ledger_status({"path": local, "label": "本机台账", "max_age_h": 48, "critical": True})
    assert st["status"] == "missing"
    assert st["detail"] == "文件不存在"


def test_network_unmounted_code_does_not_enter_deduction_table(scorecard):
    """network_unmounted 不能落进扣分表 —— 扣分只认 stale/dead/frozen/missing。"""
    src = SCORECARD.read_text(encoding="utf-8")
    deduction_line = 'if ls["status"] in ("stale", "dead", "frozen", "missing"):'
    assert deduction_line in src
    assert "network_unmounted" not in deduction_line
