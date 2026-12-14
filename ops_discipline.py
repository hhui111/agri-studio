# -*- coding: utf-8 -*-
"""8899 从 8900 迁回的运营纪律：待办直达、版本绑定、人闸发布、安全区、账号差异、复盘单变量。"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

SAFE_AREA = {
    "width": 1080,
    "height": 1920,
    "x_min": 96,
    "x_max": 900,
    "y_min": 240,
    "y_max": 1440,
}

# 六账号封面 / 开头 / 结尾分化。playbook 可覆盖，这里是保底。
ACCOUNT_IDENTITY = {
    "douyin_1": {
        "cover_structure": "地区+面积+价格，实拍首帧作封面",
        "opening": "前3秒极限反常识/瑕疵自曝黄金钩子！首句10~18字且必须以「！」或「？」结尾（严禁平淡句号与说教废话）",
        "ending": "评论区只留地区和所需面积，匹配实勘档案！",
        "cover_type": "poster",
    },
    "douyin_2": {
        "cover_structure": "数字+地区+时效，数据卡片封面",
        "opening": "前3秒极端损失恐惧/算死账黄金钩子！首句10~18字且必须以「！」或「？」结尾（严禁平淡句号与说教废话）",
        "ending": "评论区说说你打算种什么，帮你测算盈亏平衡点！",
        "cover_type": "poster",
    },
    "douyin_3": {
        "cover_structure": "条款结论+红线，政策卡封面",
        "opening": "前3秒撕开合同遮羞布/紧急喝止黄金钩子！首句10~18字且必须以「！」或「？」结尾（严禁平淡句号与说教废话）",
        "ending": "签字拿地前逐条排查雷区，点赞收藏备用！",
        "cover_type": "policy",
    },
    "wechat_1": {
        "cover_structure": "真实项目全案封面，突出可核验点",
        "opening": "前3秒第一视角深度实勘实锤爆料钩子！首句14~22字且必须以「！」或「？」结尾（严禁平淡句号与说教废话）",
        "ending": "真实资源已建档，转发给合伙人或家人一起核验！",
        "cover_type": "poster",
    },
    "wechat_2": {
        "cover_structure": "规划造价全案封面，突出投资模型与ROI",
        "opening": "前3秒动工紧急喝止/全周期预算踩坑钩子！首句14~22字且必须以「！」或「？」结尾（严禁平淡句号与说教废话）",
        "ending": "收藏这份投资测算清单，转发给团队核验！",
        "cover_type": "poster",
    },
    "wechat_3": {
        "cover_structure": "法务合规风控封面，一条讲透一个生死排雷点",
        "opening": "前3秒长周期资产清零恐惧/霸王条款排雷钩子！首句14~22字且必须以「！」或「？」结尾（严禁平淡句号与说教废话）",
        "ending": "收藏这份排查清单，转给村干部和合伙人！",
        "cover_type": "policy",
    },
}

_RESTRICTED_MARKERS = (
    "自己可见",
    "仅自己可见",
    "作品限制",
    "限制自己可见",
    "审核未通过",
    "违规",
    "平台通知",
    "可能存在批量发布",
    "低质内容",
)


class SafeAreaError(ValueError):
    """文字图层越出 1080×1920 保守安全区时停片。"""


def file_sha256(path: Any) -> str:
    fp = Path(str(path or "")).expanduser()
    if not fp.is_file():
        return ""
    digest = hashlib.sha256()
    with fp.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def identity_for_account(account_key: str, playbook_acct: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    base = dict(ACCOUNT_IDENTITY.get(str(account_key or ""), {}))
    acct = playbook_acct if isinstance(playbook_acct, dict) else {}
    for key in ("cover_structure", "opening", "ending", "cover_type"):
        val = str(acct.get(key) or "").strip()
        if val:
            base[key] = val
    return base


def identity_prompt_lines(account_key: str, playbook_acct: Optional[Dict[str, Any]] = None) -> List[str]:
    ident = identity_for_account(account_key, playbook_acct)
    lines = []
    if ident.get("cover_structure"):
        lines.append(f"本号封面结构：{ident['cover_structure']}；禁止套用其他账号片头片尾。")
    if ident.get("opening"):
        lines.append(f"本号开头方式：{ident['opening']}")
    if ident.get("ending"):
        lines.append(f"本号结尾行动：{ident['ending']}")
    experiment = (playbook_acct or {}).get("next_experiment") if isinstance(playbook_acct, dict) else None
    if isinstance(experiment, dict) and experiment.get("variable"):
        keep = experiment.get("keep") or []
        keep_txt = "、".join(str(x) for x in keep if x) or "其余要素"
        lines.append(
            f"下一稿只改一个变量：{experiment['variable']}。"
            f"{experiment.get('reason') or ''}保持{keep_txt}不变。"
        )
    else:
        lines.append("下一稿只改一个变量（标题/开头/封面/结尾四选一），禁止同时改钩子和选题。")
    return lines


def confirm_account_name(expected: str, provided: str) -> Tuple[bool, str]:
    want = re.sub(r"\s+", "", str(expected or ""))
    got = re.sub(r"\s+", "", str(provided or ""))
    if not want:
        return False, "目标账号原名为空，拒绝发布"
    if not got:
        return False, "请输入浏览器里看到的账号原名后再发布"
    if want != got:
        return False, f"账号原名不一致：要求「{expected}」，输入「{provided}」"
    return True, ""


def review_bound_to_file(review: Optional[Dict[str, Any]], video_path: Any) -> Tuple[bool, str]:
    """改稿后旧审核失效：成片 SHA256 必须与审核记录一致。"""
    review = review if isinstance(review, dict) else {}
    current = file_sha256(video_path)
    bound = str(review.get("content_sha256") or review.get("video_sha256") or "").strip()
    if not current:
        return False, "成片文件不存在，审核无效"
    if not bound:
        return False, "旧审核未绑定成片指纹，改稿后须重审"
    if bound != current:
        return False, "成片已改，旧审核已作废，请重审后再发布"
    return True, current


def attach_review_fingerprint(review: Dict[str, Any], video_path: Any) -> Dict[str, Any]:
    out = dict(review or {})
    digest = file_sha256(video_path)
    if digest:
        out["content_sha256"] = digest
        out["video_sha256"] = digest
    return out


def invalidate_stale_mix_item(item: Dict[str, Any]) -> Dict[str, Any]:
    item = dict(item or {})
    review = item.get("review") if isinstance(item.get("review"), dict) else {}
    ok, reason = review_bound_to_file(review, item.get("video_path"))
    if ok:
        return item
    item["publish_eligible"] = False
    item["review_required"] = True
    item["review_stale"] = True
    item["review_stale_reason"] = reason
    status = str(item.get("status") or "")
    if "作废" not in status:
        item["status"] = f"审核已作废：{reason}"
    return item


def box_in_safe_area(x0: float, y0: float, x1: float, y1: float, label: str = "图层") -> None:
    area = SAFE_AREA
    if x0 < area["x_min"] or y0 < area["y_min"] or x1 > area["x_max"] or y1 > area["y_max"]:
        raise SafeAreaError(
            f"{label}越出安全区 "
            f"({int(x0)},{int(y0)})-({int(x1)},{int(y1)})，"
            f"允许 x{area['x_min']}-{area['x_max']} y{area['y_min']}-{area['y_max']}，已停片"
        )


def validate_center_text(cx: float, cy: float, font_size: float, lines: int = 1, max_width: float = 720, label: str = "文字") -> None:
    allowed_half = min(cx - SAFE_AREA["x_min"], SAFE_AREA["x_max"] - cx)
    requested_half = float(max_width) / 2
    if requested_half > allowed_half + 0.5:
        raise SafeAreaError(f"{label}宽度超出安全区")
    half_w = min(requested_half, allowed_half)
    half_h = max(8.0, float(font_size) * max(1, int(lines)) / 2 + 4)
    box_in_safe_area(cx - half_w, cy - half_h, cx + half_w, cy + half_h, label)


def validate_rect(x0: float, y0: float, x1: float, y1: float, label: str = "图层") -> None:
    box_in_safe_area(x0, y0, x1, y1, label)


def is_restricted_event(entry: Optional[Dict[str, Any]], review: Optional[Dict[str, Any]] = None) -> bool:
    blobs = [entry or {}, review or {}]
    text = json.dumps(blobs, ensure_ascii=False)
    return any(marker in text for marker in _RESTRICTED_MARKERS)


def pick_next_experiment(growth_reasons: Iterable[str], label: str) -> Dict[str, str]:
    joined = " ".join(str(x) for x in (growth_reasons or []))
    keep = ["选题", "封面", "结尾"]
    variable = "标题"
    reason = f"{label} 复盘后下一稿只改标题钩子"
    if any(token in joined for token in ("5秒", "完播", "2秒", "跳出", "开头")):
        variable, keep, reason = "开头", ["选题", "标题", "结尾"], f"{label} 留存偏弱，下一稿只改开头 3 秒"
    elif any(token in joined for token in ("评论", "线索", "私信", "行动")):
        variable, keep, reason = "结尾", ["选题", "标题", "开头"], f"{label} 行动不足，下一稿只改结尾引导"
    elif any(token in joined for token in ("点击", "封面")):
        variable, keep, reason = "封面", ["选题", "开头", "结尾"], f"{label} 点击偏弱，下一稿只改封面信息结构"
    return {"variable": variable, "keep": keep, "reason": reason, "review_window": label}


def learning_decision(entry: Dict[str, Any], review: Dict[str, Any], label: str) -> Dict[str, Any]:
    """同窗口才学习；受限作品隔离；产出下一稿单变量。"""
    if str(review.get("review_window") or label) != str(label):
        return {"skip": True, "reason": "禁止用其他观察窗口的数据学习"}
    if is_restricted_event(entry, review):
        return {
            "skip": True,
            "restricted": True,
            "reason": "受限/审核限制作品不进入普通高低表现样本",
            "bucket": "restricted_events",
        }
    score = float(review.get("growth_score") or 0)
    if label == "2h":
        return {"skip": True, "reason": "2h 只确认状态，不改下一稿模板"}
    if score >= 50:
        tier = "high_performance"
    elif 0 < score <= 35:
        tier = "low_performance"
    else:
        return {"skip": True, "reason": "中性样本不驱动下一稿"}
    experiment = pick_next_experiment(review.get("growth_reasons") or [], label)
    return {"skip": False, "tier": tier, "experiment": experiment, "score": score}


def _now_dt() -> datetime:
    return datetime.now()


def _parse_dt(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", ""))
    except Exception:
        return None


def collect_attention_items(now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """给今日运营 C 位：待办直达成片 / 登录 / 复盘，而不是只跳页签。"""
    now = now or _now_dt()
    items: List[Dict[str, Any]] = []
    items.extend(_attention_from_mix_jobs())
    items.extend(_attention_from_publish_tasks())
    items.extend(_attention_from_reviews(now))
    severity_order = {"critical": 0, "warning": 1, "info": 2}
    items.sort(key=lambda row: (severity_order.get(row.get("severity"), 9), row.get("title") or ""))
    return items[:20]


def _attention_from_mix_jobs() -> List[Dict[str, Any]]:
    items = []
    try:
        from creator_paths import MATRIX_MIX_JOBS_FILE
        jobs = json.loads(Path(MATRIX_MIX_JOBS_FILE).read_text("utf-8")) if Path(MATRIX_MIX_JOBS_FILE).exists() else {}
    except Exception:
        return items
    if not isinstance(jobs, dict):
        return items
    for job_id, job in jobs.items():
        if not isinstance(job, dict):
            continue
        updated = _parse_dt(job.get("updated_at") or job.get("created_at"))
        if updated and (_now_dt() - updated).days > 14:
            continue
        status = str(job.get("status") or "")
        if status in {"interrupted", "uncertain"}:
            items.append(_item(
                f"mix:{job_id}:interrupted",
                "critical",
                f"成片中断 · {job_id[-8:]}",
                job.get("message") or "服务中断，结果待核验，禁止自动重发",
                "ai-fast-mix",
                "去看成片",
                target_kind="mix_job",
                target_id=str(job_id),
            ))
            continue
        results = ((job.get("result") or {}).get("results") or []) if isinstance(job.get("result"), dict) else []
        for idx, row in enumerate(results):
            if not isinstance(row, dict):
                continue
            stale = invalidate_stale_mix_item(row)
            title = str(stale.get("title") or stale.get("name") or "未命名成片")[:36]
            account = str(stale.get("target_account_name") or stale.get("target_account_id") or "")
            if stale.get("review_stale") or stale.get("review_required") or not stale.get("publish_eligible"):
                if not stale.get("success"):
                    continue
                items.append(_item(
                    f"mix:{job_id}:{idx}:review",
                    "warning",
                    f"待审核 · {account} · {title}",
                    stale.get("review_stale_reason") or stale.get("status") or "成片待人工审核",
                    "ai-fast-mix",
                    "去审核这条成片",
                    target_kind="mix_job",
                    target_id=str(job_id),
                    target_index=idx,
                    account_name=account,
                    video_title=title,
                ))
    return items


def _attention_from_publish_tasks() -> List[Dict[str, Any]]:
    items = []
    try:
        from creator_paths import MATRIX_TASKS_FILE
        tasks = json.loads(Path(MATRIX_TASKS_FILE).read_text("utf-8")) if Path(MATRIX_TASKS_FILE).exists() else []
    except Exception:
        return items
    if not isinstance(tasks, list):
        return items
    for task in reversed(tasks[-80:]):
        if not isinstance(task, dict):
            continue
        status = str(task.get("status") or "")
        title = str(task.get("title") or task.get("video_name") or "未命名")[:36]
        account = str(task.get("account_name") or "")
        task_id = str(task.get("id") or "")
        if status in {"待发布"}:
            items.append(_item(
                f"pub:{task_id}:confirm",
                "warning",
                f"待核对原名发布 · {account} · {title}",
                "发布前请输入浏览器里看到的账号原名，确认后才启动",
                "ai-fast-mix",
                "去确认发布",
                target_kind="publish_task",
                target_id=task_id,
                account_name=account,
                video_title=title,
            ))
        elif status in {"发布结果不明", "uncertain", "interrupted"}:
            items.append(_item(
                f"pub:{task_id}:uncertain",
                "critical",
                f"发布结果不明 · {account} · {title}",
                task.get("message") or "中断任务禁止自动重发，请人工核对平台后再决定",
                "ai-fast-mix",
                "去核对该条发布",
                target_kind="publish_task",
                target_id=task_id,
                account_name=account,
                video_title=title,
            ))
        elif "验证码" in str(task.get("message") or "") or "登录" in str(task.get("message") or ""):
            items.append(_item(
                f"pub:{task_id}:login",
                "critical",
                f"需要登录 · {account}",
                task.get("message") or "独立浏览器登录失效",
                "creator-management",
                "去处理登录",
                target_kind="login",
                target_id=task_id,
                account_name=account,
            ))
        if len(items) >= 8:
            break
    return items


def _attention_from_reviews(now: datetime) -> List[Dict[str, Any]]:
    items = []
    try:
        from api_creator_assistant import ASSISTANT_DIR
        schedule_path = Path(ASSISTANT_DIR) / "review_schedule.jsonl"
        if not schedule_path.exists():
            return items
        lines = schedule_path.read_text("utf-8").splitlines()
    except Exception:
        return items
    for line in reversed(lines[-80:]):
        try:
            entry = json.loads(line)
        except Exception:
            continue
        if not isinstance(entry, dict):
            continue
        title = str(entry.get("video_title") or entry.get("video_id") or "作品")[:36]
        account = f"{entry.get('platform') or ''} {entry.get('account_id') or ''}".strip()
        reviews = entry.get("reviews") if isinstance(entry.get("reviews"), dict) else {}
        for label in ("2h", "24h", "72h"):
            due = _parse_dt(entry.get(f"review_{label}_at"))
            if not due or due > now:
                continue
            if reviews.get(label):
                continue
            items.append(_item(
                f"review:{entry.get('id')}:{label}",
                "warning",
                f"{label} 复盘到期 · {account} · {title}",
                "只比同账号同窗口；缺数留空；受限作品不进普通样本",
                "creator-management",
                "去复盘这条",
                target_kind="review",
                target_id=str(entry.get("id") or ""),
                account_name=account,
                video_title=title,
            ))
        if len(items) >= 6:
            break
    return items


def _item(
    item_id: str,
    severity: str,
    title: str,
    message: str,
    target_tab: str,
    action_label: str,
    **extra: Any,
) -> Dict[str, Any]:
    row = {
        "id": item_id,
        "type": "attention",
        "severity": severity,
        "title": title,
        "time": datetime.now().strftime("%H:%M"),
        "message": message,
        "count": 1,
        "target_tab": target_tab,
        "action_label": action_label,
        "dismissible": True,
    }
    row.update(extra)
    return row
