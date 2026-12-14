import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import api_content_loop
import agri_studio
from audit import recovery


def test_compose_timeout_auto_archive():
    """测试合成超时（超过阈值）时，看门狗自动将未交付账号标记失败并收尾归档"""
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        old_time = (datetime.now() - timedelta(seconds=2000)).strftime("%Y-%m-%d %H:%M:%S")
        test_state = {
            "cycle_id": "test_timeout_cycle",
            "cycle_date": api_content_loop._today(),
            "status": "composing",
            "stage": "compose",
            "started_at": old_time,
            "updated_at": old_time,
            "accounts": [
                {"account_key": "douyin_1", "status": "producing", "title": "测试账号1"},
                {"account_key": "wechat_1", "status": "producing", "title": "测试账号2"},
            ],
            "mix_job_ids": [],
        }
        with patch("api_content_loop.DATA_DIR", root), \
             patch("api_content_loop.CONFIG_FILE", root / "config.json"), \
             patch("api_content_loop.STATE_FILE", root / "state.json"), \
             patch("api_content_loop.ARCHIVE_DIR", root / "archives"), \
             patch("api_content_loop._load_state", return_value=test_state), \
             patch("api_content_loop.api_daily_ops.get_orchestration_runtime", return_value={"running": False, "thread_alive": False}), \
             patch("api_content_loop.api_matrix_publish.list_state", return_value={"mix_jobs": [], "tasks": []}):
            reconciled = api_content_loop.reconcile_state()
            assert reconciled["status"] == "failed"
            assert "超时" in reconciled["message"]
            assert reconciled["auto_finalized"] is True
            assert (root / "archives" / "test_timeout_cycle.json").exists()


def test_all_terminal_accounts_auto_finalizes_when_retries_exhausted():
    """测试所有账号合成失败且重试耗尽时，自动收尾归档而非陷入死锁"""
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        test_state = {
            "cycle_id": "test_exhausted_cycle",
            "cycle_date": api_content_loop._today(),
            "status": "composing",
            "stage": "compose",
            "started_at": api_content_loop._now(),
            "resume_attempts": 3,
            "accounts": [
                {"account_key": "douyin_1", "status": "failed", "status_text": "合成失败", "retryable": True},
                {"account_key": "wechat_1", "status": "failed", "status_text": "合成失败", "retryable": True},
            ],
            "mix_job_ids": [],
        }
        cfg = {
            "enabled": True,
            "resume_enabled": True,
            "resume_max_attempts": 3,
            "auto_publish_after_cycle": False,
        }
        with patch("api_content_loop.DATA_DIR", root), \
             patch("api_content_loop.CONFIG_FILE", root / "config.json"), \
             patch("api_content_loop.STATE_FILE", root / "state.json"), \
             patch("api_content_loop.ARCHIVE_DIR", root / "archives"), \
             patch("api_content_loop.load_config", return_value=cfg), \
             patch("api_content_loop._load_state", return_value=test_state), \
             patch("api_content_loop.api_daily_ops.get_orchestration_runtime", return_value={"running": False, "thread_alive": False}), \
             patch("api_content_loop.api_matrix_publish.list_state", return_value={"mix_jobs": [], "tasks": []}):
            reconciled = api_content_loop.reconcile_state()
            assert reconciled["status"] == "failed"
            assert reconciled["auto_finalized"] is True
            assert reconciled["cycle_closed"] is True
            assert "重试已耗尽并已自动归档自愈" in reconciled["message"]


def test_cross_day_stale_cycle_auto_resets_to_idle():
    """测试历史旧日期的失败/终态周期在看门狗巡检时自动归档并复位 state.json 为 idle"""
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        archives = root / "archives"
        archives.mkdir(parents=True, exist_ok=True)
        stale_state = {
            "cycle_id": "2026-11-11_133435",
            "cycle_date": "2026-11-11",
            "last_started_date": "2026-11-11",
            "status": "failed",
            "stage": "compose",
            "message": "2 个账号成片未生成或合成失败",
            "accounts": [],
        }
        state_file = root / "state.json"
        state_file.write_text(json.dumps(stale_state, ensure_ascii=False), encoding="utf-8")
        cfg_file = root / "config.json"
        cfg_file.write_text(json.dumps({"enabled": False}, ensure_ascii=False), encoding="utf-8")

        with patch("api_content_loop.DATA_DIR", root), \
             patch("api_content_loop.CONFIG_FILE", cfg_file), \
             patch("api_content_loop.STATE_FILE", state_file), \
             patch("api_content_loop.ARCHIVE_DIR", archives), \
             patch("api_content_loop.start_scheduler", lambda: None):
            res = api_content_loop.check_and_autoheal_scheduler()
            assert res["success"] is True
            # 跨天归档发生在 reconcile_state 内。看门狗不再把 enabled 改回 true，
            # 调度线程已在时 healed 可以为 false。
            assert res["enabled"] is False
            assert not any("enabled=True" in str(action) for action in res["actions"])
            saved_cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
            assert saved_cfg["enabled"] is False
            assert res["state"] == "idle"

            # 验证磁盘 state.json 已复位
            saved = json.loads(state_file.read_text(encoding="utf-8"))
            assert saved["status"] == "idle"
            assert saved["cycle_id"] is None
            # 验证旧周期已生成归档
            assert (archives / "2026-11-11_133435.json").exists()


def test_api_health_evaluates_content_scheduler_truthfully():
    """测试 /api/health 对 content_scheduler 的真实判定：enabled=false 或 status=failed 时 ok=False"""
    with patch("agri_studio.read_json_file") as mock_read:
        # 1. 模拟停摆死锁状态：enabled=false 且 status=failed
        mock_read.side_effect = lambda p: (
            {"status": "failed", "last_started_date": "2026-11-11"} if "state.json" in str(p)
            else ({"enabled": False} if "config.json" in str(p) else {})
        )
        resp = agri_studio.app.test_client().get("/api/health")
        data = resp.get_json()
        cs = data["checks"]["content_scheduler"]
        assert cs["ok"] is False
        assert cs["enabled"] is False
        assert cs["state"] == "failed"

        # 2. 模拟正常就绪状态：enabled=true 且 status=idle
        mock_read.side_effect = lambda p: (
            {"status": "idle", "last_started_date": "2026-11-28"} if "state.json" in str(p)
            else ({"enabled": True} if "config.json" in str(p) else {})
        )
        with patch("threading.enumerate", return_value=[type("T", (), {"name": "content-acquisition-daily-loop", "is_alive": lambda self: True})()]):
            resp2 = agri_studio.app.test_client().get("/api/health")
            data2 = resp2.get_json()
            cs2 = data2["checks"]["content_scheduler"]
            assert cs2["ok"] is True
            assert cs2["enabled"] is True
            assert cs2["state"] == "idle"


def test_recovery_agent_content_scheduler_self_heal():
    """测试 Recovery Agent 探测与自愈 content_scheduler"""
    with patch("audit.recovery._check_content_scheduler", return_value=(False, "调度器死锁")):
        chk = recovery.run_health_check()
        cs_chk = next(c for c in chk["checks"] if c["component"] == "content_scheduler")
        assert cs_chk["status"] == "unhealthy"

    with patch("api_content_loop.check_and_autoheal_scheduler", return_value={"success": True, "actions": ["恢复enabled=True", "复位state=idle"]}):
        heal_res = recovery.attempt_self_heal("content_scheduler")
        assert heal_res["success"] is True
        assert "复位state=idle" in heal_res["detail"]
