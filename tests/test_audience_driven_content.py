import api_daily_ops


def test_all_six_accounts_have_actionable_audience_drivers():
    expected = {
        "douyin_1", "douyin_2", "douyin_3",
        "wechat_1", "wechat_2", "wechat_3",
    }
    assert set(api_daily_ops.ACCOUNT_AUDIENCE_DRIVERS) == expected
    for driver in api_daily_ops.ACCOUNT_AUDIENCE_DRIVERS.values():
        assert driver["core_concerns"]
        assert driver["content_promises"]
        assert driver["formats"]


def test_account_prompt_injects_real_profile_concern_and_format(monkeypatch):
    monkeypatch.setattr(
        api_daily_ops,
        "_latest_audience_profile",
        lambda _key: {"age": "31-50岁占69%", "gender": "男性90%"},
    )
    prompt = api_daily_ops._build_account_prompt("douyin_1")
    assert "真实粉丝画像" in prompt
    assert "31-50岁占69%" in prompt
    assert "资源是不是真的" in prompt
    assert "现场走一遍" in prompt
    assert "每条只选1个核心关注" in prompt


def test_reshape_quality_gate_is_eighty_points():
    import inspect

    source = inspect.getsource(api_daily_ops._reshape_copy_for_account)
    assert 'title_quality["score"] < 80' in source
    assert 'copy_quality["score"] < 80' in source


def test_content_brief_turns_topic_into_one_format_and_truth_label():
    brief = api_daily_ops._build_content_strategy_brief(
        "douyin_3",
        "包地合同出现这句话，签字前先停一下",
        "先核验权属，再检查违约责任和地上设施归属，收藏这份签字清单。",
        {"source_type": "ai_generated", "rag_provenance": {"source": "农业知识库"}},
    )
    assert brief["pillar"] == "合同拆雷"
    assert brief["presentation_format"] == "条款高亮拆解"
    assert brief["ai_disclosure"] == "AI演示｜非真实资源现场"
    assert brief["score"] >= 80
    assert brief["gate_passed"] is True


def test_ai_media_prompts_carry_strategy_and_no_fake_scene_boundary():
    meta = {
        "anchors": [{"anchor": "合拢的合同资料夹", "sentence": "签字前先核验合同", "shot_type": "特写"}],
        "topic": "土地合同",
        "title": "合同签字前先停一下",
        "geo_enable": "中国乡村农业现场",
        "geo_neg": "",
        "evolution_profile": {},
        "creative_brief": {
            "presentation_format": "条款高亮拆解",
            "visual_sequence": "危险条款变红→白话翻译→签字前清单",
            "ai_disclosure": "AI演示｜非真实资源现场",
        },
    }
    image_prompt = api_daily_ops._build_variant_prompt(meta, 0)
    video_prompt = api_daily_ops._grok_text_video_prompt(meta, 0)
    for prompt in (image_prompt, video_prompt):
        assert "AI演示｜非真实资源现场" in prompt
        assert "不得" in prompt
    assert "条款高亮拆解" in image_prompt


def test_daily_benchmark_prefers_verified_live_low_fan_breakout():
    candidates = api_daily_ops._benchmark_candidates([
        {"title": "土地合同避坑", "author_name": "甲", "video_url": "https://www.douyin.com/video/1", "followers": 100, "digg_count": 60, "comment_count": 10},
        {"title": "农业政策介绍", "author_name": "乙", "video_url": "https://www.douyin.com/video/2", "followers": 10000, "digg_count": 100, "comment_count": 10},
        {"title": "无直链样本", "author_name": "丙"},
    ])
    assert len(candidates) == 2
    assert candidates[0]["author_name"] == "甲"
    assert candidates[0]["breakout_ratio"] == 0.7


def test_benchmark_fallback_is_traceable_and_forbids_copying():
    ref = api_daily_ops._select_benchmark_reference("douyin_3", "土地合同怎么签", "检查违约条款", [])
    assert ref["selection_mode"] == "verified_fallback"
    assert ref["video_url"].startswith("https://www.douyin.com/video/")
    assert "不复制原文" in ref["imitation_boundary"]


def test_ai_short_drama_has_disclosure_characters_and_four_beats():
    brief = None
    for idx in range(30):
        candidate = api_daily_ops._build_content_strategy_brief(
            "douyin_2", f"采购保证金骗局揭秘{idx}", "对方催交保证金，先验真再付款。", {"source_type": "ai_generated"}
        )
        if candidate["presentation_mode"] == "ai_short_drama":
            brief = candidate
            break
    assert brief is not None
    assert brief["ai_disclosure"] == "AI短剧情景演示｜人物与事件均为虚构"
    assert len(brief["drama_blueprint"]["characters"]) == 3
    assert len(brief["drama_blueprint"]["beats"]) == 4
