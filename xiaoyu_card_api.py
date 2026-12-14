# -*- coding: utf-8 -*-
"""业务统筹页的小芋决策卡：读当天卡片，辉哥点“拍板 / 定期限 / 放手”写进决策日志。

卡片由 scripts/xiaoyu_decision_card.py 每天生成；这里只读卡片、只改决策日志里
带 card_topic 的进行中记录，不碰其他决定和承诺。
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

import storage_paths

sys.path.insert(0, str(Path(__file__).resolve().parent / "scripts"))
import decision_log_cli  # noqa: E402

ACTS = ("拍板", "定期限", "放手")


def _card_dir():
    return storage_paths.DOCUMENTS_ROOT / storage_paths.XIAOYU_FOLDER / "07_运行台账与过程记录" / "daily_plans_reviews"


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _latest_day(card_dir, today):
    days = sorted(p.name[:10] for p in card_dir.glob("????-??-??_decision_card.md") if p.name[:10] <= today)
    return days[-1] if days else ""


def _topic_key(text):
    # 和 scripts/xiaoyu_decision_card.py 同一套归一化，保证卡片和日志对得上
    return re.sub(r"[\s·・,，、:：()（）\-_]", "", str(text or "")).lower()


def _card_rows():
    return [r for r in decision_log_cli.read_all() if r.get("card_topic")]


def _public(row):
    keys = ("id", "decision", "owner", "review", "status", "conclusion", "source", "card_topic",
            "card_refs", "card_last_day", "card_days", "updated_at")
    return {k: row.get(k) for k in keys}


def card_today(_body=None, today=None):
    today = today or date.today().isoformat()
    card_dir = _card_dir()
    day = _latest_day(card_dir, today) if card_dir.is_dir() else ""
    card_md = ""
    judgement = {}
    if day:
        try:
            card_md = (card_dir / f"{day}_decision_card.md").read_text(encoding="utf-8")
        except OSError:
            card_md = ""
        judgement = _read_json(card_dir / f"{day}_decision_judgement.json")
    rows = _card_rows()
    open_rows = [r for r in rows if r.get("status") == decision_log_cli.OPEN]
    by_topic = {_topic_key(r.get("card_topic")): r for r in open_rows}
    decisions = []
    for item in judgement.get("decisions") or []:
        entry = by_topic.get(_topic_key(item.get("topic")))
        decisions.append({**item, "log_id": entry.get("id") if entry else ""})
    closed = sorted((r for r in rows if r.get("status") != decision_log_cli.OPEN),
                    key=lambda r: str(r.get("updated_at") or ""), reverse=True)[:5]
    return {
        "success": True,
        "day": day,
        "is_today": day == today,
        "headline": judgement.get("headline") or "",
        "decisions": decisions,
        "not_today": judgement.get("not_today") or [],
        "card_md": card_md,
        "open_entries": [_public(r) for r in open_rows],
        "recent_closed": [_public(r) for r in closed],
        "log_path": str(decision_log_cli.log_path()),
    }


def card_act(body=None, today=None):
    body = body or {}
    today = today or date.today().isoformat()
    item_id = str(body.get("id") or "").strip()
    act = str(body.get("act") or "").strip()
    note = str(body.get("note") or "").strip()
    if act not in ACTS:
        return {"success": False, "error": f"动作只能是：{'、'.join(ACTS)}"}
    row = next((r for r in _card_rows() if r.get("id") == item_id), None)
    if not row:
        return {"success": False, "error": f"决策日志里没有这张卡：{item_id}"}
    if row.get("status") != decision_log_cli.OPEN:
        return {"success": False, "error": "这张卡已经关闭，不能再改"}
    try:
        if act == "拍板":
            out = decision_log_cli.close(item_id, f"辉哥拍板（{today}）：{note or '同意小芋建议，照做'}")
        elif act == "定期限":
            review = str(body.get("review") or "").strip()
            if not review:
                return {"success": False, "error": "定期限要选一个日期"}
            if review < today:
                return {"success": False, "error": "期限不能早于今天"}
            out = decision_log_cli.update(item_id, conclusion=f"辉哥定期限（{today}）：{review} 前要看到结果。{note}".strip(),
                                          review=review)
        else:
            if not note:
                return {"success": False, "error": "放手要写一句原因"}
            out = decision_log_cli.close(item_id, f"辉哥放手（{today}）：{note}")
    except ValueError as err:
        return {"success": False, "error": str(err)}
    return {"success": True, "entry": _public(out)}
