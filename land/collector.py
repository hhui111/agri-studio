"""
土地事业部 · 信息采集 Agent
从抖音/视频号评论区、微信聊天、用户提交中采集农业资源线索
"""
import json, re, time
from datetime import datetime
from pathlib import Path

DATA_DIR = Path.home() / ".openclaw" / "workspace" / "resource_management"
DATA_DIR.mkdir(parents=True, exist_ok=True)
LEADS_FILE = DATA_DIR / "collected_leads.jsonl"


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


# ── 电话号码/微信号提取 ──
PHONE_PATTERN = re.compile(r"1[3-9]\d{9}")
WECHAT_PATTERN = re.compile(r"[a-zA-Z][a-zA-Z0-9_-]{5,19}")


def extract_contacts(text):
    """从文本中提取手机号和微信号"""
    phones = list(set(PHONE_PATTERN.findall(text)))
    wechats = []
    for m in WECHAT_PATTERN.finditer(text):
        w = m.group()
        if not w.isdigit() and len(w) >= 6:
            wechats.append(w)
    wechats = list(set(wechats))
    return {"phones": phones, "wechats": wechats}


# ── 资源类型识别 ──
TYPE_KEYWORDS = {
    "land": ["土地", "耕地", "农田", "地块", "山地", "林地", "荒地", "流转"],
    "water": ["鱼塘", "水域", "水库", "池塘", "养殖", "水面"],
    "farmhouse": ["农房", "农宅", "民房", "宅基地", "农村房"],
    "farm": ["农场", "田园", "采摘园", "农庄", "庄园"],
    "facility": ["大棚", "温室", "圈舍", "农机", "冷库", "设施"],
    "demand": ["求租", "求购", "需要", "寻找", "采购", "收购", "找地"],
}


def classify_resource_type(text):
    """根据文本关键词识别资源类型"""
    scores = {}
    for rtype, keywords in TYPE_KEYWORDS.items():
        scores[rtype] = sum(1 for kw in keywords if kw in text)
    if not any(scores.values()):
        return "land"
    return max(scores, key=scores.get)


# ── 地区提取 ──
REGION_PATTERN = re.compile(
    r"([\u4e00-\u9fff]{2,3}(?:省|市|自治区|特别行政区))?"
    r"([\u4e00-\u9fff]{2,4}(?:市|州|盟|地区))?"
    r"([\u4e00-\u9fff]{2,4}(?:区|县|镇|乡|旗))?"
)


def extract_region(text):
    """从文本提取地区信息"""
    match = REGION_PATTERN.search(text)
    if match:
        parts = [p for p in match.groups() if p]
        return "".join(parts) if parts else ""
    return ""


def collect_lead(source_platform, content, author="", link="", metadata=None):
    """
    采集一条资源线索
    source_platform: douyin / wechat_channels / wechat / miniprogram / manual
    """
    contacts = extract_contacts(content)
    resource_type = classify_resource_type(content)
    region = extract_region(content)

    lead = {
        "lead_id": f"LEAD_{int(time.time() * 1000)}",
        "source_platform": source_platform,
        "source_link": link,
        "author": author,
        "content": content,
        "resource_type": resource_type,
        "region": region,
        "phones": contacts["phones"],
        "wechats": contacts["wechats"],
        "metadata": metadata or {},
        "status": "raw",
        "collected_at": _now(),
    }
    _append_jsonl(LEADS_FILE, lead)
    return lead


def list_leads(status=None, limit=50, offset=0):
    """列出已采集线索"""
    all_leads = _read_jsonl(LEADS_FILE)
    if status:
        all_leads = [l for l in all_leads if l.get("status") == status]
    all_leads.sort(key=lambda x: x.get("collected_at", ""), reverse=True)
    return all_leads[offset : offset + limit]


def get_lead(lead_id):
    """获取单条线索"""
    all_leads = _read_jsonl(LEADS_FILE)
    for l in all_leads:
        if l.get("lead_id") == lead_id:
            return l
    return None


def update_lead_status(lead_id, new_status, note=""):
    """更新线索状态"""
    all_leads = _read_jsonl(LEADS_FILE)
    updated = None
    for l in all_leads:
        if l.get("lead_id") == lead_id:
            l["status"] = new_status
            l["status_note"] = note
            l["updated_at"] = _now()
            updated = l
            break
    if updated:
        from . import _write_jsonl_safe
        _write_jsonl_safe(LEADS_FILE, all_leads)
    return updated


def count_leads_by_source():
    """按来源统计线索"""
    all_leads = _read_jsonl(LEADS_FILE)
    counts = {}
    for l in all_leads:
        src = l.get("source_platform", "unknown")
        counts[src] = counts.get(src, 0) + 1
    return counts


def count_leads_by_type():
    """按资源类型统计"""
    all_leads = _read_jsonl(LEADS_FILE)
    counts = {}
    for l in all_leads:
        rt = l.get("resource_type", "unknown")
        counts[rt] = counts.get(rt, 0) + 1
    return counts
