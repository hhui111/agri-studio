"""ComfyUI 真实冒烟测试。

默认跳过，避免 pytest 收集阶段访问本地 8188。显式设置
RUN_COMFY_REAL=1 后才会提交真实工作流。
"""
import json
import os
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import pytest


@pytest.mark.skipif(os.getenv("RUN_COMFY_REAL") != "1", reason="真实 ComfyUI 测试需 RUN_COMFY_REAL=1")
def test_comfy_liveportrait_real():
    comfy_dir = Path.home() / "ComfyUI"
    input_dir = comfy_dir / "input"
    images = list(input_dir.glob("*.jpg")) + list(input_dir.glob("*.png"))
    videos = list(input_dir.glob("*.mp4"))
    if not images or not videos:
        pytest.skip("ComfyUI/input 缺少图片或视频")

    workflow = {
        "8": {"class_type": "LoadImage", "inputs": {"image": images[0].name, "choose file to upload": "image"}},
        "10": {"class_type": "DownloadAndLoadLivePortraitModels", "inputs": {"precision": "auto", "mode": "human"}},
        "11": {"class_type": "LivePortraitLoadCropper", "inputs": {"onnx_device": "CPU", "keep_model_loaded": True, "detection_threshold": 0.5}},
        "12": {"class_type": "VHS_LoadVideo", "inputs": {
            "video": videos[0].name, "force_rate": 0, "custom_width": 512, "custom_height": 512,
            "frame_load_cap": 0, "skip_first_frames": 0, "select_every_nth": 1,
        }},
        "13": {"class_type": "LivePortraitCropper", "inputs": {
            "pipeline": ["10", 0], "cropper": ["11", 0], "source_image": ["8", 0],
            "dsize": 512, "scale": 2.3, "vx_ratio": 0, "vy_ratio": -0.125,
            "face_index": 0, "face_index_order": "large-small", "rotate": True,
        }},
        "14": {"class_type": "LivePortraitProcess", "inputs": {
            "pipeline": ["10", 0], "crop_info": ["13", 1], "source_image": ["8", 0],
            "driving_images": ["12", 0], "lip_zero": False, "lip_zero_threshold": 0.03,
            "stitching": True, "delta_multiplier": 1.0, "mismatch_method": "constant",
            "relative_motion_mode": "relative", "driving_smooth_observation_variance": 0.000003,
            "expression_friendly": True,
        }},
        "18": {"class_type": "VHS_VideoCombine", "inputs": {
            "images": ["14", 0], "frame_rate": 24, "loop_count": 0,
            "filename_prefix": "Test", "format": "video/h264-mp4",
            "pingpong": False, "save_output": True,
        }},
    }
    req = urllib.request.Request(
        "http://127.0.0.1:8188/prompt",
        data=json.dumps({"prompt": workflow, "client_id": str(uuid.uuid4())}).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            payload = json.loads(response.read().decode())
    except urllib.error.URLError as exc:
        pytest.fail(f"ComfyUI 不可达: {exc}")
    assert payload.get("prompt_id"), payload
