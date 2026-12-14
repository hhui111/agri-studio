"""咨询归因：视频 ID + 发布时间窗。同资源的旧线索和别的视频的线索不算本条。"""
import json

import api_client_conversion as cc

PUBLISHED = "2026-10-10T08:00:00"


def _leads(tmp_path, monkeypatch, rows):
    path = tmp_path / "leads.jsonl"
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    monkeypatch.setattr(cc, "LEADS_FILE", path)


def _count(**overrides):
    args = {"video_id": "v1", "title": "标题A", "ylh_id": "YLH1", "published_at": PUBLISHED}
    args.update(overrides)
    return cc.business_signals_for_video(**args)["inquiry_count"]


def test_lead_before_publish_is_excluded(tmp_path, monkeypatch):
    _leads(tmp_path, monkeypatch, [{"ts": "2026-10-09T08:00:00", "ylh_id": "YLH1", "channel": "comment"}])
    assert _count() == 0


def test_resource_lead_counts_only_inside_window(tmp_path, monkeypatch):
    _leads(tmp_path, monkeypatch, [
        {"ts": "2026-10-11T08:00:00", "ylh_id": "YLH1", "channel": "comment"},
        {"ts": "2026-10-20T08:00:00", "ylh_id": "YLH1", "channel": "comment"},
    ])
    assert _count() == 1


def test_lead_on_another_video_of_same_resource_is_excluded(tmp_path, monkeypatch):
    _leads(tmp_path, monkeypatch, [{"ts": "2026-10-11T08:00:00", "ylh_id": "YLH1", "video_key": "别的视频", "channel": "comment"}])
    assert _count() == 0


def test_direct_video_lead_counts_after_window(tmp_path, monkeypatch):
    _leads(tmp_path, monkeypatch, [
        {"ts": "2026-10-20T08:00:00", "video_key": "v1", "channel": "dm"},
        {"ts": "2026-10-20T08:00:00", "video_key": "标题A", "channel": "miniprogram"},
    ])
    signals = cc.business_signals_for_video(video_id="v1", title="标题A", ylh_id="YLH1", published_at=PUBLISHED)
    assert (signals["dm_hits"], signals["miniprogram_leads"], signals["inquiry_count"]) == (1, 1, 2)


def test_resource_only_lead_needs_publish_time(tmp_path, monkeypatch):
    _leads(tmp_path, monkeypatch, [{"ts": "2026-10-11T08:00:00", "ylh_id": "YLH1", "channel": "comment"}])
    assert _count(published_at="") == 0


def test_gap_topic_does_not_invent_area_or_name(tmp_path, monkeypatch):
    _leads(tmp_path, monkeypatch, [{"id": "l1", "ts": "2026-10-11T08:00:00", "message": "连体大棚还有没有？多少钱", "speaker": "某人", "channel": "comment"}])
    gap = cc.extract_unmet_demand_gap_signals(limit=1)[0]
    assert "实名" not in gap["title"] and "20-100亩" not in gap["title"]
    assert "某人" not in gap["hook_first3s"]
