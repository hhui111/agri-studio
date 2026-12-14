"""
土地事业部 · 数据处理 Agent
资源信息清洗、结构化、完整度评分、可信度评分、信息商品评分
"""
import json, re, time, os
from datetime import datetime
from pathlib import Path
from uuid import uuid4

DATA_DIR = Path.home() / ".openclaw" / "workspace" / "resource_management"
DATA_DIR.mkdir(parents=True, exist_ok=True)
PROFILE_FILE = DATA_DIR / "customer_profiles.jsonl"
UPLOAD_DIR = DATA_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

TYPE_PREFIX = {"land": "TD", "water": "SY", "farmhouse": "NF", "farm": "TN", "facility": "SS", "demand": "XQ"}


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


# ── YLH 编号生成 ──
def _generate_ylh_id(resource_type, profiles):
    prefix = TYPE_PREFIX.get(resource_type, "ZZ")
    max_num = 0
    for p in profiles:
        yid = p.get("ylh_id", "")
        if yid.startswith(prefix):
            try:
                num = int(yid[len(prefix):])
                max_num = max(max_num, num)
            except ValueError:
                pass
    return f"{prefix}{max_num + 1:04d}"


# ── 完整度评分 ──
COMPLETENESS_FIELDS = {
    "land": ["title", "region", "address", "area", "price", "contact_name", "phone"],
    "water": ["title", "region", "address", "area", "price", "contact_name", "phone"],
    "farmhouse": ["title", "region", "address", "area", "price", "contact_name", "phone"],
    "farm": ["title", "region", "address", "area", "price", "contact_name", "phone"],
    "facility": ["title", "region", "address", "price", "contact_name", "phone"],
    "demand": ["title", "region", "area_need", "budget", "contact_name", "phone"],
}

COMPLETENESS_WEIGHTS = {
    "title": 0.12, "region": 0.10, "address": 0.15, "area": 0.10,
    "price": 0.13, "contact_name": 0.10, "phone": 0.15, "wechat": 0.05,
    "images": 0.05, "description": 0.05,
}


def calc_completeness(profile):
    """计算信息完整度 0-1"""
    rtype = profile.get("resource_type", "land")
    required = COMPLETENESS_FIELDS.get(rtype, COMPLETENESS_FIELDS["land"])
    score = 0.0
    total_weight = 0.0

    for field, weight in COMPLETENESS_WEIGHTS.items():
        total_weight += weight
        if field == "images":
            imgs = profile.get("images", []) or profile.get("media", [])
            if imgs and len(imgs) > 0:
                score += weight
        elif field == "description":
            desc = profile.get("description", "") or profile.get("detail", "")
            if desc and len(str(desc)) > 20:
                score += weight
        else:
            val = profile.get(field, "")
            if val and str(val).strip():
                score += weight

    return round(min(score / max(total_weight, 0.01), 1.0), 2)


# ── 可信度评分 ──
def calc_trust_score(profile):
    """计算可信度 0-1"""
    score = 0.5  # 基础分

    # 联系方式完整性
    has_phone = bool(profile.get("phone", "").strip())
    has_wechat = bool(profile.get("wechat", "").strip())
    if has_phone and has_wechat:
        score += 0.15
    elif has_phone:
        score += 0.08

    # 图片数量
    imgs = profile.get("images", []) or profile.get("media", [])
    if len(imgs) >= 3:
        score += 0.15
    elif len(imgs) >= 1:
        score += 0.08

    # 地址明确度
    addr = profile.get("address", "")
    if len(str(addr)) > 10:
        score += 0.10
    elif len(str(addr)) > 3:
        score += 0.05

    # 价格明确
    price = profile.get("price", "")
    if price and str(price).strip():
        score += 0.10

    return round(min(score, 1.0), 2)


# ── 信息商品评分 ──
def calc_commodity_score(profile):
    """综合信息商品评分 0-100"""
    completeness = profile.get("completeness", 0) or calc_completeness(profile)
    trust = profile.get("trust_score", 0) or calc_trust_score(profile)

    score = completeness * 40 + trust * 40

    # 图片加分
    imgs = profile.get("images", []) or profile.get("media", [])
    score += min(len(imgs) * 2, 10)

    # 地区明确加分
    region = profile.get("region", "")
    if len(str(region)) > 4:
        score += 5

    # 稀缺度 (粗略：价格明确且面积明确)
    if profile.get("price") and profile.get("area"):
        score += 5

    return round(min(score, 100), 0)


# ── 风险等级 ──
def calc_risk_level(profile):
    """评估风险等级"""
    score = 0
    # 缺少联系方式
    if not profile.get("phone") and not profile.get("wechat"):
        score += 30
    # 缺少图片
    imgs = profile.get("images", []) or profile.get("media", [])
    if not imgs:
        score += 20
    # 地址过于模糊
    addr = profile.get("address", "")
    if len(str(addr)) < 5:
        score += 20
    # 价格异常
    price = str(profile.get("price", ""))
    if price and ("面议" in price or "待定" in price):
        score += 10

    if score >= 50:
        return "high"
    elif score >= 25:
        return "medium"
    return "low"


# ── 资源建档 ──
def create_profile(resource_type, fields, media_files=None, sensitive_files=None):
    """创建资源档案"""
    profiles = _read_jsonl(PROFILE_FILE)
    ylh_id = _generate_ylh_id(resource_type, profiles)

    profile = {
        "ylh_id": ylh_id,
        "resource_type": resource_type,
        "title": fields.get("title", ""),
        "region": fields.get("region", ""),
        "address": fields.get("address", ""),
        "area": fields.get("area", ""),
        "price": fields.get("price", ""),
        "contact_name": fields.get("contact_name", ""),
        "phone": fields.get("phone", ""),
        "wechat": fields.get("wechat", ""),
        "id_card": fields.get("id_card", ""),
        "description": fields.get("description", ""),
        "detail": fields.get("detail", ""),
        "images": media_files or [],
        "sensitive_images": sensitive_files or [],
        "source_platform": fields.get("source_platform", ""),
        "source_link": fields.get("source_link", ""),
        "status": "cleaning",
        "feishu_status": "not_synced",
        "created_at": _now(),
        "updated_at": _now(),
    }

    # 计算评分
    profile["completeness"] = calc_completeness(profile)
    profile["trust_score"] = calc_trust_score(profile)
    profile["commodity_score"] = calc_commodity_score(profile)
    profile["risk_level"] = calc_risk_level(profile)

    profiles.append(profile)
    _write_jsonl(PROFILE_FILE, profiles)
    return profile


def get_profiles(resource_type=None, status=None, limit=50, offset=0):
    """获取资源档案列表"""
    profiles = _read_jsonl(PROFILE_FILE)
    if resource_type:
        profiles = [p for p in profiles if p.get("resource_type") == resource_type]
    if status:
        profiles = [p for p in profiles if p.get("status") == status]
    profiles.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    total = len(profiles)
    return {"profiles": profiles[offset : offset + limit], "total": total}


def get_profile(ylh_id):
    """获取单个资源档案"""
    profiles = _read_jsonl(PROFILE_FILE)
    for p in profiles:
        if p.get("ylh_id") == ylh_id:
            return p
    return None


def update_profile(ylh_id, updates):
    """更新资源档案"""
    profiles = _read_jsonl(PROFILE_FILE)
    updated = None
    for p in profiles:
        if p.get("ylh_id") == ylh_id:
            p.update(updates)
            p["updated_at"] = _now()
            # 重新计算评分
            p["completeness"] = calc_completeness(p)
            p["trust_score"] = calc_trust_score(p)
            p["commodity_score"] = calc_commodity_score(p)
            p["risk_level"] = calc_risk_level(p)
            updated = p
            break
    if updated:
        _write_jsonl(PROFILE_FILE, profiles)
    return updated


def delete_profile(ylh_id):
    """删除资源档案"""
    profiles = _read_jsonl(PROFILE_FILE)
    profiles = [p for p in profiles if p.get("ylh_id") != ylh_id]
    _write_jsonl(PROFILE_FILE, profiles)
    return True


def generate_detail(ylh_id):
    """AI 生成资源详情描述"""
    profile = get_profile(ylh_id)
    if not profile:
        return {"success": False, "error": "资源不存在"}

    # 构建详情文本
    rtype = profile.get("resource_type", "land")
    type_label = {"land": "土地", "water": "水域", "farmhouse": "农房", "farm": "田园农场", "facility": "农业设施", "demand": "需求"}.get(rtype, "资源")

    parts = [f"【{type_label}资源】"]
    if profile.get("title"):
        parts.append(f"标题：{profile['title']}")
    if profile.get("region"):
        parts.append(f"位置：{profile['region']}")
    if profile.get("address"):
        parts.append(f"地址：{profile['address']}")
    if profile.get("area"):
        parts.append(f"面积：{profile['area']}")
    if profile.get("price"):
        parts.append(f"价格：{profile['price']}")
    if profile.get("description"):
        parts.append(f"描述：{profile['description']}")

    detail = "\n".join(parts)
    profile["detail"] = detail
    profile["updated_at"] = _now()
    update_profile(ylh_id, {"detail": detail})

    return {"success": True, "detail": detail, "ylh_id": ylh_id}


def get_stats():
    """获取资源统计"""
    profiles = _read_jsonl(PROFILE_FILE)
    stats = {
        "total": len(profiles),
        "by_type": {},
        "by_status": {},
        "listed": 0,
        "high_value": 0,
        "avg_completeness": 0.0,
        "avg_commodity_score": 0.0,
    }
    for p in profiles:
        rt = p.get("resource_type", "unknown")
        st = p.get("status", "raw")
        stats["by_type"][rt] = stats["by_type"].get(rt, 0) + 1
        stats["by_status"][st] = stats["by_status"].get(st, 0) + 1
        if st in ("listed", "pay_per_view", "member_only"):
            stats["listed"] += 1
        if p.get("commodity_score", 0) >= 70:
            stats["high_value"] += 1
        stats["avg_completeness"] += p.get("completeness", 0)
        stats["avg_commodity_score"] += p.get("commodity_score", 0)

    if stats["total"] > 0:
        stats["avg_completeness"] = round(stats["avg_completeness"] / stats["total"], 2)
        stats["avg_commodity_score"] = round(stats["avg_commodity_score"] / stats["total"], 1)

    return stats
