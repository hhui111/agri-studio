#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""曝光自动化：视频号历史筛选与日志路由回归测试。"""
from __future__ import annotations

import importlib.util
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
MOD_PATH = ROOT / "agri_studio.py"

spec = importlib.util.spec_from_file_location("agri_studio_under_test", MOD_PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)  # type: ignore[union-attr]


def assert_true(expr, msg):
    if not expr:
        raise AssertionError(msg)


def _post(client, payload):
    token_resp = client.get('/api/write_token', headers={'Origin': 'http://127.0.0.1:8899'}).get_json() or {}
    token = token_resp.get('token', '')
    body = {**payload, '_token': token}
    return client.post('/api', json=body, headers={'Origin': 'http://127.0.0.1:8899', 'X-Agri-Studio-Token': token})


def test_get_exposure_history_honors_platform_and_limit():
    douyin = [
        {"timestamp": 300, "account": "🎵 抖音1", "title": "抖音新", "asr_extracted": "否"},
        {"timestamp": 200, "account": "🎵 抖音2", "title": "抖音旧", "asr_extracted": "否"},
    ]
    channels = [
        {"timestamp": 250, "account": "💚 视频号1", "title": "视频号A", "asr_extracted": "否"},
        {"timestamp": 150, "account": "💚 视频号1", "title": "视频号B", "asr_extracted": "是", "asr_text": "这是一段超过三十字的真实音频全文ASR内容用于测试筛选稳定性。", "audio_asr_status": "audio_asr_extracted"},
        {"timestamp": 100, "account": "💚 视频号1", "title": "视频号C", "asr_extracted": "否"},
    ]
    with mock.patch.object(mod, "_douyin_exposure_records", return_value=douyin), \
         mock.patch.object(mod, "_channels_exposure_records", return_value=channels):
        client = mod.app.test_client()
        resp = _post(client, {"action": "get_exposure_history", "platform": "wechat", "limit": 2})
        data = resp.get_json()
    assert_true(resp.status_code == 200, "API 必须返回 200")
    assert_true(data.get("success") is True, "get_exposure_history 应成功")
    assert_true(data.get("limit") == 2, "必须尊重前端传入 limit")
    assert_true(data.get("total") == 3, "total 应为筛选后的视频号总数")
    records = data.get("records") or []
    assert_true(len(records) == 2, "返回记录数应受 limit 限制")
    assert_true(all("视频号" in r.get("account", "") for r in records), "platform=wechat 时不得混入抖音记录")
    assert_true([r.get("title") for r in records] == ["视频号A", "视频号B"], "视频号记录应按 timestamp 倒序返回")


def test_get_exposure_history_all_platform_defaults_to_combined_latest_30():
    douyin = [{"timestamp": ts, "account": "🎵 抖音1", "title": f"抖音{ts}", "asr_extracted": "否"} for ts in range(100, 125)]
    channels = [{"timestamp": ts, "account": "💚 视频号1", "title": f"视频号{ts}", "asr_extracted": "否"} for ts in range(200, 220)]
    with mock.patch.object(mod, "_douyin_exposure_records", return_value=douyin), \
         mock.patch.object(mod, "_channels_exposure_records", return_value=channels):
        client = mod.app.test_client()
        resp = _post(client, {"action": "get_exposure_history", "platform": "all", "limit": 80})
        data = resp.get_json()
    assert_true(resp.status_code == 200, "API 必须返回 200")
    assert_true(data.get("success") is True, "get_exposure_history all 应成功")
    assert_true(data.get("platform") == "all", "platform=all 应保持全平台口径")
    assert_true(data.get("limit") == 30, "全平台曝光历史必须强制最近30条，不受前端旧 limit=80 影响")
    assert_true(data.get("total") == 45, "total 应是抖音+视频号合并后的总数")
    records = data.get("records") or []
    assert_true(len(records) == 30, "全平台返回记录必须只有最近30条")
    timestamps = [r.get("timestamp") for r in records]
    assert_true(timestamps == sorted(timestamps, reverse=True), "全平台记录必须合并后按 timestamp 倒序")
    assert_true(any("抖音" in r.get("account", "") for r in records), "最近30条应支持混合抖音记录")
    assert_true(any("视频号" in r.get("account", "") for r in records), "最近30条应支持混合视频号记录")


def test_exposure_frontend_requests_and_renders_only_latest_30():
    src = (ROOT / "web/static/js/tabs/exposure.js").read_text(encoding="utf-8")
    assert_true("limit: 30" in src, "曝光历史前端请求必须是最近30条")
    assert_true(".slice(0, 30)" in src, "前端渲染也必须做30条保险截断")
    html = (ROOT / "web/tabs/exposure.html").read_text(encoding="utf-8")
    assert_true("曝光历史记录（抖音+视频号最近30条）" in html, "页面标题必须明确抖音和视频号一起总数最近30条")


def test_get_exposure_logs_accepts_type_alias_and_lines():
    calls = []

    def fake_tail(path, lines=220):
        calls.append((Path(path), lines))
        return f"TAIL:{Path(path).name}:{lines}"

    with mock.patch.object(mod, "_exposure_tail", side_effect=fake_tail):
        client = mod.app.test_client()
        resp = _post(client, {"action": "get_exposure_logs", "type": "exposure_wechat", "lines": 20})
        data = resp.get_json()
    assert_true(resp.status_code == 200, "日志 API 必须返回 200")
    assert_true(data.get("success") is True, "get_exposure_logs 应成功")
    assert_true(calls, "必须调用 _exposure_tail")
    called_path, called_lines = calls[0]
    assert_true(called_path == mod.CHANNELS_EXPOSURE_LOG, "type=exposure_wechat 必须路由到视频号日志")
    assert_true(called_lines == 20, "必须尊重 lines 参数，便于页面查看最近日志")
    assert_true("wechat_channels.log" in data.get("path", ""), "返回 path 应是真实视频号日志路径")
    assert_true(data.get("logs") == "TAIL:wechat_channels.log:20", "返回日志内容应来自视频号日志")


def main():
    test_get_exposure_history_honors_platform_and_limit()
    test_get_exposure_history_all_platform_defaults_to_combined_latest_30()
    test_exposure_frontend_requests_and_renders_only_latest_30()
    test_get_exposure_logs_accepts_type_alias_and_lines()
    print("OK: exposure wechat routing regressions passed")


if __name__ == "__main__":
    main()
