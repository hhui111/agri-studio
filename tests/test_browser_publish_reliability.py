import subprocess
from pathlib import Path
from unittest.mock import patch

import api_browser_publish


def test_publish_timeout_budget_covers_wechat_worst_case():
    assert api_browser_publish.PUBLISH_TIMEOUT >= 600


def test_timeout_keeps_partial_bytes_output(tmp_path):
    video = tmp_path / "ready.mp4"
    video.write_bytes(b"video")
    timeout = subprocess.TimeoutExpired(
        cmd=["publish"],
        timeout=api_browser_publish.PUBLISH_TIMEOUT,
        output="等待 finder CDN 视频就绪".encode("utf-8"),
        stderr="iframe仍在处理".encode("utf-8"),
    )
    with patch.object(api_browser_publish, "is_engine_ready", return_value=True), \
         patch.object(api_browser_publish.subprocess, "run", side_effect=timeout), \
         patch.object(api_browser_publish, "_append_record"):
        result = api_browser_publish._publish_video_once(
            "wechat", "3", str(video), "测试标题", "#三农",
        )
    assert result["success"] is False
    assert "600s" in result["message"]
    assert "finder CDN" in result["stdout_tail"]


def test_publish_pauses_exposure_before_opening_profile():
    pause_state = {"douyin": False, "wechat": False}
    with patch.object(api_browser_publish, "_pause_and_drain_exposure", return_value=(pause_state, [])) as pause, \
         patch.object(api_browser_publish, "_publish_video_once", return_value={"success": True}) as publish, \
         patch.object(api_browser_publish, "_resume_exposure_if_owned") as resume:
        result = api_browser_publish.publish_video(
            "douyin", "2", "/tmp/not-read-by-mock.mp4", "测试标题",
        )
    assert result["success"] is True
    pause.assert_called_once()
    publish.assert_called_once()
    resume.assert_called_once_with(pause_state)


def test_exposure_drain_waits_past_old_timeout_until_profile_is_released():
    clock = iter([0.0, 901.0, 902.0])
    with patch.object(api_browser_publish, "EXPOSURE_DRAIN_TIMEOUT", 0), \
         patch.object(api_browser_publish, "_active_exposure_details",
                      side_effect=[[{"pid": 79630}], [{"pid": 79630}], []]), \
         patch.object(api_browser_publish.time, "time",
                      side_effect=lambda: next(clock)), \
         patch.object(api_browser_publish.time, "sleep"):
        pause_state, pids = api_browser_publish._pause_and_drain_exposure()
    assert pids == []
    assert set(pause_state) == {"douyin", "wechat"}


def test_exposure_drain_can_keep_explicit_operational_timeout():
    with patch.object(api_browser_publish, "EXPOSURE_DRAIN_TIMEOUT", 1), \
         patch.object(api_browser_publish, "_active_exposure_details",
                      return_value=[{"pid": 79630}]), \
         patch.object(api_browser_publish.time, "time",
                      side_effect=[0.0, 2.0]), \
         patch.object(api_browser_publish.time, "sleep"):
        _, pids = api_browser_publish._pause_and_drain_exposure()
    assert pids == [79630]
