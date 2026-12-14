"""
审计中心 · Evolution Agent（进化官 v2.0）
职责：
  1. 数据回收管道：视频播放量 / 土地成交率 / 客户身份成交率
  2. 数据驱动调权：视频选题、土地面积、客户身份权重
  3. 只允许修改 4 类配置文件（禁改代码 / 禁 Shell）：
     - evolution_prompts.json   （Prompt 模板）
     - workflow_weights.json    （选题/资源权重）
     - model_routing.json       （成本路由，Cost Agent 也写）
     - policy_rules.json        （策略规则）
  4. 情报资产 / 深度研究（旧版保留）
  5. 飞书 Wiki 同步（旧版保留）
"""
import json, time
from datetime import datetime
from pathlib import Path
from collections import defaultdict

DATA_DIR = Path.home() / ".openclaw" / "workspace" / "audit"
DATA_DIR.mkdir(parents=True, exist_ok=True)

# 旧版文件（保留兼容）
RULES_FILE = DATA_DIR / "evolution_rules.json"
INTEL_ASSETS_FILE = DATA_DIR / "intelligence_assets.jsonl"
RESEARCH_FILE = DATA_DIR / "research_tasks.jsonl"

# 新版：数据回收 + 调权
VIDEO_METRICS_FILE = DATA_DIR / "video_metrics.jsonl"       # 视频播放量回收
LAND_DEALS_FILE    = DATA_DIR / "land_deals.jsonl"           # 土地成交追踪
CUSTOMER_DEALS_FILE = DATA_DIR / "customer_deals.jsonl"      # 客户成交追踪

# 4 类只允许写的配置文件
PROMPTS_CONFIG_FILE   = DATA_DIR / "evolution_prompts.json"
WEIGHTS_CONFIG_FILE   = DATA_DIR / "workflow_weights.json"
ROUTING_CONFIG_FILE   = DATA_DIR / "model_routing.json"
POLICY_RULES_FILE     = DATA_DIR / "policy_rules.json"

WHITELIST_CONFIG_FILES = {
    "prompts":  PROMPTS_CONFIG_FILE,
    "weights":  WEIGHTS_CONFIG_FILE,
    "routing":  ROUTING_CONFIG_FILE,
    "policy":   POLICY_RULES_FILE,
}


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
# 一、数据回收管道
# ═══════════════════════════════════════════════════════════
def record_video_metrics(video_id, topic, topic_category, views=0, likes=0, comments=0, shares=0):
    """
    记录视频播放数据（辉哥例子：选题A 2000 vs 选题B 12万）
    """
    row = {
        "video_id": video_id,
        "topic": topic,
        "topic_category": topic_category,  # 例：种植技术 / 土地流转 / 政策科普
        "views": int(views), "likes": int(likes),
        "comments": int(comments), "shares": int(shares),
        "engagement_rate": round((likes + comments + shares) / max(views, 1) * 100, 2),
        "created_at": _now(),
    }
    _append_jsonl(VIDEO_METRICS_FILE, row)
    return {"success": True, "recorded": row}


def record_land_deal(area, city, listed_at="", deal_at="", is_deal=False, revenue=0):
    """
    记录土地成交数据（辉哥例子：50亩以下 1% vs 300亩以上 16%）
    """
    row = {
        "area": float(area) if area else 0,
        "city": city,
        "area_bucket": _bucket_area(float(area) if area else 0),
        "listed_at": listed_at or _now(),
        "deal_at": deal_at,
        "is_deal": bool(is_deal),
        "revenue": float(revenue) if revenue else 0,
        "created_at": _now(),
    }
    _append_jsonl(LAND_DEALS_FILE, row)
    return {"success": True, "recorded": row}


def _bucket_area(area):
    """土地面积分桶（辉哥指定分档）"""
    if area <= 0:
        return "unknown"
    if area < 50:
        return "50亩以下"
    if area < 100:
        return "50-100亩"
    if area < 300:
        return "100-300亩"
    if area < 1000:
        return "300-1000亩"
    return "1000亩以上"


def record_customer_deal(customer_type, source_channel, is_deal=False, revenue=0, note=""):
    """
    记录客户成交数据（辉哥例子：合作社 25% vs 散户 2%）
    """
    row = {
        "customer_type": customer_type,     # 合作社/散户/家庭农场/政府/企业
        "source_channel": source_channel,   # douyin/wechat_channels/wechat_customer_service
        "is_deal": bool(is_deal),
        "revenue": float(revenue) if revenue else 0,
        "note": note,
        "created_at": _now(),
    }
    _append_jsonl(CUSTOMER_DEALS_FILE, row)
    return {"success": True, "recorded": row}


# ═══════════════════════════════════════════════════════════
# 二、数据分析（回归 / 分组统计）
# ═══════════════════════════════════════════════════════════
def analyze_video_topics(min_samples=3):
    """
    分析视频选题表现，返回按类别的平均表现
    """
    metrics = _read_jsonl(VIDEO_METRICS_FILE)
    by_cat = defaultdict(lambda: {"count": 0, "views": 0, "likes": 0, "engagement": 0.0})
    for m in metrics:
        cat = m.get("topic_category", "unknown")
        b = by_cat[cat]
        b["count"] += 1
        b["views"] += m.get("views", 0)
        b["likes"] += m.get("likes", 0)
        b["engagement"] += m.get("engagement_rate", 0)

    ranking = []
    for cat, b in by_cat.items():
        if b["count"] < min_samples:
            continue
        ranking.append({
            "category": cat,
            "sample_count": b["count"],
            "avg_views": round(b["views"] / b["count"]),
            "avg_likes": round(b["likes"] / b["count"]),
            "avg_engagement_rate": round(b["engagement"] / b["count"], 2),
        })
    ranking.sort(key=lambda x: x["avg_views"], reverse=True)
    return {"success": True, "ranking": ranking, "total_samples": len(metrics), "min_samples_required": min_samples}


def analyze_land_area_buckets(min_samples=3):
    """按面积分桶统计成交率"""
    deals = _read_jsonl(LAND_DEALS_FILE)
    by_bucket = defaultdict(lambda: {"total": 0, "deals": 0, "revenue": 0.0})
    for d in deals:
        b = by_bucket[d.get("area_bucket", "unknown")]
        b["total"] += 1
        if d.get("is_deal"):
            b["deals"] += 1
            b["revenue"] += d.get("revenue", 0)
    ranking = []
    for bucket, b in by_bucket.items():
        if b["total"] < min_samples:
            continue
        deal_rate = b["deals"] / b["total"] if b["total"] else 0
        ranking.append({
            "area_bucket": bucket,
            "sample_count": b["total"],
            "deal_count": b["deals"],
            "deal_rate": round(deal_rate * 100, 2),
            "total_revenue": round(b["revenue"], 2),
        })
    ranking.sort(key=lambda x: x["deal_rate"], reverse=True)
    return {"success": True, "ranking": ranking}


def analyze_customer_types(min_samples=3):
    """按客户身份统计成交率"""
    deals = _read_jsonl(CUSTOMER_DEALS_FILE)
    by_type = defaultdict(lambda: {"total": 0, "deals": 0, "revenue": 0.0})
    for d in deals:
        b = by_type[d.get("customer_type", "unknown")]
        b["total"] += 1
        if d.get("is_deal"):
            b["deals"] += 1
            b["revenue"] += d.get("revenue", 0)
    ranking = []
    for ctype, b in by_type.items():
        if b["total"] < min_samples:
            continue
        deal_rate = b["deals"] / b["total"] if b["total"] else 0
        ranking.append({
            "customer_type": ctype,
            "sample_count": b["total"],
            "deal_count": b["deals"],
            "deal_rate": round(deal_rate * 100, 2),
            "total_revenue": round(b["revenue"], 2),
        })
    ranking.sort(key=lambda x: x["deal_rate"], reverse=True)
    return {"success": True, "ranking": ranking}


# ═══════════════════════════════════════════════════════════
# 三、生成调权建议（辉哥审批后才写配置）
# ═══════════════════════════════════════════════════════════
def generate_weight_proposals():
    """
    生成 3 类调权建议，辉哥审批后才落盘。

    v10.42（辉哥 2026-08-17 审计修复）：对比当前已落盘权重，若与 proposed 一致
    则标记 `unchanged: true`，避免无新数据时反复产出冻结建议。
    """
    video = analyze_video_topics()
    land = analyze_land_area_buckets()
    customer = analyze_customer_types()

    proposals = []

    # 读取当前白名单的现状用于对比
    cur_weights_all = _read_json(WEIGHTS_CONFIG_FILE, {})

    # 1. 视频选题调权
    if video.get("ranking"):
        top = video["ranking"][:3]
        worst = video["ranking"][-2:] if len(video["ranking"]) > 3 else []
        weights = {}
        for i, r in enumerate(top):
            weights[r["category"]] = round(1.0 + (0.5 - i * 0.15), 2)  # 1.5, 1.35, 1.20
        for r in worst:
            weights[r["category"]] = 0.7
        cur = cur_weights_all.get("video_topics", {})
        proposals.append({
            "type": "video_topic_weight",
            "title": "视频选题权重调整",
            "reason": f"基于 {video['total_samples']} 条数据回收：{top[0]['category']} 平均播放 {top[0]['avg_views']}",
            "proposed_weights": weights,
            "target_config": "weights",
            "target_key": "video_topics",
            "unchanged": weights == cur,
        })

    # 2. 土地面积调权
    if land.get("ranking"):
        top = land["ranking"][:2]
        weights = {}
        for i, r in enumerate(top):
            weights[r["area_bucket"]] = round(1.5 - i * 0.2, 2)
        cur = cur_weights_all.get("land_area_priority", {})
        proposals.append({
            "type": "land_area_priority",
            "title": "土地采集优先级调整",
            "reason": f"面积分桶成交率：{top[0]['area_bucket']} {top[0]['deal_rate']}%",
            "proposed_weights": weights,
            "target_config": "weights",
            "target_key": "land_area_priority",
            "unchanged": weights == cur,
        })

    # 3. 客户身份调权
    if customer.get("ranking"):
        top = customer["ranking"][:2]
        weights = {}
        for i, r in enumerate(top):
            weights[r["customer_type"]] = round(1.5 - i * 0.2, 2)
        cur = cur_weights_all.get("customer_type_priority", {})
        proposals.append({
            "type": "customer_priority",
            "title": "客户线索优先级调整",
            "reason": f"客户身份成交率：{top[0]['customer_type']} {top[0]['deal_rate']}%",
            "proposed_weights": weights,
            "target_config": "weights",
            "target_key": "customer_type_priority",
            "unchanged": weights == cur,
        })

    return {
        "success": True,
        "proposals": proposals,
        "generated_at": _now(),
        "note": "辉哥审批后调用 apply_proposal 落盘",
    }


def apply_proposal(proposal, approver="wanghui"):
    """
    落地一条调权建议到 whitelist 配置文件。
    严格限制：只能写入 WHITELIST_CONFIG_FILES 中的 4 类文件。

    v10.42（辉哥 2026-08-17 审计修复）：unchanged 的建议直接返回，不写入 history，
    避免 45 天无新数据时反复产出冻结建议污染审计历史。
    """
    # 数据无变化时直接返回，不写 history
    if proposal.get("unchanged"):
        return {
            "success": True,
            "no_op": True,
            "reason": "proposal 与当前白名单一致，无需落盘",
            "target_config": proposal.get("target_config"),
            "target_key": proposal.get("target_key"),
        }
    target = proposal.get("target_config")
    if target not in WHITELIST_CONFIG_FILES:
        return {"success": False, "error": f"禁止写入非白名单配置：{target}"}
    file_path = WHITELIST_CONFIG_FILES[target]
    key = proposal.get("target_key")
    if not key:
        return {"success": False, "error": "target_key 必填"}

    config = _read_json(file_path, {})
    old = config.get(key)
    config[key] = proposal.get("proposed_weights") or {}
    config.setdefault("_history", []).append({
        "key": key,
        "old": old,
        "new": config[key],
        "reason": proposal.get("reason", ""),
        "approver": approver,
        "applied_at": _now(),
    })
    # 仅保留最近 100 条历史
    config["_history"] = config["_history"][-100:]
    _write_json(file_path, config)

    return {"success": True, "target_config": target, "target_key": key,
            "old": old, "new": config[key], "applied_at": _now()}


def list_config_files():
    """列出 4 类白名单配置文件的当前内容"""
    result = {}
    for name, path in WHITELIST_CONFIG_FILES.items():
        result[name] = {
            "path": str(path),
            "exists": path.exists(),
            "content": _read_json(path, {}) if path.exists() else {},
        }
    return {"success": True, "configs": result}


# ═══════════════════════════════════════════════════════════
# 四、旧版规则/情报/研究/飞书（兼容保留）
# ═══════════════════════════════════════════════════════════
def list_evolution_rules():
    rules = _read_json(RULES_FILE, {"rules": []})
    return {"success": True, "rules": rules.get("rules", [])}


def add_evolution_rule(name, trigger, action, priority=0):
    rules = _read_json(RULES_FILE, {"rules": []})
    rule = {
        "rule_id": f"RULE_{int(time.time() * 1000)}",
        "name": name, "trigger_condition": trigger, "action": action,
        "priority": priority, "enabled": True,
        "success_count": 0, "fail_count": 0,
        "created_at": _now(),
    }
    rules["rules"].append(rule)
    _write_json(RULES_FILE, rules)
    return {"success": True, "rule": rule}


def update_evolution_rule(rule_id, updates):
    rules = _read_json(RULES_FILE, {"rules": []})
    for r in rules["rules"]:
        if r.get("rule_id") == rule_id:
            r.update(updates)
            _write_json(RULES_FILE, rules)
            return {"success": True, "rule": r}
    return {"success": False, "error": "规则不存在"}


def ingest_intelligence(source, title, content, tags=None, value_score=0):
    asset = {
        "asset_id": f"INTEL_{int(time.time() * 1000)}",
        "source": source, "title": title, "content": content,
        "value_score": value_score, "tags": tags or [],
        "reviewed": False, "published_to_feishu": False,
        "created_at": _now(),
    }
    _append_jsonl(INTEL_ASSETS_FILE, asset)
    return {"success": True, "asset": asset}


def list_intelligence(reviewed=None, limit=50, offset=0):
    assets = _read_jsonl(INTEL_ASSETS_FILE)
    if reviewed is not None:
        assets = [a for a in assets if a.get("reviewed") == reviewed]
    assets.sort(key=lambda x: x.get("value_score", 0), reverse=True)
    return {"assets": assets[offset:offset + limit], "total": len(assets)}


def review_intelligence(asset_id, approved=True, note=""):
    assets = _read_jsonl(INTEL_ASSETS_FILE)
    for a in assets:
        if a.get("asset_id") == asset_id:
            a["reviewed"] = True
            a["approved"] = approved
            a["review_note"] = note
            Path(INTEL_ASSETS_FILE).write_text(
                "\n".join(json.dumps(x, ensure_ascii=False) for x in assets) + "\n"
            )
            return {"success": True, "asset": a}
    return {"success": False, "error": "情报不存在"}


def publish_to_feishu(asset_id):
    assets = _read_jsonl(INTEL_ASSETS_FILE)
    for a in assets:
        if a.get("asset_id") == asset_id:
            a["published_to_feishu"] = True
            Path(INTEL_ASSETS_FILE).write_text(
                "\n".join(json.dumps(x, ensure_ascii=False) for x in assets) + "\n"
            )
            return {"success": True, "asset": a}
    return {"success": False, "error": "情报不存在"}


def start_research(topic, sources=None, depth="medium"):
    task = {
        "task_id": f"RESEARCH_{int(time.time() * 1000)}",
        "topic": topic, "sources": sources or [], "depth": depth,
        "status": "started", "progress": 0, "result": "", "references": [],
        "created_at": _now(), "updated_at": _now(),
    }
    _append_jsonl(RESEARCH_FILE, task)
    return {"success": True, "task": task}


def get_research_progress(task_id):
    tasks = _read_jsonl(RESEARCH_FILE)
    for t in tasks:
        if t.get("task_id") == task_id:
            return {"success": True, "task": t}
    return {"success": False, "error": "研究任务不存在"}


def list_research(limit=20):
    tasks = _read_jsonl(RESEARCH_FILE)
    tasks.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return {"success": True, "tasks": tasks[:limit], "total": len(tasks)}


def get_feishu_wiki_list():
    return {"success": True, "wikis": [
        {"id": "wiki_1", "name": "农业政策库", "node_count": 45},
        {"id": "wiki_2", "name": "种植技术库", "node_count": 120},
        {"id": "wiki_3", "name": "资源信息库", "node_count": 89},
        {"id": "wiki_4", "name": "运营复盘库", "node_count": 32},
    ]}


def get_feishu_wiki_node(wiki_id, node_id=""):
    return {"success": True, "wiki_id": wiki_id, "node": {"title": "示例节点", "content": "知识节点内容", "children": []}}


def sync_to_feishu_wiki(wiki_id, title, content):
    return {"success": True, "wiki_id": wiki_id, "title": title, "synced_at": _now()}


def get_evolution_stats():
    rules = _read_json(RULES_FILE, {"rules": []})
    assets = _read_jsonl(INTEL_ASSETS_FILE)
    tasks = _read_jsonl(RESEARCH_FILE)
    video_metrics = _read_jsonl(VIDEO_METRICS_FILE)
    land_deals = _read_jsonl(LAND_DEALS_FILE)
    customer_deals = _read_jsonl(CUSTOMER_DEALS_FILE)

    return {
        "total_rules": len(rules.get("rules", [])),
        "active_rules": len([r for r in rules.get("rules", []) if r.get("enabled")]),
        "total_intelligence": len(assets),
        "reviewed_intelligence": len([a for a in assets if a.get("reviewed")]),
        "published_to_feishu": len([a for a in assets if a.get("published_to_feishu")]),
        "total_research": len(tasks),
        "completed_research": len([t for t in tasks if t.get("status") == "completed"]),
        "video_metrics_count": len(video_metrics),
        "land_deals_count": len(land_deals),
        "customer_deals_count": len(customer_deals),
        "whitelist_configs": len(WHITELIST_CONFIG_FILES),
    }
