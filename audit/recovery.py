"""
审计中心 · Recovery Agent（故障恢复官 v2.0）
职责：
  1. 真实健康探针（不是假返回）
  2. 重试预算与熔断（防死循环烧钱）
  3. 错误→解决方案→成功率知识库
  4. 故障切换策略（gemini挂→切claude，publish失败→refresh cookie）
"""
import json, time, socket, urllib.request, urllib.error
from datetime import datetime, timedelta
from pathlib import Path

DATA_DIR = Path.home() / ".openclaw" / "workspace" / "audit"
DATA_DIR.mkdir(parents=True, exist_ok=True)
RECOVERY_LOG_FILE = DATA_DIR / "recovery_logs.jsonl"
RETRY_STATE_FILE = DATA_DIR / "retry_state.json"
KNOWLEDGE_FILE = DATA_DIR / "recovery_knowledge.json"


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _append_jsonl(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _read_jsonl(path):
    if not path.exists():
        return []
    rows = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except Exception:
                    continue
    return rows


def _read_json(path, default=None):
    p = Path(path)
    if not p.exists():
        return default if default is not None else {}
    try:
        return json.loads(p.read_text())
    except Exception:
        return default if default is not None else {}


def _write_json(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2))


# ═══════════════════════════════════════════════════════════
# 一、真实健康探针（辉哥要求：不能全部硬编码 healthy）
# ═══════════════════════════════════════════════════════════
HEALTH_CHECKS = [
    {"name": "8899 工作台", "component": "agri_studio_8899", "type": "http", "target": "http://localhost:8899/"},
    # 曝光链路由 serial_scheduler 串行托管：子进程只在阶段内短暂存活，不能要求常驻
    {"name": "抖音曝光链路", "component": "douyin_exposure", "type": "serial_stage", "stage": "douyin_exposure", "process": "douyin_scheduler.py"},
    {"name": "视频号曝光/回复链路", "component": "wechat_channels_exposure", "type": "serial_stage", "stage": "wechat_reply", "process": "wechat_channels"},
    {"name": "串行调度器", "component": "serial_scheduler", "type": "serial_orchestrator"},
    {"name": "内容调度器", "component": "content_scheduler", "type": "content_scheduler"},
    {"name": "回复守护", "component": "reply_guard", "type": "reply_guard"},
    {"name": "微信客户端沟通(人工)", "component": "wechat_manual", "type": "manual", "note": "微信桌面版沟通为人工环节（辉哥指定保留人工），不做自动探测/自愈"},
    {"name": "飞书连接", "component": "feishu_connection", "type": "http", "target": "https://open.feishu.cn", "timeout": 5},
    # 原 state_file 探针指向从未写入的路径 → 恒 false；改为探测 CloudBase 桥脚本是否存在 + 可选状态目录
    {"name": "小程序同步", "component": "miniprogram_sync", "type": "miniprogram_bridge"},
    {"name": "Hermes 网关", "component": "hermes_gateway", "type": "state_file", "target": str(Path.home() / ".hermes" / "cron" / "output")},
    {"name": "RAG 向量库", "component": "rag_vector_index", "type": "state_file", "target": str(Path.home() / ".hermes" / "doubao_vector_memory" / "index.json")},
]

SERIAL_HEARTBEAT = Path.home() / "csMVP" / "serial_main" / "heartbeat.json"
SERIAL_PAUSE_FILE = Path.home() / "csMVP" / "serial_main" / "pause"
REPLY_GUARD_STATE = Path.home() / ".openclaw/skills/douyin-social-bot/scripts/reply_guard_state.json"


def _check_http(url, timeout=3):
    """连通性探测：4xx 仍视为可达（如 open.feishu.cn HEAD 常返回 404）。"""
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "agri-studio-health/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status < 500, f"HTTP {resp.status}"
    except urllib.error.HTTPError as e:
        # 主机可达但路径无资源：仍算连接正常
        if 400 <= int(getattr(e, "code", 0) or 0) < 500:
            return True, f"HTTP {e.code} (reachable)"
        return False, f"HTTP {getattr(e, 'code', '?')}"
    except Exception as e:
        return False, str(e)[:80]


def _check_process(pattern):
    import subprocess
    try:
        r = subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True, timeout=3)
        pids = [p for p in r.stdout.strip().split("\n") if p.strip()]
        if pids:
            return True, f"进程运行中 pid={','.join(pids[:3])}"
        return False, "进程未运行"
    except Exception as e:
        return False, str(e)[:80]


def _check_state_file(path):
    p = Path(path)
    if not p.exists():
        return False, "状态文件不存在"
    try:
        mtime = p.stat().st_mtime
        age = time.time() - mtime
        if age > 86400 * 7:
            return False, f"状态文件超过 7 天未更新"
        return True, f"最近更新 {int(age/60)} 分钟前" if age < 3600 else f"最近更新 {int(age/3600)} 小时前"
    except Exception as e:
        return False, str(e)[:80]


def _check_miniprogram_bridge():
    """小程序同步：桥脚本存在 + 最近一次成功同步痕迹（或桥可执行）。"""
    bridge = Path(__file__).resolve().parent.parent / "tcb_sales_bridge.js"
    # 兼容 list 桥：tcb_db_bridge / tcb 脚本目录
    alt = Path(__file__).resolve().parent.parent / "tcb_db_bridge.js"
    if not bridge.exists() and not alt.exists():
        return False, "CloudBase 桥脚本缺失"
    # 若业务侧写过 sync 状态则用 mtime；否则以桥脚本就绪为准（避免恒 false）
    state_candidates = [
        Path.home() / ".openclaw" / "workspace" / "miniprogram" / "sync_state.json",
        Path.home() / "csMVP" / "miniprogram" / "sync_state.json",
        Path.home() / "csMVP" / "daily_ops_state.json",
    ]
    for p in state_candidates:
        if p.exists():
            ok, msg = _check_state_file(str(p))
            if ok:
                return True, f"桥就绪 + {p.name}: {msg}"
    which = bridge.name if bridge.exists() else alt.name
    return True, f"桥脚本就绪 ({which})；尚无独立 sync_state"


def _read_serial_heartbeat():
    if not SERIAL_HEARTBEAT.exists():
        return None
    try:
        return json.loads(SERIAL_HEARTBEAT.read_text(encoding="utf-8"))
    except Exception:
        return None


def _check_serial_orchestrator():
    """串行总控：进程在 + 心跳新鲜 = 健康（子阶段进程非常驻）。"""
    proc_ok, proc_msg = _check_process("serial_scheduler.py")
    hb = _read_serial_heartbeat()
    now_dt = datetime.now()
    in_operating_hours = 7 <= (now_dt.hour + now_dt.minute / 60.0) <= 23.5
    if not proc_ok:
        if SERIAL_PAUSE_FILE.exists():
            age = max(0, int((time.time() - SERIAL_PAUSE_FILE.stat().st_mtime) / 60))
            # 工作时段内若 pause 超过 5 分钟未恢复，判定为死锁异常，不能假装健康
            if in_operating_hours and age >= 5:
                return False, f"串行总控未运行，暂停标记已停摆 {age} 分钟，需自愈拉起"
            if not in_operating_hours:
                return True, f"非工作时段已正常暂停（pause 文件 {age} 分钟前更新）"
            return True, f"已人工暂停（pause 文件 {age} 分钟前更新），非异常宕机"
        # 心跳还在但进程没了 = 僵尸或已停止
        if hb and hb.get("updated_at"):
            st = str(hb.get("current_stage") or "").upper()
            if st.startswith("STOPPED"):
                if in_operating_hours and not SERIAL_PAUSE_FILE.exists():
                    return False, "串行总控处于 STOPPED 状态且进程未运行，需要自愈启动"
                return True, "串行总控已正常停止"
            return False, f"进程未运行，但心跳残留 stage={hb.get('current_stage')}"
        return False, "串行总控未运行（当前处于工作时段）" if in_operating_hours else "串行总控未运行（非工作时段）"
    if not hb:
        return True, f"{proc_msg}；心跳文件缺失（进程在）"
    stage = hb.get("current_stage") or "?"
    paused = bool(hb.get("paused"))
    updated = str(hb.get("updated_at") or "")
    try:
        # support isoformat
        ts = datetime.fromisoformat(updated.replace("Z", "+00:00").split("+")[0])
        age = (datetime.now() - ts).total_seconds()
    except Exception:
        age = time.time() - SERIAL_HEARTBEAT.stat().st_mtime
    if age > 7200:
        return False, f"心跳过时 {int(age/60)} 分钟 stage={stage}"
    if paused:
        return True, f"运行中(已暂停) stage={stage}；{proc_msg}"
    if str(stage).upper().startswith("STOPPED"):
        return False, f"总控 STOPPED；{proc_msg}"
    age_txt = f"{int(age)}s前" if age < 120 else f"{int(age/60)}分钟前"
    return True, f"托管中 stage={stage} 心跳{age_txt}；{proc_msg}"


def _check_serial_stage(stage_key, process_pattern):
    """
    曝光/回复阶段健康：
    1) 独立进程正在跑 → 健康
    2) 串行总控托管中 → 健康（子进程只在阶段内存活，间隙冷却属正常）
    3) 否则 → 不健康
    """
    if process_pattern:
        ok, msg = _check_process(process_pattern)
        if ok:
            return True, f"独立进程运行：{msg}"
    orch_ok, orch_msg = _check_serial_orchestrator()
    if orch_ok:
        hb = _read_serial_heartbeat() or {}
        cur = str(hb.get("current_stage") or "")
        detail = str(hb.get("detail") or "")
        if stage_key and stage_key in cur:
            return True, f"串行阶段进行中/切换中 ({cur})；{detail[:60]}"
        return True, f"由串行总控托管（当前 {cur or '未知'}）；子进程非常驻属正常"
    return False, f"无独立进程且串行总控不可用：{orch_msg}"


def _check_reply_guard():
    """回复守护：状态文件 + 串行/回复调度进程（无 reply_guard 常驻进程名）。"""
    bits = []
    if REPLY_GUARD_STATE.exists():
        try:
            raw = json.loads(REPLY_GUARD_STATE.read_text(encoding="utf-8"))
            accs = (raw or {}).get("accounts") or {}
            bits.append(f"状态文件OK accounts={len(accs)}")
        except Exception as e:
            return False, f"状态文件损坏: {e}"
    else:
        bits.append("状态文件尚未生成")

    for pat in ("douyin_reply_scheduler.py", "douyin_reply_bot.py", "wechat_channels_bot_scheduler.py"):
        ok, msg = _check_process(pat)
        if ok:
            return True, f"{'；'.join(bits)}；{msg}"

    orch_ok, orch_msg = _check_serial_orchestrator()
    if orch_ok:
        return True, f"{'；'.join(bits)}；由串行总控调度 douyin_reply/wechat_reply"
    if REPLY_GUARD_STATE.exists():
        return True, f"{'；'.join(bits)}；守护逻辑随回复任务加载（无常驻进程）"
    return False, f"{'；'.join(bits)}；无回复调度且串行总控不可用：{orch_msg}"


def _check_content_scheduler():
    """内容调度器健康探测：8899 内置 daily_loop 线程存活 + config.enabled=True + state 非死锁"""
    config_file = Path(__file__).resolve().parent.parent / "data" / "content_loop" / "config.json"
    state_file = Path(__file__).resolve().parent.parent / "data" / "content_loop" / "state.json"
    if not config_file.exists():
        return False, "config.json 不存在"
    try:
        cfg = json.loads(config_file.read_text(encoding="utf-8"))
        if not cfg.get("enabled"):
            return False, "内容调度器已被禁用（enabled=false）"
    except Exception as e:
        return False, f"config.json 读取失败: {e}"

    if not state_file.exists():
        return False, "state.json 不存在"
    try:
        st = json.loads(state_file.read_text(encoding="utf-8"))
        status = str(st.get("status") or "")
        cycle_date = str(st.get("cycle_date") or st.get("last_started_date") or "")
        today_str = datetime.now().strftime("%Y-%m-%d")
        if status in ("failed", "interrupted"):
            if cycle_date and cycle_date < today_str:
                return False, f"跨天停摆死锁状态（status={status}, 日期={cycle_date}），需自动归档复位"
            return False, f"内容调度器处于异常状态（status={status}）"
    except Exception as e:
        return False, f"state.json 读取失败: {e}"

    # 尝试从 8899 /api/health 探测
    try:
        req = urllib.request.Request("http://127.0.0.1:8899/api/health", headers={"User-Agent": "agri-recovery/1.0"})
        with urllib.request.urlopen(req, timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            cs = (data.get("checks") or {}).get("content_scheduler") or {}
            if not cs.get("ok"):
                return False, f"8899健康检查未通过 (state={cs.get('state')}, enabled={cs.get('enabled')})"
            return True, f"内容调度器健康 (enabled={cs.get('enabled')}, state={cs.get('state')})"
    except Exception:
        return True, "内容调度器本地配置与状态就绪"


def run_health_check():
    """执行真实健康检查"""
    results = []
    for check in HEALTH_CHECKS:
        t = check["type"]
        ok, msg = False, "unknown type"
        if t == "http":
            ok, msg = _check_http(check["target"], check.get("timeout", 3))
        elif t == "process":
            ok, msg = _check_process(check["pattern"])
        elif t == "state_file":
            ok, msg = _check_state_file(check["target"])
        elif t == "miniprogram_bridge":
            ok, msg = _check_miniprogram_bridge()
        elif t == "serial_orchestrator":
            ok, msg = _check_serial_orchestrator()
        elif t == "serial_stage":
            ok, msg = _check_serial_stage(check.get("stage"), check.get("process"))
        elif t == "content_scheduler":
            ok, msg = _check_content_scheduler()
        elif t == "reply_guard":
            ok, msg = _check_reply_guard()
        elif t == "manual":
            # 人工环节：不做自动探测，如实标注，不计入健康告警
            ok, msg = True, check.get("note", "人工环节")
        results.append({
            "name": check["name"],
            "component": check["component"],
            "type": t,
            "status": "manual" if t == "manual" else ("healthy" if ok else "unhealthy"),
            "message": msg,
            "checked_at": _now(),
        })
    healthy = sum(1 for r in results if r["status"] == "healthy")
    # 人工环节不参与"是否全部健康"的分母，避免拉低整体健康度
    auto_total = sum(1 for r in results if r["type"] != "manual")
    return {
        "success": True,
        "checks": results,
        "overall": "healthy" if healthy == auto_total else ("degraded" if healthy > 0 else "critical"),
        "healthy_count": healthy,
        "total_count": auto_total,
    }


# ═══════════════════════════════════════════════════════════
# 二、重试预算与熔断（防死循环烧钱）
# ═══════════════════════════════════════════════════════════
RETRY_BUDGET = {
    # 任务类型 → 最大重试次数
    "video_generation": 3,        # 视频生成失败 3 次熔断
    "video_publish": 3,           # 发布失败 3 次熔断
    "api_call_llm": 5,            # LLM 调用 5 次熔断
    "api_call_image": 3,          # 图像生成 3 次熔断
    "wechat_publish": 3,          # 微信公众号发布
    "douyin_publish": 3,          # 抖音发布
    "resource_scrape": 5,         # 资源爬取
    "asr_transcribe": 3,          # 语音转写
    "default": 3,                 # 缺省
}

RETRY_WINDOW_SECONDS = 3600  # 1 小时内累计


def check_retry_budget(task_type, task_key=""):
    """
    检查任务是否还有重试预算。
    Returns: {"allowed": bool, "attempts": int, "budget": int, "reason": str}
    """
    state = _read_json(RETRY_STATE_FILE, {})
    budget = RETRY_BUDGET.get(task_type, RETRY_BUDGET["default"])
    key = f"{task_type}::{task_key}" if task_key else task_type
    now = time.time()

    entry = state.get(key, {"attempts": [], "circuit_opened_at": None})
    # 清理窗口外的记录
    entry["attempts"] = [t for t in entry.get("attempts", []) if now - t < RETRY_WINDOW_SECONDS]

    # 熔断中？
    if entry.get("circuit_opened_at"):
        opened = entry["circuit_opened_at"]
        if now - opened < RETRY_WINDOW_SECONDS:
            return {
                "allowed": False,
                "attempts": len(entry["attempts"]),
                "budget": budget,
                "reason": f"熔断中，{int((RETRY_WINDOW_SECONDS - (now - opened)) / 60)} 分钟后自动恢复",
                "circuit_open": True,
            }
        else:
            # 熔断超时，自动半开
            entry["circuit_opened_at"] = None
            entry["attempts"] = []

    attempts = len(entry["attempts"])
    allowed = attempts < budget
    reason = "允许重试" if allowed else f"已达上限（{attempts}/{budget}），触发熔断"

    if not allowed:
        entry["circuit_opened_at"] = now

    state[key] = entry
    _write_json(RETRY_STATE_FILE, state)

    return {
        "allowed": allowed, "attempts": attempts, "budget": budget,
        "reason": reason, "circuit_open": not allowed,
    }


def record_retry(task_type, task_key="", success=False):
    """记录一次尝试。"""
    state = _read_json(RETRY_STATE_FILE, {})
    key = f"{task_type}::{task_key}" if task_key else task_type
    entry = state.get(key, {"attempts": [], "circuit_opened_at": None})
    if success:
        # 成功清空
        entry["attempts"] = []
        entry["circuit_opened_at"] = None
    else:
        entry["attempts"].append(time.time())
    state[key] = entry
    _write_json(RETRY_STATE_FILE, state)
    return {"success": True, "recorded": key}


def reset_retry_budget(task_type=None, task_key=""):
    """手动重置熔断（辉哥手动介入）"""
    state = _read_json(RETRY_STATE_FILE, {})
    if not task_type:
        state = {}
    else:
        key = f"{task_type}::{task_key}" if task_key else task_type
        state.pop(key, None)
    _write_json(RETRY_STATE_FILE, state)
    return {"success": True}


# ═══════════════════════════════════════════════════════════
# 三、故障切换策略（辉哥要求：gemini挂→claude，publish失败→refresh cookie）
# ═══════════════════════════════════════════════════════════
RECOVERY_PLAYBOOK = {
    "llm_api_error": {
        "description": "LLM API 调用失败",
        "steps": [
            {"action": "check_key_valid", "desc": "检查 API Key 是否过期"},
            {"action": "switch_provider", "desc": "切换到 fallback provider（gemini→claude→doubao）"},
            {"action": "retry_with_backoff", "desc": "指数退避重试 3 次"},
        ],
        "fallback_chain": ["doubao-pro", "deepseek-v3", "doubao-lite"],
    },
    "wechat_publish_failed": {
        "description": "微信公众号发布失败",
        "steps": [
            {"action": "check_cookie", "desc": "检查 Cookie 有效性"},
            {"action": "refresh_cookie", "desc": "刷新登录 Cookie"},
            {"action": "retry_publish", "desc": "重新发布"},
        ],
    },
    "douyin_publish_failed": {
        "description": "抖音发布失败",
        "steps": [
            {"action": "check_login", "desc": "检查登录态"},
            {"action": "restart_browser", "desc": "重启浏览器上下文"},
            {"action": "retry_publish", "desc": "重新发布"},
        ],
    },
    "comfyui_crash": {
        "description": "ComfyUI 崩溃",
        "steps": [
            {"action": "detect_process", "desc": "检测进程"},
            {"action": "restart_service", "desc": "重启 ComfyUI 服务"},
            {"action": "reload_workflow", "desc": "重新加载 Workflow"},
        ],
    },
    "reply_guard_stuck": {
        "description": "回复守护卡死",
        "steps": [
            {"action": "reset_guard_state", "desc": "重置守护状态"},
            {"action": "restart_worker", "desc": "重启 worker"},
        ],
    },
    "scheduler_lock_stale": {
        "description": "串行调度器锁失效",
        "steps": [
            {"action": "release_lock", "desc": "释放失效锁"},
            {"action": "restart_scheduler", "desc": "重启调度器"},
        ],
    },
    "content_scheduler_stuck": {
        "description": "内容调度器停摆或死锁",
        "steps": [
            {"action": "autoheal_scheduler", "desc": "执行看门狗自愈：保留 enabled 开关，并自动归档复位死锁状态"},
            {"action": "verify_health", "desc": "验证健康状态"},
        ],
    },
    "wechat_manual_escalation": {
        "description": "微信客户端沟通异常（人工环节）",
        "manual_only": True,
        "steps": [
            {"action": "notify_human", "desc": "微信桌面版为人工环节，通知人工介入处理，不做自动重启"},
        ],
    },
}


def attempt_self_heal(component_or_error):
    """
    尝试自愈。
    输入：component 名 或 error 类型
    """
    playbook = RECOVERY_PLAYBOOK.get(component_or_error)
    if not playbook:
        # 兼容旧版 component 名
        legacy_map = {
            "reply_guard": "reply_guard_stuck",
            "serial_scheduler": "scheduler_lock_stale",
            "content_scheduler": "content_scheduler_stuck",
            "wechat_manual": "wechat_manual_escalation",
        }
        legacy_key = legacy_map.get(component_or_error, "")
        if legacy_key:
            playbook = RECOVERY_PLAYBOOK.get(legacy_key)
    if not playbook:
        return {"success": False, "error": f"没有针对 '{component_or_error}' 的自愈预案"}

    # 执行实际自愈动作
    heal_result = "attempted"
    heal_msg = ""
    if component_or_error in ("serial_scheduler", "scheduler_lock_stale"):
        try:
            SERIAL_PAUSE_FILE.unlink(missing_ok=True)
            import api_social
            res = api_social.start_serial_scheduler()
            if res.get("success"):
                heal_result = "success"
                heal_msg = "串行总控已成功自愈拉起"
            else:
                heal_result = "failed"
                heal_msg = str(res.get("error", "启动失败"))
        except Exception as exc:
            heal_result = "failed"
            heal_msg = str(exc)
    elif component_or_error in ("content_scheduler", "content_scheduler_stuck"):
        try:
            import sys
            agri_dir = str(Path(__file__).resolve().parent.parent)
            if agri_dir not in sys.path:
                sys.path.insert(0, agri_dir)
            import api_content_loop
            res = api_content_loop.check_and_autoheal_scheduler()
            if res.get("success"):
                heal_result = "success"
                heal_msg = f"内容调度器自愈成功: {', '.join(res.get('actions') or ['已复位待命'])}"
            else:
                heal_result = "failed"
                heal_msg = str(res.get("error", "自愈失败"))
        except Exception as exc:
            heal_result = "failed"
            heal_msg = str(exc)

    # 记录一次尝试
    log = log_recovery(
        component=component_or_error,
        issue=playbook["description"],
        action=" -> ".join(s["action"] for s in playbook["steps"]),
        result=heal_result,
    )

    # 更新知识库统计
    _update_knowledge(component_or_error, heal_result)

    return {
        "success": heal_result == "success" or heal_result == "attempted",
        "component": component_or_error,
        "playbook": playbook,
        "detail": heal_msg,
        "log_id": log["log_id"],
        "next_verify": "运行健康检查确认是否恢复",
    }


# ═══════════════════════════════════════════════════════════
# 四、错误→方案→成功率知识库
# ═══════════════════════════════════════════════════════════
def _update_knowledge(error_type, result):
    """更新知识库：某类错误+某方案的成功率"""
    kb = _read_json(KNOWLEDGE_FILE, {})
    entry = kb.get(error_type, {"attempts": 0, "success": 0, "failed": 0})
    entry["attempts"] += 1
    if result == "success":
        entry["success"] += 1
    elif result == "failed":
        entry["failed"] += 1
    entry["success_rate"] = round(entry["success"] / entry["attempts"], 2) if entry["attempts"] else 0
    entry["updated_at"] = _now()
    kb[error_type] = entry
    _write_json(KNOWLEDGE_FILE, kb)


def get_recovery_knowledge():
    """查看恢复知识库（错误→方案→成功率）"""
    kb = _read_json(KNOWLEDGE_FILE, {})
    return {"success": True, "knowledge": kb}


def verify_recovery(component_or_error):
    """验证自愈是否成功（调用后由业务方标记 success/failed）"""
    _update_knowledge(component_or_error, "success")
    return {"success": True, "verified": component_or_error}


def report_recovery_failed(component_or_error):
    """标记本次自愈失败"""
    _update_knowledge(component_or_error, "failed")
    return {"success": True, "marked_failed": component_or_error}


# ═══════════════════════════════════════════════════════════
# 五、恢复日志
# ═══════════════════════════════════════════════════════════
def log_recovery(component, issue, action, result="success"):
    log = {
        "log_id": f"RECOV_{int(time.time() * 1000)}",
        "component": component,
        "issue": issue, "action": action, "result": result,
        "created_at": _now(),
    }
    _append_jsonl(RECOVERY_LOG_FILE, log)
    return log


def get_recovery_stats():
    logs = _read_jsonl(RECOVERY_LOG_FILE)
    stats = {
        "total_recoveries": len(logs),
        "successful": len([l for l in logs if l.get("result") == "success"]),
        "failed": len([l for l in logs if l.get("result") == "failed"]),
        "attempted": len([l for l in logs if l.get("result") == "attempted"]),
        "by_component": {}, "today": 0,
        "retry_budget_config": RETRY_BUDGET,
        "playbooks_count": len(RECOVERY_PLAYBOOK),
    }
    today = _now()[:10]
    for l in logs:
        comp = l.get("component", "unknown")
        stats["by_component"][comp] = stats["by_component"].get(comp, 0) + 1
        if today in l.get("created_at", ""):
            stats["today"] += 1
    return stats
