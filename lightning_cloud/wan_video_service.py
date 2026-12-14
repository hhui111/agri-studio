# -*- coding: utf-8 -*-
import os
import time
import torch
from PIL import Image
from typing import Optional, Union

_DRIVE_HF = "/teamspace/s3_folders/hf-models/huggingface"
if os.path.isdir(_DRIVE_HF):
    os.environ.setdefault("HF_HOME", _DRIVE_HF)
    os.environ.setdefault("HUGGINGFACE_HUB_CACHE", os.path.join(_DRIVE_HF, "hub"))

WAN_MODEL_ID = os.getenv("LIGHTNING_WAN_MODEL", "Wan-AI/Wan2.1-I2V-14B-720P-Diffusers")


def _align16(value: int) -> int:
    return max(16, (int(value) // 16) * 16)


def _fit_i2v_size(width: int, height: int, max_side: int = 1280) -> tuple:
    """Wan 2.1 I2V 720P 官方常用 1280x720；竖屏压到 720x1280，避免 1440x2560 直接送进管道。"""
    w, h = int(width), int(height)
    long_side = max(w, h)
    if long_side > max_side:
        scale = max_side / float(long_side)
        w = int(w * scale)
        h = int(h * scale)
    return _align16(w), _align16(h)


class WanVideoService:
    def __init__(
        self,
        model_id: str = WAN_MODEL_ID,
        device: str = "cuda" if torch.cuda.is_available() else "cpu",
    ):
        self.model_id = model_id
        self.device = device
        self.pipe = None
        self.output_dir = "/teamspace/studios/this_studio/outputs"
        os.makedirs(self.output_dir, exist_ok=True)

    def load_model(self):
        if self.pipe is not None:
            return
        print(f"🎬 正在加载 Wan 2.1 I2V ({self.model_id}) 设备={self.device}", flush=True)
        dtype = torch.bfloat16 if self.device == "cuda" else torch.float32
        from diffusers import AutoencoderKLWan, WanImageToVideoPipeline
        from transformers import CLIPVisionModel

        load_kw = {"local_files_only": os.path.isdir(_DRIVE_HF), "trust_remote_code": True}
        try:
            image_encoder = CLIPVisionModel.from_pretrained(
                self.model_id, subfolder="image_encoder", torch_dtype=torch.float32, **load_kw
            )
            vae = AutoencoderKLWan.from_pretrained(
                self.model_id, subfolder="vae", torch_dtype=torch.float32, **load_kw
            )
            self.pipe = WanImageToVideoPipeline.from_pretrained(
                self.model_id,
                vae=vae,
                image_encoder=image_encoder,
                torch_dtype=dtype,
                **load_kw,
            )
        except Exception as first:
            print(f"Diffusers 标准加载失败，回退 from_pretrained: {first}", flush=True)
            self.pipe = WanImageToVideoPipeline.from_pretrained(self.model_id, torch_dtype=dtype, trust_remote_code=True)

        if self.device == "cuda":
            if hasattr(self.pipe, "enable_model_cpu_offload"):
                self.pipe.enable_model_cpu_offload()
            else:
                self.pipe.to("cuda")
            if hasattr(self.pipe, "enable_vae_slicing"):
                self.pipe.enable_vae_slicing()
            if hasattr(self.pipe, "enable_vae_tiling"):
                self.pipe.enable_vae_tiling()
        else:
            self.pipe.to("cpu")
        print("Wan 2.1 模型加载成功！", flush=True)

    def generate(
        self,
        image: Union[Image.Image, str],
        prompt: str,
        negative_prompt: str = "色调艳丽，过曝，静态，低质量，模糊，失真，扭曲",
        num_frames: int = 49,
        fps: int = 16,
        num_inference_steps: int = 20,
        guidance_scale: float = 5.0,
        seed: Optional[int] = None,
        out_path: Optional[str] = None,
    ) -> str:
        self.load_model()
        if isinstance(image, str):
            image = Image.open(image).convert("RGB")
        else:
            image = image.convert("RGB")

        target_w, target_h = _fit_i2v_size(*image.size)
        if image.size != (target_w, target_h):
            image = image.resize((target_w, target_h), Image.Resampling.LANCZOS)
            print(f"I2V 输入缩放 {image.size} -> {target_w}x{target_h}", flush=True)

        frames_n = max(17, min(int(num_frames), 81))
        steps = max(8, min(int(num_inference_steps), 40))
        generator = None
        if seed is not None:
            generator = torch.Generator(device="cuda" if self.device == "cuda" else "cpu").manual_seed(int(seed))

        kwargs = {
            "image": image,
            "prompt": prompt,
            "negative_prompt": negative_prompt,
            "num_frames": frames_n,
            "num_inference_steps": steps,
            "guidance_scale": guidance_scale,
        }
        if generator is not None:
            kwargs["generator"] = generator
        print(f"Wan 推理: {target_w}x{target_h} frames={frames_n} steps={steps}", flush=True)
        with torch.inference_mode():
            result = self.pipe(**kwargs)
        frames = result.frames[0]
        from diffusers.utils import export_to_video

        if not out_path:
            stamp = time.strftime("%Y%m%d_%H%M%S")
            out_path = os.path.join(self.output_dir, f"wan21_{stamp}.mp4")
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        export_to_video(frames, out_path, fps=max(8, min(int(fps), 24)))
        print("SUCCESS:" + out_path, flush=True)
        return out_path
