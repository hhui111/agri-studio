#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_serial_watchdog_autoheal.py
工程治理测试：验证矩阵获客社交串行总控看门狗自愈、红灯强警示与晨检硬断言
"""
import sys
import time
import json
from pathlib import Path
from unittest import mock

STUDIO_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_DIR))
CSMVP_DIR = STUDIO_DIR.parent
sys.path.insert(0, str(CSMVP_DIR / "serial_main"))

import api_social
from audit import recovery
import api_creator_assistant as ca


def test_recovery_stale_pause_detection():
    """验证 recovery.py 在工作时段能精准识别停摆超过 5 分钟的 pause 标记"""
    mock_pause = mock.MagicMock()
    mock_pause.exists.return_value = True
    mock_stat = mock.MagicMock()
    mock_stat.st_mtime = time.time() - 600
    mock_pause.stat.return_value = mock_stat

    with mock.patch.object(recovery, "_check_process", return_value=(False, "未运行")), \
         mock.patch.object(recovery, "SERIAL_PAUSE_FILE", mock_pause):
        ok, msg = recovery._check_serial_orchestrator()
        assert ok is False
        assert "需自愈拉起" in msg or "暂停标记已停摆" in msg


def test_api_social_offline_alert():
    """验证 api_social.reply_schedule_snapshot 在掉线时能正确生成 serial_offline_alert 告警"""
    with mock.patch.object(api_social, "find_processes_containing", return_value=[]):
        snap = api_social.reply_schedule_snapshot()
        assert snap["serial_running"] is False
        if snap["in_operating_hours"]:
            assert snap["serial_offline_alert"] is True
            assert "串行总控离线" in snap["serial_alert_msg"]


def test_morning_check_hard_assertion():
    """验证晨检快照中硬断言 serial_scheduler 存活状态"""
    with mock.patch("subprocess.run") as mock_run:
        # 模拟没有找到进程
        mock_run.return_value.stdout = ""
        snap = ca.command_center_snapshot()
        assert snap["serial_scheduler_alive"] is False
        alerts = snap["anomaly"]["alerts"]
        deadlock_alerts = [a for a in alerts if a.get("type") == "critical_deadlock"]
        assert len(deadlock_alerts) > 0
        assert "一票否决" in deadlock_alerts[0]["message"]


def test_recovery_attempt_self_heal_unlinks_pause():
    """验证 recovery.attempt_self_heal 会在拉起前清理 pause 文件"""
    mock_pause = mock.MagicMock()
    with mock.patch.object(recovery, "SERIAL_PAUSE_FILE", mock_pause), \
         mock.patch.object(api_social, "start_serial_scheduler", return_value={"success": True}) as mock_start:
        res = recovery.attempt_self_heal("serial_scheduler")
        assert res["success"] is True
        mock_pause.unlink.assert_called_once_with(missing_ok=True)
        mock_start.assert_called_once()


if __name__ == "__main__":
    test_recovery_stale_pause_detection()
    test_api_social_offline_alert()
    test_morning_check_hard_assertion()
    test_recovery_attempt_self_heal_unlinks_pause()
    print("✅ 全部串行总控自愈与晨检硬断言隔离测试通过！")
