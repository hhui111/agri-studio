#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Minimal P0 regression checks for matrix publish backend."""
import importlib
import tempfile
import types
from pathlib import Path
from unittest import mock
from PIL import Image

import api_matrix_publish


def _assert(cond, msg):
    if not cond:
        raise AssertionError(msg)


def test_account_tokens_filtered():
    with tempfile.TemporaryDirectory() as td:
        data_dir = Path(td) / "data"
        accounts_file = data_dir / "accounts.json"
        materials_file = data_dir / "materials.json"
        tasks_file = data_dir / "tasks.json"
        log_file = data_dir / "publish.log"
        with mock.patch.object(api_matrix_publish, "DATA_DIR", data_dir), \
             mock.patch.object(api_matrix_publish, "ACCOUNTS_FILE", accounts_file), \
             mock.patch.object(api_matrix_publish, "MATERIALS_FILE", materials_file), \
             mock.patch.object(api_matrix_publish, "TASKS_FILE", tasks_file), \
             mock.patch.object(api_matrix_publish, "LOG_FILE", log_file):
            added = api_matrix_publish.add_account("douyin", "测试账号")
            _assert(added["success"], "add_account failed")
            _assert("access_token" not in added["account"], "add_account leaked access_token")
            marked = api_matrix_publish.mark_authorized(added["account"]["id"], token="SECRET_TOKEN")
            _assert(marked["success"], "mark_authorized failed")
            _assert("access_token" not in marked["account"], "mark_authorized leaked access_token")
            _assert(marked["account"].get("has_official_publish_token") is True, "public account should expose token availability boolean")
            state = api_matrix_publish.list_state()
            _assert(state["accounts"], "state missing accounts")
            _assert("access_token" not in state["accounts"][0], "list_state leaked access_token")
            _assert("refresh_token" not in state["accounts"][0], "list_state leaked refresh_token")
            _assert(state["accounts"][0].get("has_official_publish_token") is True, "state should expose has_official_publish_token")
            raw = accounts_file.read_text(encoding="utf-8")
            _assert("SECRET_TOKEN" in raw, "token should still be persisted server-side")


def test_generate_fast_mix_validation():
    with tempfile.TemporaryDirectory() as td:
        img = Path(td) / "素材.jpg"
        Image.new("RGB", (16, 16), (50, 120, 70)).save(img)
        valid_items = [{"path": str(img), "selected": True, "tag": "A"}]
        base = {"material_items": valid_items}
        cases = [
            ({"rows": []}, "标题/文案"),
            ({"rows": [{"title": "", "copywriting": "有效文案内容"}]}, "标题不能为空"),
            ({"rows": [{"title": "标题", "copywriting": ""}]}, "文案/配音字幕不能为空"),
            ({"rows": [{"title": "标题", "copywriting": "有效文案内容", "material_tag": "无匹配"}]}, "没有匹配素材"),
            ({"rows": [{"title": "标题", "copywriting": "有效文案内容"}], "material_items": []}, "有效素材"),
            ({"rows": [{"title": "标题", "copywriting": "有效文案内容"}], "schedule": True, "account_ids": [], "publish_time": ""}, "至少选择一个发布账号"),
            ({"rows": [{"title": "标题", "copywriting": "有效文案内容"}], "schedule": True, "account_ids": ["x"], "publish_time": "2000-01-01 00:00:00"}, "晚于当前时间"),
        ]
        for kwargs, expected in cases:
            args = dict(base)
            args.update(kwargs)
            res = api_matrix_publish.generate_fast_mix(
                rows=args.get("rows", []),
                material_items=args.get("material_items"),
                schedule=bool(args.get("schedule", False)),
                account_ids=args.get("account_ids"),
                publish_time=str(args.get("publish_time", "")),
            )
            _assert(not res.get("success"), f"case should fail: {kwargs}")
            _assert(expected in res.get("error", ""), f"expected {expected!r}, got {res}")


def test_frontend_no_raw_token_dependency_or_inline_result_open():
    js = (Path(__file__).parent.parent / "web" / "static" / "js" / "tabs" / "matrix_publish.js").read_text(encoding="utf-8")
    _assert("a.access_token" not in js, "frontend must not depend on raw access_token")
    result_fn = js[js.index("function fastMixRenderResults"):js.index("function fastMixRenderTasks")]
    _assert("onclick=\"api('open_folder'" not in result_fn, "result open action should not inline path into onclick JS")
    _assert("data-result-index" in result_fn, "result cards should bind open action by data-result-index")


def test_open_path_security_helper():
    # Import after env setup; scheduler thread is already daemon and harmless for this pure helper check.
    flask_stub = types.SimpleNamespace(
        Flask=lambda *a, **k: types.SimpleNamespace(
            config={},
            after_request=lambda f: f,
            route=lambda *ra, **rk: (lambda f: f),
            run=lambda *a, **k: None,
        ),
        request=types.SimpleNamespace(args={}, get_json=lambda: {}),
        jsonify=lambda x=None, **k: x if x is not None else k,
        render_template=lambda *a, **k: "",
        send_from_directory=lambda *a, **k: "",
        Response=lambda *a, **k: "",
        send_file=lambda *a, **k: "",
    )
    cors_stub = types.SimpleNamespace(CORS=lambda *a, **k: None)
    dotenv_stub = types.SimpleNamespace(load_dotenv=lambda *a, **k: None)
    with mock.patch.dict("sys.modules", {"flask": flask_stub, "flask_cors": cors_stub, "dotenv": dotenv_stub}):
        agri_studio = importlib.import_module("agri_studio")
    bad_target, bad_msg = agri_studio.resolve_safe_open_target("/etc/passwd")
    _assert(bad_target is None, "unsafe /etc/passwd should be blocked")
    _assert("允许访问范围" in bad_msg, f"unexpected unsafe message: {bad_msg}")

    safe_dir = Path.home() / "Downloads"
    safe_target, safe_msg = agri_studio.resolve_safe_open_target(str(safe_dir / "no_such_file.mp4"))
    _assert(safe_target == safe_dir.resolve(strict=False), f"expected safe parent, got {safe_target}, msg={safe_msg}")


def test_only_ai_speed_template_is_exposed():
    state = api_matrix_publish.list_state()
    _assert(list(state.get("templates", {}).keys()) == ["ai_speed"], f"only ai_speed template should remain: {state.get('templates')}")
    js = (Path(__file__).parent.parent / "web" / "static" / "js" / "tabs" / "matrix_publish.js").read_text(encoding="utf-8")
    html = (Path(__file__).parent.parent / "web" / "tabs" / "ai_fast_mix.html").read_text(encoding="utf-8")
    _assert('[["ai_speed", aiSpeedTemplate]]' in js, "frontend safety guard should still force AI speed template")
    _assert('id="fastMixTemplates"' not in html, "剪辑模板模块应移除，不再单独占位")
    _assert("转场特效库（AI 极速混剪：随机镜头 + Juzhen 转场池 + 自动字幕配音 + BGM 混音）" in html, "AI 极速混剪备注应以括号显示在转场特效库标题后")
    _assert("50 种剪映常用转场" in html, "转场库应按真实库数量显示 50 种")
    _assert("剪辑模板" not in html, "页面不应再显示剪辑模板模块标题")
    _assert("AI 多场景混剪" not in js and "图文剪辑" not in js and "口播混剪" not in js, "removed template labels must not be in frontend")


def main():
    test_account_tokens_filtered()
    test_generate_fast_mix_validation()
    test_frontend_no_raw_token_dependency_or_inline_result_open()
    test_open_path_security_helper()
    test_only_ai_speed_template_is_exposed()
    print("OK: matrix publish P0 regression checks passed")


if __name__ == "__main__":
    main()
