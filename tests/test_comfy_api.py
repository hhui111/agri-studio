import json
import urllib.request
import uuid

COMFYUI_URL = "http://127.0.0.1:8188"
CLIENT_ID = str(uuid.uuid4())

workflow = {
    "8": {"class_type": "LoadImage", "inputs": {"image": "dummy.png", "choose file to upload": "image"}},
    "10": {"class_type": "DownloadAndLoadLivePortraitModels", "inputs": {"precision": "auto", "mode": "human"}},
    "11": {"class_type": "LivePortraitLoadCropper", "inputs": {"onnx_device": "CPU", "keep_model_loaded": True, "detection_threshold": 0.5}},
    "12": {"class_type": "VHS_LoadVideo", "inputs": {
        "video": "dummy.mp4", "force_rate": 0, "custom_width": 512, "custom_height": 512,
        "frame_load_cap": 0, "skip_first_frames": 0, "select_every_nth": 1
    }},
    "13": {"class_type": "LivePortraitCropper", "inputs": {
        "pipeline": ["10", 0], "cropper": ["11", 0], "source_image": ["8", 0], 
        "dsize": 512, "scale": 2.3, "vx_ratio": 0, "vy_ratio": -0.125, 
        "face_index": 0, "face_index_order": "large-small", "rotate": True
    }},
    "14": {"class_type": "LivePortraitProcess", "inputs": {
        "pipeline": ["10", 0], "crop_info": ["13", 1], "source_image": ["8", 0], "driving_images": ["12", 0], 
        "lip_zero": False, "lip_zero_threshold": 0.03, "stitching": True, "delta_multiplier": 1.0, 
        "mismatch_method": "constant", "relative_motion_mode": "relative", "driving_smooth_observation_variance": 0.000003,
        "expression_friendly": True
    }},
    "18": {"class_type": "VHS_VideoCombine", "inputs": {
        "images": ["14", 0], "frame_rate": 24, "loop_count": 0, "filename_prefix": "Test", 
        "format": "video/h264-mp4", "pingpong": False, "save_output": True
    }}
}

payload = json.dumps({"prompt": workflow, "client_id": CLIENT_ID}).encode()
req = urllib.request.Request(f"{COMFYUI_URL}/prompt", data=payload, headers={"Content-Type": "application/json"})

try:
    with urllib.request.urlopen(req) as resp:
        print("Success:", resp.read().decode())
except Exception as e:
    import traceback
    traceback.print_exc()
    try:
        print("Error content:", e.read().decode())
    except:
        pass
