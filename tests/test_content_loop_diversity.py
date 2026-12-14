"""立即跑一轮的选题车道：季节、节气，以及只转述已拉取政策原句。"""
import json
from datetime import date

import api_content_loop
import api_daily_ops
import policy_topic_feed


DAY = date(2026, 10, 21)
EXCERPT = "各地要严格保护耕地，落实耕地用途管制，禁止擅自改变耕地用途"
LIST_HTML = """
<a href="https://example.com/bad">农业补贴最新骗局曝光</a>
<a href="https://www.gov.cn/zhengce/201001/t20100101_9.htm">农业农村部关于耕地旧闻</a>
<a href="https://www.gov.cn/zhengce/202610/t20261020_2.htm">农业农村部关于耕地保护的通知</a>
<a href="https://www.moa.gov.cn/gk/zcfg/art.htm">农业机械化工作要点说明</a>
"""
ARTICLE_HTML = f"<html><body><p>{EXCERPT}。</p><p>2026-10-20</p></body></html>"
TITLE_ONLY_HTML = "<html><body>欢迎访问</body></html>"


def _fetcher(url):
    if "example.com" in url or "20100101" in url:
        raise AssertionError(url)
    if "zuixin" in url:
        return LIST_HTML
    if "t20261020_2" in url:
        return ARTICLE_HTML
    if url.rstrip("/").endswith("zcfg") or "nynct.sc.gov.cn" in url or url.endswith("art.htm"):
        return TITLE_ONLY_HTML
    return "<html></html>"


def _round_state(tmp_path, fetcher=_fetcher, today=DAY):
    return {
        "lanes": set(),
        "season_count": 0,
        "season_used": {},
        "signals": set(),
        "today": today,
        "policy_fetcher": fetcher,
        "policy_cache_path": tmp_path / "policy_feed_cache.json",
    }


def _silence_scoring(monkeypatch):
    monkeypatch.setattr(api_content_loop, "_resource_candidate_for_account", lambda account_key: None)
    monkeypatch.setattr(api_content_loop, "is_title_used", lambda *args, **kwargs: False)
    monkeypatch.setattr(api_content_loop.api_daily_ops, "_load_playbook", lambda force_reload=False: {"learnings": {}})
    monkeypatch.setattr(
        api_content_loop.api_creator_assistant,
        "calculate_macro_topic_performance",
        lambda days=7: {"high_win_rate_topics": []},
    )


def test_solar_window_uses_checked_2026_table_only():
    term = policy_topic_feed.active_solar_term(DAY)
    assert term["name"] == "霜降"
    assert term["date"] == "2026-10-23"
    assert policy_topic_feed.active_solar_term(date(2026, 10, 1)) is None
    assert policy_topic_feed.active_solar_term(date(2028, 10, 23)) is None


def test_policy_pull_quotes_page_sentence_and_skips_non_gov(tmp_path):
    calls = []

    def fetcher(url):
        calls.append(url)
        return _fetcher(url)

    docs = policy_topic_feed.pull_latest_policies(
        fetcher,
        today=DAY,
        list_pages=(("中国政府网", "https://www.gov.cn/zhengce/zuixin.htm"),),
    )
    assert docs
    assert docs[0]["excerpt"] == EXCERPT
    assert "第十七条" not in docs[0]["excerpt"]
    assert all("example.com" not in url for url in calls)
    assert all("20100101" not in url for url in calls)
    candidate = policy_topic_feed.interpret_policy(docs[0])
    assert candidate["interpretation_status"] == "excerpt"
    assert candidate["evidence_manifest"]["level"] == "official_source"
    assert EXCERPT in candidate["hook_first3s"]
    assert "第十七条" not in candidate["hook_first3s"]


def test_title_only_or_failed_fetch_does_not_invent_clause(tmp_path):
    title_only = policy_topic_feed.interpret_policy({
        "org": "农业农村部",
        "title": "农业农村部关于耕地保护的通知",
        "url": "https://www.gov.cn/zhengce/202610/t20261020_2.htm",
        "published_at": "2026-10-20",
        "excerpt": "",
    })
    assert title_only["interpretation_status"] == "title_only"
    assert title_only["evidence_manifest"]["level"] == "policy_title_only"
    assert "正文没取到" in title_only["hook_first3s"]
    assert "第十七条" not in title_only["hook_first3s"]

    def empty(url):
        if "zuixin" in url:
            return '<a href="https://www.gov.cn/zhengce/202610/t20261020_2.htm">农业农村部关于耕地保护的通知</a>'
        return TITLE_ONLY_HTML

    cache = tmp_path / "empty.json"
    assert policy_topic_feed.latest_policy_candidate(set(), lambda title: False, today=DAY, fetcher=empty, cache_path=cache) is None
    assert not cache.exists()

    def broken(url):
        raise TimeoutError("down")

    missed = tmp_path / "miss.json"
    assert policy_topic_feed.latest_policy_candidate(set(), lambda title: False, today=DAY, fetcher=broken, cache_path=missed) is None
    assert not missed.exists()


def test_immediate_round_spreads_season_policy_and_solar(monkeypatch, tmp_path):
    _silence_scoring(monkeypatch)

    def propose(body):
        raise AssertionError(body)

    monkeypatch.setattr(api_content_loop.api_creator_assistant, "topic_propose3", propose)
    state = _round_state(tmp_path)
    used = set()
    picks = {
        key: api_content_loop._pick_candidate(key, {}, used, round_state=state)
        for key in api_content_loop.ACCOUNT_KEYS
    }

    assert picks["douyin_1"]["lane"] == "season"
    assert "秋收之后" in picks["douyin_1"]["title"]
    assert picks["douyin_2"]["lane"] == "season"
    assert picks["douyin_2"]["title"].startswith("成都")
    assert "秋粮上市" in picks["douyin_2"]["title"]
    assert picks["wechat_1"]["lane"] == "season"
    assert "秋收进场" in picks["wechat_1"]["title"]
    assert picks["douyin_3"]["lane"] == "policy"
    assert picks["douyin_3"]["evidence_manifest"]["level"] == "official_source"
    assert EXCERPT in picks["douyin_3"]["hook_first3s"]
    assert "第十七条" not in picks["douyin_3"]["hook_first3s"]
    assert picks["wechat_3"]["lane"] == "solar_term"
    assert "霜降" in picks["wechat_3"]["title"]
    assert "2026-10-23" in picks["wechat_3"]["hook_first3s"]
    assert picks["wechat_2"]["lane"] == "season"
    assert "秋粮收购" in picks["wechat_2"]["title"]
    assert len({item["title"] for item in picks.values()}) == 6
    assert sum(item.get("lane") == "policy" for item in picks.values()) == 1
    assert sum(item.get("lane") == "solar_term" for item in picks.values()) == 1
    assert all(item.get("lane") in {"season", "policy", "solar_term"} for item in picks.values())
    assert state["rotation"]["douyin_1"] == 1
    assert state["rotation"]["wechat_2"] == 1
    assert state["rotation"]["douyin_3"] == 1
    assert state["rotation"]["wechat_3"] == 1
    assert state["policy_cache_path"].exists()
    cached = json.loads(state["policy_cache_path"].read_text(encoding="utf-8"))
    assert EXCERPT in json.dumps(cached, ensure_ascii=False)
    assert "第十七条" not in json.dumps(cached, ensure_ascii=False)


def test_resource_still_beats_diversity(monkeypatch, tmp_path):
    def boom(*args, **kwargs):
        raise AssertionError("diversity should not pull policy")

    monkeypatch.setattr(policy_topic_feed, "latest_policy_candidate", boom)
    monkeypatch.setattr(api_content_loop, "_resource_candidate_for_account", lambda account_key: {
        "title": "青白江25亩现场核验",
        "hook_first3s": "先报地区",
        "content_kind": "resource",
        "ylh_id": "YLHTD2026091501",
    })
    state = _round_state(tmp_path, fetcher=boom)
    state["rotation"] = {"douyin_1": 0}
    candidate = api_content_loop._pick_candidate("douyin_1", {}, set(), round_state=state)
    assert candidate["title"] == "青白江25亩现场核验"
    assert "season" not in state["lanes"]
    assert state["rotation"]["douyin_1"] == 0
    assert not state.get("rotation_dirty")


def test_round_without_bind_queue_keeps_propose_path(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("dry run must not pull policy")

    monkeypatch.setattr(policy_topic_feed, "latest_policy_candidate", boom)
    monkeypatch.setattr(api_content_loop, "_resource_candidate_for_account", lambda account_key: None)
    monkeypatch.setattr(api_content_loop, "is_title_used", lambda *args, **kwargs: False)
    monkeypatch.setattr(api_content_loop.api_creator_assistant, "topic_propose3", lambda body: {
        "candidates": [{"title": "土地大棚现场核验面积价格配套", "hook_first3s": "先报地区", "source_signal": "🎯 症状命中"}],
    })
    monkeypatch.setattr(api_content_loop.api_daily_ops, "_load_playbook", lambda force_reload=False: {"learnings": {}})
    monkeypatch.setattr(
        api_content_loop.api_creator_assistant,
        "calculate_macro_topic_performance",
        lambda days=7: {},
    )
    candidate = api_content_loop._pick_candidate("douyin_1", {}, set())
    assert candidate["title"] == "土地大棚现场核验面积价格配套"


def test_repeated_propose_signal_loses_the_next_account(monkeypatch, tmp_path):
    _silence_scoring(monkeypatch)

    def propose(body):
        suffix = "甲" if body["platform"] == "douyin" else "乙"
        return {"candidates": [
            {"rank": 1, "title": f"农业热点采购{suffix}", "hook_first3s": "先看采购", "source_signal": "🔥 热点借势"},
            {"rank": 2, "title": f"农业知识库采购{suffix}", "hook_first3s": "先看采购", "source_signal": "📚 RAG 命中"},
        ]}

    monkeypatch.setattr(api_content_loop.api_creator_assistant, "topic_propose3", propose)
    state = _round_state(tmp_path)
    state["lanes"] = {"policy", "solar_term"}
    state["season_used"] = {"supply": 9, "inspection": 9}
    used = set()
    first = api_content_loop._pick_candidate("douyin_2", {}, used, round_state=state)
    second = api_content_loop._pick_candidate("wechat_2", {}, used, round_state=state)
    assert "RAG" in first["source_signal"]
    assert "热点" in second["source_signal"]


def test_signal_penalty_is_thirty_points(monkeypatch):
    _silence_scoring(monkeypatch)
    candidate = {"title": "农业热点供应今天怎么对", "source_signal": "🔥 热点借势", "hook_first3s": "先看供应"}
    plain = {"lanes": set(), "signals": set()}
    penalized = {"lanes": set(), "signals": {"hot"}}
    base, _ = api_content_loop._score_candidate("wechat_2", candidate, {}, round_state=plain)
    score, reasons = api_content_loop._score_candidate("wechat_2", candidate, {}, round_state=penalized)
    assert base - score == 30
    assert "本轮信号已用" in reasons


def test_bind_queue_opens_round_state_and_dry_run_does_not(monkeypatch):
    import api_client_conversion
    import api_resource_management

    seen = []
    enqueued = {"count": 0}

    def spy(key, diagnosis, used, round_state=None):
        seen.append(round_state)
        return {
            "title": f"{key}农业选题",
            "hook_first3s": "先说结论",
            "structure": "结论",
            "content_kind": "knowledge",
        }

    matrix = {
        key: {
            "id": f"acc-{key}",
            "platform": "wechat_channels" if key.startswith("wechat") else "douyin",
            "slot": key.rsplit("_", 1)[-1],
            "nickname": key,
            "publish_auth_status": "本地已授权",
        }
        for key in api_content_loop.ACCOUNT_KEYS
    }
    saved_rotation = []
    monkeypatch.setattr(api_content_loop, "_matrix_accounts", lambda: matrix)
    monkeypatch.setattr(api_content_loop, "_diagnose_all", lambda: {})
    monkeypatch.setattr(api_content_loop, "_pick_candidate", spy)
    monkeypatch.setattr(api_client_conversion, "enqueue_due_faq_topics", lambda *args, **kwargs: enqueued.__setitem__("count", enqueued["count"] + 1))
    monkeypatch.setattr(api_content_loop.api_creator_assistant, "peek_queued_topics", lambda: [])
    monkeypatch.setattr(api_resource_management, "list_profiles", lambda public=False: [])
    monkeypatch.setattr(policy_topic_feed, "save_topic_rotation", lambda *args, **kwargs: saved_rotation.append(args))

    api_content_loop.build_account_plans()
    assert enqueued["count"] == 0
    assert seen and all(item is None for item in seen)

    seen.clear()
    api_content_loop.build_account_plans(bind_queue=True)
    assert enqueued["count"] == 1
    assert seen and all(isinstance(item, dict) for item in seen)
    assert all(item["season_count"] == 0 or "lanes" in item for item in seen)
    assert saved_rotation == []


def test_policy_miss_falls_to_the_next_real_lane(monkeypatch, tmp_path):
    _silence_scoring(monkeypatch)

    def broken(url):
        raise TimeoutError("down")

    state = _round_state(tmp_path, fetcher=broken)
    pick = api_content_loop._pick_candidate("douyin_3", {}, set(), round_state=state)
    assert pick["lane"] == "solar_term"
    assert "霜降" in pick["title"]
    assert "第十七条" not in pick["hook_first3s"]
    assert "2026-10-23" in pick["hook_first3s"]
    assert not state["policy_cache_path"].exists()
    assert state["rotation"]["douyin_3"] == 2


def test_own_season_bank_exhausted_uses_the_other_audience(monkeypatch, tmp_path):
    _silence_scoring(monkeypatch)
    state = _round_state(tmp_path)
    state["season_used"] = {"inspection": 2}
    pick = api_content_loop._pick_candidate("douyin_1", {}, set(), round_state=state)
    assert pick["lane"] == "season"
    assert "秋粮上市" in pick["title"]


def test_next_round_rotates_each_account_to_another_lane(monkeypatch, tmp_path):
    _silence_scoring(monkeypatch)
    state = _round_state(tmp_path)
    used = set()
    for key in api_content_loop.ACCOUNT_KEYS:
        api_content_loop._pick_candidate(key, {}, used, round_state=state)
    nxt = _round_state(tmp_path)
    nxt["rotation"] = dict(state["rotation"])
    used_next = set()
    second = {
        key: api_content_loop._pick_candidate(key, {}, used_next, round_state=nxt)
        for key in api_content_loop.ACCOUNT_KEYS
    }
    assert second["douyin_1"]["lane"] == "policy"
    assert EXCERPT in second["douyin_1"]["hook_first3s"]
    assert second["douyin_2"]["lane"] == "solar_term"
    assert second["douyin_2"]["title"].startswith("成都")
    assert "霜降" in second["douyin_2"]["title"]
    assert second["douyin_3"]["lane"] == "season"
    assert "秋收之后" in second["douyin_3"]["title"]
    assert second["wechat_1"]["lane"] == "season"
    assert "秋收进场" in second["wechat_1"]["title"]
    assert second["wechat_2"]["lane"] == "season"
    assert "秋粮上市" in second["wechat_2"]["title"]
    assert second["wechat_3"]["lane"] == "season"
    assert "秋粮收购" in second["wechat_3"]["title"]
    assert len({item["title"] for item in second.values()}) == 6


def test_queue_and_boost_stay_ahead_of_diversity(monkeypatch, tmp_path):
    import api_client_conversion
    import api_resource_management

    _silence_scoring(monkeypatch)
    saved = {}

    def save(rotation, path=None):
        saved["rotation"] = dict(rotation)
        saved["path"] = path

    matrix = {
        key: {
            "id": f"acc-{key}",
            "platform": "wechat_channels" if key.startswith("wechat") else "douyin",
            "slot": key.rsplit("_", 1)[-1],
            "nickname": key,
            "publish_auth_status": "本地已授权",
        }
        for key in api_content_loop.ACCOUNT_KEYS
    }
    monkeypatch.setattr(api_content_loop, "_matrix_accounts", lambda: matrix)
    monkeypatch.setattr(api_content_loop, "_diagnose_all", lambda: {})
    monkeypatch.setattr(api_client_conversion, "enqueue_due_faq_topics", lambda *args, **kwargs: None)
    monkeypatch.setattr(api_content_loop.api_creator_assistant, "peek_queued_topics", lambda: [{
        "id": "faq-1",
        "status": "queued",
        "account_plan_key": "douyin_1",
        "title": "农户答疑：连体大棚还有没有",
        "hook_first3s": "先问还有没有棚",
        "source": "community_faq.lead",
    }])
    monkeypatch.setattr(api_resource_management, "list_profiles", lambda public=False: [{
        "ylh_id": "YLHTD2026102101",
        "title": "青白江25亩在售",
        "growth_status": "boost",
        "growth_score": 90,
        "media_files": [{"classification": "business", "public_visible": True, "path": "/tmp/a.jpg"}],
    }])
    monkeypatch.setattr(api_content_loop, "_round_day", lambda round_state: DAY)
    monkeypatch.setattr(policy_topic_feed, "load_topic_rotation", lambda path=None: {})
    monkeypatch.setattr(policy_topic_feed, "save_topic_rotation", save)
    import viral_brief
    monkeypatch.setattr(viral_brief, "load_viral_brief", lambda *args, **kwargs: None)
    monkeypatch.setattr(policy_topic_feed, "latest_policy_candidate", lambda *args, **kwargs: policy_topic_feed.interpret_policy({
        "org": "农业农村部",
        "title": "农业农村部关于耕地保护的通知",
        "url": "https://www.gov.cn/zhengce/202610/t20261020_2.htm",
        "published_at": "2026-10-20",
        "excerpt": EXCERPT,
    }))

    plans, seeds = api_content_loop.build_account_plans(bind_queue=True)
    by_key = {plan["account_key"]: plan for plan in plans}
    seed_by = {seed["account_plan_key"]: seed for seed in seeds}
    assert by_key["douyin_1"]["title"] == "农户答疑：连体大棚还有没有"
    assert by_key["douyin_1"]["topic_lane"] == ""
    assert seed_by["douyin_1"]["evidence_manifest"]["level"] == "queued_topic"
    assert by_key["douyin_2"]["title"] == "土地资源 青白江25亩在售"
    assert by_key["douyin_2"]["topic_lane"] == ""
    assert by_key["douyin_2"]["content_kind"] == "resource"
    assert seed_by["douyin_2"]["evidence_manifest"]["level"] == "verified_asset"
    assert by_key["douyin_3"]["topic_lane"] == "policy"
    assert EXCERPT in by_key["douyin_3"]["candidate"]["hook_first3s"]
    assert by_key["wechat_1"]["topic_lane"] == "season"
    assert "秋收之后" in by_key["wechat_1"]["title"]
    assert by_key["wechat_2"]["topic_lane"] == "season"
    assert "秋粮上市" in by_key["wechat_2"]["title"]
    assert by_key["wechat_3"]["topic_lane"] == "solar_term"
    assert "霜降" in by_key["wechat_3"]["title"]
    assert "douyin_1" not in saved["rotation"]
    assert "douyin_2" not in saved["rotation"]
    assert saved["rotation"]["douyin_3"] == 1
    assert saved["rotation"]["wechat_3"] == 1
    assert saved["path"] is None


def test_topic_rotation_file_roundtrip(tmp_path):
    path = tmp_path / "topic_rotation.json"
    before = policy_topic_feed.ROTATION_FILE.read_bytes() if policy_topic_feed.ROTATION_FILE.exists() else None
    policy_topic_feed.save_topic_rotation({"douyin_1": 1, "wechat_3": 4, "stray": 1}, path)
    loaded = policy_topic_feed.load_topic_rotation(path)
    assert loaded["douyin_1"] == 1
    assert loaded["wechat_3"] == 1
    assert "stray" not in loaded
    after = policy_topic_feed.ROTATION_FILE.read_bytes() if policy_topic_feed.ROTATION_FILE.exists() else None
    assert after == before


VIRAL_FIXTURE = """
📊 一、昨日三农大盘与爆款速览

昨日全网助农互动量突破 2280 万。完播互动率攀升至 6.1%。

🔍 二、核心爆款深度拆解

案例一：极致爆汁·《四川蒲江树熟爱媛，徒手一捏果汁像瀑布一样流》（点赞 28.6万）
• 黄金前3秒：果园里撕开薄皮，单手一捏，果汁喷出来。测糖仪实测15.2度。
• 核心情绪钩子：用手捏爆汁的解压感，击中想喝一口鲜的人。

案例二：外丑内甜·《大凉山丑苹果切开全是冰糖心》（点赞 24.1万）
• 黄金前3秒：切开粗糙的苹果，截面是透亮的糖心，咬下去脆响。海拔2600米。
• 核心情绪钩子：皮丑和里面甜的反差。

💡 三、结合我们业务的复刻脚本文案

【选题：深山蜂桶蜂蜜，割开封盖看拉丝】

镜1：
台词：深山蜂桶割开，先看蜜拉不拉丝。

🎯 四、今日执行建议

1. 备选 12 段素材，今日 14:00 前生成 3 套。

签发：短视频矩阵官 · 内容增长部 · 2026-10-21 05:05
"""


def _viral_state(tmp_path, monkeypatch):
    import viral_brief

    _silence_scoring(monkeypatch)
    report = tmp_path / "brief.md"
    report.write_text(VIRAL_FIXTURE, encoding="utf-8")
    state = _round_state(tmp_path)
    state["viral_brief"] = viral_brief.load_viral_brief(DAY, path=report)
    return state


def test_viral_brief_strips_metrics(tmp_path):
    import os
    import viral_brief
    from datetime import datetime

    report = tmp_path / "短视频爆款拆解与创作建议_20261021.md"
    report.write_text(VIRAL_FIXTURE, encoding="utf-8")
    brief = viral_brief.load_viral_brief(DAY, report_dir=tmp_path)
    assert brief is not None
    assert len(brief["angles"]) == 3
    dumped = json.dumps(brief, ensure_ascii=False)
    for token in ("28.6", "24.1", "15.2", "6.1", "2280", "2600"):
        assert token not in dumped
    assert "爱媛" in brief["angles"][0]["title"]
    assert "苹果" in brief["angles"][1]["title"]
    assert "蜂蜜" in brief["angles"][2]["title"]

    stale = tmp_path / "stale"
    stale.mkdir()
    previous = stale / "短视频爆款拆解与创作建议_20261020.md"
    previous.write_text(VIRAL_FIXTURE, encoding="utf-8")
    old = datetime(2026, 10, 19, 5, 0).timestamp()
    os.utime(previous, (old, old))
    assert viral_brief.load_viral_brief(DAY, report_dir=stale) is None
    assert viral_brief.load_viral_brief(DAY, report_dir=tmp_path / "missing") is None


def test_fresh_brief_leads_open_accounts_and_keeps_policy_solar(monkeypatch, tmp_path):
    state = _viral_state(tmp_path, monkeypatch)
    assert state["viral_brief"]
    used = set()
    picks = {
        key: api_content_loop._pick_candidate(key, {}, used, round_state=state)
        for key in api_content_loop.ACCOUNT_KEYS
    }
    assert picks["douyin_1"]["lane"] == "viral_brief"
    assert "爱媛" in picks["douyin_1"]["title"]
    assert picks["douyin_2"]["lane"] == "viral_brief"
    assert picks["douyin_2"]["title"].startswith("成都")
    assert "苹果" in picks["douyin_2"]["title"]
    assert picks["wechat_1"]["lane"] == "viral_brief"
    assert "蜂蜜" in picks["wechat_1"]["title"]
    assert picks["douyin_3"]["lane"] == "policy"
    assert EXCERPT in picks["douyin_3"]["hook_first3s"]
    assert picks["douyin_3"]["evidence_manifest"]["creative_direction"]["method"]
    assert "opening_action" not in picks["douyin_3"]["evidence_manifest"]["creative_direction"]
    assert picks["wechat_3"]["lane"] == "solar_term"
    assert "霜降" in picks["wechat_3"]["title"]
    assert picks["wechat_2"]["lane"] == "season"
    assert "秋粮上市" in picks["wechat_2"]["title"]
    blob = json.dumps({key: {"title": item["title"], "hook": item["hook_first3s"]} for key, item in picks.items()}, ensure_ascii=False)
    for token in ("28.6", "15.2", "2600", "6.1%", "2280"):
        assert token not in blob
    assert "douyin_1" not in (state.get("rotation") or {})
    assert state["rotation"]["douyin_3"] == 1
    assert state["rotation"]["wechat_2"] == 1
    assert state["rotation"]["wechat_3"] == 1
    assert len({item["title"] for item in picks.values()}) == 6


def test_resource_still_beats_viral_brief(monkeypatch, tmp_path):
    state = _viral_state(tmp_path, monkeypatch)
    monkeypatch.setattr(api_content_loop, "_resource_candidate_for_account", lambda account_key: {
        "title": "青白江25亩现场核验",
        "hook_first3s": "先报地区",
        "content_kind": "resource",
        "ylh_id": "YLHTD2026091501",
    })
    candidate = api_content_loop._pick_candidate("douyin_1", {}, set(), round_state=state)
    assert candidate["title"] == "青白江25亩现场核验"
    assert not state.get("viral_used")
    assert "viral_brief" not in state["lanes"]


def test_viral_row_and_reshape_drop_metrics(monkeypatch):
    import viral_brief

    angle = {
        "title": "农产品爱媛，先看这一口",
        "action": "果园里撕开薄皮，单手一捏，果汁喷出来",
        "emotion": "想喝一口鲜",
    }
    brief = {"day": "2026-10-21", "path": "brief.md", "emotion": "想喝一口鲜"}
    candidate = viral_brief.candidate_from_angle(angle, "douyin_1", brief)
    row = api_daily_ops._build_row({
        "title": candidate["title"],
        "asr_text": candidate["hook_first3s"],
        "source": "三农",
        "author_name": "芋灵辉",
        "video_url": "content-loop://viral",
        "evidence_manifest": candidate["evidence_manifest"],
    }, 1)
    assert "15.2" not in row["copywriting"]
    assert "点赞" not in row["copywriting"]
    assert "果汁喷出来" in row["copywriting"]

    monkeypatch.setattr(api_daily_ops, "_build_account_prompt", lambda *args, **kwargs: "账号档案")

    def invented(prompt, **kwargs):
        assert "果汁喷出来" in prompt
        assert "不写点赞" in prompt
        return json.dumps({
            "title": "农产品爱媛测糖15.2度",
            "copywriting": "这箱点赞28.6万，糖度15.2度，海拔2600米。",
            "topic": "#农产品 #芋灵辉",
        }, ensure_ascii=False)

    monkeypatch.setattr("api_agri.call_writing", invented)
    rejected = api_daily_ops._reshape_copy_for_account(
        "douyin_1",
        row["title"],
        row["copywriting"],
        evidence_manifest=candidate["evidence_manifest"],
    )
    assert rejected is None


def test_policy_row_keeps_excerpt_and_reshape_rejects_invented_clause(monkeypatch):
    manifest = {
        "level": "official_source",
        "generation_mode": "excerpt_bound",
        "sources": [{
            "type": "official_policy",
            "title": "农业农村部关于耕地保护的通知",
            "author": "农业农村部",
            "published_at": "2026-10-20",
            "excerpt": EXCERPT,
            "source_url": "https://www.gov.cn/zhengce/202610/t20261020_2.htm",
        }],
    }
    row = api_daily_ops._build_row({
        "title": "农业政策核对：农业农村部关于耕地保护的通知",
        "asr_text": f"页面原句是：{EXCERPT}",
        "source": "三农",
        "author_name": "芋灵辉",
        "video_url": "content-loop://test",
        "evidence_manifest": manifest,
    }, 1)
    assert EXCERPT in row["copywriting"]
    assert "第十七条" not in row["copywriting"]
    assert "500元" not in row["copywriting"]
    assert row["raw"]["evidence_manifest"]["level"] == "official_source"

    checklist = api_daily_ops._build_row({
        "title": "霜降前，粮食归仓先核烘干和仓容",
        "asr_text": "霜降是2026-10-23。归仓前先核烘干能力和仓容。",
        "source": "三农",
        "author_name": "芋灵辉",
        "video_url": "content-loop://solar",
        "evidence_manifest": {
            "level": "solar_term",
            "generation_mode": "checklist",
            "sources": [{"type": "solar_term", "excerpt": "霜降是2026-10-23。归仓前先核烘干能力和仓容"}],
        },
    }, 1)
    assert "2026-10-23" in checklist["copywriting"]
    assert "30亩" not in checklist["copywriting"]

    monkeypatch.setattr(api_daily_ops, "_build_account_prompt", lambda *args, **kwargs: "账号档案")
    monkeypatch.setattr(api_daily_ops, "_score_title_quality", lambda *args, **kwargs: {"score": 90, "passed": True})
    monkeypatch.setattr(api_daily_ops, "_score_copy_quality", lambda *args, **kwargs: {"score": 90, "passed": True})

    def invented(prompt, **kwargs):
        assert EXCERPT in prompt
        assert "全抽象" not in prompt
        return json.dumps({
            "title": "农业政策核对先看原文",
            "copywriting": "根据第十七条，每亩补贴500元，大家赶紧申报，评论区留地区我告诉你怎么填表。",
            "topic": "#农业政策 #芋灵辉",
        }, ensure_ascii=False)

    monkeypatch.setattr("api_agri.call_writing", invented)
    rejected = api_daily_ops._reshape_copy_for_account(
        "douyin_3",
        row["title"],
        row["copywriting"],
        evidence_manifest=manifest,
    )
    assert rejected is None

    def grounded(prompt, **kwargs):
        return json.dumps({
            "title": "农业政策核对先看页面原句",
            "copywriting": EXCERPT + "。对不上就不套用。以发布页面原文为准。评论区留地区和作物。",
            "topic": "#农业政策 #芋灵辉",
        }, ensure_ascii=False)

    monkeypatch.setattr("api_agri.call_writing", grounded)
    monkeypatch.setattr("api_agri.verify_asr_scripts", lambda rows, skip_learning=True: [{"verdict": "pass", "score": 90}])
    accepted = api_daily_ops._reshape_copy_for_account(
        "douyin_3",
        row["title"],
        row["copywriting"],
        evidence_manifest=manifest,
    )
    assert accepted is not None
    assert EXCERPT in accepted["copywriting"]
    assert "第十七条" not in accepted["copywriting"]


def _viral_row(title, action):
    import viral_brief

    brief = {"day": "2026-10-21", "path": "brief.md", "emotion": ""}
    candidate = viral_brief.candidate_from_angle(
        {"title": title, "action": action, "emotion": ""},
        "douyin_1",
        brief,
    )
    return api_daily_ops._build_row({
        "title": candidate["title"],
        "asr_text": candidate["hook_first3s"],
        "source": "三农",
        "author_name": "芋灵辉",
        "video_url": "content-loop://viral",
        "evidence_manifest": candidate["evidence_manifest"],
    }, 1)


def test_opening_visual_follows_each_days_action():
    import viral_brief

    citrus = viral_brief.opening_visual(
        "农产品四川蒲江树熟爱媛38号，先看这一口",
        "第一视角在沉甸甸压弯枝头的柑橘园里，果刀轻划薄皮一撕到底，单手用力一攥",
    )
    apple = viral_brief.opening_visual(
        "农产品大凉山高海拔丑苹果一口脆甜爆汁，先看这一口",
        "特写一颗满是风蚀斑点、表皮粗糙的野苹果，随着清脆横刀切开声",
    )
    honey = viral_brief.opening_visual("农产品深山蜂桶蜂蜜，先看这一口", "竹刀切入圆木蜂桶，巢蜜整块割下")
    lotus = viral_brief.opening_visual("农产品深泥嫩藕，先看这一口", "双手在泥浆深处猛然拔出一整根嫩藕")
    fish = viral_brief.opening_visual("农产品高山鲜鲈，先看这一口", "深水抄网猛然捞起青背鲈鱼，溅起水花")
    vague = viral_brief.opening_visual("农产品这笔账先核对", "先把收购标准和回款周期核对清楚")
    lotus_long = viral_brief._short_action(
        "第一视角身穿防水连体皮衩深陷齐腰黑烂泥塘，高压水枪伴随双手在泥浆深处猛然拔出一整根一米多长的嫩藕，配台词“别嫌泥脏”"
    )
    drying = viral_brief.opening_visual("霜降柿子", "第一视角穿过挂满红彤彤柿子的百年古树，镜头推向晾晒竹架")
    assert "拔出" in lotus_long and "藕" in lotus_long and "配台词" not in lotus_long
    assert drying and "persimmon" in drying["queries"][0]["query"] and "sun dry" in drying["queries"][0]["query"]
    assert citrus["queries"][0]["query"] == "citrus orange peel squeeze juice closeup"
    assert apple["queries"][0]["query"] == "apple cut cross section juicy knife closeup"
    assert "honeycomb" in honey["queries"][0]["query"]
    assert "lotus root" in lotus["queries"][0]["query"]
    assert "bass" in fish["queries"][0]["query"]
    assert vague is None
    assert len({citrus["kind"], apple["kind"], honey["kind"], lotus["kind"], fish["kind"]}) == 5
    assert citrus["anchors"][0]["opening"] is True
    assert "撕开" in citrus["anchors"][0]["anchor"] and "一攥" in citrus["anchors"][0]["anchor"]
    assert "切开" in apple["anchors"][0]["anchor"]
    assert "果园" not in fish["scene"] and "鱼塘" in fish["scene"]
    assert "泥塘" in lotus["scene"]
    for pack in (citrus, apple, honey, lotus, fish):
        text = " ".join(item["anchor"] for item in pack["anchors"]) + pack["scene"]
        queries = " ".join(item["query"] for item in pack["queries"])
        assert "蒲江" not in text and "蒲江" not in queries
        assert "凉山" not in text and "凉山" not in queries
        assert "糖度" not in text and "海拔" not in text
        assert "sugar" not in queries
        assert "包装" not in text


def test_viral_row_locks_first_shot_and_stock_query(monkeypatch):
    import stock_materials

    citrus = _viral_row(
        "农产品四川蒲江树熟爱媛38号，先看这一口",
        "第一视角在沉甸甸压弯枝头的柑橘园里，果刀轻划薄皮一撕到底，单手用力一攥",
    )
    apple = _viral_row(
        "农产品大凉山高海拔丑苹果一口脆甜爆汁，先看这一口",
        "特写一颗满是风蚀斑点、表皮粗糙的野苹果，随着清脆横刀切开声",
    )
    honey = _viral_row("农产品深山蜂桶蜂蜜，先看这一口", "竹刀切入圆木蜂桶，巢蜜整块割下")
    vague = _viral_row("农产品这笔账先核对", "先把收购标准和回款周期核对清楚")
    assert citrus["raw"]["visual_lock"] is True
    assert "撕开" in citrus["raw"]["forced_visual_anchors"][0]["anchor"]
    assert apple["raw"]["forced_visual_anchors"][0]["opening"] is True
    assert "honeycomb" in honey["raw"]["slot_visual_queries"][0]["query"]
    assert "果园" not in honey["raw"]["visual_scene"]
    assert "visual_lock" not in vague["raw"]
    plans = stock_materials.plan_slots_for_video_row(apple, account_key="douyin_2", needed_slots=6, image_count=2)
    assert plans[0]["media_type"] == "video"
    assert plans[0]["primary_query"] == "apple cut cross section juicy knife closeup"
    assert "farmland" not in plans[0]["primary_query"]
    assert all("凉山" not in plan["primary_query"] for plan in plans)
    citrus_plans = stock_materials.plan_slots_for_video_row(citrus, account_key="douyin_1", needed_slots=6, image_count=2)
    assert citrus_plans[0]["primary_query"] == "citrus orange peel squeeze juice closeup"
    assert citrus_plans[0]["media_type"] == "video"

    meta = {
        "visual_lock": True,
        "anchors": apple["raw"]["forced_visual_anchors"],
        "evolution_profile": {"top_risks": ["hand_anatomy"]},
        "geo_enable": "中国果园近景",
        "geo_neg": "地名标牌",
        "title": apple["title"],
        "topic": "苹果",
        "creative_brief": {},
    }
    timeline = api_daily_ops._plan_media_timeline(meta, 3, 2)
    assert timeline[0] == "video"
    assert timeline.count("video") == 2
    prompt = api_daily_ops._build_variant_prompt(meta, 0)
    assert "切开" in prompt
    assert "【人物策略·本镜需要人物】" in prompt
    assert "【图片严格绑定】" in prompt
    assert "禁止人物和手部" not in prompt
    assert "一只结构完整的手" in prompt
