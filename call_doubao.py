#!/usr/bin/env python3
import sys
import json
import urllib.request
import ssl
import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment
ENV_PATH = Path.home() / ".hermes" / ".env"
if ENV_PATH.exists():
    load_dotenv(ENV_PATH)

def call_doubao(prompt):
    """兼容旧入口名：实际走 CLI API → Ollama Cloud → Google AI Studio。"""
    try:
        import llm_router
        result = llm_router.complete(str(prompt or ""))
        text = str((result or {}).get("text") or "").strip()
        if text:
            return text
        return f"模型调用失败: {(result or {}).get('error') or '三级链均不可用'}"
    except Exception as e:
        return f"模型调用失败: {e}"

if __name__ == "__main__":
    if len(sys.argv) > 1:
        print(call_doubao(sys.argv[1]))
