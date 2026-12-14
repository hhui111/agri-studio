#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, re, json, time, ssl, subprocess, base64, tempfile, urllib.request, shutil
import contextlib
from contextvars import ContextVar
from pathlib import Path
from PIL import Image
from io import BytesIO

# v10.32：日更/6账号循环里 llm_cache_scope(disabled=True) 可批量关闭 LLM 缓存，
# 避免 sha256(prompt) 命中导致 6 账号同稿。
_LLM_CACHE_SCOPE: "ContextVar[bool]" = ContextVar("llm_cache_scope", default=False)


@contextlib.contextmanager
def llm_cache_scope(disabled: bool = True):
    """with llm_cache_scope(disabled=True):  # 段内所有 call_llm 都不吃缓存
        do_stuff()
    """
    token = _LLM_CACHE_SCOPE.set(bool(disabled))
    try:
        yield
    finally:
        _LLM_CACHE_SCOPE.reset(token)


# ===== v10.32 ASR 任务台账（服务重启后能标记僵尸 job）=====
ASR_PIPELINE_STATE_FILE = Path.home() / "csMVP" / "output" / "asr_pipeline_state.json"
# 阈值：STATUS 文件超过 max_age_seconds 未更新（且 pid 已死）→ 视为僵尸
ASR_PIPELINE_ZOMBIE_MAX_AGE_SECONDS = 30 * 60


def _asr_state_load() -> dict:
    import json as _json
    try:
        if ASR_PIPELINE_STATE_FILE.exists():
            payload = _json.loads(ASR_PIPELINE_STATE_FILE.read_text("utf-8"))
            if isinstance(payload, dict):
                return payload
    except Exception:
        pass
    return {"jobs": {}}


def _asr_state_save(payload: dict) -> None:
    import json as _json
    try:
        ASR_PIPELINE_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        ASR_PIPELINE_STATE_FILE.write_text(
            _json.dumps(payload, ensure_ascii=False, indent=2), "utf-8"
        )
    except Exception:
        pass


def asr_pipeline_register(job_id: str, pipeline_mode: str, pid: int = 0) -> None:
    """启动一条 ASR run_pipeline 后台线程时登记（若无 subprocess pid，可传 os.getpid()）。"""
    from datetime import datetime as _dt
    payload = _asr_state_load()
    jobs = payload.setdefault("jobs", {})
    jobs[job_id] = {
        "job_id": job_id,
        "pipeline_mode": pipeline_mode,
        "pid": int(pid or os.getpid()),
        "started_at": _dt.now().strftime("%Y-%m-%d %H:%M:%S"),
        "heartbeat_at": _dt.now().strftime("%Y-%m-%d %H:%M:%S"),
        "status": "running",
        "detail": "",
    }
    _asr_state_save(payload)


def asr_pipeline_heartbeat(job_id: str, detail: str = "") -> None:
    from datetime import datetime as _dt
    payload = _asr_state_load()
    jobs = payload.setdefault("jobs", {})
    job = jobs.get(job_id)
    if not job:
        return
    job["heartbeat_at"] = _dt.now().strftime("%Y-%m-%d %H:%M:%S")
    if detail:
        job["detail"] = detail[:200]
    _asr_state_save(payload)


def asr_pipeline_finish(job_id: str, status: str = "success", detail: str = "") -> None:
    from datetime import datetime as _dt
    payload = _asr_state_load()
    jobs = payload.setdefault("jobs", {})
    job = jobs.get(job_id)
    if not job:
        return
    job["status"] = status
    job["finished_at"] = _dt.now().strftime("%Y-%m-%d %H:%M:%S")
    job["heartbeat_at"] = job["finished_at"]
    if detail:
        job["detail"] = detail[:200]
    _asr_state_save(payload)


def _pid_alive(pid: int) -> bool:
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
        return True
    except (ProcessLookupError, PermissionError):
        # PermissionError: 进程存在但不属于当前用户
        try:
            os.kill(int(pid), 0)
            return True
        except ProcessLookupError:
            return False
        except Exception:
            return False
    except Exception:
        return False


def asr_pipeline_reconcile_zombies() -> dict:
    """服务启动 or 定时调用时清理僵尸：pid 已死 or STATUS 超过阈值仍未推进 → 标 zombie。
    返回 {'zombie_count': N, 'zombie_ids': [...]}。
    """
    from datetime import datetime as _dt
    payload = _asr_state_load()
    jobs = payload.setdefault("jobs", {})
    changed = 0
    zombie_ids = []
    now = _dt.now()
    for jid, job in list(jobs.items()):
        if str(job.get("status")) != "running":
            continue
        pid_ok = _pid_alive(int(job.get("pid") or 0))
        hb = job.get("heartbeat_at") or job.get("started_at") or ""
        try:
            hb_dt = _dt.strptime(hb, "%Y-%m-%d %H:%M:%S")
        except Exception:
            hb_dt = None
        stale = hb_dt is None or (now - hb_dt).total_seconds() > ASR_PIPELINE_ZOMBIE_MAX_AGE_SECONDS
        # DONE 文件存在 → 用文件覆盖
        try:
            done_fp = Path.home() / "csMVP" / "output" / jid / "DONE"
            if done_fp.exists():
                done_val = done_fp.read_text("utf-8").strip()
                job["status"] = "success" if done_val == "success" else ("failed_" + done_val if not done_val.startswith("failed_") else done_val)
                job["finished_at"] = _dt.fromtimestamp(done_fp.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                changed += 1
                continue
        except Exception:
            pass
        if not pid_ok and stale:
            job["status"] = "failed_zombie"
            job["finished_at"] = now.strftime("%Y-%m-%d %H:%M:%S")
            job["detail"] = "服务重启或进程已死且长时无心跳，判定为僵尸"
            zombie_ids.append(jid)
            changed += 1
    if changed:
        _asr_state_save(payload)
        # 同步写 STATUS 文件，让前端 check_media 能看到
        for jid in zombie_ids:
            try:
                d = Path.home() / "csMVP" / "output" / jid
                if d.exists():
                    (d / "STATUS").write_text("❌ 服务重启/进程死亡，任务已判定为僵尸；请重新触发生成。", "utf-8")
                    (d / "DONE").write_text("failed_zombie", "utf-8")
            except Exception:
                pass
    return {"zombie_count": changed, "zombie_ids": zombie_ids}

from prompt_text_policy import normalize_negative_prompt, normalize_visual_prompt, enforce_cement_road

from core_media.ffprobe import (
    FFMPEG_BIN,
    FFPROBE_BIN,
    resolve_bin as _resolve_bin,
)

# --- OpenClaw 4-Tier Strategic Model Chain (Dynamic Config) ---
def load_env_keys():
    """从进程环境 + ~/.hermes/.env 补齐 key。

    注意：feedcoop 搜索必须用 ARK_SEARCH_API_KEY；LLM 用 ARK_API_KEY（可经 18889 pool）。
    """
    keys = {
        "ARK_API_KEY": os.getenv("ARK_API_KEY", ""),
        "ARK_SEARCH_API_KEY": os.getenv("ARK_SEARCH_API_KEY", ""),
        "ARK_API_KEY_BACKUP": os.getenv("ARK_API_KEY_BACKUP", ""),
    }
    for env_path in (Path.home() / ".hermes" / ".env",):
        if not env_path.exists():
            continue
        try:
            for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                if line.startswith("export "):
                    line = line[7:].strip()
                k, v = line.split("=", 1)
                k, v = k.strip(), v.strip().strip('"').strip("'")
                if k in keys and not keys[k] and v:
                    keys[k] = v
        except Exception as e:
            print(f"⚠️ 加载 env 文件失败 ({env_path}): {e}")
    return keys

ENV_KEYS = load_env_keys()
ARK_API_KEY = ENV_KEYS["ARK_API_KEY"] or ENV_KEYS.get("ARK_API_KEY_BACKUP", "")
ARK_SEARCH_API_KEY = ENV_KEYS["ARK_SEARCH_API_KEY"] or ARK_API_KEY

# v10.33：本机 18889 pool 挂了会 500 拖死整个链路。改成默认走豆包官方端点（兼容 OpenAI 协议 v3）；
# 若显式设了 ARK_CODING_BASE_URL 才走那个（含用户配置的 pool）。
# 端点参考（辉哥截图 2026-07-27）：
#   - Anthropic 协议：https://ark.cn-beijing.volces.com/api/plan
#   - OpenAI 协议（我们用这个）：https://ark.cn-beijing.volces.com/api/plan/v3
_DEFAULT_CODING_BASE = os.getenv("ARK_CODING_BASE_URL_DEFAULT", "https://ark.cn-beijing.volces.com/api/plan/v3")
MODEL_CHAIN = [
    # 统一模型：豆包 Agent Plan Medium / ark-code-latest（经 pool 或 ARK_CODING_BASE_URL）
    {
        "id": os.getenv("ARK_CODE_MODEL", "ark-code-latest"),
        "provider": "volcengine-plan",
        "url": f"{os.getenv('ARK_CODING_BASE_URL', _DEFAULT_CODING_BASE).rstrip('/')}/chat/completions",
    },
]


def _ensure_list(val, default_val, length=3):
    if not isinstance(val, list):
        if isinstance(val, str):
            val = [val]
        else:
            return default_val
    if not val:
        return default_val
    res = list(val)
    while len(res) < length:
        res.append(default_val[len(res) % len(default_val)])
    return res[:length]


# ===== v10.32 Grok 浏览器进程级串行锁（跨 ASR 流 + daily_ops 共享同一 Chrome profile 时防互踩）=====
GROK_BROWSER_LOCK_FILE = Path.home() / ".agri_studio" / "grok_browser.lock"
GROK_LOCK_MAX_WAIT_SECONDS = 20 * 60  # 拿不到锁最长排 20 分钟

@contextlib.contextmanager
def grok_browser_lock(owner: str = "unknown", timeout: int = None):
    """跨调用点串行 Grok 浏览器：ASR 流和 daily_ops 都排这个队，不再互抢 profile。
    - 用文件锁（fcntl.flock，非阻塞轮询），跨进程有效
    - 超时不阻断执行：拿不到就打警告继续（防止死锁把整条链路挂住）
    """
    import fcntl as _fcntl
    import time as _time
    if os.getenv("GROK_BROWSER_LOCK_DISABLE", "0").strip().lower() in {"1","true","yes","on"}:
        yield True
        return
    try:
        GROK_BROWSER_LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    fp = None
    got = False
    wait_max = int(timeout or GROK_LOCK_MAX_WAIT_SECONDS)
    try:
        fp = open(GROK_BROWSER_LOCK_FILE, "a+")
        deadline = _time.time() + wait_max
        while _time.time() < deadline:
            try:
                _fcntl.flock(fp.fileno(), _fcntl.LOCK_EX | _fcntl.LOCK_NB)
                got = True
                fp.seek(0); fp.truncate()
                fp.write(f"{owner} pid={os.getpid()} at={_time.strftime('%Y-%m-%d %H:%M:%S')}\n")
                fp.flush()
                break
            except (BlockingIOError, OSError):
                _time.sleep(3)
        if not got:
            print(f"[grok_lock] ⚠️ owner={owner} 等 {wait_max}s 仍未拿到 Grok 浏览器锁，将并发运行（可能互踩 Chrome profile）", flush=True)
        yield got
    finally:
        try:
            if fp is not None and got:
                import fcntl as _fc
                _fc.flock(fp.fileno(), _fc.LOCK_UN)
            if fp is not None:
                fp.close()
        except Exception:
            pass

def clean_thinking(text):
    """还原备份版的强大清洗逻辑"""
    text = re.sub(r'<think>.*?(?:</think>|$)', '', text, flags=re.DOTALL | re.IGNORECASE)
    if "...done thinking." in text:
        text = text.split("...done thinking.")[-1].strip()
    if text.startswith("Thinking"):
        match = re.search(r'[\u4e00-\u9fff]', text)
        if match: text = text[match.start():]
    text = re.sub(r'\*\*(.+?)\*\*', r'\1', text)
    
    clean_lines = []
    for line in text.split('\n'):
        line = line.strip()
        if not line: continue
        line = re.sub(r'^[#\-\*\d.>\s]+', '', line)
        line = re.sub(r'^(第[一二三四五\d]+条|要求|关键元素|主要画面|提示词|画面描述|建议)[:：]\s*', '', line)
        if any(x in line for x in ["基于给定的文案", "用户要求", "作物名称是"]):
            continue
        # 只要不是纯符号或太短的干扰项，就保留
        if len(line) >= 1:
            clean_lines.append(line)
    return "\n".join(clean_lines).strip()

def call_llm(prompt, clean=True, max_tokens=None, json_mode=False, cache=True):
    """统一走 llm_router（CLIProxyAPI 优先），带磁盘缓存。
    v10.31：加通用 sha256 缓存层。相同 prompt+model+temperature+max_tokens+json_mode+clean+enable_thinking
    命中时直接返回落盘结果，不打接口。缓存目录 ~/.agri_studio/llm_cache/，TTL 3 天。
    env LLM_CACHE_DISABLE=1 全局关闭；env LLM_CACHE_TTL_HOURS 覆盖 TTL。

    v10.32：新增 cache=False 参数。日更/6账号循环这类"必须每次新内容"的场景显式传 cache=False，
    避免同一天 6 账号命中同一份文案。默认 True（保留 idempotent 场景省 token）。
    另可通过 llm_cache_scope() 上下文管理器在一段代码内批量禁用缓存。
    """
    disabled = os.getenv("LLM_CACHE_DISABLE", "0").strip().lower() in {"1", "true", "yes", "on"}
    scope_disabled = _LLM_CACHE_SCOPE.get(False)
    if disabled or scope_disabled or not cache:
        return _call_llm_uncached(prompt, clean=clean, max_tokens=max_tokens, json_mode=json_mode)
    try:
        cached = _llm_cache_get(prompt, clean=clean, max_tokens=max_tokens, json_mode=json_mode)
    except Exception:
        cached = None
    if cached is not None:
        try:
            print(f"♻️ LLM 缓存命中 (prompt头20字={prompt[:20]!r})")
        except Exception:
            pass
        return cached
    result = _call_llm_uncached(prompt, clean=clean, max_tokens=max_tokens, json_mode=json_mode)
    if result:
        try:
            _llm_cache_put(prompt, clean=clean, max_tokens=max_tokens, json_mode=json_mode, value=result)
        except Exception:
            pass
    return result


def _writing_request_tokens(max_tokens):
    """medium thinking 和正文共用输出上限。低于 4096 时抬到 4096，避免思考占满后截断文案。"""
    try:
        limit = int(max_tokens) if max_tokens else 4096
    except (TypeError, ValueError):
        limit = 4096
    if limit < 4096:
        limit = 4096
    return limit


def _writing_client_timeout(max_tokens, timeout):
    if timeout is not None:
        try:
            chosen = int(timeout)
            if chosen > 0:
                return chosen
        except (TypeError, ValueError):
            pass
    return 240 if _writing_request_tokens(max_tokens) >= 12288 else 180


def call_writing(prompt, clean=True, max_tokens=None, json_mode=False, cache=False, timeout=None, thinking_level=None, creative=False):
    """写作、文案、剧本、分镜。
    分层调度：默认优先走免费/充裕的 gemini-3.8-flash-tiered；
    只有当 creative=True（如原创主脚本、深度文旅策划）或配置了 USE_GEMINI4_ALWAYS=1 时，才打 gemini-4-argon。
    """
    del cache
    cap = _writing_request_tokens(max_tokens)
    try:
        import llm_router
        kwargs = {
            "max_tokens": cap,
            "json_mode": bool(json_mode),
            "timeout": _writing_client_timeout(cap, timeout),
            "creative": bool(creative),
        }
        if thinking_level:
            kwargs["thinking_level"] = thinking_level
        result = llm_router.complete_writing(str(prompt or ""), **kwargs)
    except Exception as exc:
        print(f"❌ 写作模型调用失败: {exc}", flush=True)
        return None
    text = str((result or {}).get("text") or "")
    if not ((result or {}).get("success") and text.strip()):
        err = (result or {}).get("error") or "写作模型无输出"
        print(f"❌ 写作模型未返回正文: {err}", flush=True)
        return None
    return clean_thinking(text) if clean else text


def _llm_cache_key(prompt, clean, max_tokens, json_mode):
    import hashlib as _h
    parts = "\x1e".join([
        str(prompt),
        str(MODEL_CHAIN[0].get("id") if MODEL_CHAIN else ""),
        "temp=0.3",
        f"mt={int(max_tokens or 0)}",
        f"json={int(bool(json_mode))}",
        f"clean={int(bool(clean))}",
    ])
    return _h.sha256(parts.encode("utf-8")).hexdigest()


def _llm_cache_dir():
    d = Path.home() / ".agri_studio" / "llm_cache"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    return d


def _llm_cache_ttl_seconds():
    try:
        hours = float(os.getenv("LLM_CACHE_TTL_HOURS", "72") or "72")
    except Exception:
        hours = 72
    return max(60, int(hours * 3600))


def _llm_cache_get(prompt, clean, max_tokens, json_mode):
    key = _llm_cache_key(prompt, clean, max_tokens, json_mode)
    fp = _llm_cache_dir() / f"{key}.json"
    if not fp.exists():
        return None
    try:
        mtime = fp.stat().st_mtime
    except Exception:
        return None
    import time as _t
    if _t.time() - mtime > _llm_cache_ttl_seconds():
        try:
            fp.unlink()
        except Exception:
            pass
        return None
    try:
        payload = json.loads(fp.read_text("utf-8"))
    except Exception:
        return None
    val = payload.get("value") if isinstance(payload, dict) else None
    return val if isinstance(val, str) else None


def _llm_cache_put(prompt, clean, max_tokens, json_mode, value):
    key = _llm_cache_key(prompt, clean, max_tokens, json_mode)
    fp = _llm_cache_dir() / f"{key}.json"
    try:
        fp.write_text(json.dumps({
            "value": value,
            "prompt_head": str(prompt)[:120],
            "model": MODEL_CHAIN[0].get("id") if MODEL_CHAIN else "",
            "max_tokens": int(max_tokens or 0),
            "json_mode": bool(json_mode),
            "created_at": _now_ts_safe(),
        }, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _now_ts_safe():
    try:
        from datetime import datetime as _dt
        return _dt.now().strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return ""


def _call_llm_uncached(prompt, clean=True, max_tokens=None, json_mode=False):
    """统一走 llm_router（CLIProxyAPI → Ollama Cloud → Google AI Studio）。

    2026-11-04：移除豆包 Agent Plan 调用（早已被强制跳过，只剩误导日志，
    且没配 ARK_API_KEY 时会直接 return None、连兜底都不走）。
    旧实现见 api_agri.py.bak_20261104_doubao。
    """
    try:
        import llm_router
        router_res = llm_router.complete(prompt, json_mode=json_mode, max_tokens=max_tokens or 4096)
        if router_res and router_res.get("success") and router_res.get("text"):
            text = router_res["text"]
            return clean_thinking(text) if clean else text
        print(f"❌ llm_router 调用失败: {(router_res or {}).get('error')}", flush=True)
    except Exception as e_router:
        print(f"❌ llm_router 调用异常: {e_router}", flush=True)
    return None


def _parse_llm_json_object(raw):
    """从模型响应中提取首个 JSON 对象，兼容代码块和前后解释文字。"""
    text = str(raw or "").strip()
    if not text:
        return None
    text = re.sub(r"```(?:json)?", "", text, flags=re.I).replace("```", "").strip()
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except (TypeError, ValueError):
        pass

    decoder = json.JSONDecoder()
    for idx, char in enumerate(text):
        if char != "{":
            continue
        try:
            parsed, _ = decoder.raw_decode(text[idx:])
        except ValueError:
            continue
        if isinstance(parsed, dict):
            return parsed
    return None

def gen_script(topic):
    prompt = (
        f"作为专业的农业短视频编导，请根据主题「{topic}」写一段包含三个部分的短视频脚本。\n"
        "要求：\n"
        "1. 开头勾子 (Hook, 5-10s): 新闻播报风格，由数字人主播引导，吸引观众，50字左右。\n"
        "2. 核心农技 (Content, 20-30s): 详细的农技干货内容，200字左右。\n"
        "3. 结尾引导 (Ending, 5-10s): 数字人主播总结并引导关注「芋灵辉农业信息」，50字左右。\n"
        "**注意：严格按照以下格式输出，不要有任何多余的解释、分析或思考过程：**\n"
        "【HOOK】: ...内容...\n"
        "【CONTENT】: ...内容...\n"
        "【ENDING】: ...内容..."
    )
    import llm_router
    routed = llm_router.complete_writing(prompt, max_tokens=4096, timeout=180)
    res = routed.get("text") if routed.get("success") else ""
    if not res:
        return {"hook": "大家好，欢迎收看芋灵辉农业信息。", "content": f"今天我们来聊聊{topic}的专业技术。", "ending": "关注我，带你了解更多农业干货。"}
    
    print(f"📝 [LLM Raw Response]:\n{res}\n")
    
    parts = {"hook": "", "content": "", "ending": ""}
    # 更加宽松的正则
    m_hook = re.search(r'【?HOOK】?[:：\s]*(.*?)(?=\n【|$)', res, re.DOTALL | re.IGNORECASE)
    m_content = re.search(r'【?CONTENT】?[:：\s]*(.*?)(?=\n【|$)', res, re.DOTALL | re.IGNORECASE)
    m_ending = re.search(r'【?ENDING】?[:：\s]*(.*?)(?=\n【|$)', res, re.DOTALL | re.IGNORECASE)
    
    if m_hook: parts["hook"] = m_hook.group(1).strip()
    if m_content: parts["content"] = m_content.group(1).strip()
    if m_ending: parts["ending"] = m_ending.group(1).strip()
    
    # 兜底逻辑：如果正则完全匹配不到，尝试按行切割
    if not parts["content"]:
        lines = [l.strip() for l in res.split("\n") if l.strip()]
        if len(lines) >= 3:
            parts["hook"] = lines[0]
            parts["content"] = "\n".join(lines[1:-1])
            parts["ending"] = lines[-1]
        else:
            parts["content"] = res
            
    return parts

def gen_video_prompts(content, count=3):
    prompt = (
        f"基于以下农技内容提炼{count}个对应的短视频生视频提示词：\n「{content}」\n\n"
        "规则：\n"
        f"1. 生成{count}个中文生视频提示词，描述具体的农事操作场景。\n"
        "2. 每个场景必须包含不同的人物特征，严禁出现两个及以上长得一致的人物。请通过描述不同的年龄、服饰、体型来区分。\n"
        "3. 包含真实的作物细节、高清摄影质感、动态动作（如剪枝、播种、操作机器等）。\n"
        "4. **必须全部使用中文输出！严禁输出任何分析、解释内容或序号。**\n"
        "5. 每个提示词必须占独立的一行。"
    )
    raw = call_llm(prompt)
    if raw:
        parts = [p.strip() for p in raw.split("\n") if len(p.strip()) > 5]
        selected = parts[:count] if parts else ["农田里一位老农正在辛勤耕作，高清画质"]
        return [normalize_visual_prompt(item) for item in selected]
    return [normalize_visual_prompt("农田里一位老农正在辛勤耕作，高清画质")]

def gen_img_prompts(script, count=3):
    prompt = (
        f"基于以下文案提炼{count}个对应的农业场景AI生图提示词：\n「{script}」\n\n"
        "规则：\n"
        f"1. 生成{count}个中文生图提示词短句，每个提示词必须指明具体的作物名称。不要泛指！\n"
        "2. 每个提示词一定要详细，包含真实的作物元素、外观颜色、周遭环境、人物动作等高清摄影细节。\n"
        "3. **必须全部使用中文输出！严禁输出任何分析、解释内容、思考过程、序号或引导语。**\n"
        "4. 每个提示词必须占独立的一行，每行仅输出一个纯净的中文提示词短句。"
    )
    raw = call_llm(prompt)
    if raw:
        parts = [p.strip() for p in raw.split("\n") if len(p.strip()) > 2]
        selected = parts[:count] if parts else ["广袤的生态农田景象"]
        return [normalize_visual_prompt(item) for item in selected]
    return [normalize_visual_prompt("广袤的生态农田景象")]

def _extract_location_hint(topic, source_text):
    """v10.21：从选题标题和文案里抽取具体地名，供 Grok prompt 定制地域画面。
    覆盖四川主要地名 + 常见其它省份种粮大省，找不到就返回"四川乡村"通用值。
    """
    text = f"{topic or ''} {source_text or ''}"
    # 四川主要地区 + 中国种粮大省常见地名
    locations = [
        ("成都", "成都平原"), ("崇州", "崇州川西坝子"), ("温江", "温江都江堰灌区"), ("都江堰", "都江堰灌区"),
        ("新都", "新都平原农田"), ("郫都", "郫都川西林盘"), ("双流", "双流平原"),
        ("乐山", "乐山峨眉山下浅丘茶园"), ("眉山", "眉山浅丘竹海"), ("宜宾", "宜宾金沙江河谷"),
        ("泸州", "泸州酒粮丘陵"), ("自贡", "自贡浅丘"), ("绵阳", "绵阳涪江河坝"),
        ("南充", "南充嘉陵江河坝"), ("达州", "达州大巴山脚"), ("广安", "广安丘陵"),
        ("凉山", "凉山大山彝寨"), ("阿坝", "阿坝高原草场"), ("甘孜", "甘孜藏族牧区"),
        ("河南", "河南中原平原"), ("山东", "山东胶东平原"), ("河北", "河北华北平原"),
        ("东北", "东北黑土地"), ("黑龙江", "东北黑土地"), ("吉林", "东北黑土地"),
        ("云南", "云南山地梯田"), ("贵州", "贵州喀斯特山地"),
    ]
    hits = []
    for keyword, scenery in locations:
        if keyword in text:
            hits.append(scenery)
    if hits:
        # 去重保序
        seen = set(); out = []
        for h in hits:
            if h not in seen: seen.add(h); out.append(h)
        return "、".join(out[:2])
    return "成都平原乡村"  # 兜底通用（默认成都平原场景，不再套用丘陵）


def _infer_scene_type(topic, source_text):
    """v10.21：从主题里推断画面类型，避免所有主题都套用"农机手+女主播+农夫"通用画像。
    - 政策/补贴/合同/权证/村委会 → 政策科普型（讲解人/办公桌/村委会门口/文件资料）
    - 土地转让/流转/承包/大棚出租 → 资源实地型（看地/签约/大棚内部/水电路）
    - 农技/种植/病虫害/施肥 → 农技实操型（田间操作/作物特写/农资标签）
    - 补贴金融/贷款/保险 → 金融科普型（合同/银行卡/农业农村局标识）
    - 默认 → 真实农业信息通用（三农生活场景）
    """
    text = f"{topic or ''} {source_text or ''}".lower()
    if any(k in text for k in ["政策", "补贴", "合同", "权证", "村委", "农业农村局", "确权", "登记", "备案",
                                 "政府", "兜底", "信息平台", "履约", "调解", "保证金", "公示", "主管部门",
                                 "规范合同", "长期规范", "长约", "长期合同", "承包经营权"]):
        return {
            "type": "政策科普",
            "characters": "40岁左右戴金丝眼镜的政策讲解人（着藏青色polo或朴素衬衫、深色长裤、皮鞋，精神饱满）、50多岁办公室朴实公务员（整洁衬衫工装）、60多岁在村委会门口研读通知的农户（整洁棉工装、劳保鞋、拿智能手机）",
            "settings": "翻新过的村委会规范公示栏（白墙+白底红框排版设计感）、整洁明亮的乡镇政府/农业农村局办公室（白墙+电脑+绿植）、干净整洁的便民服务大厅（窗口齐全、标识清晰）、农户手里翻着规范合同文本、田埂上一群农户围看手机屏幕、村口现代化的宣传栏",
            "action_hints": "翻阅正式合同文本、指着公示栏讲解、办公桌前签字盖章、几个农户凑一起看手机、村委会门口讨论"
        }
    if any(k in text for k in ["贷款", "利息", "融资", "抵押", "保险", "补息", "金融"]):
        return {
            "type": "金融科普",
            "characters": "40多岁农商行/农业农村局工作人员（整洁工装、精神干练）、50多岁认真核对贷款材料的家庭农场主（整洁工装外套、皮鞋、戴手表）、返乡青年在银行柜台前咨询（休闲得体）",
            "settings": "整洁明亮的农商行/信用社柜台、农业农村局宣传角（现代化设计感）、家庭农场主账本合同、干净规整的贷款办理窗口、家庭农场门牌+现代化车间背景",
            "action_hints": "翻阅贷款材料、柜台咨询、账本记录、指着宣传栏、田间收成 vs 账本对照"
        }
    if any(k in text for k in ["转让", "流转", "出租", "承包", "大棚出租", "土地流转"]):
        return {
            "type": "资源实地",
            "characters": "50-60岁土地承包人（着整洁棉工装、劳保鞋、手戴普通电子表、拿智能手机）、40多岁精明能干的家庭农场主、返乡的30多岁年轻创业者（休闲polo+牛仔裤+运动鞋）",
            "settings": "已经过高标准农田改造的田块边界、翻新过的现代化大棚内部/门口、硬化的水泥灌溉渠、水泥进场路、规整的三相电箱、翻新过的农业配套用房、待流转土地全景",
            "action_hints": "指着地块边界介绍、翻阅合同、走查水电路、开门看大棚内部、俯瞰整片田地"
        }
    if any(k in text for k in ["种植", "病虫", "施肥", "灌溉", "育苗", "农技", "农药", "打药"]):
        return {
            "type": "农技实操",
            "characters": "50多岁经验丰富的农技员（挂胸牌、整洁工装、劳保鞋）、40岁家庭农场技术骨干（棉工装外套、干练精神）、20多岁农业专业毕业生实习（休闲得体）",
            "settings": "田间作物近景、现代化大棚内部育苗盘（滴灌管带整齐）、整洁规整的农资仓库（标签清晰）、干净明亮的农技站办公室、田头对讲",
            "action_hints": "手持叶片查看虫害、蹲下检查根系、指着农资标签讲解、田头示范施药动作、观察土壤剖面"
        }
    return {
        "type": "通用三农",
        "characters": "20多岁朝气蓬勃的返乡青年（休闲T恤+牛仔裤+运动鞋）、40多岁精明能干的家庭农场主（棉工装外套、劳保鞋、拿智能手机）、60多岁经验丰富的资深农户（整洁棉工装、手戴电子表）",
        "settings": "经过高标准改造的田块、翻新过的家庭农场大门、硬化水泥村道、现代化大棚门口、规整的水泥灌溉渠",
        "action_hints": "田间劳作、看地介绍、检查设施、家庭农场日常"
    }


def generate_grok_imagine_package(topic, style="真实农业信息流", source_text=None, resource_text=None, count=3):
    """
    生成Grok Imagine短视频包
    v10.21：动态注入地域 + 场景类型，让 prompt 紧扣文案主题，不套通用农业宣传片模板。
    """
    location_hint = _extract_location_hint(topic, source_text)
    scene = _infer_scene_type(topic, source_text)
    prompt = f"""
你是芋灵辉农业信息的短视频编导和 Grok Imagine 提示词专家。
请围绕主题生成一套可直接用于抖音/视频号发布的短视频资料包。

主题：{topic}
风格：{style}
热点/参考材料：
{source_text or "无"}

可转化资源或业务信息：
{resource_text or "以芋灵辉农业信息微信小程序的真实农业资源信息、会员查看资源信息为转化目标。"}

【场景类型识别】本条视频属于「{scene['type']}」类型
- 应有的人物：{scene['characters']}
- 应有的场景：{scene['settings']}
- 应有的动作：{scene['action_hints']}

【地域约束】画面地域背景必须体现：{location_hint}
（不要再默认套用崇州/都江堰川西林盘等固定地名，除非主题里明确出现）

【最重要 · 画面必须紧扣文案讲的内容】
- 如果文案说"政府建了信息平台/有履约保证金/长期规范合同"→ 画面必须出现相关的政策科普元素（正式合同文本、村委会公示栏、政府办公桌、农户认真翻阅材料），**不能**套用"农户在田间开农机"这种无关画面。
- 如果文案说"贷款/补息/融资"→ 画面必须出现农商行柜台、贷款材料、账本、家庭农场账目对照。
- 如果文案说"看地/大棚/水电路"→ 画面才是实地场景。
- 严禁：文案主题是政策科普/金融/信息平台，画面却给通用农业宣传片（田间农机+女主播+丰收麦浪）——这是最典型的 AI 生图错误。

【文案-画面强绑定 · 三级映射】
第一步：先从上方文案里抽 **5 个具体的画面锚点**（不是抽象概念，是能直接被摄影机拍出来的具体物件/场景/动作），例如：
  · 文案说"政府建了土地承包经营权信息平台"→ 锚点="村委会 LED 大屏显示信息平台界面"或"政府大厅立式查询终端"
  · 文案说"有履约保证金"→ 锚点="财务窗口柜台上的保证金收据/银行回执"
  · 文案说"专门调解的地方"→ 锚点="乡镇司法所调解室门牌+桌上摆着的三方合同"
  · 文案说"1780元/亩/年 · 30亩大棚"→ 锚点="现场大棚全景+租金合同特写"
  · 文案说"水电路都通"→ 锚点="三相电箱+水泥进场路+灌溉水渠"

第二步：**5 个锚点必须写在 shot_list 里**，一个锚点对应一个分镜，每个分镜的 `grok_prompt` 字段严格围绕对应锚点展开——不允许出现文案里没提到的元素（如果文案没讲"农机手在开农机"，你就不能画农机手）。
- 🔥 **【黄金第 1 镜铁律（音画双钩）】**：`shot_list` 的第 1 个分镜（前 3 秒画面钩子）必须与口播首句形成“视听双通道共振”！必须设计为**强物理动效、高反差对比或近距离微距特写**（如：手指点在合同红印章特写、千分尺实测大棚钢管壁厚、双手掰开冒热气的农产品、计算器急速敲击账单），**严禁第 1 镜使用静态远景或平淡空镜头**！

**⚠️ 抽锚点/写 prompt 时的强制过滤（LLM 常犯错误清单，违反直接拉低生成质量，必须严格遵守）**：
- ❌ **禁止**在 anchor / image_prompt / video_prompt / grok_prompt 任何字段里出现以下描述："粗糙老茧的手"、"皲裂的手指"、"布满老茧的双手"、"粗糙带老茧的手"、"沾泥胶鞋"、"打补丁的衣服"、"洗旧发白破损"、"中山装"、"粗布中山装"、"粗布衣"、"对襟褂"、"蓑衣斗笠"（除非文案明确讲传统农耕文化）、"带泥土的衣服"、"沾满泥灰"、"干裂龟裂的荒地"、"锈迹斑斑的农机"
- ✅ 遇到"农户手翻文件/翻合同/摸手机"这类需求，**改写成**："手指点在浅景深虚化的合同上"、"手翻纸质文件（手部整洁自然）"、"三只手凑在手机屏幕旁"、"食指停在纸张上"——**不描述手的粗糙/老茧/皲裂质感**
- ✅ 遇到"农户着装"这类需求，**只从以下清单里选**：中老年 → "深色夹克/藏青polo衫/涤棉混纺工装外套/保暖棉马甲/深色冲锋衣" + "运动裤/休闲长裤/直筒牛仔裤" + "整洁劳保鞋/运动鞋"；年轻/中年 → "纯色 T 恤/polo衫/卫衣/轻薄外套" + "牛仔裤/休闲裤" + "运动鞋"；讲解人/干部 → "藏青polo衫/衬衫" + "深色长裤" + "皮鞋或劳保鞋"——**严禁**写"粗布/中山装/对襟/带泥/洗旧发白"
- ✅ 遇到"田间地头"这类需求，**改写成**："经过高标准农田改造后规整的田埂"、"松软深黑的耕作土壤"、"滴灌管带整齐排列"、"硬化机耕道"——**严禁**写"干裂龟裂/尘土飞扬荒地/破农机"
- ✅ 遇到"公示栏/办公场所"这类需求，**改写成**："翻新过的白墙+白底红框排版设计感公示墙"、"整洁明亮的便民服务大厅（窗口齐全）"、"办公室白墙+电脑+绿植"——**严禁**写"破旧木牌/手写小黑板/斑驳墙面"

第三步：**image_prompts（{count} 条）和 video_prompts（{count} 条）** 从上述锚点中选最能传达文案核心的写。视频 prompt 侧重"锚点+具体动作+5-8秒时间线"，图 prompt 侧重"锚点+构图+摄影参数"。

【禁用画面清单】除非文案里明确出现，否则**禁止画**：农机手开农机、麦浪翻滚、女主播、丰收场景、田间劳作、大规模插秧收割等通用农业宣传片元素——这些是抖音上千篇一律的 AI 三农模板，会拉低差异化。

【★ 2026 中国乡村真实样貌 · 硬约束 ★】画面必须体现 **2026 年中国乡村振兴后的真实面貌**，**严禁**沿用"90 年代贫困农村"或"AI 训练集里的老旧农村刻板印象"。以下是必须遵守的现代乡村质感基线：

**A · 村居与基建（乡土底色 + 现代整治并存,不是纯粹城市化,也不是破败落后）**
- ✅ 通村通组**硬化水泥路 / 柏油路**,路边有太阳能路灯、绿化行道树、垃圾分类桶
- ✅ 民居是**白墙黛瓦 / 青砖灰瓦翻新房 / 传统川式青瓦民居 / 少数民族木质吊脚楼 / 石砌院落**,新旧民居交融共生,墙体整洁统一,门窗铝合金或木质翻新,不是危房残垣
- ✅ **保留浓厚乡土烟火气**:屋檐悬挂晾晒的玉米串、红辣椒串、腊肉;房前屋后摆放竹篓、簸箕、锄头等农具;门前小菜园、花果丛、盆栽点缀
- ✅ 家家户户**硬化院坝**(水泥地面或青石板),干净雅致但**不失农家本色**
- ✅ 村里配套齐全:**党群服务中心 / 便民服务大厅 / 乡村书屋 / 健身广场 / 健身步道 / 儿童游乐区 / 快递驿站 / 便民超市 / 农产品集散点**——都是干净整洁的现代化建筑,和传统民居混合排布
- ✅ 基础设施覆盖:**光纤网络、卫生厕所、污水处理设施、自来水**
- ❌ 严禁画:泥泞土路、坍塌土墙、破败茅草屋、脏乱堆放、漏雨屋顶、90 年代农村场景
- ❌ 也严禁画:完全城市化的欧式别墅、玻璃幕墙住宅、纯粹景区式的假乡村——**要真实的中国农村,有乡土烟火气**

**B · 基层政府办公场所与干部形象(整洁气派 + 下沉一线,不是简陋破旧也不是官僚化)**
- ✅ 乡镇政府/村委会办公楼是**干净整洁的现代化办公空间**:白墙、整齐的办公桌椅、电脑显示器、绿植、制度上墙
- ✅ 便民服务大厅**窗口齐全、标识清晰**(用色块和图形示意即可,不写清晰文字),工作人员着装规整、精神饱满
- ✅ 公示栏是**规范的白底红框排版设计感墙面**,不是手写小黑板或破旧木板
- ✅ **基层干部下沉一线的形象**:除了办公室场景,还要有**走村入户、踏田访地、田间地头调研、农家院落摸排民情**的画面——干部穿藏青polo或朴素衬衫,踩劳保鞋,和农户一起蹲在田埂看作物、坐在院坝里边翻材料边聊天
- ❌ 严禁画:破旧灰暗办公室、堆满杂物的桌面、水泥地面裸露办公楼、90 年代乡政府形象
- ❌ 也严禁画:西装革履脱离基层的官僚形象、完全脱产坐办公室的干部

**C · 人物形象(整洁体面,不是灰头土脸,不是"建国初期农民")**
- ✅ **中老年农户着装**:深色/藏青/深灰**夹克 / 冲锋衣 / polo 衫 / 保暖棉马甲 / 涤棉混纺工装外套**(现代化纤或棉麻混纺,非粗布)、深色**运动裤 / 休闲长裤 / 直筒牛仔裤**、**整洁的劳保鞋 / 运动鞋 / 布鞋**;冬天可穿**深色棉衣、羊毛开衫**
- ✅ **年轻/中年农户**:纯色 T 恤 / polo 衫 / 卫衣 / 轻薄外套 + 牛仔裤 / 休闲裤 + 运动鞋——**跟城里普通中年人穿着差别不大,只是更朴素耐脏**
- ✅ 手部**自然但整洁**——可以微黑、有薄茧,但**指甲干净、皮肤纹理正常**,**戴普通电子表 / 手拿智能手机**——他们是懂使用小程序、看短视频的现代农户
- ✅ 基层干部/讲解人着**朴素但正式的工装**:polo 衫、衬衫、深色长裤、皮鞋或劳保鞋,精神饱满
- ✅ 返乡青年着**休闲得体**:纯色 T 恤、牛仔裤、运动鞋,不土不潮
- ❌ 严禁画:**中山装、对襟布衫、粗布衣、蓑衣、斗笠(除非文案讲传统农耕文化)、大襟袄** ——这些是 1940-1970 年代形象,现代川西农户不穿
- ❌ 严禁画:**"带泥土的衣服"、"沾满灰的裤子"、"洗旧发白破损的衣服"、"打补丁的衣物"** ——现代农户衣服可能朴素但**整洁**
- ❌ 严禁画:**沾满泥巴的破胶鞋、露脚趾的鞋、破洞衣服、粗糙皲裂布满老茧的手部特写、灰头土脸的脸、乞丐般的农民形象**
- ❌ 严禁 anchor 或 prompt 里出现:**"粗糙老茧手翻文件"、"皲裂的手指"、"布满老茧的双手特写"** ——这类描述是过时农民刻板印象,直接禁用,**改用"手翻文件(浅景深虚化背景)"、"手指点在合同上"等中性描述**

**D · 田间地头(现代化农业,不是刀耕火种)**
- ✅ 田块经**高标准农田改造**:沟渠疏通、田埂规整、机耕道路平整
- ✅ 现代农业设施:**滴灌管带、无人机植保、小型农机、大棚温室、冷链仓储**
- ✅ 田边可见**规整的水泥灌溉渠 / PVC 灌溉管 / 三相电箱 / 硬化机耕道**
- ❌ 严禁画:干裂龟裂的荒地、锈迹斑斑的破农机、纯人力肩挑背扛的原始耕作场景

**这段约束优先级 > 其他所有摄影细节要求**。如果其他章节里出现"沾泥胶鞋/粗糙老茧手/干裂泥土/铁锈磨损"这类过时描述,以本章节为准全部改写为现代农村质感。

【★ 禁清晰文字 · 硬约束 ★】画面里**绝对不能出现可辨识的清晰文字/数字/字幕/logo/标语/示意图文字/屏幕文字内容**。当前所有主流生图模型对中文文字的还原都是"歪歪扭扭乱码"，出现文字反而破坏画面质感。以下是**必须遵守的改写规则**：
- 禁止的是**清晰可读的具体内容**，不是禁止合同、文件、证件、书本、牌匾、公示栏、包装、屏幕等文字载体本身。载体必须保留真实的排版行列、印记、标签块或界面色块等视觉纹理，**严禁生成空白白纸、无字证件、无字封面、空白牌匾或空白屏幕**。
- ❌ 禁写："电子屏显示'土地流转平台'字样" / "合同上写着'租期10年'" / "白底红框示意图上有'规范透明'四个字" / "门牌写着'调解点'" / "手机屏幕显示小程序首页"
- ✅ 改写：
  · "电子屏显示XX" → **"电子屏亮着柔和蓝光，屏幕内容被虚化/散景"**
  · "合同上写着XX" → **"合同页面纸质发黄、有印章红点，具体字迹被浅景深虚化"**
  · "白底红框示意图" → **"墙面公示牌带白底红框的排版设计感，内容以模糊图形示意"**
  · "调解点门牌" → **"蓝底门牌只显示背景色和金属边框，文字部分虚焦或用侧光避开正面拍摄"**
  · "手机屏幕显示XX" → **"手机屏幕亮着，界面配色调，具体文字用手指遮挡或使用逆光剪影"**
- **通用手法**：用**浅景深虚化 / 侧光避正 / 手指部分遮挡 / 镜头角度避开正面 / 环境反光**等摄影技巧规避文字直接呈现。
- 提示词描述**只写画面结构、色调、光影、物件质感、人物动作**，不写任何具体文字内容。
- Negative prompt 里必须明确列出："清晰文字、可辨识汉字、屏幕文字内容、合同文字内容、标语横幅文字、logo 品牌字、手机界面文字"。

业务目标：
1. 解决当前账号长时间未更新的问题，内容要真实、接地气、有连续更新价值。
2. 引导用户去"芋灵辉农业信息"小程序查看农业资源信息，可支持单次付费、月度会员、年度会员。
3. 对坚持中介模式的客户，保留人工对接和中介服务入口，但不要把成交撮合作为唯一卖点。
4. 内容不得夸大收益，不承诺政策补贴，不虚构联系方式。

Grok Imagine 提示词要求：
1. 画面真实且必须符合物理、自然与农时客观规律：物理交互（如透视、光影折射、重力、人与工具受力点正确，水流顺地势流动、水花飞溅自然，农机行驶车辙痕迹真实）与自然农时（如作物的生长阶段必须与季节气候严格对应，例如：盛夏大豆茂密翠绿，秋收小麦金黄颗粒饱满，不出现违背自然规律的反季节作物；灌溉后的土地应呈现深褐色湿润质感，耕作起垄时尘土飞扬；农用机具的结构与操作方式符合现实，不可有奇幻或科幻造型）要完全符合现实规律，人物动作有发力感且重心稳健。
2. 人物必须符合本条视频的「场景类型」——**按上方【场景类型识别】里给出的具体人物形象设置**，不要一律套"农机手+女主播+老农夫"通用画像。人物差异化：不同年龄、性别、发型、衣着、神态，严禁生成同质化的AI网红脸或精美不合实际的都市妆容。
3. 提示词格式与环境背景：适合 9:16 竖屏，真实摄影质感，自然光。**地域背景必须紧扣上方【地域约束】给出的地名及风貌特征**，不同地区风貌不同（乐山浅丘茶园 ≠ 崇州川西坝子 ≠ 河南平原）。生图提示词适合生成封面/分镜静帧；生视频提示词适合生成 5-8 秒动态片段。
4. 极致的相机与材质细节描述：详细描绘作物的微观细节（如叶片脉络、清晨晶莹的露珠、作物的绒毛、果实表皮的天然纹理）、**现代化的田间质感**（如经过高标准农田改造后规整的田埂、松软深黑的耕作土壤、滴灌管带的整齐排列、硬化机耕道的水泥质感）、以及**整洁的现代农业设施**（如翻新过的白墙黛瓦民居、干净的硬化院坝、规整的三相电箱和PVC灌溉管、现代化大棚的钢架结构）、人物**自然有劳作痕迹但整洁的双手（可戴手表、拿智能手机）**、衣服的**整洁棉质工装/polo衫**褶皱织物纹理等。**严禁描写"干裂龟裂的土地、锈迹斑斑的破农机、粗糙皲裂布满老茧的手部特写、沾满泥巴的破胶鞋"这类 90 年代农村质感——按上方【2026 中国乡村真实样貌】章节的现代化基线来。** 运用摄影级参数语言（如"自然柔和日光，侧光，浅景深，50mm镜头微距特写/中景镜头，高清写实质感，纪实摄影风格，电影级光影对比"）提升Grok的生成精度。并在提示词末尾明确写上"无清晰可辨识或乱码文字；文字载体保留真实排版纹理并远景、侧拍、遮挡或虚焦；无字幕、无水印、无logo、无边框"。
5. 反向提示词（negative_prompt）：请根据生成的主题和画面，在返回 of negative_prompt 字段中写下精准的高质量反向提示词，用于屏蔽不合逻辑的肢体、文字、同质化的AI网红脸、画面穿模、劣质3D感、水印和多余杂物等。

请严格返回 JSON 对象，不要 markdown，不要解释。字段如下：
{{
  "title": "短视频标题",
  "cover_title": "封面短标题，12字以内",
  "hook": "前3秒钩子",
  "voiceover": "60-90秒口播文案，口语化，分段",
  "publish_copy": "发布文案，含小程序转化引导",
  "hashtags": ["#三农", "#农业资源"],
  "visual_anchors": ["锚点1：从文案里抽的具体可视化元素", "锚点2：...", "锚点3：...", "锚点4：...", "锚点5：..."],
  "image_prompts": ["生图提示词，共{count}条，每条紧扣一个 visual_anchor"],
  "video_prompts": ["生视频提示词，共{count}条，每条紧扣一个 visual_anchor + 具体动作"],
  "shot_list": [
    {{"scene": 1, "visual": "画面", "voiceover": "对应口播", "anchor": "对应的 visual_anchor", "grok_prompt": "该镜头可复制到Grok的提示词"}}
  ],
  "negative_prompt": "负面提示词，必须包含：清晰文字，可辨识汉字，屏幕文字内容，合同文字内容，标语横幅文字，手机界面文字，示意图文字，门牌文字，logo 品牌字，字幕，水印，logo，边框，多余的手指，扭曲的肢体，同质化的网红脸，违背重力的物理结构，穿模画面，劣质3D塑料感",
  "copy_package": "给运营人员一键复制的完整发布包"
}}
"""
    fallback = {
        "title": f"{topic}，真实信息到底怎么看？",
        "cover_title": "真实农业信息",
        "hook": f"如果你正在找{topic}相关信息，先别急着交钱。",
        "voiceover": (
            f"最近我们会恢复更新农业短视频，先从大家真正用得上的信息开始。\n"
            f"今天聊的是：{topic}。\n"
            "很多农业资源信息看起来都差不多，但真正要判断，至少要看位置、面积、价格、配套、水电路、更新时间和信息来源。\n"
            "芋灵辉农业信息小程序会把资源尽量结构化展示，适合只想先看信息的用户单次付费查看，也适合长期找资源的用户开通月度或年度会员。\n"
            "如果你需要人工沟通、看地或中介服务，我们也保留人工对接方式。关注我，后面持续更新真实农业资源和种植过程。"
        ),
        "publish_copy": f"{topic}相关信息，先看清楚再决定。更多真实农业资源可到芋灵辉农业信息小程序查看。",
        "hashtags": ["#三农", "#农业信息", "#土地流转", "#农业资源", "#芋灵辉农业信息"],
        "image_prompts": [
            f"9:16竖屏真实摄影，自然光拍摄，一位50多岁、皮肤微黑、额头带着斜微皱纹的朴实中国老农，穿着一身洗得发白的蓝色工作装，正站在自家大豆田边，双手稳稳拿着智能手机，低头专注查看农业资源。手机界面保留真实色块和排版纹理，具体文字用浅景深虚焦并被手指部分遮挡。背景是生机勃勃的大豆作物和远处的温室大棚。透视符合物理规律，无清晰可辨识或乱码文字，无字幕无水印无logo，人物面部自然不重复"
        ],
        "video_prompts": [
            f"9:16竖屏真实摄影，清晨微弱的自然光，镜头以符合物理重力的平稳轨迹从地头缓慢推近，一位30多岁、留着利落短发、眼神坚毅的青年女技术员正在大棚旁观察自动灌溉出水口的水流，重力和流体动力学完全符合常理。动作自然，乡村真实工作现场，5-8秒动态短视频，无清晰可辨识或乱码文字，无字幕无水印无logo"
        ],
        "shot_list": [
            {
                "scene": 1,
                "visual": "田边查看资源信息",
                "voiceover": "找农业资源，别只看一句价格。",
                "grok_prompt": "9:16竖屏真实摄影，自然光拍摄，麦田地头，一位50多岁、额头带皱纹的朴实中国老农双手拿着智能手机专注低头查看，手机界面保留自然排版色块但内容浅景深虚焦不可辨识，透视符合物理规律，无清晰可辨识或乱码文字，无字幕无水印无logo"
            }
        ],
        "negative_prompt": "清晰可辨识或乱码文字，清晰数字，字幕，水印，logo，边框，多余的手指，扭曲的肢体，同质化的网红脸，违背重力的物理结构，穿模画面，劣质3D塑料感",
    }
    fallback["copy_package"] = (
        f"标题：{fallback['title']}\n"
        f"封面：{fallback['cover_title']}\n"
        f"钩子：{fallback['hook']}\n\n"
        f"口播：\n{fallback['voiceover']}\n\n"
        f"发布文案：{fallback['publish_copy']}\n"
        f"话题：{' '.join(fallback['hashtags'])}\n\n"
        f"生图提示词：\n" + "\n".join(fallback["image_prompts"]) + "\n\n"
        f"生视频提示词：\n" + "\n".join(fallback["video_prompts"])
    )

    raw = call_writing(prompt, clean=False, max_tokens=8192, json_mode=True)
    if not raw:
        fallback["image_prompts"] = [normalize_visual_prompt(item) for item in fallback["image_prompts"]]
        fallback["video_prompts"] = [normalize_visual_prompt(item) for item in fallback["video_prompts"]]
        fallback["negative_prompt"] = normalize_negative_prompt(fallback.get("negative_prompt", ""))
        return {"success": True, "package": fallback, "fallback": True}

    try:
        data = json.loads(clean_json(raw), strict=False)
    except Exception as ex:
        print(f"⚠️ Grok资料包 JSON 解析失败: {ex}")
        return {"success": True, "package": fallback, "fallback": True, "raw": raw[:1200]}

    if not isinstance(data, dict):
        data = {}
    pkg = {**fallback, **data}
    pkg["hashtags"] = [tag if tag.startswith("#") else f"#{tag}" for tag in _ensure_list(pkg.get("hashtags"), fallback["hashtags"], 8)]
    pkg["image_prompts"] = _ensure_list(pkg.get("image_prompts"), fallback["image_prompts"], count)
    pkg["video_prompts"] = _ensure_list(pkg.get("video_prompts"), fallback["video_prompts"], count)
    pkg["image_prompts"] = [normalize_visual_prompt(item) for item in pkg["image_prompts"]]
    pkg["video_prompts"] = [normalize_visual_prompt(item) for item in pkg["video_prompts"]]
    pkg["negative_prompt"] = normalize_negative_prompt(pkg.get("negative_prompt", ""))
    if not isinstance(pkg.get("shot_list"), list) or not pkg["shot_list"]:
        pkg["shot_list"] = fallback["shot_list"]
    for shot in pkg["shot_list"]:
        if isinstance(shot, dict) and shot.get("grok_prompt"):
            shot["grok_prompt"] = normalize_visual_prompt(shot["grok_prompt"])
    # 始终用治理后的提示词重建复制包，禁止 LLM 原始 copy_package 绕过文字载体规则。
    pkg["copy_package"] = (
        f"标题：{pkg.get('title', '')}\n封面：{pkg.get('cover_title', '')}\n"
        f"钩子：{pkg.get('hook', '')}\n\n口播：\n{pkg.get('voiceover', '')}\n\n"
        f"发布文案：{pkg.get('publish_copy', '')}\n话题：{' '.join(pkg.get('hashtags', []))}\n\n"
        f"生图提示词：\n" + "\n".join(pkg.get("image_prompts", [])) + "\n\n"
        f"生视频提示词：\n" + "\n".join(pkg.get("video_prompts", []))
    )
    return {"success": True, "package": pkg, "fallback": False}
def clean_json(text):
    """
    专门为返回 JSON 格式的 AI 响应设计的清洗函数，支持清除尾部逗号以防止 json.loads 报错
    """
    if not text:
        return ""
    text = re.sub(r'<think>.*?(?:</think>|$)', '', text, flags=re.DOTALL | re.IGNORECASE)
    if "...done thinking." in text:
        text = text.split("...done thinking.")[-1].strip()
    # 提取 JSON 数组或对象
    match = re.search(r'(\[.*\]|\{.*\})', text, re.DOTALL)
    if match:
        extracted = match.group()
        # 移除 JSON 结构中由于 AI 错误输出产生的尾随逗号 (例如: [1, 2,] 或 {"a": 1,})
        extracted = re.sub(r',\s*([\]}])', r'\1', extracted)
        return extracted
    
    # 兜底清理
    text = re.sub(r',\s*([\]}])', r'\1', text)
    return text.strip()

def generate_policy_plans(policy_text, plan_count=3):
    """
    解析政策内容，生成多个短视频全案（标题、文案、话题）
    """
    policy_text = policy_text.strip()
    if policy_text.startswith("http://") or policy_text.startswith("https://"):
        from api_topic import fetch_url_content
        url = policy_text
        print(f"📖 Scraper is fetching policy content for URL: {url}")
        scraped_content = fetch_url_content(url)
        if scraped_content:
            policy_text = scraped_content
            print(f"✅ Successfully loaded {len(policy_text)} characters from policy URL.")
        else:
            print(f"⚠️ Warning: Scraper returned empty for policy URL. Using URL string directly.")

    prompt = f"""
    你是一个专业的农业政策解读专家和短视频运营。
    请深度解析以下农业政策内容：
    ---
    {policy_text}
    ---
    要求：
    1. 生成 {plan_count} 个不同切入点的短视频全案。
    2. 每个全案包含：title（标题）、content（文案，约150字，口语化）、hashtags（3-5个话题的数组，每个话题必须以 # 开头）。
    3. 风格要接地气，让农民听得懂、愿意看。
    4. 严格按照 JSON 数组格式返回，不要有任何多余的解释。格式如下：
    [
      {{"title": "标题1", "content": "文案内容1", "hashtags": ["#话题1", "#话题2"]}},
      ...
    ]
    """
    try:
        raw_response = call_writing(prompt, clean=False, max_tokens=4096, json_mode=True)
        print(f"DEBUG: raw_response={raw_response}")
        if not raw_response:
            return {"success": False, "error": "AI 服务无响应或调用超时，请稍后重试"}
            
        response = clean_json(raw_response)
        print(f"DEBUG: cleaned_response={response}")
        # 提取 JSON 部分
        json_match = re.search(r'\[.*\]', response, re.DOTALL)
        if json_match:
            plans = json.loads(json_match.group(), strict=False)
            # 强制补齐 # 标签
            for p in plans:
                if "hashtags" in p and isinstance(p["hashtags"], list):
                    p["hashtags"] = [tag if tag.startswith("#") else f"#{tag}" for tag in p["hashtags"]]
            return {"success": True, "plans": plans}
        else:
            return {"success": False, "error": "无法解析 AI 返回的 JSON 格式", "raw": response}
    except Exception as e:
        print(f"❌ Error in generate_policy_plans: {e}")
        return {"success": False, "error": f"解析服务异常: {str(e)}"}

def generate_policy_prompts(plans, prompt_count=3):
    """
    根据全案文案，生成视频提示词
    """
    combined_content = "\n".join([f"方案{i+1}: {p.get('content', '')}" for i, p in enumerate(plans)])
    prompt = f"""
    根据以下短视频文案内容，创作 {prompt_count} 组高质量的视频生成提示词（用于 Grok/Midjourney）。
    ---
    {combined_content}
    ---
    要求：
    1. 提示词必须是中文，描述具体的视觉场景，包含光影、质感、构图。
    2. 场景要符合中国农村/农业政策背景。
    3. 每组提示词一段话，不要列表。
    4. 画面不能出现清晰可辨识或乱码的具体文字、数字和字幕；合同、文件、证件、牌匾、屏幕等文字载体必须真实存在并保留自然排版纹理，采用远景、小比例、斜侧拍、遮挡或浅景深虚焦处理，严禁生成空白白纸、无字证件、无字封面、空白牌匾或空白屏幕。
    5. 严禁出现多张相似面孔同框，人物形象要多样化。
    6. 单条视频中人物出镜画面比例严格控制在30%以内，优先展示自然景观、农作物、农业设施等非人物场景。
    7. 严格按 JSON 数组格式返回：["提示词 1", "提示词 2", ...]
    """
    try:
        raw_response = call_writing(prompt, clean=False, max_tokens=4096, json_mode=True)
        if not raw_response:
            return {"success": False, "error": "AI 服务无响应或调用超时"}
            
        response = clean_json(raw_response)
        json_match = re.search(r'\[.*\]', response, re.DOTALL)
        if json_match:
            prompts = json.loads(json_match.group(), strict=False)
            # 每条提示词自动追加固定约束后缀
            fixed_suffix = "，9:16竖屏比例，4K超高清画质，电影级质感，无清晰可辨识或乱码文字、数字和字幕；合同、文件、证件、牌匾、屏幕等文字载体保留真实排版纹理，并采用远景、小比例、斜侧拍、遮挡或浅景深虚焦，严禁空白白纸、无字证件、无字封面、空白牌匾或空白屏幕；严禁出现多张相似面孔同框，单条视频中人物出镜画面比例严格控制在30%以内，优先展示自然景观、农作物、农业设施等非人物场景"
            prompts = [normalize_visual_prompt(p.rstrip("。，.") + fixed_suffix) for p in prompts]
            return {"success": True, "prompts": prompts}
        else:
            return {"success": False, "error": "无法解析 AI 返回的提示词格式", "raw": response}
    except Exception as e:
        return {"success": False, "error": f"提示词生成异常: {str(e)}"}

def _normalize_planning_visual_prompts(payload):
    """规划页返回前统一治理两个视角提示词，避免复制时绕过生成边界。"""
    if not isinstance(payload, dict):
        return payload
    for plan in payload.get("plans", []):
        if not isinstance(plan, dict) or not isinstance(plan.get("image_prompts"), dict):
            continue
        plan["image_prompts"] = {
            key: normalize_visual_prompt(value)
            for key, value in plan["image_prompts"].items()
        }
    return payload


def get_planning_fallback(intent, area):
    return {
        "brainstorm_log": f"由于大模型接口返回异常，已启动本地应急专家知识库。\n针对{area}亩的{intent}地块进行基础可行性推演：该规模适合进行集约化种植，需注意水源引灌与本地交通配套，以最大化生产效能。",
        "risk_dashboard": {
            "政策合规风险": "中 - 需核准土地性质是否支持设施建设",
            "环保审批风险": "低 - 种植类项目通常免于环评",
            "水源获取风险": "中 - 需就近修筑蓄水池或打井",
            "交通限制风险": "低 - 离城镇距离可控"
        },
        "plans": [
            {
                "plan_id": i,
                "title": f"方案 {i}：高效生态{intent}示范园 (模式 {i})",
                "business_model": f"基于{area}亩地块，采用立体种植与精细化管理模式。配套现代化灌溉与智能物联网传感器，实现标准化增产与节本增效。",
                "image_prompts": {
                    "航拍视角": f"航拍广袤绿色农田，生态{intent}种植区，9:16比例，4K",
                    "实景视角": f"阳光照耀下的{intent}特写，农人正在操作现代农机采摘，9:16"
                }
            } for i in range(1, 6)
        ]
    }



def generate_planning_structured(photo_desc, distance, nearby, intent, area, land_type):
    prompt = f"""
    你是一个顶级的农业规划与产业策划专家。
    现有一处地块需要进行产业方案策划，地块详情如下：
    - 现场实景照片描述：{photo_desc}
    - 离城镇距离：{distance} 公里
    - 周边产业协同：{nearby}
    - 种植/产业意向：{intent}
    - 土地面积：{area} 亩
    - 土地性质：{land_type}

    请为此地块进行头脑风暴并输出：
    1. 专家实时思考日志（brainstorm_log）：结合地形、区位、配套、性质等，推演发展此产业的可行性。
    2. 核心规避风险看板（risk_dashboard）：评估本策划方案的3个核心风险（如：水源限制、政策限制、市场价格波动等）并评定风险级别（高风险/中风险/低风险）。
    3. 生成 3-5 个不同维度的具体规划方案列表（plans），每个方案包含：
       - plan_id: 整数 (从 1 开始)
       - title: 方案名称 (如：标准化设施蔬菜种植基地、中药材生态育种示范园等)
       - business_model: 商业模式及建设规划（包含规划详情、技术要点、市场定位等，不少于150字）
       - image_prompts: 包含两个视角的 AI 图像生成提示词（"航拍视角" 和 "实景视角"，9:16比例，4K渲染描述）

    必须输出为合法的 JSON 格式，不要有任何 Markdown 标记或多余的解释。格式如下：
    {{
      "brainstorm_log": "结合该地块的平整度及周边产业，我们的专家推演如下...",
      "risk_dashboard": {{
        "风险1名称": "低风险",
        "风险2名称": "中风险",
        "风险3名称": "高风险"
      }},
      "plans": [
        {{
          "plan_id": 1,
          "title": "方案名称1",
          "business_model": "这里是商业模式及建设规划描述...",
          "image_prompts": {{
            "航拍视角": "航拍视角提示词...",
            "实景视角": "实景视角提示词..."
          }}
        }},
        ...
      ]
    }}
    """
    
    def get_planning_fallback():
        return {
            "brainstorm_log": f"专家推演日志：结合地块基本信息（性质：{land_type}，面积：{area}亩），首选发展与{intent}相关的生态化种植与设施升级。该地块交通通达度较好（离城{distance}公里），可与周边{nearby}形成产业协同，具备一定的市场竞争优势。",
            "risk_dashboard": {
                "前期资金投入风险": "中风险",
                "自然灾害与病虫害风险": "低风险",
                "政策规划契合度风险": "低风险"
            },
            "plans": [
                {
                    "plan_id": 1,
                    "title": f"标准化高产{intent}示范园",
                    "business_model": f"基于{area}亩地块，采用立体种植与精细化管理模式。配套现代化灌溉与智能物联网传感器，实现标准化增产与节本增效。定位为区域高品质商品菜/果供应基地，通过绿色无公害认证打开中高端市场。",
                    "image_prompts": {
                        "航拍视角": f"航拍广袤绿色农田，生态{intent}种植区，9:16比例，4K",
                        "实景视角": f"阳光照耀下的{intent}特写，农人正在操作现代农机采摘，9:16"
                    }
                },
                {
                    "plan_id": 2,
                    "title": f"智能化温室设施农业项目",
                    "business_model": f"引进温室大棚 and 水肥一体化设施，重点培育高附加值的{intent}品种。实现全季节、工厂化生产，避免极端天气影响。该项目可与周边的{nearby}企业建立订单农业，建立稳定的产销链路。",
                    "image_prompts": {
                        "航拍视角": f"航拍排列整齐的现代智能连栋大棚，9:16比例，4K",
                        "实景视角": f"智能温室内水培种植架，绿意盎然，科技感十足，9:16"
                    }
                }
            ]
        }
        
    raw_response = call_writing(prompt, clean=False, max_tokens=8192, json_mode=True)
    if not raw_response:
        return _normalize_planning_visual_prompts(get_planning_fallback())
    cleaned = clean_json(raw_response)
    try:
        data = json.loads(cleaned)
        # Ensure minimal keys exist
        if "brainstorm_log" not in data or "plans" not in data:
            raise ValueError("Missing keys in planning response")
        return _normalize_planning_visual_prompts(data)
    except Exception as e:
        print(f"Error parsing planning JSON: {e}, raw: {raw_response}")
        return _normalize_planning_visual_prompts(get_planning_fallback())


def get_video_duration(video_path):
    try:
        cmd = [
            FFPROBE_BIN, "-v", "error", 
            "-show_entries", "format=duration", 
            "-of", "default=noprint_wrappers=1:nokey=1", 
            str(video_path)
        ]
        res = subprocess.check_output(cmd, stderr=subprocess.STDOUT)
        return float(res.decode().strip())
    except Exception as e:
        print(f"Error getting video duration for {video_path}: {e}")
        return None


def extract_video_frame(video_path, time_offset, out_img_path):
    try:
        cmd = [
            FFMPEG_BIN, "-y", 
            "-ss", str(time_offset), 
            "-autorotate",
            "-i", str(video_path), 
            "-vframes", "1", 
            "-q:v", "2", 
            str(out_img_path)
        ]
        subprocess.check_call(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception as e:
        print(f"Error extracting video frame from {video_path}: {e}")
        return False


def describe_media_file(file_path):
    # 1. 探测文件类型
    p = Path(file_path)
    suffix = p.suffix.lower()
    is_video = suffix in ['.mp4', '.mov', '.avi', '.mkv']
    is_image = suffix in ['.jpg', '.jpeg', '.png', '.bmp', '.webp']
    
    if not is_video and not is_image:
        return f"[未知类型文件: {p.name}]"
        
    img_b64 = None
    tmp_path = None
    
    try:
        if is_image:
            img = Image.open(file_path)
            if img.mode != 'RGB':
                img = img.convert('RGB')
            img.thumbnail((512, 512))
            buffered = BytesIO()
            img.save(buffered, format="JPEG", quality=80)
            img_b64 = base64.b64encode(buffered.getvalue()).decode('utf-8')
        elif is_video:
            # 获取视频时长并提取中段帧
            duration = get_video_duration(file_path)
            time_offset = 1.0
            if duration and duration > 2.0:
                time_offset = duration / 2.0
            
            with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp_f:
                tmp_path = tmp_f.name
            
            ok = extract_video_frame(file_path, time_offset, tmp_path)
            if ok and Path(tmp_path).exists() and Path(tmp_path).stat().st_size > 0:
                img = Image.open(tmp_path)
                if img.mode != 'RGB':
                    img = img.convert('RGB')
                img.thumbnail((512, 512))
                buffered = BytesIO()
                img.save(buffered, format="JPEG", quality=80)
                img_b64 = base64.b64encode(buffered.getvalue()).decode('utf-8')
            else:
                return f"[视频文件 {p.name}，无法提取画面帧]"
    except Exception as e:
        print(f"Error reading media {file_path}: {e}")
        return f"[素材文件 {p.name} 处理出错: {e}]"
    finally:
        if tmp_path and Path(tmp_path).exists():
            try:
                os.remove(tmp_path)
            except Exception:
                pass
                
    if not img_b64:
        return f"[素材文件 {p.name} 无法解析]"
        
    # 使用豆包模型 (ARK_API_KEY & ark-code-latest) 解析图像内容
    api_key = ENV_KEYS.get("ARK_API_KEY", "")
    coding_base = os.getenv("ARK_CODING_BASE_URL", "https://ark.cn-beijing.volces.com/api/coding/v3")
    url = f"{coding_base.rstrip('/')}/chat/completions"
    model = os.getenv("ARK_CODE_MODEL", "ark-code-latest")
    
    if not api_key:
        return f"[素材文件 {p.name}，缺失豆包 API 密钥无法解析]"
        
    desc_prompt = (
        "请用一句话（约20-40字）详细描述这幅图片中所展示的具体地块、作物、现场画面、周边环境或实景内容。"
        "要求：客观描述画面中能看到什么（例如：大片嫩绿的菜地、平整的黄土地、远处的白色厂房、柏油路等）。"
        "不要包含任何主观抒情或猜测，也不要包含任何Markdown标记，只返回这一句话描述。"
    )
    
    payload = {
        "model": model,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": desc_prompt},
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/jpeg;base64,{img_b64}"
                    }
                }
            ]
        }],
        "temperature": 0.3
    }
    
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}"
    }
    
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode('utf-8'),
        headers=headers
    )
    
    try:
        import ssl
        context = ssl.create_default_context()
        with urllib.request.urlopen(req, timeout=30, context=context) as response:
            res = json.loads(response.read().decode('utf-8'))
            desc = res['choices'][0]['message']['content']
            desc_text = desc.strip()
            desc_text = re.sub(r'^["\'`]+|["\'`]+$', '', desc_text).strip()
            media_type_str = "视频关键帧" if is_video else "图片"
            return f"[{media_type_str}] {desc_text}"
    except Exception as e:
        print(f"Doubao VLM description failed: {e}")
        return f"[素材文件 {p.name} 豆包解析失败: {e}]"


def generate_promo_plan(details, style):
    prompt = f"""
    作为专业的短视频导演和策划，请为以下地块的宣传片策划一个分镜头拍摄方案：
    - 土地及项目详情：{details}
    - 宣传片视觉风格：{style}

    要求：
    1. 给出整体拍摄建议与风格定位。
    2. 生成 4-6 幕分镜头脚本。
    3. 每一幕脚本必须包含“画面描述”（visual，描述镜头拍摄画面）和“解说词旁白”（audio，即字幕和配音解说，每幕20-40字，口语化且有吸引力）。
    4. 必须输出为 JSON 格式，不要有任何多余的解释、Markdown 标记或思考过程。格式如下：
    {{
      "plan_text": "【整体策划与拍摄建议】\\n这套宣传片将展现该地块的生态优势与产业潜力...",
      "plan": {{
        "script": [
          {{
            "scene_num": 1,
            "visual": "清晨的航拍画面，阳光洒在绿色的农田上，展现地块开阔 of 视野。",
            "audio": "这里是一片生机勃勃的沃土，肥沃的土地，便捷的交通，正等待着您的开拓。"
          }},
          ...
        ]
      }}
    }}
    """
    raw_response = call_writing(prompt, clean=False, max_tokens=4096, json_mode=True)
    if not raw_response:
        return get_promo_plan_fallback(details, style)
    cleaned = clean_json(raw_response)
    try:
        data = json.loads(cleaned)
        if "plan_text" not in data or "plan" not in data or "script" not in data["plan"]:
            raise ValueError("Missing keys in parsed promo plan")
        # 兼容旧的前端逻辑，把 content 补齐为 visual + audio
        for scene in data["plan"]["script"]:
            if "content" not in scene:
                scene["content"] = f"{scene.get('visual', '')} (解说词: {scene.get('audio', '')})"
        return data
    except Exception as e:
        print(f"Error parsing promo JSON: {e}, raw: {raw_response}")
        return get_promo_plan_fallback(details, style)


def generate_owner_promo_plan(details, style, media_descriptions):
    # 兼容处理
    if isinstance(media_descriptions, int):
        file_count = media_descriptions
        descriptions_str = "\\n".join([f"素材{i+1}: 暂无画面描述" for i in range(file_count)])
    else:
        file_count = len(media_descriptions)
        descriptions_str = "\\n".join([f"素材{i+1}: {desc}" for i, desc in enumerate(media_descriptions)])
        
    file_count = max(1, min(15, file_count))
    
    prompt = f"""
    作为专业的短视频编剧和导演，请根据以下提供的一处土地项目基本情况，以及用户上传的每个视频/图片素材的具体画面描述，制作一段定制的宣传视频解说旁白脚本。
    
    土地项目基本情况：{details}
    宣传片视觉风格：{style}
    
    以下是用户上传的这 {file_count} 段素材（图片或视频关键帧）的画面描述，按播放顺序排列：
    {descriptions_str}
    
    任务要求：
    1. 你必须生成正好 {file_count} 幕的视频解说旁白脚本，与上面的 {file_count} 个素材严格一一对应。
    2. 每一幕只需输出一句“解说词旁白”（audio，即字幕和配音文字，每幕约20-40字，口语化、生动、有吸引力，能连贯成一段完整连贯的宣传片解说）。
    3. 【非常重要】每一幕的“解说词旁白”（audio）必须与该幕对应的素材画面描述完美契合、相呼应。例如，如果素材描述的是“大片平整的黄土地”，解说词可以说“这里是一片平坦开阔的优质土地...”；如果素材描述的是“远处的白色厂房和道路”，解说词可以说“周边配套完善，厂房林立，交通便利...”。绝对不能出现画面内容与旁白完全不匹配的情况！
    4. 每一幕同时附带一个“画面描述”（visual，直接使用或简要润色上面提供的对应素材的画面描述，字数在30字以内）。
    5. 必须输出为 JSON 格式，不要有任何多余的解释、Markdown 标记或思考过程。格式如下：
    {{
      "script": [
        {{
          "scene_num": 1,
          "visual": "第一幕画面内容...",
          "audio": "第一幕语音旁白解说..."
        }},
        ...
        {{
          "scene_num": {file_count},
          "visual": "第 {file_count} 幕画面内容...",
          "audio": "第 {file_count} 幕语音旁白解说..."
        }}
      ]
    }}
    """
    
    def get_owner_fallback():
        fallback_templates = [
            {"visual": "航拍远景，展现该地块的平整地貌与开阔视野。", "audio": "这片优质 of 沃土，地势平坦，潜力巨大。"},
            {"visual": "周边干道实拍，展示优越的通达度与交通优势。", "audio": "周边交通极为便利，物资运送高效快捷。"},
            {"visual": "土壤和水源特写展示，凸显其天然优势。", "audio": "这里拥有肥沃的土壤和充沛的水源，是现代农业的沃土。"},
            {"visual": "周边产业配套及厂房设施鸟瞰，体现商业合力。", "audio": "完善的周边产业与商业配套，为您的项目强势赋能。"},
            {"visual": "未来规划图景或地块边际，展望广阔的发展前景。", "audio": "无限的商机，广阔的远景，诚邀您的入驻与合作。"}
        ]
        script = []
        for i in range(file_count):
            if not isinstance(media_descriptions, int) and i < len(media_descriptions):
                v_desc = media_descriptions[i]
            else:
                tpl = fallback_templates[i % len(fallback_templates)]
                v_desc = f"第{i+1}幕：{tpl['visual']}"
                
            tpl = fallback_templates[i % len(fallback_templates)]
            script.append({
                "scene_num": i + 1,
                "visual": v_desc,
                "audio": f"{tpl['audio']}",
                "content": f"{v_desc} (解说词: {tpl['audio']})"
            })
        return {"script": script}

    raw_response = call_writing(prompt, clean=False, max_tokens=8192, json_mode=True)
    if not raw_response:
        return get_owner_fallback()
        
    cleaned = clean_json(raw_response)
    try:
        data = json.loads(cleaned)
        if "script" not in data or not isinstance(data["script"], list):
            raise ValueError("Invalid format: script key is missing or not a list")
            
        gen_script = data["script"]
        if len(gen_script) != file_count:
            print(f"⚠️ Generated script length ({len(gen_script)}) does not match expected ({file_count}). Truncating or padding...")
            if len(gen_script) > file_count:
                gen_script = gen_script[:file_count]
            else:
                fallback = get_owner_fallback()["script"]
                while len(gen_script) < file_count:
                    gen_script.append(fallback[len(gen_script)])
                    
        for i, scene in enumerate(gen_script):
            scene["scene_num"] = i + 1
            if "content" not in scene:
                scene["content"] = f"{scene.get('visual', '')} (解说词: {scene.get('audio', '')})"
                
        return {"script": gen_script}
    except Exception as e:
        print(f"Error parsing owner promo JSON: {e}, raw: {raw_response}")
        return get_owner_fallback()


def generate_asr_pipeline_prompts(asr_text, video_count=3, evidence_block="", gen_path="grok_only"):
    """基于 ASR 原始口播文本，清洗断句并生成多视频口播文案及对应的 Comfy/Grok 分镜提示词套件。

    evidence_block: 前置溯源检索到的权威来源依据，注入生成 prompt 让文案有据可依。
    gen_path: 生成路径（辉哥 2026-07-24，路径在生成分镜提示词之前定好）：
        - grok_only   (A) : 生成 comfy 生图 + grok 图生视频运镜提示词（每视频 4 分镜）
        - comfy_grok  (B) : 只生成 text_video 纯文生视频提示词（每视频 4 分镜，绑定口播/锚点）
        - grok_digital_human (C) : 主播实景口播，不生成 AI 分镜提示词（只出口播/标题/话题，节省 token）

    v10.32：整个 ASR 流禁用 LLM sha256 缓存（同 ASR 文本二次跑必须出新内容，避免 3 集同稿）。
    """
    with llm_cache_scope(disabled=True):
        return _generate_asr_pipeline_prompts_impl(asr_text, video_count, evidence_block, gen_path)


def _generate_asr_pipeline_prompts_impl(asr_text, video_count=3, evidence_block="", gen_path="grok_only"):
    import uuid
    # 【自主进化】把历史避雷通则 + 反面 + 正面示例注入
    try:
        from asr_learning import build_prompt_injection
        evo_block = build_prompt_injection()
    except Exception as _evo_ex:
        print(f"[asr_learning] build_prompt_injection 失败: {_evo_ex}")
        evo_block = ""
    # 标点符号规范保底机制
    _cn_punct = set("，。！？；：")
    _en_to_cn = str.maketrans({",": "，", ".": "。", "!": "！", "?": "？", ";": "；", ":": "："})
    
    def _ensure_punct(text):
        if not text:
            return text
        text = text.translate(_en_to_cn)
        punct_count = sum(1 for ch in text if ch in _cn_punct)
        if punct_count >= 4:
            return text
        plain = "".join(ch for ch in text if ch not in _cn_punct).strip()
        if not plain:
            return text
        chunks = []
        cursor = 0
        while cursor < len(plain):
            step = 13 if (len(plain) - cursor) > 20 else (len(plain) - cursor)
            chunks.append(plain[cursor:cursor + step])
            cursor += step
        return "，".join(chunks[:-1]) + ("，" if len(chunks) > 1 else "") + chunks[-1] + "。"

    prompt = (
        (evo_block or "") +
        ((evidence_block + "\n\n") if evidence_block else "") +
        "你是一个顶尖的农业短视频文案清洗与分发专家。\n"
        f"请将以下实时抓取的农业ASR原始口播文本，整理重写并拆分为 {video_count} 个彼此关联但又独立完整的短视频口播脚本（前3秒必须包含留悬念、痛点或利益点的吸睛钩子）。\n"
        f"这 {video_count} 个视频可以分别对应不同的主题角度、或者循序渐进的步骤等，每个视频要有独立的切入角度不能雷同。\n"
        f"【重要】必须严格输出恰好 {video_count} 个视频，不多不少。下面 JSON 示例展示的是 3 个视频的结构，你要按同样的结构输出 {video_count} 个（数量以此为准）。\n"
        f"【重要】每集口播文案字数必须严格控制在 100 至 110 个汉字之间，以确保配音后时长在 30 秒左右，内容要高度精炼、通俗接地气。\n"
        "【实用价值硬约束】每集必须解决一个真实农户/资源方/需求方会关心的具体问题，不能只讲态度、情绪和概念。"
        "如果标题或原文包含“坑、争议、托管、骗局、真假、值不值、该不该、怎么办、避坑”等词，口播必须同时包含："
        "①争议点原因，②判断方法或核验标准，③至少2条避坑清单/操作建议。"
        "例如土地托管类，必须说明合同边界、投入谁出、收益怎么算、验收看什么、退出怎么约定中的至少3项。\n"
        "【可核验三要素·每集必须齐备】每集口播必须同时包含以下 4 类硬信息，缺一不可（对应质量评分 10 维扣分点）：\n"
        "1. 至少 1 个可核验数字：面积/亩数/金额/单价/天数/比例/用量/间隔（如“30亩”“每亩每年600元”“48小时”“三成”）。禁止空泛说“价格不高、面积不小”。\n"
        "2. 明确地区、作物或适用对象：写明地级市/县/乡镇/村（如“成都周边”“眉山”“四川丘陵地区”），或具体作物（“大棚番茄”“水稻”），或适用人群（“种植大户”“想找地的新农人”）。禁止全篇无地域、无对象。\n"
        "3. 来源或现场证据：引用主管部门/正式渠道（“自然资源所”“农业农村局”“农技站”“当地正式通知”“登记证”“书面合同”），或现场动作（“现场核验”“实地看”“查了公示”）至少 1 处。禁止全是听说/概念。\n"
        "4. 时间或适用口径：注明“本周”“当前”“今年”“现行”“雨季前”“签字前”等时效词至少 1 处，或明确“各地口径不同，先问当地”。\n"
        "5. 每集至少包含 2 个动作词（先/查看/核对/确认/记录/测量/询问/列出/写明），并避免“这类、有关、相关、情况、项目”等模糊词堆砌（全文累计不超过 2 次）。\n"
        "6. 禁用不可核验承诺句：“我敢推、一趟一趟跑出来、本周登记、立刻有数、当场见分晓、保证赚钱、稳赚不赔”等一律不得出现。\n"
        "【标点硬约束·仅限字符串内容】voiceover_text 与 title 内部必须用中文标点断句："
        "每 8~18 个汉字出现一个「，」或「。」，全文至少 6 处中文标点；感叹用「！」，疑问用「？」。"
        "字符串内容内严禁英文 , . ? !。\n"
        "【JSON 结构硬约束】JSON 键名、冒号、逗号、方括号、花括号必须全部使用英文半角 "
        "(: , [ ] { } \")，禁止把 JSON 结构写成中文全角（：，）。\n"
        "同时，为每个视频取一个吸睛的标题，以及提供3-5个视频话题（以 # 开头）。\n\n"
        "请严格按照以下 JSON 格式输出，不要有任何 markdown 标记或解释文字：\n"
        "{\n"
        "  \"videos\": [\n"
        "    {\n"
        "      \"id\": 1,\n"
        "      \"title\": \"视频1标题\",\n"
        "      \"voiceover_text\": \"视频1口播文案，句子之间用中文逗号句号分隔。\",\n"
        "      \"hashtags\": [\"#话题1\", \"#话题2\"]\n"
        "    },\n"
        "    {\n"
        "      \"id\": 2,\n"
        "      \"title\": \"视频2标题\",\n"
        "      \"voiceover_text\": \"视频2口播文案，句子之间用中文逗号句号分隔。\",\n"
        "      \"hashtags\": [\"#话题1\", \"#话题3\"]\n"
        "    },\n"
        "    {\n"
        "      \"id\": 3,\n"
        "      \"title\": \"视频3标题\",\n"
        "      \"voiceover_text\": \"视频3口播文案，句子之间用中文逗号句号分隔。\",\n"
        "      \"hashtags\": [\"#话题1\", \"#话题4\"]\n"
        "    }\n"
        "  ]\n"
        "}\n\n"
        f"原始ASR文本：\n{asr_text}"
    )

    def _normalize_asr_script_json(raw: str):
        """解析 LLM 口播 JSON：兼容代码块、全角结构标点、尾逗号、损坏的 hashtag 引号。

        关键：只在引号外把全角 ：，［］｛｝ 换成半角，避免误伤 voiceover 内的中文逗号。
        """
        text = str(raw or "").strip()
        if not text:
            return None
        text = re.sub(r"```(?:json)?", "", text, flags=re.I).replace("```", "").strip()
        if not text.startswith("{"):
            m = re.search(r"\{[\s\S]*\}", text)
            if m:
                text = m.group(0)

        def _fix_hashtag_quotes(s: str) -> str:
            # 半角/全角逗号后缺左引号： , #话题" 或 ， #话题" → , "#话题"
            return re.sub(
                r'([\[,，]\s*)#([^"\],\s，][^"\],，]*)(")',
                r'\1"#\2\3',
                s,
            )

        def _outside_strings_map(s: str) -> str:
            """引号外：全角结构符→半角。引号内中文逗号/句号原样保留。"""
            out = []
            in_str = False
            esc = False
            fw_map = {
                "：": ":", "，": ",", "［": "[", "］": "]", "｛": "{", "｝": "}",
                "\u3000": " ",
            }
            i = 0
            while i < len(s):
                ch = s[i]
                if in_str:
                    out.append(ch)
                    if esc:
                        esc = False
                    elif ch == "\\":
                        esc = True
                    elif ch == '"':
                        in_str = False
                    i += 1
                    continue
                if ch == '"':
                    in_str = True
                    out.append('"')
                    i += 1
                    continue
                if ch in ("“", "”"):
                    in_str = True
                    out.append('"')
                    i += 1
                    continue
                out.append(fw_map.get(ch, ch))
                i += 1
            return "".join(out)

        def _strip_trailing_commas(s: str) -> str:
            return re.sub(r",\s*([}\]])", r"\1", s)

        # 必须先修 hashtag 残缺引号，再做引号外结构符映射
        # （否则残缺 " 会让扫描器误入字符串，全角逗号无法被替换）
        pre = _fix_hashtag_quotes(text)
        mapped = _outside_strings_map(pre)
        candidates = [
            text,
            pre,
            mapped,
            _strip_trailing_commas(mapped),
            _strip_trailing_commas(_outside_strings_map(text)),
            _fix_hashtag_quotes(_strip_trailing_commas(mapped)),
        ]

        seen = set()
        for cand in candidates:
            if not cand or cand in seen:
                continue
            seen.add(cand)
            try:
                parsed = json.loads(cand)
            except Exception:
                continue
            if isinstance(parsed, dict) and isinstance(parsed.get("videos"), list):
                return parsed
            if isinstance(parsed, list):
                return {"videos": parsed}
        return None

    def _sanitize_hashtags(tags):
        out = []
        if not isinstance(tags, list):
            tags = [tags] if tags else []
        for t in tags:
            s = str(t or "").strip().replace("“", "").replace("”", "").replace('"', "")
            if not s:
                continue
            if not s.startswith("#"):
                s = "#" + s
            # 去空白与残缺引号
            s = re.sub(r"\s+", "", s)
            if s not in out:
                out.append(s)
        return out[:5] or ["#三农"]

    llm_res = call_writing(prompt, clean=False, max_tokens=8192, json_mode=True) or ""
    meta = _normalize_asr_script_json(llm_res)
    if not meta:
        print(f"[ASR pipeline] 口播 JSON 解析失败，走兜底。raw_head={llm_res[:180]!r}", flush=True)
        meta = {
            "videos": [
                {
                    "id": i + 1,
                    "title": f"农业干货分享 第{i+1}集",
                    "voiceover_text": llm_res or asr_text,
                    "hashtags": ["#三农", "#农业技术"]
                } for i in range(video_count)
            ]
        }
    
    videos = meta.get("videos", [])
    # 只保留 dict 项
    videos = [v for v in videos if isinstance(v, dict)]
    while len(videos) < video_count:
        videos.append({
            "id": len(videos) + 1,
            "title": f"农业干货分享 第{len(videos)+1}集",
            "voiceover_text": asr_text,
            "hashtags": ["#三农"]
        })
    videos = videos[:video_count]

    for i, _v in enumerate(videos):
        _v["id"] = int(_v.get("id") or (i + 1))
        _v["title"] = str(_v.get("title") or f"农业干货分享 第{i+1}集").strip()
        _v["voiceover_text"] = _ensure_punct(str(_v.get("voiceover_text", "")))
        _v["hashtags"] = _sanitize_hashtags(_v.get("hashtags"))

    def _force_rewrite_voiceover(title, old_text, issues):
        """当审证 reject 但 revised 与原文相同/为空时，强制 LLM 重写一次。
        避免审证空转导致三轮全 reject。"""
        issue_str = "；".join([str(x) for x in (issues or [])][:6]) or "存在真实性/科学性/合规问题"
        prompt = (
            "下面这段短视频口播文案已被审核判定为 reject，问题清单如下：\n"
            f"【问题】{issue_str}\n\n"
            f"【原文案】{old_text}\n\n"
            "请你严格按以下规则完成一次真正的重写，禁止照抄原文：\n"
            "1. 针对上述问题逐一修正（真实性/科学性/合规性）。\n"
            "2. 若涉及未来年份的政策数字，改为『今年/现行政策』并去除具体条款细节。\n"
            "3. 严禁绝对化用词（最好/第一/直接白等/包治/绝对/年入百万）与导流词（加V/加微信/公众号/QQ）。\n"
            "4. 保留原钩子结构、开头问句可保留。\n"
            "5. 字数 100-110 汉字，中文标点每 8-18 字一个逗号或句号。\n"
            "6. 重写后的文案必须与原文有明显文字差异（至少 30% 用词不同），禁止返回原文。\n\n"
            "严格只输出一行 JSON，不要 markdown、不要解释：\n"
            '{"rewritten": "重写后的口播文案，100-110汉字"}\n'
        )
        raw = call_writing(prompt, clean=False, max_tokens=4096, json_mode=True) or ""
        try:
            cleaned = raw.strip().replace("```json", "").replace("```", "").strip()
            j = json.loads(cleaned)
            new_text = str(j.get("rewritten") or "").strip()
            if new_text and new_text != old_text:
                import fact_span
                return fact_span.grounded_replacement(new_text, f"{title}\n{old_text}")
        except Exception:
            pass
        return ""

    def _verify_and_rewrite_before_prompts(items, max_rounds=3):
        """Run ASR truth/science review before visual prompts are generated."""
        history = []
        final_results = []
        for round_idx in range(1, max_rounds + 1):
            final_results = verify_asr_scripts(items)
            summary = {
                "round": round_idx,
                "total": len(final_results),
                "pass": sum(1 for r in final_results if r.get("verdict") == "pass"),
                "warn": sum(1 for r in final_results if r.get("verdict") == "warn"),
                "reject": sum(1 for r in final_results if r.get("verdict") == "reject"),
            }
            history.append(summary)
            print(
                f"[ASR pipeline · 内部审证] 第 {round_idx}/{max_rounds} 轮 "
                f"pass={summary['pass']} warn={summary['warn']} reject={summary['reject']}",
                flush=True,
            )
            changed = False
            forced = 0
            by_id = {r.get("id"): r for r in final_results}
            for item in items:
                r = by_id.get(item.get("id"))
                if not r or r.get("verdict") != "reject" or r.get("model_unavailable"):
                    continue
                revised = str((r or {}).get("revised_voiceover") or "").strip()
                old_text = str(item.get("voiceover_text") or "")
                import fact_span
                revised = fact_span.grounded_replacement(
                    revised, f"{item.get('title') or ''}\n{old_text}"
                )
                # 正常路径：审证 LLM 给出了真修订，且亩数金额电话法条都在底稿里
                if revised and revised != old_text:
                    item["voiceover_text"] = _ensure_punct(revised)
                    changed = True
                    continue
                # 兰底：审证 reject 但 revised 空或与原文一致 → 强制重写一次
                if round_idx < max_rounds:
                    forced_text = _force_rewrite_voiceover(
                        item.get("title", ""), old_text, r.get("issues") or []
                    )
                    if forced_text:
                        item["voiceover_text"] = _ensure_punct(forced_text)
                        changed = True
                        forced += 1
            if forced:
                print(
                    f"[ASR pipeline · 内部审证] 第 {round_idx} 轮触发强制重写 {forced} 集",
                    flush=True,
                )
            rejected = [r for r in final_results if r.get("verdict") == "reject"]
            if not rejected:
                break
            if rejected and not changed:
                print("[ASR pipeline · 内部审证] reject 无可用修订版，继续完成剩余审证轮次", flush=True)
        return final_results, history

    verifications, verification_history = _verify_and_rewrite_before_prompts(videos, max_rounds=3)
    final_rejects = [r for r in verifications if r.get("verdict") == "reject"]
    if final_rejects:
        return {
            "success": False,
            "error": f"内部 3 轮真实性&科学性审证后仍有 {len(final_rejects)} 集 reject，已停止输出文案，请人工改稿。",
            "data": {
                "videos": videos,
                "verifications": verifications,
                "verification_history": verification_history,
                "verification_summary": {
                    "total": len(verifications),
                    "pass": sum(1 for r in verifications if r.get("verdict") == "pass"),
                    "warn": sum(1 for r in verifications if r.get("verdict") == "warn"),
                    "reject": len(final_rejects),
                },
            },
        }

    # ============================================================
    # 🛤️ 路径 C（主播实景口播）：不生成 AI 分镜提示词
    # C 用真实场地图 + 主播三视图 + 口播文案直接生成实景介绍视频，
    # 不需要 comfy/grok/text_video 分镜提示词。这里直接返回口播/标题/话题，节省 token。
    # ============================================================
    if gen_path == "grok_digital_human":
        for _v in videos:
            _v["image_prompts"] = []  # C 路径无分镜提示词
            _v["gen_path"] = gen_path
        job_id = f"asrjob_{int(time.time())}_{uuid.uuid4().hex[:6]}"
        return {
            "success": True,
            "data": {
                "job_id": job_id,
                "videos": videos,
                "gen_path": gen_path,
                "verifications": verifications,
                "verification_summary": {
                    "total": len(verifications),
                    "pass": sum(1 for r in verifications if r.get("verdict") == "pass"),
                    "warn": sum(1 for r in verifications if r.get("verdict") == "warn"),
                    "reject": sum(1 for r in verifications if r.get("verdict") == "reject"),
                },
                "verification_history": verification_history,
                "internal_verification_rounds": len(verification_history),
            }
        }

    # ============================================================
    # 【P0 优化】锚点抽取阶段：每个视频先从口播文案里抽 4 个 visual_anchor
    # 目的：把"文案"作为分镜生成的强约束，杜绝词库压倒文案的飘题现象（A/B 路径都需要）
    # ============================================================
    def _extract_anchors(vtext, vid, title="", hashtags=None):
        title = str(title or "").strip()
        tags = hashtags if isinstance(hashtags, list) else []
        tag_str = " ".join(str(t) for t in tags[:6])
        anchor_prompt = (
            "你是短视频「文案→画面」锚点抽取专家。任务：把标题+口播拆成 4 个【彼此不同、可拍成图】的具体场景锚点。\n\n"
            "【最高目标】\n"
            "最终生成的图片提示词必须让人一眼看出「这是这句口播在讲的事」，\n"
            "禁止抽成「田园/干部/丰收/大棚」这种换任何文案都通用的空泛锚点。\n\n"
            "【硬约束】\n"
            "1. 每个锚点必须绑定口播里【实际出现的】具体名词：作物/地块类型/证件合同/金额数字/操作动作/人物身份/地点/设备。\n"
            "   禁止编造文案没提到的省份、民族、作物、设备、政策场景。\n"
            "2. 4 个锚点必须互不重复：主语/道具/动作至少有 2 项不同；禁止 4 个都是「农田/大棚/农户」同类空镜。\n"
            "3. sentence 必须是口播原句（或原句截断），禁止意译成空泛概括。\n"
            "4. anchor 写 12–28 字【可拍摄】描述：谁/什么物 + 在哪 + 在做什么 + 能看见的细节，\n"
            "   例如「双流彭镇苗圃地里 30 亩规整苗床+水泥路」而不是「农业场景」。\n"
            "5. props：列出本镜必须入画的 2–5 个具体可视物件（来自 sentence，禁止空想）。\n"
            "6. must_show_keywords：3–6 个必须出现在最终生图 prompt 里的词（从标题/口播原词摘）。\n"
            "7. 景别由文案决定：环境规模→远景；人物动作→中景；证件/数字/作物细节→特写；交流办事→互动。【黄金第1镜铁律】：第1个锚点（对应前3秒黄金钩子）必须优先选择高冲击力动作、近距离特写或鲜明反差（如手部动作、工具测量、果蔬掰开、账单对比），严禁使用静态平淡远景！\n"
            "8. 文案有具体数字时，至少 1 个锚点把数字落到「看得见的物件」（合同页/秤盘/明细单/地块标牌等），key_number 填数字原文。"
            "但若数字是金额/面额/现金/补贴（如「10元」「返几块」），key_number 仍填原文，锚点用「手持一叠现金」「保单封面」等，且不得要求把面额清晰渲染到钞票上（AI 画钞票面值会乱标）。\n"
            "9. 标题里的地域/产业/痛点词必须至少进入 1 个锚点的 must_show_keywords。\n\n"
            "【输出严格 JSON】\n"
            '{"anchors": [\n'
            '  {"sentence":"口播原句","anchor":"可拍摄的具体锚点","shot_type":"远景/中景/特写/互动",'
            '"key_number":"","props":["物件1","物件2"],"must_show_keywords":["词1","词2","词3"]},\n'
            '  ...共 4 条\n'
            "]}\n\n"
            f"【标题】{title or '（无）'}\n"
            f"【话题】{tag_str or '（无）'}\n"
            f"【口播文案·视频{vid}】\n{vtext}"
        )
        try:
            raw = call_writing(anchor_prompt, clean=False, max_tokens=4096, json_mode=True) or ""
            s = raw.strip().replace("```json", "").replace("```", "").strip()
            if not s.startswith("{"):
                _f, _l = s.find("{"), s.rfind("}")
                if _f >= 0 and _l > _f:
                    s = s[_f:_l + 1]
            data = json.loads(s)
            anchors = data.get("anchors", [])
            while len(anchors) < 4:
                anchors.append({
                    "sentence": vtext[:40],
                    "anchor": f"口播要点{len(anchors)+1}",
                    "shot_type": "中景",
                    "key_number": "",
                    "props": [],
                    "must_show_keywords": [w for w in re.findall(r"[\u4e00-\u9fff]{2,6}", title + vtext)[:4]],
                })
            # 规范化字段
            cleaned = []
            for i, a in enumerate(anchors[:4]):
                if not isinstance(a, dict):
                    a = {}
                props = a.get("props") if isinstance(a.get("props"), list) else []
                kws = a.get("must_show_keywords") if isinstance(a.get("must_show_keywords"), list) else []
                cleaned.append({
                    "sentence": str(a.get("sentence") or vtext[:40]).strip(),
                    "anchor": str(a.get("anchor") or f"口播要点{i+1}").strip(),
                    "shot_type": str(a.get("shot_type") or "中景").strip(),
                    "key_number": str(a.get("key_number") or "").strip(),
                    "props": [str(p).strip() for p in props if str(p).strip()][:6],
                    "must_show_keywords": [str(k).strip() for k in kws if str(k).strip()][:8],
                })
            return cleaned
        except Exception as e:
            print(f"[ASR pipeline · 锚点阶段] 视频{vid} 抽取失败: {e}，走兜底", flush=True)
            # 按句号/逗号切 4 段做兜底，尽量不落到完全空泛
            parts = re.split(r"[，。！？；]", vtext)
            parts = [p.strip() for p in parts if p and p.strip()]
            while len(parts) < 4:
                parts.append(vtext[:28] or f"口播要点{len(parts)+1}")
            kws0 = [w for w in re.findall(r"[\u4e00-\u9fff]{2,8}", title)][:4]
            return [{
                "sentence": parts[i][:50],
                "anchor": parts[i][:22],
                "shot_type": ["远景", "中景", "特写", "互动"][i % 4],
                "key_number": "",
                "props": [],
                "must_show_keywords": kws0 or [parts[i][:4]],
            } for i in range(4)]

    print(f"[ASR pipeline · 锚点阶段] 开始为 {video_count} 个视频抽取 visual_anchor（绑定标题+口播）", flush=True)
    all_anchors = []
    for _idx, _v in enumerate(videos):
        anchors = _extract_anchors(
            _v["voiceover_text"],
            _idx + 1,
            title=_v.get("title", ""),
            hashtags=_v.get("hashtags"),
        )
        all_anchors.append(anchors)
        _v["visual_anchors"] = anchors
        print(
            f"[ASR pipeline · 锚点阶段] 视频{_idx+1}「{_v.get('title','')[:20]}」锚点: "
            f"{[a.get('anchor','') for a in anchors]}",
            flush=True,
        )

    # ============================================================
    # 🛤️ 路径 B（Grok 直接文生视频）：直接生成 3 段纯文生视频提示词
    # 辉哥 2026-07-24：B 路径不生图、不复用图片提示词，直接给 grok --mode text_video 用的完整场景提示词。
    # 每段严格锚定本镜口播原句（sentence/anchor/props），对齐今日编排 _grok_text_video_prompt 的写实约定。
    # 确定性构建（不走 JSON 大模型解析），零解析风险。
    # ============================================================
    if gen_path == "comfy_grok":
        try:
            B_SEG = max(1, min(int(os.getenv("ASR_B_TEXT_VIDEO_SEGMENTS", "3")), 4))
        except Exception:
            B_SEG = 3

        def _build_text_video_prompt(anchor, title="", topic=""):
            """构造 B 路径纯文生视频提示词（无参考图，自带完整画面+动作+写实约束）。

            辉哥硬要求：提示词里严禁出现口播原句/「这句口播」字样（生图/生视频模型会把这些字直接画进画面变乱码）。
            画面主体用锚点的【可拍摄画面描述】(anchor 字段)，不用口播原句(sentence)。sentence 只用于内部 money_guard 判断。
            """
            shot = (anchor or {}).get("shot_type") or "中景"
            # 主体优先用可拍摄锚点描述；锚点为空才回退到标题/选题，绝不回退到口播原句
            subj = (anchor or {}).get("anchor") or title or topic or "农业场景"
            sentence = str((anchor or {}).get("sentence") or "").strip()  # 仅用于 money_guard 判断，不写进 prompt
            props = (anchor or {}).get("props") or []
            kws = [str(k).strip() for k in ((anchor or {}).get("must_show_keywords") or []) if str(k).strip()]
            key_num = (anchor or {}).get("key_number") or ""
            prop_str = "、".join([str(p) for p in props if str(p).strip()][:4])
            kw_str = "、".join(kws[:5])
            money_guard = ""
            if key_num or any(w in f"{subj}{sentence}" for w in ("钱", "元", "补贴", "金额", "费", "款", "现金", "钞", "面额")):
                money_guard = "；画面若含钞票现金票据证件合同，其上文字数字一律虚焦斜侧或遮挡到不可辨识，绝不渲染任何具体面额编号"
            scene = (
                f"9:16竖屏真实电影级纪录片摄影，真人实拍质感，{shot}，自然光。"
                f"画面主体是「{subj}」，占画面65%-80%"
                + (f"，画面出现道具：{prop_str}" if prop_str else "")
                + (f"，必须体现关键词：{kw_str}" if kw_str else "")
                + "。"
                "【场景再现·非文字】用真实场景实物动作把意思演出来，严禁靠画面里的大字标语字幕文案牌艺术字表达含义；"
                "只呈现画面主体明确提到的对象动作环境，严禁补入没讲的作物设备地貌人物身份或无关三农空镜。"
                "【客观真实】场景比例光影季节农事时序符合客观规律与生活常识，农具作物用法正确、人物大小比例真实。"
                "【自然相机运动】镜头做缓慢自然的推拉/横移/摇镜（幅度轻柔不炫技、不甩不抖不快切），"
                "配合主体有机运动，让画面一眼可见是流畅生动的动态视频。"
                "【自然动作·无AI味】主体做肉眼明显、贯穿全程的自然运动——"
                "人物则松弛自然地说话点头眨眼、手势持续摆动、衣角发丝随风飘动，表情真实不做作，"
                "杜绝僵硬摆拍假笑面部扭曲多指克隆脸塑料肤质；"
                "静物则靠环境活起来（光影游移、丁达尔光束缓慢扫过、尘埃漂浮、水面波光、边缘被风吹动，至少两种叠加）。"
                "整段一眼可见是自然生动的动态视频而非静止画面。"
                "无清晰可辨识或乱码文字，文字载体保留真实排版纹理并虚焦，无字幕无水印无logo，透视符合物理规律，"
                "杜绝一切动画卡通3D插画游戏CG与AI塑料感"
                + money_guard
            )
            try:
                scene = enforce_cement_road(scene)
            except Exception:
                pass
            return f"TextVideo: {normalize_visual_prompt(scene)}"

        for _idx, _v in enumerate(videos):
            anchors = all_anchors[_idx] if _idx < len(all_anchors) else []
            title = _v.get("title", "")
            topic = _v.get("title", "")
            segs = []
            for _si in range(B_SEG):
                anchor = anchors[_si] if _si < len(anchors) else {
                    "sentence": _v.get("voiceover_text", ""), "anchor": title or f"农业场景{_si+1}",
                    "shot_type": "中景", "props": [], "must_show_keywords": [],
                }
                segs.append(_build_text_video_prompt(anchor, title=title, topic=topic))
            _v["image_prompts"] = segs
            _v["gen_path"] = gen_path
            print(f"[ASR pipeline · B路径] 视频{_idx+1} 生成 {len(segs)} 段纯文生视频提示词", flush=True)

        job_id = f"asrjob_{int(time.time())}_{uuid.uuid4().hex[:6]}"
        return {
            "success": True,
            "data": {
                "job_id": job_id,
                "videos": videos,
                "gen_path": gen_path,
                "verifications": verifications,
                "verification_summary": {
                    "total": len(verifications),
                    "pass": sum(1 for r in verifications if r.get("verdict") == "pass"),
                    "warn": sum(1 for r in verifications if r.get("verdict") == "warn"),
                    "reject": sum(1 for r in verifications if r.get("verdict") == "reject"),
                },
                "verification_history": verification_history,
                "internal_verification_rounds": len(verification_history),
            }
        }

    def _build_dynamic_neg(all_voiceovers):
        combined = " ".join(all_voiceovers)
        dynamic_neg_terms = []

        # ============================================================
        # 【地域智能识别】先判断文案讲的是哪个大区，决定屏蔽策略
        # ============================================================
        # 华北平原关键词（河南/山东/河北/皖北/苏北等）
        huabei_keywords = ["河南", "山东", "河北", "皖北", "苏北", "华北", "中原", "黄淮",
                           "郑州", "开封", "洛阳", "商丘", "周口", "驻马店", "南阳", "信阳",
                           "济南", "青岛", "潍坊", "菏泽", "石家庄", "邯郸", "保定", "沧州"]
        # 江南水乡关键词
        jiangnan_keywords = ["江浙", "苏南", "浙江", "江苏", "杭州", "苏州", "无锡", "南京",
                             "水乡", "江南", "太湖", "湖州", "嘉兴", "绍兴"]
        # 西北关键词
        xibei_keywords = ["新疆", "甘肃", "宁夏", "陕西", "西北", "戈壁", "沙漠", "绿洲"]
        # 东北关键词
        dongbei_keywords = ["东北", "黑龙江", "吉林", "辽宁", "北大荒", "东北平原"]
        # 内蒙关键词
        neimeng_keywords = ["内蒙", "草原", "牧区", "呼伦贝尔"]
        # 四川丘陵关键词
        chuan_hilly_keywords = ["丘陵", "山区", "浅丘", "山地", "梯田", "川东", "川南", "川北",
                                "达州", "南充", "广安", "宜宾", "自贡", "泸州"]
        chuan_plateau_keywords = ["高原", "藏", "羌", "阿坝", "甘孜", "凉山"]

        is_huabei = any(k in combined for k in huabei_keywords)
        is_jiangnan = any(k in combined for k in jiangnan_keywords)
        is_xibei = any(k in combined for k in xibei_keywords)
        is_dongbei = any(k in combined for k in dongbei_keywords)
        is_neimeng = any(k in combined for k in neimeng_keywords)
        is_chuan_hilly = any(k in combined for k in chuan_hilly_keywords)
        is_chuan_plateau = any(k in combined for k in chuan_plateau_keywords)
        # 只有当文案没提到任何具体地域时，才启用"默认成都平原"屏蔽
        is_default_chengdu = not any([is_huabei, is_jiangnan, is_xibei, is_dongbei,
                                       is_neimeng, is_chuan_hilly, is_chuan_plateau])

        # 只有默认成都平原场景才屏蔽丘陵/华北/江南等
        if is_default_chengdu:
            dynamic_neg_terms.extend(["丘陵地貌", "浅丘馒头山", "梯田", "山谷", "山峦起伏",
                                      "吊脚楼", "山脚村寨", "陡坡", "深沟",
                                      "碉楼", "青稞", "高原牧场"])

        # ============================================================
        # 【产业元素屏蔽】文案讲什么产业就画什么，其他产业屏蔽
        # 但如果文案讲的是"通货/农产品/瓜果"等泛用词，不应屏蔽配套元素
        # ============================================================
        # 只有产业关键词非常明确时才屏蔽其他产业
        drift_map = {
            "无人机": ["无人机特写", "植保机", "螺旋桨"],
            "直播": ["直播支架", "补光灯"],
            "苗": ["苗绣", "银饰", "芦笙"],
            "彝": ["彝寨", "红砂岩墙", "火把节"],
            "藏": ["藏碉楼"],
            "侗": ["鼓楼", "风雨桥"],
        }
        # 明确的强产业关键词才做屏蔽，泛用词（如"农产品/通货/水果"）不触发
        strong_industry_map = {
            "茶": ["茶园", "采茶篓"],
            "柑橘": ["柑橘园", "脐橙"],
            "水稻": ["水稻田", "稻穗"],
            "油菜": ["油菜花海"],
            "腊肉": ["熏架"],
        }
        for keyword, drift_terms in drift_map.items():
            if keyword not in combined:
                dynamic_neg_terms.extend(drift_terms)
        # 只有当文案明确讲另一种主产业时，才屏蔽当前主产业
        # （防止讲西瓜时屏蔽柑橘/水稻等无关但常见的配套画面）
        # → 这里保守：只屏蔽 drift_map 里的强 IP 视觉符号
        # strong_industry_map 里的作物默认允许出现，除非用户在文案里明确排斥

        # 去重保序
        seen = set()
        deduped = []
        for t in dynamic_neg_terms:
            if t not in seen:
                seen.add(t)
                deduped.append(t)

        # 返回时携带地域识别结果，供调用方判断是否要动态调整 COMFY_NEG 基础词
        return "，".join(deduped), {
            "is_huabei": is_huabei, "is_jiangnan": is_jiangnan, "is_xibei": is_xibei,
            "is_dongbei": is_dongbei, "is_neimeng": is_neimeng,
            "is_chuan_hilly": is_chuan_hilly, "is_chuan_plateau": is_chuan_plateau,
            "is_default_chengdu": is_default_chengdu,
        }

    dynamic_neg, geo_flags = _build_dynamic_neg([v["voiceover_text"] for v in videos])
    print(f"[ASR pipeline · 地域识别] {geo_flags}", flush=True)
    print(f"[ASR pipeline · 动态Neg] 长度 {len(dynamic_neg)} 字符", flush=True)

    # ============================================================
    # 【P0+P1+P3 优化】分镜阶段：词库降级为候选池，文案+锚点为强约束
    # ============================================================
    anchors_summary = "\n\n".join([
        f"===== 视频{_i+1} =====\n"
        f"标题: {videos[_i].get('title', '')}\n"
        f"话题: {' '.join(videos[_i].get('hashtags') or [])}\n"
        f"口播全文:\n{videos[_i]['voiceover_text']}\n"
        f"4 个 visual_anchor（分镜必须 1:1 绑定，顺序不可打乱）:\n" +
        "\n".join([
            f"  分镜{_j+1}[{a.get('shot_type','')}]\n"
            f"    原句: {a.get('sentence','')[:60]}\n"
            f"    锚点: {a.get('anchor','')}\n"
            f"    必入画道具 props: {', '.join(a.get('props') or []) or '（从原句自取）'}\n"
            f"    必须写入 comfy 的关键词: {', '.join(a.get('must_show_keywords') or []) or '（从标题/原句摘）'}"
            + (f"\n    关键数字 key_number: {a.get('key_number')}" if a.get('key_number') else "")
            for _j, a in enumerate(all_anchors[_i])
        ])
        for _i in range(video_count)
    ])

    prompt2 = (
        "【输出格式 · 只许 JSON】\n"
        "每个分镜对象有三个字段：comfy（生图正向）、grok（图生视频运镜）、text_video（纯文生视频完整场景）。\n"
        "严禁 pipe 字符串，严禁 comfy_neg / grok_neg（反向词后端补齐）。\n"
        "【🔴 JSON 合法性硬约束（违反=整份作废）】字段值里【只能用中文全角引号「」或不用引号】来强调，\n"
        "  严禁在字段值内部使用英文直引号 \" 或单引号 ' 或反斜杠 \\；每个字段值写成一整行，中间不要换行。\n"
        "  这样保证整份 JSON 能被 json.loads 直接解析。\n"
        "结构：\n"
        "{\n"
        "  \"video_1_prompts\": [ {\"comfy\":\"...\",\"grok\":\"...\",\"text_video\":\"...\"}, ...共4条 ],\n"
        f"  ... 共 video_1 到 video_{video_count}\n"
        "}\n"
        "\n"
        "【⚠️ 示例仅示意字段结构，禁止照抄示例场景！】\n"
        "错误：看到下面就输出「成都平原/干部平板/脐橙/便民大厅」——那是旧版污染示例，已作废。\n"
        "正确：comfy 内容必须来自本请求末尾【标题+口播+锚点】，每条都能对回一句口播。\n"
        "结构示意（内容请换成你的锚点）：\n"
        "{\"video_1_prompts\":[{\"comfy\":\"9:16竖屏真实摄影，[景别]，[从本镜原句抽出的具体主体+地点+动作+props]，"
        "浅景深/深景深按景别写，画面主体：xxx占画面70%，无清晰可辨识或乱码文字；文字载体保留真实排版纹理并虚焦；无字幕无水印无logo\\\",\\\"grok\\\":\\\"动画化这张照片：[对主体做肉眼明显、持续贯穿全程的自然运动；活物写有机动作，死物写光影游移/尘埃漂浮/边缘被风吹动等环境运动，相机不动]\\\",\\\"text_video\\\":\\\"[纯文生视频：把本镜口播场景写成可直接文本生成的10秒动态视频——主体+地点+正在发生的明显动作+机位固定+真实电影级纪录片写实质感，不要写动画化这张照片，因为没有参考图]\\\"}]}\n"
        "\n"
        "【text_video 字段写作要求（B 路径 · 纯文生视频专用）】\n"
        "1. text_video 是给\"没有参考图、直接文本→视频\"的模型用的，必须自带完整画面信息：主体是谁/什么、在哪、正在做什么明显动作、景别、光位。\n"
        "2. 必须与本镜 comfy 描述【同一件事同一主体】，绑定同一句口播，禁止另起炉灶换主体。\n"
        "3. 机位固定不动（fixed camera），只有主体/环境在动；动作要肉眼明显、贯穿10秒，不是呼吸级微动。\n"
        "4. 写实硬约束：真人实拍/真实电影级纪录片质感，杜绝动画卡通3D插画AI塑料感；钞票证件合同文字数字一律虚焦不可辨识。\n"
        "5. 禁止出现\"动画化这张照片\"\"这张图\"等图生视频措辞（B路径没有静态图）。\n"
        "\n"
        f"你是农业短视频视觉总监。为 {video_count} 个视频各写 4 条分镜提示词（共 {video_count * 4} 条）。\n"
        "目标：同一份提示词丢进不同生图模型，出来的图主题仍应一眼对应「这句口播」，而不是换成另一套通用三农网红模板。\n"
        "\n"
        "【🔴 P0 · 标题+口播绑定（违反=不合格）】\n"
        "1. 分镜 i 必须绑定 visual_anchor[i]：原句 sentence + 锚点 anchor + props + must_show_keywords 全部服务本镜。\n"
        "2. comfy 字符串里【必须显式出现】本镜 must_show_keywords 中至少 2 个词（原词写入，禁止同义空泛替换成「田间/农户/农业场景」）。\n"
        "3. comfy 里【必须能看出】对应原句在讲什么：把原句所讲的具体主体/动作/场景直接转成【画面描述】，"
        "严禁在提示词里出现「对应口播」字样，也严禁照抄口播原句文字进提示词（生图模型会把这些字直接画进画面变成乱码）。\n"
        "4. 标题里的地域/作物/痛点/动作词，至少覆盖进该视频 4 镜中的 2 镜主体。\n"
        "5. 禁止引入标题与口播都没出现的：省份/民族村寨/作物品类/补贴项目/农机型号/网红道具。\n"
        "6. 4 镜之间主体不得雷同：禁止 4 条都是「金黄农田+远山」或「干部+平板」同一套路。\n"
        "7. 不同视频（video_1 vs video_2…）主题必须跟各自标题走，禁止三集共用同一「川西林盘现代化」模板。\n"
        "8. key_number 非空时，数字对应的实物必须是画面主体（合同页/秤/明细/标牌等），禁止只在文字里提数字。"
        "但金额/面额/现金/补贴类数字例外：可出现钞票/保单/明细，但面额与数字必须虚焦、斜侧或遮挡而不可辨识，严禁把具体面值清晰渲染到钞票上。\n"
        "9. grok 只动画化 comfy 已写清的主体，禁止给虚化背景/画外元素加戏。\n"
        "\n"
        "【comfy 写作模板 · 每条按此骨架填「本镜」信息，禁止套默认风景】\n"
        "9:16竖屏真实摄影，{shot_type}，{光位与景深}，\n"
        "画面主体：{anchor+props 具体物}，占画面 65%-80%；\n"
        "{1个地点/环境暗示，仅当口播提到才写}；\n"
        "无人物则写无人物；有人物则写清年龄性别发型服饰各1处且只服务本镜动作；\n"
        "自然光纪实，极简，无清晰可辨识或乱码文字；文字载体保留真实排版纹理并远景、侧拍、遮挡或虚焦，严禁空白载体；无字幕无水印无logo，透视符合物理规律。\n"
        "\n"
        "【🟡 词库降权】不要用地域/四季/民族/政务/生产大词库来「补全」画面。\n"
        "只有口播明确出现的词才允许进 comfy。没有提到就保持简洁，用虚化背景即可。\n"
        "默认禁止强行成都平原/川西林盘/便民大厅/溯源脐橙/无人机同框——除非口播原词出现。\n"
        "\n"
        "【🔴🔴🔴 极简聚焦 · 每镜一件事】\n"
        "**每张图片只有 1 个视觉主体，其他元素全部背景虚化或极简处理。禁止把 3-5 个道具/人物/科技元素堆在同一张图里。**\n"
        "宁可画面简单也不要杂乱堆料。一张图讲一件事，让主体在画面里占 60%-80% 视觉权重。\n"
        "\n"
        "❌ 堆料：多道具/多科技/多口号同框。\n"
        "✅ 正确：主体 = 本镜口播正在讲的那一件事（苗圃苗床/合同页/补贴单/地头通货堆…），其余虚化。\n"
        "\n"
        "【景别】完全服从本镜 shot_type；同景别也允许连续出现。\n"
        "  · 远景：只画口播提到的地貌/地块类型，禁清晰人脸与无关道具。\n"
        "  · 中景：1 人 + 1 个正在做的动作/道具，背景虚化。\n"
        "  · 特写：1 物件/作物细节，无人物。\n"
        "  · 互动：最多 2 人 + 1 共同焦点；两人年龄性别发型服饰必须写清差异。\n"
        "中景/特写/互动必须写浅景深背景虚化；远景写深景深但元素要少。\n"
        "每条 comfy 结尾补：画面主体：…占画面XX%，其他元素虚化处理。\n"
        "\n"
        "【🔴🔴 grok 字段核心原则 · 图生视频连贯性硬约束（辉哥亲定 · 违反直接不合格）】\n"
        "grok 字段是把 comfy 生成的静态图\"动画化\"变成 10 秒短视频。\n"
        "\n"
        "**【最高铁律】grok 只能对 comfy 里【清晰可见的画面主体】做呼吸级微动，\n"
        "**禁止对 comfy 里标注为「虚化/散景/暗示/背景/远处」的元素做任何动画描述**。\n"
        "如果动画化虚化背景，成片会出现\"凭空浮现的元素\"，视觉极其突兀。\n"
        "\n"
        "**【自查步骤 · 写 grok 前必做】**\n"
        "  第 1 步：从 comfy 里找出\"画面主体\"字段声明的核心元素（如「西瓜堆」、「果实」、「干部+平板」）\n"
        "  第 2 步：只对这些清晰主体做微动描述\n"
        "  第 3 步：**禁止**描述 comfy 里带有\"虚化/散景/暗示/背景/远处/模糊\"字样的元素\n"
        "\n"
        "❌ 错误示范（辉哥亲自指出的翻车 case）：\n"
        "   comfy: 「田埂边小山状带泥西瓜堆（主体）+ 田埂远处的模糊瓜叶（虚化背景暗示）」\n"
        "   grok: 「堆顶西瓜滚动半圈，**瓜叶在微风中轻轻晃动**」\n"
        "   ← 瓜叶在图里是虚化的，动画化它会让观众感觉\"这东西从哪冒出来的\"\n"
        "\n"
        "✅ 正确做法（同一 case）：\n"
        "   grok: 「堆顶的一两个西瓜因为轻微重力缓慢滚动半圈，西瓜表面的泥土在光下反光微动」\n"
        "   ← 全部围绕主体\"西瓜\"，不碰虚化背景\n"
        "\n"
        "**【元素引用严格匹配规则】**\n"
        "  · grok 里出现的每一个名词，必须能在 comfy 里找到**非虚化**的对应描述\n"
        "  · 如果 comfy 只写「1 主体 + 虚化背景」，grok 就只能写这 1 个主体的动作\n"
        "  · comfy 里没写\"人物\"，grok 就禁止出现\"一只手/一双手/有人\"\n"
        "  · comfy 里没写\"某道具\"，grok 就禁止提该道具（哪怕逻辑上应该有）\n"
        "\n"
        "**【运镜规则 · 辉哥亲定 2026-07-22 · 分档强化 2026-07-23】**\n"
        "  · 🚫 **禁止一切相机运镜**：不写推、拉、摇、移、缩放（dolly / pan / tilt / zoom / 推进 / 推近 / 拉远 / 放大 / 缩小）。\n"
        "     ← 推拉摇移这类纯相机运动，本地免费 Ken Burns 就能做，不花 grok 额度；grok 额度只用来做本地做不到的\"主体真实有机运动\"。\n"
        "  · 镜头/机位一律保持不动（fixed camera / locked-off shot），只有主体在动。\n"
        "\n"
        "  **【🔴 关键 · 运动幅度必须\"肉眼明显\"，不是呼吸级微动】**\n"
        "  辉哥反馈：部分成片\"跟单张图片播放差不多\"。原因是运动写太弱。grok 视频必须一眼看出是\"动态视频\"而非静图，\n"
        "  运动要\"清晰、持续、贯穿 10 秒\"，但不夸张、不违反物理。按主体类型分两档：\n"
        "\n"
        "  · ✅ 【活物主体】（人物 / 作物 / 水流 / 动物 / 火焰蒸汽）：写【明显可见、持续贯穿全程】的有机运动——\n"
        "     作物在风中\"明显摇曳起伏\"（不是轻微颤动）、水流/蒸汽\"持续流动\"、\n"
        "     人物\"自然眨眼+嘴唇说话微动+缓慢点头+手指持续翻动/手势摆动\"、衣角与发丝\"随风持续飘动\"。\n"
        "  · ✅ 【死物/静态主体】（文件 / 合同 / 证件 / 钞票 / 农产品堆 / 器械 / 招牌）：死物没有自身运动，\n"
        "     **必须靠环境驱动让画面活起来**——写：\"光影/光斑明显游移扫过主体表面、丁达尔光束缓慢移动、\n"
        "     空气中尘埃微粒漂浮闪烁、纸张边缘或布料被微风持续吹动掀起、主体表面反光随光线流动、\n"
        "     浅焦呼吸（焦点在主体上做极缓慢的自然景深呼吸，注意这不是相机推拉）\"。\n"
        "     ← 死物镜头至少写 2 种环境有机运动叠加，确保画面明显是动态的。\n"
        "\n"
        "  · 禁止快速运动、镜头切换、场景切换、时间跳变、天气突变。\n"
        "  · 禁止人物做大幅度动作（大跨步/挥手告别/回头/离开画面）。\n"
        "\n"
        "**【最高铁律】grok 只能对 comfy 里【清晰可见的画面主体】做上述运动，\n"
        "禁止对 comfy 里标注为「虚化/散景/暗示/背景/远处」的元素做任何动画描述。\n"
        "写 grok 前：重读 comfy 主体字段 → 判断主体是活物还是死物 → 按对应档位写明显运动 → 虚化背景一个字都不要写。\n"
        "\n"
        "==================================================================\n"
        f"输出纯 JSON；共 {video_count}×4 条；顺序严格对应下方锚点；没写进锚点的元素禁止入画。\n"
        "自检：遮住标题后，读者是否仍能从 comfy 猜出本集在讲什么？猜不出 = 失败，重写。\n"
        "==================================================================\n\n"
        "===== 【标题 + 口播 + Visual Anchor · 唯一合法素材来源】=====\n"
        + anchors_summary
        + "\n"
    )

    # 【地域基础词库·动态启用】只有当文案没提到对应地域时才屏蔽
    geo_base_neg_parts = []
    if not geo_flags["is_huabei"]:
        geo_base_neg_parts.append("一望无际的华北大平原")
    if not geo_flags["is_jiangnan"]:
        geo_base_neg_parts.append("江南水乡白墙翘檐")
    if not geo_flags["is_neimeng"]:
        geo_base_neg_parts.append("内蒙草原")
    if not geo_flags["is_xibei"]:
        geo_base_neg_parts.append("戈壁沙漠")
    geo_base_neg = "，".join(geo_base_neg_parts)

    COMFY_NEG = ("清晰可辨识或乱码文字，清晰数字，字幕，水印，logo，边框，多余的手指，扭曲的肢体，同质化的网红脸，"
                 "违背重力的物理结构，穿模画面，劣质3D塑料感，"
                 "同框重复人脸，双胞胎脸，克隆脸，复制粘贴人物，多人五官雷同，多人服饰雷同，多人发型雷同，"
                 "破旧农具，脏乱衣衫，肮脏田地，破败土坯房，残垣断壁，塑料袋垃圾，"
                 "泥土路，泥泞小路，坑洼土路，砂石路，石子路，黄泥路，未硬化路面，"
                 "90年代农村刻板印象，怀旧滤镜，过度沧桑苦难的老农面孔，贫困感，泛黄褪色，"
                 "纯赛博未来感科技园，抖音网红过度滤镜，虚假 AI 塑料质感"
                 + ("，" + geo_base_neg if geo_base_neg else "")
                 + ("，" + dynamic_neg if dynamic_neg else ""))
    GROK_NEG = ("变形扭曲，画面模糊，快速闪烁，画质突变，穿模，反物理运动，脸部畸变，手指扭曲，运镜过快，人物瞬移，"
                "镜头突然切换，场景突然切换，画面突变，时间跳变，天气突变，光线突变，"
                "凭空出现的人物，凭空出现的物体，画外元素突然入镜，与原图不符的新元素")

    def _stitch_prompt(comfy_pos, grok_pos, text_video=""):
        comfy_pos = normalize_visual_prompt((comfy_pos or "").strip())
        grok_pos = (grok_pos or "").strip()
        text_video = (text_video or "").strip()

        # 【辉哥硬要求】grok 元素校验：扫描 grok 里出现的名词，如果 comfy 里
        # 只以「虚化/散景/暗示/背景/远处/模糊」形式出现，则从 grok 中剔除对应描述
        # 简易实现：把 comfy 里明确标注为虚化的短语提取出来，如 grok 提到就打警告
        try:
            # 提取 comfy 里"虚化/散景/暗示/背景"上下文里的名词短语
            virtual_ctx_patterns = [
                r"([\u4e00-\u9fa5]{1,6})(?:虚化|散景|暗示|远处的模糊|背景[^，。]*虚化)",
                r"(?:虚化|散景|远处的模糊)[^，。]*?([\u4e00-\u9fa5]{2,6})",
            ]
            virtual_nouns = set()
            for pat in virtual_ctx_patterns:
                for m in re.findall(pat, comfy_pos):
                    if m and len(m) >= 2:
                        virtual_nouns.add(m)

            # 从 grok 里检查这些虚化名词是否被引用做动画描述
            leaked = [n for n in virtual_nouns if n in grok_pos]
            if leaked:
                print(f"[ASR pipeline · Grok 元素校验] ⚠️ 检测到 grok 引用了 comfy 虚化元素: {leaked}，"
                      f"grok 原文: {grok_pos[:100]}", flush=True)
        except Exception as _e:
            pass

        if not comfy_pos.startswith("Image:"):
            comfy_pos = "Image: " + comfy_pos
        if not grok_pos.startswith("Grok_Pos:"):
            if grok_pos.startswith("动画化"):
                grok_pos = "Grok_Pos: " + grok_pos
            else:
                grok_pos = "Grok_Pos: 动画化这张照片：" + grok_pos
        base = f"{comfy_pos} | Image_Neg: {normalize_negative_prompt(COMFY_NEG)} | {grok_pos} | Grok_Neg: {GROK_NEG}"
        # B 路径专用：LLM 直接为纯文生视频写的完整动态场景提示词（不依赖静态图，含主体+动作+运镜+写实约束）
        if text_video:
            text_video = normalize_visual_prompt(text_video)
            base += f" | TextVideo: {text_video}"
        return base

    print(f"[ASR pipeline · 分镜阶段] 调用 Gemini 4，prompt 长度 {len(prompt2)} 字符，视频文案 {video_count} 段", flush=True)
    prompts_res = call_writing(prompt2, clean=False, max_tokens=16384, json_mode=True) or ""
    print(f"[ASR pipeline · 分镜阶段] Gemini 4 返回长度 {len(prompts_res)} 字符", flush=True)
    
    if len(prompts_res) < 100:
        print(f"[ASR pipeline · 分镜阶段] ⚠️ Gemini 4 返回过短。原始返回: {prompts_res!r}", flush=True)
        
    all_video_prompts = [[] for _ in range(video_count)]

    def _regex_recover_prompts(text, vcount):
        """JSON 解析失败时的兜底：用正则逐个抽 comfy/grok/text_video 字段，
        不依赖整体 JSON 合法性（豆包常把中文引号/单引号混进字符串破坏 JSON）。
        返回 {1: [stitched,...], ...}，尽量保住 text_video 不丢。"""
        recovered = {}
        # 按 video_N_prompts 段切块
        for vi in range(1, vcount + 1):
            seg = ""
            m = re.search(rf'"video_{vi}_prompts"\s*:\s*\[(.*?)\](?=\s*(?:,\s*"video_|\}}\s*$|$))', text, re.S)
            if m:
                seg = m.group(1)
            else:
                # 退一步：取该 key 之后到下一个 key 之前
                m2 = re.search(rf'"video_{vi}_prompts"\s*:\s*\[(.*)', text, re.S)
                if m2:
                    seg = m2.group(1)
            if not seg:
                continue
            items = []
            # 逐个 {...} 对象（非贪婪），每个对象里抽三字段
            for obj in re.findall(r'\{.*?\}', seg, re.S):
                def _grab(field):
                    # 抽 "field":"...."，值里允许出现除紧跟 ", " / "," / "}" 之外的字符
                    mm = re.search(rf'"{field}"\s*:\s*"(.*?)"(?=\s*[,\}}])', obj, re.S)
                    return (mm.group(1).replace("\\n", " ").strip() if mm else "")
                comfy = _grab("comfy")
                grok = _grab("grok")
                tv = _grab("text_video")
                if comfy or grok or tv:
                    items.append(_stitch_prompt(comfy, grok, tv))
            if items:
                recovered[vi] = items
        return recovered

    parsed_ok = False
    try:
        clean_prompts_str = prompts_res.strip().replace("```json", "").replace("```", "").strip()
        if not clean_prompts_str.startswith("{"):
            _first = clean_prompts_str.find("{")
            _last = clean_prompts_str.rfind("}")
            if _first >= 0 and _last > _first:
                clean_prompts_str = clean_prompts_str[_first:_last + 1]
                print(f"[ASR pipeline · 分镜阶段] 自动修剪了 JSON 首尾解释字符", flush=True)

        prompts_meta = json.loads(clean_prompts_str)
        def _load_video(key):
            raw_list = prompts_meta.get(key, []) or []
            stitched = []
            for item in raw_list:
                if isinstance(item, dict):
                    stitched.append(_stitch_prompt(item.get("comfy", ""), item.get("grok", ""), item.get("text_video", "")))
                elif isinstance(item, str):
                    stitched.append(item)
            return stitched

        for _vi in range(video_count):
            all_video_prompts[_vi] = _load_video(f"video_{_vi + 1}_prompts")

        _counts_str = " ".join([f"v{_i+1}={len(all_video_prompts[_i])}" for _i in range(video_count)])
        print(f"[ASR pipeline · 分镜阶段] ✅ JSON 解析成功，{_counts_str} 条", flush=True)
        parsed_ok = True
    except Exception as _json_ex:
        print(f"[ASR pipeline · 分镜阶段] ❌ JSON 解析异常: {_json_ex}", flush=True)
        print(f"[ASR pipeline · 分镜阶段] 豆包原始返回前 500 字: {prompts_res[:500]!r}", flush=True)
        # 兜底：正则逐字段恢复，尽量保住 comfy/grok/text_video（尤其 B 路径的 text_video）
        try:
            recovered = _regex_recover_prompts(prompts_res, video_count)
            got = 0
            for _vi in range(video_count):
                lst = recovered.get(_vi + 1, [])
                if lst:
                    all_video_prompts[_vi] = lst
                    got += len(lst)
            if got:
                _counts_str = " ".join([f"v{_i+1}={len(all_video_prompts[_i])}" for _i in range(video_count)])
                print(f"[ASR pipeline · 分镜阶段] 🛟 正则兜底恢复成功，{_counts_str} 条（含 text_video）", flush=True)
        except Exception as _rec_ex:
            print(f"[ASR pipeline · 分镜阶段] 正则兜底也失败: {_rec_ex}", flush=True)

    drift_markers = [
        "成都平原", "川西坝子", "川西林盘", "龙泉山", "田字格稻田", "脐橙", "大豆田",
        "基层干部", "便民服务大厅", "平板电脑", "二维码", "老农", "洗得发白",
        "粗糙老茧", "皲裂", "女主播", "麦浪", "农机手", "吊脚楼", "苗寨", "彝寨",
    ]

    def _anchor_text(anchor):
        if not isinstance(anchor, dict):
            return ""
        text = str(anchor.get("anchor") or "").strip()
        if not text or text.startswith("文案场景") or text.startswith("口播要点"):
            text = str(anchor.get("sentence") or "").strip()
        text = re.sub(r"[，。！？；：、,.!?;:\s]+", "，", text).strip("，")
        return text[:28] or "口播核心场景"

    def _text_allows(term, voiceover, anchors, title=""):
        haystack = (title or "") + " " + (voiceover or "") + " " + " ".join(_anchor_text(a) for a in anchors)
        for a in anchors:
            if isinstance(a, dict):
                haystack += " " + str(a.get("sentence") or "")
                haystack += " " + " ".join(a.get("must_show_keywords") or [])
                haystack += " " + " ".join(a.get("props") or [])
        return term in haystack

    def _looks_drifted(prompt_text, voiceover, anchors, title=""):
        text = str(prompt_text or "")
        for term in drift_markers:
            if term in text and not _text_allows(term, voiceover, anchors, title=title):
                return True
        return False

    def _missing_keywords(prompt_text, anchor):
        """若 comfy 几乎不含本镜 must_show_keywords / 原句词，视为空泛。"""
        text = str(prompt_text or "")
        if not isinstance(anchor, dict):
            return True
        kws = [str(k).strip() for k in (anchor.get("must_show_keywords") or []) if str(k).strip()]
        props = [str(p).strip() for p in (anchor.get("props") or []) if str(p).strip()]
        sentence = str(anchor.get("sentence") or "")
        # 从原句再抽 2-4 个词作兜底关键词
        sent_kws = re.findall(r"[\u4e00-\u9fff]{2,8}", sentence)
        candidates = []
        for w in kws + props + sent_kws:
            if w and w not in candidates and len(w) >= 2:
                candidates.append(w)
        if not candidates:
            return _anchor_text(anchor) not in text
        hits = sum(1 for w in candidates[:8] if w in text)
        need = 2 if len(candidates) >= 2 else 1
        return hits < need

    def _fallback_prompt_for_anchor(anchor, voiceover, shot_idx, title="", fallback_text_video=""):
        anchor_name = _anchor_text(anchor)
        sentence = str((anchor or {}).get("sentence") or voiceover or "").strip()
        sent_short = re.sub(r"\s+", "", sentence)[:18] or anchor_name
        shot_type = str((anchor or {}).get("shot_type") or "").strip()
        props = [str(p).strip() for p in ((anchor or {}).get("props") or []) if str(p).strip()]
        kws = [str(k).strip() for k in ((anchor or {}).get("must_show_keywords") or []) if str(k).strip()]
        prop_str = "、".join(props[:4]) if props else anchor_name
        kw_str = "、".join((kws or re.findall(r"[\u4e00-\u9fff]{2,6}", title + sentence))[:5])
        key_num = str((anchor or {}).get("key_number") or "").strip()
        # 货币/金额/面额类数字禁止落到可见实物（AI 渲染钞票面值极不可靠，会乱标面额）；
        # 仅非货币的计量数字（如亩数、天数、斤数）才落到实物上。
        _money_ctx = any(t in (sentence + prop_str + anchor_name) for t in
                         ("元", "块", "钱", "现金", "钞票", "人民币", "面值", "面额", "金额", "补贴", "返"))
        if key_num and _money_ctx:
            num_bit = "，画面出现钞票/现金/票据时其面额与数字一律虚焦不可辨识，不渲染任何具体面值"
        elif key_num:
            num_bit = f"，关键数字「{key_num}」落到可见实物上"
        else:
            num_bit = ""

        if "远" in shot_type or "全景" in shot_type:
            comfy = (
                f"9:16竖屏真实摄影，环境远景，深景深全画面清晰，"
                f"画面只呈现与「{anchor_name}」直接相关的现场环境，必须体现关键词：{kw_str}；"
                f"可见元素优先：{prop_str}{num_bit}。不添加口播未提的作物、地域、设备。"
                f"自然光纪实，构图极简。画面主体：{anchor_name}，占画面70%，其他元素极简处理。"
                f"无清晰可辨识或乱码文字；文字载体保留真实排版纹理并远景或虚焦，严禁空白载体；无字幕无水印无logo，透视符合物理规律"
            )
            grok = f"动画化这张照片：机位固定不动，{anchor_name}在自然风中明显摇曳起伏、贯穿全程持续摆动，阳光下光影明显游移、空气中有尘埃与光斑漂浮流动，画面一眼可见是动态视频，不新增画外元素"
        elif "特写" in shot_type or "道具" in shot_type:
            comfy = (
                f"9:16竖屏真实摄影，微距特写，浅景深 f/2.0 背景强虚化，无人物，"
                f"特写「{anchor_name}」及道具 {prop_str}，必须出现关键词：{kw_str}{num_bit}；"
                f"只拍口播讲到的物件细节，背景完全散景。自然光真实质感。"
                f"画面主体：{anchor_name}，占画面75%，其他元素虚化处理。若主体为合同、文件、证件、书本或屏幕，必须斜侧拍或局部遮挡，保留自然排版纹理但具体内容虚焦不可辨识，严禁纯空白。无字幕无水印无logo，透视符合物理规律"
            )
            grok = f"动画化这张照片：机位固定不动，{anchor_name}是静态物件，靠环境让画面明显活起来——光斑与丁达尔光束缓慢扫过{anchor_name}表面、空气中尘埃微粒持续漂浮闪烁、纸张边缘或物件表面反光随光线明显流动，至少两种环境运动叠加贯穿全程，一眼可见是动态视频，背景保持虚化"
        elif "互动" in shot_type or "多人" in shot_type:
            comfy = (
                f"9:16竖屏真实摄影，中近景互动，浅景深 f/2.4 背景虚化，"
                f"最多两位外貌差异明显的人物（年龄性别发型服饰各写清）围绕「{anchor_name}」交流，"
                f"共同焦点道具：{prop_str}，必须体现关键词：{kw_str}{num_bit}。"
                f"禁止口播未提的地域设备。画面主体：两人与{anchor_name}，占画面70%，其他元素虚化。"
                f"无清晰可辨识或乱码文字；文字载体保留真实排版纹理并侧拍、遮挡或虚焦，严禁空白载体；无字幕无水印无logo，透视符合物理规律"
            )
            grok = f"动画化这张照片：机位固定不动，两人围绕{anchor_name}自然交谈，明显可见地持续点头、手势摆动、嘴唇说话微动与自然眨眼，衣角发丝随风持续飘动，动作贯穿全程一眼可见是动态视频，不新增画外元素"
        else:
            comfy = (
                f"9:16竖屏真实摄影，人物中景，浅景深 f/2.2 背景全部虚化，"
                f"一位人物（年龄性别发型服饰写清）正在处理「{anchor_name}」，手中/面前道具：{prop_str}，"
                f"必须体现关键词：{kw_str}{num_bit}。"
                f"只保留本镜动作，不添加口播没讲的作物设备政策场景。自然光纪实。"
                f"画面主体：人物与{anchor_name}，占画面70%，背景虚化。无清晰可辨识或乱码文字；文字载体保留真实排版纹理并侧拍、遮挡或虚焦，严禁空白载体；无字幕无水印无logo，透视符合物理规律"
            )
            grok = f"动画化这张照片：机位固定不动，人物围绕{anchor_name}做明显可见、持续的手部动作，自然眨眼、嘴唇微动与缓慢点头，衣角与发丝随风持续飘动，动作贯穿全程一眼可见是动态视频"

        return _stitch_prompt(comfy, grok, fallback_text_video)

    for _vi in range(video_count):
        lst = all_video_prompts[_vi]
        anchors = all_anchors[_vi] if _vi < len(all_anchors) else []
        voiceover = videos[_vi].get("voiceover_text", "")
        title = videos[_vi].get("title", "")
        repaired = []
        for _si in range(4):
            candidate = lst[_si] if _si < len(lst) else ""
            anchor = anchors[_si] if _si < len(anchors) else {
                "sentence": voiceover, "anchor": f"口播要点{_si + 1}", "shot_type": "中景",
                "props": [], "must_show_keywords": [],
            }
            need_fix = (
                not candidate
                or _looks_drifted(candidate, voiceover, anchors, title=title)
                or _missing_keywords(candidate, anchor)
            )
            if need_fix:
                # 修复只针对 comfy 画面段的漂移/缺词；B 路径的 text_video 段是 LLM 独立写的完整文生视频提示词，
                # 不能因为 comfy 漂移就把它一起丢掉。抽出原 candidate 的 TextVideo 段带进兜底。
                _orig_tv = ""
                if candidate and "TextVideo:" in candidate:
                    for _part in candidate.split("|"):
                        if "TextVideo:" in _part:
                            _orig_tv = _part.replace("TextVideo:", "").strip()
                            break
                print(
                    f"[ASR pipeline · 分镜修复] v{_vi+1}s{_si+1} "
                    f"{'空/漂移/缺关键词' if need_fix else ''} → 按标题+口播重绑"
                    f"{'（保留原 text_video）' if _orig_tv else ''}",
                    flush=True,
                )
                candidate = _fallback_prompt_for_anchor(anchor, voiceover, _si, title=title, fallback_text_video=_orig_tv)
            repaired.append(candidate)
        videos[_vi]["image_prompts"] = repaired

    job_id = f"asrjob_{int(time.time())}_{uuid.uuid4().hex[:6]}"
    verification_summary = {
        "total": len(verifications),
        "pass": sum(1 for r in verifications if r.get("verdict") == "pass"),
        "warn": sum(1 for r in verifications if r.get("verdict") == "warn"),
        "reject": sum(1 for r in verifications if r.get("verdict") == "reject"),
    }
    return {
        "success": True,
        "data": {
            "job_id": job_id,
            "videos": videos,
            "verifications": verifications,
            "verification_summary": verification_summary,
            "verification_history": verification_history,
            "internal_verification_rounds": len(verification_history),
        }
    }


# ==============================================================================
# 【真实性 & 科学性硬审证】ASR 生成的口播文案，走独立 LLM 稽核，
# 输出逐集 verdict (pass/warn/reject) + issues 列表 + 修订版口播 (revised_voiceover)
# 前端强制在导入混剪前必须审证通过；reject 直接拦截，warn 需辉哥二次确认。
# ==============================================================================
def verify_asr_scripts(videos, skip_learning=False):
    """对每集口播文案做真实性+科学性+合规稽核。

    videos: [{id,title,voiceover_text,hashtags}, ...]
    skip_learning: True 时不落库（自愈中间轮复审用，最终轮再统一学习）
    返回 [{id, verdict:'pass|warn|reject', score:0-100, issues:[str], evidence:str, revised_voiceover:str}]
    v10.32：ASR 流强制不吃 LLM 缓存。
    """
    with llm_cache_scope(disabled=True):
        return _verify_asr_scripts_impl(videos, skip_learning)


def _verify_asr_scripts_impl(videos, skip_learning=False):
    if not isinstance(videos, list) or not videos:
        return []

    results = []
    for v in videos:
        vid = v.get("id")
        title = str(v.get("title", "")).strip()
        vtext = str(v.get("voiceover_text", "")).strip()
        if not vtext:
            results.append({
                "id": vid, "verdict": "reject", "score": 0,
                "issues": ["口播文案为空"], "evidence": "",
                "revised_voiceover": ""
            })
            continue

        acc_tag = str(v.get("account_id") or v.get("platform") or "").lower()
        is_wechat = any(k in acc_tag for k in ("wechat", "shipinhao", "sph"))
        char_range_req = "140-175 汉字" if is_wechat else "90-105 汉字"
        char_rule_desc = (
            "- 字数 140-175 汉字（适配视频号 35-50 秒），中文标点断句，每 8-18 字一个逗号或句号。\n"
            if is_wechat else
            "- 字数严格控制在 90-105 汉字区间（适配抖音 20-28 秒快节奏，严禁超 108 字导致下游掐尾）；语言高度凝练，完整包含核心痛点、2条硬指标与1句明确操作建议/CTA，中文标点断句，每 8-18 字一个标点。\n"
        )

        prompt = (
            "你是农业科普内容的科学性&合规审核专家。请对下列短视频口播文案，"
            "从【真实性、科学性、合规性】三个维度做严苛审查，并给出可执行的修订版。\n\n"
            "【本频道品牌白名单】：\n"
            "- 「芋灵辉农业信息」是本频道的自有品牌名 / 小程序名 / 账号名，不是政府机构、不是权威部门，\n"
            "  出现在口播里是正常的品牌自称（例：『关注芋灵辉农业信息』『芋灵辉农业信息小程序』），\n"
            "  只要不把它伪装成政府/协会/研究所/权威机构，就不算杜撰、不算虚假背书，不得作为 reject 理由。\n"
            "- 只有当文本把「芋灵辉农业信息」写成「芋灵辉农业信息中心/研究院/协会/局/部/委」等\n"
            "  伪政府/伪权威机构形式，或用它给数据/政策做背书时，才按虚假背书 reject。\n\n"
            "【真实性】：品种名/农时/产地/数字/政策条文/机构名等事实是否有据可查，是否杜撰。\n"
            "【科学性】：农艺步骤、剂量/浓度/时机、病虫防治、施肥灌溉等是否符合公开农业科普共识；"
            "有无违反物候期、拮抗禁忌、极端夸大 (『一喷即好』『必爆产量』『包治百病』) 等硬伤。\n"
            "【合规性】：是否含农药违规推荐、绝对化用词 (最好/第一/绝对/包赚不赔/年入百万)、"
            "医疗保健宣称、导流敏感词 (加V/私信我加/公众号/QQ/微信号)、地域歧视等。\n\n"
            "【实用价值】：是否解决了一个具体农业经营/种植/资源判断问题；"
            "争议避坑类标题必须讲清原因、判断方法、至少2条避坑清单。"
            "土地托管类至少覆盖合同边界、投入承担、收益分配、作业验收、退出约定中的3项；"
            "如果只是“有人觉得好/有人觉得坑/要看情况”等态度描述，没有判断标准和操作建议，必须 reject 并重写。\n\n"
            "【判定规则】\n"
            "- reject：出现杜撰事实 / 违规农药推荐 / 绝对化夸大 / 医疗宣称 / 明显违反农艺常识 中任一项。\n"
            "- reject：纯概念废话，未解决实际客户问题；争议避坑类缺少原因、判断方法或避坑清单。\n"
            "- warn：无硬伤，但存在需人工确认的数字/农时/地域适配问题，或轻度夸张。\n"
            "- pass：三维度均无明显问题，可直接发布。\n\n"
            "【修订版硬约束】\n"
            "- 保留原文核心信息与钩子结构；仅修正真实性/科学性/合规问题。\n"
            f"{char_rule_desc}"
            "- 地方主管部门必须写「村委/乡镇或县级自然资源所（分局）、农业农村局」，"
            "严禁「当地自然资源部」「当地农业农村部」等错误层级称谓。\n"
            "- 争议避坑类修订稿须含 ≥2 条可执行避坑（每条含判断点）。\n"
            "- 禁绝对化词、禁导流敏感词。\n\n"
            "严格只输出 JSON，不要 markdown、不要解释：\n"
            "{\n"
            '  "verdict": "pass|warn|reject",\n'
            '  "score": 0-100,\n'
            '  "issues": ["问题1", "问题2"],   // 必须是简短中文字符串数组，每条≤40字，最多4条；禁止嵌套对象\n'
            '  "evidence": "1-2 句写明关键判定依据（如引用共识/条文/常识）",\n'
            f'  "revised_voiceover": "修订后的口播文案，{char_range_req}，中文标点"\n'
            "}\n\n"
            f"待审文案标题：{title}\n"
            f"待审口播文案：{vtext}\n"
        )

        raw = call_writing(prompt, clean=False, max_tokens=4096, json_mode=True)
        if not raw:
            results.append({
                "id": vid, "verdict": "reject", "score": 0,
                "issues": ["审证模型调用失败或返回空内容，请重试或人工复核"],
                "evidence": "",
                "revised_voiceover": "",
                "model_unavailable": True,
            })
            continue
        j = _parse_llm_json_object(raw)
        if not j:
            print(
                f"[ASR pipeline · 内部审证] JSON 解析失败，模型原文片段={raw[:200]!r}",
                flush=True,
            )
            results.append({
                "id": vid, "verdict": "reject", "score": 0,
                "issues": ["审证模型返回非法 JSON，已回退，请人工复核"],
                "evidence": raw[:200],
                "revised_voiceover": "",
                "model_unavailable": True,
            })
            continue

        verdict = str(j.get("verdict", "warn")).lower()
        if verdict not in ("pass", "warn", "reject"):
            verdict = "warn"
        try:
            score = int(j.get("score", 60))
        except Exception:
            score = 60
        issues = j.get("issues") or []
        if not isinstance(issues, list):
            issues = [str(issues)]
        revised = str(j.get("revised_voiceover", "")).strip() or vtext
        import fact_span
        promises = fact_span.detect_prohibited_promises(vtext)
        if promises:
            issues.append(f"包含绝对化违规商业承诺: {', '.join(promises)}")
            if verdict == "pass":
                verdict = "reject"
        revised = fact_span.grounded_replacement(revised, f"{title}\n{vtext}")
        if not revised:
            revised = fact_span.sanitize_prohibited_promises(vtext)

        results.append({
            "id": vid,
            "verdict": verdict,
            "score": max(0, min(100, score)),
            "issues": [str(x) for x in issues][:6],
            "evidence": str(j.get("evidence", ""))[:300],
            "revised_voiceover": revised,
        })

    # 【自主进化】审证结果落库：reject 进反面池，pass 进正面池
    # 自愈中间轮传 skip_learning=True，由外层 3 轮结束后统一 record_repair_cycle
    if not skip_learning:
        try:
            from asr_learning import record_verification, refresh_lessons_if_needed
            for v, r in zip(videos, results):
                record_verification(v, r, source="verify_asr_scripts")
            refresh_lessons_if_needed(force=False)
        except Exception as _learn_ex:
            print(f"[asr_learning] 落库失败: {_learn_ex}")

    return results


# ==============================================================================
# 【溯源检索】审证通过后，对口播文案里的知识点/政策/数字进行来源检索
# 双源：本地农业向量库 (api_rag_bridge.rag_search) + 外部权威联网 (Tavily/Serper)
# 每集返回：claims: [{claim, kind, sources:[{title,url,snippet,origin}], confidence}]
# ==============================================================================
def sourcing_asr_scripts(videos):
    """对每集口播里的关键论断做溯源检索。

    videos: [{id,title,voiceover_text}, ...]
    返回 [{id, claims:[...], summary:str}]
    v10.32：ASR 流强制不吃 LLM 缓存。
    """
    with llm_cache_scope(disabled=True):
        return _sourcing_asr_scripts_impl(videos)


def _sourcing_asr_scripts_impl(videos):
    if not isinstance(videos, list) or not videos:
        return []

    # 惰性导入，避免循环依赖
    try:
        from api_rag_bridge import rag_search
    except Exception:
        rag_search = None
    # 权威联网源：豆包搜索（火山 Agent Plan MCP），辉哥指定第一权威源
    try:
        import doubao_search as _doubao
        external_search = _doubao.search
    except Exception:
        external_search = None

    results = []

    for v in videos:
        vid = v.get("id")
        vtext = str(v.get("voiceover_text", "")).strip()
        title = str(v.get("title", "")).strip()
        if not vtext:
            results.append({"id": vid, "claims": [], "summary": "口播文案为空，无法溯源"})
            continue

        # ---------- 1) 用 LLM 抽取关键论断 (claim extraction) ----------
        extract_prompt = (
            "你是农业内容事实核查助手。请从下面口播文案中，抽取需要外部来源核实的关键论断 (claim)，"
            "只挑真正需要外部证据支撑的（政策条文/补贴金额/时间节点/农艺剂量/品种参数/检测数据/机构结论），"
            "口语化陈述、主观感受、常识性说明不必抽取。至多 5 条。\n"
            "每条给出：\n"
            "- claim：论断原文的凝练重述（10-30 字）\n"
            "- kind：policy/technique/data/institution/other 之一\n"
            "- query：用于检索的搜索关键词（8-20 字，附上关键年份/地域/主体）\n\n"
            "严格只输出 JSON，无 markdown、无解释：\n"
            '{"claims":[{"claim":"...","kind":"policy","query":"..."}]}\n\n'
            f"标题：{title}\n口播文案：{vtext}\n"
        )
        raw = call_llm(extract_prompt, clean=True, max_tokens=800) or ""
        try:
            cleaned = raw.strip().replace("```json", "").replace("```", "").strip()
            claims = json.loads(cleaned).get("claims") or []
        except Exception:
            claims = []
        if not isinstance(claims, list):
            claims = []
        claims = claims[:5]

        # ---------- 2) 逐 claim 双源检索 ----------
        enriched = []
        for c in claims:
            claim_text = str(c.get("claim", "")).strip()
            kind = str(c.get("kind", "other")).strip().lower()
            query = str(c.get("query", "")).strip() or claim_text
            if not claim_text:
                continue

            sources = []

            # ① 权威联网源（豆包搜索）——辉哥指定第一顺位，来源可信度最高
            if external_search:
                try:
                    web_hits = external_search(query) or []
                    for h in web_hits[:3]:
                        sources.append({
                            "origin": "web",
                            "title": h.get("title") or "",
                            "url": h.get("url") or "",
                            "snippet": (h.get("content") or h.get("snippet") or "")[:280],
                            "score": None,
                            "date": h.get("date") or "",
                            "site": h.get("site") or "",
                        })
                except Exception as _web_ex:
                    print(f"[sourcing] 豆包搜索失败: {_web_ex}")

            # ② 本地农业向量库（ASR 其他博主内容）——第二顺位补充
            if rag_search:
                try:
                    rag_hits = rag_search(query, limit=3, min_score=0.30) or []
                    for h in rag_hits:
                        meta = h.get("metadata") or {}
                        sources.append({
                            "origin": "agri_rag",
                            "title": meta.get("author") or meta.get("source_title") or "本地农业语料库",
                            "url": meta.get("url") or "",
                            "snippet": (h.get("text") or "")[:280],
                            "score": h.get("score"),
                            "date": meta.get("date") or "",
                        })
                except Exception as _rag_ex:
                    print(f"[sourcing] rag_search 失败: {_rag_ex}")

            # 置信度（权威优先）：命中权威联网源 → high；只有本地博主库 Top1≥0.55 → medium；
            # 只有低分本地源 → low；无源 → low
            top_rag_score = 0.0
            for s in sources:
                if s.get("origin") == "agri_rag" and isinstance(s.get("score"), (int, float)):
                    top_rag_score = max(top_rag_score, float(s["score"]))
            has_web = any(s.get("origin") == "web" for s in sources)
            has_rag = any(s.get("origin") == "agri_rag" for s in sources)
            if has_web:
                confidence = "high"
            elif has_rag and top_rag_score >= 0.55:
                confidence = "medium"
            elif has_rag:
                confidence = "low"
            else:
                confidence = "low"

            enriched.append({
                "claim": claim_text,
                "kind": kind,
                "query": query,
                "confidence": confidence,
                "sources": sources[:6],
            })

        summary = f"共抽取 {len(enriched)} 条关键论断"
        if enriched:
            hi = sum(1 for x in enriched if x["confidence"] == "high")
            me = sum(1 for x in enriched if x["confidence"] == "medium")
            lo = sum(1 for x in enriched if x["confidence"] == "low")
            summary = f"共 {len(enriched)} 条论断 · 高置信 {hi} · 中 {me} · 低/无源 {lo}"

        results.append({"id": vid, "claims": enriched, "summary": summary})

    return results


def build_content_advisory(title, copywriting, topic="", do_verify=True, do_source=True, do_next=True):
    """成片后的内容咨询：审证 + 溯源 + 下次可拍推荐（供手工出片/ASR 流水线复用）。

    与今日编排 _apply_script_verify_and_source 同源，但轻量单条、不做 3 轮自愈
    （手工/ASR 文案由用户或前置门禁把关，这里只出「事后咨询」不拦合成）。
    返回 {verification, sourcing, next_script_recommendations}。
    """
    title = str(title or "").strip()
    copy = str(copywriting or "").strip()
    advisory = {"verification": {}, "sourcing": {}, "next_script_recommendations": []}
    if not copy:
        return advisory
    vid = "adv_1"
    video = {"id": vid, "title": title, "voiceover_text": copy, "hashtags": topic or ""}

    # 1) 审证（不落学习库，避免污染；只出结论供人参考）
    ver = {}
    if do_verify:
        try:
            vlist = verify_asr_scripts([video], skip_learning=True) or []
            ver = vlist[0] if vlist else {}
        except Exception as e:
            print(f"[advisory] verify 失败: {e}", flush=True)
    verdict = str(ver.get("verdict") or "").lower()
    advisory["verification"] = {
        "verdict": verdict or "warn",
        "score": ver.get("score"),
        "issues": list(ver.get("issues") or [])[:6],
        "evidence": ver.get("evidence") or "",
        "revised_voiceover": ver.get("revised_voiceover") or "",
    }

    # 2) 溯源（审证 reject 也照样溯源，给人看依据；不拦合成）
    src = {}
    claims = []
    evidence_blocks = []
    deep_urls = []
    if do_source:
        try:
            slist = sourcing_asr_scripts([video]) or []
            src = slist[0] if slist else {}
            claims = src.get("claims") or []
            for c in claims[:5]:
                evidence_blocks.append(f"- [{c.get('confidence','')}] {c.get('claim','')}")
                for s in (c.get("sources") or [])[:2]:
                    if s.get("url"):
                        deep_urls.append(s.get("url"))
                    if s.get("snippet"):
                        evidence_blocks.append(f"  · {s.get('title','')}: {s.get('snippet','')[:160]}")
        except Exception as e:
            print(f"[advisory] sourcing 失败: {e}", flush=True)
    advisory["sourcing"] = {
        "summary": src.get("summary") or "",
        "claims": claims,
        "deep_urls": list(dict.fromkeys(deep_urls))[:8],
    }

    # 3) 下次可拍推荐（基于溯源证据）
    if do_next:
        try:
            prompt = (
                "你是农业短视频内容策划。基于本条口播及其溯源证据，"
                "生成 2 条「下次可拍」的口播文案推荐。\n"
                "要求：title≤28字；copywriting 110-140字；topic 为 3-6 个中文话题词数组；angle 一句话；"
                "更深一层操作/避坑/成本边界；禁止联系方式与绝对化承诺；"
                "只输出 JSON：{\"items\":[{\"title\":\"\",\"copywriting\":\"\",\"topic\":[],\"angle\":\"\"}]}\n\n"
                f"本条标题：{title}\n本条口播：{copy}\n"
                f"溯源：{src.get('summary','')}\n"
                f"证据：\n" + ("\n".join(evidence_blocks[:20]) or "（暂无）")
            )
            raw_llm = call_writing(prompt, clean=False, max_tokens=4096, json_mode=True) or ""
            if raw_llm:
                import json as _json
                cleaned = str(raw_llm).strip().replace("```json", "").replace("```", "").strip()
                data = _json.loads(cleaned)
                items = data.get("items") if isinstance(data, dict) else None
                if isinstance(items, list):
                    for it in items[:2]:
                        if not isinstance(it, dict):
                            continue
                        advisory["next_script_recommendations"].append({
                            "title": str(it.get("title") or "")[:40],
                            "copywriting": str(it.get("copywriting") or "")[:400],
                            "topic": it.get("topic") if isinstance(it.get("topic"), list) else [],
                            "angle": str(it.get("angle") or "")[:80],
                        })
        except Exception as e:
            print(f"[advisory] next_script 失败: {e}", flush=True)

    return advisory



# ==============================================================================
# 【前置溯源门禁】辉哥 2026-07-20：ASR 素材进来先溯源，达标才生成口播文案。
# 权威源（豆包搜索）优先 > ASR 其他博主（agri_rag）。软警告放行（不硬拦）。
# ==============================================================================
def presource_check_asr(asr_text, max_claims=6):
    """对原始 ASR 素材做前置溯源，返回是否达标 + 检索到的权威依据（供文案生成引用）。

    返回：{
      pass: bool,              # 是否达标（软门禁，前端仍可强制放行）
      score: float,            # 达标度 0~1（有权威源支撑的论断占比）
      total, high, low,        # 论断统计
      claims: [{claim, query, confidence, sources:[...]}],
      evidence_block: str,     # 拼好的权威依据文本，可直接注入生成 prompt
      summary: str,
    }
    v10.32：ASR 流强制不吃 LLM 缓存。
    """
    with llm_cache_scope(disabled=True):
        return _presource_check_asr_impl(asr_text, max_claims)


def _presource_check_asr_impl(asr_text, max_claims=6):
    text = str(asr_text or "").strip()
    if not text:
        return {"pass": False, "score": 0.0, "total": 0, "high": 0, "low": 0,
                "claims": [], "evidence_block": "", "summary": "素材为空，无法溯源"}

    # 门槛（env 可调）：达标度阈值 + 至少命中的权威论断数
    min_ratio = float(os.getenv("PRESOURCE_MIN_RATIO", "0.34"))   # ≥1/3 论断有权威支撑
    min_high = int(os.getenv("PRESOURCE_MIN_HIGH", "1"))          # 至少 1 条权威命中

    try:
        from api_rag_bridge import rag_search
    except Exception:
        rag_search = None
    try:
        import doubao_search as _doubao
        external_search = _doubao.search
    except Exception:
        external_search = None

    # 1) LLM 抽取关键论断
    extract_prompt = (
        "你是农业内容事实核查助手。请从下面的农业口播素材中，抽取需要外部权威来源核实的关键论断，"
        "只挑真正需要证据支撑的（政策条文/补贴金额/时间节点/农艺剂量/品种参数/检测数据/机构结论），"
        "口语化陈述、主观感受、常识不必抽取。至多 %d 条。\n"
        "每条给出：claim(10-30字凝练)、kind(policy/technique/data/institution/other)、query(8-20字检索词，带年份/地域/主体)。\n"
        "严格只输出 JSON：{\"claims\":[{\"claim\":\"...\",\"kind\":\"policy\",\"query\":\"...\"}]}\n\n"
        "素材：\n%s\n"
    ) % (max_claims, text[:2000])
    raw = call_llm(extract_prompt, clean=True, max_tokens=800) or ""
    try:
        claims = json.loads(raw.strip().replace("```json", "").replace("```", "").strip()).get("claims") or []
    except Exception:
        claims = []
    claims = [c for c in claims if isinstance(c, dict) and c.get("claim")][:max_claims]

    # 素材没有可核实论断（纯常识/情感）→ 视为达标放行（无需溯源）
    if not claims:
        return {"pass": True, "score": 1.0, "total": 0, "high": 0, "low": 0,
                "claims": [], "evidence_block": "",
                "summary": "素材无需外部核实的硬论断，直接放行"}

    enriched = []
    evidence_lines = []
    for c in claims:
        claim_text = str(c.get("claim", "")).strip()
        query = str(c.get("query", "")).strip() or claim_text
        sources = []

        # ① 权威联网源（豆包搜索）优先
        if external_search:
            try:
                for h in (external_search(query) or [])[:3]:
                    sources.append({
                        "origin": "web", "title": h.get("title") or "",
                        "url": h.get("url") or "", "site": h.get("site") or "",
                        "snippet": (h.get("snippet") or "")[:200], "date": h.get("date") or "",
                    })
            except Exception as _e:
                print(f"[presource] 豆包搜索失败: {_e}", flush=True)

        # ② 本地博主库补充
        top_rag = 0.0
        if rag_search:
            try:
                for h in (rag_search(query, limit=2, min_score=0.45) or []):
                    sc = h.get("score") or 0
                    top_rag = max(top_rag, float(sc))
                    meta = h.get("metadata") or {}
                    sources.append({
                        "origin": "agri_rag", "title": meta.get("author") or "本地农业语料",
                        "url": meta.get("url") or "", "score": sc,
                        "snippet": (h.get("text") or "")[:200], "date": meta.get("date") or "",
                    })
            except Exception as _e:
                print(f"[presource] rag_search 失败: {_e}", flush=True)

        has_web = any(s["origin"] == "web" for s in sources)
        if has_web:
            confidence = "high"
        elif top_rag >= 0.55:
            confidence = "medium"
        else:
            confidence = "low"

        enriched.append({"claim": claim_text, "query": query,
                         "confidence": confidence, "sources": sources[:5]})
        # 权威依据拼块（喂给生成 prompt）
        for s in sources[:2]:
            if s["origin"] == "web" and s.get("snippet"):
                tag = s.get("site") or s.get("title") or "权威来源"
                evidence_lines.append(f"[{tag}] {s['snippet']}")

    total = len(enriched)
    high = sum(1 for x in enriched if x["confidence"] == "high")
    low = sum(1 for x in enriched if x["confidence"] == "low")
    score = (high + 0.5 * sum(1 for x in enriched if x["confidence"] == "medium")) / total if total else 0.0
    passed = (high >= min_high) and (score >= min_ratio)

    evidence_block = ""
    if evidence_lines:
        evidence_block = "【权威来源依据（须据此撰写，不得编造超出依据的数字/政策）】\n" + "\n".join(evidence_lines[:10])

    summary = f"共 {total} 条关键论断 · 权威命中 {high} · 低/无源 {low} · 达标度 {score:.0%}"
    if not passed:
        summary += f"（未达门槛：需权威≥{min_high} 且达标度≥{min_ratio:.0%}，建议补充素材或强制放行）"

    return {"pass": passed, "score": round(score, 3), "total": total,
            "high": high, "low": low, "claims": enriched,
            "evidence_block": evidence_block, "summary": summary}
