"""
土地事业部 · 交易撮合 Agent
中介服务流程：核验 → 沟通 → 带看 → 代谈 → 合同 → 成交
"""
import json, time
from datetime import datetime
from pathlib import Path

DATA_DIR = Path.home() / ".openclaw" / "workspace" / "resource_management"
DEALS_FILE = DATA_DIR / "deals.jsonl"
DATA_DIR.mkdir(parents=True, exist_ok=True)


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


DEAL_STAGES = [
    "lead",           # 意向客户
    "contacted",      # 已联系
    "verified",       # 资源核验完成
    "negotiating",    # 代谈条件中
    "site_visit",     # 现场带看
    "contract",       # 合同阶段
    "closed_won",     # 成交
    "closed_lost",    # 失败
]


def create_deal(customer_id, resource_id, deal_type="中介撮合", notes=""):
    """创建交易记录"""
    deals = _read_jsonl(DEALS_FILE)
    deal = {
        "deal_id": f"DEAL_{int(time.time() * 1000)}",
        "customer_id": customer_id,
        "resource_id": resource_id,
        "deal_type": deal_type,
        "stage": "lead",
        "notes": notes,
        "timeline": [{"stage": "lead", "at": _now(), "note": "创建交易意向"}],
        "service_fee": 0.0,      # 预估服务费
        "actual_fee": 0.0,       # 实际服务费
        "commission_rate": 0.0,  # 佣金比例
        "expected_close_date": "",
        "closed_at": "",
        "created_at": _now(),
        "updated_at": _now(),
    }
    deals.append(deal)
    _write_jsonl(DEALS_FILE, deals)
    return deal


def advance_deal_stage(deal_id, next_stage, note=""):
    """推进交易阶段"""
    if next_stage not in DEAL_STAGES:
        return {"success": False, "error": f"无效阶段: {next_stage}"}

    deals = _read_jsonl(DEALS_FILE)
    for d in deals:
        if d.get("deal_id") == deal_id:
            d["stage"] = next_stage
            d["timeline"].append({"stage": next_stage, "at": _now(), "note": note})
            d["updated_at"] = _now()
            if next_stage in ("closed_won", "closed_lost"):
                d["closed_at"] = _now()
            _write_jsonl(DEALS_FILE, deals)
            return {"success": True, "deal": d}

    return {"success": False, "error": "交易记录不存在"}


def get_deal(deal_id):
    """获取交易详情"""
    deals = _read_jsonl(DEALS_FILE)
    for d in deals:
        if d.get("deal_id") == deal_id:
            return d
    return None


def list_deals(stage=None, limit=50, offset=0):
    """列出交易记录"""
    deals = _read_jsonl(DEALS_FILE)
    if stage:
        deals = [d for d in deals if d.get("stage") == stage]
    deals.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    total = len(deals)
    return {"deals": deals[offset : offset + limit], "total": total}


def update_deal(deal_id, updates):
    """更新交易记录"""
    deals = _read_jsonl(DEALS_FILE)
    for d in deals:
        if d.get("deal_id") == deal_id:
            d.update(updates)
            d["updated_at"] = _now()
            _write_jsonl(DEALS_FILE, deals)
            return {"success": True, "deal": d}
    return {"success": False, "error": "交易记录不存在"}


def get_deal_stats():
    """交易统计"""
    deals = _read_jsonl(DEALS_FILE)
    stats = {
        "total": len(deals),
        "by_stage": {},
        "closed_won": 0,
        "closed_lost": 0,
        "total_actual_fee": 0.0,
        "pipeline_value": 0.0,
    }
    for d in deals:
        stage = d.get("stage", "lead")
        stats["by_stage"][stage] = stats["by_stage"].get(stage, 0) + 1
        if stage == "closed_won":
            stats["closed_won"] += 1
            stats["total_actual_fee"] += d.get("actual_fee", 0)
        elif stage == "closed_lost":
            stats["closed_lost"] += 1
        if stage not in ("closed_won", "closed_lost"):
            stats["pipeline_value"] += d.get("service_fee", 0)

    stats["win_rate"] = round(
        stats["closed_won"] / max(stats["closed_won"] + stats["closed_lost"], 1) * 100, 1
    )
    return stats


# ── 合同模板 ──
CONTRACT_TEMPLATES = {
    "land_lease": {
        "name": "土地租赁合同",
        "description": "适用于土地出租/流转场景",
        "fields": ["甲方(出租方)", "乙方(承租方)", "地块位置", "面积", "租金", "租期", "用途", "付款方式"],
    },
    "land_transfer": {
        "name": "土地转让合同",
        "description": "适用于土地永久转让",
        "fields": ["甲方(转让方)", "乙方(受让方)", "地块位置", "面积", "转让价格", "付款方式", "权属说明"],
    },
    "facility_lease": {
        "name": "农业设施租赁合同",
        "description": "适用于大棚/圈舍/冷库等设施租赁",
        "fields": ["甲方(出租方)", "乙方(承租方)", "设施描述", "位置", "租金", "租期", "维护责任"],
    },
}


def get_contract_templates():
    """获取合同模板列表"""
    return {"success": True, "templates": [
        {"id": k, **v} for k, v in CONTRACT_TEMPLATES.items()
    ]}


def generate_contract_draft(template_id, deal_id):
    """生成合同草稿"""
    deal = get_deal(deal_id)
    template = CONTRACT_TEMPLATES.get(template_id)
    if not template:
        return {"success": False, "error": "模板不存在"}

    draft = {
        "template_id": template_id,
        "template_name": template["name"],
        "deal_id": deal_id,
        "fields": {},
        "generated_at": _now(),
    }

    if deal:
        for field in template["fields"]:
            draft["fields"][field] = ""

    return {"success": True, "draft": draft}
