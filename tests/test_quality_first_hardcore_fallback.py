from unittest.mock import patch

import api_daily_ops


def test_hardcore_fallback_uses_evergreen_pool_without_real_resources():
    cfg = {
        **api_daily_ops.DEFAULT_PATH_CONFIG,
        "real_count": 0,
        "ai_count": 1,
        "hardcore_fallback": True,
    }
    with patch.object(api_daily_ops, "call_primary_llm", None), patch.object(
        api_daily_ops, "_load_recent_published_keys", return_value=(set(), set())
    ):
        rows, selected_resources, selected_hotspots, meta = api_daily_ops._build_daily_rows(
            videos=[], resources=[], real_count=0, ai_count=1, path_cfg=cfg
        )

    assert selected_resources == []
    assert selected_hotspots == []
    assert meta["total"] == 1
    assert len(rows) == 1
    assert "硬核常青" in rows[0]["raw"]["kind"]
    assert rows[0]["raw"]["path_lane"] == "ai"
    assert api_daily_ops._score_title_quality(rows[0]["title"], rows[0]["copywriting"])["score"] >= 80
    assert api_daily_ops._score_copy_quality(rows[0]["copywriting"])["score"] >= 80


def test_missing_filmable_resource_backfills_ai_video():
    plan = api_daily_ops._plan_real_slot_backfill(1, 0, [{"category": "land", "title": "只有文字没有现场", "intent": "出租"}])
    assert plan["backfill_count"] == 1
    assert plan["want_real"] == 0
    assert plan["want_ai"] == 1
    assert plan["filmable"] == []

    cfg = {
        **api_daily_ops.DEFAULT_PATH_CONFIG,
        "real_count": 0,
        "ai_count": 1,
        "ai_video_backfill_count": 1,
    }
    with patch.object(api_daily_ops, "call_primary_llm", None), patch.object(
        api_daily_ops, "_load_recent_published_keys", return_value=(set(), set())
    ):
        rows, selected_resources, selected_hotspots, meta = api_daily_ops._build_daily_rows(
            videos=[], resources=[], real_count=0, ai_count=1, path_cfg=cfg
        )

    assert selected_resources == []
    assert selected_hotspots == []
    assert meta["total"] == 1
    assert len(rows) == 1
    raw = rows[0]["raw"]
    assert raw["path_lane"] == "ai"
    assert raw["requires_ai_video"] is True
    assert raw["ai_disclosure"] == "AI演示｜非真实资源现场"
    assert raw["forced_visual_anchors"]
    assert "画面是 AI 演示" in rows[0]["copywriting"]
    joined = rows[0]["title"] + rows[0]["copywriting"]
    assert "亩" not in joined
    assert "电话" not in joined
    assert api_daily_ops._score_title_quality(rows[0]["title"], rows[0]["copywriting"])["score"] >= 80
    assert api_daily_ops._score_copy_quality(rows[0]["copywriting"])["score"] >= 80
    for blueprint in api_daily_ops.AI_VIDEO_BACKFILL_BLUEPRINTS:
        title = blueprint["title"]
        copywriting = blueprint["copywriting"]
        assert 90 <= len(copywriting) <= 190
        assert "画面是 AI 演示" in copywriting
        assert "亩" not in title + copywriting
        assert "电话" not in copywriting
        assert api_daily_ops._score_title_quality(title, copywriting)["score"] >= 80
        assert api_daily_ops._score_copy_quality(copywriting)["score"] >= 80


def test_backfill_keeps_ai_disclosure_through_reshape_and_repair():
    revealed = api_daily_ops._ensure_ai_demo_disclosure("先看排水，再核对合同。")
    assert revealed.startswith("先看排水")
    assert "画面是 AI 演示" in revealed
    assert api_daily_ops._ensure_ai_demo_disclosure(revealed) == revealed

    row = api_daily_ops._ai_video_backfill_rows(1)[0]
    accounts = [
        {"id": "dy_1", "nickname": "芋灵辉", "platform": "douyin", "account_key": "douyin_1"},
        {"id": "wx_1", "nickname": "芋灵辉", "platform": "wechat_channels", "account_key": "channels_1"},
    ]
    with patch.object(api_daily_ops, "_reshape_copy_for_account", side_effect=AssertionError("backfill must not be reshaped")):
        expanded = api_daily_ops._expand_rows_for_accounts([row], accounts)
    assert expanded
    assert all("画面是 AI 演示" in item["copywriting"] for item in expanded)
    assert all(api_daily_ops._is_ai_video_backfill_row(item["raw"]) for item in expanded)


def test_filmable_resource_keeps_its_slot():
    profile = {"id": "p1", "category": "land", "title": "可拍地块", "intent": "出租流转"}
    with patch.object(api_daily_ops, "_collect_profile_media_paths", return_value=["/tmp/field.jpg"]):
        plan = api_daily_ops._plan_real_slot_backfill(1, 0, [profile])
    assert plan["backfill_count"] == 0
    assert plan["want_real"] == 1
    assert plan["filmable"] == [profile]


def test_hardcore_pool_does_not_use_generic_hotspots():
    with patch.object(api_daily_ops, "call_primary_llm", None), patch.object(
        api_daily_ops, "_rerank_blueprints_by_performance", side_effect=lambda rows: rows
    ):
        rows = api_daily_ops._ai_generated_topic_rows([], 4, hardcore_only=True)

    assert len(rows) == 4
    assert all("硬核常青" in row["raw"]["kind"] for row in rows)
    assert all(row["raw"]["requires_ai_video"] is True for row in rows)
    for row in rows:
        assert "画面是 AI 演示" in row["copywriting"]
        assert api_daily_ops._score_title_quality(row["title"], row["copywriting"])["score"] >= 80
        assert api_daily_ops._score_copy_quality(row["copywriting"])["score"] >= 80
