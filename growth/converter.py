"""
增长事业部 · 转化 Agent
付费转化：单次付费 → 月度会员 → 年度会员 → 中介服务
订单管理、会员管理、转化漏斗
"""
import json, math, time, uuid
from datetime import datetime
from pathlib import Path

DATA_DIR = Path.home() / ".openclaw" / "workspace" / "growth"
DATA_DIR.mkdir(parents=True, exist_ok=True)
ORDERS_FILE = DATA_DIR / "orders.jsonl"
MEMBERS_FILE = DATA_DIR / "members.jsonl"
CONVERSIONS_FILE = DATA_DIR / "conversions.jsonl"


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


def _money(value, field="amount"):
    try:
        amount = round(float(value), 2)
    except (TypeError, ValueError):
        raise ValueError(f"{field} 必须是数字")
    if not math.isfinite(amount) or amount < 0:
        raise ValueError(f"{field} 必须是非负有限数字")
    return amount


# ── 订单管理 ──
def create_order(customer_id, resource_id, order_type="single_pay", amount=9.9):
    """创建订单"""
    customer_id = str(customer_id or "").strip()
    resource_id = str(resource_id or "").strip()
    if not customer_id:
        raise ValueError("customer_id 不能为空")
    if order_type not in {"single_pay", "monthly", "yearly", "intermediary"}:
        raise ValueError("不支持的订单类型")
    if order_type == "single_pay" and not resource_id:
        raise ValueError("单次信息订单必须指定 resource_id")
    amount = _money(amount)
    orders = _read_jsonl(ORDERS_FILE)
    order = {
        "order_id": f"ORD_{uuid.uuid4().hex[:16]}",
        "customer_id": customer_id,
        "resource_id": resource_id,
        "order_type": order_type,
        "amount": amount,
        "paid": False,
        "paid_at": "",
        "refunded": False,
        "created_at": _now(),
    }
    orders.append(order)
    _write_jsonl(ORDERS_FILE, orders)
    return order


def mark_order_paid(order_id):
    """标记订单已支付"""
    orders = _read_jsonl(ORDERS_FILE)
    for o in orders:
        if o.get("order_id") == order_id:
            if o.get("refunded"):
                return {"success": False, "error": "已退款订单不能标记支付"}
            if o.get("paid"):
                return {"success": True, "order": o, "idempotent": True}
            o["paid"] = True
            o["paid_at"] = _now()
            _write_jsonl(ORDERS_FILE, orders)
            from .crm import get_customer, update_customer
            customer = get_customer(o.get("customer_id", "")) or {}
            updates = {
                "total_spent": round(float(customer.get("total_spent") or 0) + float(o.get("amount") or 0), 2),
            }
            if o.get("order_type") == "single_pay" and customer.get("tier", "free") == "free":
                updates["tier"] = "single_pay"
            update_customer(o.get("customer_id", ""), updates)
            if o.get("order_type") == "single_pay" and o.get("resource_id"):
                from land import publisher
                listing = publisher.get_listing(o["resource_id"])
                if listing:
                    publisher.update_listing(o["resource_id"], {"pay_count": int(listing.get("pay_count", 0)) + 1})
            try:
                log_conversion("", o.get("customer_id", ""), o.get("order_type", "single_pay"), o.get("amount", 0))
            except OSError:
                # 支付主账已落盘；次要转化日志不可反向把成功支付报成失败。
                o["conversion_log_pending"] = True
            return {"success": True, "order": o}
    return {"success": False, "error": "订单不存在"}


def refund_order(order_id):
    """退款"""
    orders = _read_jsonl(ORDERS_FILE)
    for o in orders:
        if o.get("order_id") == order_id:
            if not o.get("paid"):
                return {"success": False, "error": "未支付订单不能退款"}
            if o.get("refunded"):
                return {"success": True, "order": o, "idempotent": True}
            o["refunded"] = True
            o["refunded_at"] = _now()
            _write_jsonl(ORDERS_FILE, orders)
            from .crm import get_customer, update_customer
            customer = get_customer(o.get("customer_id", "")) or {}
            update_customer(o.get("customer_id", ""), {
                "total_spent": max(0, round(float(customer.get("total_spent") or 0) - float(o.get("amount") or 0), 2)),
            })
            if o.get("order_type") == "single_pay" and o.get("resource_id"):
                from land import publisher
                listing = publisher.get_listing(o["resource_id"])
                if listing:
                    publisher.update_listing(o["resource_id"], {"pay_count": max(0, int(listing.get("pay_count", 0)) - 1)})
            return {"success": True, "order": o}
    return {"success": False, "error": "订单不存在"}


def list_orders(customer_id=None, order_type=None, paid=None, limit=50, offset=0):
    """列出订单"""
    orders = _read_jsonl(ORDERS_FILE)
    if customer_id:
        orders = [o for o in orders if o.get("customer_id") == customer_id]
    if order_type:
        orders = [o for o in orders if o.get("order_type") == order_type]
    if paid is not None:
        orders = [o for o in orders if o.get("paid") == paid]
    orders.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    total = len(orders)
    return {"orders": orders[offset : offset + limit], "total": total}


def get_order_stats():
    """订单统计"""
    orders = _read_jsonl(ORDERS_FILE)
    paid = [o for o in orders if o.get("paid")]
    refunded = [o for o in orders if o.get("refunded")]

    stats = {
        "total_orders": len(orders),
        "paid_orders": len(paid),
        "refunded_orders": len(refunded),
        "total_revenue": sum(o.get("amount", 0) for o in paid),
        "by_type": {},
        "today_orders": 0,
        "today_revenue": 0.0,
    }
    today = _now()[:10]
    for o in orders:
        ot = o.get("order_type", "unknown")
        stats["by_type"][ot] = stats["by_type"].get(ot, 0) + 1
        if today in o.get("created_at", ""):
            stats["today_orders"] += 1
            if o.get("paid"):
                stats["today_revenue"] += o.get("amount", 0)

    return stats


# ── 会员管理 ──
def create_member(customer_id, tier="monthly", months=1, amount=0):
    """创建会员"""
    customer_id = str(customer_id or "").strip()
    if not customer_id:
        raise ValueError("customer_id 不能为空")
    if tier not in {"monthly", "yearly"}:
        raise ValueError("会员等级仅支持 monthly/yearly")
    try:
        months = int(months)
    except (TypeError, ValueError):
        raise ValueError("months 必须是整数")
    if months < 1 or months > 120:
        raise ValueError("months 必须在 1-120 之间")
    amount = _money(amount)
    members = _read_jsonl(MEMBERS_FILE)
    start = datetime.now()
    expire = start + __import__("datetime").timedelta(days=30 * months)

    member = {
        "member_id": f"MEM_{uuid.uuid4().hex[:16]}",
        "customer_id": customer_id,
        "tier": tier,
        "view_quota": 30 if tier == "monthly" else 999,
        "view_used": 0,
        "amount": amount,
        "start_at": start.strftime("%Y-%m-%d"),
        "expire_at": expire.strftime("%Y-%m-%d"),
        "auto_renew": False,
        "status": "active",
        "created_at": _now(),
    }
    members.append(member)
    _write_jsonl(MEMBERS_FILE, members)

    # 更新客户 tier
    from .crm import update_customer
    paid_orders = [
        order for order in _read_jsonl(ORDERS_FILE)
        if order.get("customer_id") == customer_id
        and order.get("paid")
        and not order.get("refunded")
    ]
    total_spent = round(sum(float(order.get("amount") or 0) for order in paid_orders) + float(amount or 0), 2)
    update_customer(customer_id, {"tier": tier, "total_spent": total_spent})

    return member


def get_member(customer_id):
    """获取会员信息"""
    members = _read_jsonl(MEMBERS_FILE)
    for m in members:
        if m.get("customer_id") == customer_id and m.get("status") == "active":
            return m
    return None


def check_member_status(customer_id):
    """检查会员状态"""
    member = get_member(customer_id)
    if not member:
        return {"is_member": False, "tier": "free", "member": None}

    expire = member.get("expire_at", "")
    is_expired = expire < _now()[:10] if expire else False

    if is_expired:
        members = _read_jsonl(MEMBERS_FILE)
        for m in members:
            if m.get("member_id") == member["member_id"]:
                m["status"] = "expired"
                _write_jsonl(MEMBERS_FILE, members)
                break
        return {"is_member": False, "tier": "free", "member": member, "expired": True}

    return {
        "is_member": True,
        "tier": member["tier"],
        "member": member,
        "view_remaining": member["view_quota"] - member["view_used"],
    }


def use_view_quota(customer_id):
    """消耗一次查看配额"""
    status = check_member_status(customer_id)
    if not status.get("is_member"):
        return {"success": False, "error": "非会员或会员已过期"}
    member = get_member(customer_id)
    if not member:
        return {"success": False, "error": "非会员"}

    if member["view_used"] >= member["view_quota"]:
        return {"success": False, "error": "查看次数已用完"}

    members = _read_jsonl(MEMBERS_FILE)
    for m in members:
        if m.get("member_id") == member["member_id"]:
            m["view_used"] += 1
            _write_jsonl(MEMBERS_FILE, members)
            return {"success": True, "remaining": m["view_quota"] - m["view_used"]}

    return {"success": False, "error": "更新失败"}


def list_members(tier=None, status="active", limit=50, offset=0):
    """列出会员"""
    members = _read_jsonl(MEMBERS_FILE)
    if tier:
        members = [m for m in members if m.get("tier") == tier]
    if status:
        members = [m for m in members if m.get("status") == status]
    members.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    total = len(members)
    return {"members": members[offset : offset + limit], "total": total}


def get_member_stats():
    """会员统计"""
    members = _read_jsonl(MEMBERS_FILE)
    active = [m for m in members if m.get("status") == "active"]

    stats = {
        "total_members": len(members),
        "active_members": len(active),
        "monthly": len([m for m in active if m.get("tier") == "monthly"]),
        "yearly": len([m for m in active if m.get("tier") == "yearly"]),
        "total_revenue": sum(m.get("amount", 0) for m in members),
        "expiring_soon": len([m for m in active if m.get("expire_at", "") <=
                              (datetime.now() + __import__("datetime").timedelta(days=7)).strftime("%Y-%m-%d")]),
    }
    return stats


# ── 转化漏斗 ──
def get_conversion_funnel():
    """获取转化漏斗数据"""
    from .discoverer import _read_jsonl as _rl, LEADS_FILE
    from .crm import _read_jsonl as _rl2, CUSTOMERS_FILE

    leads = _rl(LEADS_FILE)
    customers = _rl2(CUSTOMERS_FILE)
    orders = _read_jsonl(ORDERS_FILE)
    members = _read_jsonl(MEMBERS_FILE)

    funnel = {
        "impressions": len(leads),
        "leads": len([l for l in leads if l.get("status") != "new"]),
        "customers": len(customers),
        "paid_users": len(set(o.get("customer_id", "") for o in orders if o.get("paid"))),
        "members": len([m for m in members if m.get("status") == "active"]),
        "conversion_rates": {},
    }

    if funnel["impressions"] > 0:
        funnel["conversion_rates"]["lead_rate"] = round(funnel["leads"] / funnel["impressions"] * 100, 1)
    if funnel["leads"] > 0:
        funnel["conversion_rates"]["customer_rate"] = round(funnel["customers"] / funnel["leads"] * 100, 1)
    if funnel["customers"] > 0:
        funnel["conversion_rates"]["pay_rate"] = round(funnel["paid_users"] / funnel["customers"] * 100, 1)
        funnel["conversion_rates"]["member_rate"] = round(funnel["members"] / funnel["customers"] * 100, 1)

    return {"success": True, "funnel": funnel}


# ── 转化记录 ──
def log_conversion(lead_id, customer_id, conversion_type, amount=0):
    """记录转化"""
    conversions = _read_jsonl(CONVERSIONS_FILE)
    conv = {
        "conversion_id": f"CONV_{int(time.time() * 1000)}",
        "lead_id": lead_id,
        "customer_id": customer_id,
        "conversion_type": conversion_type,
        "amount": amount,
        "status": "success",
        "created_at": _now(),
    }
    conversions.append(conv)
    _write_jsonl(CONVERSIONS_FILE, conversions)
    return conv
