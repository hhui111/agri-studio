# -*- coding: utf-8 -*-
"""飞轮真实口径：线索来源、测试隔离、转化率、闭环率和周报五项都只从这里算。

只用标准库，不调模型。业务文件、审计脚本和周报共用这一份判定，避免各算各的。
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

HOME = Path.home()
LEADS_FILE = HOME / ".openclaw/workspace/client_conversion_leads.jsonl"
EVENTS_FILE = HOME / ".openclaw/workspace/client_conversion_events.jsonl"
HANDOFFS_FILE = HOME / ".agri_studio/service_plane/handoffs.json"

# 只匹配明显的测试名，不做模糊猜测；真实客户被误判的代价高于漏一个测试名。
_TEST_NAME_RE = re.compile(r"(测试|test|mock|demo|示例|样例|演示|假数据|张三|李四|王五)", re.I)
_TEST_ID_RE = re.compile(r"(^|[_-])(test|mock|demo|fake)([_-]|$)", re.I)

MANUAL_TYPE = "manual_entry"
EVIDENCE_TYPES = {"platform_comment", "platform_dm", "miniprogram_form", "wechat_chat", MANUAL_TYPE}
_DEAL_STATUSES = {"已成交", "成交", "deal", "closed"}
_VIEWING_RE = re.compile(r"(带看|看地|已约看|现场踏勘)")


def is_test_record(row: Dict[str, Any]) -> bool:
    """显式标记优先；否则只看客户名和记录 id，不看留言正文。"""
    if not isinstance(row, dict):
        return False
    if row.get("is_test") is True:
        return True
    for key in ("speaker", "customer_name"):
        if _TEST_NAME_RE.search(str(row.get(key) or "")):
            return True
    return bool(_TEST_ID_RE.search(str(row.get("id") or row.get("lead_id") or "")))


def _valid_evidence(ev: Any) -> bool:
    return (
        isinstance(ev, dict)
        and ev.get("type") in EVIDENCE_TYPES
        and bool(str(ev.get("ref") or "").strip())
    )


def derive_source_evidence(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """返回能回链到平台内容或人工录入的证据；推不出就返回 None，绝不编造。"""
    explicit = row.get("source_evidence")
    if _valid_evidence(explicit):
        return dict(explicit)
    channel = str(row.get("channel") or "").lower()
    video_ref = str(row.get("video_key") or "").strip() or str(row.get("video_title") or "").strip()
    if video_ref:
        return {
            "type": "platform_comment",
            "ref": video_ref,
            "platform": str(row.get("platform") or ""),
            "account_id": str(row.get("account_id") or ""),
            "derived": True,
        }
    if ("dm" in channel or "私信" in channel) and row.get("account_id"):
        return {"type": "platform_dm", "ref": str(row.get("account_id")), "derived": True}
    if "miniprogram" in channel and row.get("customer_id"):
        return {"type": "miniprogram_form", "ref": str(row.get("customer_id")), "derived": True}
    return None


def apply_lead_gate(row: Dict[str, Any]) -> Dict[str, Any]:
    """就地补 is_test、source_evidence；测试或无来源的线索不许停留在 P0。"""
    row["is_test"] = is_test_record(row)
    evidence = derive_source_evidence(row)
    row["source_evidence"] = evidence
    reason = ""
    if row["is_test"]:
        reason = "测试数据"
    elif not evidence:
        reason = "缺少来源证据"
    if str(row.get("intent_level") or "") == "P0" and reason:
        row["intent_level"] = "P1"
        row["p0_blocked_reason"] = reason
    elif str(row.get("intent_level") or "") == "P0" or not reason:
        row.pop("p0_blocked_reason", None)
    return row


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if isinstance(item, dict):
                    rows.append(item)
    except OSError:
        pass
    return rows


def _parse_time(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=None)


def _has_contact(row: Dict[str, Any]) -> bool:
    return bool(str(row.get("phone") or "").strip() or str(row.get("wechat_id") or "").strip())


def _is_comment(row: Dict[str, Any]) -> bool:
    channel = str(row.get("channel") or "comment").lower()
    return channel == "comment" or channel.startswith("exposure_")


def _in_window(value: Any, start: Optional[datetime], end: Optional[datetime]) -> bool:
    if start is None and end is None:
        return True
    parsed = _parse_time(value)
    if parsed is None:
        return False
    return (start is None or parsed >= start) and (end is None or parsed < end)


def comment_to_contact_metrics(
    days: int = 30,
    rows: Optional[Iterable[Dict[str, Any]]] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """CC 核心指标。分母是进线索池的真实评论，分子是其中拿到电话或微信的。"""
    now = now or datetime.now()
    source = list(rows) if rows is not None else _read_jsonl(LEADS_FILE)
    days = max(1, int(days or 30))
    start = now - timedelta(days=days)
    comments = [
        r for r in source
        if _is_comment(r) and not is_test_record(r) and _in_window(r.get("ts"), start, None)
    ]
    with_contact = [r for r in comments if _has_contact(r)]
    with_source = [r for r in comments if derive_source_evidence(r)]
    rate = round(len(with_contact) * 100.0 / len(comments), 1) if comments else None
    return {
        "success": True,
        "days": days,
        "comments": len(comments),
        "with_contact": len(with_contact),
        "conversion_rate_pct": rate,
        "comments_with_source": len(with_source),
        "comments_without_source": len(comments) - len(with_source),
        "denominator_note": "分母只含进入线索池的咨询评论，未入池的平台评论不在内",
    }


def _status_has(row: Dict[str, Any], pattern: "re.Pattern[str]") -> bool:
    return bool(pattern.search(f"{row.get('status') or ''} {row.get('stage') or ''}"))


def _is_deal(row: Dict[str, Any]) -> bool:
    return str(row.get("status") or "") in _DEAL_STATUSES or str(row.get("stage") or "") == "deal_closed"


def _read_handoffs() -> List[Dict[str, Any]]:
    try:
        rows = json.loads(HANDOFFS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def receipt_is_valid(row: Dict[str, Any]) -> bool:
    receipt = row.get("receipt")
    if not isinstance(receipt, dict):
        return False
    return str(receipt.get("by") or "") == str(row.get("owner") or "") and resolve_evidence_ref(receipt.get("evidence"))


# 发布状态的规范名。只做读侧映射，不改写存量：pending 不能被改写成“待发布”，
# 否则 run_due_publish_tasks 可能把它当可执行任务对外发布。
PUBLISH_STATUS_CANON = {
    "pending": "queued", "待发布": "queued",
    "排期中": "scheduled", "排期待发布": "scheduled", "平台定时发布中": "scheduled",
    "执行中": "running", "发布中": "running",
    "已发布": "published", "发布成功": "published", "已手动发布": "published",
    "待核销": "awaiting_verify",
    "审核拦截": "blocked",
    "发布失败": "failed",
    "放弃发布": "abandoned", "已归档": "abandoned",
}


def publish_status_canon(status: Any) -> str:
    return PUBLISH_STATUS_CANON.get(str(status or "").strip(), "unknown")


def _publish_task_ids() -> set:
    path = HOME / ".openclaw/skills/find-agri-info-workflow/data/matrix_publish/publish_tasks.json"
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {str(r.get("id")) for r in rows if isinstance(r, dict) and r.get("id")} if isinstance(rows, list) else set()


def resolve_evidence_ref(ref: Any, roots: Iterable[Path] = ()) -> bool:
    """证据要能回链：网址、真实存在的文件、线索池的真实线索 id、发布任务 id。"""
    text = str(ref or "").strip()
    if not text:
        return False
    if re.match(r"^https?://\S+$", text, re.I):
        return True
    if text.startswith("lead_"):
        return any(str(r.get("id")) == text and not is_test_record(r) for r in _read_jsonl(LEADS_FILE))
    if text.startswith(("pub_", "task_")):
        return text in _publish_task_ids()
    try:
        path = Path(text).expanduser()
        if path.is_absolute():
            return path.is_file()
        return any((Path(root) / text).is_file() for root in roots)
    except (OSError, ValueError):
        return False


def compute_closure_rate(rows: Optional[Iterable[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """闭环率 = 有接收方回执的完成单 / 全部交接单。没有回执的“完成”不算闭环。"""
    handoffs = list(rows) if rows is not None else _read_handoffs()
    closed = [r for r in handoffs if r.get("status") == "完成" and receipt_is_valid(r)]
    no_receipt = [r for r in handoffs if r.get("status") == "完成" and not receipt_is_valid(r)]
    total = len(handoffs)
    return {
        "total": total,
        "closed_with_receipt": len(closed),
        "done_without_receipt": len(no_receipt),
        "closure_rate_pct": round(len(closed) * 100.0 / total, 1) if total else None,
    }


def _read_closed_deals() -> List[Dict[str, Any]]:
    try:
        import api_commercial_engine
        state = api_commercial_engine._read_state()
    except Exception:
        return []
    deals = state.get("closed_deals") if isinstance(state, dict) else []
    return [d for d in (deals or []) if isinstance(d, dict)]


def compute_flywheel_metrics(
    start: Optional[datetime] = None,
    end: Optional[datetime] = None,
    leads: Optional[Iterable[Dict[str, Any]]] = None,
    deals: Optional[Iterable[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """周报五项：真实线索、有联系方式、带看、成交、现金。测试数据和无来源线索不计入真实线索。"""
    all_leads = list(leads) if leads is not None else _read_jsonl(LEADS_FILE)
    all_deals = list(deals) if deals is not None else _read_closed_deals()
    in_range = [r for r in all_leads if _in_window(r.get("ts"), start, end)]
    non_test = [r for r in in_range if not is_test_record(r)]
    real = [r for r in non_test if derive_source_evidence(r)]
    real_deals = [
        d for d in all_deals
        if not is_test_record(d) and _in_window(d.get("closed_at"), start, end)
    ]
    # 带看以线索状态为准，时间用线索最后更新时间；没有更新时间时退回入池时间。
    viewings = [
        r for r in all_leads
        if not is_test_record(r)
        and _status_has(r, _VIEWING_RE)
        and _in_window(r.get("updated_at") or r.get("ts"), start, end)
    ]
    return {
        "real_leads": len(real),
        "with_contact": len([r for r in real if _has_contact(r)]),
        "viewings": len(viewings),
        "deals": len(real_deals),
        "cash": round(sum(float(d.get("deal_amount") or 0) for d in real_deals), 2),
        "excluded_test": len(in_range) - len(non_test),
        "excluded_no_source": len(non_test) - len(real),
    }
