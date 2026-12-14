#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""发布复盘登记必须幂等，避免一个视频重复生成三套复盘任务。"""
import json
import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import api_creator_assistant


def test_schedule_post_review_is_idempotent_by_video_id():
    with tempfile.TemporaryDirectory() as tmp_dir:
        root = Path(tmp_dir)
        payload = {
            "platform": "douyin",
            "account_id": "1",
            "video_id": "publish-task-1",
            "video_title": "测试视频",
            "published_at": "2026-08-02T08:00:00",
        }
        with patch.object(api_creator_assistant, "ASSISTANT_DIR", root), \
             patch("api_creator_assistant._diagnose_account", return_value={}):
            first = api_creator_assistant.schedule_post_review(payload)
            second = api_creator_assistant.schedule_post_review(payload)

        rows = [json.loads(line) for line in (root / "review_schedule.jsonl").read_text("utf-8").splitlines()]
        assert first["success"] is True
        assert second["already_scheduled"] is True
        assert len(rows) == 1


def test_due_review_with_missing_data_stays_pending():
    with tempfile.TemporaryDirectory() as tmp_dir:
        root = Path(tmp_dir)
        entry = {
            "id": "review-missing-data",
            "platform": "douyin",
            "account_id": "1",
            "baseline": {},
            "publish_metrics": {},
            "review_2h_at": "2026-08-03T08:00:00",
            "review_24h_at": "2099-08-03T08:00:00",
            "review_72h_at": "2099-08-03T08:00:00",
            "reviews": {"2h": None, "24h": None, "72h": None},
        }
        (root / "review_schedule.jsonl").write_text(
            json.dumps(entry, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        missing = {"success": False, "data_status": "missing", "reason": "未同步数据"}
        with patch.object(api_creator_assistant, "ASSISTANT_DIR", root), \
             patch("api_creator_assistant._diagnose_account", return_value=missing):
            result = api_creator_assistant.run_due_reviews(datetime(2026, 8, 3, 10, 0, 0))

        saved = json.loads((root / "review_schedule.jsonl").read_text("utf-8").strip())
        assert result["processed"] == 0
        assert result["deferred_missing_data"] == 1
        assert saved["reviews"]["2h"] is None
        assert saved["last_review_error"]["data_status"] == "missing"


def test_review_snapshot_marks_missing_data_unavailable():
    snapshot = api_creator_assistant._review_snapshot(
        {"success": False, "data_status": "missing"}
    )
    assert snapshot == {"available": False, "data_status": "missing"}


def test_legacy_zero_review_is_reopened_when_account_data_is_missing():
    with tempfile.TemporaryDirectory() as tmp_dir:
        root = Path(tmp_dir)
        zero_snapshot = {
            "total_score": 0, "click_rate": 0, "finish_5s_rate": 0,
            "bounce_2s_rate": 0, "play_median": 0, "comments_avg": 0,
            "post_count": 0,
        }
        entry = {
            "id": "legacy-zero",
            "platform": "wechat",
            "account_id": "1",
            "baseline": {},
            "publish_metrics": {},
            "review_2h_at": "2026-08-03T08:00:00",
            "review_24h_at": "2099-08-03T08:00:00",
            "review_72h_at": "2099-08-03T08:00:00",
            "reviews": {
                "2h": {"total_score": None, "snapshot": zero_snapshot},
                "24h": None,
                "72h": None,
            },
        }
        (root / "review_schedule.jsonl").write_text(json.dumps(entry) + "\n", "utf-8")
        missing = {"success": False, "data_status": "missing", "reason": "未同步数据"}
        with patch.object(api_creator_assistant, "ASSISTANT_DIR", root), \
             patch("api_creator_assistant._diagnose_account", return_value=missing):
            result = api_creator_assistant.run_due_reviews(datetime(2026, 8, 3, 10, 0, 0))

        saved = json.loads((root / "review_schedule.jsonl").read_text("utf-8").strip())
        assert result["deferred_missing_data"] == 1
        assert saved["reviews"]["2h"] is None
