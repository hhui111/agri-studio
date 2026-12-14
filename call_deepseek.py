#!/usr/bin/env python3
import sys
import json
import time
import urllib.request
import urllib.error
import ssl
import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment
ENV_PATH = Path.home() / ".hermes" / ".env"
if ENV_PATH.exists():
    load_dotenv(ENV_PATH)

# Import call_doubao for fallback
sys.path.insert(0, "/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts")
try:
    from call_doubao import call_doubao
except ImportError:
    call_doubao = None


def _current_key() -> str:
    """v10.29.2：每次调用时才取，ARK_API_KEY 缺失/失效自动 fallback 到 AI_MEDIA_ARK_API_KEY。
    （探针实测 ARK_API_KEY 已 401，AI_MEDIA_ARK_API_KEY 仍有效。）
    """
    return os.getenv("ARK_API_KEY") or os.getenv("AI_MEDIA_ARK_API_KEY") or ""


def _fallback_key() -> str:
    """当主 key 401 时切换到备用 key（次序倒过来）。"""
    return os.getenv("AI_MEDIA_ARK_API_KEY") or os.getenv("ARK_API_KEY") or ""


# 兼容旧代码
DEEPSEEK_API_KEY = _current_key()


def call_deepseek(prompt):
    """兼容旧入口名：DeepSeek 已下线，改走 CLI API → Ollama → Google AI Studio。"""
    try:
        import llm_router
        wrapped = (
            "你是一个懂农业资源、土地流转、性格干练温和的农业信息咨询专家助手。\n\n"
            + str(prompt or "")
        )
        result = llm_router.complete(wrapped, max_tokens=1024, temperature=0.6)
        text = str((result or {}).get("text") or "").strip()
        if text:
            return text
        return f"模型调用失败: {(result or {}).get('error') or '三级链均不可用'}"
    except Exception as e:
        return f"模型调用失败: {e}"


if __name__ == "__main__":
    if len(sys.argv) > 1:
        print(call_deepseek(sys.argv[1]))
