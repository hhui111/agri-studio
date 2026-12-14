#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Direct CLI inference for GPT-SoVITS V3 without requiring socket/port binding.
Compatible with Python 3.9+ under /opt/miniconda3/envs/gpt-sovits.
"""

import json
import os
import sys
import argparse
import threading
import time
from pathlib import Path

# 与 api_local_voice_engines._SOVITS_MPS_MIN_RAM 保持一致。
_MPS_MIN_RAM = 20 * 1024 ** 3


def _release_infer_process():
    """停掉本进程拉起的模型子进程。主进程随后 os._exit，避免解释器退出时继续占内存。"""
    try:
        import multiprocessing
        children = multiprocessing.active_children()
        for child in children:
            try:
                child.terminate()
            except Exception:
                pass
        for child in children:
            try:
                child.join(timeout=1)
            except Exception:
                pass
            if child.is_alive():
                try:
                    child.kill()
                except Exception:
                    pass
    except Exception:
        pass

# Multi-thread optimization for Apple Silicon CPU cores
os.environ["OMP_NUM_THREADS"] = "8"
os.environ["MKL_NUM_THREADS"] = "8"
os.environ["OPENBLAS_NUM_THREADS"] = "8"
os.environ["VECLIB_MAXIMUM_THREADS"] = "8"
os.environ["NUMEXPR_NUM_THREADS"] = "8"

# Ensure paths for GPT-SoVITS
SOVITS_ROOT = Path("/path/to/home/GPT-SoVITS")
if str(SOVITS_ROOT) not in sys.path:
    sys.path.insert(0, str(SOVITS_ROOT))
if str(SOVITS_ROOT / "GPT_SoVITS") not in sys.path:
    sys.path.insert(0, str(SOVITS_ROOT / "GPT_SoVITS"))

os.chdir(str(SOVITS_ROOT))

# 离线环境坚固保障：彻底拦截并禁用 nltk.download，并为 pos_tag 提供离线映射，避免断网时阻塞
try:
    import nltk
    nltk.pos_tag = lambda tokens, *a, **kw: [(w, 'NN') for w in tokens]
    nltk.download = lambda *a, **kw: False
except Exception:
    pass


def _host_ram_bytes():
    try:
        return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES"))
    except (AttributeError, OSError, ValueError):
        return 0


def _watch_parent():
    """工作台被挤死后，本进程不要变成孤儿继续占着十几 GB。"""
    parent = os.getppid()
    while True:
        time.sleep(2)
        ppid = os.getppid()
        if ppid != parent or ppid <= 1:
            os._exit(0)


def main():
    parser = argparse.ArgumentParser(description="Direct GPT-SoVITS inference")
    parser.add_argument("--serve", action="store_true", help="Load the model once and accept JSON requests on stdin")
    parser.add_argument("--text", default="", help="Target text to synthesize")
    parser.add_argument("--ref_audio", default="", help="Path to reference audio")
    parser.add_argument("--prompt_text", default="", help="Prompt text of reference audio")
    parser.add_argument("--output", default="", help="Output wav file path")
    parser.add_argument("--text_lang", default="zh", help="Language of target text. This model only accepts zh; sc is coerced to zh.")
    parser.add_argument("--prompt_lang", default="zh", help="Language of prompt text")
    parser.add_argument("--top_k", type=int, default=20, help="top_k")
    parser.add_argument("--top_p", type=float, default=0.6, help="top_p")
    parser.add_argument("--temperature", type=float, default=0.6, help="temperature")
    parser.add_argument("--speed", type=float, default=1.0, help="speed factor")
    parser.add_argument("--sample_steps", type=int, default=32, help="sample steps")
    parser.add_argument(
        "--config",
        default="/path/to/home/GPT-SoVITS/GPT_SoVITS/configs/tts_infer_yulinghui_v3.yaml",
        help="Config file path",
    )
    args = parser.parse_args()
    if args.serve:
        threading.Thread(target=_watch_parent, name="sovits-parent-watch", daemon=True).start()

    if not args.serve and not (args.text and args.ref_audio and args.prompt_text and args.output):
        print("ERROR: one-shot mode needs --text --ref_audio --prompt_text --output", file=sys.stderr)
        sys.exit(1)

    if not args.serve:
        ref_audio = Path(args.ref_audio)
        if not ref_audio.exists():
            print(f"ERROR: Reference audio not found: {ref_audio}", file=sys.stderr)
            sys.exit(1)
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)

    # 离线环境兜底：确保 nltk pos_tag 在纯离线断网时稳定运行，不因在线下载阻塞
    try:
        import nltk
        orig_pos_tag = getattr(nltk, "pos_tag", None)
        def _safe_pos_tag(tokens, *a, **kw):
            try:
                if orig_pos_tag:
                    return orig_pos_tag(tokens, *a, **kw)
            except Exception:
                pass
            return [(w, "NN") for w in tokens]
        nltk.pos_tag = _safe_pos_tag
    except Exception:
        pass

    print("STAGE import-tts", flush=True)
    import soundfile as sf
    import torch
    from GPT_SoVITS.TTS_infer_pack.TTS import TTS, TTS_Config

    tts_config = TTS_Config(args.config)
    want = os.environ.get("AGRI_SOVITS_DEVICE", "").strip().lower()
    ram = _host_ram_bytes()
    if want not in {"cpu", "mps"}:
        if ram and ram < _MPS_MIN_RAM:
            want = "cpu"
        else:
            want = "mps" if torch.backends.mps.is_available() else "cpu"
    elif want == "mps" and not torch.backends.mps.is_available():
        want = "cpu"
    tts_config.device = torch.device(want)
    tts_config.is_half = False
    tts_config.configs["device"] = want
    tts_config.configs["is_half"] = False
    print(f"STAGE device {want}", flush=True)
    try:
        tts_pipeline = TTS(tts_config)
    except Exception as exc:
        if want != "cpu":
            print(f"STAGE mps-failed {exc}", flush=True)
            tts_config.device = torch.device("cpu")
            tts_config.configs["device"] = "cpu"
            tts_pipeline = TTS(tts_config)
            want = "cpu"
        else:
            raise
    print(f"RESULT READY device={want}", flush=True)

    def _synthesize_one(text, text_lang, ref_audio, prompt_text, prompt_lang, out_path, top_k, top_p, temperature, speed, sample_steps, seed, accent=""):
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        lang = (text_lang or "zh").strip().lower()
        if lang in {"sc", "sichuan", "四川话"}:
            lang = "zh"
        if accent == "sichuan":
            os.environ["AGRI_SOVITS_ACCENT"] = "sichuan"
            print("STAGE accent sichuan", flush=True)
        else:
            os.environ.pop("AGRI_SOVITS_ACCENT", None)
        req = {
            "text": text,
            "text_lang": lang,
            "ref_audio_path": str(ref_audio),
            "prompt_text": prompt_text,
            "prompt_lang": prompt_lang or "zh",
            "top_k": int(top_k),
            "top_p": float(top_p),
            "temperature": float(temperature),
            "text_split_method": "cut5" if accent == "sichuan" else "cut2",
            "batch_size": 1,
            "media_type": "wav",
            "streaming_mode": False,
            "speed_factor": float(speed),
            "seed": int(seed),
            "parallel_infer": False,
            "repetition_penalty": 1.35,
            "sample_steps": int(sample_steps),
        }
        print("STAGE synthesize", flush=True)
        tts_gen = tts_pipeline.run(req)
        sr, audio_data = next(tts_gen)
        sf.write(str(out_path), audio_data, sr, format="wav")
        return out_path.stat().st_size

    if args.serve:
        for raw in sys.stdin:
            raw = raw.strip()
            if not raw:
                continue
            try:
                job = json.loads(raw)
            except Exception as exc:
                print(f"RESULT ERROR bad-json {exc}", flush=True)
                continue
            if job.get("cmd") == "stop":
                break
            try:
                size = _synthesize_one(
                    job.get("text") or "",
                    job.get("text_lang") or "zh",
                    job.get("ref_audio") or "",
                    job.get("prompt_text") or "",
                    job.get("prompt_lang") or "zh",
                    job.get("output") or "",
                    job.get("top_k") or 15,
                    job.get("top_p") or 0.6,
                    job.get("temperature") or 0.5,
                    job.get("speed") or 1.0,
                    job.get("sample_steps") or 4,
                    job.get("seed") if job.get("seed") is not None else 1984,
                    job.get("accent") or "",
                )
                print(f"RESULT SUCCESS {size} {job.get('output')}", flush=True)
            except Exception as exc:
                print("RESULT ERROR " + str(exc).replace("\n", " ")[:500], flush=True)
        _release_infer_process()
        os._exit(0)

    try:
        size = _synthesize_one(
            args.text,
            args.text_lang,
            args.ref_audio,
            args.prompt_text,
            args.prompt_lang,
            args.output,
            args.top_k,
            args.top_p,
            args.temperature,
            args.speed,
            args.sample_steps,
            1984,
        )
        print(f"SUCCESS: {size} bytes written to {args.output}", flush=True)
        _release_infer_process()
        os._exit(0)
    except Exception as e:
        print(f"ERROR during synthesis: {e}", file=sys.stderr, flush=True)
        _release_infer_process()
        os._exit(2)


if __name__ == "__main__":
    main()
