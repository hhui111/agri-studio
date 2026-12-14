#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""8899 文本/视觉模型三级链：CLI API → Ollama Cloud → Google AI Studio。

不回退豆包/Ark/OmniRoute/千问。密钥只从本机私密配置或环境变量读取，日志不打印密钥。
"""
from __future__ import annotations

import json
import os
import re
import ssl
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

PROVIDERS_FILE = Path.home() / ".agri_studio" / "llm_providers.json"
CLIPROXY_KEY_FILE = Path.home() / ".cli-proxy-api" / "client-api-key.txt"
CLI_BASE = "http://127.0.0.1:8317/v1"
OLLAMA_CHAT = "https://ollama.com/api/chat"
GOOGLE_BASE = "https://generativelanguage.googleapis.com/v1beta/models/"

CLI_MODELS = ["gemini-3.8-flash-tiered"]
# 写作模型分层路由策略：
# 全部统一走免费/充裕的 gemini-3.8-flash-tiered；停用付费的 gemini-4-argon。
WRITING_DEFAULT_MODEL = os.getenv("WRITING_DEFAULT_MODEL", "gemini-3.8-flash-tiered").strip() or "gemini-3.8-flash-tiered"
WRITING_PREMIUM_MODEL = "gemini-3.8-flash-tiered"
WRITING_MODEL = WRITING_DEFAULT_MODEL
WRITING_THINKING = "medium"
WRITING_DEFAULT_MAX_TOKENS = 4096
WRITING_HARD_CAP = 24576
GOOGLE_EMBED_MODELS = ["gemini-embedding-001", "text-embedding-004"]
# 向量后端开关："google" 或 "ollama"。不同模型维度不同，切换后必须重建 index.json 的检索条目。
EMBED_BACKEND = os.getenv("AGRI_EMBED_BACKEND", "ollama").strip().lower() or "ollama"
OLLAMA_EMBED_URL = os.getenv("OLLAMA_EMBED_URL", "http://127.0.0.1:11434/api/embed")
OLLAMA_EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "bge-m3").strip() or "bge-m3"
OLLAMA_EMBED_MIN_TIMEOUT = 120  # 模型冷启动加载较慢
CLI_VISION_MODELS = ["gemini-3.8-flash-tiered"]
OLLAMA_MODELS = [
    "gemma4:31b",
    "gpt-oss:120b",
    "gpt-oss:20b",
    "nemotron-3-nano:30b",
    "nemotron-3-super",
    "nemotron-3-ultra",
]
GOOGLE_MODELS = ["gemini-2.5-flash", "gemini-2.5-pro"]
GOOGLE_VISION_MODELS = ["gemini-2.5-flash", "gemini-2.5-pro"]


def _mask(value: str) -> str:
    text = str(value or "")
    if len(text) <= 8:
        return "***"
    return text[:3] + "…" + text[-4:]


def _split_csv(raw: str) -> List[str]:
    return [item.strip() for item in str(raw or "").split(",") if item.strip()]


def _read_json(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _file_key(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _provider_keys(block: Any) -> List[str]:
    keys: List[str] = []
    if isinstance(block, dict):
        raw_list = block.get("api_keys") or block.get("keys") or []
        if isinstance(raw_list, list):
            for item in raw_list:
                if isinstance(item, dict):
                    key = str(item.get("key") or "").strip()
                else:
                    key = str(item or "").strip()
                if key and key not in keys:
                    keys.append(key)
        single = str(block.get("api_key") or "").strip()
        if single and single not in keys:
            keys.append(single)
    return keys


def load_providers() -> Dict[str, Any]:
    file_cfg = _read_json(PROVIDERS_FILE)
    cli = file_cfg.get("cliapi") if isinstance(file_cfg.get("cliapi"), dict) else {}
    ollama = file_cfg.get("ollama_cloud") if isinstance(file_cfg.get("ollama_cloud"), dict) else {}
    google = file_cfg.get("google_ai_studio") if isinstance(file_cfg.get("google_ai_studio"), dict) else {}

    cli_key = (
        os.getenv("CLIPROXYAPI_KEY", "").strip()
        or _file_key(CLIPROXY_KEY_FILE)
        or (_provider_keys(cli)[0] if _provider_keys(cli) else "")
    )
    ollama_keys = _split_csv(os.getenv("OLLAMA_CLOUD_KEYS", "")) or _provider_keys(ollama)
    if not ollama_keys:
        for name in ("OLLAMA_CLOUD_KEY", "OLLAMA_API_KEY"):
            value = os.getenv(name, "").strip()
            if value:
                ollama_keys = [value]
                break
    google_keys = _split_csv(os.getenv("GEMINI_KEYS", "")) or _provider_keys(google)
    if not google_keys:
        for name in ("GOOGLE_AI_STUDIO_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
            value = os.getenv(name, "").strip().strip('"')
            if value:
                google_keys.append(value)

    cli_models = cli.get("models") if isinstance(cli.get("models"), list) else CLI_MODELS
    ollama_models = _split_csv(os.getenv("OLLAMA_CLOUD_MODELS", "")) or (
        ollama.get("models") if isinstance(ollama.get("models"), list) else OLLAMA_MODELS
    )
    google_models = google.get("models") if isinstance(google.get("models"), list) else GOOGLE_MODELS

    # 2026-12-11 h-a27bcd79：降级链从配置读取，complete_writing 据此真实降级
    chain_cfg = file_cfg.get("chain")
    chain = [str(x).strip() for x in chain_cfg if str(x).strip()] if isinstance(chain_cfg, list) else []
    pool = file_cfg.get("local_pool") if isinstance(file_cfg.get("local_pool"), dict) else {}
    pool_keys = _provider_keys(pool)

    return {
        "chain": chain or ["cliapi", "ollama_cloud", "google_ai_studio"],
        "local_pool": {
            "base_url": str(pool.get("base_url") or "").rstrip("/"),
            "api_keys": pool_keys,
            "models": [str(m).strip() for m in (pool.get("models") or []) if str(m).strip()],
        },
        "cliapi": {
            "base_url": (os.getenv("CLIPROXYAPI_BASE_URL") or cli.get("base_url") or CLI_BASE).rstrip("/"),
            "api_keys": [cli_key] if cli_key else [],
            "models": [str(m).strip() for m in cli_models if str(m).strip()],
        },
        "ollama_cloud": {
            "endpoint": str(ollama.get("endpoint") or OLLAMA_CHAT),
            "api_keys": ollama_keys,
            "models": [str(m).strip() for m in ollama_models if str(m).strip()],
        },
        "google_ai_studio": {
            "endpoint": str(google.get("endpoint") or GOOGLE_BASE),
            "api_keys": google_keys,
            "models": [str(m).strip() for m in google_models if str(m).strip()],
        },
    }


def status() -> Dict[str, Any]:
    cfg = load_providers()
    return {
        "success": True,
        "chain": ["cliapi", "ollama_cloud", "google_ai_studio"],
        "cliapi": {
            "base_url": cfg["cliapi"]["base_url"],
            "models": cfg["cliapi"]["models"],
            "has_key": bool(cfg["cliapi"]["api_keys"]),
            "key_count": len(cfg["cliapi"]["api_keys"]),
        },
        "ollama_cloud": {
            "endpoint": cfg["ollama_cloud"]["endpoint"],
            "models": cfg["ollama_cloud"]["models"],
            "has_key": bool(cfg["ollama_cloud"]["api_keys"]),
            "key_count": len(cfg["ollama_cloud"]["api_keys"]),
        },
        "google_ai_studio": {
            "endpoint": cfg["google_ai_studio"]["endpoint"],
            "models": cfg["google_ai_studio"]["models"],
            "has_key": bool(cfg["google_ai_studio"]["api_keys"]),
            "key_count": len(cfg["google_ai_studio"]["api_keys"]),
        },
        "embedding": {
            "provider": "ollama" if EMBED_BACKEND == "ollama" else "cliapi → google_ai_studio",
            "models": [OLLAMA_EMBED_MODEL] if EMBED_BACKEND == "ollama" else _embed_models(),
        },
    }


def openai_style_chain() -> List[Dict[str, str]]:
    cfg = load_providers()
    models = cfg["cliapi"]["models"] or CLI_MODELS
    return [
        {
            "id": models[0],
            "provider": "cliapi",
            "url": cfg["cliapi"]["base_url"].rstrip("/") + "/chat/completions",
        }
    ]


def _http_json(url: str, payload: Dict[str, Any], headers: Dict[str, str], timeout: int) -> Dict[str, Any]:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    context = None if url.startswith("http://127.0.0.1") or url.startswith("http://localhost") else ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=context) as response:
            return {"ok": True, "status": response.status, "data": json.loads(response.read().decode("utf-8"))}
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", "replace")[:400]
        except Exception:
            body = ""
        return {"ok": False, "status": exc.code, "error": f"HTTP {exc.code}", "body": body}
    except Exception as exc:
        return {"ok": False, "status": 0, "error": f"{type(exc).__name__}: {exc}"}


def _openai_text(data: Dict[str, Any]) -> str:
    choices = data.get("choices") or []
    if not choices:
        return ""
    message = (choices[0] or {}).get("message") or {}
    content = message.get("content") or ""
    if isinstance(content, list):
        return "".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in content
        ).strip()
    return str(content).strip()


def _google_text(data: Dict[str, Any]) -> str:
    parts = (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
    return "".join(part.get("text", "") for part in parts if not part.get("thought")).strip()


def _ollama_text(data: Dict[str, Any]) -> str:
    return str((data.get("message") or {}).get("content") or "").strip()


def _json_hint(prompt: str, json_mode: bool) -> str:
    if not json_mode:
        return prompt
    if "只输出" in prompt and "JSON" in prompt.upper():
        return prompt
    return prompt + "\n\n严格只输出合法 JSON 对象，不要 markdown 代码块、不要解释。"


def complete(
    prompt: str,
    *,
    max_tokens: Optional[int] = None,
    json_mode: bool = False,
    temperature: float = 0.3,
    timeout: int = 180,
    skip_cliapi: bool = False,
) -> Dict[str, Any]:
    cfg = load_providers()
    errors: List[str] = []
    text_prompt = _json_hint(prompt, json_mode)

    cli = cfg["cliapi"]
    for model in ([] if skip_cliapi else cli["models"][:3]):
        for key in cli["api_keys"][:1]:
            payload: Dict[str, Any] = {
                "model": model,
                "messages": [{"role": "user", "content": text_prompt}],
                "temperature": temperature,
            }
            if max_tokens:
                payload["max_tokens"] = int(max_tokens)
            if json_mode:
                payload["response_format"] = {"type": "json_object"}
            result = _http_json(
                cli["base_url"].rstrip("/") + "/chat/completions",
                payload,
                {"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
                timeout,
            )
            if result.get("ok"):
                text = _openai_text(result.get("data") or {})
                if text:
                    print(f"📡 LLM cliapi/{model} 成功")
                    return {"success": True, "text": text, "provider": "cliapi", "model": model}
                errors.append(f"cliapi/{model}: 空响应")
                continue
            status = int(result.get("status") or 0)
            errors.append(f"cliapi/{model}: {result.get('error')}")
            if json_mode and status == 400:
                payload.pop("response_format", None)
                retry = _http_json(
                    cli["base_url"].rstrip("/") + "/chat/completions",
                    payload,
                    {"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
                    timeout,
                )
                if retry.get("ok"):
                    text = _openai_text(retry.get("data") or {})
                    if text:
                        print(f"📡 LLM cliapi/{model} 去 json_mode 成功")
                        return {"success": True, "text": text, "provider": "cliapi", "model": model}
            if status in (401, 403, 404, 429):
                continue

    ollama = cfg["ollama_cloud"]
    attempts = 0
    for key in ollama["api_keys"]:
        for model in ollama["models"][:4]:
            attempts += 1
            if attempts > 8:
                break
            names = [model]
            if not str(model).endswith("-cloud"):
                names.append(f"{model}-cloud")
            result = {"ok": False, "error": "未尝试"}
            for name in names:
                payload = {
                    "model": name,
                    "messages": [{"role": "user", "content": text_prompt}],
                    "stream": False,
                    "options": {"temperature": temperature},
                }
                result = _http_json(
                    ollama["endpoint"],
                    payload,
                    {"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
                    timeout,
                )
                if result.get("ok"):
                    model = name
                    break
                if int(result.get("status") or 0) not in (404, 400):
                    break
            if result.get("ok"):
                text = _ollama_text(result.get("data") or {})
                if text:
                    print(f"📡 LLM ollama/{model} 成功")
                    return {"success": True, "text": text, "provider": "ollama_cloud", "model": model}
                errors.append(f"ollama/{model}: 空响应")
                continue
            errors.append(f"ollama/{model}: {result.get('error')}")
            if int(result.get("status") or 0) in (401, 403, 429):
                break
        if attempts > 8:
            break

    google = cfg["google_ai_studio"]
    for model in google["models"][:2]:
        for key in google["api_keys"][:2]:
            gen: Dict[str, Any] = {"temperature": temperature, "maxOutputTokens": int(max_tokens or 4096)}
            if json_mode:
                gen["responseMimeType"] = "application/json"
            payload = {
                "contents": [{"role": "user", "parts": [{"text": text_prompt}]}],
                "generationConfig": gen,
            }
            url = google["endpoint"].rstrip("/")
            if not url.endswith("/models") and "/models/" not in url + "/":
                url = url.rstrip("/") + "/models"
            if not url.endswith("/"):
                url += "/"
            result = _http_json(
                url + model + ":generateContent",
                payload,
                {"Content-Type": "application/json", "x-goog-api-key": key},
                min(timeout, 120),
            )
            if result.get("ok"):
                text = _google_text(result.get("data") or {})
                if text:
                    print(f"📡 LLM google/{model} 成功")
                    return {"success": True, "text": text, "provider": "google_ai_studio", "model": model}
                errors.append(f"google/{model}: 空响应")
                continue
            errors.append(f"google/{model}: {result.get('error')}")
            if int(result.get("status") or 0) in (401, 403, 429):
                continue

    summary = "；".join(errors[-8:]) or "三级链均不可用"
    print(f"❌ LLM 三级链失败: {summary}")
    return {"success": False, "text": "", "provider": "", "model": "", "error": summary}


def _writing_max_tokens(requested: Optional[int]) -> int:
    try:
        limit = int(requested) if requested else WRITING_DEFAULT_MAX_TOKENS
    except (TypeError, ValueError):
        limit = WRITING_DEFAULT_MAX_TOKENS
    if limit < 1:
        limit = WRITING_DEFAULT_MAX_TOKENS
    return min(limit, WRITING_HARD_CAP)


def _strip_think(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", str(text or ""), flags=re.DOTALL | re.IGNORECASE).strip()


def _writing_attempt_cliapi(cfg, target_model, text_prompt, cap, level, json_mode, timeout):
    """写稿链第 1 站：cliapi（本地网关/代理池）。返回 (text, attempt_record)。"""
    cli = cfg["cliapi"]
    keys = cli.get("api_keys") or []
    if not keys:
        return "", {"provider": "cliapi", "model": target_model, "ok": False,
                    "error": "CLIProxyAPI 没有可用密钥"}
    payload: Dict[str, Any] = {
        "model": target_model,
        "messages": [{"role": "user", "content": text_prompt}],
        "max_tokens": cap,
    }
    if "argon" in str(target_model) or "tiered" in str(target_model):
        payload["thinking_level"] = level
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    url = cli["base_url"].rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {keys[0]}"}
    result = _http_json(url, payload, headers, timeout)
    # json_mode 下若服务端不支持 response_format，去掉后重试一次
    if json_mode and not result.get("ok") and int(result.get("status") or 0) == 400:
        payload.pop("response_format", None)
        result = _http_json(url, payload, headers, timeout)
    if result.get("ok"):
        text = _strip_think(_openai_text(result.get("data") or {}))
        if text:
            return text, {"provider": "cliapi", "model": target_model, "ok": True, "error": ""}
        return "", {"provider": "cliapi", "model": target_model, "ok": False, "error": "空响应"}
    return "", {"provider": "cliapi", "model": target_model, "ok": False,
                "error": str(result.get("error") or "请求失败")}


def _writing_attempt_ollama(cfg, text_prompt, cap, json_mode, timeout):
    """写稿链第 2 站：ollama cloud。返回 (text, model, attempt_record)。"""
    ollama = cfg["ollama_cloud"]
    keys, models = ollama.get("api_keys") or [], (ollama.get("models") or [])[:4]
    if not keys or not models:
        return "", "", {"provider": "ollama_cloud", "model": "", "ok": False,
                        "error": "未配置密钥或模型"}
    last_error = "不可用"
    attempts = 0
    for key in keys[:2]:
        for model in models:
            attempts += 1
            if attempts > 8:
                break
            names = [model] if str(model).endswith("-cloud") else [model, f"{model}-cloud"]
            result = {"ok": False, "error": "未尝试"}
            for name in names:
                payload = {
                    "model": name,
                    "messages": [{"role": "user", "content": text_prompt}],
                    "stream": False,
                    "options": {"temperature": 0.3, "num_predict": int(cap)},
                }
                result = _http_json(
                    ollama["endpoint"], payload,
                    {"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
                    timeout,
                )
                if result.get("ok"):
                    model = name
                    break
                if int(result.get("status") or 0) not in (404, 400):
                    break
            if result.get("ok"):
                text = _strip_think(_ollama_text(result.get("data") or {}))
                if text:
                    return text, model, {"provider": "ollama_cloud", "model": model,
                                         "ok": True, "error": ""}
                last_error = "空响应"
                continue
            last_error = str(result.get("error") or "请求失败")
        if attempts > 8:
            break
    return "", "", {"provider": "ollama_cloud", "model": "", "ok": False, "error": last_error}


def _writing_attempt_google(cfg, text_prompt, cap, json_mode, timeout):
    """写稿链第 3 站：google ai studio。返回 (text, model, attempt_record)。"""
    google = cfg["google_ai_studio"]
    keys, models = (google.get("api_keys") or [])[:2], (google.get("models") or [])[:2]
    if not keys or not models:
        return "", "", {"provider": "google_ai_studio", "model": "", "ok": False,
                        "error": "未配置密钥或模型"}
    last_error = "不可用"
    for model in models:
        for key in keys:
            gen: Dict[str, Any] = {"temperature": 0.3, "maxOutputTokens": int(cap)}
            if json_mode:
                gen["responseMimeType"] = "application/json"
            payload = {
                "contents": [{"role": "user", "parts": [{"text": text_prompt}]}],
                "generationConfig": gen,
            }
            url = google["endpoint"].rstrip("/")
            if not url.endswith("/models") and "/models/" not in url + "/":
                url = url.rstrip("/") + "/models"
            if not url.endswith("/"):
                url += "/"
            result = _http_json(
                url + model + ":generateContent", payload,
                {"Content-Type": "application/json", "x-goog-api-key": key},
                min(timeout, 120),
            )
            if result.get("ok"):
                text = _strip_think(_google_text(result.get("data") or {}))
                if text:
                    return text, model, {"provider": "google_ai_studio", "model": model,
                                         "ok": True, "error": ""}
                last_error = "空响应"
                continue
            last_error = str(result.get("error") or "请求失败")
    return "", "", {"provider": "google_ai_studio", "model": "", "ok": False, "error": last_error}


def _writing_attempt_local_pool(cfg, text_prompt, cap, json_mode, timeout):
    """写稿链备用站：本机 18889 模型池（OpenAI 兼容接口）。

    2026-12-11 h-a27bcd79：8317 网关停摆后，18889 是现成可用的本地池。
    把它单列为一站，cliapi 主站失败时立即接管，避免依赖已失效密钥的
    ollama/google 公网站。返回 (text, model, attempt_record)。
    """
    pool = cfg.get("local_pool") or {}
    if not pool.get("base_url"):
        return "", "", {"provider": "local_pool", "model": "", "ok": False,
                        "error": "未配置 local_pool"}
    keys = pool.get("api_keys") or []
    models = pool.get("models") or []
    if not keys or not models:
        return "", "", {"provider": "local_pool", "model": "", "ok": False,
                        "error": "local_pool 未配置密钥或模型"}
    url = str(pool["base_url"]).rstrip("/") + "/chat/completions"
    last_error = "不可用"
    for model in models:
        payload: Dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": text_prompt}],
            "max_tokens": int(cap),
        }
        result = _http_json(
            url, payload,
            {"Content-Type": "application/json", "Authorization": f"Bearer {keys[0]}"},
            min(timeout, 120),
        )
        if result.get("ok"):
            text = _strip_think(_openai_text(result.get("data") or {}))
            if text:
                return text, model, {"provider": "local_pool", "model": model,
                                     "ok": True, "error": ""}
            last_error = "空响应"
            continue
        last_error = str(result.get("error") or "请求失败")
    return "", "", {"provider": "local_pool", "model": "", "ok": False, "error": last_error}


def complete_writing(
    prompt: str,
    *,
    max_tokens: Optional[int] = None,
    json_mode: bool = False,
    timeout: int = 180,
    thinking_level: str = WRITING_THINKING,
    creative: bool = False,
) -> Dict[str, Any]:
    """写作模型：默认 3.8 Flash；creative/USE_GEMINI4_ALWAYS 时走 gemini-4-argon。

    2026-12-11 h-a27bcd79：原来只打 cliapi 一头，网关停了就返回空，
    chain 配置形同虚设。现在按 chain 真实降级，每站的结果（含错误）都记在
    attempts 里，全失败才返回 success=False。
    """
    force_gemini4 = os.getenv("USE_GEMINI4_ALWAYS", "0").strip().lower() in {"1", "true", "yes", "on"}
    cfg = load_providers()
    # 2026-12-11 h-a27bcd79：写稿模型从配置读取，环境变量优先。
    # 原来写死 gemini-3.8-flash-tiered，网关切到 18889 后该模型名不存在，
    # 改配置即可切换，不用动代码。
    configured = (cfg.get("cliapi", {}).get("models") or [None])[0]
    target_model = (
        os.getenv("WRITING_DEFAULT_MODEL", "").strip()
        or configured
        or WRITING_DEFAULT_MODEL
    )
    if creative or force_gemini4:
        target_model = os.getenv("WRITING_PREMIUM_MODEL", "").strip() or target_model
    cap = _writing_max_tokens(max_tokens)
    level = str(thinking_level or WRITING_THINKING).strip().lower()
    if level not in {"low", "medium", "high"}:
        level = WRITING_THINKING
    text_prompt = _json_hint(prompt, json_mode)

    # chain 以配置为准，缺省用三级默认链；未知 provider 跳过并记一条
    chain = cfg.get("chain") or ["cliapi", "ollama_cloud", "google_ai_studio"]
    if isinstance(chain, str):
        chain = [chain]
    handlers = {
        "cliapi": lambda: _writing_attempt_cliapi(cfg, target_model, text_prompt, cap, level, json_mode, timeout),
        "local_pool": lambda: _writing_attempt_local_pool(cfg, text_prompt, cap, json_mode, timeout),
        "ollama_cloud": lambda: _writing_attempt_ollama(cfg, text_prompt, cap, json_mode, timeout),
        "google_ai_studio": lambda: _writing_attempt_google(cfg, text_prompt, cap, json_mode, timeout),
    }

    attempts: List[Dict[str, Any]] = []
    for provider in chain:
        provider = str(provider).strip()
        handler = handlers.get(provider)
        if not handler:
            attempts.append({"provider": provider, "model": "", "ok": False,
                             "error": "配置的 provider 无对应实现"})
            continue
        try:
            if provider == "cliapi":
                text, record = handler()
                model = record.get("model", "")
            else:
                text, model, record = handler()
        except Exception as exc:
            record = {"provider": provider, "model": "", "ok": False,
                      "error": f"{type(exc).__name__}: {exc}"}
            text, model = "", ""
        attempts.append(record)
        if text:
            print(f"📡 LLM writing/{provider}/{model} 成功（chain 第 {len(attempts)} 站）")
            return {
                "success": True,
                "text": text,
                "provider": provider,
                "model": model,
                "thinking_level": level,
                "attempts": attempts,
            }

    summary = "；".join(
        f"{a['provider']}: {a.get('error') or '失败'}" for a in attempts
    ) or "写稿链全部不可用"
    print(f"❌ LLM writing 全链失败: {summary}")
    return {
        "success": False,
        "text": "",
        "provider": "",
        "model": "",
        "thinking_level": level,
        "error": summary,
        "attempts": attempts,
    }


def complete_vision(
    prompt: str,
    images_b64: Union[List[str], str],
    *,
    max_tokens: Optional[int] = None,
    json_mode: bool = False,
    timeout: int = 60,
) -> Dict[str, Any]:
    cfg = load_providers()
    errors: List[str] = []
    
    # 自动归一化：支持单个路径、单字符串base64或列表，消除调用方误传字符切碎隐患
    raw_list: List[str] = []
    if isinstance(images_b64, (str, bytes, Path)):
        raw_list = [str(images_b64)]
    elif isinstance(images_b64, (list, tuple)):
        raw_list = [str(it) for it in images_b64 if it]
    
    images: List[str] = []
    for item in raw_list:
        clean = str(item or "").strip()
        if not clean:
            continue
        # 防御 Errno 63 File name too long：只有正常文件路径长度（< 1024 且不含换行）才尝试 Path 探测
        if len(clean) < 1024 and "\n" not in clean:
            try:
                p = Path(clean)
                if p.exists() and p.is_file():
                    try:
                        import base64
                        encoded = base64.b64encode(p.read_bytes()).decode("utf-8")
                        images.append(encoded)
                        continue
                    except Exception:
                        pass
            except Exception:
                pass
        images.append(re.sub(r"^data:image/[^;]+;base64,", "", clean))
    images = [item for item in images if item][:3]
    text_prompt = _json_hint(prompt, json_mode)

    cli = cfg["cliapi"]
    for model in CLI_VISION_MODELS:
        for key in cli["api_keys"][:1]:
            content: List[Dict[str, Any]] = [{"type": "text", "text": text_prompt}]
            for item in images:
                content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{item}"}})
            payload: Dict[str, Any] = {
                "model": model,
                "messages": [{"role": "user", "content": content}],
                "temperature": 0.2,
            }
            if max_tokens:
                payload["max_tokens"] = int(max_tokens)
            result = _http_json(
                cli["base_url"].rstrip("/") + "/chat/completions",
                payload,
                {"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
                timeout,
            )
            if result.get("ok"):
                text = _openai_text(result.get("data") or {})
                if text:
                    print(f"📡 VLM cliapi/{model} 成功")
                    return {"success": True, "text": text, "provider": "cliapi", "model": model}
            errors.append(f"cliapi/{model}: {result.get('error') or '空响应'}")

    google = cfg["google_ai_studio"]
    for model in GOOGLE_VISION_MODELS:
        for key in google["api_keys"][:2]:
            parts: List[Dict[str, Any]] = [{"text": text_prompt}]
            for item in images:
                parts.append({"inline_data": {"mime_type": "image/jpeg", "data": item}})
            gen: Dict[str, Any] = {"temperature": 0.2, "maxOutputTokens": int(max_tokens or 2048)}
            if json_mode:
                gen["responseMimeType"] = "application/json"
            payload = {"contents": [{"role": "user", "parts": parts}], "generationConfig": gen}
            url = google["endpoint"].rstrip("/")
            if not url.endswith("/"):
                url += "/"
            if "/models/" not in url:
                url = GOOGLE_BASE
            result = _http_json(
                url + model + ":generateContent",
                payload,
                {"Content-Type": "application/json", "x-goog-api-key": key},
                timeout,
            )
            if result.get("ok"):
                text = _google_text(result.get("data") or {})
                if text:
                    print(f"📡 VLM google/{model} 成功")
                    return {"success": True, "text": text, "provider": "google_ai_studio", "model": model}
            errors.append(f"google/{model}: {result.get('error') or '空响应'}")
            if int(result.get("status") or 0) in (401, 403, 429):
                continue

    summary = "；".join(errors[-6:]) or "视觉三级链均不可用"
    print(f"❌ VLM 失败: {summary}")
    return {"success": False, "text": "", "provider": "", "model": "", "error": summary}


def _embed_models() -> List[str]:
    """固定 gemini-embedding-001 在前：已有向量索引按它的维度建，换模型会让余弦相似度失配。

    （.env 里的 GOOGLE_EMBEDDING_MODEL=text-embedding-004 只给旧脚本用，这里有意不跟随。）
    """
    return list(GOOGLE_EMBED_MODELS)


def _embed_via_cliapi(query: str, timeout: int, errors: List[str]) -> Optional[Dict[str, Any]]:
    """经本机 CLIProxyAPI 调 Google 向量模型（2026-11-04：Google key 已在 cliproxyapi 内配置）。

    依次尝试：Gemini 原生 /v1beta/models/{m}:embedContent → OpenAI 兼容 /v1/embeddings。
    """
    cli = load_providers()["cliapi"]
    keys = cli.get("api_keys") or []
    if not keys:
        errors.append("cliapi: 无密钥")
        return None
    key = keys[0]
    base = cli["base_url"].rstrip("/")  # .../v1
    root = base[:-3] if base.endswith("/v1") else base
    for model in _embed_models():
        # 1) Gemini 原生透传（cliproxyapi 已验证有此路由）
        result = _http_json(
            f"{root}/v1beta/models/{model}:embedContent",
            {"content": {"parts": [{"text": query[:8000]}]}},
            {"Content-Type": "application/json", "Authorization": f"Bearer {key}",
             "x-goog-api-key": key},
            timeout,
        )
        if result.get("ok"):
            values = ((result.get("data") or {}).get("embedding") or {}).get("values")
            if isinstance(values, list) and values:
                print(f"📡 Embedding cliapi-native/{model} dim={len(values)}")
                return {"success": True, "embedding": values, "provider": "cliapi",
                        "model": model, "dim": len(values)}
            errors.append(f"cliapi/{model}/embedContent: 空向量")
        else:
            errors.append(f"cliapi/{model}/embedContent: {result.get('error')}")
        # 2) OpenAI 兼容（当前 cliproxyapi 版本无此路由，保留以防升级后可用）
        result = _http_json(
            base + "/embeddings",
            {"model": model, "input": query[:8000]},
            {"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
            timeout,
        )
        if result.get("ok"):
            rows = (result.get("data") or {}).get("data") or []
            values = (rows[0] or {}).get("embedding") if rows else None
            if isinstance(values, list) and values:
                print(f"📡 Embedding cliapi/{model} dim={len(values)}")
                return {"success": True, "embedding": values, "provider": "cliapi",
                        "model": model, "dim": len(values)}
            errors.append(f"cliapi/{model}/embeddings: 空向量")
        else:
            errors.append(f"cliapi/{model}/embeddings: {result.get('error')}")
    return None


def active_embed_model() -> str:
    """当前后端写入索引时使用的模型名。"""
    return OLLAMA_EMBED_MODEL if EMBED_BACKEND == "ollama" else GOOGLE_EMBED_MODELS[0]


def _embed_via_ollama(query: str, timeout: int) -> Dict[str, Any]:
    """本机 Ollama 向量。失败时不回退 Google：维度不同，回退只会让检索静默得 0 分。"""
    result = _http_json(
        OLLAMA_EMBED_URL,
        {"model": OLLAMA_EMBED_MODEL, "input": query[:8000]},
        {"Content-Type": "application/json"},
        max(timeout, OLLAMA_EMBED_MIN_TIMEOUT),
    )
    if result.get("ok"):
        rows = (result.get("data") or {}).get("embeddings") or []
        values = rows[0] if rows else None
        if isinstance(values, list) and values:
            return {"success": True, "embedding": values, "provider": "ollama",
                    "model": OLLAMA_EMBED_MODEL, "dim": len(values)}
        error = f"ollama/{OLLAMA_EMBED_MODEL}: 空向量"
    else:
        error = f"ollama/{OLLAMA_EMBED_MODEL}: {result.get('error')} {result.get('body') or ''}".strip()
    print(f"❌ Embedding 失败: {error}")
    return {"success": False, "embedding": None, "error": error}


def embed(text: str, timeout: int = 20) -> Dict[str, Any]:
    """向量检索：按 EMBED_BACKEND 走本机 Ollama，或 CLIProxyAPI → Google AI Studio 直连。"""
    query = str(text or "").strip()
    if not query:
        return {"success": False, "embedding": None, "error": "空文本"}
    if EMBED_BACKEND == "ollama":
        return _embed_via_ollama(query, timeout)
    errors: List[str] = []
    via_cli = _embed_via_cliapi(query, timeout, errors)
    if via_cli:
        return via_cli
    cfg = load_providers()
    google = cfg["google_ai_studio"]
    for model in _embed_models():
        for key in google["api_keys"][:2]:
            result = _http_json(
                GOOGLE_BASE + model + ":embedContent",
                {"content": {"parts": [{"text": query[:8000]}]}},
                {"Content-Type": "application/json", "x-goog-api-key": key},
                timeout,
            )
            if result.get("ok"):
                values = ((result.get("data") or {}).get("embedding") or {}).get("values")
                if isinstance(values, list) and values:
                    print(f"📡 Embedding google/{model} dim={len(values)}")
                    return {
                        "success": True,
                        "embedding": values,
                        "provider": "google_ai_studio",
                        "model": model,
                        "dim": len(values),
                    }
                errors.append(f"google/{model}: 空向量")
                continue
            errors.append(f"google/{model}: {result.get('error')}")
            if int(result.get("status") or 0) in (401, 403, 429):
                continue
    summary = "；".join(errors[-6:]) or "Google embedding 不可用"
    print(f"❌ Embedding 失败: {summary}")
    return {"success": False, "embedding": None, "error": summary}


def writing_chain_health(timeout: int = 3) -> Dict[str, Any]:
    """写稿链轻量健康探测：只做 TCP 可达性，不实际生成内容。

    2026-12-11 h-a27bcd79：写稿全通道挂时，今日经营要能看到明确告警，
    不能只在 run 记录里留一句指向审证环节的模糊报错。
    返回每个 chain 站点的可达性与整体状态。
    """
    import socket
    from urllib.parse import urlparse

    cfg = load_providers()
    chain = cfg.get("chain") or []
    url_map = {
        "cliapi": cfg["cliapi"]["base_url"],
        "local_pool": cfg.get("local_pool", {}).get("base_url", ""),
        "ollama_cloud": cfg["ollama_cloud"]["endpoint"],
        "google_ai_studio": cfg["google_ai_studio"]["endpoint"],
    }
    stations = []
    for name in chain:
        url = url_map.get(name, "")
        parsed = urlparse(url)
        host, port = parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80)
        reachable = False
        if host:
            try:
                with socket.create_connection((host, port), timeout=timeout):
                    reachable = True
            except OSError:
                reachable = False
        stations.append({"provider": name, "reachable": reachable, "endpoint": f"{parsed.scheme}://{host}:{port}" if host else ""})
    any_ok = any(s["reachable"] for s in stations)
    return {
        "success": True,
        "chain": chain,
        "stations": stations,
        "any_reachable": any_ok,
        "all_down": bool(stations) and not any_ok,
    }
