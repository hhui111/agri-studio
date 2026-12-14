#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试 T2I -> I2V 视频流水线与视觉审计乱码/物理缺陷一票否决机制。"""

import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import api_ai_media_generation as mg
from prompt_text_policy import (
    PHYSICAL_REALISM_POLICY,
    READABLE_TEXT_NEGATIVE_ZH,
    normalize_visual_prompt,
)


def test_prompt_text_policy_includes_physical_realism():
    prompt = normalize_visual_prompt("无人机在绿油油的麦田上空作业")
    assert "遵循现实物理学规律" in prompt
    assert "反重力漂浮" in READABLE_TEXT_NEGATIVE_ZH
    assert "物体穿模" in READABLE_TEXT_NEGATIVE_ZH
    assert "伪造文字" in READABLE_TEXT_NEGATIVE_ZH


def test_visual_audit_fatal_keywords_detects_physics_and_gibberish():
    assert mg._is_fatal_audit_issue("画面中出现明显的反重力漂浮农机") is True
    assert mg._is_fatal_audit_issue("拖拉机履带与地面穿模严重") is True
    assert mg._is_fatal_audit_issue("背景牌匾出现无法阅读的外星文乱码") is True
    assert mg._is_fatal_audit_issue("存在伪造文字字符块") is True
    assert mg._is_fatal_audit_issue("未出现穿模现象") is False


def test_visual_audit_rejects_ocr_detected_text_hard_fail():
    audit_with_ocr = {
        "score": 85,
        "ocr_text": ["XYZ123", "外星伪字"],
        "issues": [],
        "passed": True,
    }
    passed = mg._visual_audit_passed(audit_with_ocr)
    assert passed is False
    assert audit_with_ocr["passed"] is False
    assert any("未经允许的文字或乱码伪文字" in str(i) for i in audit_with_ocr.get("fatal_issues", []))


def test_visual_audit_rejects_physics_issue():
    audit_with_physics = {
        "score": 80,
        "ocr_text": [],
        "issues": ["农机轮子出现融化变形与穿模"],
        "passed": True,
    }
    passed = mg._visual_audit_passed(audit_with_physics)
    assert passed is False
    assert audit_with_physics["passed"] is False
    assert "农机轮子出现融化变形与穿模" in audit_with_physics.get("fatal_issues", [])


def test_video_i2v_payload_structure(tmp_path):
    img_file = tmp_path / "test_frame.png"
    img_file.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
    
    payload = mg._video_i2v_payload(str(img_file), "推拉镜头，遵循物理规律", "9:16", 5)
    assert payload["model"] == mg.VIDEO_I2V_MODEL
    assert payload["input"]["prompt"] == "推拉镜头，遵循物理规律"
    assert payload["input"]["image_url"].startswith("data:image/png;base64,")
    assert payload["parameters"]["duration"] == 5


@patch("api_ai_media_generation.generate_image")
@patch("api_ai_media_generation.generate_video_i2v")
def test_generate_video_defaults_to_i2v_with_keyframe(mock_i2v, mock_img, tmp_path):
    fake_img_path = str(tmp_path / "keyframe.png")
    Path(fake_img_path).write_bytes(b"PNGDATA")
    
    mock_img.return_value = {
        "success": True,
        "media": {"path": fake_img_path},
    }
    mock_i2v.return_value = {
        "success": True,
        "type": "video",
        "model": "seedance-1.0-i2v",
        "media": {"path": "/fake/video.mp4"},
    }
    
    res = mg.generate_video("大田作业，真实写实", ratio="9:16", duration=5, workflow="i2v")
    assert res["success"] is True
    assert res["keyframe_path"] == fake_img_path
    mock_img.assert_called_once()
    mock_i2v.assert_called_once()

def test_build_drama_i2v_motion_prompt_scene_variations():
    from prompt_text_policy import build_drama_i2v_motion_prompt, DRAMA_MOTION_POLICY
    
    # 1. 人物场景
    p_person = build_drama_i2v_motion_prompt("一位中国农户正在查看柑橘长势")
    assert "眼神聚焦" in p_person or "呼吸起伏" in p_person
    assert "短剧视听节奏与体感动态准则" in p_person
    assert "严禁死板PPT式微动" in p_person

    # 2. 农机作业场景
    p_machine = build_drama_i2v_motion_prompt("大型拖拉机在麦田里平稳作业")
    assert "车轮贴地转动" in p_machine or "平稳向前" in p_machine

    # 3. 航拍风景大田
    p_landscape = build_drama_i2v_motion_prompt("无人机航拍千亩高标准农田全貌")
    assert "慢速推镜" in p_landscape or "微风吹拂" in p_landscape
