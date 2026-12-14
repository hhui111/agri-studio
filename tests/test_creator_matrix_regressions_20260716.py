#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""2026-07-16 creator matrix P0/P1 regression coverage."""
import asyncio
import importlib.util
import tempfile
from pathlib import Path
from unittest import mock

import api_creator
import api_daily_ops
import api_social


CREATOR_SKILL = Path.home() / ".openclaw" / "skills" / "douyin-creator-cn" / "scripts"
WECHAT_EXPOSURE_SCRIPT = Path.home() / "csMVP" / "wechat_channels" / "wechat_channels_embodied.py"


def _load_script(name):
    path = CREATOR_SKILL / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"creator_skill_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_path(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_wechat_metric_javascript_keeps_literal_newline_escape():
    scraper = _load_script("dashboard_scrapper")

    class FakeContext:
        script = ""

        async def evaluate(self, script):
            self.script = script
            return {"总关注者": "1234", "播放": "88"}

    context = FakeContext()
    result = asyncio.run(scraper.extract_wechat_metrics(context))
    assert result["总关注者"] == "1234"
    assert "split('\\n')" in context.script
    assert "split('\n')" not in context.script


def test_weekly_report_reads_current_schema_follower_counts():
    weekly = _load_script("weekly_analytics")
    douyin = {
        "overview_30days": {"总粉丝量": "1.69万", "作品点赞": "29"},
        "overview_7days": {"总粉丝量": "1.69万"},
    }
    wechat = {"follower_growth": {"总关注者": "1,234", "点赞": "56"}}
    assert weekly.extract_account_stats("douyin", douyin) == (16900.0, 29.0)
    assert weekly.extract_account_stats("wechat", wechat) == (1234.0, 56.0)


def test_dead_creator_job_reconciles_completed_accounts_as_partial():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        log = root / "job.log"
        log.write_text(
            "\n".join([
                "🎉 账号 douyin_1 采集完毕，浏览器已关闭。",
                "🎉 账号 douyin_2 采集完毕，浏览器已关闭。",
                "x" * 15000,
                "🎉 账号 douyin_3 采集完毕，浏览器已关闭。",
                "🎉 账号 wechat_1 采集完毕，浏览器已关闭。",
            ]),
            encoding="utf-8",
        )
        job = {
            "job_id": "creator_partial",
            "status": "running",
            "accounts": ["douyin_1", "douyin_2", "douyin_3", "wechat_1", "wechat_2", "wechat_3"],
            "log_file": str(log),
            "pid": 999999,
            "progress": "0/6",
        }
        with mock.patch.object(api_creator, "CREATOR_CURRENT_JOB_FILE", root / "current.json"), \
             mock.patch.object(api_creator, "CREATOR_JOBS_DIR", root / "jobs"):
            reconciled, changed = api_creator._creator_reconcile_job_from_log(job, allow_partial=True)
        assert changed is True
        assert reconciled["status"] == "partial_completed"
        assert reconciled["progress"] == "4/6"
        assert "wechat_2" in reconciled["error"]


def test_six_creator_accounts_are_normalized_and_receive_unique_positioning():
    accounts_data = {}
    for platform in ("douyin", "wechat"):
        for account_id in ("1", "2", "3"):
            key = f"{platform}_{account_id}"
            accounts_data[key] = {
                "account_id": account_id,
                "account_info": {"username": key},
                "fan_demographics": {"男": "80%"},
                "follower_demographics": {"50岁以上": "60%"},
            }
    with mock.patch.object(
        api_creator,
        "_creator_build_data_response",
        return_value={"accounts": accounts_data},
    ):
        accounts = api_daily_ops._creator_distribution_accounts()
    assert len(accounts) == 6
    assert {a["platform"] for a in accounts} == {"douyin", "wechat_channels"}

    base_rows = [
        {"title": f"农业选题{i}", "copywriting": f"农业内容{i}。现场核验。", "raw": {}}
        for i in range(1, 4)
    ]
    with mock.patch.object(api_daily_ops, "_account_variant_copy_with_evidence", side_effect=lambda base, name, platform, *_: f"{platform}|{name}|{base}"):
        rows = api_daily_ops._expand_rows_for_accounts(base_rows, accounts)
    assert len(rows) == 6
    assert len({r["raw"]["target_account_id"] for r in rows}) == 6
    assert len({r["raw"]["account_positioning"] for r in rows}) == 6
    assert len({r["copywriting"] for r in rows}) == 6
    assert all(r["raw"]["anti_homogeneity_key"] for r in rows)


def test_wechat_tab_retries_have_distinct_candidates_and_production_timeouts():
    exposure = _load_path("wechat_channels_exposure", WECHAT_EXPOSURE_SCRIPT)
    candidates = exposure.fixed_video_tab_candidate_points(0, 0, 700, 800)
    assert len(candidates) >= 3
    assert len({(round(x), round(y)) for x, y in candidates}) == len(candidates)
    assert exposure.VIDEO_METADATA_TIMEOUT_SECONDS >= 160
    assert exposure.VLM_HTTP_TIMEOUT_SECONDS >= 150
    assert exposure.VLM_TAB_TIMEOUT_SECONDS >= 180


def test_channels_scheduler_start_is_idempotent_when_already_running():
    with mock.patch.object(api_social, "ensure_user_chrome_running", return_value={"success": True}), \
         mock.patch.object(api_social, "_ensure_vlm_vision_service_local", return_value={"success": True}), \
         mock.patch.object(api_social, "is_serial_scheduler_running", return_value=True), \
         mock.patch.object(api_social, "_pause_serial_for_channels_exposure") as pause_serial, \
         mock.patch.object(api_social, "find_processes_containing", side_effect=lambda name: ["pid"] if name == "wechat_channels_scheduler.py" else []), \
         mock.patch.object(api_social, "_start_background_script_local") as start_process:
        result = api_social.start_channels_scheduler()
    assert result["success"] is True
    assert result["already_running"] is True
    pause_serial.assert_called_once()
    start_process.assert_not_called()


def test_exposure_ui_reports_already_running_instead_of_silent_click():
    source = (Path(__file__).parents[1] / "web" / "static" / "js" / "tabs" / "exposure.js").read_text(encoding="utf-8")
    html = (Path(__file__).parents[1] / "web" / "tabs" / "exposure.html").read_text(encoding="utf-8")
    assert "已在运行，无需重复启动" in source
    assert "视频号调度器启动失败：" in source
    assert 'id="btnStartChannelsPrimary"' in html
    assert 'id="independentExposurePanel" open' in html
