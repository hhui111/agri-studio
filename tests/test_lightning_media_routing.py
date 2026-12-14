#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试 Lightning AI 媒体生成路由、算力降配安全与工作台日更循环接入。"""

from unittest.mock import MagicMock, patch
import pytest

import api_ai_media_generation
import api_daily_ops
import lightning_media_service


def test_lightning_media_service_config():
    status = lightning_media_service.config_status()
    assert "provider" in status
    assert status["provider"] == "lightning"
    assert "image_model" in status
    assert "video_model" in status


def test_daily_ops_video_engine_supports_lightning(monkeypatch):
    monkeypatch.setenv("DAILY_VIDEO_AI_VIDEO_ENGINE", "lightning")
    assert api_daily_ops._daily_ai_video_engine() == "lightning"

    monkeypatch.setenv("DAILY_VIDEO_AI_VIDEO_ENGINE", "lightai")
    assert api_daily_ops._daily_ai_video_engine() == "lightai"


def test_api_ai_media_generation_config_status_with_lightning(monkeypatch):
    monkeypatch.setattr(api_ai_media_generation, "MEDIA_PROVIDER", "lightning")
    cfg = api_ai_media_generation.config_status()
    assert cfg["provider"] == "lightning"
    assert "Lightning AI" in cfg["plan"]
    assert cfg["image_model"] == "z-image-turbo-6b"
    assert cfg["video_model"] == "wan2.1-i2v-14b"
    assert "lightning" in cfg


def test_generate_image_routes_to_lightning(monkeypatch, tmp_path):
    fake_img = tmp_path / "test.png"
    fake_img.write_bytes(b"fake_image_bytes")

    monkeypatch.setattr(api_ai_media_generation, "MEDIA_PROVIDER", "lightning")
    mock_gen = MagicMock(return_value={
        "success": True,
        "path": str(fake_img),
        "model": "z-image-turbo-6b",
        "media": {"path": str(fake_img), "type": "image"},
    })
    monkeypatch.setattr(lightning_media_service, "generate_image", mock_gen)
    monkeypatch.setattr(api_ai_media_generation, "_audit_ai_image", lambda p, pr: {"passed": True, "score": 90})
    monkeypatch.setattr(api_ai_media_generation, "_visual_audit_passed", lambda a: True)

    res = api_ai_media_generation.generate_image("农业大棚实景")
    assert res["success"] is True
    assert res["provider"] == "lightning"
    assert res["model"] == "z-image-turbo-6b"


def test_generate_video_i2v_routes_to_lightning(monkeypatch, tmp_path):
    fake_img = tmp_path / "test.png"
    fake_img.write_bytes(b"fake_image_bytes")
    fake_vid = tmp_path / "test.mp4"
    fake_vid.write_bytes(b"fake_video_bytes")

    monkeypatch.setattr(api_ai_media_generation, "MEDIA_PROVIDER", "lightning")
    mock_gen_i2v = MagicMock(return_value={
        "success": True,
        "path": str(fake_vid),
        "model": "wan2.1-i2v-14b",
        "media": {"path": str(fake_vid), "type": "video"},
    })
    monkeypatch.setattr(lightning_media_service, "generate_video_i2v", mock_gen_i2v)
    monkeypatch.setattr(api_ai_media_generation, "_audit_ai_video", lambda p, pr: {"passed": True, "score": 95})
    monkeypatch.setattr(api_ai_media_generation, "_visual_audit_passed", lambda a: True)

    res = api_ai_media_generation.generate_video_i2v(str(fake_img), "慢推镜头，水滴滑落")
    assert res["success"] is True
    assert res["provider"] == "lightning"
    assert res["model"] == "wan2.1-i2v-14b"


def test_zimage_remote_code_does_not_interpolate_out_path_locally():
    code = lightning_media_service._build_zimage_remote_code(
        "农业大棚", 1024, 576, "/teamspace/studios/this_studio/outputs/zimage_x.png"
    )
    assert "name 'out_path' is not defined" not in code
    assert 'print("SUCCESS:" + out_path)' in code
    assert "/teamspace/studios/this_studio/outputs/zimage_x.png" in code
    compile(code, "<zimage-remote>", "exec")


def test_lightning_image_failure_does_not_fallback_to_ark(monkeypatch):
    monkeypatch.setattr(api_ai_media_generation, "MEDIA_PROVIDER", "lightning")
    monkeypatch.setattr(api_ai_media_generation, "_media_setting", lambda name, default="": "0" if "FALLBACK" in name else default)
    mock_gen = MagicMock(return_value={"success": False, "error": "name 'out_path' is not defined", "model": "z-image-turbo"})
    monkeypatch.setattr(lightning_media_service, "generate_image", mock_gen)
    called = {"ark": False}

    def _boom(*args, **kwargs):
        called["ark"] = True
        raise AssertionError("must not fall back to Ark/DashScope")

    monkeypatch.setattr(api_ai_media_generation, "requests", MagicMock(post=_boom))
    res = api_ai_media_generation.generate_image("农业大棚实景")
    assert res["success"] is False
    assert res["provider"] == "lightning"
    assert "out_path" in res["error"]
    assert called["ark"] is False


def test_lightning_video_failure_does_not_fallback_to_dashscope(monkeypatch, tmp_path):
    fake_img = tmp_path / "frame.png"
    fake_img.write_bytes(b"fake")
    monkeypatch.setattr(api_ai_media_generation, "MEDIA_PROVIDER", "lightning")
    monkeypatch.setattr(
        api_ai_media_generation,
        "generate_image",
        MagicMock(return_value={"success": True, "media": {"path": str(fake_img)}}),
    )
    monkeypatch.setattr(
        api_ai_media_generation,
        "generate_video_i2v",
        MagicMock(return_value={"success": False, "error": "cloud 500", "provider": "lightning", "model": "wan2.1-i2v-14b"}),
    )
    called = {"t2v": False}

    def _boom(*args, **kwargs):
        called["t2v"] = True
        raise AssertionError("must not fall back to Alibaba T2V")

    monkeypatch.setattr("requests.post", _boom)
    res = api_ai_media_generation.generate_video("土地流转现场", ratio="9:16", duration=6)
    assert res["success"] is False
    assert res.get("provider") == "lightning"
    assert called["t2v"] is False


def test_gpu_circuit_blocks_second_upgrade(monkeypatch):
    lightning_media_service.reset_gpu_circuit()
    lightning_media_service._open_circuit("simulated L40S failure")
    blocked = lightning_media_service.generate_image("anything")
    assert blocked["success"] is False
    assert blocked["circuit_open"] is True
    assert "熔断" in blocked["error"]
    lightning_media_service.reset_gpu_circuit()
    assert lightning_media_service.gpu_circuit_status()["open"] is False


def test_cloud_runtime_files_exist():
    cloud_dir = lightning_media_service.LOCAL_CLOUD_DIR
    for name in ("z_image_service.py", "wan_video_service.py", "run_zimage.py", "run_wan_i2v.py", "prefetch_wan.py", "migrate_hf_to_drive.py"):
        path = cloud_dir / name
        assert path.is_file(), path
        compile(path.read_text(encoding="utf-8"), str(path), "exec")


def test_parse_success_path():
    assert lightning_media_service._parse_success_path("foo\nSUCCESS:/tmp/a.png\n", "/fallback") == "/tmp/a.png"
    assert lightning_media_service._parse_success_path("nope", "/fallback") == "/fallback"
    assert lightning_media_service._parse_success_path("\x1b[1;24rSUCCESS:/tmp/a.png", "/fallback") == "/tmp/a.png"


def test_studio_relative_path():
    assert lightning_media_service._studio_relative_path(
        "/teamspace/studios/this_studio/z_image_service.py"
    ) == "z_image_service.py"
    assert lightning_media_service._studio_relative_path("jobs/a.json") == "jobs/a.json"
