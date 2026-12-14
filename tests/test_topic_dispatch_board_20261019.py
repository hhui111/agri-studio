#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verification of Topic Dispatch Board API endpoints (Task 6)."""
import json
import pytest
import sys
from pathlib import Path
from unittest import mock

STUDIO_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_DIR))

import api_creator_assistant
import agri_studio


def test_list_topic_queue_and_requeue(tmp_path):
    """Test topic queue listing, status counting, filtering, and requeueing."""
    mock_queue_file = tmp_path / "topic_queue.jsonl"
    fake_topics = [
        {
            "id": "topic_test_01",
            "created_at": "2026-10-19T10:00:00",
            "platform": "douyin",
            "account_id": "1",
            "topic": "果树病虫害防治指南",
            "category": "种植技术",
            "angle": "行业痛点",
            "hook": "你还在乱打农药？",
            "status": "queued",
        },
        {
            "id": "topic_test_02",
            "created_at": "2026-10-19T11:00:00",
            "platform": "wechat",
            "account_id": "1",
            "topic": "温室大棚土壤改良秘诀",
            "category": "土壤改良",
            "angle": "专家解读",
            "status": "consumed",
            "consumed_at": "2026-10-19T12:00:00",
            "consumed_batch_id": "batch_20261019_01",
        },
        {
            "id": "topic_test_03",
            "created_at": "2026-10-19T11:30:00",
            "platform": "douyin",
            "account_id": "2",
            "topic": "水肥一体化设备实测",
            "category": "农业机械",
            "angle": "实测对比",
            "status": "held_no_media",
            "held_reason": "缺少水肥一体化现场实拍视频",
        },
    ]

    with open(mock_queue_file, "w", encoding="utf-8") as f:
        for t in fake_topics:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")

    def mock_load_items():
        items = []
        with open(mock_queue_file, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    items.append(json.loads(line))
        return mock_queue_file, items

    with mock.patch.object(api_creator_assistant, "_load_topic_queue_items", side_effect=mock_load_items):
        # 1. Test listing all
        res = api_creator_assistant.list_topic_queue()
        assert res["success"] is True
        assert res["total"] == 3
        assert res["status_counts"]["queued"] == 1
        assert res["status_counts"]["consumed"] == 1
        assert res["status_counts"]["held_no_media"] == 1
        assert res["platform_counts"]["douyin"] == 2
        assert res["platform_counts"]["wechat"] == 1
        # Most recent first
        assert res["items"][0]["topic_id"] == "topic_test_03"

        # 2. Test platform filtering
        res_wechat = api_creator_assistant.list_topic_queue(platform="wechat")
        assert res_wechat["filtered_count"] == 1
        assert res_wechat["items"][0]["topic_id"] == "topic_test_02"

        # 3. Test status filtering
        res_held = api_creator_assistant.list_topic_queue(status="held_no_media")
        assert res_held["filtered_count"] == 1
        assert res_held["items"][0]["topic_id"] == "topic_test_03"

        # 4. Test requeue topic_test_02 from consumed back to queued
        req_res = api_creator_assistant.requeue_topic("topic_test_02")
        assert req_res["success"] is True
        assert req_res["topic_id"] == "topic_test_02"

        # Verify persisted file
        res_after = api_creator_assistant.list_topic_queue()
        assert res_after["status_counts"]["queued"] == 2
        assert res_after["status_counts"]["consumed"] == 0


def test_agri_studio_rpc_handlers():
    """Verify registered actions in agri_studio dispatch correctly."""
    assert "creator_list_topic_queue" in agri_studio.ACTION_HANDLERS
    assert "creator_requeue_topic" in agri_studio.ACTION_HANDLERS


if __name__ == "__main__":
    test_list_topic_queue_and_requeue(Path("/tmp"))
    test_agri_studio_rpc_handlers()
    print("Task 6 tests passed successfully.")
