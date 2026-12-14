#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P0 closure tests for matrix mix publishing safety and queue reliability."""
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import api_matrix_publish
from PIL import Image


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
        MIX_JOBS_FILE=data_dir / "mix_jobs.json",
        OUTPUT_ROOT=data_dir / "outputs",
    )


def _write_image(path):
    Image.new("RGB", (16, 16), (50, 120, 70)).save(path)


def test_scan_material_folder_filters_sensitive_files_and_reports_counts():
    with tempfile.TemporaryDirectory(dir=str(Path.home())) as td, _patch_storage(td), \
         mock.patch.dict('os.environ', {"MATRIX_MATERIAL_ROOTS": str(Path(td) / "allowed")}, clear=False):
        allowed = Path(td) / "allowed"
        allowed.mkdir()
        public = allowed / "field_display.jpg"
        sensitive = allowed / "身份证_chat_contract.jpg"
        _write_image(public)
        sensitive.write_bytes(b"secret")
        res = api_matrix_publish.scan_material_folder(str(allowed))
        _assert(res["success"], res)
        names = [i["name"] for i in res["materials"]["items"]]
        _assert("field_display.jpg" in names, names)
        _assert("身份证_chat_contract.jpg" not in names, names)
        _assert(res.get("sensitive_skipped", 0) >= 1, res)


def test_register_media_path_marks_and_rejects_sensitive_by_default():
    with tempfile.TemporaryDirectory() as td, _patch_storage(td):
        root = Path(td) / "data" / "outputs"
        root.mkdir(parents=True, exist_ok=True)
        sensitive = root / "合同_身份证.png"
        sensitive.write_bytes(b"fake")
        reg = api_matrix_publish.register_media_path(str(sensitive), kind="image")
        _assert(not reg.get("success"), f"sensitive media should not register public by default: {reg}")
        forced = api_matrix_publish.register_media_path(str(sensitive), kind="image", allow_sensitive=True)
        _assert(forced.get("success"), forced)
        item = api_matrix_publish._read_json(api_matrix_publish.MEDIA_REGISTRY_FILE, {})[forced["media_id"]]
        _assert(item.get("is_sensitive") is True and item.get("public_visible") is False, item)
        _assert(api_matrix_publish.resolve_media_id(forced["media_id"]) is None, "sensitive media must not resolve for public /media")
        _assert(api_matrix_publish.resolve_media_id(forced["media_id"], allow_sensitive=True) == sensitive.resolve(strict=False), "internal sensitive resolve should work only when explicit")


def test_create_publish_tasks_requires_registered_media_not_frontend_video_path():
    with tempfile.TemporaryDirectory() as td, _patch_storage(td):
        acc = api_matrix_publish.add_account("douyin", "测试号")["account"]
        api_matrix_publish.mark_authorized(acc["id"], "publish", token="real-token")
        raw = {"title": "非法路径", "video_path": "/etc/passwd", "description": "x"}
        res = api_matrix_publish.create_publish_tasks([acc["id"]], raw, "2099-01-01 00:00:00")
        _assert(not res.get("success"), f"raw video_path must be rejected: {res}")
        root = Path(td) / "data" / "outputs"
        root.mkdir(parents=True, exist_ok=True)
        video = root / "ok.mp4"
        video.write_bytes(b"fake")
        media = api_matrix_publish.register_media_path(str(video), kind="video")
        ok = api_matrix_publish.create_publish_tasks([acc["id"]], {"media_id": media["media_id"], "title": "合法视频", "description": "desc"}, "2099-01-01 00:00:00")
        _assert(ok.get("success"), ok)
        _assert(ok["tasks"][0]["video_path"] == str(video.resolve(strict=False)), ok)


def test_bgm_picker_rejects_outside_roots_and_sensitive_or_huge_files():
    with tempfile.TemporaryDirectory() as td, _patch_storage(td), \
         mock.patch.dict('os.environ', {"MATRIX_MATERIAL_ROOTS": str(Path(td) / "allowed")}, clear=False):
        allowed = Path(td) / "allowed"
        outside = Path(td) / "outside"
        allowed.mkdir(); outside.mkdir()
        (outside / "music.mp3").write_bytes(b"mp3")
        _assert(api_matrix_publish._pick_bgm(str(outside)) == "", "outside BGM dir must be rejected")
        (allowed / "聊天录音.mp3").write_bytes(b"mp3")
        _assert(api_matrix_publish._pick_bgm(str(allowed)) == "", "sensitive BGM filename must be skipped")
        good = allowed / "clean_bgm.mp3"
        good.write_bytes(b"mp3")
        _assert(api_matrix_publish._pick_bgm(str(allowed)).endswith("clean_bgm.mp3"), "allowed clean BGM should be selectable")


def test_publish_task_lease_prevents_double_running():
    with tempfile.TemporaryDirectory() as td, _patch_storage(td):
        acc = api_matrix_publish.add_account("douyin", "测试号")["account"]
        api_matrix_publish.mark_authorized(acc["id"], "publish", token="real-token")
        root = Path(td) / "data" / "outputs"
        root.mkdir(parents=True, exist_ok=True)
        video = root / "ok.mp4"; video.write_bytes(b"fake")
        media = api_matrix_publish.register_media_path(str(video), kind="video")
        api_matrix_publish.create_publish_tasks([acc["id"]], {"media_id": media["media_id"], "title": "视频"}, "2000-01-01 00:00:00")
        tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
        tasks[0]["status"] = "发布中"
        tasks[0]["lease_owner"] = "other-worker"
        tasks[0]["lease_until"] = (datetime.now() + timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M:%S")
        api_matrix_publish._write_json(api_matrix_publish.TASKS_FILE, tasks)
        res = api_matrix_publish.run_due_publish_tasks(force=True)
        updated = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])[0]
        _assert(updated["lease_owner"] == "other-worker", updated)
        _assert(updated["status"] == "发布中", updated)
        _assert(res.get("skipped_leased", 0) >= 1, res)


def test_stale_mix_jobs_marked_interrupted_on_startup_recovery():
    with tempfile.TemporaryDirectory() as td, _patch_storage(td):
        api_matrix_publish._write_json(api_matrix_publish.MIX_JOBS_FILE, {
            "job_old": {"id": "job_old", "status": "running", "updated_at": "2000-01-01 00:00:00", "message": "正在生成"}
        })
        res = api_matrix_publish.recover_stale_mix_jobs(max_age_seconds=1)
        job = api_matrix_publish.get_fast_mix_job("job_old")["job"]
        _assert(res.get("recovered") == 1, res)
        _assert(job["status"] == "interrupted", job)


def test_valid_material_items_filters_historical_sensitive_paths():
    with tempfile.TemporaryDirectory() as td, _patch_storage(td):
        root = Path(td) / "data" / "outputs"
        root.mkdir(parents=True, exist_ok=True)
        public = root / "field_public.jpg"; _write_image(public)
        sensitive = root / "合同_chat.jpg"; sensitive.write_bytes(b"fake")
        items = [
            {"path": str(public), "selected": True, "type": "image"},
            {"path": str(sensitive), "selected": True, "type": "image"},
        ]
        valid = api_matrix_publish._valid_material_items(items)
        paths = [v["path"] for v in valid]
        _assert(str(public) in paths, paths)
        _assert(str(sensitive) not in paths, paths)


def test_legacy_illegal_video_path_rejected_by_publish_task():
    with tempfile.TemporaryDirectory() as td, _patch_storage(td):
        acc = api_matrix_publish.add_account("douyin", "测试号")["account"]
        api_matrix_publish.mark_authorized(acc["id"], "publish", token="real-token")
        task = {
            "id": "pub_legacy",
            "account_id": acc["id"],
            "platform": "douyin",
            "video_path": "/etc/passwd",
            "publish_time": "2000-01-01 00:00:00",
            "status": "待发布",
        }
        api_matrix_publish._write_json(api_matrix_publish.TASKS_FILE, [task])
        res = api_matrix_publish.run_due_publish_tasks(force=True)
        updated = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])[0]
        _assert(updated["status"] == "发布失败", updated)
        _assert("media_id" in updated.get("message", "") or "非法" in updated.get("message", ""), updated)


def test_list_state_recovers_stale_mix_jobs():
    with tempfile.TemporaryDirectory() as td, _patch_storage(td):
        api_matrix_publish._write_json(api_matrix_publish.MIX_JOBS_FILE, {
            "job_old": {"id": "job_old", "status": "running", "updated_at": "2000-01-01 00:00:00", "message": "正在生成"}
        })
        state = api_matrix_publish.list_state()
        job = [j for j in state["mix_jobs"] if j["id"] == "job_old"][0]
        _assert(job["status"] == "interrupted", job)


def test_protected_forced_materials_do_not_borrow_from_other_rows():
    with tempfile.TemporaryDirectory() as td, _patch_storage(td):
        root = Path(td) / "data" / "outputs"
        root.mkdir(parents=True, exist_ok=True)
        forced = root / "ai_row_1.jpg"
        other = root / "ai_row_2.jpg"
        _write_image(forced)
        _write_image(other)
        items = [
            {"path": str(forced), "selected": True, "type": "image"},
            {"path": str(other), "selected": True, "type": "image"},
        ]
        row = {
            "title": "AI 二创",
            "copywriting": "测试文案",
            "raw": {"material_paths": [str(forced)], "requires_ai_media_review": True},
        }
        paths = api_matrix_publish._material_paths_for_row(items, row, used_paths=set(), count=5)
        _assert(paths == [str(forced)], paths)


def main():
    test_scan_material_folder_filters_sensitive_files_and_reports_counts()
    test_register_media_path_marks_and_rejects_sensitive_by_default()
    test_create_publish_tasks_requires_registered_media_not_frontend_video_path()
    test_bgm_picker_rejects_outside_roots_and_sensitive_or_huge_files()
    test_publish_task_lease_prevents_double_running()
    test_stale_mix_jobs_marked_interrupted_on_startup_recovery()
    test_valid_material_items_filters_historical_sensitive_paths()
    test_legacy_illegal_video_path_rejected_by_publish_task()
    test_list_state_recovers_stale_mix_jobs()
    test_protected_forced_materials_do_not_borrow_from_other_rows()
    print("OK: matrix publish P0 closure regressions passed")


if __name__ == "__main__":
    main()
