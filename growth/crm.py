"""
增长事业部 · CRM Agent
客户档案管理、客户分层、跟进记录、客户生命周期
"""
import json, time
from datetime import datetime
from pathlib import Path

DATA_DIR = Path.home() / ".openclaw" / "workspace" / "growth"
DATA_DIR.mkdir(parents=True, exist_ok=True)
CUSTOMERS_FILE = DATA_DIR / "customers.jsonl"
NOTES_FILE = DATA_DIR / "customer_notes.jsonl"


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


# ── 客户档案 ──
def create_customer(name, phone="", wechat="", source="", tags=None):
    """创建客户"""
    customers = _read_jsonl(CUSTOMERS_FILE)
    customer = {
        "customer_id": f"CUST_{int(time.time() * 1000)}",
        "name": name,
        "phone": phone,
        "wechat": wechat,
        "source": source,
        "tags": tags or [],
        "tier": "free",
        "total_spent": 0.0,
        "view_count": 0,
        "last_active": _now(),
        "status": "active",
        "notes": "",
        "created_at": _now(),
        "updated_at": _now(),
    }
    customers.append(customer)
    _write_jsonl(CUSTOMERS_FILE, customers)
    return customer


def list_customers(tier=None, status=None, limit=50, offset=0):
    """列出客户"""
    customers = _read_jsonl(CUSTOMERS_FILE)
    if tier:
        customers = [c for c in customers if c.get("tier") == tier]
    if status:
        customers = [c for c in customers if c.get("status") == status]
    customers.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    total = len(customers)
    return {"customers": customers[offset : offset + limit], "total": total}


def get_customer(customer_id):
    """获取客户详情"""
    customers = _read_jsonl(CUSTOMERS_FILE)
    for c in customers:
        if c.get("customer_id") == customer_id:
            return c
    return None


def update_customer(customer_id, updates):
    """更新客户"""
    customers = _read_jsonl(CUSTOMERS_FILE)
    for c in customers:
        if c.get("customer_id") == customer_id:
            c.update(updates)
            c["updated_at"] = _now()
            _write_jsonl(CUSTOMERS_FILE, customers)
            return c
    return None


def delete_customer(customer_id):
    """删除客户"""
    customers = _read_jsonl(CUSTOMERS_FILE)
    customers = [c for c in customers if c.get("customer_id") != customer_id]
    _write_jsonl(CUSTOMERS_FILE, customers)
    return True


def search_customers(query, limit=20):
    """搜索客户"""
    customers = _read_jsonl(CUSTOMERS_FILE)
    q = query.lower()
    results = [c for c in customers if
               q in c.get("name", "").lower() or
               q in c.get("phone", "") or
               q in c.get("wechat", "").lower()]
    results.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
    return {"customers": results[:limit], "total": len(results)}


# ── 跟进记录 ──
def add_note(customer_id, content, note_type="跟进"):
    """添加跟进记录"""
    note = {
        "note_id": f"NOTE_{int(time.time() * 1000)}",
        "customer_id": customer_id,
        "content": content,
        "note_type": note_type,
        "created_at": _now(),
    }
    notes = _read_jsonl(NOTES_FILE)
    notes.append(note)
    _write_jsonl(NOTES_FILE, notes)

    # 更新客户最后活跃时间
    update_customer(customer_id, {"last_active": _now()})
    return note


def get_customer_notes(customer_id, limit=50):
    """获取客户跟进记录"""
    notes = _read_jsonl(NOTES_FILE)
    customer_notes = [n for n in notes if n.get("customer_id") == customer_id]
    customer_notes.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return {"notes": customer_notes[:limit], "total": len(customer_notes)}


# ── 客户分层 ──
def get_customer_segments():
    """获取客户分层统计"""
    customers = _read_jsonl(CUSTOMERS_FILE)
    segments = {
        "free": {"count": 0, "label": "免费用户"},
        "single_pay": {"count": 0, "label": "单次付费"},
        "monthly": {"count": 0, "label": "月度会员"},
        "yearly": {"count": 0, "label": "年度会员"},
        "deal": {"count": 0, "label": "中介服务"},
        "lost": {"count": 0, "label": "已流失"},
    }
    for c in customers:
        tier = c.get("tier", "free")
        if tier in segments:
            segments[tier]["count"] += 1
        if c.get("status") == "lost":
            segments["lost"]["count"] += 1

    return {"success": True, "segments": segments, "total": len(customers)}


def get_crm_stats():
    """CRM 统计"""
    customers = _read_jsonl(CUSTOMERS_FILE)
    notes = _read_jsonl(NOTES_FILE)

    stats = {
        "total_customers": len(customers),
        "active_customers": len([c for c in customers if c.get("status") == "active"]),
        "members": len([c for c in customers if c.get("tier") in ("monthly", "yearly")]),
        "total_revenue": sum(c.get("total_spent", 0) for c in customers),
        "total_notes": len(notes),
        "avg_notes_per_customer": round(len(notes) / max(len(customers), 1), 1),
        "by_source": {},
        "by_tier": {},
    }
    for c in customers:
        src = c.get("source", "unknown")
        tier = c.get("tier", "free")
        stats["by_source"][src] = stats["by_source"].get(src, 0) + 1
        stats["by_tier"][tier] = stats["by_tier"].get(tier, 0) + 1

    return stats
