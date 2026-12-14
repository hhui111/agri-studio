"""
审计中心 · Cost Agent（成本控制官 v2.0）
职责：
  1. Token/API 成本记账
  2. 模型路由（cheap/normal/premium 分级）
  3. 预算告警（每日阈值 100 元/月阈值 3000 元）
  4. 死循环熔断（配合 Recovery.RETRY_BUDGET）
  5. ROI 计算
"""
import json, time
from datetime import datetime, timedelta
from pathlib import Path

DATA_DIR = Path.home() / ".openclaw" / "workspace" / "audit"
DATA_DIR.mkdir(parents=True, exist_ok=True)
COST_LOG_FILE = DATA_DIR / "cost_logs.jsonl"
BUDGET_ALERT_FILE = DATA_DIR / "cost_alerts.jsonl"
ROUTING_CONFIG_FILE = DATA_DIR / "model_routing.json"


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
# 一、模型价格表
# ═══════════════════════════════════════════════════════════
MODEL_PRICES = {
    # 文本 LLM（元/1M tokens）
    "doubao-lite":   {"tier": "cheap",   "input": 0.3, "output": 0.6},
    "doubao-pro":    {"tier": "normal",  "input": 0.8, "output": 2.0},
    "doubao-1.5":    {"tier": "normal",  "input": 0.8, "output": 2.0},
    "deepseek-v3":   {"tier": "premium", "input": 1.0, "output": 2.0},
    "gpt-4o-mini":   {"tier": "normal",  "input": 1.05, "output": 4.2},
    "gpt-4o":        {"tier": "premium", "input": 17.5, "output": 70.0},
    "claude-sonnet": {"tier": "premium", "input": 21.0, "output": 105.0},
    # 图像/视频
    "seedream":  {"tier": "cheap",   "per_image": 0.2},
    "seedance":  {"tier": "normal",  "per_video": 2.0},
    "gemini-image":  {"tier": "cheap",   "per_image": 0.15},
    "doubao-seedream": {"tier": "cheap", "per_image": 0.2},
    # 语音
    "edge_tts":  {"tier": "cheap",   "per_char": 0.00001},
    "openai_tts":{"tier": "normal",  "per_char": 0.00015},
}


# ═══════════════════════════════════════════════════════════
# 二、模型路由（主力：豆包/DeepSeek；备用：GPT/Claude）
# ═══════════════════════════════════════════════════════════
DEFAULT_ROUTING = {
    "task_types": {
        "title_optimize":    {"tier": "cheap",   "model": "gemini-3-flash", "fallback": ["gemma4:31b", "gemini-2.5-flash"]},
        "short_rewrite":     {"tier": "normal",  "model": "gemini-3.8-flash-tiered", "fallback": []},
        "tag_extract":       {"tier": "cheap",   "model": "gemini-3-flash", "fallback": ["gemma4:31b", "gemini-2.5-flash"]},
        "article_write":     {"tier": "normal",  "model": "gemini-3.8-flash-tiered", "fallback": []},
        "video_script":      {"tier": "normal",  "model": "gemini-3.8-flash-tiered", "fallback": []},
        "customer_reply":    {"tier": "normal",  "model": "gemini-3-flash", "fallback": ["gemma4:31b", "gemini-2.5-flash"]},
        "hotspot_analysis":  {"tier": "normal",  "model": "gemini-3.8-flash-tiered", "fallback": ["gpt-oss:120b", "gemini-2.5-pro"]},
        "deal_analysis":     {"tier": "premium", "model": "claude-sonnet-4-6", "fallback": ["gpt-oss:120b", "gemini-2.5-pro"]},
        "business_decision": {"tier": "premium", "model": "claude-sonnet-4-6", "fallback": ["nemotron-3-ultra", "gemini-2.5-pro"]},
        "policy_verify":     {"tier": "premium", "model": "claude-sonnet-4-6", "fallback": ["gpt-oss:120b", "gemini-2.5-pro"]},
        "image_generate":    {"tier": "cheap",   "model": "gemini-3.1-flash-image", "fallback": ["gemini-3-pro-image-preview"]},
        "video_generate":    {"tier": "normal",  "model": "google-flow-veo", "fallback": []},
        "tts_short":         {"tier": "cheap",   "model": "edge_tts", "fallback": []},
        "tts_long":          {"tier": "cheap",   "model": "edge_tts", "fallback": []},
    },
    "budget": {
        "daily_limit_yuan": 100.0,
        "monthly_limit_yuan": 3000.0,
        "warn_at_percent": 80,   # 80% 时告警
        "hard_stop_at_percent": 120,  # 超预算 20% 强制熔断
    },
}


def _ensure_routing_config():
    if not ROUTING_CONFIG_FILE.exists():
        _write_json(ROUTING_CONFIG_FILE, DEFAULT_ROUTING)
    return _read_json(ROUTING_CONFIG_FILE, DEFAULT_ROUTING)


def route_task(task_type, force_tier=None):
    """
    根据任务类型路由到合适的模型。
    Returns: {"model": str, "tier": str, "fallback": [...], "reason": str, "allowed": bool}
    """
    config = _ensure_routing_config()
    task_map = config.get("task_types", {})
    route = task_map.get(task_type)
    if not route:
        # 未知任务默认走 cheap
        route = {"tier": "cheap", "model": "doubao-lite", "fallback": []}

    tier = force_tier or route.get("tier", "cheap")
    model = route.get("model", "doubao-lite")
    fallback = route.get("fallback", [])

    # 检查预算
    budget_status = check_budget_status()
    allowed = True
    reason = f"路由至 {tier} 层 · {model}"

    if budget_status["daily_exceeded_hard"]:
        allowed = False
        reason = f"⛔ 日预算超 120% 硬熔断（今日已花 ¥{budget_status['today_cost']:.2f}/¥{budget_status['daily_limit']:.2f}）"
    elif budget_status["monthly_exceeded_hard"]:
        allowed = False
        reason = f"⛔ 月预算超 120% 硬熔断（本月已花 ¥{budget_status['month_cost']:.2f}/¥{budget_status['monthly_limit']:.2f}）"
    elif budget_status["daily_warn"] and tier == "premium":
        # 预算 80% 后 premium 降级
        model = fallback[0] if fallback else "doubao-pro"
        tier = "normal"
        reason = f"⚠️ 日预算达告警线，premium 降级为 {model}"

    return {
        "success": True,
        "task_type": task_type,
        "tier": tier,
        "model": model,
        "fallback": fallback,
        "allowed": allowed,
        "reason": reason,
        "budget_status": budget_status,
    }


# ═══════════════════════════════════════════════════════════
# 三、预算状态
# ═══════════════════════════════════════════════════════════
def check_budget_status():
    """检查当前预算使用状态"""
    config = _ensure_routing_config()
    budget = config.get("budget", DEFAULT_ROUTING["budget"])
    daily_limit = float(budget.get("daily_limit_yuan", 100))
    monthly_limit = float(budget.get("monthly_limit_yuan", 3000))
    warn_pct = float(budget.get("warn_at_percent", 80))
    hard_pct = float(budget.get("hard_stop_at_percent", 120))

    today = get_cost_summary("today")
    month = get_cost_summary("month")

    today_cost = today.get("total_cost", 0)
    month_cost = month.get("total_cost", 0)

    daily_percent = (today_cost / daily_limit * 100) if daily_limit else 0
    monthly_percent = (month_cost / monthly_limit * 100) if monthly_limit else 0

    return {
        "today_cost": round(today_cost, 4),
        "month_cost": round(month_cost, 4),
        "daily_limit": daily_limit,
        "monthly_limit": monthly_limit,
        "daily_percent": round(daily_percent, 1),
        "monthly_percent": round(monthly_percent, 1),
        "daily_warn": daily_percent >= warn_pct,
        "daily_exceeded_hard": daily_percent >= hard_pct,
        "monthly_warn": monthly_percent >= warn_pct,
        "monthly_exceeded_hard": monthly_percent >= hard_pct,
        "warn_at_percent": warn_pct,
        "hard_stop_at_percent": hard_pct,
    }


def _check_and_record_alert():
    """检查是否需要告警并记录"""
    status = check_budget_status()
    alerts = []
    if status["daily_exceeded_hard"]:
        alerts.append({"level": "critical", "type": "daily_budget", "msg": f"日预算超 120%（¥{status['today_cost']:.2f}/¥{status['daily_limit']:.2f}）已硬熔断"})
    elif status["daily_warn"]:
        alerts.append({"level": "warn", "type": "daily_budget", "msg": f"日预算超 {status['warn_at_percent']}%（¥{status['today_cost']:.2f}/¥{status['daily_limit']:.2f}）"})
    if status["monthly_exceeded_hard"]:
        alerts.append({"level": "critical", "type": "monthly_budget", "msg": f"月预算超 120%（¥{status['month_cost']:.2f}/¥{status['monthly_limit']:.2f}）已硬熔断"})
    elif status["monthly_warn"]:
        alerts.append({"level": "warn", "type": "monthly_budget", "msg": f"月预算超 {status['warn_at_percent']}%（¥{status['month_cost']:.2f}/¥{status['monthly_limit']:.2f}）"})
    for a in alerts:
        a["created_at"] = _now()
        _append_jsonl(BUDGET_ALERT_FILE, a)
    return alerts


# ═══════════════════════════════════════════════════════════
# 四、成本记账
# ═══════════════════════════════════════════════════════════
def log_cost(service, tokens_in=0, tokens_out=0, count=1, task_type=""):
    price = MODEL_PRICES.get(service, {})
    if "per_image" in price:
        cost = price["per_image"] * count
    elif "per_video" in price:
        cost = price["per_video"] * count
    elif "per_char" in price:
        cost = price["per_char"] * count
    else:
        cost = (tokens_in * price.get("input", 0) + tokens_out * price.get("output", 0)) / 1_000_000

    log = {
        "log_id": f"COST_{int(time.time() * 1000)}",
        "service": service,
        "task_type": task_type,
        "tier": price.get("tier", "unknown"),
        "tokens_in": tokens_in, "tokens_out": tokens_out, "count": count,
        "cost_estimate": round(cost, 6),
        "created_at": _now(),
    }
    _append_jsonl(COST_LOG_FILE, log)

    # 每次记账检查预算告警
    _check_and_record_alert()

    return log


def get_cost_summary(period="today"):
    logs = _read_jsonl(COST_LOG_FILE)
    if period == "today":
        today = _now()[:10]
        logs = [l for l in logs if today in l.get("created_at", "")]
    elif period == "week":
        week_ago = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
        logs = [l for l in logs if l.get("created_at", "") >= week_ago]
    elif period == "month":
        month_ago = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")
        logs = [l for l in logs if l.get("created_at", "") >= month_ago]

    by_service, by_tier, by_task = {}, {}, {}
    total_cost, total_tokens = 0.0, 0

    for l in logs:
        svc = l.get("service", "unknown")
        tier = l.get("tier", "unknown")
        task = l.get("task_type", "") or "unspecified"
        cost = l.get("cost_estimate", 0)
        by_service[svc] = by_service.get(svc, 0) + cost
        by_tier[tier] = by_tier.get(tier, 0) + cost
        by_task[task] = by_task.get(task, 0) + cost
        total_cost += cost
        total_tokens += l.get("tokens_in", 0) + l.get("tokens_out", 0)

    return {
        "period": period,
        "total_cost": round(total_cost, 4),
        "total_tokens": total_tokens,
        "total_calls": len(logs),
        "by_service": {k: round(v, 4) for k, v in by_service.items()},
        "by_tier": {k: round(v, 4) for k, v in by_tier.items()},
        "by_task_type": {k: round(v, 4) for k, v in by_task.items()},
    }


def get_recent_alerts(limit=20):
    alerts = _read_jsonl(BUDGET_ALERT_FILE)
    alerts.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return {"alerts": alerts[:limit], "total": len(alerts)}


# ═══════════════════════════════════════════════════════════
# 五、ROI
# ═══════════════════════════════════════════════════════════
def get_roi_estimate():
    orders_file = Path.home() / ".openclaw" / "workspace" / "growth" / "orders.jsonl"
    revenue = 0.0
    if orders_file.exists():
        for line in orders_file.read_text().strip().split("\n"):
            if line.strip():
                try:
                    o = json.loads(line)
                    if o.get("paid"):
                        revenue += o.get("amount", 0)
                except Exception:
                    continue

    cost_summary = get_cost_summary("month")
    total_cost = cost_summary["total_cost"]

    return {
        "period": "本月",
        "revenue": round(revenue, 2),
        "cost": round(total_cost, 4),
        "roi": round((revenue - total_cost) / max(total_cost, 0.0001), 2) if total_cost > 0 else 0,
        "profitable": revenue > total_cost,
    }


def get_cost_stats():
    return {
        "today": get_cost_summary("today"),
        "week": get_cost_summary("week"),
        "month": get_cost_summary("month"),
        "roi": get_roi_estimate(),
        "budget_status": check_budget_status(),
        "routing_config": _ensure_routing_config(),
        "recent_alerts": get_recent_alerts(10),
    }
