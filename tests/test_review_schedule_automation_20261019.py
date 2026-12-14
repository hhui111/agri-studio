#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verification of video publish to 2h/24h/72h review hook and scheduler integration."""
import json
import pytest
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

STUDIO_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish
import api_creator_assistant


def test_fire_creator_review_hook_registers_schedule():
    """Verify _fire_creator_review_hook schedules 2h/24h/72h review milestones."""
    with tempfile.TemporaryDirectory() as td:
        fake_assistant_dir = Path(td)
        schedule_file = fake_assistant_dir / "review_schedule.jsonl"

        mock_diag = {
            "success": True,
            "total_score": 60,
            "metrics": {"当日新增播放": 100.0, "总关注者": 200.0},
        }

        with mock.patch.object(api_creator_assistant, "ASSISTANT_DIR", fake_assistant_dir), \
             mock.patch.object(api_creator_assistant, "_diagnose_account", return_value=mock_diag):

            task = {
                "id": "pub_task_12345",
                "video_id": "vid_abc_999",
                "platform": "视频号",
                "slot": "1",
                "title": "富硒紫薯实拍解析",
                "published_at": "2026-10-19T10:00:00",
                "content_kind": "resource",
                "ylh_id": "YLH-2026-001",
            }

            api_matrix_publish._fire_creator_review_hook(task)

            assert schedule_file.exists()
            lines = schedule_file.read_text(encoding="utf-8").strip().splitlines()
            assert len(lines) == 1
            entry = json.loads(lines[0])

            assert entry["platform"] == "wechat"
            assert entry["account_id"] == "1"
            assert entry["video_id"] == "vid_abc_999"
            assert entry["video_title"] == "富硒紫薯实拍解析"
            assert entry["ylh_id"] == "YLH-2026-001"
            assert "review_2h_at" in entry
            assert "review_24h_at" in entry
            assert "review_72h_at" in entry


def test_run_due_reviews_executes_due_milestones():
    """Verify run_due_reviews executes when milestone timestamp is reached."""
    with tempfile.TemporaryDirectory() as td:
        fake_assistant_dir = Path(td)
        schedule_file = fake_assistant_dir / "review_schedule.jsonl"

        pub_time = datetime.now() - timedelta(hours=3)
        past_2h = pub_time + timedelta(hours=2)
        future_24h = pub_time + timedelta(hours=24)
        future_72h = pub_time + timedelta(hours=72)

        entry = {
            "platform": "wechat",
            "account_id": "1",
            "video_id": "vid_due_test_1",
            "video_title": "测试视频号到期复盘",
            "published_at": pub_time.isoformat(),
            "review_2h_at": past_2h.isoformat(),
            "review_24h_at": future_24h.isoformat(),
            "review_72h_at": future_72h.isoformat(),
            "baseline": {"当日新增播放": 100.0, "总关注者": 200.0},
            "reviews": {
                "2h": None,
                "24h": None,
                "72h": None,
            },
        }
        schedule_file.write_text(json.dumps(entry, ensure_ascii=False) + "\n", encoding="utf-8")

        mock_diag = {
            "success": True,
            "total_score": 68,
            "primary_verdict": {"id": "healthy", "title": "正常健康"},
            "metrics": {"当日新增播放": 180.0, "总关注者": 205.0},
        }

        with mock.patch.object(api_creator_assistant, "ASSISTANT_DIR", fake_assistant_dir), \
             mock.patch.object(api_creator_assistant, "_diagnose_account", return_value=mock_diag):

            res = api_creator_assistant.run_due_reviews(now=datetime.now())
            assert res["success"] is True
            assert res["processed"] == 1

            # Read back schedule file
            updated_entries = [json.loads(line) for line in schedule_file.read_text(encoding="utf-8").strip().splitlines()]
            assert len(updated_entries) == 1
            rec = updated_entries[0]
            assert rec["reviews"]["2h"] is not None
            assert rec["reviews"]["2h"]["total_score"] == 68
            assert rec["reviews"]["24h"] is None  # not due yet


if __name__ == "__main__":
    test_fire_creator_review_hook_registers_schedule()
    test_run_due_reviews_executes_due_milestones()
    print("Task 4 tests passed successfully.")
