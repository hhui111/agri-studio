from pathlib import Path

from comfyui_generator import build_workflow
from prompt_text_policy import (
    CHINESE_PERSON_POLICY,
    TEXT_CARRIER_POLICY,
    enforce_chinese_people,
    normalize_negative_prompt,
    normalize_visual_prompt,
)


ROOT = Path(__file__).parents[1]


def test_old_document_prompt_keeps_layout_but_removes_readable_title_request():
    old = (
        "打印好的《浙江宅基地流转避坑须知》单页纸质清单摊开，"
        "加粗放大第一条文字，无文字无字幕无水印无logo"
    )

    fixed = normalize_visual_prompt(old)

    assert "浙江宅基地流转避坑须知" not in fixed
    assert "加粗放大第一条文字" not in fixed
    assert "加粗保留" not in fixed
    assert "无文字无字幕" not in fixed
    assert "排版纹理" in fixed
    assert "不可辨识" in fixed
    assert "空白" in fixed


def test_negative_prompt_blocks_readable_content_not_all_text_texture():
    fixed = normalize_negative_prompt("文字，字幕，水印，logo")

    assert not fixed.startswith("文字，")
    assert "清晰可辨识或乱码文字" in fixed
    assert "清晰数字" in fixed
    assert "字幕" in fixed


def test_english_comfy_default_does_not_ban_all_text_texture():
    fixed = normalize_negative_prompt("low quality, blurry, watermark, text, logo")

    assert ", text," not in fixed
    assert "readable or garbled text" in fixed


def test_all_active_generation_boundaries_use_shared_policy():
    expected_import = "from prompt_text_policy import"
    for relative in (
        "api_ai_media_generation.py",
        "api_agri.py",
        "comfyui_generator.py",
        "grok_generator.py",
        "image_manager.py",
    ):
        source = (ROOT / relative).read_text("utf-8")
        assert expected_import in source, relative

    assert "不得生成空白" in TEXT_CARRIER_POLICY


def test_active_prompt_sources_have_no_broad_negative_text_token():
    api_agri = (ROOT / "api_agri.py").read_text("utf-8")
    comfy = (ROOT / "comfyui_generator.py").read_text("utf-8")

    assert 'COMFY_NEG = ("文字，字幕' not in api_agri
    assert 'watermark, text, logo' not in comfy


def test_comfyui_boundary_repairs_old_saved_prompt_before_encoding():
    workflow = build_workflow(
        "红色证书正面展示《宅基地证》，无文字无字幕",
        "文字，字幕，水印，logo",
    )
    positive = workflow["4"]["inputs"]["text"]
    negative = workflow["5"]["inputs"]["text"]

    assert "宅基地证" not in positive
    assert "无文字无字幕" not in positive
    assert "不得生成空白白纸" in positive
    assert negative.startswith("清晰可辨识或乱码文字，清晰数字")


def test_visual_prompt_forces_authentic_chinese_east_asian_people():
    fixed = normalize_visual_prompt("中国乡村里一位农技人员正在查看作物")

    assert CHINESE_PERSON_POLICY in fixed
    assert "当代中国人" in fixed
    assert "东亚面孔" in fixed
    assert "欧美白人" in fixed
    assert fixed.count(CHINESE_PERSON_POLICY) == 1
    assert enforce_chinese_people(fixed) == fixed


def test_negative_prompt_rejects_westernized_people():
    fixed = normalize_negative_prompt("克隆脸，塑料肤质")

    assert "欧美白人" in fixed
    assert "西方面孔" in fixed
    assert "混血网红脸" in fixed


def test_grok_boundary_and_candidate_selector_enforce_chinese_people():
    source = (ROOT / "grok_generator.py").read_text("utf-8")

    assert "enforce_chinese_people(clean_prompt)" in source
    assert "中国东亚面孔" in source
