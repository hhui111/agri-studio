"""h-a27bcd79：写稿链真实降级与全挂告警的隔离测试。

不连真实网关、不写线上数据：全部用假的 _http_json 替身。
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT)]

import llm_router as router  # noqa: E402


def _cfg(chain=None):
    return {
        "chain": chain or ["cliapi", "local_pool", "ollama_cloud", "google_ai_studio"],
        "cliapi": {"base_url": "http://127.0.0.1:8317/v1", "api_keys": ["k"], "models": ["m-main"]},
        "local_pool": {"base_url": "http://127.0.0.1:18889/v1", "api_keys": ["k"], "models": ["m-pool"]},
        "ollama_cloud": {"endpoint": "https://ollama.com/api/chat", "api_keys": ["k"], "models": ["m-ollama"]},
        "google_ai_studio": {"endpoint": "https://generativelanguage.googleapis.com/v1beta/models/",
                              "api_keys": ["k"], "models": ["m-google"]},
    }


def _ok(data):
    return {"ok": True, "status": 200, "data": data}


def _fail(msg):
    return {"ok": False, "status": 0, "error": msg}


def test_cliapi_success_first_station(monkeypatch):
    monkeypatch.setattr(router, "load_providers", lambda: _cfg())
    monkeypatch.setattr(router, "_http_json", lambda *a, **k: _ok({"choices": [{"message": {"content": "正文"}}]}))
    res = router.complete_writing("测试")
    assert res["success"] is True
    assert res["provider"] == "cliapi"
    assert res["text"] == "正文"
    assert res["attempts"][0]["ok"] is True


def test_falls_back_to_local_pool(monkeypatch):
    monkeypatch.setattr(router, "load_providers", lambda: _cfg())
    calls = []

    def fake_http(url, payload, headers, timeout):
        calls.append(url)
        if "8317" in url:
            return _fail("Connection refused")
        return _ok({"choices": [{"message": {"content": "降级正文"}}]})

    monkeypatch.setattr(router, "_http_json", fake_http)
    res = router.complete_writing("测试")
    assert res["success"] is True
    assert res["provider"] == "local_pool"
    assert res["text"] == "降级正文"
    # 第一站失败、第二站成功，都记进 attempts
    assert res["attempts"][0]["provider"] == "cliapi" and res["attempts"][0]["ok"] is False
    assert res["attempts"][1]["provider"] == "local_pool" and res["attempts"][1]["ok"] is True


def test_all_down_returns_failure_with_attempts(monkeypatch):
    monkeypatch.setattr(router, "load_providers", lambda: _cfg())
    monkeypatch.setattr(router, "_http_json", lambda *a, **k: _fail("全挂"))
    res = router.complete_writing("测试")
    assert res["success"] is False
    assert res["text"] == ""
    assert len(res["attempts"]) >= 2
    for a in res["attempts"]:
        assert a["ok"] is False
        assert a["error"]


def test_chain_follows_config_order(monkeypatch):
    # 配置把 local_pool 放第一站，应优先尝试它
    monkeypatch.setattr(router, "load_providers", lambda: _cfg(["local_pool", "cliapi"]))
    monkeypatch.setattr(router, "_http_json", lambda *a, **k: _ok({"choices": [{"message": {"content": "池"}}]}))
    res = router.complete_writing("测试")
    assert res["provider"] == "local_pool"
    assert res["attempts"][0]["provider"] == "local_pool"


def test_unknown_provider_in_chain_recorded(monkeypatch):
    monkeypatch.setattr(router, "load_providers", lambda: _cfg(["unknown_xyz", "local_pool"]))
    monkeypatch.setattr(router, "_http_json", lambda *a, **k: _ok({"choices": [{"message": {"content": "池"}}]}))
    res = router.complete_writing("测试")
    assert res["success"] is True
    assert any(a["provider"] == "unknown_xyz" and a["ok"] is False for a in res["attempts"])


def test_json_mode_success(monkeypatch):
    monkeypatch.setattr(router, "load_providers", lambda: _cfg())
    monkeypatch.setattr(router, "_http_json", lambda *a, **k: _ok({"choices": [{"message": {"content": '{"a":1}'}}]}))
    res = router.complete_writing("测试", json_mode=True)
    assert res["success"] is True
    assert res["text"] == '{"a":1}'


def test_writing_chain_health_all_down(monkeypatch):
    import socket

    class FakeSock:
        def __enter__(self):
            raise OSError("不可达")
        def __exit__(self, *a):
            return False

    monkeypatch.setattr(router, "load_providers", lambda: _cfg(["cliapi"]))
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: FakeSock())
    h = router.writing_chain_health()
    assert h["all_down"] is True
    assert h["stations"][0]["provider"] == "cliapi"


def test_writing_chain_health_any_ok(monkeypatch):
    class FakeSock:
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    monkeypatch.setattr(router, "load_providers", lambda: _cfg(["cliapi", "local_pool"]))
    monkeypatch.setattr("socket.create_connection", lambda *a, **k: FakeSock())
    h = router.writing_chain_health()
    assert h["all_down"] is False
    assert all(s["reachable"] for s in h["stations"])
