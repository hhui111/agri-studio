#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Third-wave regressions: manual publish feedback, metrics, viral replication."""
import tempfile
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


def _seed_task():
    account = api_matrix_publish.add_account("douyin", "测试发布号")["account"]
    root = api_matrix_publish.OUTPUT_ROOT
    root.mkdir(parents=True, exist_ok=True)
    video_path = root / "demo.mp4"
    video_path.write_bytes(b"fake")
    media = api_matrix_publish.register_media_path(str(video_path), kind="video")
    video = {"media_id": media["media_id"], "title": "新都30亩大棚", "description": "口播文案", "topic": "#农业"}
    api_matrix_publish.create_publish_tasks([account["id"]], video, "2099-01-01 10:00:00")
    return api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])[0]


def test_mark_publish_task_manual_published_and_metrics():
    with tempfile.TemporaryDirectory() as td, _patch_storage(td):
        task = _seed_task()
        res = api_matrix_publish.mark_publish_task_manual(
            task["id"],
            platform_url="https://www.douyin.com/video/123",
            metrics={"views": 1200, "likes": 88, "comments": 6, "consults": 3},
            note="人工发布完成",
        )
        _assert(res["success"], f"manual mark failed: {res}")
        updated = res["task"]
        _assert(updated["status"] == "已手动发布", updated)
        _assert(updated["platform_url"] == "https://www.douyin.com/video/123", updated)
        _assert(updated["metrics"]["views"] == 1200, updated)
        _assert(updated["metrics"]["consults"] == 3, updated)
        _assert(updated["note"] == "人工发布完成", updated)


def test_publish_task_summary_groups_status_and_metrics():
    with tempfile.TemporaryDirectory() as td, _patch_storage(td):
        task = _seed_task()
        api_matrix_publish.mark_publish_task_manual(task["id"], metrics={"views": 100, "likes": 10, "consults": 2})
        summary = api_matrix_publish.publish_task_summary()
        _assert(summary["success"], summary)
        _assert(summary["status_counts"].get("已手动发布") == 1, summary)
        _assert(summary["metrics_total"]["views"] == 100, summary)
        _assert(summary["metrics_total"]["consults"] == 2, summary)


def test_replicate_viral_row_creates_variants():
    base = {
        "title": "新都30亩大棚，适合返乡创业吗？",
        "copywriting": "先看现场，再算投入，最后判断适不适合接手。",
        "topic": "#农业 #土地流转",
        "material_tag": "棚内空间",
        "platform": "抖音",
        "account_role": "农业顾问号",
        "content_goal": "咨询",
    }
    res = api_matrix_publish.replicate_viral_row(base, count=10)
    _assert(res["success"], res)
    rows = res["rows"]
    _assert(len(rows) == 10, f"expected 10 variants, got {len(rows)}")
    titles = {r["title"] for r in rows}
    _assert(len(titles) >= 8, f"titles not varied enough: {titles}")
    _assert(all(r["copywriting"] for r in rows), rows)
    _assert(all(r["material_tag"] == "棚内空间" for r in rows), rows)


def main():
    test_mark_publish_task_manual_published_and_metrics()
    test_publish_task_summary_groups_status_and_metrics()
    test_replicate_viral_row_creates_variants()
    print("OK: matrix publish third-wave regressions passed")


if __name__ == "__main__":
    main()
