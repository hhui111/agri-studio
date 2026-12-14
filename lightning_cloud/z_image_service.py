# -*- coding: utf-8 -*-
import os
import torch
from typing import Optional
from PIL import Image

# 模型走 Drive，避免再把权重写回 Studio 盘。
_DRIVE_HF = "/teamspace/s3_folders/hf-models/huggingface"
if os.path.isdir(_DRIVE_HF):
    os.environ.setdefault("HF_HOME", _DRIVE_HF)
    os.environ.setdefault("HUGGINGFACE_HUB_CACHE", os.path.join(_DRIVE_HF, "hub"))


class ZImageService:
    _instance = None
    _pipe = None

    def __new__(cls, *args, **kwargs):
        if not cls._instance:
            cls._instance = super(ZImageService, cls).__new__(cls)
        return cls._instance

    def __init__(self, model_id: str = "Tongyi-MAI/Z-Image-Turbo", device: str = "cuda"):
        if self._pipe is None:
            self.model_id = model_id
            self.device = device if torch.cuda.is_available() else "cpu"
            self._load_model()

    def _load_model(self):
        print(f"正在加载 Z-Image 模型 ({self.model_id})... 设备: {self.device}", flush=True)
        from diffusers import AutoPipelineForText2Image

        self._pipe = AutoPipelineForText2Image.from_pretrained(
            self.model_id,
            torch_dtype=torch.bfloat16 if self.device == "cuda" else torch.float32,
        )
        self._pipe.to(self.device)
        print("Z-Image 模型加载成功！", flush=True)

    @property
    def pipe(self):
        if self._pipe is None:
            self._load_model()
        return self._pipe

    def generate(
        self,
        prompt: str,
        negative_prompt: str = "low quality, blurry, deformed, distorted, watermark, text, signature",
        width: int = 1024,
        height: int = 576,
        num_inference_steps: int = 8,
        guidance_scale: float = 3.5,
        seed: Optional[int] = None,
    ) -> Image.Image:
        generator = None
        if seed is not None:
            generator = torch.Generator(device=self.device).manual_seed(int(seed))

        w = max(32, (int(width) // 32) * 32)
        h = max(32, (int(height) // 32) * 32)
        steps = max(4, min(int(num_inference_steps), 50))
        print(f"🎨 Z-Image 生成中: 尺寸={w}x{h}, 步数={steps}", flush=True)

        with torch.inference_mode():
            kwargs = {
                "prompt": prompt,
                "negative_prompt": negative_prompt,
                "width": w,
                "height": h,
                "num_inference_steps": steps,
                "guidance_scale": guidance_scale,
            }
            if generator is not None:
                kwargs["generator"] = generator
            image = self.pipe(**kwargs).images[0]
        return image
