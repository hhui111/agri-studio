"""h-aa6737c3：交接唤醒的 provider 存在性校验与会话映射。

不连 3080、不发消息：用假客户端替身，只验三件事——
1. 会话绑着 settings.yaml 里没有的 provider 时，结果记为 skipped_provider 而不是 failed；
2. 提醒计数不推进，等改绑后还能再发；
3. settings.yaml 读不到时不拦（避免把配置缺失误判成绑定失效）。
"""
import json
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import handoff_wake  # noqa: E402
import service_plane  # noqa: E402


def _session(session_id, provider, running=False):
    return {
        "sessionId": session_id,
        "running": running,
        "projections": {"values": {"modelSelection": {"next": {"provider": provider, "model": "m"}}}},
    }


class FakeClient:
    """只记录发送，不碰网络。"""

    def __init__(self, sessions):
        self._sessions = sessions
        self.sent = []

    def sessions(self):
        return {item["sessionId"]: item for item in self._sessions}

    def send(self, session_id, text, rid):
        self.sent.append((session_id, text, rid))


@pytest.fixture
def bench(tmp_path, monkeypatch):
    settings = tmp_path / "settings.yaml"
    settings.write_text(
        "llm-pi-ai:\n"
        "  providers:\n"
        "    workbuddy2api:\n"
        "      displayName: W\n"
        "    hermes-pool:\n"
        "      displayName: H\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(handoff_wake, "SETTINGS_FILE", settings)
    monkeypatch.setattr(service_plane, "_root", lambda: tmp_path)
    # 默认配置的 owners 不含 jack，本测试要跑 jack，先把配置落成含 jack 的。
    (tmp_path / "handoff_wake_config.json").write_text(
        json.dumps({**handoff_wake.DEFAULT_CONFIG, "owners": ["jack"]}, ensure_ascii=False),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        service_plane,
        "wake_view",
        lambda: {"bots": [{
            "owner": "jack",
            "count": 1,
            "tickets": [{"id": "h-test-1", "status": "待办", "claimed": False, "goal": "测试用单"}],
        }]},
    )
    return tmp_path


def _run(monkeypatch, bench, sessions):
    client = FakeClient(sessions)
    monkeypatch.setattr(handoff_wake, "SESSIONS", {"jack": "s-jack"})
    plan = handoff_wake.run(client_factory=lambda: client, only="jack")
    log_path = bench / "handoff_wake.log.jsonl"
    logged = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    state = json.loads((bench / "handoff_wake_state.json").read_text(encoding="utf-8")) if (
        bench / "handoff_wake_state.json"
    ).exists() else {}
    return plan, logged, state, client


def test_missing_provider_is_skipped_not_failed(bench, monkeypatch):
    plan, logged, state, client = _run(monkeypatch, bench, [_session("s-jack", "cliproxyapi")])
    assert plan[0]["result"] == "skipped_provider"
    assert plan[0]["provider"] == "cliproxyapi"
    assert client.sent == []
    assert [row["result"] for row in logged] == ["skipped_provider"]
    assert not [row for row in logged if row["result"] == "failed"]


def test_skipped_does_not_advance_wake_counter(bench, monkeypatch):
    _plan, _logged, state, _client = _run(monkeypatch, bench, [_session("s-jack", "cliproxyapi")])
    assert state.get("tickets", {}).get("h-test-1", {}).get("wakes", 0) == 0
    assert "jack" not in state.get("bots", {})


def test_known_provider_still_sends(bench, monkeypatch):
    plan, logged, state, client = _run(monkeypatch, bench, [_session("s-jack", "workbuddy2api")])
    assert plan[0]["result"] == "sent"
    assert len(client.sent) == 1
    assert client.sent[0][0] == "s-jack"
    assert state["tickets"]["h-test-1"]["wakes"] == 1
    assert [row["result"] for row in logged] == ["sent"]


def test_unreadable_settings_does_not_block(bench, monkeypatch):
    monkeypatch.setattr(handoff_wake, "SETTINGS_FILE", bench / "不存在.yaml")
    plan, _logged, _state, client = _run(monkeypatch, bench, [_session("s-jack", "whatever")])
    assert plan[0]["result"] == "sent"
    assert len(client.sent) == 1


def test_running_session_still_reported_busy(bench, monkeypatch):
    plan, _logged, _state, client = _run(monkeypatch, bench, [_session("s-jack", "workbuddy2api", running=True)])
    assert plan[0]["result"] == "busy"
    assert client.sent == []


def test_missing_session_reported(bench, monkeypatch):
    plan, _logged, _state, client = _run(monkeypatch, bench, [])
    assert plan[0]["result"] == "no_session"
    assert client.sent == []


def test_jack_mapping_points_to_current_session():
    """映射不能指回旧会话 session-agent-16-lao-w（绑着已删除的 cliproxyapi）。"""
    assert handoff_wake.SESSIONS["jack"] != "session-agent-16-lao-w"
    assert handoff_wake.SESSIONS["jack"].startswith("session-")


def test_configured_providers_reads_yaml_block(bench, monkeypatch):
    monkeypatch.setattr(handoff_wake, "SETTINGS_FILE", bench / "settings.yaml")
    assert handoff_wake.configured_providers() == {"workbuddy2api", "hermes-pool"}
