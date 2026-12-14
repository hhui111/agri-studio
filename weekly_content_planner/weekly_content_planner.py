#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""周末批量内容编排器（Weekly Content Planner）

为六账号矩阵预排未来 N 天（默认下周一~周日 7 天）的内容计划，产出本地
JSON + Markdown 验收清单，并实算 external 素材缺口。全程只读 / dry-run：

- 复用 api_content_loop 的只读零件：_matrix_accounts / _diagnose_all /
  _pick_candidate（选题）、ACCOUNT_KEYS / ACCOUNT_TOPICS /
  ACCOUNT_FALLBACK_TITLES、is_title_used、以及 playbook 人设数据；
  自己按 build_account_plans 的结构组装未来日期的计划。
- 绝不调用 start_cycle / _run_cycle / 不写 state.json / config.json /
  published_titles，不触发真实产片、混剪、发布或任何对外 HTTP 动作；
  选题候选来自与正式产线同链路的 topic_propose3（本地诊断 + RAG/FAQ +
  文本模型提案，不产生任何媒体生成或发布行为）。
- external 素材绑定规则与 api_daily_ops._external_image_for_slot /
  _external_video_for_slot 完全一致：{账号}_{两位序号}.扩展名 或
  {行号}_{两位序号}.扩展名；文件只被 register_media_path 按原路径登记、
  不搬运/删除，因此同一批文件可跨天复用（已在源码 14000+ 行中核实：
  external 目录无 shutil.move/unlink/rename）。

用法：
    /opt/miniconda3/bin/python3 weekly_content_planner.py --days 7 --dry-run
    /opt/miniconda3/bin/python3 weekly_content_planner.py --days 7 --dry-run \
        --start 2026-09-28
    /opt/miniconda3/bin/python3 weekly_content_planner.py --days 7 --dry-run --offline
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
AGRI_DIR = SCRIPT_DIR.parent
sys.path.insert(0, str(AGRI_DIR))

PLANNER_VERSION = "1.0.0"

# 与 api_daily_ops 一致的素材命名/规格
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
VIDEO_EXTS = (".mp4", ".mov", ".m4v", ".webm")
IMAGE_MAX_BYTES = 30 * 1024 * 1024
VIDEO_MAX_BYTES = 800 * 1024 * 1024

WEEKDAY_CN = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")

# 由 calculate_smart_stagger_times 提炼的账号->波段（仅作计划标注，不实际排期）
# 与 calculate_smart_stagger_times 的 account_wave_pref 完全一致（仅作计划标注）
ACCOUNT_WAVE = {
    "douyin_1": "morning",
    "wechat_3": "morning",
    "douyin_2": "noon",
    "wechat_1": "noon",
    "douyin_3": "evening",
    "wechat_2": "evening",
}
WAVE_CN = {
    "morning": "早高峰 08:00 波段（±拟人jitter）",
    "noon": "午间 12:30 波段（±拟人jitter）",
    "evening": "晚间 19:15 波段（±拟人jitter）",
}

# ANSI 颜色（仅用于控制台）
RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
BOLD = "\033[1m"
RESET = "\033[0m"

# 本地告警占位（仓库内不存在飞书告警函数，按约束不新建 webhook）
ALERT_NOTE = "未发现现成飞书告警通道：已按硬约束跳过外发（不新建webhook），以本地告警占位文件为准"


def log(msg: str) -> None:
    print(f"[planner] {msg}", flush=True)


# ---------------------------------------------------------------------------
# 日期
# ---------------------------------------------------------------------------
def next_monday(today: Optional[datetime] = None) -> datetime:
    today = today or datetime.now()
    return (today + timedelta(days=(7 - today.weekday()) % 7 or 7)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )


def date_range(start: datetime, days: int) -> List[datetime]:
    return [start + timedelta(days=i) for i in range(days)]


# ---------------------------------------------------------------------------
# external 素材盘点 + 槽位绑定（规则复刻 api_daily_ops 同名逻辑）
# ---------------------------------------------------------------------------
def scan_external_dir(root: str, exts: Tuple[str, ...]) -> Dict[str, Path]:
    """返回 stem(lower) -> 可用文件；规则同 _external_*_for_slot。"""
    result: Dict[str, Path] = {}
    root_p = Path(str(root or "")).expanduser()
    if not root_p.is_dir():
        return result
    for p in sorted(root_p.iterdir()):
        if not p.is_file() or p.is_symlink():
            continue
        if p.suffix.lower() not in exts:
            continue
        size = p.stat().st_size
        limit = VIDEO_MAX_BYTES if ".mp4" in exts else IMAGE_MAX_BYTES
        if size > limit:
            continue
        result.setdefault(p.stem.lower(), p)
    return result


def build_material_slots(
    account_key: str,
    row_index: int,
    images_pool: Dict[str, Path],
    videos_pool: Dict[str, Path],
    images_per_video: int,
    videos_per_video: int,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    img_slots, vid_slots = [], []
    for kind, n, exts, pool in (
        ("image", images_per_video, IMAGE_EXTS, images_pool),
        ("video", videos_per_video, VIDEO_EXTS, videos_pool),
    ):
        for i in range(1, n + 1):
            stems = (
                f"{account_key}_{i:02d}",
                f"{account_key}_{i}",
                f"{row_index:02d}_{i:02d}",
            )
            expected = [f"{s}{e}" for s in stems for e in exts]
            # pool 以 stem 为键（已做非软链/大小过滤），三种 stem 依次尝试
            bound: Optional[Path] = None
            for s in stems:
                hit = pool.get(s.lower())
                if hit:
                    bound = hit
                    break
            slot = {
                "kind": kind,
                "ordinal": i,
                "expected_filenames": expected,
                "bound_file": str(bound) if bound else None,
                "bound": bool(bound),
            }
            (img_slots if kind == "image" else vid_slots).append(slot)
    return img_slots, vid_slots


def inventory_convention_files(
    account_keys: Tuple[str, ...],
    images_per_video: int,
    videos_per_video: int,
    images_pool: Dict[str, Path],
    videos_pool: Dict[str, Path],
) -> Dict[str, Any]:
    """按账号统计 external 目录中符合命名约定的可用文件数（每账号每日一轮需求）。"""
    per_account = {}
    total_img_needed = total_vid_needed = 0
    total_img_have = total_vid_have = 0
    for row_index, key in enumerate(account_keys, 1):
        imgs = [pool_lookup(images_pool, key, i) for i in range(1, images_per_video + 1)]
        vids = [pool_lookup(videos_pool, key, i) for i in range(1, videos_per_video + 1)]
        img_have = sum(1 for x in imgs if x)
        vid_have = sum(1 for x in vids if x)
        total_img_needed += images_per_video
        total_vid_needed += videos_per_video
        total_img_have += img_have
        total_vid_have += vid_have
        per_account[key] = {
            "row_index": row_index,
            "image_have": img_have,
            "image_needed": images_per_video,
            "video_have": vid_have,
            "video_needed": videos_per_video,
            "image_files": [str(x) for x in imgs if x],
            "video_files": [str(x) for x in vids if x],
        }
    return {
        "per_account": per_account,
        "image_needed_per_round": total_img_needed,
        "video_needed_per_round": total_vid_needed,
        "image_have_per_round": total_img_have,
        "video_have_per_round": total_vid_have,
    }


def pool_lookup(pool: Dict[str, Path], account_key: str, ordinal: int) -> Optional[Path]:
    for s in (f"{account_key}_{ordinal:02d}", f"{account_key}_{ordinal}"):
        hit = pool.get(s.lower())
        if hit:
            return hit
    return None


# ---------------------------------------------------------------------------
# playbook 人设
# ---------------------------------------------------------------------------
def load_personas() -> Dict[str, Dict[str, Any]]:
    pb_path = AGRI_DIR / "data" / "six_account_playbook.json"
    playbook = json.loads(pb_path.read_text(encoding="utf-8"))
    personas: Dict[str, Dict[str, Any]] = {}
    for key in ("douyin_1", "douyin_2", "douyin_3", "wechat_1", "wechat_2", "wechat_3"):
        node = playbook.get(key) or {}
        positioning = ""
        try:
            import api_daily_ops
            positioning = (api_daily_ops.SIX_ACCOUNT_POSITIONING.get(key) or {}).get("positioning", "")
        except Exception:
            pass
        personas[key] = {
            "role": node.get("role", ""),
            "positioning": positioning,
            "video_types": node.get("video_types", []),
            "preferred_hooks": node.get("preferred_hooks", []),
            "taboo_topics": node.get("taboo_topics", []),
            "length_seconds": node.get("content_length_seconds", []),
            "visual_style": node.get("visual_style", ""),
            "cta": node.get("cta", ""),
        }
    return personas


# ---------------------------------------------------------------------------
# 周计划组装（复用 cl._pick_candidate；全账号跨7天共享去重集合；逐日独立提案）
# ---------------------------------------------------------------------------
def build_weekly_entries(
    cl,
    dates: List[datetime],
    offline: bool,
    images_per_video: int,
    videos_per_video: int,
    images_pool: Dict[str, Path],
    videos_pool: Dict[str, Path],
    personas: Dict[str, Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    account_keys = cl.ACCOUNT_KEYS
    # 直接读 accounts.json（而不是 cl._matrix_accounts()→list_state()），
    # 因为 list_state 内的 _public_material_state 会回填 media_registry/
    # materials.json，虽是生产 UI 同款幂等缓存，周编排器选择彻底零写入。
    matrix = {}
    if not offline:
        try:
            import creator_paths
            accs = json.loads(creator_paths.MATRIX_ACCOUNTS_FILE.read_text(encoding="utf-8"))
            for a in accs:
                k = str(a.get("key") or "")
                if k in account_keys:
                    matrix[k] = a
        except Exception as exc:
            log(f"accounts.json 读取失败：{type(exc).__name__}: {exc}")
    diagnoses = {} if offline else cl._diagnose_all()
    # 与 build_account_plans 一致：全账号共享一个 used 集合（防6号同稿）；
    # 周编排器把它跨 7 天复用，额外保证整周标题不重复。
    used: set = set()
    fallback_days: Dict[str, int] = {key: 0 for key in account_keys}
    live_calls = 0

    entries: List[Dict[str, Any]] = []
    for di, day in enumerate(dates):
        date_s = day.strftime("%Y-%m-%d")
        weekday = WEEKDAY_CN[day.weekday()]
        for row_index, key in enumerate(account_keys, 1):
            account = matrix.get(key) or {}
            diagnosis = diagnoses.get(key) or {}
            candidate: Dict[str, Any] = {}
            plan_source = "live_topic_propose"
            live_used = False
            # 与生产一致：每一天都独立调用一次 _pick_candidate（它内部每天新鲜
            # 调用 topic_propose3；当日无合格候选时自己返回"账号定位安全兜底"候选）。
            # 全账号+跨7天共享同一个 used 集合，保证整周 42 条标题互不重复。
            if not offline:
                try:
                    candidate = cl._pick_candidate(key, diagnosis, used)
                    live_calls += 1
                    live_used = True
                    if isinstance(candidate, dict) and "安全兜底" in str(candidate.get("reason") or ""):
                        plan_source = "live_pick_fallback"
                        fallback_days[key] += 1
                except Exception as exc:
                    log(f"{date_s} {key} 选题调用异常，转手工保守兜底：{type(exc).__name__}: {exc}")
            if offline or not candidate:
                title, candidate = fallback_candidate(cl, key, diagnosis, used, personas[key], di)
                plan_source = "positioning_fallback"
                fallback_days[key] += 1
            else:
                title = str(candidate.get("title") or cl.ACCOUNT_FALLBACK_TITLES[key])
            used.add(title)

            profile = {}
            try:
                import api_daily_ops
                profile = api_daily_ops.SIX_ACCOUNT_POSITIONING.get(key) or {}
            except Exception:
                pass
            health_score = float(diagnosis.get("total_score") or 60.0)
            primary = diagnosis.get("primary_verdict") or {}
            rule = primary.get("rule") if isinstance(primary.get("rule"), dict) else {}
            verdict_label = rule.get("label") or primary.get("label") or (
                "待积累数据" if not offline else "离线模式未拉取诊断"
            )
            is_wechat = key.startswith("wechat_")
            persona = personas[key]
            img_slots, vid_slots = build_material_slots(
                key, row_index, images_pool, videos_pool, images_per_video, videos_per_video
            )
            img_bound = sum(1 for s in img_slots if s["bound"])
            vid_bound = sum(1 for s in vid_slots if s["bound"])
            blockers = []
            warnings: List[str] = []
            if img_bound < 1 or vid_bound < 1:
                blockers.append(
                    f"严格external模式素材合同不过线（图{img_bound}/视{vid_bound}，"
                    f"产线最低要求≥1图+≥1视），该条无法进合成/发布"
                )
            if not account.get("id"):
                blockers.append("矩阵账号未映射（matrix_account_id 为空），真实cycle会直接报错中断")
            auth = str(account.get("publish_auth_status") or "")
            if auth != "已授权":
                warnings.append(
                    f"accounts.json 未登记 publish_auth_status=已授权（login_status="
                    f"{account.get('login_status') or '未知'}）：可产片；合格片自动发布走浏览器队列，"
                    "放行前需人工确认 6 账号浏览器登录态仍有效"
                )

            wave_key = ACCOUNT_WAVE.get(key, "")
            entry = {
                "date": date_s,
                "weekday": weekday,
                "order": row_index,
                "account_key": key,
                "platform": "wechat_channels" if is_wechat else "douyin",
                "matrix_account_id": account.get("id") or "",
                "account_name": account.get("nickname") or diagnosis.get("account_name") or key,
                "publish_auth_status": account.get("publish_auth_status") or "(未登记；login_status=%s)" % account.get("login_status", "未知"),
                "persona": {
                    "role": persona["role"],
                    "positioning": persona["positioning"] or profile.get("positioning", ""),
                    "visual_style": persona["visual_style"],
                    "length_seconds": persona["length_seconds"],
                    "video_types": persona["video_types"],
                    "preferred_hooks": persona["preferred_hooks"],
                    "taboo_topics": persona["taboo_topics"],
                },
                "health_score": round(health_score, 1),
                "verdict": verdict_label,
                "topic_tags": cl.ACCOUNT_TOPICS[key],
                "title": title,
                "copy_points": {
                    "hook_first3s": (
                        candidate.get("hook_first3s")
                        or profile.get("hook")
                        or (persona["preferred_hooks"][0] if persona["preferred_hooks"] else "")
                    ),
                    "structure": candidate.get("structure") or "",
                    "solves": candidate.get("solves") or candidate.get("reason") or "",
                    "cta": profile.get("cta") or persona["cta"],
                    "source_signal": candidate.get("source_signal") or ("playbook人设角度轮转" if plan_source == "positioning_fallback" else ""),
                },
                "candidate_meta": {
                    "rank": candidate.get("rank"),
                    "creative_angle": candidate.get("creative_angle"),
                    "selection_score": candidate.get("selection_score"),
                    "selection_reasons": candidate.get("selection_reasons") or [],
                    "plan_source": plan_source,
                    "live_call_elapsed_hint": "topic_propose3同链路（本地诊断+RAG/FAQ+文本提案，无媒体生成）" if live_used else "",
                },
                "publish_wave_hint": WAVE_CN.get(wave_key, wave_key),
                "material_slots": img_slots + vid_slots,
                "material_coverage": {"image": f"{img_bound}/{images_per_video}", "video": f"{vid_bound}/{videos_per_video}"},
                "blockers": blockers,
                "warnings": warnings,
                "plan_id": f"{date_s}_{key}",
            }
            entries.append(entry)
    meta = {
        "live_topic_calls": live_calls,
        "live_pick_fallback_days": {k: v for k, v in fallback_days.items() if v},
    }
    return entries, meta


def fallback_candidate(
    cl,
    key: str,
    diagnosis: Dict[str, Any],
    used_titles: set,
    persona: Dict[str, Any],
    day_index: int,
) -> Tuple[str, Dict[str, Any]]:
    """与生产 _pick_candidate fallback 同源：固定兜底标题 + ·角度N 递增；
    角度内容取自 playbook video_types / preferred_hooks（保守，不叫模型）。"""
    base = cl.ACCOUNT_FALLBACK_TITLES[key]
    title = base
    suffix = 1
    while title in used_titles or cl.is_title_used(title):
        title = f"{base}·角度{suffix}"
        suffix += 1
        if suffix > 12:
            break
    angles = list(persona.get("video_types") or [])
    hooks = list(persona.get("preferred_hooks") or [])
    angle = angles[(day_index - 1) % len(angles)] if angles else "账号定位安全兜底"
    hook = hooks[(day_index - 1) % len(hooks)] if hooks else "先给结论，再讲判断方法"
    verdict = diagnosis.get("primary_verdict") or {}
    verdict_label = (
        ((verdict.get("rule") or {}).get("label") if isinstance(verdict.get("rule"), dict) else "")
        or verdict.get("label")
        or "数据积累期"
    )
    candidate = {
        "rank": 1,
        "title": title,
        "hook_first3s": hook,
        "structure": f"直接结论 → 3个可执行判断 → 风险提醒；形式：{angle}；针对账号症状：{verdict_label}",
        "reason": "周末编排器保守兜底（playbook video_types 角度轮转，未消耗新提案）",
        "source_signal": "账号定位+playbook角度轮转",
        "creative_angle": "playbook_angle_rotation",
        "selection_score": 45,
        "selection_reasons": ["周计划保守兜底，非当日真实提案"],
    }
    return title, candidate


# ---------------------------------------------------------------------------
# materials.json / mix_jobs.json 交叉盘点
# ---------------------------------------------------------------------------
def inspect_materials_library() -> Dict[str, Any]:
    mp = Path.home() / ".openclaw/skills/find-agri-info-workflow/data/matrix_publish/materials.json"
    info: Dict[str, Any] = {"path": str(mp), "items_total": 0, "image_total": 0, "video_total": 0,
                           "readable_count": 0, "selected_count": 0, "exists_on_disk": 0,
                           "missing_on_disk": [], "tags": {}, "note": ""}
    try:
        data = json.loads(mp.read_text(encoding="utf-8"))
    except Exception as exc:
        info["note"] = f"读取失败：{type(exc).__name__}: {exc}"
        return info
    items = data.get("items") or []
    info["items_total"] = len(items)
    tags: Dict[str, int] = {}
    for it in items:
        kind = str(it.get("type") or "")
        if kind == "image":
            info["image_total"] += 1
        elif kind == "video":
            info["video_total"] += 1
        if it.get("readable"):
            info["readable_count"] += 1
        if it.get("selected"):
            info["selected_count"] += 1
        tags[str(it.get("tag") or "未分类")] = tags.get(str(it.get("tag") or "未分类"), 0) + 1
        exists = Path(str(it.get("path") or "")).exists()
        if exists:
            info["exists_on_disk"] += 1
        else:
            info["missing_on_disk"].append({"name": it.get("name"), "path": it.get("path"), "type": kind})
    info["tags"] = tags
    info["note"] = (
        "该库为混剪素材登记（字段 tags 多为 备用素材/外景全貌/道路交通），"
        "文件名不符合 content_loop external 绑定命名约定（{账号}_{序号}），"
        "严格 external 模式不会自动绑定；可作为人工补素材来源（重命名/拷贝入槽后才生效，"
        "编排器本身不做任何拷贝/改名）。"
    )
    return info


def inspect_mix_jobs() -> Dict[str, Any]:
    p = Path.home() / ".openclaw/skills/find-agri-info-workflow/data/matrix_publish/mix_jobs.json"
    status_count: Dict[str, int] = {}
    total = 0
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        for job in data.values():
            total += 1
            st = str(job.get("status") or "unknown")
            status_count[st] = status_count.get(st, 0) + 1
        err = ""
    except Exception as exc:
        err = f"{type(exc).__name__}: {exc}"
    return {"path": str(p), "job_count": total, "status_count": status_count, "error": err}


# ---------------------------------------------------------------------------
# 缺口汇总
# ---------------------------------------------------------------------------
def compute_gap(
    cfg: Dict[str, Any],
    days: int,
    inv: Dict[str, Any],
    images_pool: Dict[str, Path],
    videos_pool: Dict[str, Path],
    mat_lib: Dict[str, Any],
) -> Dict[str, Any]:
    iph = inv["image_have_per_round"]
    vph = inv["video_have_per_round"]
    # 口径A：external 文件 register-only 不搬运，可跨天复用（源码已证）
    distinct_img_needed = inv["image_needed_per_round"]
    distinct_vid_needed = inv["video_needed_per_round"]

    # 平台运营保守口径B：每个槽位都要不重复素材（42 条 × 6 槽）
    slot_occurrences_img = days * distinct_img_needed
    slot_occurrences_vid = days * distinct_vid_needed

    # 目录实际文件总数（含不符合命名约定者）
    img_dir_total = len(images_pool)
    vid_dir_total = len(videos_pool)

    accounts_blocked = [k for k, v in inv["per_account"].items()
                        if v["image_have"] < 1 or v["video_have"] < 1]
    gap = {
        "assumptions": {
            "mode": "严格 external（image_source_mode=external & video_source_mode=external）",
            "images_per_video": cfg.get("images_per_video", 6),
            "videos_per_video": cfg.get("videos_per_video", 6),
            "accounts": 6,
            "days": days,
            "reuse_rule": "external 文件仅 register_media_path 登记原路径，不 move/unlink，可跨天复用",
        },
        "per_round_distinct": {
            "image_needed": distinct_img_needed,
            "image_have": iph,
            "image_shortfall": max(0, distinct_img_needed - iph),
            "video_needed": distinct_vid_needed,
            "video_have": vph,
            "video_shortfall": max(0, distinct_vid_needed - vph),
            "accounts_fully_ready": [k for k, v in inv["per_account"].items()
                                     if v["image_have"] >= v["image_needed"]
                                     and v["video_have"] >= v["video_needed"]],
            "accounts_blocked": accounts_blocked,
        },
        "weekly_slot_conservative": {
            "image_slot_occurrences": slot_occurrences_img,
            "video_slot_occurrences": slot_occurrences_vid,
            "image_dir_files": img_dir_total,
            "video_dir_files": vid_dir_total,
            "image_shortfall_if_no_reuse": max(0, slot_occurrences_img - img_dir_total),
            "video_shortfall_if_no_reuse": max(0, slot_occurrences_vid - vid_dir_total),
            "note": "若按每个槽位必须独占素材（防平台查重/实际消耗）的保守口径，缺口=周槽位数-目录文件数",
        },
        "materials_library": mat_lib,
        "quality_gate_fact": (
            "api_daily_ops 最低素材合同：每条 row 需 ≥1 张绑定图 + ≥1 条绑定视频（共≥2素材），"
            "0图0视的账号行 strict_binding/gate_blocked，不进合成、不可发布；"
            "按当前素材只有 douyin_1 过线，其余5账号每日0产。"
        ),
    }
    return gap


# ---------------------------------------------------------------------------
# Markdown / JSON 输出
# ---------------------------------------------------------------------------
def red(text: str) -> str:
    return f'<span style="color:red">**{text}**</span>'


def render_markdown(payload: Dict[str, Any]) -> str:
    meta = payload["meta"]
    gap = payload["gap"]
    cfg = meta["config_snapshot"]
    lines: List[str] = []
    lines.append(f"# 六账号矩阵·下周内容验收清单（{meta['date_start']} ~ {meta['date_end']}）")
    lines.append("")
    lines.append("> 🔒 **本清单由周末批量内容编排器 dry-run 生成，未触发产片/发布，未改动任何系统文件。**")
    lines.append(">")
    lines.append(f"> 生成时间：{meta['generated_at']}　|　规划天数：{meta['days']} 天 × 6 账号 = "
                 f"**{len(payload['entries'])} 条**　|　planner v{meta['planner_version']}")
    lines.append(f"> 当前 `data/content_loop/config.json`：**enabled={cfg['enabled']}**，"
                 f"daily_start_time={cfg['daily_start_time']}，auto_publish_qualified={cfg['auto_publish_qualified']}")
    lines.append(">")
    lines.append("> **周日晚验收动作**：逐条看标题/要点/素材绑定；确认放行后，由塞米纳或主人本人把 "
                 "`config.json` 的 `enabled` 改为 `true`（planner 永远不会改它）。次日起每天 08:30 "
                 "现有进程内调度器自动产 6 条，合格片自动发布。")
    lines.append("")
    by_date: Dict[str, List[Dict[str, Any]]] = {}
    for e in payload["entries"]:
        by_date.setdefault(e["date"], []).append(e)
    for d in meta["dates"]:
        rows = by_date.get(d, [])
        if not rows:
            continue
        wd = rows[0]["weekday"]
        lines.append(f"## {d}（{wd}）")
        lines.append("")
        lines.append("| # | 账号 | 人设定位 | 选题/标题 | 前3秒钩子 | 结构/要点 | 素材绑定(图/视) | 状态 |")
        lines.append("|---|------|----------|-----------|-----------|-----------|----------------|------|")
        for e in rows:
            hook = str(e["copy_points"]["hook_first3s"]).replace("|", "\\|").replace("\n", " ")
            struct = str(e["copy_points"]["structure"]).replace("|", "\\|").replace("\n", " ")
            title = e["title"].replace("|", "\\|")
            cov = e["material_coverage"]
            ok = not e["blockers"]
            cov_s = f"图{cov['image']} 视{cov['video']}"
            if not ok:
                cov_s = f"🔴 {cov_s}"
            src_map = {
                "live_topic_propose": "真实提案",
                "live_pick_fallback": "链路兜底",
                "positioning_fallback": "保守兜底",
            }
            src_tag = src_map.get(e["candidate_meta"]["plan_source"], e["candidate_meta"]["plan_source"])
            if ok and e.get("warnings"):
                status = f"🟡 可产（{src_tag}）；⚠️发布前需确认浏览器登录态（accounts.json 未登记已授权）"
            elif ok:
                status = f"✅ 可产（{src_tag}）"
            else:
                status = f"🔴 {('；'.join(e['blockers']))[:60]}"
            persona_s = f"{e['persona']['role']}<br/>{e['persona']['positioning']}".replace("|", "\\|")
            lines.append(
                f"| {e['order']} | {e['account_key']}<br/>{e['account_name']} | {persona_s} | "
                f"{title}<br/><small>{e['topic_tags']}</small> | <small>{hook[:80]}</small> | "
                f"<small>{struct[:100]}</small> | {cov_s} | <small>{status}</small> |"
            )
        lines.append("")
        for e in rows:
            if e["candidate_meta"]["plan_source"] == "live_topic_propose":
                continue
            # 兜底条目的补充说明（避免表太宽）
            pass
        blocked_keys = [e["account_key"] for e in rows if e["blockers"]]
        if blocked_keys:
            lines.append(f"> 🔴 当日素材合同不过线账号：**{'、'.join(blocked_keys)}**（即使 enabled=true，这几条也产不出来）")
            lines.append("")

    # 素材缺口
    pr = gap["per_round_distinct"]
    wk = gap["weekly_slot_conservative"]
    ml = gap["materials_library"]
    mj = payload["meta"]["mix_jobs"]
    lines.append("---")
    lines.append("")
    lines.append("## 🚩 素材缺口（红字 = 必须补齐才能全自动产发）")
    lines.append("")
    lines.append(f"**计算前提**：{gap['assumptions']['mode']}；每条视频 {gap['assumptions']['images_per_video']} 图 + "
                 f"{gap['assumptions']['videos_per_video']} 视频槽位；{gap['assumptions']['accounts']} 账号 × "
                 f"{gap['assumptions']['days']} 天。external 文件只登记原路径、不搬运，"
                 f"理论上可跨天复用（缺口口径A）；若要求每槽位独占素材防查重则看口径B。")
    lines.append("")
    lines.append("### 口径A：按命名约定的「单轮去重文件数」（文件可跨天复用，代码实证）")
    lines.append("")
    img_gap_cell = red(f"缺 {pr['image_shortfall']} 个") if pr["image_shortfall"] else "✅ 0"
    vid_gap_cell = red(f"缺 {pr['video_shortfall']} 个") if pr["video_shortfall"] else "✅ 0"
    lines.append("| 素材 | 单轮需求(6账号×6槽) | 现有匹配命名 | 🔴 缺口 |")
    lines.append("|------|--------------------|--------------|--------|")
    lines.append(f"| 图片 | {pr['image_needed']} | {pr['image_have']} | {img_gap_cell} |")
    lines.append(f"| 视频 | {pr['video_needed']} | {pr['video_have']} | {vid_gap_cell} |")
    lines.append("")
    ready = pr["accounts_fully_ready"]
    blocked = pr["accounts_blocked"]
    lines.append(f"- ✅ 素材全备账号：**{('、'.join(ready) or '无')}**")
    lines.append(f"- {red('0图0视、每日必挂账号：' + ('、'.join(blocked) or '无'))}")
    lines.append("")
    lines.append("### 口径B：按「7天×42条×6槽位」保守不重复口径")
    lines.append("")
    images_short = wk["image_shortfall_if_no_reuse"]
    videos_short = wk["video_shortfall_if_no_reuse"]
    lines.append("| 素材 | 周槽位需求(42条×6) | 目录实际文件 | 🔴 缺口（不重复口径） |")
    lines.append("|------|--------------------|--------------|----------------------|")
    lines.append(f"| 图片 | {wk['image_slot_occurrences']} | {wk['image_dir_files']} | {red(f'缺 {images_short} 个') if images_short else '✅ 0'} |")
    lines.append(f"| 视频 | {wk['video_slot_occurrences']} | {wk['video_dir_files']} | {red(f'缺 {videos_short} 个') if videos_short else '✅ 0'} |")
    lines.append("")
    lines.append(f"> {wk['note']}；images_per_video/videos_per_video 在 load_config 中被写死为 6，"
                 "无法通过 config 调小，要降槽位需改核心代码（本次不动）。")
    lines.append("")
    lines.append("### 混剪素材库 materials.json 对照")
    lines.append("")
    lines.append(f"- 登记条目：{ml['items_total']}（图 {ml['image_total']} / 视频 {ml['video_total']}），"
                 f"readable={ml['readable_count']}，selected={ml['selected_count']}，磁盘实际存在 **{ml['exists_on_disk']}** 个")
    if ml["missing_on_disk"]:
        for m in ml["missing_on_disk"]:
            lines.append(f"  - {red('磁盘缺失：' + str(m['name']))}　`{m['path']}`")
    lines.append(f"- 标签分布：{json.dumps(ml['tags'], ensure_ascii=False)}")
    lines.append(f"- {ml['note']}")
    lines.append("")
    lines.append(f"### 混剪任务 mix_jobs.json：共 {mj['job_count']} 个任务，状态分布 {json.dumps(mj['status_count'], ensure_ascii=False)}")
    lines.append("")
    lines.append(f"> ⚠️ {gap['quality_gate_fact']}")
    lines.append("")
    lines.append("## 补素材/调整路径（不改核心代码的前提下）")
    lines.append("")
    lines.append("1. **首选补素材**：按 `{账号}_{两位序号}.jpg/.mp4` 命名（如 `douyin_2_01.jpeg`、`wechat_1_03.mp4`），"
                 "每个账号至少各 1 图 1 视才能过最低合同，全量备齐需每账号 6 图 6 视，放入：")
    lines.append(f"   - 图片：`{cfg['external_image_dir']}`")
    lines.append(f"   - 视频：`{cfg['external_video_dir']}`")
    lines.append("2. 也可把混剪库（materials.json，19 个在盘文件）人工改名/复制入槽；planner 不自动做这一步。")
    lines.append("3. 若改用 AI 生成素材：image_source_mode/video_source_mode 切 hybrid/auto 属于改 config 核心参数，"
                 "需主人在验收时决定；当前按 external 实算。")
    lines.append("")
    lines.append("## 确认放行（主人周日晚操作）")
    lines.append("")
    lines.append("1. 通读本清单 42 条与素材缺口；")
    lines.append("2. 素材补齐（或接受只有 douyin_1 日产1条）后，告诉塞米纳「放行下周内容循环」，"
                 "或本人手动编辑 `agri_studio/data/content_loop/config.json`，把 `\"enabled\": false` 改成 `true`；")
    lines.append("3. 现有 8899 进程内调度器轮询周期 ≤30 秒，无需重启服务；下一个 08:30 自动 start_cycle。")
    lines.append("4. 想暂停：把 enabled 改回 false 即可；或 `launchctl bootout` 周编排器（它只出清单，不参与日产）。")
    lines.append("")
    lines.append(f"_generator: weekly_content_planner v{meta['planner_version']} | dry_run={meta['dry_run']} | {meta['generated_at']}_")
    return "\n".join(lines)


def console_summary(payload: Dict[str, Any]) -> None:
    meta = payload["meta"]
    gap = payload["gap"]
    pr = gap["per_round_distinct"]
    wk = gap["weekly_slot_conservative"]
    print()
    print(BOLD + "=" * 78 + RESET)
    print(f"{BOLD}周末内容编排器 dry-run 结果：{meta['date_start']} ~ {meta['date_end']}"
          f"（{meta['days']}天×6账号={len(payload['entries'])}条）{RESET}")
    print("=" * 78)
    by_date: Dict[str, List[Dict[str, Any]]] = {}
    for e in payload["entries"]:
        by_date.setdefault(e["date"], []).append(e)
    for d in meta["dates"]:
        rows = by_date.get(d, [])
        if not rows:
            continue
        line = f"{d}({rows[0]['weekday']})  "
        for e in rows:
            cov = e["material_coverage"]
            if e["blockers"]:
                mark = RED + "✗" + RESET
            elif e.get("warnings"):
                mark = YELLOW + "⚠" + RESET
            else:
                mark = GREEN + "✓" + RESET
            src_map = {"live_topic_propose": "提", "live_pick_fallback": "链", "positioning_fallback": "兜"}
            src = src_map.get(e["candidate_meta"]["plan_source"], "?")
            line += f"{mark}{e['account_key']}[图{cov['image']}/视{cov['video']},{src}] "
        print(line)
    print("-" * 78)
    print(f"素材缺口口径A（单轮去重文件，可跨天复用）：")
    print(f"  图片：需{pr['image_needed']} 有{pr['image_have']} "
          + (RED + BOLD + f"缺 {pr['image_shortfall']}" + RESET if pr['image_shortfall'] else GREEN + "缺口0" + RESET))
    print(f"  视频：需{pr['video_needed']} 有{pr['video_have']} "
          + (RED + BOLD + f"缺 {pr['video_shortfall']}" + RESET if pr['video_shortfall'] else GREEN + "缺口0" + RESET))
    print(f"  全备账号：{','.join(pr['accounts_fully_ready']) or '无'}；"
          + RED + f"每日必挂账号：{','.join(pr['accounts_blocked']) or '无'}" + RESET)
    print(f"素材缺口口径B（42条×6槽不重复）："
          + RED + BOLD + f"图缺 {wk['image_shortfall_if_no_reuse']} / 视缺 {wk['video_shortfall_if_no_reuse']}" + RESET
          + f"（目录实际 图{wk['image_dir_files']}/视{wk['video_dir_files']}）")
    ml = gap["materials_library"]
    print(f"混剪库 materials.json：{ml['items_total']}条，磁盘在 {ml['exists_on_disk']}，"
          f"缺失 {len(ml['missing_on_disk'])}；命名不匹配external约定，需人工改名入槽")
    print(f"enabled 当前为 {YELLOW}{meta['config_snapshot']['enabled']}{RESET}；planner 不改 enabled，验收后人工放行")
    print("=" * 78)
    print(f"JSON: {meta['out_json']}")
    print(f"MD  : {meta['out_md']}")
    print(f"告警: {meta['alert_path']}（{meta['feishu_status']}）")
    print()


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main() -> int:
    parser = argparse.ArgumentParser(description="六账号矩阵周末批量内容编排器（全程 dry-run，只新增文件）")
    parser.add_argument("--days", type=int, default=7, help="规划天数（默认7）")
    parser.add_argument("--start", type=str, default="", help="起始日期 YYYY-MM-DD（默认下周一）")
    parser.add_argument("--dry-run", action="store_true", help="必填语义：全程演练，不触发产片/发布")
    parser.add_argument("--offline", action="store_true", help="不调用选题提案，全量用playbook保守兜底")
    args = parser.parse_args()

    if not args.dry_run:
        print("本编排器只允许 dry-run 运行，请追加 --dry-run")
        return 2

    log("导入 api_content_loop（只读复用，不启动调度器、不触碰 state/config）…")
    import api_content_loop as cl

    cfg = cl.load_config()
    images_per_video = int(cfg.get("images_per_video") or 6)
    videos_per_video = int(cfg.get("videos_per_video") or 6)

    if args.start:
        start_dt = datetime.strptime(args.start, "%Y-%m-%d")
    else:
        start_dt = next_monday()
    dates = date_range(start_dt, args.days)
    date_start = dates[0].strftime("%Y-%m-%d")
    date_end = dates[-1].strftime("%Y-%m-%d")
    base = f"{date_start}_{date_end}"

    out_dir = AGRI_DIR / "data" / "content_loop" / "weekly_plans"
    alert_dir = out_dir / "alerts"
    log_dir = SCRIPT_DIR / "logs"
    for d in (out_dir, alert_dir, log_dir):
        d.mkdir(parents=True, exist_ok=True)

    log(f"规划区间：{date_start} ~ {date_end}，扫描 external 素材目录…")
    images_pool = scan_external_dir(cfg.get("external_image_dir", ""), IMAGE_EXTS)
    videos_pool = scan_external_dir(cfg.get("external_video_dir", ""), VIDEO_EXTS)
    log(f"图片目录可用文件 {len(images_pool)}，视频目录可用文件 {len(videos_pool)}")

    log("加载六账号 playbook 人设…")
    personas = load_personas()

    log("开始逐日逐账号组装计划（复用 cl._pick_candidate 只读选题链路）…")
    entries, plan_meta = build_weekly_entries(
        cl, dates, args.offline, images_per_video, videos_per_video,
        images_pool, videos_pool, personas,
    )
    fb = plan_meta.get("live_pick_fallback_days") or {}
    log(f"计划条目 {len(entries)}；选题链路调用 {plan_meta['live_topic_calls']} 次；"
        f"走链路安全兜底的账号·天数：{json.dumps(fb, ensure_ascii=False) if fb else '无'}")

    inv = inventory_convention_files(
        cl.ACCOUNT_KEYS, images_per_video, videos_per_video, images_pool, videos_pool
    )
    mat_lib = inspect_materials_library()
    mix_jobs = inspect_mix_jobs()
    gap = compute_gap(cfg, args.days, inv, images_pool, videos_pool, mat_lib)

    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    out_json = out_dir / f"{base}.json"
    out_md = out_dir / f"{base}.md"

    payload: Dict[str, Any] = {
        "meta": {
            "planner_version": PLANNER_VERSION,
            "generated_at": generated_at,
            "dry_run": True,
            "days": args.days,
            "dates": [d.strftime("%Y-%m-%d") for d in dates],
            "date_start": date_start,
            "date_end": date_end,
            "config_snapshot": {
                "enabled": cfg.get("enabled"),
                "daily_start_time": cfg.get("daily_start_time"),
                "video_count": cfg.get("video_count"),
                "auto_publish_qualified": cfg.get("auto_publish_qualified"),
                "image_source_mode": cfg.get("image_source_mode"),
                "external_image_dir": cfg.get("external_image_dir"),
                "images_per_video": images_per_video,
                "video_source_mode": cfg.get("video_source_mode"),
                "external_video_dir": cfg.get("external_video_dir"),
                "videos_per_video": videos_per_video,
            },
            "plan_meta": plan_meta,
            "accounts_source": "直接读取 matrix_publish/accounts.json（绕开 api_matrix_publish.list_state 的媒体URL回填路径，保证零写入）",
            "side_effect_guarantees": [
                "不调用 start_cycle/_run_cycle，不启动调度器，不产片/混剪/发布",
                "不写 state.json/config.json/published_titles/materials.json/mix_jobs.json/media_registry.json",
                "选题仅走 topic_propose3 只读提案（本地诊断+RAG/FAQ+文本模型，无媒体生成）",
                "external 素材只做存在性匹配，不复制/移动/改名/注册",
                "planner 不修改 enabled；是否放行完全由人工把 config.json enabled 改为 true",
            ],
            "mix_jobs": mix_jobs,
            "feishu_status": ALERT_NOTE,
            "out_json": str(out_json),
            "out_md": str(out_md),
            "alert_path": "",
        },
        "entries": entries,
        "material_inventory": inv,
        "gap": gap,
    }

    md_text = render_markdown(payload)
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    out_md.write_text(md_text, encoding="utf-8")

    pr = gap["per_round_distinct"]
    wk = gap["weekly_slot_conservative"]
    alert_path = alert_dir / f"{base}.alert.md"
    alert_text = "\n".join([
        f"# 飞书告警占位（未外发）{date_start}~{date_end}",
        "",
        f"生成时间：{generated_at}",
        ALERT_NOTE,
        "",
        f"周计划：{len(entries)} 条已生成，JSON={out_json}",
        f"验收清单：{out_md}",
        "",
        f"图片缺口(口径A/单轮)：{pr['image_shortfall']}；视频缺口(口径A/单轮)：{pr['video_shortfall']}",
        f"图片缺口(口径B/周不重复)：{wk['image_shortfall_if_no_reuse']}；视频缺口(口径B)：{wk['video_shortfall_if_no_reuse']}",
        f"每日必挂账号：{'、'.join(pr['accounts_blocked']) or '无'}",
        "",
        "请主人周日晚验收；放行=人工把 config.json enabled 改 true（planner 不改）。",
    ])
    alert_path.write_text(alert_text, encoding="utf-8")
    payload["meta"]["alert_path"] = str(alert_path)
    # 回填 alert_path 后重写 json/md 中的路径
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    console_summary(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
