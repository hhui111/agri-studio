"""h-cbd28334：NAS 自动重连守护的隔离回归测试。

不碰真实 NAS、不调真实 mount_smbfs：挂载表、可达性、挂载脚本全部打桩。
目的：证明「未挂载 + NAS 可达 → 调挂载脚本 → 成功写日志」这条主链在
无人干预下能跑通，并且不会在 NAS 不可达时反复硬连刷日志。
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT)]

import nas_automount_guard as guard  # noqa: E402


@pytest.fixture
def env(tmp_path, monkeypatch):
    """把守护脚本的挂载点、日志、锁、挂载脚本全部指到临时目录。"""
    point = tmp_path / "MacDisk"
    point.mkdir()
    log_file = tmp_path / "logs" / "nas-automount.log"
    lock_file = tmp_path / "logs" / "nas-automount.lock"
    script = tmp_path / "mount-macdisk.sh"
    script.write_text("#!/bin/bash\nexit 0\n", encoding="utf-8")

    state = {"mounts": {}}

    monkeypatch.setattr(guard, "MOUNTPOINT", point)
    monkeypatch.setattr(guard, "LOG", log_file)
    monkeypatch.setattr(guard, "LOCK", lock_file)
    monkeypatch.setattr(guard, "MOUNT_SCRIPT", script)
    monkeypatch.setattr(guard, "smbfs_mounts", lambda: dict(state["mounts"]))

    def run_once():
        monkeypatch.setattr(sys, "argv", ["nas_automount_guard.py", "--once"])
        return guard.main()

    return {"point": point, "log": log_file, "script": script, "state": state, "run": run_once}


def _read_log(env):
    if not env["log"].is_file():
        return ""
    return env["log"].read_text(encoding="utf-8")


def test_already_mounted_does_nothing(env, monkeypatch):
    """已挂载时静默退出：不调挂载脚本、不写日志。"""
    env["state"]["mounts"] = {str(env["point"]): "//macdisk@192.0.2.10/MacDisk"}

    called = []
    monkeypatch.setattr(guard, "mount_now", lambda: called.append(1) or (True, "重连成功"))

    assert env["run"]() == 0
    assert called == []
    assert _read_log(env) == ""


def test_nas_unreachable_skips_without_hard_connect(env, monkeypatch):
    """NAS 不可达时只记一行跳过，不去硬连，避免刷失败日志。"""
    env["state"]["mounts"] = {}
    monkeypatch.setattr(guard, "nas_reachable", lambda *a, **k: False)

    called = []
    monkeypatch.setattr(guard, "mount_now", lambda: called.append(1) or (True, "重连成功"))

    assert env["run"]() == 0
    assert called == []
    log = _read_log(env)
    assert "不可达" in log
    assert "本轮跳过" in log


def test_unmounted_and_reachable_reconnects_and_logs(env, monkeypatch):
    """核心验收链：未挂载 + NAS 可达 → 调挂载脚本 → 挂上并写「已自动重连」。"""
    env["state"]["mounts"] = {}
    monkeypatch.setattr(guard, "nas_reachable", lambda *a, **k: True)

    def fake_mount_now():
        # 模拟挂载脚本跑完后挂载表里出现该挂载点
        env["state"]["mounts"] = {str(env["point"]): "//macdisk@192.0.2.10/MacDisk"}
        return True, "重连成功"

    monkeypatch.setattr(guard, "mount_now", fake_mount_now)

    assert env["run"]() == 0
    assert str(env["point"]) in env["state"]["mounts"]
    log = _read_log(env)
    assert "已自动重连：重连成功" in log


def test_reconnect_failure_is_logged(env, monkeypatch):
    """挂载失败要落日志，便于事后追因。"""
    env["state"]["mounts"] = {}
    monkeypatch.setattr(guard, "nas_reachable", lambda *a, **k: True)
    monkeypatch.setattr(guard, "mount_now", lambda: (False, "重连失败：server connection failed"))

    assert env["run"]() == 0
    log = _read_log(env)
    assert "重连失败：server connection failed" in log
    assert "已自动重连" not in log


def test_mount_now_reports_missing_script(env, monkeypatch):
    """挂载脚本缺失时给中文说明，不抛异常。"""
    env["script"].unlink()
    ok, detail = guard.mount_now()
    assert ok is False
    assert "挂载脚本不存在" in detail


def test_mount_now_success_detected_by_mount_table(env, monkeypatch):
    """脚本执行后只要挂载表出现该点，就判成功（不依赖脚本退出码）。"""
    env["state"]["mounts"] = {}

    def fake_run(*a, **k):
        env["state"]["mounts"] = {str(env["point"]): "//macdisk@192.0.2.10/MacDisk"}

        class Done:
            returncode = 0
            stdout = ""
            stderr = ""

        return Done()

    monkeypatch.setattr(guard.subprocess, "run", fake_run)
    ok, detail = guard.mount_now()
    assert ok is True
    assert detail == "重连成功"


def test_status_reports_state_without_side_effect(env, monkeypatch, capsys):
    """--status 只打印不改动。"""
    env["state"]["mounts"] = {}
    monkeypatch.setattr(guard, "nas_reachable", lambda *a, **k: True)
    assert guard.status() == 0
    out = capsys.readouterr().out
    assert "目标已挂载：False" in out
    assert _read_log(env) == ""
