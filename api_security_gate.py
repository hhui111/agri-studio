# -*- coding: utf-8 -*-
"""
api_security_gate.py — 8899 安全水闸待审批中心后端模块

坚守辉哥安全红线：凡涉及向外部客户/社媒直接公开发布、对外商务发信、财务支付交易、
破坏性删除业务数据库或清空历史台账、以及擅自篡改核心商业逻辑等重大行为，
必须自动进入该水闸，呈报辉哥在 8899 工作台或飞书一键审批放行。
"""

import os
import sys
import json
import uuid
import time
from datetime import datetime
from pathlib import Path
from flask import Blueprint, request, jsonify

# 尝试载入飞书分流调度器
try:
    cs_mvp_dir = str(Path(__file__).resolve().parent.parent)
    if cs_mvp_dir not in sys.path:
        sys.path.insert(0, cs_mvp_dir)
    from feishu_dispatcher import FeishuDispatcher
    _feishu = FeishuDispatcher()
except Exception as _fe_init_err:
    _feishu = None
    print(f"[SecurityGate] 飞书调度器加载提示: {_fe_init_err}", file=sys.stderr)

GATE_DATA_FILE = Path("/path/to/home/csMVP/data/security_gate_requests.json")

def _load_requests():
    if not GATE_DATA_FILE.exists():
        return []
    try:
        with open(GATE_DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data.get("requests", [])
    except Exception as e:
        print(f"[SecurityGate] 读取水闸数据异常: {e}", file=sys.stderr)
        return []

def _save_requests(requests_list):
    try:
        GATE_DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(GATE_DATA_FILE, "w", encoding="utf-8") as f:
            json.dump({"requests": requests_list, "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[SecurityGate] 保存水闸数据异常: {e}", file=sys.stderr)

def submit_request(bot_id, operator, action_type, title, details, evidence_files=None, payload=None):
    """提交一个需要辉哥人工裁决的水闸请求"""
    requests_list = _load_requests()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    req_id = f"GATE-{datetime.now().strftime('%Y%m%d')}-{str(uuid.uuid4())[:6].upper()}"
    
    new_req = {
        "id": req_id,
        "created_at": now_str,
        "bot_id": bot_id,
        "operator": operator or bot_id,
        "action_type": action_type,
        "title": title,
        "details": details,
        "evidence_files": evidence_files or [],
        "payload": payload or {},
        "status": "pending",  # pending, approved, rejected
        "decision_by": "",
        "decided_at": "",
        "reason": ""
    }
    requests_list.insert(0, new_req)
    _save_requests(requests_list)

    # 飞书审批卡片推送（安全红线通知：必须经辉哥人工确认）
    if _feishu:
        try:
            bot_key = bot_id if bot_id in ["matrix-officer", "jack", "labor-budget", "xiaoyu", "short-drama"] else "ertong"
            card_content = (
                f"**🚨 安全水闸待审批单**\n"
                f"- **审批单号**: `{req_id}`\n"
                f"- **发起岗位**: {operator} (`{bot_id}`)\n"
                f"- **拦截事项**: **{title}**\n"
                f"- **操作类别**: `{action_type}`\n"
                f"- **详情说明**: {details}\n\n"
                f"👉 *操作提示：请在 8899 工作台安全水闸界面，或通过飞书回复【批准/拒绝】执行终审放行。*"
            )
            color = "red" if action_type in ["finance_payment", "matrix_publish", "destructive_delete"] else "orange"
            _feishu.dispatch(
                bot_id=bot_key,
                title=f"🚨 【水闸待审】{title[:25]}",
                content=card_content,
                msg_type="card"
            )
        except Exception as _fe_push_err:
            print(f"[SecurityGate] 飞书推送异常: {_fe_push_err}", file=sys.stderr)

    return new_req

def _execute_wechat_resource_archive(target):
    """水闸批准后，自动将采集暂存的微信图片/视频与客户基本情况写入 8899 产业资源管理 (AR)"""
    import shutil
    payload = target.get("payload") or {}
    file_paths = payload.get("files") or target.get("evidence_files") or []
    existing_files = [p for p in file_paths if isinstance(p, str) and os.path.isfile(p)]
    if not existing_files:
        return {"success": False, "error": "暂存目录中未找到可建档的图片或视频文件"}

    class _LocalFileStorage:
        def __init__(self, path):
            self._path = path
            self.filename = os.path.basename(path)

        def save(self, dst):
            shutil.copy2(self._path, dst)

    try:
        import api_resource_management
        storages = [_LocalFileStorage(p) for p in existing_files]
        notes = str(payload.get("notes") or target.get("details") or "").strip()
        category = str(payload.get("category") or "").strip()
        return api_resource_management.upload_media_batch(storages, notes=notes, category_override=category)
    except Exception as exc:
        return {"success": False, "error": f"AR 建档执行异常: {exc}"}


def decide_request(req_id, decision, decision_by="辉哥", reason=""):
    """审批水闸请求：approved 或 rejected；若为微信资源建档单且批准，自动执行 8899 AR 建档"""
    requests_list = _load_requests()
    target = None
    for r in requests_list:
        if r.get("id") == req_id:
            target = r
            break
            
    if not target:
        return {"success": False, "error": f"未找到请求 ID: {req_id}"}
        
    target["status"] = "approved" if decision.lower() in ["approve", "approved", "同意", "批准"] else "rejected"
    target["decision_by"] = decision_by
    target["decided_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    target["reason"] = reason

    archive_result = None
    if target["status"] == "approved" and target.get("action_type") == "wechat_resource_archive":
        if not target.get("archive_result", {}).get("success"):
            archive_result = _execute_wechat_resource_archive(target)
            target["archive_result"] = archive_result
    
    _save_requests(requests_list)
    res = {"success": True, "request": target}
    if archive_result is not None:
        res["archive_result"] = archive_result
    return res

def get_pending_requests():
    """获取所有处于待审批状态的请求"""
    requests_list = _load_requests()
    return [r for r in requests_list if r.get("status") == "pending"]

def get_all_requests(limit=50):
    """获取最近的水闸审批记录"""
    requests_list = _load_requests()
    return requests_list[:limit]

# 创建 Flask Blueprint
gate_bp = Blueprint("security_gate", __name__)


def _console_write_allowed(body=None):
    """水闸审批必须来自本地 8899 控制台（Origin/Referer + 会话 write_token）。

    修复前 /api/gate/decide 完全无鉴权，任何本机进程都能把待批单标记为
    "辉哥已批准"，审批链因此可被伪造。此处 fail-closed：异常一律视为拒绝。
    """
    try:
        import agri_studio as _app
        return bool(_app._write_request_allowed(body if isinstance(body, dict) else None))
    except Exception:
        return False


def _console_read_allowed():
    """水闸列表/详情含审批内容与 payload，按敏感读处理。"""
    try:
        import agri_studio as _app
        return bool(_app._sensitive_request_allowed())
    except Exception:
        return False


def _forbidden(message, code):
    return jsonify({
        "success": False,
        "error_code": code,
        "error": message,
    }), 403


@gate_bp.route("/api/gate/list", methods=["GET"])
def api_gate_list():
    if not _console_read_allowed():
        return _forbidden("水闸审批列表仅允许从本地 8899 工作台读取，请刷新页面后重试。", "FORBIDDEN_READ")
    status_filter = request.args.get("status", "pending")
    requests_list = _load_requests()
    if status_filter == "pending":
        res = [r for r in requests_list if r.get("status") == "pending"]
    elif status_filter == "all":
        res = requests_list[:50]
    else:
        res = [r for r in requests_list if r.get("status") == status_filter]
    return jsonify({"success": True, "requests": res, "pending_count": len([r for r in requests_list if r.get("status") == "pending"])})

@gate_bp.route("/api/gate/submit", methods=["POST"])
def api_gate_submit():
    data = request.json or {}
    bot_id = data.get("bot_id", "unknown")
    operator = data.get("operator", bot_id)
    action_type = data.get("action_type", "general")
    title = data.get("title", "未命名水闸审批请求")
    details = data.get("details", "")
    evidence_files = data.get("evidence_files", [])
    payload = data.get("payload", {})
    
    req = submit_request(bot_id, operator, action_type, title, details, evidence_files, payload)
    return jsonify({"success": True, "request": req})

@gate_bp.route("/api/gate/decide", methods=["POST"])
def api_gate_decide():
    data = request.json or {}
    if not _console_write_allowed(data):
        return _forbidden("审批操作仅允许从本地 8899 工作台发起，请核实身份后重试。", "FORBIDDEN_WRITE")

    req_id = data.get("id")
    decision = data.get("decision", "reject")
    # 审批人身份由服务端固定，不接受客户端传入，杜绝伪造与自批
    decision_by = "辉哥(8899控制台)"
    reason = data.get("reason", "")

    if not req_id:
        return jsonify({"success": False, "error": "缺少请求 ID"}), 400

    # 防自批：申请方（bot/operator）不得作为审批方
    for _r in _load_requests():
        if _r.get("id") == req_id:
            _applicant = str(_r.get("bot_id") or "").strip().lower()
            if _applicant and _applicant in ("huige", "辉哥", decision_by.lower()):
                return jsonify({"success": False, "error": "申请方与审批方不得为同一主体"}), 403
            break

    res = decide_request(req_id, decision, decision_by, reason)
    return jsonify(res)


@gate_bp.route("/api/gate/status/<req_id>", methods=["GET"])
def api_gate_status(req_id):
    if not _console_read_allowed():
        return _forbidden("水闸审批详情仅允许从本地 8899 工作台读取。", "FORBIDDEN_READ")
    requests_list = _load_requests()
    for r in requests_list:
        if r.get("id") == req_id:
            return jsonify({"success": True, "request": r})
    return jsonify({"success": False, "error": "未找到请求"}), 404

# ===== 跨岗交接工单总线 API =====

@gate_bp.route("/api/handoff/list", methods=["GET"])
def api_handoff_list():
    bot = request.args.get("bot")
    status = request.args.get("status")
    try:
        import service_plane
        tickets = service_plane.list_handoffs().get("handoffs") or []
        filtered = []
        for t in tickets:
            if bot and t.get("owner") != bot and t.get("from_owner") != bot:
                continue
            if status and t.get("status") != status:
                continue
            filtered.append({**t, "to_bot": t.get("owner"), "from_bot": t.get("from_owner")})
        return jsonify({"success": True, "tickets": filtered, "count": len(filtered)})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

