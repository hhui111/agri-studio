#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lightning AI 媒体调度服务模块：Z-Image 高清首帧 + Wan 2.1 电影级图生视频。

核心特性：
1. 算力安全守护：平时处于免费 CPU 模式 ($0/h)，生成时按需以可中断优惠升配至 L40S (48GB) 或 L4 (24GB)，
   任务完成（无论成功与否）在 finally 块中立即自动切回免费 CPU / 停机。
2. 批量流水线：支持将 6 个账号的提示词一次性在 GPU 上连续批处理生成完毕，大幅节省启停与切换耗时。
3. 本地资产闭环：生成的图片和视频自动同步下载到本地 LivePortrait/matrix_publish 目录，供后续质检与混剪使用。
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

try:
    from lightning_sdk import Studio, Machine, Status
    _LIGHTNING_AVAILABLE = True
except ImportError:
    _LIGHTNING_AVAILABLE = False
    Studio, Machine, Status = None, None, None

OUTPUT_ROOT = Path.home() / "LivePortrait" / "matrix_publish" / "ai_media_generation" / "lightning"
OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)

LOCAL_CLOUD_DIR = Path(__file__).resolve().parent / "lightning_cloud"
REMOTE_ROOT = "/teamspace/studios/this_studio"
REMOTE_JOBS = f"{REMOTE_ROOT}/jobs"
REMOTE_OUTPUTS = f"{REMOTE_ROOT}/outputs"
REMOTE_INPUTS = f"{REMOTE_ROOT}/inputs"
WAN_MODEL_ID = os.getenv("LIGHTNING_WAN_MODEL", "Wan-AI/Wan2.1-I2V-14B-720P-Diffusers")

DEFAULT_STUDIO_NAME = os.getenv("LIGHTNING_STUDIO_NAME", "hh-video")
DEFAULT_TEAMSPACE = os.getenv("LIGHTNING_TEAMSPACE", "default-project")
DEFAULT_USER = os.getenv("LIGHTNING_USER", "84647269qw-pugab")
DEFAULT_GPU_NAME = os.getenv("LIGHTNING_GPU_MACHINE", "L40S")

# 同一进程内 GPU 升配失败后立刻熔断，禁止「每槽再拉一次 L40S」。
_GPU_CIRCUIT_OPEN = False
_GPU_CIRCUIT_REASON = ""


def reset_gpu_circuit() -> None:
    """测试/手动排障用：关闭熔断，允许再次升配。"""
    global _GPU_CIRCUIT_OPEN, _GPU_CIRCUIT_REASON
    _GPU_CIRCUIT_OPEN = False
    _GPU_CIRCUIT_REASON = ""


def gpu_circuit_status() -> Dict[str, Any]:
    return {"open": bool(_GPU_CIRCUIT_OPEN), "reason": _GPU_CIRCUIT_REASON}


def _open_circuit(reason: str) -> None:
    global _GPU_CIRCUIT_OPEN, _GPU_CIRCUIT_REASON
    _GPU_CIRCUIT_OPEN = True
    _GPU_CIRCUIT_REASON = str(reason or "unknown")[:400]
    print(f"🛑 [Lightning GPU 熔断] 后续请求不再升配 GPU，避免重复扣费: {_GPU_CIRCUIT_REASON}", flush=True)


def _circuit_blocked(model: str) -> Optional[Dict[str, Any]]:
    if not _GPU_CIRCUIT_OPEN:
        return None
    return {
        "success": False,
        "error": f"Lightning GPU 已熔断，停止继续升配以免重复扣费: {_GPU_CIRCUIT_REASON}",
        "model": model,
        "circuit_open": True,
        "provider": "lightning",
    }


def _get_gpu_machine() -> Any:
    """获取目标 GPU 机器规格（优先 L40S 48GB / L4 24GB，云端完美支持）。"""
    if not _LIGHTNING_AVAILABLE or Machine is None:
        return None
    name = str(DEFAULT_GPU_NAME or "L40S").strip().upper()
    if hasattr(Machine, name):
        return getattr(Machine, name)
    if hasattr(Machine, "L40S"):
        return Machine.L40S
    if hasattr(Machine, "L4"):
        return Machine.L4
    return Machine.CPU


def get_studio() -> Optional[Any]:
    """获取 Lightning AI Studio 实例。"""
    if not _LIGHTNING_AVAILABLE:
        return None
    try:
        studio = Studio(
            name=DEFAULT_STUDIO_NAME,
            teamspace=DEFAULT_TEAMSPACE,
            user=DEFAULT_USER,
        )
        studio.show_progress = False
        return studio
    except Exception as e:
        print(f"⚠️ 获取 Lightning Studio 失败: {e}")
        return None


def ensure_cpu_mode() -> Dict[str, Any]:
    """强行将 Studio 降配回免费 CPU 模式（$0 计费状态）。"""
    studio = get_studio()
    if not studio:
        return {"success": False, "error": "Lightning SDK 未就绪"}
    try:
        current_status = studio.status
        current_machine = studio.machine
        if current_status == Status.Running and current_machine != Machine.CPU:
            print(f"🛑 [降配守卫] 正在将 Studio 从 {current_machine} 降配回免费 CPU (零扣费)...")
            studio.switch_machine(Machine.CPU)
            return {"success": True, "action": "switched_to_cpu", "machine": str(studio.machine)}
        return {"success": True, "action": "already_cpu_or_stopped", "machine": str(current_machine), "status": str(current_status)}
    except Exception as e:
        return {"success": False, "error": str(e)}


def config_status() -> Dict[str, Any]:
    """返回 Lightning AI 媒体生成配置与状态。"""
    studio = get_studio()
    if not studio:
        return {
            "success": False,
            "provider": "lightning",
            "available": False,
            "error": "lightning_sdk 未安装或凭证未配置",
        }
    try:
        return {
            "success": True,
            "provider": "lightning",
            "available": True,
            "studio_name": DEFAULT_STUDIO_NAME,
            "teamspace": DEFAULT_TEAMSPACE,
            "status": str(studio.status),
            "current_machine": str(studio.machine),
            "target_gpu": str(_get_gpu_machine()),
            "image_model": "Z-Image-Turbo (6B)",
            "video_model": "Wan2.1-I2V (14B/720P)",
        }
    except Exception as e:
        return {
            "success": False,
            "provider": "lightning",
            "available": True,
            "error": str(e),
        }


def _run_with_gpu_guard(studio: Any, task_func: callable, *args, **kwargs) -> Any:
    """在可中断 GPU 下运行任务，并在结束后自动降配回免费 CPU。"""
    gpu_machine = _get_gpu_machine()
    switched_to_gpu = False
    
    print("=" * 60, flush=True)
    print(f"🚀 [Lightning GPU 调度] 启动算力挂载 -> 目标机型: {gpu_machine.name if hasattr(gpu_machine, 'name') else gpu_machine}", flush=True)
    print(f"当前 Studio 状态: {studio.status}, 当前机型: {studio.machine}", flush=True)
    print("=" * 60, flush=True)
    
    try:
        # 1. 确保 Studio 彻底就绪（处理 Pending / Stopping 等中间状态）
        deadline = time.time() + 180
        while studio.status in (Status.Pending, Status.Stopping) and time.time() < deadline:
            cur_status = studio.status
            if cur_status == Status.Stopping:
                # Stopping 不必死等全程：等一小段后跳出，让后续逻辑处理
                print(f"⏳ Studio 正在 Stopping，等待 8s 后继续...", flush=True)
                time.sleep(8)
                if studio.status != Status.Stopping:
                    break
            else:
                print(f"⏳ Studio 当前处于中间状态 ({cur_status})，等待就绪中...", flush=True)
                time.sleep(3)

        current_status = studio.status
        current_machine = studio.machine

        # 如果当前在 CPU 上运行，先 stop 再以 GPU 启动（解决 cannot switch to a Studio 限制）
        if current_status == Status.Running and (current_machine == Machine.CPU or str(current_machine).upper() == "CPU"):
            print("⚡ Studio 当前运行在 CPU，正在重启挂载至专属 GPU 算力...", flush=True)
            try:
                studio.stop()
            except Exception as e_stop:
                print(f"⚠️ 停止 CPU 实例提示: {e_stop}")
            time.sleep(3)
            # 等待进入 Stopped
            stop_wait_deadline = time.time() + 60
            while studio.status not in (Status.Stopped,) and time.time() < stop_wait_deadline:
                time.sleep(2)
            current_status = studio.status

        if current_status == Status.Stopped:
            interruptible = str(os.getenv("LIGHTNING_INTERRUPTIBLE", "0")).strip().lower() in {"1", "true", "yes", "on"}
            try:
                studio.auto_sleep = False
            except Exception:
                pass
            mode = "可中断" if interruptible else "按需独占"
            print(f"⚡ 正在以 【{gpu_machine}】 {mode} GPU 启动 Studio...", flush=True)
            try:
                studio.start(machine=gpu_machine, interruptible=interruptible)
                switched_to_gpu = True
            except Exception as ex_start:
                print(f"⚠️ 以 {gpu_machine} 启动失败: {ex_start}，尝试备选 L4...")
                try:
                    studio.start(machine=Machine.L4, interruptible=interruptible)
                    switched_to_gpu = True
                except Exception as ex_l4:
                    print(f"⚠️ 备选 L4 启动失败: {ex_l4}")
                    raise

        # 等待至 Running
        wait_running_deadline = time.time() + 120
        while studio.status != Status.Running and time.time() < wait_running_deadline:
            print(f"⏳ 等待 Studio 启动完成 (当前状态: {studio.status})...", flush=True)
            time.sleep(3)

        if studio.status != Status.Running:
            raise RuntimeError(f"Studio 启动超时或未能进入 Running 状态: {studio.status}")

        switched_to_gpu = (studio.machine != Machine.CPU and str(studio.machine).upper() != "CPU")
            
        # 2. 等待云端容器与 Jupyter / 服务环境完全就绪（解决 We are still setting things up 错误）
        probe_deadline = time.time() + 90
        print("⏳ 正在验证云端容器执行环境就绪状态...", flush=True)
        while time.time() < probe_deadline:
            try:
                res_probe = _studio_run(studio, "echo READY", retries=2)
                if "READY" in (res_probe or ""):
                    print("✅ 云端容器执行环境已 100% 准备就绪！", flush=True)
                    break
            except Exception as ex_probe:
                print(f"⏳ 云端系统初始化中: {ex_probe}，5秒后重试...", flush=True)
                time.sleep(5)

        print(f"✅ 专属算力已就绪！当前运行机器: {studio.machine}", flush=True)
        ensure_cloud_runtime(studio)
        _studio_run(
            studio,
            "mkdir -p /teamspace/studios/this_studio/.cache; "
            "if [ -d /teamspace/s3_folders/hf-models/huggingface ]; then "
            "  rm -rf /teamspace/studios/this_studio/.cache/huggingface; "
            "  ln -sfn /teamspace/s3_folders/hf-models/huggingface /teamspace/studios/this_studio/.cache/huggingface; "
            "fi",
            retries=2,
        )
        return task_func(studio, *args, **kwargs)
    finally:
        if switched_to_gpu:
            print("\n" + "=" * 60, flush=True)
            print("💡 [免费 CPU 复查模式] 任务已结束，正在将 Studio 降配回免费 CPU 模式 ($0/h 零扣费)...", flush=True)
            print("=" * 60, flush=True)
            # interruptible GPU 不能 switch_machine 到 CPU（400 cannot switch），直接停机才是 $0
            try:
                studio.stop()
                print(f"✅ Studio 已停机（$0 零扣费）。当前状态: {studio.status}", flush=True)
            except Exception as ex_stop:
                print(f"⚠️ 停止 Studio 提示: {ex_stop}", flush=True)
                try:
                    studio.switch_machine(Machine.CPU)
                    print(f"⚠️ 停机失败，已尝试降配 CPU: {studio.machine}", flush=True)
                except Exception as ex_cpu:
                    print(f"⚠️ 降配 CPU 仍失败: {ex_cpu}", flush=True)


def _is_transient_execute_error(err: Exception) -> bool:
    text = str(err or "")
    return any(token in text for token in (
        "response: 500",
        "failed to reach the server",
        "RemoteDisconnected",
        "Connection aborted",
        "ProtocolError",
    ))


def _studio_run(studio: Any, command: str, retries: int = 4) -> str:
    """短命令执行。超长 python -c 会把 execute_command 打成 500，调用方必须先上传脚本。"""
    last: Optional[Exception] = None
    for attempt in range(1, retries + 1):
        try:
            return studio.run(f"bash -lc {json.dumps(command)}")
        except Exception as exc:
            last = exc
            if attempt >= retries or not _is_transient_execute_error(exc):
                raise
            wait_s = min(8, 2 * attempt)
            print(f"⚠️ studio.run 瞬时失败 ({attempt}/{retries}): {exc}，{wait_s}s 后重试", flush=True)
            time.sleep(wait_s)
    raise last or RuntimeError("studio.run failed")


def _studio_relative_path(remote_path: str) -> str:
    path = str(remote_path or "").strip()
    prefix = REMOTE_ROOT.rstrip("/") + "/"
    if path.startswith(prefix):
        path = path[len(prefix):]
    if path.startswith("/teamspace/studios/this_studio/"):
        path = path.split("/teamspace/studios/this_studio/", 1)[1]
    return path.lstrip("/")


def _write_remote_bytes(studio: Any, remote_path: str, data: bytes, chunk_size: int = 4000) -> None:
    remote_dir = os.path.dirname(remote_path)
    if remote_dir:
        _studio_run(studio, f"mkdir -p {json.dumps(remote_dir)}")
    _studio_run(studio, f"rm -f {json.dumps(remote_path)}")
    encoded = base64.b64encode(data).decode("ascii")
    for index in range(0, len(encoded), chunk_size):
        piece = encoded[index:index + chunk_size]
        _studio_run(
            studio,
            "python3 -c " + json.dumps(
                "import base64; open(%s,'ab').write(base64.b64decode(%s))"
                % (repr(remote_path), repr(piece))
            ),
        )


def _upload_local_file(studio: Any, local_path: Union[str, Path], remote_path: str) -> None:
    local_p = Path(local_path)
    if not local_p.is_file():
        raise FileNotFoundError(f"本地文件不存在: {local_path}")
    abs_remote = str(remote_path)
    if not abs_remote.startswith("/"):
        abs_remote = f"{REMOTE_ROOT}/{abs_remote.lstrip('/')}"
    # Lightning upload_file 走 artifacts API，python 作业读的是 Studio 磁盘，二者不是同一路径。
    _write_remote_bytes(studio, abs_remote, local_p.read_bytes())
    exists = _strip_ansi(_studio_run(studio, f"test -f {json.dumps(abs_remote)} && echo FILE_OK || echo FILE_MISSING"))
    if "FILE_OK" not in exists:
        raise RuntimeError(f"云端写入失败: {abs_remote} -> {exists}")


def _upload_text(studio: Any, remote_path: str, content: str) -> None:
    import tempfile
    tmp = tempfile.NamedTemporaryFile("w", suffix=Path(remote_path).suffix or ".txt", delete=False, encoding="utf-8")
    try:
        tmp.write(content)
        tmp.close()
        _upload_local_file(studio, tmp.name, remote_path)
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass


def ensure_cloud_runtime(studio: Any) -> None:
    """把作业脚本和模型服务上传到 Studio，后续只用短命令 python3 xxx.py。"""
    _studio_run(studio, f"mkdir -p {REMOTE_JOBS} {REMOTE_OUTPUTS} {REMOTE_INPUTS}")
    mapping = {
        "z_image_service.py": f"{REMOTE_ROOT}/z_image_service.py",
        "wan_video_service.py": f"{REMOTE_ROOT}/wan_video_service.py",
        "run_zimage.py": f"{REMOTE_ROOT}/run_zimage.py",
        "run_wan_i2v.py": f"{REMOTE_ROOT}/run_wan_i2v.py",
        "prefetch_wan.py": f"{REMOTE_ROOT}/prefetch_wan.py",
        "migrate_hf_to_drive.py": f"{REMOTE_ROOT}/migrate_hf_to_drive.py",
    }
    for name, remote in mapping.items():
        local = LOCAL_CLOUD_DIR / name
        if not local.is_file():
            raise FileNotFoundError(f"缺少云端运行时文件: {local}")
        _upload_local_file(studio, local, remote)


_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text or "")


def _parse_success_path(output: str, fallback: str) -> str:
    cleaned = _strip_ansi(output or "")
    for line in reversed(cleaned.splitlines()):
        line = line.strip()
        if line.startswith("SUCCESS:"):
            return line.split("SUCCESS:", 1)[1].strip() or fallback
    return fallback


def _upload_file_to_studio(studio: Any, local_path: Union[str, Path], remote_path: str) -> None:
    """安全上传本地文件到云端 Studio。"""
    _upload_local_file(studio, local_path, remote_path)


def _download_file_from_studio(studio: Any, remote_path: str, local_path: Union[str, Path]) -> bool:
    """从云端 Studio 下载文件到本地。"""
    local_p = Path(local_path)
    local_p.parent.mkdir(parents=True, exist_ok=True)
    
    try:
        studio.download_file(remote_path=str(remote_path), file_path=str(local_p))
        if local_p.is_file() and local_p.stat().st_size > 0:
            return True
    except Exception:
        pass
        
    # 备用方案 base64 提取
    py_code = f"import base64, os; p='{remote_path}'; print(base64.b64encode(open(p, 'rb').read()).decode('utf-8') if os.path.exists(p) else 'FILE_NOT_FOUND')"
    encoded_py = base64.b64encode(py_code.encode("utf-8")).decode("utf-8")
    cmd = f"python3 -c \"import base64; exec(base64.b64decode('{encoded_py}').decode('utf-8'))\""
    
    try:
        output = studio.run(cmd)
        b64_str = output.strip().splitlines()[-1].strip() if output else ""
        if not b64_str or b64_str == "FILE_NOT_FOUND":
            return False
        file_bytes = base64.b64decode(b64_str)
        local_p.write_bytes(file_bytes)
        return local_p.is_file() and local_p.stat().st_size > 0
    except Exception as e:
        print(f"⚠️ 从 Studio 下载文件异常: {e}")
        return False


def _build_zimage_remote_code(prompt: str, width: int, height: int, remote_out: str) -> str:
    """构造云端 Z-Image 脚本。外层 f-string 不得再插值 out_path，否则本地 NameError，GPU 空转扣费。"""
    prompt_literal = json.dumps(prompt, ensure_ascii=False)
    remote_literal = json.dumps(remote_out, ensure_ascii=False)
    return f"""
import os, sys, torch
sys.path.insert(0, '/teamspace/studios/this_studio')
from z_image_service import ZImageService

# Monkey-patch: 确保 pipeline 的 generator 参数是 torch.Generator 而非 int
# (修复 diffusers randn_tensor: 'int' object has no attribute 'device')
_orig_ZImageService = ZImageService

class _SafeZImageService(_orig_ZImageService):
    def generate(self, *args, **kwargs):
        gen = kwargs.get('generator')
        if isinstance(gen, int):
            kwargs['generator'] = torch.Generator(device='cuda').manual_seed(gen)
        return super().generate(*args, **kwargs)

service = _SafeZImageService()
img = service.generate(
    prompt={prompt_literal},
    width={int(width)},
    height={int(height)},
    num_inference_steps=8
)
out_path = {remote_literal}
os.makedirs(os.path.dirname(out_path), exist_ok=True)
img.save(out_path)
print("SUCCESS:" + out_path)
"""


def _exec_generate_image_on_studio(studio: Any, prompt: str, width: int = 1024, height: int = 576) -> str:
    """在 Studio 上运行 Z-Image 生成首帧单图，返回远程路径。"""
    ensure_cloud_runtime(studio)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    prompt_hash = hashlib.sha1(prompt.encode("utf-8")).hexdigest()[:8]
    remote_out = f"{REMOTE_OUTPUTS}/zimage_{stamp}_{prompt_hash}.png"
    job_path = f"{REMOTE_JOBS}/zimage_{stamp}_{prompt_hash}.json"
    _upload_text(studio, job_path, json.dumps({
        "prompt": prompt,
        "width": int(width),
        "height": int(height),
        "steps": 8,
        "out": remote_out,
    }, ensure_ascii=False))
    print(f"▶ 云端 Z-Image 作业 {job_path}", flush=True)
    output = _studio_run(studio, f"python3 {REMOTE_ROOT}/run_zimage.py --job {job_path}")
    print(output[-1500:] if output and len(output) > 1500 else output, flush=True)
    path = _parse_success_path(output, remote_out)
    if "SUCCESS:" not in (output or "") and path == remote_out:
        raise RuntimeError(f"Z-Image 未返回 SUCCESS:\n{(output or '')[-1200:]}")
    return path


def _exec_generate_video_on_studio(
    studio: Any,
    image_remote_path: str,
    prompt: str,
    duration: int = 5,
    fps: int = 16,
    steps: int = 20,
) -> str:
    """在 Studio 上运行 Wan 2.1 生成视频，返回远程 mp4 路径。"""
    ensure_cloud_runtime(studio)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    prompt_hash = hashlib.sha1(prompt.encode("utf-8")).hexdigest()[:8]
    remote_out = f"{REMOTE_OUTPUTS}/wan21_{stamp}_{prompt_hash}.mp4"
    job_path = f"{REMOTE_JOBS}/wan_{stamp}_{prompt_hash}.json"
    num_frames = max(17, min(int(duration * fps), 81))
    infer_steps = max(8, min(int(steps), 40))
    _upload_text(studio, job_path, json.dumps({
        "image": image_remote_path,
        "prompt": prompt,
        "num_frames": num_frames,
        "fps": int(fps),
        "steps": infer_steps,
        "out": remote_out,
        "model_id": WAN_MODEL_ID,
    }, ensure_ascii=False))
    print(f"▶ 云端 Wan I2V 作业 {job_path} frames={num_frames}", flush=True)
    output = _studio_run(studio, f"python3 {REMOTE_ROOT}/run_wan_i2v.py --job {job_path}")
    print(output[-2000:] if output and len(output) > 2000 else output, flush=True)
    path = _parse_success_path(output, remote_out)
    if "SUCCESS:" not in (output or "") and path == remote_out:
        raise RuntimeError(f"Wan I2V 未返回 SUCCESS:\n{(output or '')[-1500:]}")
    return path


def generate_image(prompt: str, size: str = "1024x576") -> Dict[str, Any]:
    """单张图片生成接口（对接 Z-Image 6B）。"""
    blocked = _circuit_blocked("z-image-turbo")
    if blocked:
        return blocked
    studio = get_studio()
    if not studio:
        return {"success": False, "error": "Lightning SDK 未就绪或凭证缺失", "model": "z-image-turbo"}
        
    try:
        # 解析宽高
        if "x" in str(size).lower():
            w_str, h_str = str(size).lower().split("x")
            width, height = int(w_str), int(h_str)
        else:
            width, height = 1024, 576
    except Exception:
        width, height = 1024, 576

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    prompt_hash = hashlib.sha1(prompt.encode("utf-8")).hexdigest()[:8]
    local_path = OUTPUT_ROOT / f"lightning_image_{stamp}_{prompt_hash}.png"

    def _task(s: Any) -> Dict[str, Any]:
        remote_path = _exec_generate_image_on_studio(s, prompt, width=width, height=height)
        ok = _download_file_from_studio(s, remote_path, local_path)
        if not ok or not local_path.is_file():
            return {"success": False, "error": f"无法从 Studio 下载生成图片: {remote_path}", "model": "z-image-turbo"}
        return {
            "success": True,
            "type": "image",
            "model": "z-image-turbo-6b",
            "provider": "lightning",
            "path": str(local_path),
            "media": {
                "path": str(local_path),
                "type": "image",
                "width": width,
                "height": height,
                "created_at": datetime.now().isoformat(),
            },
            "final_prompt": prompt,
        }

    try:
        result = _run_with_gpu_guard(studio, _task)
        if not (isinstance(result, dict) and result.get("success")):
            _open_circuit((result or {}).get("error") if isinstance(result, dict) else "image generation failed")
        return result
    except Exception as e:
        _open_circuit(str(e))
        return {"success": False, "error": str(e), "model": "z-image-turbo"}


def generate_video_i2v(
    image_path: str,
    prompt: str = "",
    ratio: str = "9:16",
    duration: int = 5,
    steps: int = 20,
) -> Dict[str, Any]:
    """图生视频接口 (I2V)：以首帧图片驱动 Wan 2.1 渲染动态视频。"""
    blocked = _circuit_blocked("wan2.1-i2v")
    if blocked:
        return blocked
    studio = get_studio()
    if not studio:
        return {"success": False, "error": "Lightning SDK 未就绪", "model": "wan2.1-i2v"}

    local_img = Path(image_path)
    if not local_img.is_file():
        return {"success": False, "error": f"首帧图片不存在: {image_path}", "model": "wan2.1-i2v"}

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    prompt_hash = hashlib.sha1(prompt.encode("utf-8")).hexdigest()[:8]
    local_video_path = OUTPUT_ROOT / f"lightning_video_{stamp}_{prompt_hash}.mp4"

    def _task(s: Any) -> Dict[str, Any]:
        # 上传首帧图到 Studio
        remote_img = f"/teamspace/studios/this_studio/inputs/{local_img.name}"
        _upload_file_to_studio(s, local_img, remote_img)
        
        # 远程运行 Wan 2.1
        remote_video = _exec_generate_video_on_studio(
            s, remote_img, prompt, duration=duration, steps=steps
        )
        
        # 下载视频回本地
        ok = _download_file_from_studio(s, remote_video, local_video_path)
        if not ok or not local_video_path.is_file():
            return {"success": False, "error": f"无法从 Studio 下载视频: {remote_video}", "model": "wan2.1-i2v"}
            
        return {
            "success": True,
            "type": "video",
            "model": "wan2.1-i2v-14b",
            "provider": "lightning",
            "path": str(local_video_path),
            "media": {
                "path": str(local_video_path),
                "type": "video",
                "duration": duration,
                "ratio": ratio,
                "created_at": datetime.now().isoformat(),
            },
            "source_image": image_path,
            "final_prompt": prompt,
        }

    try:
        result = _run_with_gpu_guard(studio, _task)
        if not (isinstance(result, dict) and result.get("success")):
            _open_circuit((result or {}).get("error") if isinstance(result, dict) else "video generation failed")
        return result
    except Exception as e:
        _open_circuit(str(e))
        return {"success": False, "error": str(e), "model": "wan2.1-i2v"}


def batch_generate_daily_growth(
    tasks: List[Dict[str, Any]],
    video_dur: int = 5,
) -> List[Dict[str, Any]]:
    """批量生成每日增长循环素材（一次 GPU 升配，批量渲染多账号所有分镜，完毕立即切回 CPU）。
    
    tasks 格式：
    [
        {
            "row_id": "row#0",
            "account_id": "douyin_1",
            "slot_index": 0,
            "kind": "image",  # 或 "video"
            "prompt": "...",
            "image_path": "..." # 若为 video 且已有首图则传入
        },
        ...
    ]
    """
    studio = get_studio()
    if not studio:
        return [{"success": False, "error": "Lightning SDK 未就绪"} for _ in tasks]

    def _task(s: Any) -> List[Dict[str, Any]]:
        results = []
        for item in tasks:
            kind = item.get("kind", "image")
            prompt = item.get("prompt", "")
            slot_i = item.get("slot_index", 0)
            row_id = item.get("row_id", "")
            
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            prompt_hash = hashlib.sha1(f"{prompt}_{slot_i}".encode("utf-8")).hexdigest()[:8]
            
            if kind == "image":
                local_path = OUTPUT_ROOT / f"batch_img_{stamp}_{prompt_hash}.png"
                remote_path = _exec_generate_image_on_studio(s, prompt)
                ok = _download_file_from_studio(s, remote_path, local_path)
                if ok and local_path.is_file():
                    results.append({
                        "success": True,
                        "kind": "image",
                        "model": "z-image-turbo-6b",
                        "provider": "lightning",
                        "path": str(local_path),
                        "row_id": row_id,
                        "slot_index": slot_i,
                        "prompt": prompt,
                    })
                else:
                    results.append({
                        "success": False,
                        "kind": "image",
                        "error": "从 Studio 下载图片失败",
                        "row_id": row_id,
                        "slot_index": slot_i,
                    })
            else:
                # 视频生成
                keyframe_local = item.get("image_path")
                if not keyframe_local or not Path(keyframe_local).is_file():
                    # 若没有首帧图，先在云端用 Z-Image 出首图
                    remote_keyframe = _exec_generate_image_on_studio(s, prompt)
                else:
                    remote_keyframe = f"/teamspace/studios/this_studio/inputs/{Path(keyframe_local).name}"
                    _upload_file_to_studio(s, keyframe_local, remote_keyframe)
                
                remote_video = _exec_generate_video_on_studio(s, remote_keyframe, prompt, duration=video_dur)
                local_video = OUTPUT_ROOT / f"batch_vid_{stamp}_{prompt_hash}.mp4"
                ok = _download_file_from_studio(s, remote_video, local_video)
                if ok and local_video.is_file():
                    results.append({
                        "success": True,
                        "kind": "video",
                        "model": "wan2.1-i2v-14b",
                        "provider": "lightning",
                        "path": str(local_video),
                        "row_id": row_id,
                        "slot_index": slot_i,
                        "prompt": prompt,
                    })
                else:
                    results.append({
                        "success": False,
                        "kind": "video",
                        "error": "从 Studio 下载视频失败",
                        "row_id": row_id,
                        "slot_index": slot_i,
                    })
        return results

    try:
        return _run_with_gpu_guard(studio, _task)
    except Exception as e:
        return [{"success": False, "error": str(e)} for _ in tasks]
