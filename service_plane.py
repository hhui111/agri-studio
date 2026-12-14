# -*- coding: utf-8 -*-
"""3080 派单落到 8899 的三块账本：交接单、封闭判断影子、晨报入口。

封闭判断只记账。低把握沿用正则或质检，中把握和说不清进待复审，
高把握只给建议。不改口播结论、评论意向和成片待发资格。
"""
from __future__ import annotations

import hashlib
import json
import re
import os
import uuid
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

TZ = timezone(timedelta(hours=8))
HIGH_CONFIDENCE = 0.75
MID_CONFIDENCE = 0.45
JEV_URL = "https://api.typesafe.ai/v1/systemone"
JEV_MODEL = "jev-1.13.0"
MAX_CASES = 200
MAX_HANDOFFS = 200

OWNERS = {
    "xiaoyu": "小芋",
    "matrix-officer": "矩阵官",
    "video-operator": "短视频运营",
    "resource-officer": "资源官",
    "conversion-officer": "成交官",
    "jack": "外贸 Jack",
    "short-drama": "短剧官",
    "labor-budget": "老程",
    "engineer": "工程岗",
    "truth-officer": "求真官",
    "dream-designer": "造梦师",
    "jiuwan": "九万",
    "facai": "发财",
    "ertong": "二筒",
    "jiutiao": "九条",
    "yaoji": "幺鸡",
}
STATUSES = ("待办", "待回执", "待辉哥确认", "待验收", "完成", "阻塞")
HANDOFF_EXTRA_FIELDS = ("title", "from_owner", "input_loc", "scope", "output_loc", "dependency", "deadline", "claimed_by")

QUESTIONS = {
    "script": (
        "verdict",
        {
            "type": "choice",
            "instructions": "这条口播能不能过平台合规。材料不够就选 unclear。",
            "criteria": {
                "pass": "没有导流、极限词或虚假承诺",
                "block": "有导流、极限承诺或不能发的说法",
                "unclear": "材料不够，无法判断",
            },
        },
    ),
    "comment": (
        "side",
        {
            "type": "choice",
            "instructions": "这条评论是在提供资源，还是在找资源。看不出就选 unclear。",
            "criteria": {
                "supply": "在卖、出租或转让自己的资源",
                "demand": "在找地、求租或求购",
                "unclear": "看不出供或求",
            },
        },
    ),
    "publish": (
        "queue",
        {
            "type": "choice",
            "instructions": "这条成片能不能进入待发队列。材料不够就选 unclear。",
            "criteria": {
                "eligible": "质检已过，可以进入待发",
                "hold": "先人工看过再决定",
                "unclear": "材料不够，无法判断",
            },
        },
    ),
}


def _now() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def _root() -> Path:
    override = os.environ.get("AGRI_SERVICE_PLANE_DIR", "").strip()
    path = Path(override) if override else Path.home() / ".agri_studio" / "service_plane"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _read_json(path: Path, fallback: Any) -> Any:
    if not path.is_file():
        return fallback
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return fallback


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _clip(text: Any, limit: int) -> str:
    return str(text or "").strip()[:limit]


def list_handoffs() -> Dict[str, Any]:
    rows = _read_json(_root() / "handoffs.json", [])
    if not isinstance(rows, list):
        rows = []
    return {"success": True, "handoffs": rows, "owners": OWNERS}


def _ticket_created_ts(ticket: Dict[str, Any]) -> Optional[float]:
    try:
        return datetime.fromisoformat(str(ticket.get("created_at") or "").strip()).timestamp()
    except ValueError:
        return None


def _evidence_file_error(ticket: Dict[str, Any], evidence: str) -> str:
    """文件证据必须是这张单的产出：不能是单子的输入、台账，也不能早于开单。

    只看修改时间和路径，防翻旧文件关单；内容是否真做完仍要抽查。
    文件名带“交接单”可能是合法产出（交给下一岗的单），不据此拒收。
    """
    path = Path(evidence).expanduser()
    if not path.is_absolute() or not path.exists():
        return ""
    input_loc = str(ticket.get("input_loc") or "").strip()
    if input_loc and Path(input_loc).expanduser() == path:
        return "回执证据不能是这张单的输入文件：要填这张单做出来的产出"
    if path.name.endswith("ops.json"):
        return "台账不算产出：要填这张单做出来的文件、网址、线索 id 或发布任务 id；做不了就说明卡点，不要回执"
    created = _ticket_created_ts(ticket)
    if created is not None and path.stat().st_mtime < created:
        return "回执证据早于开单时间，不是这张单的产出：要填开单之后做出来的文件"
    return ""


def _receipt_error(ticket: Dict[str, Any], receipt: Dict[str, Any]) -> str:
    import flywheel_truth

    if str(receipt.get("by") or "").strip() != str(ticket.get("owner") or ""):
        return "回执人必须是这张单的负责人本人"
    evidence = str(receipt.get("evidence") or "").strip()
    if not evidence:
        return "回执必须附证据"
    if not flywheel_truth.resolve_evidence_ref(evidence):
        return "回执证据回链不上：要填网址、存在的文件绝对路径、真实线索 id 或发布任务 id"
    return _evidence_file_error(ticket, evidence)


def _normalize_receipt(receipt: Dict[str, Any], now: str) -> Dict[str, str]:
    row = {
        "by": str(receipt.get("by") or "").strip(),
        "evidence": _clip(receipt.get("evidence"), 300),
        "note": _clip(receipt.get("note"), 200),
        "at": now,
    }
    if receipt.get("outcome"):
        row["outcome"] = str(receipt.get("outcome"))
    return row


EXTERNAL_IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".heic")


def _external_evidence_error(evidence: str) -> str:
    """对外已发生只认平台能回链的东西。底稿、报告只算内部准备。"""
    text = str(evidence or "").strip()
    if re.match(r"^https?://\S+$", text, re.I) or text.startswith(("lead_", "pub_", "task_")):
        return ""
    if text.lower().endswith(EXTERNAL_IMAGE_SUFFIXES):
        return ""
    return "对外已发生的证据只认网址、截图图片、真实线索 id 或发布任务 id；底稿和报告请用 --outcome internal"


def acceptor_of(ticket: Dict[str, Any]) -> str:
    """谁来验收。空字符串表示回执即完成。自己开给自己的单、小芋的单归辉哥，工程岗的单归开单人。"""
    owner = str(ticket.get("owner") or "")
    source = str(ticket.get("from_owner") or "")
    if owner == "xiaoyu" or (source and source == owner):
        return "huige"
    if owner == "engineer":
        return source if source in OWNERS else "xiaoyu"
    return ""


def submit_receipt(body: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """接收方回执。这是把交接单变成“完成”的唯一路径。"""
    body = body or {}
    hid = str(body.get("id") or "").strip()
    rows = _read_json(_root() / "handoffs.json", [])
    if not isinstance(rows, list):
        rows = []
    found = next((row for row in rows if isinstance(row, dict) and row.get("id") == hid), None)
    if found is None:
        return {"success": False, "error": "没有这张交接单"}
    outcome = str(body.get("outcome") or "internal").strip()
    if outcome not in ("internal", "external"):
        return {"success": False, "error": "outcome 只能是 internal（内部准备）或 external（对外已发生）"}
    receipt = {"by": body.get("by"), "evidence": body.get("evidence"), "note": body.get("note"), "outcome": outcome}
    error = _receipt_error(found, receipt)
    if not error and outcome == "external":
        error = _external_evidence_error(receipt["evidence"])
    if error:
        return {"success": False, "error": error}
    now = _now()
    found["updated_at"] = now
    if found.get("needs_external") and outcome == "internal":
        # 商机单：内部准备做完不算推进。单子不关，等辉哥批准并对外发生。
        found["prep_receipt"] = _normalize_receipt(receipt, now)
        found["stage"] = "内部准备完成"
        found["status"] = "待辉哥确认"
        _write_json(_root() / "handoffs.json", rows)
        return {"success": True, "handoff": found, "note": "已记为内部准备完成，单子未关闭；对外发生后再用 --outcome external 回执"}
    found["receipt"] = _normalize_receipt(receipt, now)
    found.pop("receipt_status", None)
    if outcome == "external":
        found["stage"] = "对外已发生"
    acceptor = acceptor_of(found)
    if acceptor:
        found["acceptor"] = acceptor
        found["status"] = "待辉哥确认" if acceptor == "huige" else "待验收"
        _write_json(_root() / "handoffs.json", rows)
        return {"success": True, "handoff": found, "note": f"回执已收，等待验收人 {acceptor} 确认"}
    found["status"] = "完成"
    _write_json(_root() / "handoffs.json", rows)
    return {"success": True, "handoff": found}


def accept_handoff(body: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """验收人确认回执。负责人不能验收自己的单。"""
    body = body or {}
    hid = str(body.get("id") or "").strip()
    by = str(body.get("by") or "").strip()
    rows = _read_json(_root() / "handoffs.json", [])
    rows = rows if isinstance(rows, list) else []
    found = next((row for row in rows if isinstance(row, dict) and row.get("id") == hid), None)
    if found is None:
        return {"success": False, "error": "没有这张交接单"}
    if not found.get("receipt"):
        return {"success": False, "error": "这张单还没有回执，不能验收"}
    if found.get("needs_external") and (found.get("receipt") or {}).get("outcome") != "external":
        return {"success": False, "error": "这张商机单还没有对外发生的回执，不能验收"}
    acceptor = str(found.get("acceptor") or acceptor_of(found))
    if by == str(found.get("owner") or ""):
        return {"success": False, "error": "负责人不能验收自己的单"}
    if acceptor and by != acceptor:
        return {"success": False, "error": f"这张单的验收人是 {acceptor}"}
    now = _now()
    found["status"] = "完成"
    found["accepted"] = {"by": by, "note": _clip(body.get("note"), 200), "at": now}
    found["updated_at"] = now
    _write_json(_root() / "handoffs.json", rows)
    return {"success": True, "handoff": found}


def save_handoff(body: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    body = body or {}
    owner = str(body.get("owner") or "").strip()
    if owner not in OWNERS:
        return {"success": False, "error": "负责人必须是在编岗位"}
    goal = _clip(body.get("goal"), 200)
    evidence = _clip(body.get("evidence"), 300)
    done_when = _clip(body.get("done_when"), 200)
    forbidden = _clip(body.get("forbidden"), 200)
    if not goal or not evidence or not done_when or not forbidden:
        return {"success": False, "error": "目标、证据位置、完成标准、禁止事项都要写"}
    status = str(body.get("status") or "待办").strip()
    if status not in STATUSES:
        return {"success": False, "error": "状态只能是待办、待回执、待辉哥确认、待验收、完成或阻塞"}
    rows = _read_json(_root() / "handoffs.json", [])
    if not isinstance(rows, list):
        rows = []
    now = _now()
    hid = str(body.get("id") or "").strip()
    found = None
    for row in rows:
        if isinstance(row, dict) and row.get("id") == hid:
            found = row
            break
    receipt = body.get("receipt") if isinstance(body.get("receipt"), dict) else None
    if status == "完成":
        already_done = bool(found) and found.get("status") == "完成" and found.get("owner") == owner
        needs_external = body.get("needs_external", (found or {}).get("needs_external"))
        final_receipt = receipt or (found or {}).get("receipt") or {}
        if needs_external and not already_done and final_receipt.get("outcome") != "external":
            return {"success": False, "error": "商机单只有对外已发生的回执才算完成；内部准备请用回执的 internal"}
        if receipt:
            error = _receipt_error({**(found or {}), "owner": owner}, receipt)
            if error:
                return {"success": False, "error": error}
        elif not already_done:
            return {"success": False, "error": "完成要有接收方回执（回执人是负责人本人，并附可回链的证据）；可先改成待回执"}
    if found is None:
        found = {"id": hid or "h-" + uuid.uuid4().hex[:8], "created_at": now}
        rows.insert(0, found)
    if receipt and status == "完成":
        found["receipt"] = _normalize_receipt(receipt, now)
        found.pop("receipt_status", None)
    for key in HANDOFF_EXTRA_FIELDS:
        if key in body:
            found[key] = _clip(body.get(key), 300)
    if "needs_external" in body:
        found["needs_external"] = bool(body.get("needs_external"))
    found.update({
        "owner": owner,
        "owner_label": OWNERS[owner],
        "goal": goal,
        "evidence": evidence,
        "done_when": done_when,
        "forbidden": forbidden,
        "status": status,
        "updated_at": now,
    })
    rows = [row for row in rows if isinstance(row, dict)][:MAX_HANDOFFS]
    _write_json(_root() / "handoffs.json", rows)
    return {"success": True, "handoff": found, "handoffs": rows}


def wake_view() -> Dict[str, Any]:
    """按岗位汇总该动手的单，并给出一段可发给该岗会话的提醒。只读，不发送任何消息。"""
    tickets: Dict[str, List[Dict[str, Any]]] = {}
    for row in list_handoffs().get("handoffs") or []:
        if isinstance(row, dict) and row.get("status") in ("待办", "待回执") and not row.get("receipt"):
            tickets.setdefault(str(row.get("owner") or ""), []).append(row)
    bots = []
    for owner, rows in tickets.items():
        lines = [f"你有 {len(rows)} 张交接单没有回执："]
        for row in rows:
            flag = "（待核实）" if row.get("receipt_status") == "待核实" else ""
            claimed = "已认领" if row.get("claimed_by") else "未认领"
            lines.append(f"- {row.get('id')}｜{row.get('status')}{flag}｜{claimed}｜{str(row.get('goal') or '')[:80]}")
        lines.append("请逐张认领、处理，做完用 handoff_cli receipt 带证据回执；做不了就说明卡点。不要对外发送。")
        bots.append({
            "owner": owner,
            "owner_label": OWNERS.get(owner, owner),
            "count": len(rows),
            "prompt": "\n".join(lines),
            "tickets": [
                {
                    "id": str(row.get("id") or ""),
                    "status": str(row.get("status") or ""),
                    "pending_verify": row.get("receipt_status") == "待核实",
                    "claimed": bool(row.get("claimed_by")),
                    "goal": str(row.get("goal") or "")[:80],
                }
                for row in rows
            ],
        })
    return {"success": True, "bots": bots}


def _cases() -> List[Dict[str, Any]]:
    rows = _read_json(_root() / "judgments.json", [])
    return rows if isinstance(rows, list) else []


def note_case(kind: str, text: str, regex_label: str, subject: str = "") -> Optional[str]:
    """三处业务入口只入队。失败时吞掉，不打断出片、线索或合规。"""
    try:
        if kind not in QUESTIONS:
            return None
        body = _clip(text, 4000)
        label = _clip(regex_label, 40) or "unknown"
        if not body:
            return None
        digest = hashlib.sha256(f"{kind}\n{label}\n{body}".encode("utf-8")).hexdigest()[:16]
        rows = _cases()
        for row in rows:
            if row.get("digest") == digest and row.get("status") == "pending":
                return str(row.get("id") or "")
        item = {
            "id": "j-" + uuid.uuid4().hex[:8],
            "kind": kind,
            "subject": _clip(subject, 80),
            "text": body,
            "regex_label": label,
            "digest": digest,
            "status": "pending",
            "created_at": _now(),
            "judgment": None,
        }
        rows.insert(0, item)
        _write_json(_root() / "judgments.json", rows[:MAX_CASES])
        return item["id"]
    except Exception:
        return None


def _key() -> str:
    for name in ("JEV_API_KEY", "TYPESAFE_API_KEY"):
        value = os.environ.get(name, "").strip()
        if value:
            return value
    # 优先从 ~/.dsh/.credentials.yaml 读取 JEV_API_KEY
    cred_yaml = Path.home() / ".dsh" / ".credentials.yaml"
    if cred_yaml.is_file():
        try:
            for line in cred_yaml.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if line.startswith("JEV_API_KEY:"):
                    return line.split(":", 1)[1].strip().strip('"').strip("'")
        except Exception:
            pass
    path = Path(os.environ.get("JEV_ENV_FILE", str(Path.home() / "deepseek-harness" / ".env")))
    if not path.is_file():
        return ""
    try:
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if line.startswith("JEV_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except Exception:
        return ""
    return ""


def key_ready() -> bool:
    return bool(_key())


def band_for(confidence: float, choice: str) -> str:
    if choice == "unclear":
        return "review"
    if confidence >= HIGH_CONFIDENCE:
        return "high"
    if confidence >= MID_CONFIDENCE:
        return "mid"
    return "low"


def effect_for(band: str) -> str:
    if band == "low":
        return "keep"
    if band == "high":
        return "suggest"
    return "review"


def interpret(kind: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    qid = QUESTIONS[kind][0]
    answer = ((payload or {}).get("answers") or {}).get(qid) or {}
    choice = str(answer.get("choice") or "")
    if choice not in QUESTIONS[kind][1]["criteria"]:
        raise ValueError("封闭判断没有返回可识别的选项")
    confidence = float(answer.get("confidence") or 0)
    band = band_for(confidence, choice)
    return {
        "choice": choice,
        "confidence": round(confidence, 4),
        "band": band,
        "effect": effect_for(band),
        "probabilities": answer.get("probabilities") or {},
    }


def _post(payload: Dict[str, Any], timeout: float) -> Dict[str, Any]:
    key = _key()
    if not key:
        raise RuntimeError("未配置 JEV_API_KEY")
    req = urllib.request.Request(
        JEV_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def run_pending(limit: int = 3, transport: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None, timeout: float = 8.0) -> Dict[str, Any]:
    limit = max(1, min(int(limit or 3), 10))
    rows = _cases()
    pending = [row for row in reversed(rows) if row.get("status") == "pending"]
    if not pending:
        return {"success": True, "ran": 0, "pending": 0, "key_ready": key_ready(), "message": "没有待判断的材料"}
    if transport is None and not key_ready():
        return {"success": False, "error": "未配置 JEV_API_KEY", "ran": 0, "pending": len(pending), "key_ready": False}
    ran = 0
    errors = 0
    by_id = {row.get("id"): row for row in rows}
    for row in pending[:limit]:
        kind = str(row.get("kind") or "")
        qid, question = QUESTIONS[kind]
        payload = {
            "model": JEV_MODEL,
            "state": f"正则或质检结论：{row.get('regex_label')}\n正文：\n{row.get('text')}",
            "questions": {qid: question},
        }
        try:
            data = transport(payload) if transport else _post(payload, timeout)
            judgment = interpret(kind, data)
            row["status"] = "done"
            row["judgment"] = judgment
            row["error"] = ""
        except Exception as exc:
            row["status"] = "error"
            row["error"] = str(exc)[:180]
            errors += 1
        row["judged_at"] = _now()
        by_id[row.get("id")] = row
        ran += 1
    ordered = []
    seen = set()
    for row in rows:
        current = by_id.get(row.get("id"), row)
        ordered.append(current)
        seen.add(current.get("id"))
    _write_json(_root() / "judgments.json", ordered[:MAX_CASES])
    return {
        "success": errors == 0,
        "ran": ran,
        "errors": errors,
        "pending": max(0, len(pending) - ran),
        "key_ready": True,
        "message": f"本轮判断 {ran} 条" + (f"，失败 {errors} 条" if errors else ""),
    }


def judgment_view(limit: int = 12) -> Dict[str, Any]:
    rows = _cases()
    pending = sum(1 for row in rows if row.get("status") == "pending")
    review = []
    recent = []
    for row in rows:
        if row.get("status") == "pending":
            continue
        public = {
            "id": row.get("id"),
            "kind": row.get("kind"),
            "subject": row.get("subject"),
            "regex_label": row.get("regex_label"),
            "status": row.get("status"),
            "error": row.get("error") or "",
            "created_at": row.get("created_at"),
            "judged_at": row.get("judged_at"),
            "judgment": row.get("judgment"),
        }
        recent.append(public)
        effect = ((row.get("judgment") or {}).get("effect"))
        if effect == "review":
            review.append(public)
        if len(recent) >= limit:
            break
    return {
        "pending": pending,
        "key_ready": key_ready(),
        "writeback": False,
        "review": [row for row in review if row.get("status") == "done"][:8],
        "recent": recent,
        "policy": "回写关闭。低把握沿用正则或质检。中把握和说不清进待复审。高把握只给建议，不改队列。",
    }


def status(force_brief: bool = False) -> Dict[str, Any]:
    import hermes_duty
    brief = hermes_duty.morning_brief(force=force_brief)
    handoffs = list_handoffs()
    return {
        "success": True,
        "key_ready": key_ready(),
        "morning": brief,
        "handoffs": handoffs.get("handoffs") or [],
        "owners": OWNERS,
        "judgments": judgment_view(),
    }
