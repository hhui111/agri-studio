"""h-2f4af7df：统筹水闸三项缺陷的隔离回归测试。

三块：
1. 配置变更审计 save_config 写审计、读审计、旧值→新值、调用方；
2. 旧告警按文件修改时间自动归档到 resolved/；
3. 停摆卡片携带 autoheal_action，自愈不改 enabled。

全部用 tmp_path，不碰真实 config.json、不碰真实告警目录。
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT)]

import api_content_loop as loop  # noqa: E402


@pytest.fixture
def cfg_env(tmp_path, monkeypatch):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps(loop.DEFAULT_CONFIG, ensure_ascii=False), encoding="utf-8")
    audit = tmp_path / "config_audit.jsonl"
    monkeypatch.setattr(loop, "CONFIG_FILE", cfg)
    monkeypatch.setattr(loop, "CONFIG_AUDIT_FILE", audit)
    # 生产配置指向临时文件之外的一个固定路径，模拟「这次改的不是生产」
    monkeypatch.setattr(loop, "PRODUCTION_CONFIG_FILE", tmp_path / "prod" / "config.json")
    return {"cfg": cfg, "audit": audit}


@pytest.fixture
def prod_env(tmp_path, monkeypatch):
    """生产场景：CONFIG_FILE 与 PRODUCTION_CONFIG_FILE 指向同一个文件。

    这个文件本身仍在 tmp_path 里，测的是「判定为生产」后的拦截逻辑，
    绝不会碰真实的 data/content_loop/config.json。
    """
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({**loop.DEFAULT_CONFIG, "enabled": True}, ensure_ascii=False), encoding="utf-8")
    audit = tmp_path / "config_audit.jsonl"
    monkeypatch.setattr(loop, "CONFIG_FILE", cfg)
    monkeypatch.setattr(loop, "CONFIG_AUDIT_FILE", audit)
    monkeypatch.setattr(loop, "PRODUCTION_CONFIG_FILE", cfg)
    return {"cfg": cfg, "audit": audit}


def test_save_config_writes_audit(cfg_env):
    r1 = loop.save_config({"enabled": False}, caller="tester", source="127.0.0.1")
    r2 = loop.save_config({"enabled": True}, caller="tester", source="127.0.0.1")
    assert r1["audit"]["changes"]["enabled"] == {"from": True, "to": False}
    assert r1["audit"]["stops_production"] is True
    assert r2["audit"]["stops_production"] is False
    rows = loop.read_config_audit()
    assert len(rows) == 2
    assert rows[0]["changes"]["enabled"]["to"] is True
    assert rows[1]["changes"]["enabled"]["to"] is False
    for row in rows:
        assert row["caller"] == "tester"
        assert row["source"] == "127.0.0.1"
        assert row["at"]


def test_no_change_no_audit(cfg_env):
    loop.save_config({"daily_start_time": loop.load_config()["daily_start_time"]}, caller="tester")
    assert not cfg_env["audit"].exists()


def test_read_audit_missing_file(cfg_env):
    assert loop.read_config_audit() == []


def test_archive_stale_alerts(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("agri_studio_under_test", ROOT / "agri_studio.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["agri_studio_under_test"] = mod
    spec.loader.exec_module(mod)

    alerts = tmp_path / "alerts"
    alerts.mkdir()
    old = alerts / "old.txt"
    old.write_text("⚠️ 旧告警", encoding="utf-8")
    import os
    import time

    four_days_ago = time.time() - 4 * 86400
    os.utime(old, (four_days_ago, four_days_ago))
    fresh = alerts / "fresh.txt"
    fresh.write_text("⚠️ 新告警", encoding="utf-8")

    moved = mod._archive_stale_alerts(alerts, max_age_hours=72)
    assert moved == 1
    assert not old.exists()
    assert (alerts / "resolved" / "old.txt").exists()
    assert fresh.exists()


def test_autoheal_does_not_touch_enabled(cfg_env):
    from pathlib import Path as P

    cfg_env["cfg"].write_text(json.dumps({**loop.DEFAULT_CONFIG, "enabled": False}, ensure_ascii=False), encoding="utf-8")
    before = loop.load_config()["enabled"]
    loop.check_and_autoheal_scheduler()
    after = loop.load_config()["enabled"]
    assert before == after is False


def test_card_carries_autoheal_action():
    src = (ROOT / "agri_studio.py").read_text(encoding="utf-8")
    assert '"autoheal_action": "content_loop_autoheal"' in src


def test_frontend_calls_autoheal():
    js = (ROOT / "web/static/js/tabs/daily_ops.js").read_text(encoding="utf-8")
    assert "api(item.autoheal_action" in js
    assert "runDailyAutoheal" in js
    assert "showDailyAutohealResult" in js
    assert "item.autoheal_action" in js


# ===== 第 5、6 条：冒烟隔离与测试调用方拦截（2026-12-11 小芋退回补强） =====
def test_dry_run_does_not_touch_config_file(prod_env):
    """dry_run 只算不写：配置文件字节级不变，且返回里说明是演练。"""
    before_bytes = prod_env["cfg"].read_bytes()
    res = loop.save_config({"enabled": False}, caller="engineer-smoke", dry_run=True)
    assert res["success"] is True
    assert res["dry_run"] is True
    assert res["audit"]["dry_run"] is True
    assert prod_env["cfg"].read_bytes() == before_bytes
    assert json.loads(prod_env["cfg"].read_text(encoding="utf-8"))["enabled"] is True
    # 演练也不写审计文件，避免污染真实审计流
    assert not prod_env["audit"].exists()


def test_config_path_writes_temp_file_not_production(prod_env, tmp_path):
    """config_path 指定临时文件：生产配置一个字节都不动，审计也不掺进生产流。"""
    prod_before = prod_env["cfg"].read_bytes()
    # 临时配置放在独立子目录，和生产配置/审计流彻底隔开
    smoke_dir = tmp_path / "smoke"
    smoke_dir.mkdir()
    temp_cfg = smoke_dir / "config.json"
    temp_cfg.write_text(json.dumps({**loop.DEFAULT_CONFIG, "enabled": True}, ensure_ascii=False), encoding="utf-8")

    res = loop.save_config({"enabled": False}, caller="engineer-smoke", config_path=temp_cfg)

    assert res["success"] is True
    assert res.get("blocked") is None
    assert res["isolated"] is True
    assert json.loads(temp_cfg.read_text(encoding="utf-8"))["enabled"] is False
    assert prod_env["cfg"].read_bytes() == prod_before
    assert json.loads(prod_env["cfg"].read_text(encoding="utf-8"))["enabled"] is True
    # 审计写到临时配置旁边，生产审计流一条都不加
    assert not prod_env["audit"].exists()
    assert (smoke_dir / "config_audit.jsonl").is_file()


def test_test_caller_cannot_stop_production(prod_env):
    """核心拦截：caller 像冒烟/测试且要关生产 → 直接拒绝，生产保持开。"""
    for caller in ("engineer-smoke", "e2e-test", "e2e-test2", "pytest", "冒烟测试"):
        res = loop.save_config({"enabled": False}, caller=caller, source="127.0.0.1")
        assert res["success"] is False, caller
        assert res["blocked"] is True, caller
        assert "不允许关闭生产内容调度器" in res["error"]
        assert json.loads(prod_env["cfg"].read_text(encoding="utf-8"))["enabled"] is True, caller
    # 被拦的尝试要留痕，便于事后追责
    rows = loop.read_config_audit()
    assert rows and all(r.get("blocked") is True for r in rows)
    assert {r["caller"] for r in rows} == {"engineer-smoke", "e2e-test", "e2e-test2", "pytest", "冒烟测试"}


def test_test_caller_allowed_for_non_stopping_changes(prod_env):
    """测试身份改「不关生产」的字段照常允许，别把正常冒烟也堵死。"""
    res = loop.save_config({"daily_start_time": "09:15"}, caller="e2e-test")
    assert res["success"] is True
    assert json.loads(prod_env["cfg"].read_text(encoding="utf-8"))["daily_start_time"] == "09:15"


def test_real_caller_can_stop_production(prod_env):
    """真人调用方（studio-ui）关生产照常允许 —— 拦截只针对测试身份。"""
    res = loop.save_config({"enabled": False}, caller="studio-ui", source="127.0.0.1")
    assert res["success"] is True
    assert res["audit"]["stops_production"] is True
    assert json.loads(prod_env["cfg"].read_text(encoding="utf-8"))["enabled"] is False


def test_production_config_untouched_by_whole_test_run():
    """兜底：跑完这套测试，真实生产配置文件必须还是开着的。"""
    real = loop.PRODUCTION_CONFIG_FILE
    if Path(real).is_file():
        assert json.loads(Path(real).read_text(encoding="utf-8")).get("enabled") is True
