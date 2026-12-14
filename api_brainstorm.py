# -*- coding: utf-8 -*-
"""
风暴 AI —— 独立头脑风暴沙盒 + 多AI圆桌
========================================
不接入任何主业务（不读线索/素材/账号/经营数据，不写任何业务文件）。

两种能力：
1. brainstorm_chat   —— 单AI（付费豆包 call_llm），稳定版头脑风暴
2. brainstorm_roundtable —— 多AI圆桌：并行调用已登录的网页版免费AI（豆包/Kimi/...），
                            各自作答后，用付费豆包做「主持人」汇总成一份方案。

圆桌走 brainstorm_ai_engine.py（持久化登录态 + Playwright 白嫖网页AI）。
辉哥定位：纯头脑风暴，我有想法/疑问就发，多个AI一起讨论出方案。
"""
import json
import hashlib
import os
import shlex
import subprocess
import tempfile
import time
import urllib.request
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

try:
    import api_agri
except Exception:  # pragma: no cover
    api_agri = None

try:
    import api_research_engine
except Exception:  # pragma: no cover
    api_research_engine = None

try:
    import api_rag_bridge
except Exception:  # pragma: no cover
    api_rag_bridge = None

_HERE = Path(__file__).resolve().parent
ENGINE = _HERE / "brainstorm_ai_engine.py"
DAEMON = _HERE / "brainstorm_ai_daemon.py"
PYTHON = "/opt/miniconda3/bin/python"
PROFILE_ROOT = Path.home() / ".agri_studio" / "brainstorm_ai_profiles"
DAEMON_PORT = int(os.getenv("BRAINSTORM_DAEMON_PORT", "8898"))
DAEMON_BASE = f"http://127.0.0.1:{DAEMON_PORT}"
RUN_LOG = _HERE / "audit" / "brainstorm_runs.jsonl"
DELETED_RUN_LOG = _HERE / "audit" / "brainstorm_runs_deleted.jsonl"


BRAINSTORM_SYSTEM = (
    "你是「风暴AI」，芋灵辉数字化军团的头脑风暴助手。你的唯一职责是陪辉哥做发散思考："
    "点子碰撞、方案对比、可行性快评、灵感扩写。"
    "要求：观点果断、有主张（推荐/不推荐都说清理由），结构清晰，条目化输出，不绕弯不废话。"
    "这是头脑风暴沙盒，不接入任何实际业务系统，你产出的是思路而非执行结果。"
)


# ============ 0. CLIProxyAPI (原 OmniRoute) 多引擎网关 ============
def _cliproxyapi_key():
    key = os.getenv("CLIPROXYAPI_KEY", os.getenv("CLIPROXYAPI_API_KEY", os.getenv("OMNIROUTE_API_KEY", ""))).strip()
    if not key:
        key_file = Path.home() / ".cli-proxy-api" / "client-api-key.txt"
        if key_file.is_file():
            try:
                key = key_file.read_text(encoding="utf-8").strip()
            except Exception:
                pass
    return key


def _omniroute_chat(prompt: str, max_tokens: int = 2000):
    """走 CLIProxyAPI 自动路由；失败只返回结构化错误，由调用方决定兜底。"""
    base = os.getenv(
        "CLIPROXYAPI_BASE_URL",
        os.getenv("OMNIROUTE_BASE_URL", "http://127.0.0.1:8317/v1")
    ).rstrip("/")
    raw_models = os.getenv(
        "BRAINSTORM_OMNIROUTE_MODELS",
        os.getenv(
            "BRAINSTORM_OMNIROUTE_MODEL",
            "gemini-3.8-flash-tiered",
        ),
    )
    requested_models = [item.strip() for item in raw_models.split(",") if item.strip()]
    if not requested_models:
        requested_models = ["gemini-3.8-flash-tiered"]
    api_key = _cliproxyapi_key()
    headers = {
        "Content-Type": "application/json",
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    t0 = time.time()
    errors = []
    for requested_model in requested_models:
        payload = json.dumps({
            "model": requested_model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "max_tokens": max_tokens,
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{base}/chat/completions", data=payload, headers=headers
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as response:
                data = json.loads(response.read().decode("utf-8"))
            answer = str(
                ((data.get("choices") or [{}])[0].get("message") or {}).get(
                    "content", ""
                )
            ).strip()
            if not answer:
                errors.append(f"{requested_model}: 返回空")
                continue
            model = str(data.get("model") or requested_model)
            return {
                "success": True,
                "answer": answer,
                "error": "",
                "requested_model": requested_model,
                "attempted_models": requested_models[:len(errors) + 1],
                "model": model,
                "via": "cliproxyapi",
                "cache": "",
                "elapsed": round(time.time() - t0, 1),
            }
        except Exception as exc:
            errors.append(f"{requested_model}: {type(exc).__name__}: {exc}")
    return {
        "success": False,
        "answer": "",
        "error": "CLIProxyAPI: " + "；".join(errors),
        "requested_model": requested_models[0],
        "attempted_models": requested_models,
        "model": "",
        "via": "cliproxyapi",
        "elapsed": round(time.time() - t0, 1),
    }


def _omniroute_status():
    base = os.getenv(
        "CLIPROXYAPI_BASE_URL",
        os.getenv("OMNIROUTE_BASE_URL", "http://127.0.0.1:8317/v1")
    ).rstrip("/")
    api_key = _cliproxyapi_key()
    headers = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        req = urllib.request.Request(f"{base}/models", headers=headers)
        with urllib.request.urlopen(req, timeout=2) as response:
            data = json.loads(response.read().decode("utf-8"))
        return {
            "available": bool(data.get("data")),
            "model": os.getenv(
                "BRAINSTORM_OMNIROUTE_MODELS",
                os.getenv("BRAINSTORM_OMNIROUTE_MODEL", "gemini-3.8-flash-tiered"),
            ),
            "base_url": base,
        }
    except Exception as exc:
        return {
            "available": False,
            "model": os.getenv(
                "BRAINSTORM_OMNIROUTE_MODELS",
                os.getenv("BRAINSTORM_OMNIROUTE_MODEL", "gemini-3.8-flash-tiered"),
            ),
            "base_url": base,
            "error": f"{type(exc).__name__}: {exc}",
        }


# ============ 1. 单AI（CLI API → Ollama Cloud → Google AI Studio）============
def brainstorm_chat(body):
    prompt = (body or {}).get("prompt", "").strip()
    if not prompt:
        return {"success": False, "error": "请输入你想头脑风暴的问题或点子。"}
    if len(prompt) > 4000:
        prompt = prompt[:4000]
    history = (body or {}).get("history") or []
    ctx_lines = []
    for turn in history[-6:]:
        role = turn.get("role", "")
        content = str(turn.get("content", "")).strip()
        if not content:
            continue
        who = "辉哥" if role == "user" else "风暴AI"
        ctx_lines.append(f"{who}：{content[:800]}")
    ctx_block = ("\n\n【最近对话】\n" + "\n".join(ctx_lines)) if ctx_lines else ""
    full_prompt = f"{BRAINSTORM_SYSTEM}{ctx_block}\n\n【辉哥本轮提问】\n{prompt}\n\n请给出你的头脑风暴回应："

    t0 = time.time()
    try:
        import llm_router
        routed = llm_router.complete(full_prompt, max_tokens=2000)
    except Exception as exc:
        routed = {"success": False, "text": "", "error": f"{type(exc).__name__}: {exc}"}
    answer = str((routed or {}).get("text") or "").strip()
    if answer:
        return {
            "success": True,
            "answer": answer,
            "elapsed": round(time.time() - t0, 1),
            "via": (routed or {}).get("provider") or "llm_chain",
            "model": (routed or {}).get("model") or "",
        }
    return {
        "success": False,
        "error": (routed or {}).get("error") or "三级模型链均无输出",
        "elapsed": round(time.time() - t0, 1),
    }


# ============ 2. 多AI圆桌 ============
def _engine_status():
    """读取引擎里配置的 AI 列表 + 登录态。"""
    try:
        r = subprocess.run(
            [PYTHON, str(ENGINE), "status"],
            capture_output=True, text=True, timeout=30,
        )
        data = json.loads(r.stdout or "{}")
        return data.get("adapters", [])
    except Exception:
        return []


def brainstorm_ai_status(body):
    """前端拉取可用 AI 列表：哪些已登录可用（圆桌成员）。"""
    adapters = _engine_status()
    # 免登录成员始终可用；其余需 profile_ready（千问/通义已下线）
    members = []
    for a in adapters:
        available = (not a.get("needs_login")) or a.get("profile_ready")
        members.append({
            "ai": a["ai"], "name": a["name"],
            "needs_login": a.get("needs_login"),
            "available": bool(available),
            "recommended": a["ai"] in getattr(
                __import__("brainstorm_ai_engine"), "STABLE_ROUNDTABLE_AIS", ()
            ),
        })
    return {
        "success": True,
        "members": members,
        "router": _omniroute_status(),
    }


def _daemon_health(timeout=2):
    try:
        req = urllib.request.Request(f"{DAEMON_BASE}/health")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def _port_in_use(host="127.0.0.1", port=None, timeout=1.0):
    """探测端口是否已被监听（用于区分：健康daemon占用 vs 僵尸进程占用）。"""
    import socket
    port = port or DAEMON_PORT
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        return s.connect_ex((host, port)) == 0
    finally:
        s.close()


def _ensure_daemon():
    """确保常驻池 daemon 活着；不活则拉起并等它就绪。返回 True/False。

    加固：用文件锁串行化启动，避免多个并发请求同时 spawn 出一堆进程互相抢
    8898 端口、往日志狂刷 OSError(Errno 48) traceback。
    """
    if _daemon_health() is not None:
        return True

    import fcntl
    lock_path = Path.home() / ".agri_studio" / "brainstorm_daemon.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lf_lock = open(lock_path, "w")
    try:
        # 抢启动锁；抢不到说明别的请求正在拉起，等它就绪即可
        try:
            fcntl.flock(lf_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            got_lock = True
        except BlockingIOError:
            got_lock = False

        if not got_lock:
            # 别人在拉起，等待就绪
            for _ in range(20):
                time.sleep(0.5)
                if _daemon_health() is not None:
                    return True
            return False

        # 拿到锁后二次确认（可能刚被别人拉起来了）
        if _daemon_health() is not None:
            return True

        # 端口被占但 /health 不通 = 僵尸进程占着端口，daemon 永远起不来
        if _port_in_use():
            log_path = Path.home() / ".agri_studio" / "brainstorm_daemon.log"
            try:
                with open(log_path, "a") as lf:
                    lf.write(f"⚠️ 端口 {DAEMON_PORT} 被占用但 /health 无响应，"
                             f"疑似僵尸进程占用；请手动清理：lsof -ti :{DAEMON_PORT} | xargs kill -9\n")
            except Exception:
                pass
            return False

        # 拉起 daemon（后台常驻，脱离本请求）
        try:
            log_path = Path.home() / ".agri_studio" / "brainstorm_daemon.log"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            lf = open(log_path, "a")
            subprocess.Popen(
                [PYTHON, str(DAEMON), "--port", str(DAEMON_PORT)],
                cwd=str(_HERE), stdout=lf, stderr=lf,
                start_new_session=True,
            )
        except Exception:
            return False
        # 等就绪（最多8秒）
        for _ in range(16):
            time.sleep(0.5)
            if _daemon_health() is not None:
                return True
        return False
    finally:
        try:
            fcntl.flock(lf_lock, fcntl.LOCK_UN)
        except Exception:
            pass
        lf_lock.close()


def _daemon_ask(ai: str, prompt: str, wait_sec: int):
    """走常驻池 daemon 问单个AI。失败返回 None（由调用方兜底）。"""
    try:
        payload = json.dumps({"ai": ai, "prompt": prompt, "wait": wait_sec}).encode("utf-8")
        req = urllib.request.Request(f"{DAEMON_BASE}/ask", data=payload,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=wait_sec + 70) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def _daemon_release(ai: str):
    try:
        payload = json.dumps({"ai": ai}).encode("utf-8")
        req = urllib.request.Request(f"{DAEMON_BASE}/release", data=payload,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def _subprocess_ask(ai: str, prompt: str, wait_sec: int):
    """兜底：常驻池不可用时，回退到一次性 subprocess 起浏览器。"""
    out_file = Path(tempfile.gettempdir()) / f"brainstorm_{ai}_{int(time.time()*1000)}.json"
    try:
        subprocess.run(
            [PYTHON, str(ENGINE), "ask", "--ai", ai, "--prompt", prompt,
             "--out", str(out_file), "--headless", "--wait", str(wait_sec)],
            capture_output=True, text=True, timeout=wait_sec + 40,
        )
        if out_file.exists():
            data = json.loads(out_file.read_text(encoding="utf-8"))
            out_file.unlink(missing_ok=True)
            return data
        return {"ai": ai, "success": False, "answer": "", "error": "引擎无输出文件"}
    except subprocess.TimeoutExpired:
        return {"ai": ai, "success": False, "answer": "", "error": "超时"}
    except Exception as e:
        return {"ai": ai, "success": False, "answer": "", "error": f"{type(e).__name__}: {e}"}


def _direct_api_ask(ai: str, prompt: str):
    """已有正式密钥的厂商优先走 API，规避网页验证码和频繁改版。"""
    t0 = time.time()
    if ai == "doubao" and api_agri and hasattr(api_agri, "call_llm"):
        try:
            answer = api_agri.call_llm(prompt, clean=True, max_tokens=2000, cache=False) or ""
            return {
                "ai": ai, "name": "豆包（Ark API）",
                "success": bool(answer.strip()), "answer": answer.strip(),
                "error": "" if answer.strip() else "Ark API 返回空",
                "elapsed": round(time.time() - t0, 1), "via": "ark_api",
            }
        except Exception as exc:
            return {"ai": ai, "name": "豆包（Ark API）", "success": False,
                    "answer": "", "error": f"Ark API: {exc}", "via": "ark_api"}

    if ai == "gemini":
        keys = [item.strip() for item in os.getenv("GEMINI_KEYS", "").split(",") if item.strip()]
        if not keys:
            return None
        payload = json.dumps({
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": 2000},
        }).encode("utf-8")
        last_error = ""
        for key in keys:
            try:
                url = (
                    "https://generativelanguage.googleapis.com/v1beta/models/"
                    "gemini-2.5-flash:generateContent?key=" + urllib.parse.quote(key)
                )
                req = urllib.request.Request(
                    url, data=payload, headers={"Content-Type": "application/json"}
                )
                with urllib.request.urlopen(req, timeout=45) as response:
                    data = json.loads(response.read().decode("utf-8"))
                answer = "".join(
                    part.get("text", "")
                    for candidate in data.get("candidates", [])
                    for part in candidate.get("content", {}).get("parts", [])
                ).strip()
                return {
                    "ai": ai, "name": "Gemini（官方 API）",
                    "success": bool(answer), "answer": answer,
                    "error": "" if answer else "Gemini API 返回空",
                    "elapsed": round(time.time() - t0, 1), "via": "gemini_api",
                }
            except Exception as exc:
                last_error = str(exc)
        return {"ai": ai, "name": "Gemini（官方 API）", "success": False,
                "answer": "", "error": f"Gemini API: {last_error}", "via": "gemini_api"}

    if ai in {"gptoss120", "gptoss20"}:
        model = {
            "gptoss120": "gpt-oss:120b-cloud",
            "gptoss20": "gpt-oss:20b-cloud",
        }[ai]
        name = {
            "gptoss120": "GPT-OSS 120B（Ollama Cloud）",
            "gptoss20": "GPT-OSS 20B（Ollama Cloud）",
        }[ai]
        try:
            payload = json.dumps({
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "stream": False,
            }).encode("utf-8")
            req = urllib.request.Request(
                "http://127.0.0.1:11434/api/chat",
                data=payload,
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=90) as response:
                data = json.loads(response.read().decode("utf-8"))
            answer = str(data.get("message", {}).get("content", "")).strip()
            return {
                "ai": ai, "name": name, "success": bool(answer), "answer": answer,
                "error": "" if answer else data.get("error", "Ollama 返回空"),
                "elapsed": round(time.time() - t0, 1), "via": "ollama_cloud",
            }
        except Exception as exc:
            return {
                "ai": ai, "name": name, "success": False, "answer": "",
                "error": f"Ollama: {exc}", "via": "ollama_cloud",
            }
    return None


def _ask_one(ai: str, prompt: str, wait_sec: int = 60):
    """问单个网页AI：优先走常驻池 daemon（快），失败回退 subprocess（稳）。"""
    # 辉哥决策：圆桌成员“豆包”必须走豆包网页版；Ark API 只供主持人汇总。
    direct = None if ai == "doubao" else _direct_api_ask(ai, prompt)
    if direct and direct.get("success"):
        try:
            import brainstorm_ai_engine as _engine
            direct.setdefault("answer_url", _engine.AI_ADAPTERS.get(ai, {}).get("url", ""))
        except Exception:
            pass
        direct.setdefault("sources", [])
        direct.setdefault("source_status", "模型接口回答，需结合下方核实来源")
        return direct
    try:
        import brainstorm_ai_engine as _engine
        if _engine.AI_ADAPTERS.get(ai, {}).get("direct_only"):
            return direct or {
                "ai": ai, "success": False, "answer": "", "error": "直连模型不可用"
            }
    except Exception:
        pass
    if _ensure_daemon():
        res = _daemon_ask(ai, prompt, wait_sec)
        if res is not None:
            res.setdefault("via", "daemon")
            try:
                import brainstorm_ai_engine as _engine
                if res.get("success") and not _engine.is_substantive_answer(
                    res.get("answer", ""), prompt
                ):
                    res.update(success=False, error="回答不完整或仅为开场/思考状态")
            except Exception:
                pass
            if not res.get("success"):
                # 网页会话可能被弹层、坏页面或历史状态污染：释放后重建并重试一次。
                _daemon_release(ai)
                retry = _daemon_ask(ai, prompt, wait_sec)
                if retry is not None:
                    retry.setdefault("via", "daemon_retry")
                    retry["retried"] = True
                    try:
                        import brainstorm_ai_engine as _engine
                        if retry.get("success") and not _engine.is_substantive_answer(
                            retry.get("answer", ""), prompt
                        ):
                            retry.update(
                                success=False,
                                error="回答不完整或仅为开场/思考状态",
                            )
                    except Exception:
                        pass
                    res = retry
            if res.get("success"):
                try:
                    import brainstorm_ai_engine as _engine
                    if not _engine.is_meaningful_answer(res.get("answer", ""), prompt):
                        res.update(success=False, error="仅抓到网页无效文字")
                except Exception:
                    pass
            return res
    res = _subprocess_ask(ai, prompt, wait_sec)
    res.setdefault("via", "subprocess")
    if direct and not res.get("success"):
        res["error"] = f"{direct.get('error', 'API失败')}；网页兜底：{res.get('error', '')}"
    if res.get("success") and not ENGINE.exists():
        res.update(success=False, error="头脑风暴引擎不存在")
    elif res.get("success"):
        try:
            import brainstorm_ai_engine as _engine
            if not _engine.is_substantive_answer(res.get("answer", ""), prompt):
                res.update(success=False, error="回答不完整或仅为开场/思考状态")
        except Exception:
            pass
    return res


def _collect_verification_sources(prompt):
    """联网权威源 + 本地农业精品库双源检索，返回可点击核实依据。"""
    sources = []
    seen = set()

    if api_research_engine and hasattr(api_research_engine, "web_search"):
        try:
            for item in api_research_engine.web_search(prompt)[:5]:
                url = str(item.get("url") or "").strip()
                if not url.startswith(("http://", "https://")) or url in seen:
                    continue
                seen.add(url)
                sources.append({
                    "kind": "web",
                    "title": str(item.get("title") or "联网核实来源")[:160],
                    "url": url,
                    "excerpt": str(item.get("content") or "")[:300],
                })
        except Exception:
            pass

    if api_rag_bridge and hasattr(api_rag_bridge, "rag_search"):
        try:
            for hit in api_rag_bridge.rag_search(prompt, limit=5, min_score=0.35):
                meta = hit.get("metadata") or {}
                url = str(
                    meta.get("url") or meta.get("source_url") or meta.get("source_link") or ""
                ).strip()
                if not url.startswith(("http://", "https://")) or url in seen:
                    continue
                seen.add(url)
                author = meta.get("author") or "农业精品语料"
                date = meta.get("date") or meta.get("published_at") or "日期未标注"
                quality = meta.get("quality_avg") or meta.get("quality_score") or "未标注"
                sources.append({
                    "kind": "agri_rag",
                    "title": f"{author}｜{date}｜质量 {quality}",
                    "url": url,
                    "excerpt": str(hit.get("text") or "")[:300],
                    "score": hit.get("score"),
                })
        except Exception:
            pass
    return sources[:10]


def _write_roundtable_log(
    prompt, ais, responses, elapsed, summary="", verification_sources=None,
    summary_engine=None,
):
    """逐轮保存问题、回答与来源，既可审计，也可在页面恢复历史。"""
    try:
        RUN_LOG.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "prompt": prompt[:500],
            "ais": ais,
            "elapsed": elapsed,
            "results": [
                {
                    "ai": r.get("ai"),
                    "name": r.get("name"),
                    "success": bool(r.get("success")),
                    "elapsed": r.get("elapsed"),
                    "via": r.get("via"),
                    "retried": bool(r.get("retried")),
                    "answer_chars": len((r.get("answer") or "").strip()),
                    "answer": (r.get("answer") or "").strip(),
                    "answer_url": r.get("answer_url", ""),
                    "sources": r.get("sources") or [],
                    "error": r.get("error", ""),
                }
                for r in responses
            ],
            "summary": (summary or "").strip(),
            "summary_engine": summary_engine or {},
            "verification_sources": verification_sources or [],
        }
        with RUN_LOG.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:
        pass


def brainstorm_history(body):
    """返回最近的圆桌历史；兼容早期只记录指标、未记录回答的审计行。"""
    try:
        limit = max(1, min(int((body or {}).get("limit", 30)), 100))
    except (TypeError, ValueError):
        limit = 30
    if not RUN_LOG.exists():
        return {"success": True, "history": []}
    rows = []
    try:
        lines = RUN_LOG.read_text(encoding="utf-8").splitlines()
        for line in reversed(lines):
            try:
                row = json.loads(line)
            except (TypeError, ValueError):
                continue
            results = row.get("results") or []
            history_id = hashlib.sha256(
                f"{row.get('ts', '')}\n{row.get('prompt', '')}".encode("utf-8")
            ).hexdigest()[:20]
            rows.append({
                "id": history_id,
                "ts": row.get("ts", ""),
                "prompt": row.get("prompt", ""),
                "ais": row.get("ais") or [],
                "elapsed": row.get("elapsed"),
                "member_count": len(row.get("ais") or results),
                "ok_count": sum(1 for item in results if item.get("success")),
                "responses": results,
                "summary": row.get("summary", ""),
                "summary_engine": row.get("summary_engine") or {},
                "verification_sources": row.get("verification_sources") or [],
                "has_full_result": any(item.get("answer") for item in results),
            })
            if len(rows) >= limit:
                break
    except OSError as exc:
        return {"success": False, "error": f"读取历史失败：{exc}", "history": []}
    return {"success": True, "history": rows}


def brainstorm_history_delete(body):
    """删除单条或全部历史；原始记录先归档，避免误删后无法恢复。"""
    history_id = str((body or {}).get("id") or "").strip()
    delete_all = bool((body or {}).get("all"))
    if not delete_all and not history_id:
        return {"success": False, "error": "缺少历史记录 ID"}
    if not RUN_LOG.exists():
        return {"success": True, "deleted_count": 0}

    kept, deleted = [], []
    try:
        for line in RUN_LOG.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
                row_id = hashlib.sha256(
                    f"{row.get('ts', '')}\n{row.get('prompt', '')}".encode("utf-8")
                ).hexdigest()[:20]
            except (TypeError, ValueError):
                kept.append(line)
                continue
            if delete_all or row_id == history_id:
                deleted.append(line)
            else:
                kept.append(line)
        if deleted:
            DELETED_RUN_LOG.parent.mkdir(parents=True, exist_ok=True)
            with DELETED_RUN_LOG.open("a", encoding="utf-8") as archive:
                for line in deleted:
                    archive.write(json.dumps({
                        "deleted_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                        "record": json.loads(line),
                    }, ensure_ascii=False) + "\n")
            temp_log = RUN_LOG.with_suffix(".jsonl.tmp")
            temp_log.write_text(
                ("\n".join(kept) + "\n") if kept else "", encoding="utf-8"
            )
            temp_log.replace(RUN_LOG)
    except OSError as exc:
        return {"success": False, "error": f"删除历史失败：{exc}"}
    return {
        "success": True,
        "deleted_count": len(deleted),
        "recoverable": bool(deleted),
    }


def brainstorm_roundtable(body):
    """多AI圆桌：并行问选定的网页AI，再用豆包主持人汇总。
    body: {prompt, ais?: [ai...], summarize?: bool}
    """
    prompt = (body or {}).get("prompt", "").strip()
    if not prompt:
        return {"success": False, "error": "请输入你想让 AI 圆桌讨论的问题。"}
    if len(prompt) > 3000:
        prompt = prompt[:3000]

    ais = (body or {}).get("ais") or []
    allowed_ais = set(getattr(__import__("brainstorm_ai_engine"), "ROUND_TABLE_AIS", ()))
    ais = [ai for ai in ais if ai in allowed_ais]
    if not ais:
        # 默认使用整轮实测 10/10 的稳定成员，其他成员仍可由页面手动勾选。
        status = brainstorm_ai_status({})
        ais = [
            m["ai"] for m in status.get("members", [])
            if m.get("available") and m.get("recommended")
        ]
    if not ais:
        return {"success": False, "error": "没有可用的圆桌成员，请先登录至少一个网页AI。"}

    t0 = time.time()
    responses = []
    wait_sec = max(15, min(int((body or {}).get("wait_sec", 70)), 90))
    # MacBook Air 同时拉起 17 个 Chromium 会造成连接被系统关闭；限制并发后分批完成。
    with ThreadPoolExecutor(max_workers=1) as provenance_ex:
        provenance_future = provenance_ex.submit(_collect_verification_sources, prompt)
        with ThreadPoolExecutor(max_workers=min(4, len(ais))) as ex:
            futs = {ex.submit(_ask_one, ai, prompt, wait_sec): ai for ai in ais}
            for fut in as_completed(futs):
                responses.append(fut.result())
        try:
            verification_sources = provenance_future.result()
        except Exception:
            verification_sources = []

    # 排序保持稳定
    order = {ai: i for i, ai in enumerate(ais)}
    responses.sort(key=lambda r: order.get(r.get("ai"), 99))

    ok_responses = [r for r in responses if r.get("success") and r.get("answer", "").strip()]
    failed_count = len(responses) - len(ok_responses)
    elapsed = round(time.time() - t0, 1)
    summary = ""
    summary_engine = {}
    if (body or {}).get("summarize", True) and ok_responses:
        parts = []
        for r in ok_responses:
            parts.append(f"【{r.get('name', r.get('ai'))} 的观点】\n{r['answer'][:1500]}")
        joined = "\n\n".join(parts)
        evidence_block = "\n".join(
            f"[来源{i + 1}] {src['title']} {src['url']}"
            for i, src in enumerate(verification_sources)
        )
        sum_prompt = (
            "你是头脑风暴圆桌的主持人。以下是几个 AI 针对辉哥同一个问题给出的不同观点。"
            "请你综合它们的思路，去重、取长补短，输出一份果断、可落地的最终方案。"
            "要有明确主张（推荐做什么、不推荐做什么、理由是什么），条目化，不绕弯。\n\n"
            "事实性结论优先引用下方可核实来源，并使用[来源1]格式标注；"
            "没有来源支撑的内容必须明确写成“模型建议”，不得伪装为已核实事实。\n"
            "严禁给出绝对化商业承诺（如包回收、稳赚不赔、保增产等）；对未核实补贴或收益必须明确标明估算或建议，不得虚构政策数字。\n\n"
            f"【辉哥的问题】\n{prompt}\n\n【各AI观点】\n{joined}\n\n"
            f"【可核实来源】\n{evidence_block or '未检索到可点击外部来源'}\n\n"
            "【请输出综合方案】"
        )
        try:
            import llm_router
            routed_summary = llm_router.complete(sum_prompt, max_tokens=2000)
        except Exception as exc:
            routed_summary = {"success": False, "text": "", "error": f"{type(exc).__name__}: {exc}"}
        summary = str((routed_summary or {}).get("text") or "").strip()
        if summary:
            try:
                import fact_span
                summary = fact_span.sanitize_prohibited_promises(summary)
            except Exception:
                pass
            summary_engine = {
                "via": (routed_summary or {}).get("provider") or "llm_chain",
                "model": (routed_summary or {}).get("model") or "",
            }
        else:
            summary = f"（三级模型链汇总失败：{(routed_summary or {}).get('error', '')}）"
            summary_engine = {
                "via": "failed",
                "router_error": (routed_summary or {}).get("error", ""),
            }

    _write_roundtable_log(
        prompt, ais, responses, elapsed, summary, verification_sources,
        summary_engine,
    )
    return {
        "success": True,
        # 页面只需要有效观点；失败详情不再堆成一排无用卡片。
        "responses": ok_responses,
        "summary": summary.strip(),
        "summary_engine": summary_engine,
        "verification_sources": verification_sources,
        "basis_ais": [
            {"ai": r.get("ai"), "name": r.get("name")} for r in ok_responses
        ],
        "member_count": len(ais),
        "ok_count": len(ok_responses),
        "failed_count": failed_count,
        "failures": [
            {"ai": r.get("ai"), "name": r.get("name"), "error": r.get("error", "无有效回答")}
            for r in responses if r not in ok_responses
        ],
        "elapsed": elapsed,
    }


def brainstorm_moa(body):
    """标准 MoA（Mixture of Agents）两层架构：
    第一层：多个免费AI模型通过 OmniRoute 并行生成回答
    第二层：聚合者模型（豆包）综合所有提议输出最终高质量回答
    自动适配 OmniRoute 路由，免费额度耗尽自动降级
    
    body: {
        prompt: str,
        proposer_models?: str/list,  # 第一层提议者模型列表
        aggregator_model?: str,      # 第二层聚合者模型
        min_proposers?: int         # 最少需要几个有效提议（默认 3）
    }
    """
    prompt = (body or {}).get("prompt", "").strip()
    if not prompt:
        return {"success": False, "error": "请输入你想让 MoA 处理的问题。"}
    if len(prompt) > 4000:
        prompt = prompt[:4000]

    # ============ 配置：提议者模型（第一层） ============
    proposer_models = (body or {}).get("proposer_models") or []
    if isinstance(proposer_models, str):
        proposer_models = [item.strip() for item in proposer_models.split(",") if item.strip()]
    if not proposer_models:
        # 默认使用多个免费模型作为提议者
        raw_default = os.getenv("MOA_PROPOSER_MODELS", "cliapi")
        proposer_models = [item.strip() for item in raw_default.split(",") if item.strip()] or ["cliapi"]

    min_proposers = max(1, int((body or {}).get("min_proposers", 3)))

    # ============ 第一层：并行收集多个提议 ============
    t0 = time.time()
    proposals = []

    # 并行调用 CLIProxyAPI / 模型链，每个模型一个请求
    with ThreadPoolExecutor(max_workers=min(len(proposer_models), 5)) as ex:
        def _ask_proposer(model):
            import llm_router
            routed = llm_router.complete(
                f"{prompt}\n\n请给出你对这个问题的独立思考和见解，尽可能详细具体。",
                max_tokens=1500,
            )
            return model, {
                "success": bool((routed or {}).get("text")),
                "answer": (routed or {}).get("text") or "",
                "model": (routed or {}).get("model") or model,
                "via": (routed or {}).get("provider") or "cliproxyapi",
                "elapsed": 0,
                "error": (routed or {}).get("error") or "",
            }

        futs = {ex.submit(_ask_proposer, model): model for model in proposer_models}
        for fut in as_completed(futs):
            model, result = fut.result()
            if result.get("success") and result.get("answer", "").strip():
                proposals.append({
                    "model": model,
                    "actual_model": result.get("model", model),
                    "answer": result["answer"].strip(),
                    "elapsed": result.get("elapsed", 0),
                    "via": result.get("via", "cliproxyapi"),
                })

    # ============ 检查有效提议 ============
    # 如果 CLIProxyAPI 模型额度耗尽，自动降级使用网页AI补充
    if len(proposals) < min_proposers:
        # 尝试从已登录的网页AI补充
        status = brainstorm_ai_status({})
        web_ais = [
            m["ai"] for m in status.get("members", [])
            if m.get("available") and m.get("recommended")
        ]
        need = min_proposers - len(proposals)
        selected_web = web_ais[:need]
        if selected_web:
            wait_sec = 60
            with ThreadPoolExecutor(max_workers=min(2, len(selected_web))) as ex:
                futs = {ex.submit(_ask_one, ai, prompt + "\n\n请给出你对这个问题的独立思考和见解，尽可能详细具体。", wait_sec): ai for ai in selected_web}
                for fut in as_completed(futs):
                    result = fut.result()
                    if result.get("success") and result.get("answer", "").strip():
                        proposals.append({
                            "model": result.get("ai"),
                            "actual_model": result.get("name"),
                            "answer": result["answer"].strip(),
                            "elapsed": result.get("elapsed", 0),
                            "via": "web_browser",
                        })

    if len(proposals) < 1:
        return {
            "success": False,
            "error": "无法获得足够的有效提议，请检查 CLIProxyAPI 服务或登录网页AI，额度可能耗尽。",
            "proposals_collected": len(proposals),
            "proposer_models": proposer_models,
        }

    # 排序保持配置顺序
    order = {model: i for i, model in enumerate(proposer_models)}
    proposals.sort(key=lambda p: order.get(p["model"], 99))

    # ============ 第二层：聚合所有提议 ============
    parts = []
    for i, prop in enumerate(proposals):
        parts.append(f"【提议者 {i+1}（{prop['actual_model']}）：\n{prop['answer'][:1500]}")
    joined_proposals = "\n\n".join(parts)

    # 给聚合者的提示
    aggregator_prompt = (
        "你现在是 Mixture of Agents (MoA) 架构中的聚合者模型。\n"
        "下面针对同一个问题，有多个不同 AI 模型给出了各自独立的提议和回答。\n"
        "请你综合所有这些提议，去重、整合观点、取长补短，最终输出一份高质量、逻辑清晰、完整准确的回答。\n"
        "严禁给出绝对化商业承诺（如包回收、稳赚不赔、保增产等）；对未核实补贴或收益必须明确标明估算或建议，不得虚构政策数字。\n\n"
        f"【原始问题】\n{prompt}\n\n"
        f"【各个模型的提议】\n{joined_proposals}\n\n"
        "请输出你综合后的最终回答："
    )

    summary = ""
    aggregator_engine = {}
    try:
        import llm_router
        routed_agg = llm_router.complete(aggregator_prompt, max_tokens=3000)
    except Exception as exc:
        routed_agg = {"success": False, "text": "", "error": f"{type(exc).__name__}: {exc}"}
    summary = str((routed_agg or {}).get("text") or "").strip()
    if summary:
        try:
            import fact_span
            summary = fact_span.sanitize_prohibited_promises(summary)
        except Exception:
            pass
        aggregator_engine = {
            "via": (routed_agg or {}).get("provider") or "llm_chain",
            "model": (routed_agg or {}).get("model") or "",
        }
    else:
        summary = f"（三级模型链聚合失败：{(routed_agg or {}).get('error', '')}）"
        aggregator_engine = {
            "via": "failed",
            "router_error": (routed_agg or {}).get("error", ""),
        }

    elapsed = round(time.time() - t0, 1)

    # ============ 写日志
    _write_roundtable_log(
        prompt,
        [p["model"] for p in proposals],
        [{"ai": p["model"], "name": p["actual_model"], "success": True, "answer": p["answer"], "elapsed": p["elapsed"]} for p in proposals],
        elapsed,
        summary,
        [],  # MoA 默认不检索外部来源
        aggregator_engine,
    )

    return {
        "success": True,
        "final_answer": summary.strip(),
        "aggregator_engine": aggregator_engine,
        "proposals": [
            {
                "model": p["model"],
                "actual_model": p["actual_model"],
                "answer_length": len(p["answer"]),
                "via": p["via"],
            } for p in proposals
        ],
        "proposal_count": len(proposals),
        "requested_proposers": len(proposer_models),
        "elapsed": elapsed,
    }


def brainstorm_ai_login(body):
    """启动有头浏览器让辉哥登录某个网页AI（登录态落盘）。
    通过终端.app 派生（TCC 铁律：不从 Hermes.app 派生自动化浏览器）。
    body: {ai}
    """
    ai = (body or {}).get("ai", "").strip()
    if not ai:
        return {"success": False, "error": "请指定要登录的 AI（如 kimi/gemini/grok）。"}

    # 登录前先让常驻池释放该AI浏览器，避免 profile 目录被占用导致登录浏览器起不来
    _daemon_release(ai)
    time.sleep(1.0)

    # 生成一次性 .command，通过 open -a Terminal 让 launchd 派生（继承终端 TCC 权限）
    launcher_dir = Path.home() / ".openclaw" / "terminal_launch"
    launcher_dir.mkdir(parents=True, exist_ok=True)
    try:
        launcher_dir.chmod(0o700)
    except Exception:
        pass

    # P1-6: 清理 2 小时前历史残留登录 .command
    now_ts = time.time()
    for old_cmd in launcher_dir.glob("brainstorm_login_*.command"):
        try:
            if now_ts - old_cmd.stat().st_mtime > 7200:
                old_cmd.unlink(missing_ok=True)
        except Exception:
            pass

    launcher = launcher_dir / f"brainstorm_login_{ai}_{int(time.time())}.command"
    manual_chrome_login = ai in {"grok", "chatgpt", "copilot"}
    if manual_chrome_login:
        try:
            import brainstorm_ai_engine as _engine
            login_url = _engine.AI_ADAPTERS[ai]["url"]
        except Exception:
            login_url = "https://grok.com/" if ai == "grok" else "about:blank"
        chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
        profile_dir = PROFILE_ROOT / ai
        launch_command = (
            f"{shlex.quote(chrome)} --user-data-dir={shlex.quote(str(profile_dir))} "
            f"--no-first-run --no-default-browser-check {shlex.quote(login_url)}"
        )
        content = f"""#!/bin/bash
# 风暴AI 手动登录 —— 不附加自动化控制，避免 Cloudflare 拦截
# P1-6: 退出自动销毁脚本
trap 'rm -f "$0"' EXIT INT TERM
echo "🔐 正在用普通 Chrome 打开 {ai}，本窗口不受自动化软件控制"
echo "登录成功后请关闭该 Chrome 窗口，登录态会自动保存"
echo "═══════════════════════════════════════"
{launch_command}
echo "✅ {ai} 登录浏览器已关闭，登录态已保存"
"""
    else:
        content = f"""#!/bin/bash
# 风暴AI 登录态采集 —— 由终端派生有头浏览器，登录后自动保存
# P1-6: 退出自动销毁脚本
trap 'rm -f "$0"' EXIT INT TERM
echo "🔐 即将打开 {ai} 登录页，请在浏览器里完成登录（扫码/密码）"
echo "═══════════════════════════════════════"
cd {_HERE}
BRAINSTORM_USE_SYSTEM_CHROME=1 {PYTHON} {ENGINE} login --ai {ai}
echo "✅ 完成，可关闭本窗口"
"""
    launcher.write_text(content, encoding="utf-8")
    launcher.chmod(0o700)
    try:
        r = subprocess.run(["/usr/bin/open", "-a", "Terminal", str(launcher)],
                           capture_output=True, text=True, timeout=10)
        if r.returncode == 0:
            return {"success": True, "message": f"已在终端打开 {ai} 登录窗口，请在弹出的浏览器完成登录后按 Enter。"}
        return {"success": False, "error": f"启动终端失败：{r.stderr}"}
    except Exception as e:
        return {"success": False, "error": f"启动登录失败：{e}"}
