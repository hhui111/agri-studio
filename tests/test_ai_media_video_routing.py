import api_ai_media_generation


def test_mixed_media_routing_uses_current_models_and_endpoints():
    # v10.35.0：千问/dashscope 已全面下线，视频端点统一走火山 Ark Agent Plan。
    assert "ark.cn-beijing.volces.com" in api_ai_media_generation.VIDEO_BASE_URL
    assert "aliyuncs.com" not in api_ai_media_generation.VIDEO_BASE_URL
    assert api_ai_media_generation.IMAGE_MODEL == "nano-banana-flow"
    config = api_ai_media_generation.config_status()
    assert config["image_base_url"] == "https://ark.cn-beijing.volces.com/api/plan/v3"
    assert "aliyuncs.com" not in (config.get("video_base_url") or "")


def test_video_key_prefers_dedicated_video_key(monkeypatch):
    monkeypatch.setenv("AI_MEDIA_VIDEO_API_KEY", "dedicated-video-key")
    monkeypatch.setenv("ARK_API_KEY", "ark-key")
    assert api_ai_media_generation._video_api_key() == "dedicated-video-key"


def test_image_key_prefers_dedicated_ark_key(monkeypatch):
    monkeypatch.setenv("AI_IMAGE_ARK_API_KEY", "image-key")
    monkeypatch.setenv("ARK_API_KEY", "ark-key")
    assert api_ai_media_generation._image_api_key() == "image-key"


def test_no_qwen_dashscope_video_branch():
    """千问 happyhorse/dashscope 视频分支已移除：不再含 X-DashScope-Async / qwen-happyhorse。"""
    src = open(api_ai_media_generation.__file__, encoding="utf-8").read()
    assert "qwen-happyhorse" not in src
    assert "X-DashScope-Async" not in src
