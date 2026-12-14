"""
土地事业部 · 发布 Agent
小程序资源上架、下架、推荐、同步
"""
import json, math, time
from datetime import datetime
from pathlib import Path

from .processor import get_profiles, get_profile, update_profile, _read_jsonl, _write_jsonl, PROFILE_FILE

DATA_DIR = Path.home() / ".openclaw" / "workspace" / "resource_management"
LISTING_FILE = DATA_DIR / "miniprogram_listings.jsonl"
MINIPROGRAM_DIR = DATA_DIR / "miniprogram_assets"
MINIPROGRAM_DIR.mkdir(parents=True, exist_ok=True)


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ── 小程序上架管理 ──
def list_resource(ylh_id, listing_config=None):
    """
    将资源上架到小程序
    listing_config: { price, member_tier, recommended, sort_order }
    """
    profile = get_profile(ylh_id)
    if not profile:
        return {"success": False, "error": "资源不存在"}

    config = listing_config or {}
    try:
        single_pay_price = round(float(config.get("single_pay_price", 9.9)), 2)
    except (TypeError, ValueError):
        return {"success": False, "error": "单次信息价格必须是数字"}
    if not math.isfinite(single_pay_price) or single_pay_price < 0:
        return {"success": False, "error": "单次信息价格必须是非负有限数字"}
    member_tier = config.get("member_tier", "free")
    if member_tier not in {"free", "monthly", "yearly"}:
        return {"success": False, "error": "会员可见等级仅支持 free/monthly/yearly"}
    listing = {
        "listing_id": f"LIST_{int(time.time() * 1000)}",
        "ylh_id": ylh_id,
        "title": config.get("title") or profile.get("title", ""),
        "resource_type": profile.get("resource_type", ""),
        "region": profile.get("region", ""),
        # 公共上架记录默认只暴露区域；详细地址和联系方式留在付费权益链路。
        "address": config.get("public_address") or profile.get("region", ""),
        "area": profile.get("area", ""),
        "price": profile.get("price", ""),
        "description": config.get("description") or profile.get("detail", ""),
        "images": profile.get("images", []),
        # 付费配置
        "single_pay_price": single_pay_price,
        "member_tier_required": member_tier,  # free/monthly/yearly
        "is_recommended": config.get("recommended", False),
        "sort_order": config.get("sort_order", 0),
        # 状态
        "status": "listed",
        "view_count": 0,
        "pay_count": 0,
        "listed_at": _now(),
        "updated_at": _now(),
    }

    listings = _read_jsonl(LISTING_FILE)
    # 检查是否已上架
    existing = [l for l in listings if l.get("ylh_id") != ylh_id]
    existing.append(listing)
    _write_jsonl(LISTING_FILE, existing)

    # 更新资源状态
    update_profile(ylh_id, {"status": "listed", "updated_at": _now()})

    return {"success": True, "listing": listing}


def delist_resource(ylh_id):
    """下架资源"""
    listings = _read_jsonl(LISTING_FILE)
    listings = [l for l in listings if l.get("ylh_id") != ylh_id]
    _write_jsonl(LISTING_FILE, listings)

    update_profile(ylh_id, {"status": "delisted", "updated_at": _now()})
    return {"success": True}


def get_listings(status=None, resource_type=None, limit=20, offset=0):
    """获取小程序上架列表"""
    listings = _read_jsonl(LISTING_FILE)
    if status:
        listings = [l for l in listings if l.get("status") == status]
    if resource_type:
        listings = [l for l in listings if l.get("resource_type") == resource_type]
    listings.sort(key=lambda x: x.get("listed_at", ""), reverse=True)
    total = len(listings)
    return {"listings": listings[offset : offset + limit], "total": total}


def get_listing(ylh_id):
    """获取单个上架资源"""
    listings = _read_jsonl(LISTING_FILE)
    for l in listings:
        if l.get("ylh_id") == ylh_id:
            return l
    return None


def update_listing(ylh_id, updates):
    """更新上架配置"""
    allowed = {
        "title", "address", "description", "images", "single_pay_price",
        "member_tier_required", "is_recommended", "sort_order", "status",
        "view_count", "pay_count",
    }
    updates = {key: value for key, value in (updates or {}).items() if key in allowed}
    if "single_pay_price" in updates:
        try:
            price = round(float(updates["single_pay_price"]), 2)
        except (TypeError, ValueError):
            return {"success": False, "error": "单次信息价格必须是数字"}
        if not math.isfinite(price) or price < 0:
            return {"success": False, "error": "单次信息价格必须是非负有限数字"}
        updates["single_pay_price"] = price
    if updates.get("member_tier_required") not in (None, "free", "monthly", "yearly"):
        return {"success": False, "error": "会员可见等级仅支持 free/monthly/yearly"}
    listings = _read_jsonl(LISTING_FILE)
    for l in listings:
        if l.get("ylh_id") == ylh_id:
            l.update(updates)
            l["updated_at"] = _now()
            _write_jsonl(LISTING_FILE, listings)
            return {"success": True, "listing": l}
    return {"success": False, "error": "上架记录不存在"}


def recommend_resource(ylh_id, recommend=True):
    """推荐/取消推荐资源"""
    return update_listing(ylh_id, {"is_recommended": recommend})


def set_listing_price(ylh_id, price, member_tier="free"):
    """设置资源付费价格和会员等级"""
    return update_listing(ylh_id, {
        "single_pay_price": price,
        "member_tier_required": member_tier,
    })


def get_miniprogram_sync_status():
    """获取小程序同步状态"""
    listings = _read_jsonl(LISTING_FILE)
    profiles = _read_jsonl(PROFILE_FILE)

    listed_count = len([l for l in listings if l.get("status") == "listed"])
    ready_count = len([p for p in profiles if p.get("status") in ("ready", "cleaning", "verifying")])

    return {
        "success": True,
        "total_resources": len(profiles),
        "listed_resources": listed_count,
        "ready_to_list": ready_count,
        "total_listings": len(listings),
        "last_sync": _now(),
    }


def get_public_assets():
    """获取公开素材池"""
    assets = []
    if MINIPROGRAM_DIR.exists():
        for f in MINIPROGRAM_DIR.iterdir():
            if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".mp4", ".mov"):
                assets.append({
                    "name": f.name,
                    "path": str(f),
                    "size": f.stat().st_size,
                    "type": "image" if f.suffix.lower() in (".jpg", ".jpeg", ".png") else "video",
                })
    return {"success": True, "assets": assets, "total": len(assets)}


def get_listing_stats():
    """上架统计"""
    listings = _read_jsonl(LISTING_FILE)
    stats = {
        "total": len(listings),
        "listed": 0,
        "pay_per_view": 0,
        "member_only": 0,
        "recommended": 0,
        "total_views": 0,
        "total_pays": 0,
        "by_type": {},
    }
    for l in listings:
        if l.get("status") == "listed":
            stats["listed"] += 1
        if l.get("member_tier_required") == "monthly":
            stats["member_only"] += 1
        if l.get("is_recommended"):
            stats["recommended"] += 1
        stats["total_views"] += l.get("view_count", 0)
        stats["total_pays"] += l.get("pay_count", 0)
        rt = l.get("resource_type", "unknown")
        stats["by_type"][rt] = stats["by_type"].get(rt, 0) + 1
    return stats
