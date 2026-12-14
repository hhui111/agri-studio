# -*- coding: utf-8 -*-
"""通用联网搜索客户端：Tavily（多 key 轮换）优先，Serper（Google）兜底。

2026-11-04 替换豆包 feedcoop 搜索（key 失效）。
  - key 从进程环境、~/.hermes/web_search.env 或 ~/.hermes/.env 读取，绝不写入仓库：
      TAVILY_API_KEYS=key1,key2,...   （也兼容单个 TAVILY_API_KEY）
      SERPER_API_KEY=...
  - 某个 Tavily key 401/403/429/432/433（无效/限流/额度用尽）时自动换下一个，
    全部失败再走 Serper。
  - 返回结构与旧 doubao_search.search 一致：
    [{origin, title, url, snippet, date, auth_level, site}, ...]
  - 失败返回 []，绝不抛异常拖垮溯源链路。
"""
import json
import os
import ssl
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

_TIMEOUT = int(os.environ.get("WEB_SEARCH_TIMEOUT", "30"))
_ENV_FILES = (
    Path.home() / ".hermes" / "web_search.env",  # 搜索 key 专用文件（.env 不便远程改时用）
    Path.home() / ".hermes" / ".env",
)
_file_env_cache: Optional[Dict[str, str]] = None
_rr_lock = threading.Lock()
_rr_index = 0
# 本进程内被判定为不可用的 Tavily key（无效或额度耗尽），避免每次都先撞一遍
_dead_tavily: set = set()

# 旧豆包 TimeRange → Tavily / Serper
_TR_TAVILY = {"oneday": "day", "day": "day", "d": "day",
              "oneweek": "week", "week": "week", "w": "week",
              "onemonth": "month", "month": "month", "m": "month",
              "oneyear": "year", "year": "year", "y": "year"}
_TR_SERPER = {"day": "qdr:d", "week": "qdr:w", "month": "qdr:m", "year": "qdr:y"}


def _load_env_files() -> Dict[str, str]:
    global _file_env_cache
    if _file_env_cache is not None:
        return _file_env_cache
    out: Dict[str, str] = {}
    for path in _ENV_FILES:
        if not path.exists():
            continue
        try:
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                if line.startswith("export "):
                    line = line[7:].strip()
                k, v = line.split("=", 1)
                k, v = k.strip(), v.strip().strip('"').strip("'")
                if k and v and k not in out:
                    out[k] = v
        except Exception as e:
            print(f"[web_search] 读取 {path} 失败: {e}", flush=True)
    _file_env_cache = out
    return out


def _env(name: str) -> str:
    return (os.environ.get(name) or _load_env_files().get(name) or "").strip()


def _tavily_keys() -> List[str]:
    raw = _env("TAVILY_API_KEYS") or _env("TAVILY_API_KEY")
    keys = [k.strip() for k in raw.replace(";", ",").split(",") if k.strip()]
    return [k for k in keys if k not in _dead_tavily]


def _post_json(url: str, payload: dict, headers: dict) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
    )
    with urllib.request.urlopen(req, context=ssl.create_default_context(), timeout=_TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


def _site(url: str) -> str:
    try:
        return urlparse(url).netloc
    except Exception:
        return ""


def _search_tavily(query: str, count: int, time_range: str, topic: str) -> Optional[List[Dict[str, Any]]]:
    """返回 None 表示 Tavily 整体不可用（应走兜底）；[] 表示正常但 0 命中。"""
    global _rr_index
    keys = _tavily_keys()
    if not keys:
        return None
    with _rr_lock:
        start = _rr_index % len(keys)
        _rr_index += 1
    order = keys[start:] + keys[:start]
    payload: Dict[str, Any] = {
        "query": query,
        "max_results": max(1, min(count, 20)),
        "search_depth": "basic",
        "topic": topic,
    }
    tr = _TR_TAVILY.get((time_range or "").lower())
    if tr:
        payload["time_range"] = tr
    for key in order:
        try:
            data = _post_json("https://api.tavily.com/search", payload,
                              {"Authorization": f"Bearer {key}"})
        except urllib.error.HTTPError as e:
            body = b""
            try:
                body = e.read()[:200]
            except Exception:
                pass
            print(f"[web_search] Tavily HTTP {e.code} key_tail=...{key[-4:]}: {body!r}", flush=True)
            if e.code in (401, 403, 432, 433):  # 无效 key / 额度用尽：本进程内拉黑
                _dead_tavily.add(key)
            continue  # 429/5xx 等：换下一个 key
        except Exception as e:
            print(f"[web_search] Tavily 调用失败 key_tail=...{key[-4:]}: {e}", flush=True)
            continue
        out = []
        for w in data.get("results") or []:
            if not isinstance(w, dict):
                continue
            u = w.get("url") or ""
            out.append({
                "origin": "tavily",
                "title": w.get("title") or "",
                "url": u,
                "snippet": (w.get("content") or "")[:280],
                "date": w.get("published_date") or "",
                "auth_level": None,
                "site": _site(u),
            })
        return out
    return None


def _search_serper(query: str, count: int, time_range: str, search_type: str) -> List[Dict[str, Any]]:
    key = _env("SERPER_API_KEY")
    if not key:
        print("[web_search] 未配置 SERPER_API_KEY，无法兜底", flush=True)
        return []
    endpoint = "news" if search_type == "news" else "search"
    payload: Dict[str, Any] = {"q": query, "num": max(1, min(count, 20)),
                               "gl": "cn", "hl": "zh-cn"}
    tbs = _TR_SERPER.get(_TR_TAVILY.get((time_range or "").lower(), ""))
    if tbs:
        payload["tbs"] = tbs
    try:
        data = _post_json(f"https://google.serper.dev/{endpoint}", payload, {"X-API-KEY": key})
    except urllib.error.HTTPError as e:
        print(f"[web_search] Serper HTTP {e.code}: {e.read()[:200]!r}", flush=True)
        return []
    except Exception as e:
        print(f"[web_search] Serper 调用失败: {e}", flush=True)
        return []
    items = data.get("news") if endpoint == "news" else data.get("organic")
    out = []
    for w in items or []:
        u = w.get("link") or ""
        out.append({
            "origin": "serper",
            "title": w.get("title") or "",
            "url": u,
            "snippet": (w.get("snippet") or "")[:280],
            "date": w.get("date") or "",
            "auth_level": None,
            "site": w.get("source") or _site(u),
        })
    return out


def search(query: str, count: int = 5, search_type: str = "web",
           time_range: str = "", auth_level: int = 0) -> List[Dict[str, Any]]:
    """联网搜索。参数与旧 doubao_search.search 保持兼容（auth_level 已无意义，忽略）。"""
    query = (query or "").strip()[:400]
    if not query:
        return []
    topic = "news" if search_type == "news" else "general"
    res = _search_tavily(query, count, time_range, topic)
    if res:
        return res
    if res is None:
        print("[web_search] Tavily 全部 key 不可用，改走 Serper", flush=True)
    else:
        # Tavily 正常但 0 命中，用 Google 再试一次
        pass
    return _search_serper(query, count, time_range, search_type)


if __name__ == "__main__":
    import sys
    q = sys.argv[1] if len(sys.argv) > 1 else "农村土地流转合同注意事项"
    res = search(q, count=3)
    print(f"命中 {len(res)} 条")
    for r in res:
        print(f"  • [{r['origin']}] {r['title'][:50]} | {r['url'][:60]} | {r['site']}")
