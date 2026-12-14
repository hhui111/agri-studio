# -*- coding: utf-8 -*-
"""外贸按钱考核：四个数字看板、UQD 报价单草稿、登记已发报价。

口径（决策日志 d-20261108-bcefcb）：只认 Jack 台账 metrics 里的
money_quote_sent / money_sample_sent / money_order / money_cash_cny。
止损线：2026-12-31 前圭域未下 PO 且新增报价不足 5 个，由辉哥决定是否暂停外贸线。

报价单只生成草稿，不对外发送；"登记已发"由辉哥发出后手动点。
"""
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import storage_paths

sys.path.insert(0, str(Path(__file__).resolve().parent / "scripts"))

MONEY = [("报价发出", "money_quote_sent", "个"), ("样品寄出", "money_sample_sent", "个"),
         ("订单", "money_order", "个"), ("回款", "money_cash_cny", "元")]
STOP_LINE_DAY = date(2026, 12, 31)
NEW_QUOTE_SINCE = date(2026, 11, 8)
NEW_QUOTE_TARGET = 5
KEY_BUYER = "圭域"

MARGIN_FLOOR_PCT = 18.0
UQD_FX = 6.79  # 与 UQD 报价模板一致
UQD_TIERS = (1000, 5000, 10000, 50000)
UQD_LADDER = {
    "UQD02": {"bore": '3.2 mm (1/8")', "thread": "7/16-20 UNF", "prices": (76, 65, 59, 53)},
    "UQD04": {"bore": '6.4 mm (1/4")', "thread": "9/16-18 UNF", "prices": (89, 75, 68, 62)},
    "UQD06": {"bore": '9.5 mm (3/8")', "thread": "3/4-16 UNF", "prices": (163, 138, 124, 113)},
    "UQD08": {"bore": '12.7 mm (1/2")', "thread": "7/8-14 UNF", "prices": (213, 180, 162, 131)},
}
SEND_CHANNELS = ("领英", "邮件", "WhatsApp", "微信", "当面/电话", "其他")


def _ledger_path():
    return storage_paths.FT_OPS_LEDGER


def _quote_dir():
    return storage_paths.QUOTE_PI_DIR


def _template_path():
    return storage_paths.UQD_QUOTE_TEMPLATE


def _load_records():
    try:
        data = json.loads(Path(_ledger_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = data.get("records") if isinstance(data, dict) else None
    return [r for r in (rows or []) if isinstance(r, dict)]


def _rec_day(r):
    raw = str(r.get("happened_at") or r.get("timestamp") or r.get("date") or r.get("created_at") or "")
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def _num(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _metrics(r):
    m = r.get("metrics")
    return m if isinstance(m, dict) else {}


def _sum(rows):
    total = {key: 0.0 for _, key, _ in MONEY}
    for r in rows:
        m = _metrics(r)
        for _, key, _ in MONEY:
            total[key] += _num(m.get(key))
    return total


def _key_buyer_stage():
    try:
        import api_foreign_trade
        buyers = api_foreign_trade._load_buyers_master()
    except Exception:
        return ""
    for b in buyers or []:
        if isinstance(b, dict) and KEY_BUYER in str(b.get("company") or ""):
            return str(b.get("stage") or "")
    return ""


def money_board(_body=None, today=None):
    """四个数字（本周 / 累计）+ 止损线倒计时。只读。"""
    today = today or date.today()
    week_start = today - timedelta(days=today.weekday())
    rows = _load_records()
    money_rows = [r for r in rows if any(_num(_metrics(r).get(k)) for _, k, _ in MONEY)]
    week = _sum(r for r in money_rows if (d := _rec_day(r)) and week_start <= d <= today)
    acc = _sum(r for r in money_rows if (d := _rec_day(r)) and d <= today)
    new_quotes = _sum(r for r in money_rows if (d := _rec_day(r)) and NEW_QUOTE_SINCE <= d <= today)["money_quote_sent"]

    def mentions_key_buyer(r):
        text = " ".join(str(r.get(k) or "") for k in ("subject", "details")) + str(_metrics(r).get("buyer") or "")
        return KEY_BUYER in text

    key_po = any(_num(_metrics(r).get("money_order")) > 0 and mentions_key_buyer(r) for r in money_rows)
    recent = sorted(money_rows, key=lambda r: str(r.get("happened_at") or ""), reverse=True)[:8]
    days_left = (STOP_LINE_DAY - today).days
    met = key_po or new_quotes >= NEW_QUOTE_TARGET
    return {
        "success": True,
        "today": today.isoformat(),
        "week_start": week_start.isoformat(),
        "metrics": [
            {"name": name, "key": key, "unit": unit, "week": week[key], "total": acc[key]}
            for name, key, unit in MONEY
        ],
        "stop_line": {
            "deadline": STOP_LINE_DAY.isoformat(),
            "days_left": days_left,
            "key_buyer": KEY_BUYER,
            "key_buyer_stage": _key_buyer_stage(),
            "key_buyer_po": key_po,
            "new_quotes": new_quotes,
            "new_quotes_since": NEW_QUOTE_SINCE.isoformat(),
            "new_quotes_target": NEW_QUOTE_TARGET,
            "met": met,
            "rule": f"{STOP_LINE_DAY.isoformat()} 前{KEY_BUYER}未下 PO 且新增报价不足 {NEW_QUOTE_TARGET} 个，由辉哥决定是否暂停外贸线",
        },
        "recent": [
            {"day": str(r.get("happened_at") or "")[:16], "subject": r.get("subject") or "",
             "metrics": {k: _metrics(r).get(k) for _, k, _ in MONEY if _num(_metrics(r).get(k))}}
            for r in recent
        ],
        "ledger_path": str(_ledger_path()),
        "source": "只认台账 metrics 的四个键，社媒互动不计入",
    }


# ---------- 报价单草稿 ----------

def _margin(unit_usd, factory_rmb, misc_rmb, fx=UQD_FX):
    revenue = unit_usd * fx
    if revenue <= 0:
        return 0.0
    return (revenue - factory_rmb - misc_rmb) / revenue * 100


def _tier_index(qty):
    idx = -1
    for i, tier in enumerate(UQD_TIERS):
        if qty >= tier:
            idx = i
    return idx


def _safe_name(text, limit=24):
    text = re.sub(r"[\\/:*?\"<>|\s]+", "", str(text or ""))
    return text[:limit] or "买家"


def _next_quote_no(day):
    prefix = f"YLH-UQD-{day:%Y%m%d}-"
    used = set()
    qdir = Path(_quote_dir())
    if qdir.is_dir():
        for p in qdir.iterdir():
            m = re.search(re.escape(prefix) + r"(\d{2})", p.name)
            if m:
                used.add(int(m.group(1)))
    n = 1
    while n in used:
        n += 1
    return f"{prefix}{n:02d}"


def _render_quote(template, buyer, model, qty, unit_usd, quote_no, day):
    text = template
    text = re.sub(r"^\*\*To\*\*:.*$", f"**To**: {buyer}", text, count=1, flags=re.M)
    text = re.sub(r"^\*\*Date\*\*:.*$", f"**Date**: {day.isoformat()}", text, count=1, flags=re.M)
    text = re.sub(r"^\*\*Quote No\.\*\*:.*$", f"**Quote No.**: {quote_no}", text, count=1, flags=re.M)
    # 去掉内部定价说明（不能发给买家）
    text = re.sub(r"\*\*How the ladder was built.*?(?=\n---)", "", text, flags=re.S)
    # 去掉中文改版记录
    text = re.sub(r"^\*v1\.\d.*\*\s*$\n?", "", text, flags=re.M)
    # 只保留本次报价的型号那一行，并写明本次单价
    spec = UQD_LADDER[model]
    p = spec["prices"]
    row_re = re.compile(r"^\| \*\*UQD0\d\*\* \|.*\|[ \t]*$\n?", re.M)
    rows = list(row_re.finditer(text))
    if rows:
        new_row = (f"| **{model}** | {spec['bore']} | {spec['thread']} | **${p[0]}** | **${p[1]}** | "
                   f"**${p[2]}** | **${p[3]}** |\n")
        text = text[:rows[0].start()] + new_row + text[rows[-1].end():]
    total = unit_usd * qty
    this_quote = (f"\n**This quotation**: {model}, {qty:,} SETS × USD {unit_usd:,.2f}/SET = "
                  f"**USD {total:,.2f}**, FOB Shanghai.\n")
    text = re.sub(r"(\*\*1 SET = 1 Plug \+ 1 Socket\*\*\n)", r"\1" + this_quote.replace("\\", "\\\\"), text, count=1)
    return re.sub(r"\n{3,}", "\n\n", text)


def quote_draft(body=None, today=None):
    """按 UQD 模板生成报价单草稿；服务端复核 18% 毛利红线。不写台账、不对外发送。"""
    body = body or {}
    today = today or date.today()
    product = str(body.get("product") or "uqd").strip()
    if product != "uqd":
        return {"success": False, "error": "目前只有 UQD 报价模板；其他品类不生成报价单"}
    incoterms = str(body.get("incoterms") or "FOB").strip().upper()
    if incoterms != "FOB":
        return {"success": False, "error": "UQD 模板只有 FOB 上海价；CIF / DDP 要先另算海运和保险，不能套模板"}
    model = str(body.get("model") or "").strip().upper()
    if model not in UQD_LADDER:
        return {"success": False, "error": f"型号只能是：{'、'.join(UQD_LADDER)}"}
    buyer = str(body.get("buyer") or "").strip()
    if not buyer:
        return {"success": False, "error": "请填写买家（公司 / 国家 / 联系人）"}
    qty = int(_num(body.get("quantity")))
    unit_usd = _num(body.get("unit_usd"))
    factory_rmb = _num(body.get("factory_rmb"))
    misc_rmb = _num(body.get("misc_rmb"))
    if qty < UQD_TIERS[0]:
        return {"success": False, "error": f"UQD 起订量 {UQD_TIERS[0]} 套，当前 {qty} 套"}
    if unit_usd <= 0:
        return {"success": False, "error": "单价必须大于 0"}
    if factory_rmb <= 0:
        return {"success": False, "error": "工厂采购单价必须填已核验的真实数字，不能为 0"}
    margin = _margin(unit_usd, factory_rmb, misc_rmb)
    if margin < MARGIN_FLOOR_PCT:
        return {"success": False, "margin_pct": round(margin, 1),
                "error": f"毛利率 {margin:.1f}% 低于 {MARGIN_FLOOR_PCT:g}% 红线，不生成报价单"}
    tier_price = UQD_LADDER[model]["prices"][_tier_index(qty)]
    warnings = []
    if unit_usd < tier_price:
        warnings.append(f"单价低于模板 {UQD_TIERS[_tier_index(qty)]:,} 套档的 ${tier_price}，确认是有意让价")
    try:
        template = Path(_template_path()).read_text(encoding="utf-8")
    except OSError as err:
        return {"success": False, "error": f"读不到报价模板：{err}"}
    quote_no = _next_quote_no(today)
    content = _render_quote(template, buyer, model, qty, unit_usd, quote_no, today)
    qdir = Path(_quote_dir())
    qdir.mkdir(parents=True, exist_ok=True)
    out = qdir / f"{model}_{quote_no}_{_safe_name(buyer)}_{qty}套_报价单草稿.md"
    out.write_text(content, encoding="utf-8")
    return {
        "success": True,
        "file": str(out),
        "quote_no": quote_no,
        "buyer": buyer,
        "model": model,
        "quantity": qty,
        "unit_usd": unit_usd,
        "total_usd": round(unit_usd * qty, 2),
        "margin_pct": round(margin, 1),
        "fx": UQD_FX,
        "warnings": warnings,
        "note": "只是草稿，没有发给任何人。核对后由辉哥自己发出，发出后再点“登记已发报价”。",
    }


# ---------- 登记已发报价 ----------

def _quote_meta_from_name(name):
    m = re.match(r"(UQD0\d)_(YLH-UQD-\d{8}-\d{2})_(.+?)_(\d+)套_报价单", name)
    if not m:
        return {}
    return {"model": m.group(1), "quote_no": m.group(2), "buyer_short": m.group(3), "quantity": int(m.group(4))}


def quote_mark_sent(body=None):
    """辉哥发出报价后手动登记：写一条 Jack 台账，metrics 带 money_quote_sent=1。"""
    body = body or {}
    raw = str(body.get("quote_file") or "").strip()
    channel = str(body.get("channel") or "").strip()
    buyer = str(body.get("buyer") or "").strip()
    if not raw:
        return {"success": False, "error": "请先生成报价单，或填写报价单文件路径"}
    if channel not in SEND_CHANNELS:
        return {"success": False, "error": f"发送渠道只能是：{'、'.join(SEND_CHANNELS)}"}
    qdir = Path(_quote_dir()).resolve()
    path = Path(raw).expanduser().resolve()
    if qdir not in path.parents or not path.is_file():
        return {"success": False, "error": f"报价单必须是 {qdir.name} 里已存在的文件"}
    if "报价单" not in path.name:
        return {"success": False, "error": "文件名里没有“报价单”，不像报价单文件"}
    for r in _load_records():
        if str(_metrics(r).get("quote_file") or "") == str(path):
            return {"success": False, "duplicate": True,
                    "error": f"这份报价单已在 {str(r.get('happened_at') or '')[:16]} 登记过，不重复计数"}
    meta = _quote_meta_from_name(path.name)
    buyer = buyer or meta.get("buyer_short") or ""
    if not buyer:
        return {"success": False, "error": "请填写买家"}
    model = meta.get("model") or "报价"
    quote_no = meta.get("quote_no") or path.stem[:30]
    metrics = {"money_quote_sent": 1, "quote_file": str(path), "buyer": buyer,
               "quote_no": quote_no, "channel": channel}
    if meta.get("quantity"):
        metrics["quantity"] = meta["quantity"]
    if body.get("unit_usd"):
        metrics["unit_usd"] = _num(body.get("unit_usd"))
    import record_robot_ops
    rec = record_robot_ops.record_operation(
        "jack", "pricing_quote", "quote_sent",
        f"Jack · 报价单{quote_no}经{channel}发给{buyer}（{model}）· 待回复",
        f"辉哥确认已发出报价单：{path.name}。渠道：{channel}。买家：{buyer}。",
        next_action=f"3 个工作日内跟进回复；在买家库把「{buyer}」阶段改为“已报价”",
        operator="Jack", files=[str(path)], metrics=metrics,
    )
    if rec.get("rejected"):
        return {"success": False, "error": "台账拒收：" + "；".join(rec.get("reasons") or [])}
    return {"success": True, "record": rec,
            "next": f"已记 1 个报价。请到买家库把「{buyer}」的阶段改成“已报价”，并定下次跟进日。"}


def route(action, body):
    if action == "foreign_trade_money_board":
        return money_board(body)
    if action == "foreign_trade_quote_draft":
        return quote_draft(body)
    if action == "foreign_trade_quote_mark_sent":
        return quote_mark_sent(body)
    return None
