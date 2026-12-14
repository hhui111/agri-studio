#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Second-wave regressions: async jobs, smart material tagging, viral copy pool."""
import tempfile
import time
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
        MIX_JOBS_FILE=data_dir / "mix_jobs.json",
        OUTPUT_ROOT=data_dir / "outputs",
    )


def test_material_auto_tagging_assigns_agri_groups_from_filenames():
    with tempfile.TemporaryDirectory() as td, _patch_storage(td):
        data = {
            "folders": [str(Path(td))],
            "items": [
                {"name": "大棚内部空间.jpg", "path": str(Path(td) / "大棚内部空间.jpg"), "tag": "未分组", "type": "image"},
                {"name": "道路水泥路入口.jpg", "path": str(Path(td) / "道路水泥路入口.jpg"), "tag": "未分组", "type": "image"},
                {"name": "水源灌溉水渠.jpg", "path": str(Path(td) / "水源灌溉水渠.jpg"), "tag": "未分组", "type": "image"},
                {"name": "老板现场讲解.mp4", "path": str(Path(td) / "老板现场讲解.mp4"), "tag": "未分组", "type": "video"},
            ],
        }
        for item in data["items"]:
            Path(item["path"]).write_bytes(b"fake")
        api_matrix_publish._write_json(api_matrix_publish.MATERIALS_FILE, data)
        res = api_matrix_publish.auto_tag_materials()
        _assert(res["success"], f"auto tag failed: {res}")
        tags = {item["name"]: item["tag"] for item in res["materials"]["items"]}
        _assert(tags["大棚内部空间.jpg"] == "棚内空间", tags)
        _assert(tags["道路水泥路入口.jpg"] == "道路交通", tags)
        _assert(tags["水源灌溉水渠.jpg"] == "水源灌溉", tags)
        _assert(tags["老板现场讲解.mp4"] == "人物讲解", tags)


def test_generate_viral_copy_pool_returns_structured_rows():
    res = api_matrix_publish.generate_viral_copy_pool("新都30亩优质大棚转让", count=12)
    _assert(res["success"], f"copy pool failed: {res}")
    rows = res["rows"]
    _assert(len(rows) >= 12, f"expected >=12 rows, got {len(rows)}")
    required = {"title", "copywriting", "topic", "material_tag", "platform", "account_role", "content_goal", "hook"}
    for row in rows:
        _assert(required.issubset(row.keys()), f"row missing fields: {row}")
        _assert("新都30亩优质大棚转让" in row["title"] or "大棚" in row["title"], f"title not project-aware: {row}")
        _assert(row["copywriting"], f"empty copywriting: {row}")


def test_async_fast_mix_job_lifecycle_with_worker_stub():
    with tempfile.TemporaryDirectory() as td, _patch_storage(td):
        def fake_generate_fast_mix(**kwargs):
            time.sleep(0.05)
            return {"success": True, "batch_id": "mix_fake", "output_dir": str(Path(td) / "out"), "results": [{"success": True, "title": "测试视频"}]}
        with mock.patch.object(api_matrix_publish, "generate_fast_mix", side_effect=fake_generate_fast_mix):
            created = api_matrix_publish.create_fast_mix_job(rows=[{"title": "标题", "copywriting": "这是一段有效口播文案"}], material_items=[])
            _assert(created["success"], f"job create failed: {created}")
            job_id = created["job_id"]
            initial = api_matrix_publish.get_fast_mix_job(job_id)
            _assert(initial["job"]["status"] in {"queued", "running", "completed"}, initial)
            for _ in range(30):
                job = api_matrix_publish.get_fast_mix_job(job_id)["job"]
                if job["status"] == "completed":
                    break
                time.sleep(0.05)
            _assert(job["status"] == "completed", f"job did not complete: {job}")
            _assert(job["result"]["success"] is True, f"job result missing: {job}")


def main():
    test_material_auto_tagging_assigns_agri_groups_from_filenames()
    test_generate_viral_copy_pool_returns_structured_rows()
    test_async_fast_mix_job_lifecycle_with_worker_stub()
    print("OK: matrix publish second-wave regressions passed")


if __name__ == "__main__":
    main()
