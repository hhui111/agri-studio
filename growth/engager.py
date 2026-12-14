"""
增长事业部 · 触达 Agent
自动回复(评论/私信)、微信沟通、回复草稿、熔断机制
"""
import json, time
from datetime import datetime
from pathlib import Path

DATA_DIR = Path.home() / ".openclaw" / "workspace" / "growth"
DATA_DIR.mkdir(parents=True, exist_ok=True)
REPLY_TASKS_FILE = DATA_DIR / "reply_tasks.jsonl"
REPLY_QUEUE_FILE = DATA_DIR / "reply_queue.json"
GUARD_STATE_FILE = DATA_DIR / "guard_state.json"


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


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


def _write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _read_json(path, default=None):
    if not Path(path).exists():
        return default if default is not None else {}
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return default if default is not None else {}


def _write_json(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2))


# ── 回复任务管理 ──
REPLY_TEMPLATES = {
    "greeting": "您好！我是芋灵辉农业信息的运营人员。看到您对农业资源感兴趣，有什么可以帮您的？",
    "land_inquiry": "您好！关于土地资源，我们有全国各地的最新信息。请问您想找哪个地区的土地？大概需要多少面积？",
    "price_inquiry": "您好！具体价格需要根据位置、面积、配套设施等综合评估。方便的话可以留个联系方式，我给您详细介绍。",
    "contact_request": "好的！您方便留个手机号或者微信号吗？我让我们专业顾问联系您，给您提供更详细的资源信息。",
    "mini_program_guide": "您可以在微信搜索「芋灵辉农业信息」小程序，上面有海量农业资源信息，可以直接查看和联系！",
    "follow_up": "您好！之前和您沟通过农业资源的事情，最近有一些新的优质资源上线，不知道您还有兴趣吗？",
}


def create_reply_task(lead_id, platform, message_type, original_text, reply_template="greeting"):
    """创建回复任务"""
    reply_text = REPLY_TEMPLATES.get(reply_template, REPLY_TEMPLATES["greeting"])
    task = {
        "task_id": f"REPLY_{int(time.time() * 1000)}",
        "lead_id": lead_id,
        "platform": platform,
        "message_type": message_type,
        "original_text": original_text,
        "reply_text": reply_text,
        "reply_template": reply_template,
        "status": "pending",
        "feedback": "",
        "sent_at": "",
        "created_at": _now(),
    }
    tasks = _read_jsonl(REPLY_TASKS_FILE)
    tasks.append(task)
    _write_jsonl(REPLY_TASKS_FILE, tasks)
    return task


def get_reply_candidates(platform=None, limit=20):
    """获取待回复候选"""
    from .discoverer import _read_jsonl as _rl, LEADS_FILE
    leads = _rl(LEADS_FILE)
    candidates = [l for l in leads if l.get("status") == "new"]
    if platform:
        candidates = [l for l in candidates if l.get("source") == platform]
    candidates.sort(key=lambda x: x.get("collected_at", ""), reverse=True)
    return {"candidates": candidates[:limit], "total": len(candidates)}


def get_reply_work_queue(limit=20):
    """获取回复工作队列"""
    tasks = _read_jsonl(REPLY_TASKS_FILE)
    pending = [t for t in tasks if t.get("status") == "pending"]
    pending.sort(key=lambda x: x.get("created_at", ""))
    return {"queue": pending[:limit], "total_pending": len(pending)}


def submit_reply_feedback(task_id, feedback, status="reviewed"):
    """提交回复反馈"""
    tasks = _read_jsonl(REPLY_TASKS_FILE)
    for t in tasks:
        if t.get("task_id") == task_id:
            t["feedback"] = feedback
            t["status"] = status
            _write_jsonl(REPLY_TASKS_FILE, tasks)
            return {"success": True, "task": t}
    return {"success": False, "error": "任务不存在"}


def mark_reply_sent(task_id):
    """标记回复已发送"""
    tasks = _read_jsonl(REPLY_TASKS_FILE)
    for t in tasks:
        if t.get("task_id") == task_id:
            t["status"] = "sent"
            t["sent_at"] = _now()
            _write_jsonl(REPLY_TASKS_FILE, tasks)
            return {"success": True, "task": t}
    return {"success": False, "error": "任务不存在"}


def get_reply_stats():
    """回复统计"""
    tasks = _read_jsonl(REPLY_TASKS_FILE)
    stats = {
        "total": len(tasks),
        "pending": len([t for t in tasks if t.get("status") == "pending"]),
        "sent": len([t for t in tasks if t.get("status") == "sent"]),
        "reviewed": len([t for t in tasks if t.get("status") == "reviewed"]),
        "failed": len([t for t in tasks if t.get("status") == "failed"]),
    }
    return stats


# ── 熔断/守护机制 ──
def get_guard_health():
    """获取回复守护健康状态"""
    state = _read_json(GUARD_STATE_FILE, {
        "status": "healthy",
        "circuit_breaker": "closed",
        "consecutive_failures": 0,
        "max_failures": 5,
        "cooldown_until": "",
        "last_check": _now(),
    })
    return state


def reset_guard():
    """重置守护状态"""
    _write_json(GUARD_STATE_FILE, {
        "status": "healthy",
        "circuit_breaker": "closed",
        "consecutive_failures": 0,
        "max_failures": 5,
        "cooldown_until": "",
        "last_check": _now(),
    })
    return {"success": True}


def trip_circuit_breaker(reason=""):
    """触发熔断"""
    _write_json(GUARD_STATE_FILE, {
        "status": "tripped",
        "circuit_breaker": "open",
        "consecutive_failures": 5,
        "max_failures": 5,
        "cooldown_until": (datetime.now() + __import__("datetime").timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S"),
        "reason": reason,
        "last_check": _now(),
    })
    return {"success": True, "warning": "熔断已触发，30分钟内暂停自动回复"}


# ── 微信沟通任务 ──
# 单一事实源：队列的读写与合规校验统一走 api_social，避免出现第二套
# 无合规闸的影子实现。历史上这里曾直连 DATA_DIR/wechat_mission_queue.json，
# 既绕过 _validate_wechat_mission，也和执行端真正读取的
# ~/.openclaw/skills/wechat-auto/resources/MISSION_QUEUE.json 不是同一个文件。
def _api_social():
    import importlib
    return importlib.import_module("api_social")


def get_wechat_mission_queue():
    """获取微信任务队列（委托 api_social，与执行端同一份文件）"""
    try:
        return {"success": True, "queue": _api_social().get_wechat_mission_queue()}
    except Exception as e:
        return {"success": False, "error": f"读取微信任务队列失败: {e}", "queue": []}


def save_wechat_mission_queue(missions):
    """保存微信任务队列（委托 api_social，复用同一套合规校验）"""
    try:
        res = _api_social().save_wechat_mission_queue(missions or [])
        errors = res.get("errors") or []
        return {
            "success": bool(res.get("success")),
            "errors": errors,
            "queue": res.get("queue", []),
            "error": "；".join(errors) if errors else "",
        }
    except Exception as e:
        return {"success": False, "error": f"保存微信任务队列失败: {e}", "errors": [str(e)]}
