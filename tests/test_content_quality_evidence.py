import api_content_loop
import api_video_review
import api_daily_ops


def test_fallback_candidate_carries_non_factual_evidence_manifest(monkeypatch):
    monkeypatch.setattr(api_content_loop.api_creator_assistant, "topic_propose3", lambda body: {"candidates": []})
    monkeypatch.setattr(api_content_loop, "_resource_candidate_for_account", lambda account_key: None)
    candidate = api_content_loop._pick_candidate("douyin_1", {}, set())
    manifest = candidate["evidence_manifest"]
    assert manifest["level"] == "account_diagnosis"
    assert manifest["generation_mode"] == "experience_only"
    assert manifest["sources"][0]["type"] == "account_diagnosis"


def test_evidence_gate_blocks_precise_claim_without_strong_source():
    result = api_video_review._evaluate_evidence_manifest(
        "我们现场核验了四川30亩土地，每亩600元。",
        {"level": "account_diagnosis", "sources": [{"type": "account_diagnosis"}]},
    )
    assert result["passed"] is False
    assert result["unsupported_claims"]


def test_evidence_gate_allows_experience_checklist_without_factual_claim():
    result = api_video_review._evaluate_evidence_manifest(
        "看大棚先核对水电路，再问清合同退出条件。",
        {"level": "account_diagnosis", "sources": [{"type": "account_diagnosis"}]},
    )
    assert result["passed"] is True


def test_evidence_gate_allows_precise_claim_with_verified_manifest():
    result = api_video_review._evaluate_evidence_manifest(
        "这条资源面积30亩。",
        {"level": "verified_resource", "sources": [{"type": "resource", "title": "YLH-001"}]},
    )
    assert result["passed"] is True
    assert result["strong_evidence"] is True


def test_local_visual_review_is_technical_only(monkeypatch, tmp_path):
    video = tmp_path / "sample.mp4"
    video.write_bytes(b"placeholder")

    class Result:
        def __init__(self, stdout="", stderr=""):
            self.stdout = stdout
            self.stderr = stderr

    probe = Result(
        stdout='{"streams":[{"codec_type":"video","width":1080,"height":1920},'
               '{"codec_type":"audio"}],"format":{"duration":"30","size":"2000000"}}'
    )
    scan = Result(stderr="")
    calls = iter((probe, scan))
    monkeypatch.setattr(api_video_review.subprocess, "run", lambda *args, **kwargs: next(calls))
    result = api_video_review._local_visual_review(video, "test")
    assert result["technical"]["passed"] is True
    assert result["requires_semantic_review"] is True
    assert result["success"] is False
    assert result["score"] == 70


def test_title_quality_rewards_specific_conflict_and_user_value():
    result = api_daily_ops._score_title_quality(
        "大棚租金不贵，为什么看完水电路我还是劝种植户别签",
        "签字前先核验排水和合同，帮助种植户避坑。",
    )
    assert result["score"] >= 80
    assert result["passed"] is True


def test_title_quality_rejects_empty_clickbait():
    result = api_daily_ops._score_title_quality("农业人必看重大好消息")
    assert result["score"] < 60


def test_topic_normalizer_keeps_precise_tags_and_limits_count():
    topics = api_daily_ops._normalize_quality_topics(
        "#农业 #农村 #乡村振兴 #正能量 #土地流转",
        "土地流转签字前先核验合同",
        "找地老板先看合同退出条件。",
    )
    tags = topics.split()
    assert "#土地流转" in tags
    assert "#合同避坑" in tags
    assert "#三农" in tags
    assert "#芋灵辉" in tags
    assert "#农业" not in tags
    assert 3 <= len(tags) <= 5
