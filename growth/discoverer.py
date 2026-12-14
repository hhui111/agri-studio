"""
增长事业部 · 线索发现 Agent
抖音/视频号曝光调度、评论/私信线索提取、搜索发现
"""
import json, time, re, os, subprocess
from datetime import datetime, timedelta
from pathlib import Path

DATA_DIR = Path.home() / ".openclaw" / "workspace" / "growth"
DATA_DIR.mkdir(parents=True, exist_ok=True)
LEADS_FILE = DATA_DIR / "leads.jsonl"
EXPOSURE_LOG_FILE = DATA_DIR / "exposure_logs.jsonl"

# 曝光调度状态文件
SCHEDULER_STATE = DATA_DIR / "scheduler_state.json"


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


def _append_jsonl(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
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


# ── 线索提取 ──
PHONE_PATTERN = re.compile(r"1[3-9]\d{9}")
WECHAT_PATTERN = re.compile(r"[a-zA-Z][a-zA-Z0-9_-]{5,19}")


def extract_lead(platform, user_id, username, content, source_type="comment"):
    """从互动内容中提取线索"""
    phones = list(set(PHONE_PATTERN.findall(content)))
    wechats = []
    for m in WECHAT_PATTERN.finditer(content):
        w = m.group()
        if not w.isdigit() and len(w) >= 6:
            wechats.append(w)
    wechats = list(set(wechats))

    # 意向识别
    intent = "咨询"
    if any(kw in content for kw in ["找地", "租地", "求租", "需要", "想要"]):
        intent = "找地"
    elif any(kw in content for kw in ["卖", "出租", "转让", "出售"]):
        intent = "卖地/出租"
    elif any(kw in content for kw in ["价格", "多少钱", "费用"]):
        intent = "询价"

    lead = {
        "lead_id": f"LEAD_{int(time.time() * 1000)}",
        "source": platform,
        "platform_user_id": user_id,
        "platform_username": username,
        "content": content,
        "phones": phones,
        "wechats": wechats,
        "intent": intent,
        "source_type": source_type,
        "status": "new",
        "collected_at": _now(),
    }
    _append_jsonl(LEADS_FILE, lead)
    try:
        import service_plane
        service_plane.note_case("comment", content or "", intent, subject=str(username or "")[:40])
    except Exception:
        pass
    return lead


def list_leads(status=None, source=None, limit=50, offset=0):
    """列出线索"""
    leads = _read_jsonl(LEADS_FILE)
    if status:
        leads = [l for l in leads if l.get("status") == status]
    if source:
        leads = [l for l in leads if l.get("source") == source]
    leads.sort(key=lambda x: x.get("collected_at", ""), reverse=True)
    total = len(leads)
    return {"leads": leads[offset : offset + limit], "total": total}


def get_lead(lead_id):
    """获取单条线索"""
    leads = _read_jsonl(LEADS_FILE)
    for l in leads:
        if l.get("lead_id") == lead_id:
            return l
    return None


def update_lead(lead_id, updates):
    """更新线索"""
    leads = _read_jsonl(LEADS_FILE)
    for l in leads:
        if l.get("lead_id") == lead_id:
            l.update(updates)
            l["updated_at"] = _now()
            from pathlib import Path
            Path(LEADS_FILE).write_text(
                "\n".join(json.dumps(l, ensure_ascii=False) for l in leads) + "\n"
            )
            return l
    return None


def export_leads(format="csv"):
    """导出线索"""
    leads = _read_jsonl(LEADS_FILE)
    if format == "csv":
        import csv, io
        output = io.StringIO()
        if leads:
            writer = csv.DictWriter(output, fieldnames=leads[0].keys())
            writer.writeheader()
            writer.writerows(leads)
        return {"success": True, "data": output.getvalue(), "total": len(leads)}
    return {"success": True, "leads": leads, "total": len(leads)}


# ── 曝光调度状态 ──
def get_scheduler_state():
    """获取曝光调度器状态"""
    state = _read_json(SCHEDULER_STATE, {
        "douyin": {"running": False, "account": "", "started_at": ""},
        "wechat_channels": {"running": False, "account": "", "started_at": ""},
        "serial_scheduler": {"running": False, "mode": "stopped"},
        "last_updated": _now(),
    })
    return state


def set_scheduler_state(component, updates):
    """更新调度器状态"""
    state = _read_json(SCHEDULER_STATE, {})
    if component not in state:
        state[component] = {}
    state[component].update(updates)
    state["last_updated"] = _now()
    _write_json(SCHEDULER_STATE, state)
    return state


# ── 曝光历史 ──
def log_exposure(platform, account_id, action, detail=""):
    """记录曝光操作"""
    log = {
        "log_id": f"EXP_{int(time.time() * 1000)}",
        "platform": platform,
        "account_id": account_id,
        "action": action,
        "detail": detail,
        "timestamp": _now(),
    }
    _append_jsonl(EXPOSURE_LOG_FILE, log)
    return log


def get_exposure_logs(limit=50, offset=0):
    """获取曝光日志"""
    logs = _read_jsonl(EXPOSURE_LOG_FILE)
    logs.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
    total = len(logs)
    return {"logs": logs[offset : offset + limit], "total": total}


def get_today_exposure_stats():
    """今日曝光统计"""
    today = _now()[:10]
    logs = _read_jsonl(EXPOSURE_LOG_FILE)
    today_logs = [l for l in logs if today in l.get("timestamp", "")]

    stats = {
        "total_actions": len(today_logs),
        "douyin": len([l for l in today_logs if l.get("platform") == "douyin"]),
        "wechat_channels": len([l for l in today_logs if l.get("platform") == "wechat_channels"]),
        "videos_watched": len([l for l in today_logs if l.get("action") == "watch"]),
        "likes": len([l for l in today_logs if l.get("action") == "like"]),
        "comments": len([l for l in today_logs if l.get("action") == "comment"]),
        "follows": len([l for l in today_logs if l.get("action") == "follow"]),
        "leads_found": len([l for l in _read_jsonl(LEADS_FILE) if today in l.get("collected_at", "")]),
    }
    return stats


def get_discoverer_stats():
    """线索发现统计"""
    leads = _read_jsonl(LEADS_FILE)
    stats = {
        "total_leads": len(leads),
        "by_source": {},
        "by_intent": {},
        "by_status": {},
        "today_new": 0,
    }
    today = _now()[:10]
    for l in leads:
        src = l.get("source", "unknown")
        intent = l.get("intent", "未知")
        st = l.get("status", "new")
        stats["by_source"][src] = stats["by_source"].get(src, 0) + 1
        stats["by_intent"][intent] = stats["by_intent"].get(intent, 0) + 1
        stats["by_status"][st] = stats["by_status"].get(st, 0) + 1
        if today in l.get("collected_at", ""):
            stats["today_new"] += 1
    return stats
