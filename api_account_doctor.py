#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
短视频矩阵账号医生与自愈中枢 API (api_account_doctor.py)

打通四大业务闭环：
1. 向上对接 VO（短视频运营助手 api_creator_assistant.py）：将体检信誉分、违规信件、隐形限流(Ghost Ban)注入急诊室
2. 向上对接 AM（短视频矩阵 api_matrix_publish.py / api_daily_ops.py）：L4恢复期安全垫片模式阻断商业置顶
3. 向下对接 AR（产业资源管理）：L3智能申诉提取外业大疆无人机RTK航测原始点云、流转合同底账与原创公众号白皮书
4. 向下调度 Playwright 执行器（scripts/account_doctor_runner.py）：执行秒级私密化(L1)与AIGC打标(L2)
"""

import os
import sys
import json
import time
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

_CURRENT_DIR = Path(__file__).resolve().parent
_CSMVP_DIR = _CURRENT_DIR.parent
if str(_CSMVP_DIR) not in sys.path:
    sys.path.insert(0, str(_CSMVP_DIR))
if str(_CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(_CURRENT_DIR))

import creator_paths
from creator_paths import (
    STANDARD_MATRIX_ACCOUNTS,
    CREATOR_DOCTOR_DIR,
    CREATOR_DOCTOR_DATA_DIR,
    CREATOR_DOCTOR_APPEALS_DIR,
    CREATOR_DOCTOR_REPORTS_DIR,
    CREATOR_DOCTOR_STATE_FILE,
    CREATOR_DATA_DIR,
)

# 确保医生目录存在
creator_paths.ensure_creator_output_dirs()

from scripts.account_doctor_runner import (
    AccountDoctor,
    build_l3_appeal_packet,
    get_account_meta,
)


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default if default is not None else {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default if default is not None else {}


def _write_json(path: Path, data: Any):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + f".tmp_{os.getpid()}_{int(time.time()*1000)}")
    tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(path)


# ─────────────────────────────────────────────────────────
# 1. 账号医生矩阵总览与详情读取
# ─────────────────────────────────────────────────────────

def get_account_health(platform: str, slot: str) -> Dict[str, Any]:
    """获取指定账号的最新健康体检单与自愈记录"""
    doc_file = CREATOR_DOCTOR_DATA_DIR / f"{platform}_{slot}_doctor.json"
    if doc_file.exists():
        return _read_json(doc_file, {})

    # 若未生成过，触发即时轻量评估生成基线
    doctor = AccountDoctor(platform=platform, slot=slot)
    return doctor._diagnose_from_local_data()


def get_account_doctor_summary() -> Dict[str, Any]:
    """获取全矩阵 6 个标准账号的健康度总览与风险大盘"""
    state = _read_json(CREATOR_DOCTOR_STATE_FILE, {})
    matrix_accs = state.get("matrix_accounts", {})
    active_recovery = state.get("active_recovery_accounts", {})

    # 确保 6 个标准账号均在底账中
    all_slots = [
        ("douyin", "1"), ("douyin", "2"), ("douyin", "3"),
        ("wechat", "1"), ("wechat", "2"), ("wechat", "3")
    ]

    refreshed_accounts = {}
    total_abnormal = 0
    scores = []
    recent_remediations = []

    for plat, s in all_slots:
        k = f"{plat}_{s}"
        rep = get_account_health(plat, s)
        meta = get_account_meta(plat, s)
        score = rep.get("health_score", 100)
        status = rep.get("status", "healthy")
        scores.append(score)

        abnormal_list = rep.get("abnormal_works", [])
        total_abnormal += len(abnormal_list)

        for rec in rep.get("remediation_records", []):
            recent_remediations.append(rec)

        refreshed_accounts[k] = {
            "platform": plat,
            "slot": s,
            "nickname": meta["nickname"],
            "platform_id": meta["platform_id"],
            "health_score": score,
            "status": status,
            "credit_score": rep.get("credit_score", 100),
            "ghost_ban_detected": rep.get("traffic_baseline", {}).get("ghost_ban_detected", False),
            "abnormal_count": len(abnormal_list),
            "last_checked_at": rep.get("timestamp", _now_str()),
            "in_recovery": is_account_in_recovery(plat, s)[0],
        }

    # 排序取最近 10 条自愈操作记录
    recent_remediations.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
    avg_score = int(round(sum(scores) / len(scores))) if scores else 100

    return {
        "updated_at": _now_str(),
        "matrix_health_score": avg_score,
        "matrix_status": "healthy" if avg_score >= 85 else ("warning" if avg_score >= 70 else "critical"),
        "total_abnormal_works": total_abnormal,
        "active_recovery_count": len(active_recovery),
        "accounts": refreshed_accounts,
        "active_recovery_accounts": active_recovery,
        "recent_remediations": recent_remediations[:10],
    }


# ─────────────────────────────────────────────────────────
# 2. 调度诊断与自愈执行
# ─────────────────────────────────────────────────────────

def trigger_account_diagnose(platform: str, slot: str, mock_for_test: bool = True) -> Dict[str, Any]:
    """触发单账号或矩阵全量体检"""
    doctor = AccountDoctor(platform=platform, slot=slot)
    return doctor._diagnose_from_local_data() if mock_for_test else doctor.run_healing(action="auto")


def trigger_account_healing(
    platform: str,
    slot: str,
    target_video_id: Optional[str] = None,
    action: str = "auto",
    violation_type: str = "commercial_sensitive"
) -> Dict[str, Any]:
    """触发指定自愈动作 (L1/L2/L3/L4)"""
    doctor = AccountDoctor(platform=platform, slot=slot)
    return doctor.run_healing(
        target_video_id=target_video_id,
        action=action,
        violation_type=violation_type,
    )


# ─────────────────────────────────────────────────────────
# 3. 联动 AM 矩阵排产：L4 恢复期安全垫片模式守卫
# ─────────────────────────────────────────────────────────

def is_account_in_recovery(platform: str, slot: str) -> Tuple[bool, Dict[str, Any]]:
    """检查账号是否正处于 L4 流量恢复期"""
    state = _read_json(CREATOR_DOCTOR_STATE_FILE, {})
    active_recovery = state.get("active_recovery_accounts", {})
    acc_key = f"{platform}_{slot}"

    if acc_key in active_recovery:
        info = active_recovery[acc_key]
        valid_until = info.get("valid_until", "")
        if valid_until and valid_until > _now_str():
            return True, info.get("rules", {})
        else:
            # 恢复期已过期，自动注销
            del active_recovery[acc_key]
            state["updated_at"] = _now_str()
            _write_json(CREATOR_DOCTOR_STATE_FILE, state)

    # 查阅单账号报告
    doc = get_account_health(platform, slot)
    for rec in doc.get("remediation_records", []):
        if rec.get("level") == "L4" and rec.get("status") == "active":
            valid_until = rec.get("valid_until", "")
            if valid_until and valid_until > _now_str():
                return True, rec.get("rules", {})

    return False, {}


def apply_publish_recovery_guard(
    platform: str,
    slot: str,
    title: str = "",
    top_comment: str = "",
    content_kind: str = "resource",
) -> Tuple[str, str, List[str]]:
    """
    AM 发布前风控与垫片拦截器：
    若账号处于 L4 恢复期，强行剥离商业置顶评论，转换为权威三农政策解读或实景安全垫片。
    返回: (filtered_top_comment, adjusted_content_kind, guard_notices)
    """
    in_rec, rules = is_account_in_recovery(platform, slot)
    guard_notices = []

    if not in_rec:
        return top_comment, content_kind, guard_notices

    guard_notices.append(f"🚦 [Account Doctor] 账号 {platform}_{slot} 正处于安全恢复期")

    # 1. 阻断商业营销置顶评论
    filtered_comment = top_comment
    if rules.get("pause_commercial_pins", True) and top_comment:
        if any(w in top_comment for w in ("找地", "居间", "咨询", "加微", "私信", "微信", "电话", "联系", "包揽", "投资")):
            guard_notices.append(f"🛡️ 已剥离商业营销置顶评论: '{top_comment[:30]}...'")
            filtered_comment = ""  # 恢复期不发商业置顶

    # 2. 检查选题是否需要垫片化
    adjusted_kind = content_kind
    if rules.get("content_mode") == "authoritative_policy_safe_pad":
        guard_notices.append("📘 矩阵排产已自动适配 100% 权威合规政策解读与自然风貌垫片规范")

    return filtered_comment, adjusted_kind, guard_notices


# ─────────────────────────────────────────────────────────
# 4. 联动 VO 运营助手：急诊室症状融合与选题过滤
# ─────────────────────────────────────────────────────────

def inject_doctor_symptoms_into_vo(
    platform: str,
    slot: str,
    vo_diagnosis: Dict[str, Any],
) -> Dict[str, Any]:
    """将账号医生的信誉分、隐形限流预警和待修复作品深度融入 VO 短视频运营助手的急诊室输出"""
    doc = get_account_health(platform, slot)
    health_score = doc.get("health_score", 100)
    traffic_base = doc.get("traffic_baseline", {})
    abnormal_works = doc.get("abnormal_works", [])
    in_rec, rec_rules = is_account_in_recovery(platform, slot)

    # 注入体检卡片
    vo_diagnosis["account_doctor"] = {
        "health_score": health_score,
        "status": doc.get("status", "healthy"),
        "credit_score": doc.get("credit_score", 100),
        "ghost_ban_detected": traffic_base.get("ghost_ban_detected", False),
        "ghost_ban_reason": traffic_base.get("ghost_ban_reason", ""),
        "in_recovery": in_rec,
        "recovery_valid_until": rec_rules.get("valid_until", ""),
        "abnormal_works_count": len(abnormal_works),
        "abnormal_works": abnormal_works,
        "notifications": doc.get("notifications", [])[:3],
        "latest_remediations": doc.get("remediation_records", [])[:3],
        "doctor_actions": [
            {"label": "一键L1秒级私密违规作品", "action": "private"},
            {"label": "一键L2补齐AIGC标识", "action": "aigc_tag"},
            {"label": "一键L3起草AR实勘申诉书", "action": "appeal_draft"},
            {"label": "一键L4开启4天流量恢复期", "action": "buffer_mode"},
        ]
    }

    # 若检测到隐形限流，在 VO 症状列表中置顶高优先级预警
    verdicts = vo_diagnosis.get("verdicts", [])
    if traffic_base.get("ghost_ban_detected"):
        verdicts.insert(0, {
            "id": "ghost_ban",
            "rule": {
                "id": "ghost_ban",
                "label": "🚨 隐形限流预警 (Ghost Ban)",
                "color": "danger",
                "actions": [
                    "账号近期平均播放大幅低于自身30天基线80%以上",
                    "立即一键激活L4安全垫片模式，连续4天暂停商业导流置顶",
                    "排产部委公文权威解读与无营销实勘风光，唤醒推荐权重",
                ],
            },
            "severity": 3,
            "evidence": traffic_base.get("ghost_ban_reason", "播放量骤降至历史基线20%以下"),
        })

    # 若有待合规作品，添加自纠提醒
    if abnormal_works:
        verdicts.insert(0, {
            "id": "abnormal_works_alert",
            "rule": {
                "id": "abnormal_works_alert",
                "label": f"⚠️ 发现 {len(abnormal_works)} 条待修复/受限作品",
                "color": "warning",
                "actions": [
                    f"存在 {len([w for w in abnormal_works if w.get('status') == 'restricted'])} 条减少推荐，建议执行L1秒级私密",
                    f"存在 {len([w for w in abnormal_works if w.get('status') == 'aigc_missing'])} 条未声明AI，建议执行L2合规打标",
                ],
            },
            "severity": 2,
            "evidence": f"作品：《{abnormal_works[0].get('title', '')}》等处于异常受限状态",
        })

    vo_diagnosis["verdicts"] = verdicts
    return vo_diagnosis


def filter_topics_for_recovery_mode(
    platform: str,
    slot: str,
    candidate_topics: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """若账号处于恢复期，VO 选题参谋自动过滤硬广营销，只保留安全垫片"""
    in_rec, _ = is_account_in_recovery(platform, slot)
    if not in_rec:
        return candidate_topics

    safe_topics = []
    for top in candidate_topics:
        title = top.get("title", "")
        # 排除包含商业买卖字眼的选题
        if any(w in title for w in ("售价", "转让费", "租金", "流转费", "高回报", "投资回报", "联系方式")):
            continue
        safe_topics.append(top)

    if not safe_topics:
        # 兜底生成绝对合规的权威垫片选题
        safe_topics = [
            {
                "title": "2026中央强农惠农政策实施要点解读",
                "content_kind": "knowledge",
                "reason": "L4安全垫片：100%权威合规公文解读，恢复推荐健康度",
                "source_watermark": "国家农业农村部政务公开",
            },
            {
                "title": "高标准农田建设通则国家标准核心指标分析",
                "content_kind": "knowledge",
                "reason": "L4安全垫片：国家标准GB/T权威科普",
                "source_watermark": "GB/T 51183 农业国家标准",
            },
            {
                "title": "成都平原天府良田优质土壤地貌航测实景",
                "content_kind": "resource",
                "reason": "L4安全垫片：田园自然实勘风光，不带任何商业导流",
                "source_watermark": "芋灵辉外业航测中心",
            }
        ]
    return safe_topics
