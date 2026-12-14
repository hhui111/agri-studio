#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verification of WeChat Channels Account 1 exposure integration into serial scheduler."""
import json
import pytest
import sys
from pathlib import Path
from unittest import mock

STUDIO_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_DIR))
CSMVP_DIR = STUDIO_DIR.parent
sys.path.insert(0, str(CSMVP_DIR / "serial_main"))

import serial_scheduler
import api_social


def test_serial_scheduler_run_order_and_paths():
    """Verify RUN_ORDER contains wechat_exposure and routes to correct script."""
    assert "wechat_exposure" in serial_scheduler.RUN_ORDER
    script = serial_scheduler.get_script_path("wechat_exposure")
    assert script is not None
    assert script.name == "wechat_channels_scheduler.py"
    assert script.exists()


def test_serial_scheduler_stop_processes_wechat():
    """Verify stopping stage processes handles wechat_exposure."""
    with mock.patch.object(serial_scheduler, "kill_process_by_name") as mock_kill, \
         mock.patch.object(serial_scheduler, "mark_exposure_accounts_stopped") as mock_mark:
        serial_scheduler.stop_stage_processes("wechat_exposure", "wechat_channels_scheduler.py", "test_stop")
        mock_kill.assert_any_call("wechat_channels_scheduler.py")
        mock_kill.assert_any_call("wechat_channels_embodied.py")
        mock_mark.assert_called_with("wechat", "test_stop")


def test_api_social_serial_status_augmentation():
    """Verify api_social correctly labels and parses wechat_exposure status."""
    fake_status = {
        "current_stage": "wechat_exposure",
        "pid": 12345,
    }
    with mock.patch("subprocess.run") as mock_run, \
         mock.patch.object(api_social, "find_processes_containing", return_value=["12345"]):
        mock_run.return_value.stdout = json.dumps(fake_status)
        res = api_social.get_serial_scheduler_status_local()
        assert res["success"] is True
        assert res["running"] is True
        status = res["status"]
        assert status["normalized_stage"] == "wechat_exposure"
        assert status["stage_label"] == "视频号曝光"


if __name__ == "__main__":
    test_serial_scheduler_run_order_and_paths()
    test_serial_scheduler_stop_processes_wechat()
    test_api_social_serial_status_augmentation()
    print("Task 5 tests passed successfully.")
