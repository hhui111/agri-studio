#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
agent_auth.py — 8899 工作台智能体认证与三级授权网关 (Agent Authentication & 3-Tier Security Gate)

功能：
1. 机器人身份验证 (Agent Token 鉴权)：识别来自 3080 小芋、各业务岗及自动化脚本的机器调用。
2. 动作分级 (L0/L1/L2 权限管理)：
   - L0 (自动执行)：只读查询、状态巡检、AI 脚本生成、视频混剪合成、台账登记、自愈重启。
   - L1 (自动+汇报)：草稿生成、内部排期、标签画像打标、非破坏性配置保存。
   - L2 (红线审批)：外开发布、发信/私信实发、正式对外报价、破坏性删除库表与计价规则变更。
3. 飞书审批流联动：L2 动作自动拦截并推送飞书卡片，经辉哥批准后方可执行。
4. 全息审计流水：所有智能体调用均实时写入 logs/agent_calls.jsonl。
"""

import os
import sys
import re
import json
import hmac
import uuid
import time
from datetime import datetime
from pathlib import Path
from typing import Tuple, Dict, Any, Optional

WORKSPACE_DIR = Path(__file__).resolve().parent
TOKEN_PATH = Path.home() / ".agri_studio" / "agent_token"
APPROVALS_DIR = WORKSPACE_DIR / "data" / "approvals"
LOGS_DIR = WORKSPACE_DIR / "logs"
AUDIT_LOG_FILE = LOGS_DIR / "agent_calls.jsonl"

# 确保必要目录存在
APPROVALS_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)

# L2 红线动作集合：凡涉及直接对外发布、私信实发、破坏性删库、涉及资金/底牌改价的动作，必须审批！
L2_REDLINE_ACTIONS = {
    # 1. 外部社媒与矩阵直接发布 (涉及对外公开曝光)
    "matrix_browser_publish", "matrix_run_due_publish_tasks", "content.run_due_publish",
    "browser_publish", "resource_push_to_miniprogram", "resource_publish_to_miniprogram", "resource_delist_from_miniprogram", "land.publish_resource", "land.delist_resource",
    # 2. 外部私信/微信实发/商务对外直接发信 (涉及对外沟通与承诺)
    "save_wechat_mission_queue", "growth.save_wechat_missions", "save_wechat_missions",
    "growth.wechat_missions", "wechat_missions", "process_active_mining_dm_queue",
    "foreign_trade_send_email", "foreign_trade_send_quote", "submit_reply_feedback",
    # 3. 破坏性清理与删除动作 (防止数据损毁与磁盘破坏)
    "delete_account", "matrix_delete_account", "content.delete_account",
    "resource_delete_profile", "resource_bitable_delete_columns", "land.delete_profile",
    "growth.delete_customer", "matrix_purge_duplicate_mix_jobs", "matrix_purge_writeoff_trash",
    "matrix_delete_publish_task", "matrix_delete_video_artifacts",
    "wechat_miniprogram_delete", "brainstorm_history_delete", "creator_slot_map_delete",
    "system_disk_clean", "v2r_command", "dedup_stock_materials",
    # 4. 核心交易、退款、改价
    "growth.refund_order", "growth.mark_paid", "land.set_listing_price", "calculate_investment",
    # 5. 系统底层核心模块热重载与高危运维
    "short_drama_reload_core_modules"
}

# L1 动作：内部草稿、画像标注、内部排期
L1_INTERNAL_ACTIONS = {
    "foreign_trade_social_save_plan", "foreign_trade_social_add_record", "foreign_trade_update_task",
    "foreign_trade_add_feedback", "foreign_trade_add_memory", "foreign_trade_sync_crm", "foreign_trade_update_crm",
    "resource_update_profile", "resource_sync_profile", "resource_profile_private",
    "resource_feed_to_creator_topic",
    "save_cover_outro_config", "save_daily_path_config", "service_handoff_save",
    "content_loop_save_config", "content_loop_save_playbook", "matrix_save_mix_settings",
    "matrix_compact_schedule_times", "matrix_mark_publish_manual", "matrix_confirm_mix_qualified",
    "matrix_batch_confirm_qualified", "matrix_reject_mix_keep_materials", "matrix_set_material_selected",
    "matrix_auto_tag_materials", "matrix_generate_viral_copy_pool", "matrix_replicate_viral_row",
    "matrix_seed_local_accounts", "matrix_mark_authorized",
    "creator_slot_map_upsert", "creator_slot_map_sync_from_matrix", "creator_push_cycle_mark_updated",
    "archive_candidates"
}

# L0 动作：纯只读状态与队列查询（避免名字含 publish 等子串被启发式兜底误判为 L2）
L0_READONLY_ACTIONS = {
    "resource_mp_publish_preview",
    "matrix_publish_state", "matrix_list_publishable_videos", "matrix_publish_logs",
    "matrix_publish_task_summary", "matrix_publish_summary", "matrix_browser_publish_records",
    "content_loop_state", "content_loop_status", "get_leads", "get_wechat_leads", "get_wechat_mission_queue",
    "get_customer_profiles", "resource_profiles", "resource_growth_summary", "service_handoff_list",
    "matrix_get_fast_mix_job", "matrix_list_material_folder", "matrix_pipeline_overview", "matrix_get_mix_settings",
}


def _load_server_secret() -> str:
    """读取保存在 ~/.agri_studio/keys.json 的主密钥（用于服务端核验与审批身份验证）"""
    keys_file = Path.home() / ".agri_studio" / "keys.json"
    if keys_file.exists():
        try:
            data = json.loads(keys_file.read_text(encoding="utf-8"))
            return str(data.get("secret_key") or "").strip()
        except Exception:
            pass
    return ""


def _get_safe_approval_path(approval_id: str) -> Optional[Path]:
    """P1-1: 审批单号严格格式与路径防穿越校验 (只允许字母、数字、下划线、减号，且限定在 APPROVALS_DIR)"""
    if not approval_id or not isinstance(approval_id, str):
        return None
    clean_id = approval_id.strip()
    if not re.match(r"^appr_[a-zA-Z0-9_\-]+$", clean_id):
        return None
    target_path = (APPROVALS_DIR / f"{clean_id}.json").resolve()
    if not target_path.is_relative_to(APPROVALS_DIR.resolve()):
        return None
    return target_path


def load_agent_token() -> str:
    """读取保存在 ~/.agri_studio/agent_token 的机器访问令牌"""
    if TOKEN_PATH.exists():
        try:
            return TOKEN_PATH.read_text(encoding="utf-8").strip()
        except Exception:
            pass
    return ""


def verify_agent_request(req, body: Optional[dict] = None) -> Tuple[bool, str]:
    """
    检查 HTTP 请求是否携带合法的 Agent Token。
    支持从 Header `X-Agent-Token`、`Authorization: Bearer <token>` 或 body 中获取。
    返回 (is_valid, bot_id)
    """
    body = body if isinstance(body, dict) else {}
    server_token = load_agent_token()
    if not server_token:
        return False, ""

    client_token = (
        req.headers.get("X-Agent-Token")
        or body.get("agent_token")
        or body.get("_agent_token")
        or ""
    )
    if not client_token:
        auth_header = req.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            client_token = auth_header[7:].strip()

    if not client_token:
        return False, ""

    if hmac.compare_digest(str(client_token), str(server_token)):
        bot_id = (
            req.headers.get("X-Agent-Bot")
            or body.get("operator_bot")
            or body.get("bot_id")
            or "xiaoyu"
        )
        return True, str(bot_id).strip()

    return False, ""


def classify_action(action: str) -> str:
    """将动作分类为 L0, L1, L2（带保底关键词安全水闸与 fail-closed 机制）"""
    if not action or not isinstance(action, str):
        return "L1"
    clean_action = action.strip()
    if clean_action in L2_REDLINE_ACTIONS:
        return "L2"
    if clean_action in L1_INTERNAL_ACTIONS:
        return "L1"
    if clean_action in L0_READONLY_ACTIONS:
        return "L0"

    # 兜底防御性安全水闸：启发式拦截未登记的潜在高危动作
    act_lower = clean_action.lower()
    l2_keywords = (
        "delete", "purge", "drop", "publish", "refund", "reload_core_modules",
        "delist", "kill", "rmdir", "clean", "disk", "destroy", "writeoff",
        "reset", "exec", "command", "dedup"
    )
    if any(kw in act_lower for kw in l2_keywords):
        return "L2"

    l1_keywords = (
        "save", "update", "edit", "feed", "set_", "sync_", "upsert",
        "write", "modify", "patch", "archive", "pull", "create", "import",
        "build", "render", "reconcile", "mark_"
    )
    if any(kw in act_lower for kw in l1_keywords):
        return "L1"

    l0_keywords = (
        "get_", "list_", "query_", "fetch_", "read_", "check_", "status",
        "health", "inspect", "preview", "state", "summary", "report",
        "calculate", "search", "probe", "info", "view", "count", "metrics"
    )
    if any(kw in act_lower for kw in l0_keywords):
        return "L0"

    # P1-2: 严禁默认兜底 L0，未登记未知动作一律 fail-closed 升至 L1 内部审计级别
    return "L1"


def create_approval_request(
    action: str,
    bot_id: str,
    reason: str,
    body_params: Optional[dict] = None,
    operator: Optional[str] = None
) -> Dict[str, Any]:
    """
    创建 L2 动作审批单，并在本地落地并推送到飞书经辉哥审批。
    """
    body_params = body_params or {}
    # 过滤敏感 token
    safe_params = {k: v for k, v in body_params.items() if "token" not in k.lower()}
    
    approval_id = f"appr_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    now_iso = datetime.now().isoformat()
    expires_at = time.time() + 86400 # 24小时有效

    approval_record = {
        "approval_id": approval_id,
        "action": action,
        "bot_id": bot_id,
        "operator": operator or bot_id,
        "reason": reason or "执行 L2 关键业务操作",
        "params": safe_params,
        "params_summary": json.dumps(safe_params, ensure_ascii=False)[:300],
        "status": "pending",  # pending, approved, rejected, consumed
        "created_at": now_iso,
        "expires_at": expires_at,
        "approved_by": None,
        "approved_at": None,
        "feishu_message_id": None
    }

    file_path = APPROVALS_DIR / f"{approval_id}.json"
    file_path.write_text(json.dumps(approval_record, ensure_ascii=False, indent=2), encoding="utf-8")

    # 尝试调用飞书调度器推送审批交互卡片
    try:
        sys.path.insert(0, "/path/to/home/csMVP")
        from feishu_dispatcher import FeishuDispatcher
        dispatcher = FeishuDispatcher()
        
        card_content = (
            f"**🚨 【L2 核心安全水闸审批请求】**\n"
            f"- **发起岗位**：`{operator or bot_id}`\n"
            f"- **申请动作**：`{action}`\n"
            f"- **申请理由**：{reason or '常规业务放行'}\n"
            f"- **参数摘要**：`{approval_record['params_summary']}`\n"
            f"- **审批单号**：`{approval_id}`\n\n"
            f"💡 **审批操作提示**：\n"
            f"请安全管理员访问 8899 工作台审批中心或使用受信任终端核实后审批。\n"
            f"审批中心地址：`http://127.0.0.1:8899/#approvals`"
        )
        
        res = dispatcher.dispatch(
            bot_id=bot_id,
            content=card_content,
            title="L2 关键操作审批",
            msg_type="card"
        )
        if res.get("success"):
            approval_record["feishu_message_id"] = res.get("message_id")
            file_path.write_text(json.dumps(approval_record, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[agent_auth] 飞书审批卡片推送跳过或失败: {e}", file=sys.stderr)

    return approval_record


_GATE_DATA_FILE = Path("/path/to/home/csMVP/data/security_gate_requests.json")


def _bridge_gate_approval(action: str, gate_id: str) -> Optional[Path]:
    """把水闸（/api/gate）里已批准的请求落成本地审批单。

    水闸和本地审批是两套互不相通的存储：水闸里点了"批准"，agent_auth 这边看不到，
    L2 动作照样被拦——这就是"批了不生效"的根因。这里做一次桥接，落单之后仍然走
    verify_and_consume_approval 的统一核销（一次性、防重放、过期即失效）。
    """
    if not gate_id or not isinstance(gate_id, str):
        return None
    if not re.match(r"^GATE-\d{8}-[A-Za-z0-9]+$", gate_id.strip()):
        return None
    try:
        data = json.loads(_GATE_DATA_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None
    records = data.get("requests") if isinstance(data, dict) else data
    if not isinstance(records, list):
        return None
    target = None
    for rec in records:
        if isinstance(rec, dict) and rec.get("id") == gate_id:
            target = rec
            break
    if target is None:
        return None
    if str(target.get("status") or "").lower() != "approved":
        return None
    if target.get("action_type") != action:
        return None

    local_id = "appr_gate_" + re.sub(r"[^A-Za-z0-9_\-]", "_", gate_id.strip())
    file_path = _get_safe_approval_path(local_id)
    if file_path is None:
        return None
    if file_path.exists():
        return file_path
    record = {
        "id": local_id,
        "action": action,
        "status": "approved",
        "approved_by": target.get("decision_by") or "辉哥",
        "approved_at": target.get("decided_at") or datetime.now().isoformat(),
        "expires_at": time.time() + 24 * 3600,
        "gate_request_id": gate_id,
        "bridged_from": "security_gate",
    }
    try:
        file_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        return None
    return file_path


def verify_and_consume_approval(action: str, approval_id: str) -> Tuple[bool, str]:
    """核验并消耗审批单 (P1-1 路径安全校验)"""
    if not approval_id:
        return False, "缺少审批单号 (approval_id)"

    file_path = _get_safe_approval_path(approval_id)
    if file_path is None or not file_path.exists():
        bridged = _bridge_gate_approval(action, approval_id)
        if bridged is None:
            return False, f"审批单不存在或单号格式非法: {approval_id}"
        file_path = bridged

    try:
        record = json.loads(file_path.read_text(encoding="utf-8"))
    except Exception as e:
        return False, f"审批单损坏: {e}"

    if record.get("action") != action:
        return False, f"审批单动作不匹配: 申请的是 {record.get('action')}, 当前执行的是 {action}"

    status = record.get("status")
    if status == "consumed":
        return False, f"审批单已于 {record.get('consumed_at')} 消耗，严禁重复使用"
    if status == "rejected":
        return False, f"审批单已被驳回: {record.get('reject_reason', '无原因')}"
    if status != "approved":
        return False, f"审批单当前状态为 [{status}]，尚未经辉哥批准"

    if time.time() > record.get("expires_at", 0):
        record["status"] = "expired"
        file_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        return False, "审批单已过期 (有效期 24 小时)"

    # 核验通过，立即置为 consumed (一次性防重放)
    record["status"] = "consumed"
    record["consumed_at"] = datetime.now().isoformat()
    file_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return True, ""


def approve_request(
    approval_id: str,
    approver: str = "huige",
    auth_token: Optional[str] = None,
    is_tty_confirmed: bool = False
) -> Dict[str, Any]:
    """批准审批单 (带防自批自执、路径穿越防御及服务端可验证身份安全门禁 P0-1, P1-1, P1-22)"""
    file_path = _get_safe_approval_path(approval_id)
    if file_path is None or not file_path.exists():
        return {"success": False, "error": f"审批单不存在或单号格式非法: {approval_id}"}
    try:
        record = json.loads(file_path.read_text(encoding="utf-8"))
    except Exception as e:
        return {"success": False, "error": f"审批单解析损坏: {e}"}

    if record.get("status") == "consumed":
        return {"success": False, "error": "该审批单已消耗完成"}

    # 防智能体自批自执安全门禁
    bot_id = str(record.get("bot_id") or "").strip().lower()
    operator = str(record.get("operator") or "").strip().lower()
    clean_approver = str(approver or "").strip().lower()

    if clean_approver and (clean_approver == bot_id or clean_approver == operator):
        return {
            "success": False,
            "error": f"防自批自执安全拦截：申请人 ({record.get('operator') or record.get('bot_id')}) 严禁自行批准 L2 红线审批单！"
        }
    if any(k in clean_approver for k in ("bot", "agent", "crawler", "assistant")):
        return {
            "success": False,
            "error": f"安全拦截：严禁由机器/智能体身份 ({approver}) 批准 L2 红线审批单，必须由辉哥人工确认批准！"
        }

    # P1-22: 验证审批人真实身份凭证 (服务端秘钥验证 或 交互式 TTY 确认)
    server_secret = _load_server_secret()
    is_authorized = False

    if auth_token and server_secret and hmac.compare_digest(str(auth_token).strip(), server_secret):
        is_authorized = True
    elif is_tty_confirmed and sys.stdin.isatty():
        is_authorized = True
    elif "8899控制台" in str(approver) and auth_token and server_secret and hmac.compare_digest(str(auth_token).strip(), server_secret):
        is_authorized = True

    if not is_authorized:
        return {
            "success": False,
            "error": "安全拦截：审批必须由真实终端交互确认 (TTY) 或提供服务端可验证身份密钥 (secret_key)，拒绝脚本/智能体自声明 approver 绕行"
        }

    record["status"] = "approved"
    record["approved_by"] = approver
    record["approved_at"] = datetime.now().isoformat()
    record["auth_method"] = "secret_key" if (auth_token and server_secret and hmac.compare_digest(str(auth_token).strip(), server_secret)) else "interactive_tty"
    file_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"success": True, "approval": record}


def reject_request(approval_id: str, reason: str = "") -> Dict[str, Any]:
    """驳回审批单 (P1-1 路径安全校验)"""
    file_path = _get_safe_approval_path(approval_id)
    if file_path is None or not file_path.exists():
        return {"success": False, "error": f"审批单不存在或单号格式非法: {approval_id}"}
    try:
        record = json.loads(file_path.read_text(encoding="utf-8"))
    except Exception as e:
        return {"success": False, "error": f"审批单解析损坏: {e}"}

    record["status"] = "rejected"
    record["reject_reason"] = reason or "辉哥人工驳回"
    record["rejected_at"] = datetime.now().isoformat()
    file_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"success": True, "approval": record}


def list_approvals(status_filter: Optional[str] = None) -> list:
    """获取审批单列表"""
    results = []
    for p in sorted(APPROVALS_DIR.glob("appr_*.json"), key=os.path.getmtime, reverse=True):
        try:
            item = json.loads(p.read_text(encoding="utf-8"))
            if status_filter and item.get("status") != status_filter:
                continue
            results.append(item)
        except Exception:
            continue
    return results


def log_agent_call(
    bot_id: str,
    action: str,
    level: str,
    success: bool,
    error_msg: Optional[str] = None,
    approval_id: Optional[str] = None,
    extra: Optional[dict] = None
):
    """记录智能体操作审计流水"""
    entry = {
        "timestamp": datetime.now().isoformat(),
        "bot_id": bot_id,
        "action": action,
        "level": level,
        "success": success,
        "error": error_msg,
        "approval_id": approval_id,
        "extra": extra or {}
    }
    try:
        with open(AUDIT_LOG_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"[agent_auth] 审计流水写入异常: {e}", file=sys.stderr)
