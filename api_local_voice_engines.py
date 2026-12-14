#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Adapters for locally installed voice engines such as GPT-SoVITS."""

import os
import re
import json
import zlib
import urllib.parse
import urllib.request
from pathlib import Path


SOVITS_URL = os.getenv("AGRI_SOVITS_URL", "http://127.0.0.1:9873").rstrip("/")
VOICE_LIB_DIR = Path(os.getenv("AGRI_VOICE_LIB", str(Path.home() / "LivePortrait" / "agri_voice_lib")))


def clean_tts_text(text):
    text = str(text or "").strip()
    text = re.sub(r"(\d+)%", r"百分之\1", text)
    return text.replace("%", "百分之").replace("/", "分之")


def sovits_api_kind(timeout=2):
    try:
        urllib.request.urlopen(f"{SOVITS_URL}/tts", timeout=timeout)
        return "v2"
    except urllib.error.HTTPError as e:
        if e.code != 404:
            return "v2"
    except Exception:
        pass
    try:
        urllib.request.urlopen(f"{SOVITS_URL}/docs", timeout=timeout)
        return "v1"
    except Exception:
        return ""


def is_sovits_online(timeout=2):
    return bool(sovits_api_kind(timeout=timeout))


def _paired_prompt(ref_audio):
    prompt_txt = Path(ref_audio).with_suffix(".txt")
    if prompt_txt.exists():
        try:
            prompt = prompt_txt.read_text(encoding="utf-8").strip()
            if prompt:
                return prompt
        except Exception:
            pass
    return "这是芋灵辉农业信息的本地口播音色。"


def list_local_voice_refs():
    if not VOICE_LIB_DIR.exists():
        return []
    refs = sorted(VOICE_LIB_DIR.glob("*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
    return [
        {
            "name": p.stem,
            "path": str(p),
            "prompt_text": _paired_prompt(p),
            "mtime": int(p.stat().st_mtime),
        }
        for p in refs
    ]


def select_voice_ref(role=None):
    refs = list_local_voice_refs()

    # 如果角色指定了绝对路径的参考 wav，直接使用（短剧声纹库）
    if role and role.get("sovits_ref"):
        raw_ref = str(role["sovits_ref"]).strip()
        ref_path = Path(raw_ref)
        if ref_path.exists() and ref_path.suffix.lower() == ".wav":
            print(f"🎙️ [GPT-SoVITS] 使用指定绝对路径参考音频: {ref_path}", flush=True)
            return {
                "name": ref_path.stem,
                "path": str(ref_path),
                "prompt_text": _paired_prompt(ref_path),
            }
        ref_name = Path(raw_ref).stem
        char_name = str(role.get("name") or "")

        # 优先匹配黄金短片段（严格符合 GPT-SoVITS 3~10秒限制，且发音最饱满）
        for ref in refs:
            is_match = raw_ref in ref["name"] or ref_name in ref["name"] or (char_name and char_name in ref["name"])
            if is_match and "黄金短片段" in ref["name"]:
                print(f"🎙️ [GPT-SoVITS] 优先使用黄金短片段参考音频: {ref['name']}", flush=True)
                return ref

        for ref in refs:
            if raw_ref in ref["name"] or ref_name in ref["name"] or (char_name and char_name in ref["name"]):
                print(f"🎙️ [GPT-SoVITS] 使用指定的参考音频: {ref['name']}", flush=True)
                return ref

    if not refs:
        return None
    
    # 否则按角色类型选择
    if role and role.get("accent") == "sichuan":
        stable = [r for r in refs if "稳定" in r["name"]]
        high_precision = [r for r in refs if "高精度" in r["name"]]
        return high_precision[0] if high_precision else stable[0] if stable else refs[0]
    
    # 默认使用高精度版本
    high_precision = [r for r in refs if "高精度" in r["name"]]
    stable = [r for r in refs if "稳定" in r["name"]]
    return high_precision[0] if high_precision else stable[0] if stable else refs[0]


def should_try_sovits(role=None):
    """判断是否应该使用 GPT-SoVITS 本地克隆。
    
    优先级：
    1. 环境变量 AGRI_TTS_ENGINE 强制指定
    2. 角色配置中 use_sovits=True
    3. 四川口音角色自动使用
    """
    mode = os.getenv("AGRI_TTS_ENGINE", "auto").lower()
    if mode in {"edge", "edge-tts"}:
        return False
    if mode in {"sovits", "gpt-sovits", "local"}:
        return True
    
    # 优先检查 use_sovits 标记
    if role and role.get("use_sovits"):
        print(f"🎙️ [GPT-SoVITS] 角色 {role.get('name', role.get('id', ''))} 配置了 use_sovits=True，启用本地克隆", flush=True)
        return True
    
    # 四川口音自动使用
    return bool(role and role.get("accent") == "sichuan")


import json
import queue
import select
import signal
import subprocess
import threading
import time

_sovits_proc = None

def kill_all_sovits_processes():
    try:
        r = subprocess.run(["pgrep", "-f", "api_v2.py"], capture_output=True, text=True)
        for pid in r.stdout.split():
            if pid.strip():
                subprocess.run(["kill", "-9", pid.strip()])
        r = subprocess.run(["pgrep", "-f", "api_v3.py"], capture_output=True, text=True)
        for pid in r.stdout.split():
            if pid.strip():
                subprocess.run(["kill", "-9", pid.strip()])
    except Exception:
        pass

def ensure_sovits_started():
    global _sovits_proc
    if is_sovits_online(timeout=1):
        print("[GPT-SoVITS] 服务已在线。", flush=True)
        return True
    print("[GPT-SoVITS] 服务未在线。正在动态拉起 GPT-SoVITS 语音引擎...", flush=True)
    cmd = [
        "/opt/miniconda3/envs/gpt-sovits/bin/python3", "-u",
        "/path/to/home/GPT-SoVITS/api_v2.py",
        "-p", "9873",
        "-c", "/path/to/home/GPT-SoVITS/GPT_SoVITS/configs/tts_infer_yulinghui_v3.yaml"
    ]
    try:
        _sovits_proc = subprocess.Popen(
            cmd,
            cwd="/path/to/home/GPT-SoVITS",
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
    except Exception as e:
        print(f"[GPT-SoVITS] 启动进程失败: {e}", flush=True)
        return False
        
    for i in range(15):
        if is_sovits_online(timeout=1):
            print(f"[GPT-SoVITS] 语音引擎已成功启动并在第 {i+1} 秒上线！", flush=True)
            return True
        if _sovits_proc and _sovits_proc.poll() is not None:
            print(f"[GPT-SoVITS] HTTP进程提前退出 (returncode={_sovits_proc.returncode})，快速回退离线推理", flush=True)
            _sovits_proc = None
            return False
        time.sleep(1)
    print("[GPT-SoVITS] 启动 HTTP 引擎等待超时，快速回退离线推理。", flush=True)
    return False

def stop_sovits_process():
    global _sovits_proc
    if _sovits_proc:
        print("[GPT-SoVITS] 正在关闭引擎进程...", flush=True)
        _sovits_proc.terminate()
        try:
            _sovits_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            _sovits_proc.kill()
        _sovits_proc = None
        print("[GPT-SoVITS] 引擎进程已关闭。", flush=True)


def _terminate_process_group(pid):
    """结束一次推理的整个进程组，连同它拉起的模型子进程。"""
    if not pid or pid <= 1:
        return
    try:
        os.killpg(pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        return
    deadline = time.time() + 2
    while time.time() < deadline:
        try:
            os.killpg(pid, 0)
        except (ProcessLookupError, PermissionError, OSError):
            return
        time.sleep(0.1)
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        return


def _wav_ready(path):
    try:
        return Path(path).is_file() and Path(path).stat().st_size > 1000
    except OSError:
        return False


def _reap_orphan_direct_infer():
    """清掉父进程已经不在的离线推理。正在出片的进程父进程仍在，不动。"""
    try:
        found = subprocess.run(
            ["pgrep", "-f", "direct_sovits_infer.py"],
            capture_output=True, text=True,
        )
    except Exception:
        return
    for token in (found.stdout or "").split():
        if not token.isdigit():
            continue
        pid = int(token)
        try:
            stat = subprocess.run(
                ["ps", "-o", "ppid=", "-p", str(pid)],
                capture_output=True, text=True,
            )
            ppid = int((stat.stdout or "").strip() or "0")
        except Exception:
            continue
        if ppid != 1:
            continue
        print(f"[GPT-SoVITS] 清理残留离线推理进程 {pid}", flush=True)
        _terminate_process_group(pid)


def _run_and_release(cmd, out_path, timeout, env=None):
    """拉起一次性推理进程。音频写完、失败或超时后都关掉进程组，避免模型继续占内存。"""
    out_path = Path(out_path)
    _reap_orphan_direct_infer()
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
        env=env,
    )
    success = False
    logs = []
    deadline = time.time() + max(1, float(timeout or 1))
    try:
        while True:
            line = ""
            if proc.stdout:
                ready, _, _ = select.select([proc.stdout], [], [], 0.2)
                if ready:
                    line = proc.stdout.readline()
            if line:
                logs.append(line)
                if "SUCCESS:" in line and _wav_ready(out_path):
                    success = True
                    break
                continue
            code = proc.poll()
            if code is not None:
                rest = ""
                if proc.stdout:
                    rest = proc.stdout.read() or ""
                    logs.append(rest)
                if ("SUCCESS:" in rest or code == 0) and _wav_ready(out_path):
                    success = True
                break
            if time.time() >= deadline:
                logs.append("timeout\n")
                break
    finally:
        _terminate_process_group(proc.pid)
        try:
            proc.wait(timeout=5)
        except Exception:
            pass
        if proc.stdout:
            try:
                proc.stdout.close()
            except Exception:
                pass
    if success:
        print("[GPT-SoVITS] 推理完成，已停止进程并释放内存。", flush=True)
    else:
        tail = "".join(logs)[-300:]
        print(f"⚠️ [GPT-SoVITS-Direct] 未得到成片，进程已停止: {tail}", flush=True)
    return success


def release_sovits_after_use():
    """用完即停。常驻的 9873 HTTP 引擎不能留在内存里。"""
    stop_sovits_process()
    kill_all_sovits_processes()


_sovits_worker = None
_sovits_worker_lock = threading.RLock()
_sovits_holds = 0
_sovits_worker_requests = 0
_sovits_device_override = ""
# 模型连续这么久没被用就退出，下一句再自动加载。设为 0 关闭。
_SOVITS_IDLE_SECONDS = float(os.getenv("AGRI_SOVITS_IDLE_SECONDS", "600") or 0)
_SOVITS_IDLE_CHECK_SECONDS = 30
_sovits_last_used = 0.0
_sovits_idle_thread = None
# 16GB 机器上 MPS 会把 v3 权重再放进显存，整进程大约 15GB，工作台会被挤掉。
_SOVITS_MPS_MIN_RAM = 20 * 1024 ** 3


def _host_ram_bytes():
    try:
        return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES"))
    except (AttributeError, OSError, ValueError):
        return 0


def choose_sovits_device(explicit="", mps_available=False, ram_bytes=0):
    """小内存机器默认 CPU。调用方明确写了 mps 或 cpu 时照它的来。"""
    want = (explicit or "").strip().lower()
    if want == "cpu":
        return "cpu"
    if want == "mps":
        return "mps" if mps_available else "cpu"
    if ram_bytes and ram_bytes < _SOVITS_MPS_MIN_RAM:
        return "cpu"
    return "mps" if mps_available else "cpu"


def _worker_command():
    return [SOVITS_PYTHON, "-u", str(DIRECT_INFER_SCRIPT), "--serve"]


def _worker_env():
    env = os.environ.copy()
    env.update({
        "OMP_NUM_THREADS": "8",
        "MKL_NUM_THREADS": "8",
        "OPENBLAS_NUM_THREADS": "8",
        "VECLIB_MAXIMUM_THREADS": "8",
        "NUMEXPR_NUM_THREADS": "8",
        "PYTHONUNBUFFERED": "1",
        "PYTORCH_ENABLE_MPS_FALLBACK": "1",
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "HF_DATASETS_OFFLINE": "1",
        "TOKENIZERS_PARALLELISM": "false",
    })
    # 口音只跟单次请求走。父进程环境里残留的标记不能带进普通话推理。
    env.pop("AGRI_SOVITS_ACCENT", None)
    if _sovits_device_override:
        env["AGRI_SOVITS_DEVICE"] = _sovits_device_override
    elif not (env.get("AGRI_SOVITS_DEVICE") or "").strip():
        if choose_sovits_device("", mps_available=True, ram_bytes=_host_ram_bytes()) == "cpu":
            env["AGRI_SOVITS_DEVICE"] = "cpu"
    return env


def _ensure_worker_reader(proc):
    """单独线程读 stdout。父进程用队列超时，避免子进程不换行时把合成卡死。"""
    if getattr(proc, "_lines", None) is not None or not proc.stdout:
        return

    lines = queue.Queue()

    def _pump():
        try:
            for line in proc.stdout:
                lines.put(line)
        except Exception:
            pass
        lines.put(None)

    threading.Thread(target=_pump, name="sovits-stdout", daemon=True).start()
    proc._lines = lines


def _read_worker_line(proc, deadline):
    _ensure_worker_reader(proc)
    if getattr(proc, "_lines", None) is None:
        return None
    timeout = max(0.05, deadline - time.time())
    try:
        line = proc._lines.get(timeout=timeout)
    except queue.Empty:
        return None
    _mark_sovits_used()
    return line


def _stop_sovits_worker():
    global _sovits_worker, _sovits_worker_requests
    with _sovits_worker_lock:
        proc = _sovits_worker
        _sovits_worker = None
        _sovits_worker_requests = 0
    if not proc:
        return
    # 不往 stdin 写停止命令。子进程若把 stdout 写满，这次写入会永久堵住。
    _terminate_process_group(proc.pid)
    try:
        proc.wait(timeout=5)
    except Exception:
        pass
    for stream in (proc.stdin, proc.stdout, proc.stderr):
        if stream:
            try:
                stream.close()
            except Exception:
                pass
    print("[GPT-SoVITS] 本轮推理进程已停止，模型内存已释放。", flush=True)


def _mark_sovits_used():
    global _sovits_last_used
    _sovits_last_used = time.time()


def _stop_idle_sovits_worker(now=None):
    """模型空闲超时就退出。合成或加载期间锁被占着，这里直接跳过，不会打断。"""
    if _SOVITS_IDLE_SECONDS <= 0:
        return False
    if not _sovits_worker_lock.acquire(blocking=False):
        return False
    try:
        proc = _sovits_worker
        if not proc or proc.poll() is not None:
            return False
        idle = (time.time() if now is None else now) - _sovits_last_used
        if idle < _SOVITS_IDLE_SECONDS:
            return False
        print(f"[GPT-SoVITS] 模型已空闲 {int(idle)} 秒，先释放内存，下一句自动重新加载。", flush=True)
        _stop_sovits_worker()
        return True
    finally:
        _sovits_worker_lock.release()


def _start_sovits_idle_watch():
    global _sovits_idle_thread
    if _SOVITS_IDLE_SECONDS <= 0 or (_sovits_idle_thread and _sovits_idle_thread.is_alive()):
        return

    def _watch():
        while True:
            time.sleep(_SOVITS_IDLE_CHECK_SECONDS)
            try:
                _stop_idle_sovits_worker()
            except Exception as exc:
                print(f"⚠️ [GPT-SoVITS] 空闲检查失败: {exc}", flush=True)

    _sovits_idle_thread = threading.Thread(target=_watch, name="sovits-idle-watch", daemon=True)
    _sovits_idle_thread.start()


def _finish_sovits_call():
    """单次试听用完即停。混剪会话里 hold 住，等整轮结束再停。"""
    if _sovits_holds > 0:
        return
    _stop_sovits_worker()
    release_sovits_after_use()


def hold_sovits():
    """一轮混剪开始时调用。这一轮里的多条口播共用同一个已加载模型。"""
    global _sovits_holds
    with _sovits_worker_lock:
        _sovits_holds += 1


def release_sovits_hold():
    """一轮混剪结束时调用，关掉模型进程。"""
    global _sovits_holds
    with _sovits_worker_lock:
        _sovits_holds = max(0, _sovits_holds - 1)
        stop = _sovits_holds == 0
    if stop:
        _stop_sovits_worker()
        release_sovits_after_use()


def _ensure_sovits_worker(deadline):
    global _sovits_worker
    with _sovits_worker_lock:
        proc = _sovits_worker
        if proc and proc.poll() is None and getattr(proc, "_ready", False):
            return proc
        if proc and proc.poll() is None:
            pass
        else:
            _reap_orphan_direct_infer()
            device = (_worker_env().get("AGRI_SOVITS_DEVICE") or "auto")
            print(f"[GPT-SoVITS] 拉起常驻推理进程，模型只加载一次。device={device}", flush=True)
            proc = subprocess.Popen(
                _worker_command(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                start_new_session=True,
                env=_worker_env(),
            )
            proc._ready = False
            _sovits_worker = proc
            _mark_sovits_used()
            _start_sovits_idle_watch()
    if getattr(proc, "_ready", False):
        return proc
    while time.time() < deadline:
        line = _read_worker_line(proc, deadline)
        if not line:
            break
        text = line.strip()
        if text:
            print(f"[GPT-SoVITS] {text[:240]}", flush=True)
        if text.startswith("RESULT READY"):
            proc._ready = True
            return proc
        if text.startswith("RESULT ERROR") or text.startswith("ERROR"):
            break
    _stop_sovits_worker()
    raise RuntimeError("GPT-SoVITS 模型未能在时限内加载完成")


def _sovits_worker_request(payload, timeout, _cpu_fallback=True):
    global _sovits_worker_requests, _sovits_device_override
    with _sovits_worker_lock:
        caller_timeout = max(30, float(timeout or 30))
        proc = _ensure_sovits_worker(time.time() + caller_timeout)
        # 一整段口播在 CPU 上要数分钟。同一轮后面的视频不再冷启动，但仍沿用调用方时限。
        request_budget = caller_timeout
        request_deadline = time.time() + request_budget
        out_path = Path(payload.get("output") or "")
        try:
            proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            proc.stdin.flush()
        except Exception as exc:
            _stop_sovits_worker()
            print(f"⚠️ [GPT-SoVITS] 无法把口播交给推理进程: {exc}", flush=True)
            return False
        while time.time() < request_deadline:
            line = _read_worker_line(proc, request_deadline)
            if not line:
                break
            text = line.strip()
            if text and not text.startswith("RESULT "):
                print(f"[GPT-SoVITS] {text[:240]}", flush=True)
            if text.startswith("RESULT SUCCESS") and _wav_ready(out_path):
                _sovits_worker_requests += 1
                print("[GPT-SoVITS] 本句合成完成，模型保持加载，供本轮下一条复用。", flush=True)
                return True
            if text.startswith("RESULT ERROR"):
                print(f"⚠️ [GPT-SoVITS] {text}", flush=True)
                if _cpu_fallback and "mps" in text.lower():
                    _sovits_device_override = "cpu"
                    print("[GPT-SoVITS] MPS 合成失败，改用 CPU 再加载一次。", flush=True)
                    _stop_sovits_worker()
                    return _sovits_worker_request(payload, timeout, _cpu_fallback=False)
                return False
        print("⚠️ [GPT-SoVITS] 本句合成超时，已停掉推理进程。", flush=True)
        _stop_sovits_worker()
        return False


def start_sovits_engine(force: bool = False) -> dict:
    """公开的启动接口。返回 {success, message, online}"""
    if not force and is_sovits_online(timeout=1):
        return {"success": True, "message": "Sovits 已在线", "online": True}

    ok = ensure_sovits_started()
    online = is_sovits_online(timeout=2)
    if ok and online:
        return {"success": True, "message": "Sovits 引擎已成功启动", "online": True}
    return {"success": False, "message": "启动失败或超时，请检查 conda 环境和配置文件", "online": online}


def get_sovits_status() -> dict:
    """返回当前 Sovits 状态，便于 UI 显示"""
    online = is_sovits_online(timeout=1)
    refs = list_local_voice_refs()
    return {
        "online": online,
        "local_refs_count": len(refs),
        "local_refs": [r["name"] for r in refs],
        "url": SOVITS_URL,
    }

DIRECT_INFER_SCRIPT = Path(__file__).resolve().parent / "direct_sovits_infer.py"
SOVITS_PYTHON = "/opt/miniconda3/envs/gpt-sovits/bin/python3"


def synthesize_with_sovits_direct(clean_text, out_path, ref, role=None, is_sichuan=False, timeout=900):
    """通过 direct_sovits_infer.py 执行本地 GPT-SoVITS 离线推理，无需绑定 HTTP 端口"""
    if not DIRECT_INFER_SCRIPT.exists():
        print(f"❌ [GPT-SoVITS-Direct] 脚本不存在: {DIRECT_INFER_SCRIPT}", flush=True)
        return False
    if not os.path.exists(SOVITS_PYTHON):
        print(f"❌ [GPT-SoVITS-Direct] Python 解释器不存在: {SOVITS_PYTHON}", flush=True)
        return False

    gender = role.get("gender") if role else None
    if is_sichuan and gender:
        if gender == "male":
            top_k = 15
            temperature = 0.5
        else:
            top_k = 25
            temperature = 0.7
    else:
        top_k = 20
        temperature = 0.6

    speed = role.get("sovits_speed", 1.0) if role else 1.0
    # 文本语言仍是 zh。四川话角色另传 accent，让音素按成渝话改声母、韵母和声调。
    text_lang = "zh"
    accent = "sichuan" if is_sichuan else ""
    out_wav = Path(out_path).with_suffix(".wav")
    role_id = str((role or {}).get("id") or ref.get("name") or "voice")
    seed = 1000 + (zlib.adler32(role_id.encode("utf-8")) % 100000)
    print(
        f"🎙️ [GPT-SoVITS-Direct] 复用常驻推理 → 参考音色: {ref['name']} / 文本语言: {text_lang} / 口音: {accent or '普通话'} / seed: {seed}",
        flush=True,
    )
    try:
        ok = _sovits_worker_request({
            "text": clean_text,
            "text_lang": text_lang,
            "ref_audio": str(ref["path"]),
            "prompt_text": str(ref["prompt_text"]),
            "prompt_lang": "zh",
            "output": str(out_wav),
            "top_k": top_k,
            "top_p": 0.6,
            "temperature": temperature,
            "speed": speed,
            "sample_steps": 4,
            "seed": seed,
            "accent": accent,
        }, timeout=timeout)
    except Exception as exc:
        print(f"⚠️ [GPT-SoVITS-Direct] {exc}", flush=True)
        return False
    if not ok:
        return False
    if str(out_path) != str(out_wav):
        import shutil
        shutil.copy2(str(out_wav), str(out_path))
    print(f"✅ [GPT-SoVITS-Direct] 合成成功: {out_path} ({out_wav.stat().st_size} bytes)", flush=True)
    return True


def synthesize_with_sovits(text, out_path, role=None, timeout=900):
    """使用 GPT-SoVITS 进行本地语音克隆合成（支持 HTTP 与直接离线推理双模式）"""
    ref = select_voice_ref(role)
    if not ref:
        print("[GPT-SoVITS] 未找到本地参考音频，跳过本地克隆。", flush=True)
        return False

    clean_text = clean_tts_text(text)
    is_sichuan = role and role.get("accent") == "sichuan"

    # 四川话音色应用词汇转换
    if is_sichuan:
        try:
            import importlib.util
            spec = importlib.util.find_spec("api_sichuan_voice_config")
            if spec:
                import api_sichuan_voice_config
                clean_text = api_sichuan_voice_config.apply_dialect_transform(clean_text, "medium")
                clean_text = api_sichuan_voice_config.format_sichuan_text_for_tts(clean_text)
                print(f"🌶️ [四川话] 转换后文本: {clean_text[:50]}...", flush=True)
        except Exception as e:
            print(f"🌶️ [四川话] 词汇转换失败，使用原始文本: {e}", flush=True)

    # 1. 9873 不在线就走常驻离线推理。混剪会话 hold 住时，整轮共用这一次加载。
    if not is_sovits_online(timeout=0.5):
        if _sovits_holds > 0:
            print("[GPT-SoVITS] 本轮混剪共用已加载模型，整轮结束再释放内存。", flush=True)
        else:
            print("[GPT-SoVITS] 按需拉起离线推理，本句结束后释放内存。", flush=True)
        try:
            return synthesize_with_sovits_direct(clean_text, out_path, ref, role=role, is_sichuan=is_sichuan, timeout=timeout)
        finally:
            _finish_sovits_call()

    kind = sovits_api_kind()
    if not kind:
        print("[GPT-SoVITS] HTTP API 响应异常，停掉常驻引擎并改走常驻离线推理...", flush=True)
        release_sovits_after_use()
        try:
            return synthesize_with_sovits_direct(clean_text, out_path, ref, role=role, is_sichuan=is_sichuan, timeout=timeout)
        finally:
            _finish_sovits_call()
    
    # 根据性别调整参数
    gender = role.get("gender") if role else None
    if is_sichuan and gender:
        if gender == "male":
            top_k = 15
            temperature = 0.5
        else:  # female
            top_k = 25
            temperature = 0.7
    else:
        top_k = 20
        temperature = 0.6
    
    v2_params = {
        "text": clean_text,
        "text_lang": "zh",
        "ref_audio_path": ref["path"],
        "prompt_lang": "zh",
        "prompt_text": ref["prompt_text"],
        "text_split_method": "cut2",
        "top_k": top_k,
        "top_p": 0.6,
        "temperature": temperature,
        "batch_size": 1,
        "media_type": "wav",
        "streaming_mode": "false",
        "repetition_penalty": 1.35,
        "speed_factor": role.get("sovits_speed", 1.0) if role else 1.0,
    }
    v1_payload = {
        "text": clean_text,
        "text_language": "四川话" if is_sichuan else "中文",
        "refer_wav_path": ref["path"],
        "prompt_language": "中文",
        "prompt_text": ref["prompt_text"],
        "cut_punc": "，。！？!?；;",
        "top_k": top_k,
        "top_p": 0.6,
        "temperature": temperature,
        "speed": role.get("sovits_speed", 1.0) if role else 1.0,
        "sample_steps": 32,
        "if_sr": False,
    }
    
    # 根据角色添加日志
    voice_type = "🌶️ 四川话" if is_sichuan else "🎙️ 普通话"
    print(f"{voice_type} GPT-SoVITS 合成 - 角色: {role.get('name', role.get('id', '')) if role else '默认'} / 参考: {ref['name']} / 性别: {gender or '未知'}", flush=True)
    
    if kind == "v2":
        if v2_params.get("streaming_mode") == "false":
            v2_params["streaming_mode"] = False
        body = json.dumps(v2_params, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            f"{SOVITS_URL}/tts",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
    elif kind == "v1":
        body = json.dumps(v1_payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            f"{SOVITS_URL}/",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
    
    success = False
    try:
        print(f"🎙️ [GPT-SoVITS] 使用本地音色: {ref['name']} / {kind}", flush=True)
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            data = resp.read()

        audio_bytes = b""
        # 1. 检查是否为直接的二进制音频
        if data.startswith(b"RIFF") or data.startswith(b"ID3") or data.startswith(b"\xff\xfb") or data.startswith(b"\xff\xf3") or data.startswith(b"OggS"):
            audio_bytes = data
        else:
            # 2. 尝试解析 NDJSON 或单一 JSON 中的 base64 音频块
            import base64
            chunks = []
            for line in data.split(b"\n"):
                line = line.strip()
                if not line:
                    continue
                try:
                    j = json.loads(line)
                    b64 = j.get("data") or j.get("audio") or (j.get("result") or {}).get("audio") or ""
                    if b64:
                        chunks.append(base64.b64decode(b64))
                except Exception:
                    pass
            if chunks:
                audio_bytes = b"".join(chunks)
            elif not data.startswith(b"{"):
                audio_bytes = data

        if len(audio_bytes) > 2000:
            Path(out_path).write_bytes(audio_bytes)
            success = True
            print(f"✅ [GPT-SoVITS] 合成成功，输出: {out_path} ({len(audio_bytes)} bytes)", flush=True)
        else:
            print(f"[GPT-SoVITS] HTTP解析音频过小({len(audio_bytes)} bytes)，尝试离线直接推理...", flush=True)
            success = synthesize_with_sovits_direct(clean_text, out_path, ref, role=role, is_sichuan=is_sichuan, timeout=timeout)
    except Exception as e:
        print(f"[GPT-SoVITS] HTTP调用失败: {type(e).__name__}: {e}，尝试离线直接推理...", flush=True)
        success = synthesize_with_sovits_direct(clean_text, out_path, ref, role=role, is_sichuan=is_sichuan, timeout=timeout)
    finally:
        if _sovits_holds <= 0:
            print("[GPT-SoVITS] 单次合成结束，关闭引擎以释放内存。", flush=True)
        _finish_sovits_call()

    return success


def local_voice_status():
    refs = list_local_voice_refs()
    return {
        "sovits_url": SOVITS_URL,
        "sovits_online": is_sovits_online(timeout=1),
        "sovits_api": sovits_api_kind(timeout=1),
        "voice_lib_dir": str(VOICE_LIB_DIR),
        "voice_ref_count": len(refs),
        "voice_refs": refs[:8],
    }
