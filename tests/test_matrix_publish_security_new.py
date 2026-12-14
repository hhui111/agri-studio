#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Security/UX regression checks for AI matrix fast mix publishing."""
import json
import os
import base64
import tempfile
import urllib.parse
from pathlib import Path
from unittest import mock

import api_matrix_publish


def _assert(cond, msg):
    if not cond:
        raise AssertionError(msg)


def _patch_storage(tmpdir):
    data_dir = Path(tmpdir) / "data"
    return mock.patch.multiple(
        api_matrix_publish,
        DATA_DIR=data_dir,
        ACCOUNTS_FILE=data_dir / "accounts.json",
        MATERIALS_FILE=data_dir / "materials.json",
        TASKS_FILE=data_dir / "publish_tasks.json",
        LOG_FILE=data_dir / "publish.log",
        OAUTH_STATES_FILE=data_dir / "oauth_states.json",
        MEDIA_REGISTRY_FILE=data_dir / "media_registry.json",
        OUTPUT_ROOT=data_dir / "outputs",
    )


def test_oauth_state_is_random_nonce_not_account_id():
    with tempfile.TemporaryDirectory() as td, _patch_storage(td), \
         mock.patch.dict(os.environ, {"DOUYIN_CLIENT_KEY": "client-key", "DOUYIN_CLIENT_SECRET": "client-secret"}, clear=False), \
         mock.patch("subprocess.Popen"):
        added = api_matrix_publish.add_account("douyin", "测试账号")
        account_id = added["account"]["id"]
        res = api_matrix_publish.start_authorization(account_id, "publish")
        _assert(res["success"], f"authorization should start: {res}")
        query = urllib.parse.parse_qs(urllib.parse.urlparse(res["auth_url"]).query)
        state = query.get("state", [""])[0]
        _assert(state and state != account_id, "OAuth state must be a random nonce, not the account id")
        states = json.loads((Path(td) / "data" / "oauth_states.json").read_text(encoding="utf-8"))
        _assert(state in states, "nonce state must be persisted for callback validation")
        _assert(states[state]["account_id"] == account_id, "state must map back to the account id")
        _assert(states[state]["auth_type"] == "publish", "state must remember auth_type")


def test_scan_material_folder_rejects_paths_outside_allowed_roots():
    with tempfile.TemporaryDirectory() as td, _patch_storage(td), \
         mock.patch.dict(os.environ, {"MATRIX_MATERIAL_ROOTS": str(Path(td) / "allowed")}, clear=False):
        outside = Path(td) / "outside"
        outside.mkdir()
        (outside / "a.jpg").write_bytes(b"fake")
        res = api_matrix_publish.scan_material_folder(str(outside))
        _assert(not res.get("success"), f"outside folder should be rejected: {res}")
        _assert("允许素材根目录" in res.get("error", ""), f"unexpected error: {res}")


def test_scan_material_folder_accepts_allowed_root_and_skips_symlink():
    with tempfile.TemporaryDirectory(dir=str(Path.home())) as td, _patch_storage(td), \
         mock.patch.dict(os.environ, {"MATRIX_MATERIAL_ROOTS": str(Path(td) / "allowed")}, clear=False):
        allowed = Path(td) / "allowed"
        allowed.mkdir()
        (allowed / "a.jpg").write_bytes(base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        ))
        outside = Path(td) / "outside"
        outside.mkdir()
        (outside / "secret.jpg").write_bytes(b"fake")
        try:
            (allowed / "link_secret.jpg").symlink_to(outside / "secret.jpg")
        except OSError:
            pass
        res = api_matrix_publish.scan_material_folder(str(allowed))
        _assert(res.get("success"), f"allowed folder should scan: {res}")
        paths = [item["path"] for item in res["materials"]["items"]]
        _assert(str((allowed / "a.jpg").resolve(strict=False)) in paths, "regular media in allowed root should be scanned")
        _assert(all("secret.jpg" not in p for p in paths), "symlink target outside root must not be scanned")


def test_media_registry_returns_id_url_and_hides_absolute_path():
    with tempfile.TemporaryDirectory() as td, _patch_storage(td):
        media = Path(td) / "data" / "outputs" / "video.mp4"
        media.parent.mkdir(parents=True, exist_ok=True)
        media.write_bytes(b"fake")
        reg = api_matrix_publish.register_media_path(str(media), kind="video")
        _assert(reg["success"], f"media should register: {reg}")
        _assert(reg["media_id"], "media_id missing")
        _assert(reg["url"] == f"/media/{reg['media_id']}", f"bad media url: {reg}")
        _assert(str(media) not in reg["url"], "media URL must not expose absolute path")
        resolved = api_matrix_publish.resolve_media_id(reg["media_id"])
        _assert(resolved == media.resolve(strict=False), f"media id did not resolve back to file: {resolved}")


def test_frontend_uses_local_datetime_formatter_and_hides_result_paths():
    js = (Path(__file__).parent.parent / "web" / "static" / "js" / "tabs" / "matrix_publish.js").read_text(encoding="utf-8")
    _assert("formatLocalDatetimeInput" in js, "frontend must format datetime-local using local time, not UTC ISO")
    _assert("toISOString().slice(0, 16)" not in js, "datetime-local must not use UTC toISOString")
    result_fn = js[js.index("function fastMixRenderResults"):js.index("function fastMixRenderTasks")]
    _assert("r.video_path" not in result_fn or "escapeHtml(r.video_path)" not in result_fn, "result cards must not display absolute video_path")
    _assert("复制文案" in result_fn and "复制标题" in result_fn, "result cards should expose manual publishing actions")


def main():
    test_oauth_state_is_random_nonce_not_account_id()
    test_scan_material_folder_rejects_paths_outside_allowed_roots()
    test_scan_material_folder_accepts_allowed_root_and_skips_symlink()
    test_media_registry_returns_id_url_and_hides_absolute_path()
    test_frontend_uses_local_datetime_formatter_and_hides_result_paths()
    print("OK: new matrix publish security regressions passed")


if __name__ == "__main__":
    main()
