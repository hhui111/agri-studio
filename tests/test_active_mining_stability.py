import importlib
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
MODULE_DIR = ROOT.parent / "active_mining"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(MODULE_DIR) not in sys.path:
    sys.path.insert(0, str(MODULE_DIR))

import api_active_mining


@pytest.fixture()
def isolated_api(tmp_path, monkeypatch):
    monkeypatch.setattr(api_active_mining, "WORK_DIR", tmp_path)
    monkeypatch.setattr(api_active_mining, "STATS_FILE", tmp_path / "stats.json")
    monkeypatch.setattr(api_active_mining, "STOP_FILE", tmp_path / "STOP")
    monkeypatch.setattr(api_active_mining, "LOG_FILE", tmp_path / "runtime.log")
    api_active_mining.active_mining_state.update(
        {"douyin_pid": None, "wechat_pid": None, "last_error": ""}
    )
    return api_active_mining


def test_stats_marks_stale_heartbeat_and_exposes_account_status(isolated_api, monkeypatch):
    stale = (datetime.now() - timedelta(minutes=5)).isoformat(timespec="seconds")
    isolated_api.STATS_FILE.write_text(
        json.dumps(
            {
                "comments": 7,
                "douyin_running": True,
                "wechat_running": False,
                "douyin_accounts": {
                    "1": {"pid": 123, "heartbeat_at": stale, "message": "cycle=1"}
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(isolated_api, "_pgrep", lambda pattern: [123] if "douyin" in pattern else [])
    monkeypatch.setattr(isolated_api, "_pid_alive", lambda pid: int(pid or 0) == 123)

    stats = isolated_api.get_active_mining_stats({})["stats"]

    assert stats["health"] == "degraded"
    assert stats["comments"] == 7
    assert stats["counts_source"] == "session"
    assert stats["douyin_accounts"]["1"]["stale"] is True
    assert stats["douyin_accounts"]["1"]["running"] is True


def _write_leads(isolated_api, rows):
    path = isolated_api.WORK_DIR / "leads.jsonl"
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def test_stopped_zero_counters_show_ledger_history(isolated_api, monkeypatch):
    isolated_api.STATS_FILE.write_text(
        json.dumps(
            {
                "comments": 0,
                "dms": 0,
                "leads": 0,
                "skipped": 0,
                "douyin_running": False,
                "wechat_running": False,
                "last_message": "已停止",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(isolated_api, "_pgrep", lambda pattern: [])
    monkeypatch.setattr(isolated_api, "_pid_alive", lambda pid: False)
    _write_leads(
        isolated_api,
        [
            {"comment": "想租", "dm_status": "pending", "status": "new"},
            {"comment": "多少钱", "dm_status": "dry_run", "status": "new"},
            {"comment": "", "dm_status": "sent", "status": "new"},
            {"comment": "同行", "dm_status": "skipped", "status": "new"},
            {"comment": "跳过", "dm_status": "pending", "status": "skipped"},
        ],
    )

    stats = isolated_api.get_active_mining_stats({})["stats"]

    assert stats["health"] == "stopped"
    assert stats["counts_source"] == "ledger"
    assert stats["leads"] == 5
    assert stats["dms"] == 1
    assert stats["skipped"] == 2
    assert stats["comments"] == 4


def test_running_zero_counters_stay_on_session(isolated_api, monkeypatch):
    isolated_api.STATS_FILE.write_text(
        json.dumps({"comments": 0, "dms": 0, "leads": 0, "skipped": 0, "douyin_running": True}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        isolated_api,
        "_pgrep",
        lambda pattern: [9] if "client_douyin" in pattern else [],
    )
    monkeypatch.setattr(isolated_api, "_pid_alive", lambda pid: int(pid or 0) == 9)
    _write_leads(isolated_api, [{"comment": "想租", "dm_status": "pending", "status": "new"}])

    stats = isolated_api.get_active_mining_stats({})["stats"]

    assert stats["health"] == "running"
    assert stats["counts_source"] == "session"
    assert stats["leads"] == 0
    assert stats["comments"] == 0


def test_stop_terminates_only_discovered_client_pids(isolated_api, monkeypatch):
    calls = []
    isolated_api.active_mining_state.update({"douyin_pid": 111, "wechat_pid": 222})
    monkeypatch.setattr(
        isolated_api,
        "_discover_client_pids",
        lambda: {"douyin": [111], "wechat": [222]},
    )
    monkeypatch.setattr(isolated_api, "_terminate_pid", lambda pid, timeout=2.0: calls.append(pid) or True)

    result = isolated_api.stop_active_mining({})

    assert result["success"] is True
    assert calls == [111, 222]


def test_title_and_asr_sources_are_not_eligible_for_outreach():
    runner = importlib.import_module("runner")

    assert runner.is_outreach_eligible({"source": "scraped_title"}) is False
    assert runner.is_outreach_eligible({"source": "channels_dedup"}) is False
    assert runner.is_outreach_eligible({"source": "scraped_videos", "nickname": "张三"}) is True
    assert runner.is_outreach_eligible({"source": "browser_comment", "nickname": "李四"}) is True


def test_runtime_config_clamps_limits(tmp_path, monkeypatch):
    runtime_config = importlib.import_module("runtime_config")
    monkeypatch.setattr(runtime_config, "CONFIG_FILE", tmp_path / "runtime_config.json")
    monkeypatch.setattr(runtime_config, "WORK_DIR", tmp_path)

    cfg = runtime_config.save_runtime_config(
        {"max_per_cycle": 9999, "cycle_sleep_sec": -1, "max_dm_per_cycle": 999}
    )

    assert cfg["max_per_cycle"] == 200
    assert cfg["cycle_sleep_sec"] == 10
    assert cfg["max_dm_per_cycle"] == 30
