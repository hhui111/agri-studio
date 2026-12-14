"""短剧 action 必须回到 8899 网关，并且写读都进令牌闸。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_gateway_dispatches_and_gates_short_drama():
    text = (ROOT / "agri_studio.py").read_text(encoding="utf-8")
    assert 'startswith("short_drama_")' in text
    assert "SHORT_DRAMA_WRITE_ACTIONS" in text
    assert "SHORT_DRAMA_READ_ACTIONS" in text
    for action in (
        "short_drama_get_script",
        "short_drama_get_status",
        "short_drama_render",
        "short_drama_save_script",
        "short_drama_qa",
        "short_drama_ai_generate",
        "short_drama_flow_generate",
        "short_drama_create_project",
    ):
        assert action in text


def test_short_drama_router_rejects_unknown_action():
    import api_short_drama

    result = api_short_drama.route("short_drama_not_a_real_action", {})
    assert result["success"] is False
    assert "Unknown short drama action" in result["error"]
