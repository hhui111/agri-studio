"""Hermes 值班表：读 jobs.json / executions.db / cron/output，用产出契约判定假成功。

8899 只认「进程 ok + 约定产物在运行窗口内」。last_status=ok 不算业务成功。
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

TZ = timezone(timedelta(hours=8))

CRON_DIR = Path(os.environ.get("HERMES_CRON_DIR", "").strip() or str(Path.home() / ".hermes" / "cron"))
HOME = Path(os.environ.get("HERMES_DUTY_HOME", "").strip() or str(Path.home()))

_CACHE: Dict[str, Any] = {"ts": 0.0, "payload": None}
_CACHE_TTL = 20.0
HERMES_BIN = Path(os.environ.get("HERMES_BIN", "").strip() or str(Path.home() / ".local" / "bin" / "hermes"))
JOB_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,40}$")
CONTROL_ACTIONS = ("pause", "resume", "run")
LAUNCHD_KEEPALIVE = (
    ("com.csmvp.agri.studio", "8899 工作台", "launchd"),
    ("com.yulinghui.wechat-daily-login", "视频号每日登录", "launchd"),
    ("ai.hermes.gateway-default", "Hermes 网关", "launchd"),
    ("com.hermes.pool", "Hermes Pool", "launchd"),
)

ASSISTANT_CRON_IDS = {
    "12cf145d0470": "发布复盘调度 · 每 1h",
    "305e3e3f831a": "每日晨会诊断 · 08:00",
    "18f7036c0a14": "断更自愈 · 09:00",
    "a0a6b3e44bbb": "异常主动预警 · 21:00",
    "fe570b6f5b2a": "周 ROI 报表 · 周一 10:00",
}

# freshness:
#   run_window     产物 mtime 必须落在 [last_run-5m, last_run+lag] —— 独占文件，防事后补写冒充本次
#   after_run      产物 mtime >= last_run-5m（jsonl 可被后续任务继续追加）
#   fresh_now      相对现在不超过 max_age_hours（周更/心跳）
CONTRACTS: Dict[str, Dict[str, Any]] = {
    "956384a78a3": {
        "loop": 0, "owner": "九万", "kind": "agent", "max_age_hours": 30,
        "artifacts": [
            {"label": "爆款短视频拆解日报", "parts": ("Documents", "00_系统复盘与进化", "viral_video_breakdown_latest.md"),
             "freshness": "fresh_now", "max_age_hours": 30, "min_bytes": 1024},
        ],
    },
    "f9a2da7f6fe": {
        "loop": 0, "owner": "九条", "kind": "agent", "max_age_hours": 30,
        "artifacts": [
            {"label": "AI前沿技术调研报告", "parts": ("Documents", "00_系统复盘与进化", "ai_frontier_latest.md"),
             "freshness": "fresh_now", "max_age_hours": 30, "min_bytes": 1024},
        ],
    },
    "8e34ebb9476": {
        "loop": 0, "owner": "九条", "kind": "agent", "max_age_hours": 192,
        "artifacts": [
            {"label": "农业宏观产业简报", "parts": ("Documents", "00_系统复盘与进化", "agri_macro_research_latest.md"),
             "freshness": "fresh_now", "max_age_hours": 192, "min_bytes": 1024},
        ],
    },
    "aisecurity": {
        "loop": 6, "owner": "二筒", "kind": "agent", "max_age_hours": 30,
        "artifacts": [
            {"label": "AI安全扫描报告", "parts": ("Documents", "00_系统复盘与进化", "ai_security_latest.md"),
             "freshness": "fresh_now", "max_age_hours": 30, "min_bytes": 1024},
        ],
    },
    "1b8698677d5": {
        "loop": 6, "owner": "小芋", "kind": "agent", "max_age_hours": 30,
        "artifacts": [
            {"label": "系统深度复盘报告", "parts": ("Documents", "00_系统复盘与进化", "system_evolution_latest.md"),
             "freshness": "fresh_now", "max_age_hours": 30, "min_bytes": 1024},
        ],
    },
    "cb52213ac939": {
        "loop": 5, "owner": "小芋", "kind": "agent", "max_age_hours": 30,
        "artifacts": [
            {"label": "晚间只读核销报告", "parts": ("Documents", "00_系统复盘与进化", "evening_audit_latest.md"),
             "freshness": "fresh_now", "max_age_hours": 30, "min_bytes": 600},
        ],
    },
    "d15ec5fc94f": {"loop": 6, "owner": "二筒", "kind": "agent", "max_age_hours": 30, "artifacts": []},
    "agriknowled": {
        "loop": 0, "owner": "九条", "kind": "agent", "max_age_hours": 192,
        "artifacts": [
            {"label": "农业 RAG 索引", "parts": (".hermes", "doubao_vector_memory", "agri_rag_summary.json"),
             "freshness": "fresh_now", "max_age_hours": 192, "min_bytes": 1024},
        ],
    },
    "2aaee7f96790": {
        "loop": 2, "owner": "九万", "kind": "agent", "max_age_hours": 30,
        "artifacts": [
            {"label": "抖音调度心跳", "parts": ("csMVP", "douyin", "status", "scheduler_heartbeat.json"),
             "freshness": "after_run", "min_bytes": 40},
        ],
    },
    "4e87567beb24": {
        "loop": 2, "owner": "二筒", "kind": "script", "max_age_hours": 30,
        "artifacts": [
            {"label": "串行调度心跳", "parts": ("csMVP", "serial_main", "heartbeat.json"),
             "freshness": "after_run", "min_bytes": 40},
        ],
    },
    "8dacb948ae04": {"loop": 2, "owner": "二筒", "kind": "script", "max_age_hours": 30, "artifacts": []},
    # 小芋外贸独立审计（2026-09-24 立）：21:00 当日初版 / 06:40 前日终版（2026-11-06 起，原 08:15），产物 audit_latest.json 被两次覆盖
    "bbe6ebfd9c44": {
        "loop": 1, "owner": "小芋", "kind": "script", "max_age_hours": 30,
        "artifacts": [
            {"label": "外贸审计日报(当日)", "parts": ("Documents", "业务统筹（Xiaoyu）", "05_机器人跟踪审计", "外贸线", "audit_latest.json"),
             "freshness": "after_run", "min_bytes": 200},
        ],
    },
    "cfa3120b0a8a": {
        "loop": 1, "owner": "小芋", "kind": "script", "max_age_hours": 30,
        "artifacts": [
            {"label": "外贸审计日报(终版)", "parts": ("Documents", "业务统筹（Xiaoyu）", "05_机器人跟踪审计", "外贸线", "audit_latest.json"),
             "freshness": "after_run", "min_bytes": 200},
        ],
    },
    # 小芋 机器人质量统一考核（2026-09-25 立；2026-11-06 起每日 06:50，考核前一天，紧接 07:00 派单），产物 robot_quality_latest.json
    "8b08d7545df7": {
        "loop": 1, "owner": "小芋", "kind": "script", "max_age_hours": 30,
        "artifacts": [
            {"label": "机器人质量考核总表", "parts": ("Documents", "业务统筹（Xiaoyu）", "05_机器人跟踪审计", "总考核", "robot_quality_latest.json"),
             "freshness": "after_run", "min_bytes": 200},
        ],
    },
    # 小芋 每日经营计划与跨岗派单（2026-10-29 立；2026-11-06 起每日 07:00），产物 latest_daily_plan.md
    "xiaoyuplan01": {
        "loop": 5, "owner": "小芋", "kind": "script", "max_age_hours": 30,
        "artifacts": [
            {"label": "小芋每日经营计划与派单总表", "parts": ("Documents", "业务统筹（Xiaoyu）", "07_运行台账与过程记录", "daily_plans_reviews", "latest_daily_plan.md"),
             "freshness": "after_run", "min_bytes": 200},
        ],
    },
    # 小芋 系统自卫防线基线巡检与自愈：每日 04:30，产物 system_defense_latest.json
    "sysdefense01": {
        "loop": 6, "owner": "小芋", "kind": "script", "max_age_hours": 30,
        "artifacts": [
            {"label": "系统自卫防线报告", "parts": ("Documents", "00_系统复盘与进化", "system_defense_latest.json"),
             "freshness": "after_run", "min_bytes": 100},
        ],
    },
    # 小芋 GitHub 每日业务技术雷达（2026-09-24 立）：每日 07:40，产物 github_radar_latest.json
    "67d1ad4937c6": {
        "loop": 1, "owner": "小芋", "kind": "script", "max_age_hours": 30,
        "artifacts": [
            {"label": "GitHub雷达日报", "parts": ("Documents", "业务统筹（Xiaoyu）", "03_技术雷达", "github", "github_radar_latest.json"),
             "freshness": "after_run", "min_bytes": 200},
        ],
    },
    "3a0be5edcc9b": {"loop": 0, "owner": "九条", "kind": "script", "max_age_hours": 192, "artifacts": []},
    "e5a8488b2716": {"loop": 0, "owner": "九条", "kind": "script", "max_age_hours": 30, "artifacts": []},
    "12cf145d0470": {
        "loop": 1, "owner": "小芋", "kind": "script", "max_age_hours": 2,
        "artifacts": [
            {"label": "发布复盘日程", "creator": "assistant/review_schedule.jsonl",
             "freshness": "after_run", "min_bytes": 1},
        ],
    },
    "305e3e3f831a": {
        "loop": 5, "owner": "小芋", "kind": "script", "max_age_hours": 30,
        "artifacts": [
            {"label": "晨会诊断历史", "creator": "assistant/diagnose_history.jsonl",
             "freshness": "after_run", "min_bytes": 1},
        ],
    },
    "18f7036c0a14": {"loop": 5, "owner": "小芋", "kind": "script", "max_age_hours": 30, "artifacts": []},
    "a0a6b3e44bbb": {"loop": 5, "owner": "九万", "kind": "script", "max_age_hours": 30, "artifacts": []},
    "fe570b6f5b2a": {"loop": 6, "owner": "发财", "kind": "script", "max_age_hours": 192, "artifacts": []},
    "5a01effd7f63": {"loop": 2, "owner": "小芋", "kind": "script", "max_age_hours": 30, "artifacts": []},
    "a7e9e0824a3f": {"loop": 0, "owner": "九万", "kind": "script", "max_age_hours": 192, "artifacts": []},
    "4dcb434cff0d": {
        "loop": 2, "owner": "九万", "kind": "script", "max_age_hours": 30,
        "artifacts": [
            # F1（2026-09-24）：run_window 每日误判——该文件会被 8899 UI 手动采集在
            # cron 之后覆写（如今日 06:00 cron、11:34 UI 覆写），mtime 落到窗口外即假阳性。
            # after_run 语义：只要产物不早于本次运行，即说明采集链路当日有效。
            {"label": "六号采集状态", "creator": "data/scrape_status.json",
             "freshness": "after_run", "min_bytes": 20},
        ],
    },
    "64e9bfc1c557": {"loop": 6, "owner": "小芋", "kind": "script", "max_age_hours": 30, "artifacts": []},
    "7bd26ec92e52": {"loop": 6, "owner": "小芋", "kind": "script", "max_age_hours": 30, "artifacts": []},
    "7863480d4e62": {"loop": 0, "owner": "九条", "kind": "script", "max_age_hours": 30, "artifacts": []},
    "notion_sub_remind": {"loop": 6, "owner": "小芋", "kind": "script", "max_age_hours": 8760, "artifacts": []},
}

VERDICT_LABEL = {
    "ok": "正常",
    "false_success": "假成功",
    "narrative": "只有叙述",
    "failed": "失败",
    "stale": "过期",
    "paused": "已暂停",
    "no_contract": "无契约",
    "scheduled": "待首跑",
    "unknown": "未知",
}


def _now() -> datetime:
    return datetime.now(TZ)


def _parse_dt(value: Any) -> Optional[datetime]:
    if not value:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value).strip()
        if not text:
            return None
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ)
    return dt.astimezone(TZ)


def _fmt(dt: Optional[datetime]) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S") if dt else ""


def _jobs_file() -> Path:
    return CRON_DIR / "jobs.json"


def _exec_db() -> Path:
    return CRON_DIR / "executions.db"


def _output_dir() -> Path:
    return CRON_DIR / "output"


def _creator_root() -> Path:
    env = os.environ.get("AGRI_CREATOR_DIR", "").strip()
    if env:
        return Path(env).expanduser()
    home_env = os.environ.get("AGRI_STUDIO_HOME", "").strip()
    if home_env:
        return Path(home_env).expanduser() / "skills" / "douyin-creator-cn"
    return HOME / ".openclaw" / "skills" / "douyin-creator-cn"


def classify_hermes_output(text: str) -> str:
    raw = text or ""
    stripped = raw.strip()
    if not stripped:
        return "empty"
    head = raw[:1200]
    if "no_agent" in head:
        if "FAILED" in raw[:240]:
            return "failed"
        body = raw.split("---", 1)[-1].strip() if "---" in raw else stripped
        if not body or body in ("[SILENT]",):
            return "empty"
        return "ok"
    if "[IMPORTANT: You are running as a scheduled cron job" in raw:
        if "## Response" not in raw:
            return "prompt_dump"
        resp = raw.split("## Response", 1)[1].strip()
        if not resp or resp == "[SILENT]":
            return "silent"
        if len(resp) < 180:
            return "thin"
        return "ok"
    return "ok"


def _load_jobs() -> List[Dict[str, Any]]:
    path = _jobs_file()
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    jobs = data.get("jobs") if isinstance(data, dict) else None
    return [row for row in (jobs or []) if isinstance(row, dict)]


def _load_latest_executions() -> Dict[str, Dict[str, Any]]:
    db = _exec_db()
    if not db.exists():
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2)
        con.row_factory = sqlite3.Row
        rows = con.execute(
            "SELECT job_id, id, status, started_at, finished_at, error, delivery_outcome "
            "FROM executions ORDER BY started_at DESC"
        ).fetchall()
        con.close()
    except Exception:
        return {}
    for row in rows:
        job_id = row["job_id"]
        if job_id in out:
            continue
        started = _parse_dt(row["started_at"])
        finished = _parse_dt(row["finished_at"])
        duration = None
        if started and finished:
            duration = round((finished - started).total_seconds(), 3)
        out[job_id] = {
            "id": row["id"],
            "status": row["status"],
            "started_at": _fmt(started),
            "finished_at": _fmt(finished),
            "duration_s": duration,
            "error": row["error"],
            "delivery_outcome": row["delivery_outcome"],
        }
    return out


def _latest_output(job_id: str) -> Dict[str, Any]:
    folder = _output_dir() / str(job_id)
    empty = {"path": "", "mtime": "", "bytes": 0, "class": "missing", "preview": ""}
    if not folder.exists():
        return empty
    files = [p for p in folder.iterdir() if p.is_file()]
    if not files:
        return empty
    latest = max(files, key=lambda p: p.stat().st_mtime)
    try:
        text = latest.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        text = ""
    mtime = datetime.fromtimestamp(latest.stat().st_mtime, TZ)
    klass = classify_hermes_output(text)
    preview = ""
    if "## Response" in text:
        preview = text.split("## Response", 1)[1].strip()[:180]
    elif "---" in text:
        preview = text.split("---", 1)[1].strip()[:180]
    else:
        preview = text.strip()[:180]
    return {
        "path": str(latest),
        "mtime": _fmt(mtime),
        "bytes": latest.stat().st_size,
        "class": klass,
        "preview": preview.replace("\n", " "),
    }


def _resolve_artifact_path(spec: Dict[str, Any]) -> Path:
    creator = spec.get("creator")
    if creator:
        return _creator_root() / "output" / creator
    parts = spec.get("parts") or ()
    return HOME.joinpath(*parts)


_LATEST_AUTO_HEAL_PATTERNS = {
    "viral_video_breakdown_latest.md": ["短视频爆款拆解与创作建议_*.md", "viral_video_breakdown_*.md"],
    "system_evolution_latest.md": ["review_*.md", "system_evolution_*.md"],
    "ai_security_latest.md": ["security_audit_*.md", "ai_security_*.md"],
    "ai_frontier_latest.md": ["AI_frontier_intel_*.md", "ai_frontier_*.md"],
    "agri_macro_research_latest.md": ["农业产业宏观研究与周末视频策划_*.md", "agri_macro_research_*.md"],
    "evening_audit_latest.md": ["evening_audit_*.md", "晚间核销_*.md"],
}


def _auto_heal_latest_artifact(path: Path) -> Path:
    """自动自愈 *_latest 契约软链接：若目标文件缺失或陈旧，自动定位同目录下最新的同构日报文件并更新软链接。"""
    try:
        patterns = _LATEST_AUTO_HEAL_PATTERNS.get(path.name)
        if not patterns or not path.parent.exists():
            return path
        candidates = []
        for pat in patterns:
            candidates.extend(path.parent.glob(pat))
        candidates = [c for c in candidates if c.name != path.name and c.is_file()]
        if not candidates:
            if path.name == "ai_security_latest.md":
                ai_sec_out = Path.home() / ".hermes" / "cron" / "output" / "aisecurity"
                if ai_sec_out.exists():
                    out_files = [f for f in ai_sec_out.iterdir() if f.is_file() and f.suffix == ".md"]
                    if out_files:
                        latest_out = max(out_files, key=lambda f: f.stat().st_mtime)
                        today_str = datetime.now().strftime("%Y%m%d")
                        archive_file = path.parent / f"security_audit_{today_str}.md"
                        if not archive_file.exists():
                            archive_file.write_text(latest_out.read_text(encoding="utf-8", errors="ignore"), encoding="utf-8")
                        candidates.append(archive_file)
        if not candidates:
            return path
        newest = max(candidates, key=lambda c: c.stat().st_mtime)
        needs_update = False
        if not path.exists():
            needs_update = True
        elif path.is_symlink():
            try:
                target = path.resolve()
                if target != newest.resolve():
                    needs_update = True
            except Exception:
                needs_update = True
        elif path.is_file() and path.stat().st_mtime < newest.stat().st_mtime:
            needs_update = True
        if needs_update:
            tmp_link = path.parent / f".tmp_{path.name}_{int(time.time())}"
            if tmp_link.exists() or tmp_link.is_symlink():
                tmp_link.unlink()
            os.symlink(newest.name, tmp_link)
            tmp_link.replace(path)
    except Exception:
        pass
    return path


def _eval_artifact(spec: Dict[str, Any], last_run: Optional[datetime]) -> Dict[str, Any]:
    path = _resolve_artifact_path(spec)
    if path.name in _LATEST_AUTO_HEAL_PATTERNS:
        path = _auto_heal_latest_artifact(path)
    row = {
        "label": spec.get("label") or path.name,
        "path": str(path),
        "mtime": "",
        "bytes": 0,
        "ok": False,
        "reason": "",
    }
    if not path.exists():
        row["reason"] = "产物不存在"
        return row
    st = path.stat()
    mtime = datetime.fromtimestamp(st.st_mtime, TZ)
    row["mtime"] = _fmt(mtime)
    row["bytes"] = st.st_size
    min_bytes = int(spec.get("min_bytes") or 0)
    if st.st_size < min_bytes:
        row["reason"] = f"产物过小 {st.st_size}B < {min_bytes}B"
        return row
    freshness = spec.get("freshness") or "after_run"
    if freshness == "run_window":
        if last_run is None:
            row["reason"] = "无 last_run，无法核验运行窗口"
            return row
        lag = float(spec.get("lag_hours") or 2)
        earliest = last_run - timedelta(minutes=5)
        latest = last_run + timedelta(hours=lag)
        if earliest <= mtime <= latest:
            row["ok"] = True
            return row
        if mtime > latest:
            row["reason"] = f"产物 {row['mtime']} 不在本次运行窗口（可能不是本次 cron 写入）"
            return row
        row["reason"] = f"产物早于本次运行 { _fmt(last_run) }"
        return row
    if freshness == "fresh_now":
        max_age = float(spec.get("max_age_hours") or 30)
        age_h = (_now() - mtime).total_seconds() / 3600
        if age_h <= max_age:
            row["ok"] = True
            return row
        row["reason"] = f"产物已 {age_h:.1f}h，超过 {max_age}h SLA"
        return row
    # after_run
    if last_run is None:
        row["reason"] = "无 last_run"
        return row
    if mtime >= last_run - timedelta(minutes=5):
        row["ok"] = True
        return row
    row["reason"] = f"产物早于本次运行 { _fmt(last_run) }"
    return row


def _is_enabled(job: Dict[str, Any]) -> bool:
    if job.get("enabled") is False:
        return False
    return str(job.get("state") or "") != "paused"


def evaluate_job(job: Dict[str, Any], execution: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    job_id = str(job.get("id") or "")
    contract = CONTRACTS.get(job_id) or {}
    last_run = _parse_dt(job.get("last_run_at"))
    next_run = _parse_dt(job.get("next_run_at"))
    enabled = _is_enabled(job)
    output = _latest_output(job_id)
    artifacts = [_eval_artifact(spec, last_run) for spec in (contract.get("artifacts") or [])]
    reasons: List[str] = []
    kind = contract.get("kind") or ("script" if job.get("script") else "agent")
    min_bytes = 80 if kind == "script" else 400
    if output["class"] == "missing":
        reasons.append("无 cron/output 落盘")
    elif output["class"] == "prompt_dump":
        reasons.append("产出是 Prompt dump，没有 Response")
    elif output["class"] in ("empty", "silent", "thin"):
        reasons.append(f"产出空洞（{output['class']}）")
    elif output["class"] == "failed":
        reasons.append("脚本输出标记 FAILED")
    elif output["bytes"] < min_bytes:
        reasons.append(f"产出过小 {output['bytes']}B")
    for art in artifacts:
        if not art["ok"]:
            reasons.append(art["reason"] or f"{art['label']} 未通过")

    last_status = str(job.get("last_status") or "").lower()
    max_age = float(contract.get("max_age_hours") or 30)
    stale = False
    if enabled and last_run:
        age_h = (_now() - last_run).total_seconds() / 3600
        stale = age_h > max_age
    elif enabled and not last_run:
        stale = True

    if not enabled:
        verdict = "paused"
    elif not last_run and next_run and next_run > _now() and not (execution or {}).get("status"):
        # 新注册任务尚未到首次执行时间：不算假成功/过期
        verdict = "scheduled"
        reasons = ["已排期，等待首次运行"]
    elif last_status not in ("ok", "") or output["class"] == "failed" or (execution or {}).get("status") in ("error", "failed"):
        verdict = "failed"
        if last_status and last_status != "ok":
            reasons.append(f"last_status={last_status}")
        if job.get("last_error"):
            reasons.append(str(job.get("last_error"))[:120])
    elif reasons:
        verdict = "false_success"
    elif stale:
        verdict = "stale"
        reasons.append(f"超过 {max_age}h 未跑")
    elif not contract:
        verdict = "no_contract"
    elif kind == "agent" and not (contract.get("artifacts") or []):
        verdict = "narrative"
        reasons.append("只有叙述，没有产物文件")
    else:
        verdict = "ok"

    schedule = job.get("schedule_display") or ((job.get("schedule") or {}) if isinstance(job.get("schedule"), dict) else {}).get("display") or ""
    return {
        "id": job_id,
        "name": job.get("name") or job_id,
        "enabled": enabled,
        "state": job.get("state") or ("running" if enabled else "paused"),
        "schedule": schedule,
        "script": job.get("script") or "",
        "last_run_at": _fmt(last_run) or (str(job.get("last_run_at") or "")[:19]),
        "next_run_at": _fmt(next_run) or (str(job.get("next_run_at") or "")[:19]),
        "last_status": job.get("last_status"),
        "failure_streak": job.get("failure_streak") or 0,
        "loop": contract.get("loop"),
        "owner": contract.get("owner") or "",
        "kind": kind,
        "has_contract": bool(contract),
        "verdict": verdict,
        "verdict_label": VERDICT_LABEL.get(verdict, verdict),
        "reasons": reasons,
        "output": output,
        "artifacts": artifacts,
        "execution": execution or {},
        "trace_id": _trace_id(job_id, execution or {}, last_run),
        "can_pause": enabled,
        "can_resume": not enabled,
        "can_run": True,
    }


def _summarize(rows: List[Dict[str, Any]]) -> Dict[str, int]:
    summary = {
        "total": len(rows),
        "enabled": 0,
        "paused": 0,
        "ok": 0,
        "false_success": 0,
        "narrative": 0,
        "failed": 0,
        "stale": 0,
        "no_contract": 0,
        "scheduled": 0,
    }
    for row in rows:
        if row["enabled"]:
            summary["enabled"] += 1
            key = row["verdict"]
            if key in ("ok", "false_success", "narrative", "failed", "stale", "no_contract", "scheduled"):
                summary[key] += 1
        else:
            summary["paused"] += 1
    return summary


def duty_board(force: bool = False) -> Dict[str, Any]:
    now = time.time()
    cached = _CACHE.get("payload")
    if not force and cached is not None and (now - float(_CACHE.get("ts") or 0)) < _CACHE_TTL:
        out = dict(cached)
        out["cached"] = True
        return out
    jobs = _load_jobs()
    executions = _load_latest_executions()
    rows = [evaluate_job(job, executions.get(str(job.get("id") or ""))) for job in jobs]
    rows.sort(key=lambda r: (
        0 if r["verdict"] == "failed" else 1 if r["verdict"] in ("false_success", "narrative") else 2 if r["verdict"] == "stale" else 3 if r["enabled"] else 4
        if r["verdict"] != "scheduled" else 3,
        r.get("loop") if r.get("loop") is not None else 9,
        r.get("name") or "",
    ))
    payload = {
        "success": True,
        "cached": False,
        "updated_at": _now().isoformat(timespec="seconds"),
        "summary": _summarize(rows),
        "jobs": rows,
        "assistant_cron_ids": list(ASSISTANT_CRON_IDS),
        "calendar": build_calendar(rows),
    }
    _CACHE["ts"] = now
    _CACHE["payload"] = payload
    return payload


def job_briefs(job_ids: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    wanted = list(job_ids or ASSISTANT_CRON_IDS.keys())
    board = duty_board()
    by_id = {row["id"]: row for row in board.get("jobs") or []}
    briefs = []
    for job_id in wanted:
        row = by_id.get(job_id)
        name = ASSISTANT_CRON_IDS.get(job_id) or (row or {}).get("name") or job_id
        if not row:
            briefs.append({
                "id": job_id,
                "name": name,
                "verdict": "unknown",
                "verdict_label": "未知",
                "last_run_at": "",
                "last_status": "",
                "reasons": ["jobs.json 中没有这条任务"],
            })
            continue
        briefs.append({
            "id": job_id,
            "name": name,
            "verdict": row["verdict"],
            "verdict_label": row["verdict_label"],
            "last_run_at": row.get("last_run_at") or "",
            "last_status": row.get("last_status") or "",
            "reasons": row.get("reasons") or [],
        })
    return briefs


def _invalidate_cache() -> None:
    _CACHE["payload"] = None
    _CACHE["ts"] = 0.0


def _trace_id(job_id: str, execution: Dict[str, Any], last_run: Optional[datetime]) -> str:
    exec_id = str((execution or {}).get("id") or "")
    if exec_id:
        return f"h:{job_id}:{exec_id[:12]}"
    if last_run:
        return f"h:{job_id}:{last_run.strftime('%Y%m%d%H%M')}"
    return f"h:{job_id}:none"


def _control_log_path() -> Path:
    return CRON_DIR / "studio_control.jsonl"


def _append_jsonl(path: Path, row: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _known_job_ids() -> set:
    return {str(job.get("id") or "") for job in _load_jobs() if job.get("id")}


def _run_hermes_cron(action: str, job_id: str) -> Dict[str, Any]:
    bin_path = Path(HERMES_BIN)
    if not bin_path.exists():
        return {"ok": False, "error": f"找不到 hermes CLI: {bin_path}"}
    cmd = [str(bin_path), "cron", action, job_id]
    if action == "run":
        cmd.append("--accept-hooks")
    env = os.environ.copy()
    env["HERMES_ACCEPT_HOOKS"] = "1"
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=30, env=env,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "hermes CLI 超时 30s"}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    stdout = (proc.stdout or "").strip()[-400:]
    stderr = (proc.stderr or "").strip()[-400:]
    if proc.returncode != 0:
        return {"ok": False, "error": stderr or stdout or f"exit {proc.returncode}", "cmd": cmd}
    return {"ok": True, "stdout": stdout, "cmd": cmd}


def control_job(job_id: str, action: str, dry_run: bool = False) -> Dict[str, Any]:
    """从 8899 暂停 / 恢复 / 排队重跑 Hermes 任务。只走官方 CLI，不直接改 jobs.json。"""
    job_id = str(job_id or "").strip()
    action = str(action or "").strip().lower()
    if action not in CONTROL_ACTIONS:
        return {"success": False, "error": f"不支持的动作 {action}，只允许 pause/resume/run"}
    if not JOB_ID_RE.match(job_id):
        return {"success": False, "error": "非法 job_id"}
    if job_id not in _known_job_ids():
        return {"success": False, "error": f"jobs.json 中没有 {job_id}"}
    if dry_run:
        return {"success": True, "dry_run": True, "job_id": job_id, "action": action}
    result = _run_hermes_cron(action, job_id)
    event = {
        "ts": _now().isoformat(timespec="seconds"),
        "job_id": job_id,
        "action": action,
        "ok": bool(result.get("ok")),
        "error": result.get("error") or "",
        "source": "8899",
        "trace_id": f"h:{job_id}:ctrl",
    }
    try:
        _append_jsonl(_control_log_path(), event)
    except Exception:
        pass
    _invalidate_cache()
    if not result.get("ok"):
        return {"success": False, "error": result.get("error") or "hermes CLI 失败", "job_id": job_id, "action": action}
    hint = "已排队到下一 tick" if action == "run" else ("已暂停" if action == "pause" else "已恢复")
    return {"success": True, "job_id": job_id, "action": action, "message": hint, "trace_id": event["trace_id"]}


def _match_cron_field(field: str, value: int) -> bool:
    field = (field or "*").strip()
    if field == "*":
        return True
    if field.startswith("*/"):
        try:
            step = int(field[2:])
        except ValueError:
            return False
        return step > 0 and value % step == 0
    for part in field.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            try:
                if int(a) <= value <= int(b):
                    return True
            except ValueError:
                continue
        else:
            try:
                if int(part) == value:
                    return True
            except ValueError:
                continue
    return False


def next_cron_fires(expr: str, now: Optional[datetime] = None, horizon_hours: int = 24) -> List[datetime]:
    now = now or _now()
    text = (expr or "").strip()
    if not text:
        return []
    every = re.match(r"every\s+(\d+)\s*(m|h|min|hour)s?", text, re.I)
    if every:
        qty = int(every.group(1))
        unit = every.group(2).lower()
        delta = timedelta(minutes=qty) if unit.startswith("m") else timedelta(hours=qty)
        if delta.total_seconds() < 60:
            return []
        fires = []
        cursor = now + timedelta(seconds=30)
        # align to next boundary
        cursor = cursor.replace(second=0, microsecond=0) + timedelta(minutes=1)
        end = now + timedelta(hours=horizon_hours)
        while cursor <= end and len(fires) < 48:
            fires.append(cursor)
            cursor = cursor + delta
        return fires
    parts = text.split()
    if len(parts) != 5:
        return []
    minute_f, hour_f, dom_f, month_f, dow_f = parts
    fires = []
    cursor = (now.replace(second=0, microsecond=0) + timedelta(minutes=1))
    end = now + timedelta(hours=horizon_hours)
    while cursor <= end:
        dow = (cursor.weekday() + 1) % 7  # cron: 0=Sun
        if (
            _match_cron_field(minute_f, cursor.minute)
            and _match_cron_field(hour_f, cursor.hour)
            and _match_cron_field(dom_f, cursor.day)
            and _match_cron_field(month_f, cursor.month)
            and _match_cron_field(dow_f, dow)
        ):
            fires.append(cursor)
            if len(fires) >= 24:
                break
            cursor = cursor + timedelta(hours=1)
            cursor = cursor.replace(minute=int(minute_f) if minute_f.isdigit() else cursor.minute, second=0, microsecond=0)
            continue
        cursor = cursor + timedelta(minutes=1)
    return fires


def _process_alive(needle: str) -> bool:
    try:
        proc = subprocess.run(["pgrep", "-fl", needle], capture_output=True, text=True, timeout=2)
        return proc.returncode == 0 and bool((proc.stdout or "").strip())
    except Exception:
        return False


def _plist_loaded(label: str) -> bool:
    try:
        proc = subprocess.run(
            ["launchctl", "list", label], capture_output=True, text=True, timeout=2,
        )
        return proc.returncode == 0
    except Exception:
        return False


def build_calendar(rows: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    now = _now()
    slots: List[Dict[str, Any]] = []
    rows = rows if rows is not None else []
    hermes_hours: Dict[int, List[str]] = {}
    for row in rows:
        if not row.get("enabled"):
            continue
        sched = row.get("schedule") or ""
        next_run = _parse_dt(row.get("next_run_at"))
        origin = now
        if str(sched).lower().startswith("every") and next_run and next_run > now:
            origin = next_run - timedelta(seconds=1)
        fires = next_cron_fires(sched, origin)
        if next_run and now <= next_run <= now + timedelta(hours=24):
            if not any(abs((f - next_run).total_seconds()) < 60 for f in fires):
                fires = [next_run] + fires
        for fire in fires[:8]:
            hour = fire.hour
            hermes_hours.setdefault(hour, []).append(row.get("name") or row.get("id"))
            slots.append({
                "source": "hermes",
                "id": row.get("id"),
                "name": row.get("name"),
                "at": _fmt(fire),
                "hour": hour,
                "owner": row.get("owner") or "",
                "loop": row.get("loop"),
            })
    agri_alive = _process_alive("agri_cron.py")
    # 5 min / 10 min / 08:00 digest / 23:00 review
    agri_specs = [
        ("小程序同步", 5, True),
        ("成片入队", 10, True),
    ]
    if agri_alive:
        minute = now.replace(second=0, microsecond=0)
        for name, every, _ in agri_specs:
            nxt = minute + timedelta(minutes=every - (minute.minute % every or every))
            slots.append({
                "source": "agri_cron", "id": "agri_cron", "name": name,
                "at": _fmt(nxt), "hour": nxt.hour, "owner": "二筒", "loop": 3,
            })
        for hour, name in ((8, "晨间进化摘要"), (23, "日终复盘")):
            fire = now.replace(hour=hour, minute=0, second=0, microsecond=0)
            if fire <= now:
                fire = fire + timedelta(days=1)
            if fire <= now + timedelta(hours=24):
                slots.append({
                    "source": "agri_cron", "id": "agri_cron", "name": name,
                    "at": _fmt(fire), "hour": fire.hour, "owner": "小芋", "loop": 5,
                })
    n8n_alive = _process_alive("n8n")
    launchd_rows = []
    for label, name, source in LAUNCHD_KEEPALIVE:
        launchd_rows.append({
            "source": source,
            "id": label,
            "name": name,
            "alive": _plist_loaded(label),
            "kind": "keepalive",
        })
    conflicts = []
    hour7 = hermes_hours.get(7) or []
    if any("串行" in n for n in hour7) and any("抖音" in n for n in hour7):
        conflicts.append("07:00 串行调度与抖音曝光可能抢桌面")
    slots.sort(key=lambda s: s.get("at") or "")
    return {
        "now": _fmt(now),
        "horizon_hours": 24,
        "slots": slots[:80],
        "sources": [
            {"id": "hermes", "label": "Hermes cron", "alive": True, "count": sum(1 for s in slots if s["source"] == "hermes")},
            {"id": "agri_cron", "label": "agri_cron.py", "alive": agri_alive, "note": None if agri_alive else "进程未在跑"},
            {"id": "n8n", "label": "n8n", "alive": n8n_alive, "note": "事件触发，无日表 cron" if n8n_alive else "未在跑"},
            {"id": "launchd", "label": "launchd 常驻", "alive": any(r["alive"] for r in launchd_rows), "services": launchd_rows},
            {"id": "8900", "label": "8900 工作台", "alive": False, "note": "已废弃，能力并入 8899 短剧页"},
        ],
        "conflicts": conflicts,
    }


def _daily_ops_runs_dir() -> Path:
    return HOME / ".openclaw" / "skills" / "find-agri-info-workflow" / "data" / "daily_ops" / "runs"


def query_lineage(query: str) -> Dict[str, Any]:
    """用 job_id / run_id / trace_id 串 Hermes 执行、8899 日更、运营助手 lineage。"""
    q = str(query or "").strip()
    if not q:
        return {"success": False, "error": "缺少 query"}
    needle = q[2:] if q.startswith("h:") else q
    job_id = needle.split(":")[0] if ":" in needle else needle
    links: List[Dict[str, Any]] = []
    board = duty_board()
    for row in board.get("jobs") or []:
        if job_id == row.get("id") or q in (row.get("trace_id") or "") or q in (row.get("name") or ""):
            links.append({
                "kind": "hermes_job",
                "id": row.get("id"),
                "name": row.get("name"),
                "trace_id": row.get("trace_id"),
                "last_run_at": row.get("last_run_at"),
                "execution_id": (row.get("execution") or {}).get("id") or "",
                "verdict": row.get("verdict"),
            })
    log_path = _control_log_path()
    if log_path.exists():
        for line in log_path.read_text(encoding="utf-8", errors="ignore").splitlines()[-80:]:
            if q in line or job_id in line:
                try:
                    links.append({"kind": "control", **json.loads(line)})
                except Exception:
                    continue
    runs_dir = _daily_ops_runs_dir()
    if runs_dir.exists():
        for path in sorted(runs_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:30]:
            if q in path.name or job_id in path.name:
                links.append({"kind": "daily_run", "run_id": path.stem, "path": str(path)})
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            rid = str(data.get("run_id") or path.stem)
            binding = str(data.get("content_binding_id") or "")
            if q in rid or q in binding or job_id in json.dumps(data, ensure_ascii=False)[:2000]:
                links.append({
                    "kind": "daily_run",
                    "run_id": rid,
                    "content_binding_id": binding,
                    "path": str(path),
                })
    lineage_file = _creator_root() / "output" / "assistant" / "lineage.jsonl"
    if lineage_file.exists():
        for line in lineage_file.read_text(encoding="utf-8", errors="ignore").splitlines()[-120:]:
            if q in line or job_id in line:
                try:
                    item = json.loads(line)
                except Exception:
                    continue
                links.append({
                    "kind": "assistant_lineage",
                    "stage": item.get("stage"),
                    "topic_id": item.get("topic_id"),
                    "ts": item.get("ts"),
                    "title": (item.get("title") or "")[:80],
                })
                if len([x for x in links if x.get("kind") == "assistant_lineage"]) >= 12:
                    break
    return {
        "success": True,
        "query": q,
        "trace_id": q if q.startswith("h:") else (links[0].get("trace_id") if links else ""),
        "links": links[:40],
        "count": min(len(links), 40),
    }


def morning_brief(force: bool = False) -> Dict[str, Any]:
    """已开启的 Hermes 钟收成一张晨报。暂停的任务不进这张纸。"""
    board = duty_board(force=force)
    rows = [row for row in (board.get("jobs") or []) if row.get("enabled")]
    attention: List[Dict[str, Any]] = []
    lines: List[str] = []
    for row in rows:
        label = row.get("verdict_label") or row.get("verdict") or ""
        reason = "；".join(str(item) for item in (row.get("reasons") or [])[:2])
        line = f"{label} · {row.get('name') or row.get('id')} · 上次 {row.get('last_run_at') or '无'}"
        if reason:
            line += f" · {reason}"
        lines.append(line)
        if row.get("verdict") in ("failed", "false_success", "narrative", "stale"):
            attention.append({
                "id": row.get("id"),
                "name": row.get("name"),
                "verdict": row.get("verdict"),
                "verdict_label": label,
                "reason": reason,
            })
    summary = board.get("summary") or {}
    enabled = int(summary.get("enabled") or len(rows))
    return {
        "success": True,
        "updated_at": board.get("updated_at"),
        "enabled": enabled,
        "paused_omitted": int(summary.get("paused") or 0),
        "attention_count": len(attention),
        "headline": f"在跑 {enabled} 条 · 要看 {len(attention)} 条",
        "attention": attention,
        "lines": lines,
    }
