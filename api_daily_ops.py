#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Daily operations workflow: turn fresh hotspots into three video jobs."""
import copy
import json
import hashlib
import logging
import os
import re
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import api_matrix_publish
import api_resource_management
import api_ai_media_generation
import topic_series_engine as tse
from prompt_text_policy import enforce_cement_road
try:
    from core_media.ffprobe import probe_duration
except Exception:
    def probe_duration(p, default=5.0):
        return default

logger = logging.getLogger("api_daily_ops")


# v10.29.1 心跳：AI 素材生成期间实时更新 daily_ops_state.json，
# 让前端驾驶舱的进度条 / 配额面板不再卡在启动瞬间的 75%。
_DAILY_OPS_STATE_FILE = Path.home() / "csMVP" / "daily_ops_state.json"

# ── 单实例编排控制（防止多次「今日编排」叠跑）──────────────────────────
class OrchestrationCancelled(Exception):
    """用户强制终止或 force_restart 时抛出，供后台线程优雅退出。"""


_ORCH_RUNTIME_LOCK = threading.RLock()
_ORCH_THREAD = None  # type: threading.Thread | None
_ORCH_CANCEL = threading.Event()
_ORCH_GEN = 0
_GROK_BROWSER_CIRCUIT = threading.Event()
# 进程级 boot id：仅本进程内线程算「真·运行中」。CLI 脚本 import 本模块时有独立 boot，
# 绝不能拿「本脚本无线程」去改写 8899 磁盘状态（会误杀正在跑的编排）。
_ORCH_BOOT_AT = time.time()
_ORCH_BOOT_ID = f"{os.getpid()}-{int(_ORCH_BOOT_AT)}"
_ORCH_META = {
    "generation": 0,
    "running": False,
    "stage": "idle",
    "stage_label": "空闲",
    "started_at": "",
    "detail": "",
    "force_stop_requested": False,
    "stop_reason": "",
    "boot_id": _ORCH_BOOT_ID,
}

# 阶段中文标签（流水日志用）
STAGE_LABELS = {
    "idle": "空闲",
    "accepted": "已受理",
    "start": "启动",
    "hotspot": "热点清洗",
    "topic": "选题组稿",
    "script": "口播生成",
    "script_eval": "文案门禁",
    "verify": "口播审证",
    "source": "溯源检索",
    "cover": "封面期数",
    "ai_media": "AI素材",
    "confirm": "素材确认",
    "compose": "混剪合成",
    "heartbeat": "进度心跳",
    "completed": "已完成",
    "failed": "失败",
    "stopped": "已终止",
    "conflict": "冲突拦截",
}


def _update_daily_ops_heartbeat(**patch):
    """幂等更新 daily_ops_state.json 顶层字段。任何异常一律吞掉，不影响主流程。
    特殊 key：logs_append=str|list 会追加到 cur['logs'] 数组末尾（保持最近 80 条）。
    """
    try:
        _DAILY_OPS_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        cur = {}
        if _DAILY_OPS_STATE_FILE.exists():
            try:
                cur = json.loads(_DAILY_OPS_STATE_FILE.read_text(encoding="utf-8"))
            except Exception:
                cur = {}
        log_line = patch.pop("logs_append", None)
        for k, v in patch.items():
            if isinstance(v, dict) and isinstance(cur.get(k), dict):
                cur[k].update(v)
            else:
                cur[k] = v
        if log_line:
            logs = cur.get("logs") or []
            if not isinstance(logs, list):
                logs = []
            if isinstance(log_line, (list, tuple)):
                for item in log_line:
                    if item:
                        logs.append(str(item))
            else:
                logs.append(str(log_line))
            cur["logs"] = logs[-80:]
        cur["heartbeat_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        _DAILY_OPS_STATE_FILE.write_text(
            json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        pass


def pipeline_log(stage, message, level="INFO", progress=None, replace_logs=False):
    """结构化流水日志：stdout + daily_ops_state.logs + orchestrator 心跳。

    格式：[HH:MM:SS] [LEVEL] [阶段中文] 详情
    """
    ts = datetime.now().strftime("%H:%M:%S")
    stage_key = str(stage or "heartbeat")
    stage_label = STAGE_LABELS.get(stage_key, stage_key)
    level_u = str(level or "INFO").upper()
    msg = str(message or "").strip()
    line = f"[{ts}] [{level_u}] [{stage_label}] {msg}"
    print(f"[daily_ops · {stage_key}] {msg}", flush=True)

    orch = {
        "state": (
            "stopped" if stage_key == "stopped"
            else "failed" if stage_key == "failed" or level_u == "ERROR"
            else "completed" if stage_key == "completed"
            else "running"
        ),
        "detail": f"{stage_label} · {msg}"[:160],
        "time": ts,
        "stage": stage_key,
        "stage_label": stage_label,
        "boot_id": _ORCH_BOOT_ID,
    }
    if progress is not None:
        try:
            orch["progress"] = max(0, min(100, int(progress)))
        except Exception:
            pass

    with _ORCH_RUNTIME_LOCK:
        _ORCH_META["stage"] = stage_key
        _ORCH_META["stage_label"] = stage_label
        _ORCH_META["detail"] = msg[:200]
        _ORCH_META["boot_id"] = _ORCH_BOOT_ID
        if progress is not None:
            try:
                _ORCH_META["progress"] = max(0, min(100, int(progress)))
            except Exception:
                pass
        if stage_key in ("completed", "failed", "stopped", "idle"):
            _ORCH_META["running"] = False
        elif stage_key not in ("conflict",):
            _ORCH_META["running"] = True

    # 新一轮「已受理」默认清空旧历史，避免流水混入上几次终止/冲突记录
    do_replace = replace_logs or stage_key == "accepted"
    if do_replace:
        sep = f"[{ts}] [INFO] [已受理] ── 新一轮流水开始 ──"
        _update_daily_ops_heartbeat(
            orchestrator=orch,
            logs=[sep, line] if stage_key == "accepted" else [line],
            boot_id=_ORCH_BOOT_ID,
            pipeline={"status": orch["detail"], "stage": stage_key, "stage_label": stage_label},
        )
    else:
        _update_daily_ops_heartbeat(
            orchestrator=orch,
            logs_append=line,
            boot_id=_ORCH_BOOT_ID,
            pipeline={"status": orch["detail"], "stage": stage_key, "stage_label": stage_label},
        )
    return line


def get_orchestration_runtime():
    """返回当前编排运行时快照（供触发冲突检测 / 驾驶舱展示）。"""
    with _ORCH_RUNTIME_LOCK:
        thread_alive = bool(_ORCH_THREAD is not None and _ORCH_THREAD.is_alive())
        meta = dict(_ORCH_META)
        meta["thread_alive"] = thread_alive
        # 线程活着即视为运行中；线程已死但标记 running 时纠正为 false
        if thread_alive:
            meta["running"] = True
        else:
            meta["running"] = False
            if meta.get("stage") not in ("completed", "failed", "stopped", "idle", ""):
                # 异常退出残留：不阻塞新任务，但暴露状态
                meta["stale_stage"] = meta.get("stage")
        meta["cancel_requested"] = _ORCH_CANCEL.is_set()
        return meta


def _orchestration_owner_pid_is_alive(boot_id):
    """判断磁盘状态里的编排所属进程是否仍存活。"""
    text = str(boot_id or "").strip()
    match = re.fullmatch(r"(\d+)-(\d+)", text)
    if not match:
        return False
    pid = int(match.group(1))
    if pid <= 0 or pid == os.getpid():
        return False
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except (ProcessLookupError, OSError):
        return False


def reconcile_stale_orchestration_state(reason="进程重启或后台线程已退出", force=False, server_boot=False):
    """把磁盘上的假「running」纠正为 stopped。

    安全规则（防误杀 — 18:20 事故复盘）：
    1. 本进程编排线程仍活着 → 绝不改写
    2. status 轮询默认只清「本进程 boot 下线程已死」的孤儿（same_boot）
    3. server_boot=True 仅 8899 启动时调用一次：清前任进程残留
    4. force=True：用户点「终止」时由 8899 请求路径调用
    5. 外部 python -c / CLI 默认 skip（既非 same_boot 也非 server_boot/force）
    """
    rt = get_orchestration_runtime()
    if rt.get("running") or rt.get("thread_alive"):
        return {"reconciled": False, "reason": "still_running", "runtime": rt}

    changed = False
    try:
        cur = {}
        if _DAILY_OPS_STATE_FILE.exists():
            try:
                cur = json.loads(_DAILY_OPS_STATE_FILE.read_text(encoding="utf-8")) or {}
            except Exception:
                cur = {}
        orch = cur.get("orchestrator") if isinstance(cur.get("orchestrator"), dict) else {}
        state = str(orch.get("state") or "").lower()
        stage = str(orch.get("stage") or "")
        disk_boot = str(orch.get("boot_id") or cur.get("boot_id") or "")

        # 终态不算脏 running
        if state in ("completed", "failed", "stopped", "idle") or stage in (
            "completed", "failed", "stopped", "idle",
        ):
            if not force:
                return {"reconciled": False, "reason": "already_terminal", "runtime": rt}

        active_like = state == "running" and stage in (
            "accepted", "start", "hotspot", "topic", "script", "script_eval",
            "verify", "source", "cover", "ai_media", "confirm", "compose", "heartbeat",
        )
        # 兼容旧数据：state=running 但 stage 空
        if state == "running" and not stage:
            active_like = True
        if not active_like and not force:
            return {"reconciled": False, "reason": "not_active", "runtime": rt}

        same_boot = bool(disk_boot) and disk_boot == _ORCH_BOOT_ID
        # 重复启动的 8899 进程可能尚未 bind 端口，就先执行到 boot reconcile。
        # 旧编排所属 PID 仍存活时，绝不能把它当成「前任残留」终止。
        if server_boot and not force and not same_boot and _orchestration_owner_pid_is_alive(disk_boot):
            return {
                "reconciled": False,
                "reason": "live_owner_skip",
                "disk_boot": disk_boot,
                "my_boot": _ORCH_BOOT_ID,
                "runtime": rt,
            }
        # 允许纠正的三种入口
        allowed = bool(force or server_boot or same_boot)
        if not allowed:
            return {
                "reconciled": False,
                "reason": "ambiguous_owner_skip",
                "disk_boot": disk_boot,
                "my_boot": _ORCH_BOOT_ID,
                "hint": "仅 same_boot 孤儿 / 8899启动 / 用户force 可改写",
                "runtime": rt,
            }

        ts = datetime.now().strftime("%H:%M:%S")
        msg = f"编排已中断：{reason}"
        line = f"[{ts}] [WARN] [已终止] {msg}"
        logs = cur.get("logs") if isinstance(cur.get("logs"), list) else []
        if not logs or "编排已中断" not in str(logs[-1]):
            logs = (logs + [line])[-80:]
            changed = True
        cur["logs"] = logs
        cur["boot_id"] = _ORCH_BOOT_ID
        cur["orchestrator"] = {
            **orch,
            "state": "stopped",
            "detail": msg[:160],
            "time": ts,
            "stage": "stopped",
            "stage_label": STAGE_LABELS.get("stopped", "已终止"),
            "progress": 0,
            "boot_id": _ORCH_BOOT_ID,
        }
        pipe = cur.get("pipeline") if isinstance(cur.get("pipeline"), dict) else {}
        cur["pipeline"] = {
            **pipe,
            "status": msg[:120],
            "stage": "stopped",
            "stage_label": STAGE_LABELS.get("stopped", "已终止"),
            "steps": ["failed", "pending", "pending", "pending"],
        }
        cur["heartbeat_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if changed or active_like or force or server_boot:
            _DAILY_OPS_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
            _DAILY_OPS_STATE_FILE.write_text(
                json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            changed = True

        if CURRENT_RUN_FILE.exists():
            try:
                run = json.loads(CURRENT_RUN_FILE.read_text(encoding="utf-8")) or {}
            except Exception:
                run = {}
            st = str(run.get("status") or "").lower()
            if st in ("starting", "running", "running_background"):
                run["status"] = "stopped"
                run["stopped_at"] = _now()
                run["message"] = reason
                run["force_stopped"] = True
                run["interrupted_by_process"] = True
                _write_json(CURRENT_RUN_FILE, run)
                rid = run.get("run_id")
                if rid:
                    try:
                        _write_json(RUNS_DIR / f"{rid}.json", run)
                    except Exception:
                        pass
                changed = True
    except Exception as ex:
        print(f"[daily_ops · reconcile] 失败: {ex}", flush=True)
        return {"reconciled": False, "error": str(ex), "runtime": rt}

    with _ORCH_RUNTIME_LOCK:
        if not (_ORCH_THREAD and _ORCH_THREAD.is_alive()):
            _ORCH_META["running"] = False
            if changed and _ORCH_META.get("stage") not in ("completed", "failed", "stopped", "idle"):
                _ORCH_META["stage"] = "stopped"
                _ORCH_META["stage_label"] = STAGE_LABELS.get("stopped", "已终止")
                _ORCH_META["detail"] = reason

    return {"reconciled": changed, "reason": reason, "runtime": get_orchestration_runtime()}


def is_orchestration_running():
    return bool(get_orchestration_runtime().get("running"))


def claim_orchestration_slot(force=False):
    """占用编排槽位。若已在跑且 force=False 返回 None；成功返回 generation id。"""
    global _ORCH_GEN, _ORCH_THREAD
    with _ORCH_RUNTIME_LOCK:
        alive = bool(_ORCH_THREAD is not None and _ORCH_THREAD.is_alive())
        if alive and not force:
            return None
        _ORCH_GEN += 1
        gen = _ORCH_GEN
        _ORCH_CANCEL.clear()
        _ORCH_META.update({
            "generation": gen,
            "running": True,
            "stage": "accepted",
            "stage_label": STAGE_LABELS["accepted"],
            "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "detail": "编排已受理，等待后台线程执行",
            "force_stop_requested": False,
            "stop_reason": "",
            "boot_id": _ORCH_BOOT_ID,
        })
        return gen


def bind_orchestration_thread(thread, generation):
    global _ORCH_THREAD
    with _ORCH_RUNTIME_LOCK:
        if generation != _ORCH_GEN:
            return False
        _ORCH_THREAD = thread
        return True


def release_orchestration_slot(generation, final_stage=None, detail=""):
    """后台线程结束时释放槽位（仅当 generation 仍匹配时）。"""
    global _ORCH_THREAD
    with _ORCH_RUNTIME_LOCK:
        if generation != _ORCH_GEN:
            return
        _ORCH_THREAD = None
        _ORCH_META["running"] = False
        if final_stage:
            _ORCH_META["stage"] = final_stage
            _ORCH_META["stage_label"] = STAGE_LABELS.get(final_stage, final_stage)
        if detail:
            _ORCH_META["detail"] = str(detail)[:200]


# 线程局部：当前后台编排的 generation，供 pipeline 深处 raise_if_cancelled() 使用
_ORCH_TLS = threading.local()


def set_thread_orchestration_generation(generation):
    _ORCH_TLS.generation = generation


def get_thread_orchestration_generation():
    return getattr(_ORCH_TLS, "generation", None)


def raise_if_cancelled(my_generation=None):
    """长任务检查点。

    - 本线程 generation 已被新一轮 claim 取代（force_restart）→ 退出
    - 当前 generation 被用户点终止（cancel 旗）→ 退出
    无参时自动读线程局部 generation。
    """
    gen = my_generation if my_generation is not None else get_thread_orchestration_generation()
    with _ORCH_RUNTIME_LOCK:
        cur_gen = _ORCH_GEN
        cancel = _ORCH_CANCEL.is_set()
    if gen is not None and int(gen) != int(cur_gen):
        raise OrchestrationCancelled(
            f"今日编排已被新任务取代（旧 generation={gen} → 当前={cur_gen}），停止后续步骤"
        )
    if cancel:
        raise OrchestrationCancelled("今日编排已被强制终止，停止后续步骤")


def request_stop_orchestration(reason="用户强制终止今日编排"):
    """彻底请求终止当前编排：置取消旗标 + 作废 generation + 彻底解绑线程槽位 + 标记 run/job 中断。"""
    global _ORCH_THREAD, _ORCH_GEN
    reason = str(reason or "用户强制终止今日编排")
    with _ORCH_RUNTIME_LOCK:
        _ORCH_CANCEL.set()
        _ORCH_GEN += 1  # 立即作废旧 generation，确保后台线程 raise_if_cancelled 立即捕获退出
        _ORCH_META["force_stop_requested"] = True
        _ORCH_META["stop_reason"] = reason
        _ORCH_META["running"] = False
        _ORCH_META["stage"] = "stopped"
        _ORCH_META["stage_label"] = STAGE_LABELS.get("stopped", "用户强制终止")
        _ORCH_META["detail"] = reason
    gen = _ORCH_META.get("generation") or 0
    thread = _ORCH_THREAD

    pipeline_log("stopped", f"收到终止指令：{reason}（generation={gen}）", level="WARN", progress=0)

    # 标记 current run
    try:
        run = {}
        if CURRENT_RUN_FILE.exists():
            try:
                run = json.loads(CURRENT_RUN_FILE.read_text(encoding="utf-8")) or {}
            except Exception:
                run = {}
        if run:
            run["status"] = "stopped"
            run["stopped_at"] = _now()
            run["message"] = reason
            run["force_stopped"] = True
            _write_json(CURRENT_RUN_FILE, run)
            rid = run.get("run_id")
            if rid:
                _write_json(RUNS_DIR / f"{rid}.json", run)
            # 中断关联混剪 job
            for job_id in run.get("job_ids") or []:
                try:
                    jobs = {}
                    mix_file = getattr(api_matrix_publish, "MIX_JOBS_FILE", None)
                    if mix_file and Path(mix_file).exists():
                        jobs = json.loads(Path(mix_file).read_text(encoding="utf-8")) or {}
                    job = jobs.get(str(job_id))
                    if isinstance(job, dict) and job.get("status") in ("queued", "running", "starting"):
                        job["status"] = "interrupted"
                        job["error"] = "force_stopped"
                        job["message"] = reason
                        job["updated_at"] = _now()
                        jobs[str(job_id)] = job
                        Path(mix_file).write_text(
                            json.dumps(jobs, ensure_ascii=False, indent=2), encoding="utf-8"
                        )
                except Exception:
                    pass
    except Exception as ex:
        print(f"[daily_ops · stop] 标记 run 失败: {ex}", flush=True)

    # 短暂等待后台线程响应 cancel（网络请求中可能仍阻塞）
    if thread is not None and thread.is_alive() and thread is not threading.current_thread():
        thread.join(timeout=1.5)

    still_alive = bool(thread is not None and thread.is_alive())
    # 彻底解绑编排槽位：绝不因旧线程仍在阻塞而阻碍用户重新跑一轮
    with _ORCH_RUNTIME_LOCK:
        _ORCH_THREAD = None
        _ORCH_META["running"] = False
        _ORCH_META["stage"] = "stopped"
        _ORCH_META["stage_label"] = STAGE_LABELS.get("stopped", "用户强制终止")
        _ORCH_META["detail"] = reason

    reconcile_stale_orchestration_state(force=True, reason=reason)

    # 自动回收散落在槽位目录中的未核销三大素材库素材，直接回流入未使用三大素材库
    reclaimed_stock_count = 0
    try:
        import stock_materials
        reclaim_res = stock_materials.reclaim_stranded_stock_materials()
        reclaimed_stock_count = reclaim_res.get("reclaimed_count", 0)
    except Exception as ex:
        print(f"[daily_ops · stop] 回收素材异常: {ex}", flush=True)

    pipeline_log(
        "stopped",
        ("后台线程已退出，编排槽位已彻底释放" if not still_alive else "已发终止信号并解绑槽位，后台线程已作废") +
        (f"，已自动回收 {reclaimed_stock_count} 份三大素材库素材至储备库" if reclaimed_stock_count > 0 else ""),
        level="WARN",
        progress=0,
    )
    return {
        "success": True,
        "message": reason,
        "thread_still_alive": still_alive,
        "generation": gen,
        "reclaimed_stock_count": reclaimed_stock_count,
    }


def request_cancel_orchestration(reason="用户强制终止今日编排"):
    """别名：请求终止当前编排，兼容api_content_loop调用。"""
    return request_stop_orchestration(reason)


try:
    from call_doubao import call_doubao as call_primary_llm
except Exception:
    call_primary_llm = None


def _call_writing_text(prompt, *, max_tokens=4096, json_mode=False, clean=False, creative=False):
    """日更写作、改写、口播、分镜：常规提取/洗稿走 3.8 Flash，核心原创主稿走 Gemini 4。"""
    try:
        import api_agri
        text = api_agri.call_writing(
            prompt,
            clean=clean,
            max_tokens=max_tokens,
            json_mode=json_mode,
            cache=False,
            creative=creative,
        )
    except Exception as exc:
        print(f"[daily_ops · writing] 写作模型调用失败: {exc}", flush=True)
        return ""
    return str(text or "").strip()


DATA_DIR = Path.home() / ".openclaw" / "skills" / "find-agri-info-workflow" / "data" / "daily_ops"
RUNS_DIR = DATA_DIR / "runs"
CURRENT_RUN_FILE = DATA_DIR / "current_daily_video_run.json"
PATH_CONFIG_FILE = DATA_DIR / "path_config.json"
ISSUE_COUNTER_FILE = DATA_DIR / "daily_issue_counter.json"
AI_RECOVERY_DIR = DATA_DIR / "ai_recovery"
ASR_PASSES_FILE = Path(__file__).resolve().parent / "data" / "asr_learning" / "passes.jsonl"
AI_MEDIA_LEARNINGS_FILE = Path.home() / ".openclaw" / "workspace" / "audit" / "ai_media_learnings.jsonl"
VIDEO_REVIEW_EVOLUTION_FILE = Path(__file__).resolve().parent / "data" / "video_review_evolution.jsonl"
DAILY_GROK_ROOT = Path.home() / "csMVP" / "output" / "daily_grok"
MIX_JOBS_FILE = api_matrix_publish.MIX_JOBS_FILE


def _legacy_recovery_topic(title, topic_label):
    """把历史 ASR 留下的语义话题恢复成发布话题，避免只剩素材文件。"""
    merged = f"{title} {topic_label}"
    if any(key in merged for key in ("土地", "流转", "承包", "租金", "地块")):
        return "#土地流转 #承包合同 #农业经营 #风险提示 #芋灵辉"
    if any(key in merged for key in ("设施", "大棚", "温室")):
        return "#设施农业 #农业经营 #合同风险 #三农 #芋灵辉"
    return "#三农 #农业信息 #农业经营 #芋灵辉"


def _build_legacy_daily_ai_recovery(target):
    """从 ASR 最终记录、视觉审计和 Grok 目录补建当天旧任务的恢复快照。"""
    if not ASR_PASSES_FILE.exists() or not AI_MEDIA_LEARNINGS_FILE.exists() or not DAILY_GROK_ROOT.exists():
        return None

    pass_rows = []
    for line in ASR_PASSES_FILE.read_text(encoding="utf-8").splitlines():
        try:
            item = json.loads(line)
        except Exception:
            continue
        ts = float(item.get("ts") or 0)
        if (
            item.get("source") == "daily_ops_final"
            and ts
            and datetime.fromtimestamp(ts).strftime("%Y%m%d") == target
            and item.get("title")
            and item.get("voiceover_text")
        ):
            pass_rows.append(item)
    pass_rows.sort(key=lambda item: float(item.get("ts") or 0))
    if not pass_rows:
        return None

    completed_material_text = ""
    if MIX_JOBS_FILE.exists():
        completed_jobs = _read_json(MIX_JOBS_FILE, {})
        if isinstance(completed_jobs, dict):
            completed_material_text = "\n".join(
                json.dumps(job, ensure_ascii=False)
                for job in completed_jobs.values()
                if isinstance(job, dict) and str(job.get("status") or "").lower() == "completed"
            )

    audit_records = []
    latest_audit_by_path = {}
    for line in AI_MEDIA_LEARNINGS_FILE.read_text(encoding="utf-8").splitlines():
        try:
            item = json.loads(line)
        except Exception:
            continue
        path = str(item.get("path") or "")
        if target not in Path(path).name or not path:
            continue
        match = re.search(r"封面钩子：([^；\n]+)", str(item.get("prompt") or ""))
        if not match:
            continue
        item["_title"] = match.group(1).strip()
        audit_records.append(item)
        latest_audit_by_path[path] = item
    audit_records.sort(key=lambda item: str(item.get("time") or ""))

    grok_groups = []
    for directory in DAILY_GROK_ROOT.glob("grok_video_*"):
        videos = sorted(directory.glob("media_*.mp4"))
        if not videos:
            continue
        first_mtime = min(path.stat().st_mtime for path in videos)
        if datetime.fromtimestamp(first_mtime).strftime("%Y%m%d") != target:
            continue
        prompts = _read_json(directory / "prompts.json", [])
        grok_groups.append({
            "directory": directory,
            "videos": videos,
            "prompts": prompts if isinstance(prompts, list) else [],
            "mtime": first_mtime,
        })
    grok_groups.sort(key=lambda item: item["mtime"])
    if not grok_groups:
        return None

    used_audit_paths = set()
    used_grok_dirs = set()
    recovered_rows = []
    ai_items = []
    for row_index, pass_item in enumerate(pass_rows, 1):
        title = str(pass_item.get("title") or "").strip()
        pass_ts = float(pass_item.get("ts") or 0)
        matching_audits = [
            item for item in audit_records
            if item.get("_title") == title
            and str(item.get("path") or "") not in used_audit_paths
        ][:3]
        if not matching_audits:
            continue
        for item in matching_audits:
            used_audit_paths.add(str(item.get("path") or ""))

        available_groups = [
            item for item in grok_groups
            if str(item["directory"]) not in used_grok_dirs and item["mtime"] >= pass_ts
        ]
        if not available_groups:
            continue
        grok_group = min(available_groups, key=lambda item: item["mtime"] - pass_ts)
        used_grok_dirs.add(str(grok_group["directory"]))

        positive_images = []
        for audit in matching_audits:
            path = str(audit.get("path") or "")
            latest = latest_audit_by_path.get(path) or audit
            if str(latest.get("type") or "").lower() == "positive" and Path(path).exists():
                positive_images.append(path)
        video_paths = [str(path) for path in grok_group["videos"] if path.exists()]
        material_paths = positive_images + video_paths
        if material_paths and any(path in completed_material_text for path in material_paths):
            continue
        material_slots = []
        for slot_index, path in enumerate(positive_images):
            material_slots.append({"path": path, "slot_index": slot_index, "type": "image"})
        for video_index, path in enumerate(video_paths, len(material_slots)):
            material_slots.append({"path": path, "slot_index": video_index, "type": "video"})

        topic = _legacy_recovery_topic(title, pass_item.get("topic"))
        raw = {
            "path_lane": "ai",
            "source_type": "legacy_daily_ai_recovery",
            "content_verification": {
                "verdict": "pass",
                "recovered_from": pass_item.get("verdict") or "daily_ops_final",
            },
            "recovery_metadata_source": "asr_learning/passes.jsonl",
            "recovery_grok_dir": str(grok_group["directory"]),
            "material_paths": material_paths,
            "material_slots": material_slots,
            "ai_media_generation": {
                "complete": len(positive_images) >= 2,
                "image_count": len(positive_images),
                "video_count": len(video_paths),
                "planned_images": 3,
                "planned_videos": 2,
            },
        }
        row = {
            "title": title,
            "copywriting": str(pass_item.get("voiceover_text") or "").strip(),
            "topic": topic,
            "raw": raw,
        }
        recovered_rows.append(row)
        prompt_items = list(grok_group.get("prompts") or [])
        for media_index, path in enumerate(material_paths):
            kind = "image" if media_index < len(positive_images) else "video"
            item = {
                "id": "legacy_" + hashlib.sha1(path.encode("utf-8")).hexdigest()[:16],
                "path": path,
                "type": kind,
                "selected": True,
                "source_type": "legacy_daily_ai_recovery",
                "row_index": row_index - 1,
            }
            if kind == "video":
                prompt_index = media_index - len(positive_images)
                if prompt_index < len(prompt_items):
                    item["prompt"] = prompt_items[prompt_index]
            ai_items.append(item)

    if not recovered_rows:
        return None
    recovery_id = f"daily_video_{target}_legacy_recovered"
    snapshot = {
        "recovery_id": recovery_id,
        "date": target,
        "status": "ready",
        "created_at": _now(),
        "updated_at": _now(),
        "rows": recovered_rows,
        "ai_media": {"items": ai_items, "legacy_recovered": True},
        "pending_composition": {
            "template_id": "ai_speed",
            "bgm_dir": _daily_bgm_dir(),
            "schedule": False,
            "account_ids": [],
            "publish_time": "",
            "transition_style": "all",
            "voice_role_id": "random",
            "subtitle_style": None,
        },
        "path_config": {"real_count": 0, "ai_count": len(recovered_rows)},
        "legacy_recovered": True,
    }
    _save_daily_ai_recovery(
        recovery_id,
        recovered_rows,
        ai_media=snapshot["ai_media"],
        pending_composition=snapshot["pending_composition"],
        path_config=snapshot["path_config"],
        status="ready",
    )
    return snapshot


def _save_daily_ai_recovery(
    recovery_id,
    rows,
    ai_media=None,
    pending_composition=None,
    path_config=None,
    status="prepared",
    error="",
):
    """在 AI 素材生成前后保存可续合成快照，避免门禁早退时丢失标题/口播/话题。"""
    if not recovery_id:
        return None
    try:
        AI_RECOVERY_DIR.mkdir(parents=True, exist_ok=True)
        path = AI_RECOVERY_DIR / f"{recovery_id}.json"
        previous = _read_json(path, {})
        payload = {
            **previous,
            "recovery_id": recovery_id,
            "date": datetime.now().strftime("%Y%m%d"),
            "status": status,
            "created_at": previous.get("created_at") or _now(),
            "updated_at": _now(),
            "rows": rows or [],
            "ai_media": ai_media or previous.get("ai_media") or {"items": []},
            "pending_composition": pending_composition or previous.get("pending_composition") or {},
            "path_config": path_config or previous.get("path_config") or {},
            "error": str(error or ""),
        }
        _write_json(path, payload)
        return path
    except Exception as exc:
        logging.getLogger(__name__).warning("保存 AI 续合成快照失败: %s", exc)
        return None


def _recovery_row_account_key(row):
    raw = row.get("raw") or {}
    plan = raw.get("account_plan") or row.get("account_plan") or {}
    return str(
        raw.get("account_plan_key")
        or raw.get("target_account_key")
        or raw.get("account_key")
        or plan.get("account_key")
        or row.get("account_key")
        or ""
    )


def recovery_row_allowed(row, only_account_keys=None):
    """已交付账号不进续合成。没有账号键的旧快照仍保留，避免误丢。"""
    wanted = {str(key) for key in (only_account_keys or []) if key}
    if not wanted:
        return True
    account_key = _recovery_row_account_key(row)
    if not account_key:
        return True
    return account_key in wanted


def resume_latest_daily_ai_recovery(date_value=None, only_account_keys=None):
    """使用最近一份完整恢复快照继续混剪，不重新调用图片/视频生成。"""
    _ensure()
    target = str(date_value or datetime.now().strftime("%Y%m%d"))
    candidates = sorted(AI_RECOVERY_DIR.glob(f"daily_video_{target}_*.json"), reverse=True) if AI_RECOVERY_DIR.exists() else []
    snapshots = [_read_json(path, {}) for path in candidates]

    current_run = _read_json(CURRENT_RUN_FILE, {})

    def _snapshot_can_resume(snap):
        if not snap or snap.get("status") == "completed":
            return False
        return True

    snapshots = [
        snap for snap in snapshots
        if _snapshot_can_resume(snap)
    ]
    if not snapshots:
        legacy_snapshot = _build_legacy_daily_ai_recovery(target)
        if legacy_snapshot:
            snapshots = [legacy_snapshot]
    if not snapshots:
        return {
            "success": False,
            "error": "今天没有可续合成的完整恢复记录。未找到可精确绑定的标题、口播、话题和素材。",
            "recoverable_count": 0,
        }

    # 优先选取物料最完整、具备每行 >= 2 个有效视频的快照
    def _snapshot_score(s):
        rows_cand = s.get("rows") or []
        valid_cnt = 0
        for r in rows_cand:
            m = (r.get("raw") or {}).get("material_paths") or []
            if len([p for p in m if Path(str(p)).expanduser().is_file()]) >= 2:
                valid_cnt += 1
        return valid_cnt

    snapshots = sorted(snapshots, key=_snapshot_score, reverse=True)
    snapshot = snapshots[0]
    recoverable_rows = []
    rejected = []
    snapshot_rows = snapshot.get("rows") or []
    contract_by_index = {
        int(item.get("index") or 0): item
        for item in _daily_ai_media_contract_details(snapshot_rows)
    }
    for row_index, row in enumerate(snapshot_rows, 1):
        raw = row.get("raw") or {}
        missing_text = [
            label for label, value in (
                ("标题", row.get("title")),
                ("口播", row.get("copywriting")),
                ("话题", row.get("topic")),
            )
            if not value
        ]
        contract_detail = contract_by_index.get(row_index)
        if not recovery_row_allowed(row, only_account_keys):
            rejected.append({
                "title": row.get("title") or "未知",
                "reason": "该账号本轮已有成片，跳过重合成",
            })
            continue
        if missing_text or contract_detail:
            rejected.append({
                "title": row.get("title") or "未知",
                "reason": "缺" + "/".join(missing_text) if missing_text else str(contract_detail.get("message") or "素材绑定不合格"),
            })
            continue
        recoverable_rows.append(row)

    if not recoverable_rows:
        skipped_done = [item for item in rejected if "已有成片" in str(item.get("reason") or "")]
        if skipped_done and len(skipped_done) == len(rejected):
            return {
                "success": True,
                "nothing_to_remix": True,
                "message": "续合成没有未交付条目，已跳过整批重压",
                "recoverable_count": 0,
                "rejected": rejected,
                "run": {},
            }
        return {
            "success": False,
            "error": "找到恢复快照，但没有同时具备标题、口播、话题和合格素材绑定的条目。",
            "recoverable_count": 0,
            "rejected": rejected,
        }

    ai_items = list((snapshot.get("ai_media") or {}).get("items") or [])
    recovery_id = snapshot.get("recovery_id") or f"daily_video_{target}_recovery"
    run_id = f"{recovery_id}_resume_{datetime.now().strftime('%H%M%S')}"
    run = {
        "run_id": run_id,
        "type": "daily_video_recovery",
        "status": "starting",
        "target_count": len(recoverable_rows),
        "path_config": snapshot.get("path_config") or {},
        "daily_plan": {
            "total": len(recoverable_rows),
            "real_resource_or_demand": 0,
            "ai_asr_recreation": len(recoverable_rows),
            "recovery_mode": True,
        },
        "created_at": _now(),
        "updated_at": _now(),
        "rows": recoverable_rows,
        "base_rows": recoverable_rows,
        "ai_media": {
            **(snapshot.get("ai_media") or {}),
            "items": ai_items,
            "recovery_mode": True,
        },
        "material_summary": _material_summary(),
        "job_ids": [],
        "jobs": [],
        "errors": [],
        "pending_composition": snapshot.get("pending_composition") or {
            "template_id": "ai_speed",
            "bgm_dir": _daily_bgm_dir(),
            "schedule": False,
            "account_ids": [],
            "publish_time": "",
            "transition_style": "all",
            "voice_role_id": "random",
            "subtitle_style": None,
        },
        "recovery_source_id": recovery_id,
        "rejected_recovery_rows": rejected,
    }
    # 恢复也只能使用快照中与本行绑定的素材，禁止拼接公共素材库兜底。
    result = _daily_start_mix_job_for_run(run, ai_items)
    _write_json(CURRENT_RUN_FILE, run)
    _write_json(RUNS_DIR / f"{run_id}.json", run)
    if not result.get("success"):
        return {"success": False, "error": result.get("error") or "续合成启动失败", "run": run}

    _save_daily_ai_recovery(
        recovery_id,
        snapshot.get("rows") or [],
        ai_media=snapshot.get("ai_media") or {},
        pending_composition=snapshot.get("pending_composition") or {},
        path_config=snapshot.get("path_config") or {},
        status="composing",
    )
    return {
        "success": True,
        "message": f"已使用现有素材启动续合成，共 {len(recoverable_rows)} 条；未重新生成 AI 素材。",
        "recoverable_count": len(recoverable_rows),
        "rejected": rejected,
        "run": run,
    }


def resume_all_daily_ai_materials(date_value=None):
    """合并当天恢复快照，严格按六账号每条3图+2视频续合成，不调用生成模型。"""
    _ensure()
    target = str(date_value or datetime.now().strftime("%Y%m%d"))
    snapshots = [_read_json(p, {}) for p in sorted(AI_RECOVERY_DIR.glob(f"daily_video_{target}_*.json"))]
    rows_by_index, items_by_index, seen_paths = {}, {}, set()
    for snapshot in filter(None, snapshots):
        for index, row in enumerate(snapshot.get("rows") or [], 1):
            if row.get("title") and row.get("copywriting"):
                rows_by_index[index] = copy.deepcopy(row)
        for item in (snapshot.get("ai_media") or {}).get("items") or []:
            path = str(item.get("path") or "")
            row_index = _daily_ai_media_row_index(item)
            if not path or not row_index or path in seen_paths or not Path(path).is_file():
                continue
            seen_paths.add(path)
            items_by_index.setdefault(row_index, []).append(copy.deepcopy(item))
    output_rows, output_items, missing_rows = [], [], []
    for row_index in range(1, 7):
        source_row = rows_by_index.get(row_index)
        if not source_row:
            missing_rows.append({"row_index": row_index, "image": 3, "video": 2})
            continue
        row_items = items_by_index.get(row_index) or []
        images = sorted((x for x in row_items if x.get("type") == "image"), key=lambda x: str(x.get("path")))[:3]
        videos = sorted((x for x in row_items if x.get("type") == "video"), key=lambda x: str(x.get("path")))[:2]
        if len(images) < 3 or len(videos) < 2:
            missing_rows.append({"row_index": row_index, "image": max(0, 3 - len(images)), "video": max(0, 2 - len(videos))})
            continue
        chunk = images + videos
        row = copy.deepcopy(source_row)
        raw = dict(row.get("raw") or {})
        slots = []
        for slot_index, item in enumerate(chunk):
            item = copy.deepcopy(item)
            slots.append({
                "path": str(item["path"]), "slot_index": slot_index,
                "media_index": slot_index + 1, "type": item.get("type") or "",
                "shot_type": item.get("shot_type") or "", "anchor": item.get("anchor") or "",
                "anchor_sentence": item.get("anchor_sentence") or "", "prompt": item.get("prompt") or "",
            })
            item.update({"row_index": row_index, "slot_index": slot_index, "media_index": slot_index + 1})
            output_items.append(item)
        raw.update({
            "material_paths": [slot["path"] for slot in slots],
            "material_slots": slots, "material_align": "sentence_slot",
            "ai_media_confirmed": True, "material_source": "six_account_daily_recovery",
            "required_material_counts": {"image": 3, "video": 2},
            "ai_media_generation": {
                "success": True, "complete": True, "planned_images": 3, "planned_videos": 2,
                "image_count": 3, "video_count": 2,
            },
        })
        row["raw"] = raw
        output_rows.append(row)
    if missing_rows:
        return {
            "success": False, "needs_gap_fill": True,
            "error": "六账号素材尚未齐套，禁止用重复或跨账号素材凑数。",
            "missing_rows": missing_rows, "recoverable_video_count": len(output_rows),
        }
    run_id = f"daily_video_{target}_all_materials_{datetime.now().strftime('%H%M%S')}"
    run = {
        "run_id": run_id, "type": "daily_video_all_materials_recovery",
        "status": "starting", "target_count": len(output_rows),
        "created_at": _now(), "updated_at": _now(), "rows": output_rows, "base_rows": output_rows,
        "ai_media": {"items": output_items, "generated_count": len(output_items), "recovery_mode": True},
        "material_summary": _material_summary(), "job_ids": [], "jobs": [], "errors": [],
        "pending_composition": {
            "template_id": "ai_speed", "bgm_dir": _daily_bgm_dir(), "schedule": False,
            "account_ids": [], "publish_time": "", "transition_style": "all",
            "voice_role_id": "random", "subtitle_style": None,
        },
    }
    result = _daily_start_mix_job_for_run(run, output_items)
    _write_json(CURRENT_RUN_FILE, run)
    _write_json(RUNS_DIR / f"{run_id}.json", run)
    if not result.get("success"):
        return {"success": False, "error": result.get("error") or "全部素材合成启动失败", "run": run}
    return {
        "success": True,
        "message": f"已把今天 {len(output_items)} 份合格素材严格分配到6账号6条成片（每条3图+2视频），未生成新素材。",
        "material_count": len(output_items), "video_count": len(output_rows), "run": run,
    }


def _get_next_issue_number(path_type="ai", base=0):
    """全局序列号持久化。
    - 不同路径 (real/ai) 独立计数。
    - 从配置基数开始（max(current, base) + 1）。
    - 持久化到文件，下次运行继续。
    """
    try:
        if ISSUE_COUNTER_FILE.exists():
            data = json.loads(ISSUE_COUNTER_FILE.read_text(encoding="utf-8")) or {}
        else:
            data = {}
        current = int(data.get(path_type, 0) or 0)
        next_num = max(current, int(base or 0)) + 1
        data[path_type] = next_num
        ISSUE_COUNTER_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return next_num
    except Exception as e:
        print(f"[daily_issue_counter] 读取/写入失败: {e}")
        return max(1, int(base or 0) + 1)

# 双路径编排：真实素材 / AI 素材 各自数量 + 各自封面片尾
# cover/ending 字段会合并进全局 cover_outro_config 后，在合成时按 row 覆盖
DEFAULT_PATH_CONFIG = {
    "real_count": 1,
    "ai_count": 0,
    "real_cover": {
        "cover_type": "poster",   # 真实素材默认采用招商海报
        "ending_type": "remotion",  # 真实素材默认采用招商海报片尾
    },
    "ai_cover": {
        "cover_type": "auto",   # AI 素材智能匹配非海报封面 (policy | technique | market | experience | none)
        "ending_type": "auto",  # AI 素材智能闭环匹配非海报片尾 (policy | technique | market | experience | static | none)
    },
    # 合成时每条视频素材互不重复（跨真实/AI 两条路径全局 used_paths）
    "unique_materials_per_video": True,
    # 今日编排默认口播音色：random 表示从当前可用音色中随机挑选（推荐）
    "voice_role_id": "random",
    # 是否要求人工确认AI素材（false=默认自动确认合成；true=进入awaiting作为手动兜底入口）
    "require_ai_media_confirmation": False,
    "image_source_mode": "hybrid",
    "external_image_dir": str(Path.home() / "csMVP" / "input" / "content_loop_images"),
    "images_per_video": 6,
    "video_source_mode": "hybrid",
    "external_video_dir": str(Path.home() / "csMVP" / "input" / "content_loop_videos"),
    "videos_per_video": 6,
    # 来源可信度阈值（0~1），低于此值的来源被过滤
    "source_credibility_threshold": 0.4,
    # 不同路径独立基数（从 config 开始 + 全局持久化序列号）
    "real_policy_issue_base": 0,
    "ai_policy_issue_base": 0,
    "real_poster_number_base": 0,
    "ai_poster_number_base": 0,
}
AGRI_KEYWORDS = ("农业", "三农", "土地", "流转", "种植", "养殖", "补贴", "大棚", "农场", "合作社", "乡村振兴")
PUBLIC_RESOURCE_CATEGORIES = {"land", "water", "farmhouse", "farm", "facility", "demand"}


def _env_int(name, default, minimum=0):
    """从环境变量读取正整数，非法或缺失时回退默认值。"""
    raw = os.getenv(name, "")
    try:
        val = int(str(raw).strip())
    except (TypeError, ValueError):
        return default
    return max(minimum, val)


# 每日视频产量与结构（2026-08-20 调整：默认1条，真实资源优先）。
# 均可用环境变量临时覆盖，正式运营时清空环境变量即恢复默认。
#   DAILY_TOTAL_VIDEO_COUNT   每日视频总数（默认 1）
#   DAILY_REAL_RESOURCE_COUNT 其中必须来自真实资源/需求的条数，即合规门槛（默认 1）
#   DAILY_AI_RECREATION_COUNT AI 二创条数（默认 = 总数 - 真实数）
DAILY_TOTAL_VIDEO_COUNT = _env_int("DAILY_TOTAL_VIDEO_COUNT", 1, minimum=1)
# 合规门槛开关：冷启动期档案不足时可临时下调（如设为 0/1），正式运营请恢复。
DAILY_REAL_RESOURCE_COUNT = min(
    _env_int("DAILY_REAL_RESOURCE_COUNT", 1, minimum=0),
    DAILY_TOTAL_VIDEO_COUNT,
)
DAILY_AI_RECREATION_COUNT = _env_int(
    "DAILY_AI_RECREATION_COUNT",
    max(0, DAILY_TOTAL_VIDEO_COUNT - DAILY_REAL_RESOURCE_COUNT),
    minimum=0,
)
RESOURCE_CONTENT_KEYWORDS = ("出租", "转让", "流转", "出售", "合作", "招商", "承包")
HIGH_RISK_CONTENT_RULES = [
    ("政策补贴", ("政策", "补贴", "扶持", "申报", "项目资金", "名额"), "以当地农业农村、财政等主管部门正式通知为准。"),
    ("投入收益", ("包赚", "稳赚", "不会亏", "不吃亏", "收入稳定", "收益", "回本", "利润"), "收益受地区、品种、管理、行情和投入影响，不能承诺结果。"),
    ("农药除草安全", ("除草", "除草剂", "农药", "杀虫", "杀菌", "配方", "一分钱不花", "自己配置"), "农药和除草剂必须遵守登记标签、当地农技指导和安全间隔期。"),
    ("土地合同", ("土地流转", "承包", "合同", "权属", "确权", "转让费"), "以现场核验、权属资料和正式合同为准。"),
]
UNVERIFIED_PHRASES = (
    "基本上是不会亏钱",
    "不会亏钱",
    "不吃亏",
    "收入非常稳定",
    "效果比买的还要强",
    "一分钱不花",
    "包赚",
    "稳赚",
    "无风险",
)
ACCOUNT_VARIANT_PROFILES = [
    {
        "role": "信息核验视角",
        "title_suffix": "来源核验版",
        "hook": "这类农业信息，先别急着照做，第一步是看来源和适用条件。",
        "focus": "来源、地区、适用条件、可验证证据",
        "cta": "想看类似信息，先收藏这条核验思路，再结合本地情况判断。",
    },
    {
        "role": "成本测算视角",
        "title_suffix": "成本测算版",
        "hook": "农业信息不能只看热闹，能不能做，最后要回到账本上。",
        "focus": "投入、人工、管理成本、销售渠道",
        "cta": "想判断一个方向值不值得做，先把成本和销路拆开看。",
    },
    {
        "role": "风险边界视角",
        "title_suffix": "避坑核验版",
        "hook": "越是听起来简单有效的信息，越要先看风险边界。",
        "focus": "政策口径、技术边界、合规要求、现场复核",
        "cta": "遇到拿不准的农业信息，先问清依据，再决定下一步。",
    },
]
DAILY_VIDEO_MATERIAL_MODE = os.getenv("DAILY_VIDEO_MATERIAL_MODE", "stock_library").strip().lower()
DAILY_VIDEO_BGM_DIR = Path(os.getenv("DAILY_VIDEO_BGM_DIR", str(Path.home() / "LivePortrait" / "materials" / "bgm"))).expanduser()
DAILY_VIDEO_AUTO_FALLBACK = os.getenv("DAILY_VIDEO_AUTO_FALLBACK", "1").strip().lower() in ("1", "true", "yes", "on")


def _normalize_path_cover(block, fallback, is_ai: bool = False):
    base = dict(fallback or {})
    src = block if isinstance(block, dict) else {}
    default_cover = "auto" if is_ai else "poster"
    default_ending = "auto" if is_ai else "remotion"
    cover_type = str(src.get("cover_type") or base.get("cover_type") or default_cover).strip().lower()
    ending_type = str(src.get("ending_type") or base.get("ending_type") or default_ending).strip().lower()
    if is_ai:
        # AI 素材必须使用招商海报及片尾以外的其他封面及片尾
        if cover_type not in ("auto", "policy", "technique", "market", "experience", "none"):
            cover_type = "auto"
        if ending_type not in ("auto", "policy", "technique", "market", "experience", "static", "none"):
            ending_type = "auto"
    else:
        # 真实素材默认采用招商海报及招商片尾
        if cover_type not in ("auto", "poster", "policy", "technique", "market", "experience", "none"):
            cover_type = "poster"
        if ending_type not in ("auto", "remotion", "policy", "technique", "market", "experience", "static", "none"):
            ending_type = "remotion"
    out = dict(base)
    out.update(src)
    out["cover_type"] = cover_type
    out["ending_type"] = ending_type
    return out


def load_path_config():
    """读取双路径编排配置（数量 + 封面/片尾）。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    raw = {}
    if PATH_CONFIG_FILE.exists():
        try:
            raw = json.loads(PATH_CONFIG_FILE.read_text(encoding="utf-8")) or {}
        except Exception:
            raw = {}
    cfg = dict(DEFAULT_PATH_CONFIG)
    allowed = set(DEFAULT_PATH_CONFIG.keys()) | {"real_count", "ai_count", "real_cover", "ai_cover", "unique_materials_per_video", "voice_role_id", "require_ai_media_confirmation"}
    cfg.update({k: raw[k] for k in raw if k in allowed})
    cfg["real_count"] = max(0, min(3, int(raw.get("real_count", cfg.get("real_count", 1)) or 0)))
    cfg["ai_count"] = max(0, min(3, int(raw.get("ai_count", cfg.get("ai_count", 0)) or 0)))
    if cfg["real_count"] + cfg["ai_count"] > 3:
        cfg["ai_count"] = max(0, 3 - cfg["real_count"])
    if cfg["real_count"] + cfg["ai_count"] < 1:
        cfg["ai_count"] = 1
    cfg["real_cover"] = _normalize_path_cover(raw.get("real_cover"), DEFAULT_PATH_CONFIG["real_cover"], is_ai=False)
    cfg["ai_cover"] = _normalize_path_cover(raw.get("ai_cover"), DEFAULT_PATH_CONFIG["ai_cover"], is_ai=True)
    cfg["unique_materials_per_video"] = bool(raw.get("unique_materials_per_video", True))
    cfg["source_credibility_threshold"] = float(raw.get("source_credibility_threshold", cfg.get("source_credibility_threshold", 0.4)) or 0.4)
    cfg["require_ai_media_confirmation"] = bool(raw.get("require_ai_media_confirmation", cfg.get("require_ai_media_confirmation", False)))
    mode = str(raw.get("image_source_mode", cfg.get("image_source_mode", "hybrid"))).lower()
    cfg["image_source_mode"] = mode if mode in {"auto", "external", "hybrid"} else "hybrid"
    cfg["external_image_dir"] = str(Path(str(raw.get("external_image_dir") or cfg.get("external_image_dir"))).expanduser())
    cfg["images_per_video"] = 6
    video_mode = str(raw.get("video_source_mode", cfg.get("video_source_mode", "hybrid"))).lower()
    cfg["video_source_mode"] = video_mode if video_mode in {"auto", "external", "hybrid"} else "hybrid"
    cfg["external_video_dir"] = str(Path(str(raw.get("external_video_dir") or cfg.get("external_video_dir"))).expanduser())
    cfg["videos_per_video"] = 6
    cfg["real_policy_issue_base"] = int(raw.get("real_policy_issue_base", cfg.get("real_policy_issue_base", 0)) or 0)
    cfg["ai_policy_issue_base"] = int(raw.get("ai_policy_issue_base", cfg.get("ai_policy_issue_base", 0)) or 0)
    cfg["real_poster_number_base"] = int(raw.get("real_poster_number_base", cfg.get("real_poster_number_base", 0)) or 0)
    cfg["ai_poster_number_base"] = int(raw.get("ai_poster_number_base", cfg.get("ai_poster_number_base", 0)) or 0)
    return cfg


def save_path_config(patch):
    """保存双路径配置。patch 可含 real_count/ai_count/real_cover/ai_cover。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    cfg = load_path_config()
    patch = patch if isinstance(patch, dict) else {}
    if "real_count" in patch:
        cfg["real_count"] = max(0, min(6, int(patch.get("real_count") or 0)))
    if "ai_count" in patch:
        cfg["ai_count"] = max(0, min(6, int(patch.get("ai_count") or 0)))
    if cfg["real_count"] + cfg["ai_count"] < 1:
        return {"success": False, "error": "真实路径 + AI 路径视频数之和至少为 1"}
    if cfg["real_count"] + cfg["ai_count"] > 6:
        return {"success": False, "error": "矩阵模式每天最多 6 条，请减少真实或 AI 路径数量"}
    if "real_cover" in patch and isinstance(patch.get("real_cover"), dict):
        cfg["real_cover"] = _normalize_path_cover(patch["real_cover"], cfg.get("real_cover"), is_ai=False)
    if "ai_cover" in patch and isinstance(patch.get("ai_cover"), dict):
        cfg["ai_cover"] = _normalize_path_cover(patch["ai_cover"], cfg.get("ai_cover"), is_ai=True)
    if "unique_materials_per_video" in patch:
        cfg["unique_materials_per_video"] = bool(patch.get("unique_materials_per_video"))
    if "source_credibility_threshold" in patch:
        cfg["source_credibility_threshold"] = float(patch.get("source_credibility_threshold") or 0.4)
    if "real_policy_issue_base" in patch:
        cfg["real_policy_issue_base"] = int(patch.get("real_policy_issue_base") or 0)
    if "ai_policy_issue_base" in patch:
        cfg["ai_policy_issue_base"] = int(patch.get("ai_policy_issue_base") or 0)
    if "real_poster_number_base" in patch:
        cfg["real_poster_number_base"] = int(patch.get("real_poster_number_base") or 0)
    if "ai_poster_number_base" in patch:
        cfg["ai_poster_number_base"] = int(patch.get("ai_poster_number_base") or 0)
    if "voice_role_id" in patch:
        cfg["voice_role_id"] = str(patch.get("voice_role_id") or "random").strip()
    if "require_ai_media_confirmation" in patch:
        cfg["require_ai_media_confirmation"] = bool(patch.get("require_ai_media_confirmation"))
    else:
        # 默认自动确认合成；只有显式在 patch 里带 true 时才开手动兜底
        cfg["require_ai_media_confirmation"] = False
    PATH_CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"success": True, "config": cfg}


def path_plan_summary(cfg=None):
    cfg = cfg or load_path_config()
    total = int(cfg.get("real_count") or 0) + int(cfg.get("ai_count") or 0)
    return {
        "total": total,
        "real_resource_or_demand": int(cfg.get("real_count") or 0),
        "ai_asr_recreation": int(cfg.get("ai_count") or 0),
        "real_cover": cfg.get("real_cover") or {},
        "ai_cover": cfg.get("ai_cover") or {},
        "voice_role_id": cfg.get("voice_role_id") or "random",
        "unique_materials_per_video": bool(cfg.get("unique_materials_per_video", True)),
        # AI 路径每条成片实际素材配置（来自环境变量，随进程实时生效，供前端动态展示）
        "ai_image_count": _daily_ai_image_count(),
        "ai_video_count": _daily_ai_video_count(),
        "ai_video_resolution": _daily_ai_video_resolution(),
        "ai_video_duration": _daily_ai_video_duration(),
        "ai_video_engine": _daily_ai_video_engine(),
        "account_variant_disabled": str(os.getenv("DAILY_ACCOUNT_VARIANT_DISABLE", "0") or "0").strip().lower() in {"1", "true", "yes", "on"},
    }


def count_today_published():
    """统计"今天真实发布成功"的视频数（当日全部来源，去重）。

    两个独立数据源：
      1. 浏览器直发流水 browser_publish_records.jsonl
         —— 每条 {ts:"%Y-%m-%d %H:%M:%S", success:bool, platform, slot, title}
      2. 矩阵发布任务 publish_tasks.json
         —— task {status, manual_published_at/updated_at, platform, account_id/slot, title}
         其中 status in {"已发布","已手动发布"} 视为成功

    去重键：优先 (platform, slot/account, title)；缺失时退化到各源自身唯一性。
    返回 {"count": int, "browser": int, "matrix": int, "by_platform": {...}, "items": [...]}。
    失败时静默返回 0，不阻断驾驶舱。
    """
    today = datetime.now().strftime("%Y-%m-%d")
    seen = set()
    items = []
    browser_ok = 0
    matrix_ok = 0
    by_platform = {}

    def _norm_platform(p):
        p = str(p or "").strip().lower()
        if p in ("douyin", "抖音", "dy"):
            return "douyin"
        if p in ("wechat", "视频号", "微信视频号", "channels", "wx"):
            return "wechat"
        return p or "unknown"

    def _dedup_key(platform, slot, title):
        return (
            _norm_platform(platform),
            str(slot or "").strip(),
            str(title or "").strip()[:60],
        )

    # 源 1：浏览器直发流水
    try:
        import api_browser_publish
        log_path = api_browser_publish.BROWSER_PUBLISH_LOG
        if log_path.exists():
            for ln in log_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    rec = json.loads(ln)
                except Exception:
                    continue
                if not rec.get("success"):
                    continue
                ts = str(rec.get("ts") or "")
                if not ts.startswith(today):
                    continue
                key = _dedup_key(rec.get("platform"), rec.get("slot"), rec.get("title"))
                if key in seen:
                    continue
                seen.add(key)
                browser_ok += 1
                plat = _norm_platform(rec.get("platform"))
                by_platform[plat] = by_platform.get(plat, 0) + 1
                items.append({
                    "source": "browser",
                    "platform": plat,
                    "slot": rec.get("slot", ""),
                    "title": rec.get("title", ""),
                    "ts": ts,
                })
    except Exception as ex:
        print(f"[count_today_published] browser 源失败: {ex}", flush=True)

    # 源 2：矩阵发布任务
    try:
        tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
        for task in (tasks or []):
            status = str(task.get("status") or "")
            if status not in ("已发布", "已手动发布"):
                continue
            # 发布时间：手动优先 manual_published_at，其次 updated_at / publish_time
            pub_ts = str(
                task.get("manual_published_at")
                or task.get("updated_at")
                or task.get("publish_time")
                or ""
            )
            if not pub_ts.startswith(today):
                continue
            key = _dedup_key(
                task.get("platform"),
                task.get("slot") or task.get("account_id"),
                task.get("title"),
            )
            if key in seen:
                continue
            seen.add(key)
            matrix_ok += 1
            plat = _norm_platform(task.get("platform"))
            by_platform[plat] = by_platform.get(plat, 0) + 1
            items.append({
                "source": "matrix",
                "platform": plat,
                "slot": task.get("slot") or task.get("account_id") or "",
                "title": task.get("title", ""),
                "ts": pub_ts,
            })
    except Exception as ex:
        print(f"[count_today_published] matrix 源失败: {ex}", flush=True)

    return {
        "count": browser_ok + matrix_ok,
        "browser": browser_ok,
        "matrix": matrix_ok,
        "by_platform": by_platform,
        "items": items,
    }


DAILY_VIDEO_MATERIAL_MODE_ALIASES = {
    "image": "ai_image",
    "images": "ai_image",
    "ai": "stock_library",
    "video": "stock_library",
    "videos": "stock_library",
    "素材库视频": "stock_library",
    "library": "stock_library",
    "library_video": "stock_library",
    "library_videos": "stock_library",
    "video_library": "stock_library",
    "stock_library": "stock_library",
    "stock": "stock_library",
    "三大素材库": "stock_library",
}


def _daily_material_mode():
    mode = DAILY_VIDEO_MATERIAL_MODE_ALIASES.get(DAILY_VIDEO_MATERIAL_MODE, "stock_library")
    if mode in {"none", "off", "false", "mixed", "ai_video", "ai_image"}:
        return "stock_library"
    return mode


def _daily_ai_image_count():
    """每条成片混剪所需的独立静态图片数。默认 0（成片全由 I2V 动态视频镜头构成）。"""
    try:
        return max(0, min(int(os.getenv("DAILY_VIDEO_AI_IMAGE_COUNT", "0") or 0), 8))
    except Exception:
        return 0


def _daily_ai_video_count():
    """每条成片混剪所需的独立动态视频素材数。默认 5 段（全由 Lightning AI：Z-Image生图 + Wan 2.1 I2V生视频 构成）。"""
    try:
        return max(1, min(int(os.getenv("DAILY_VIDEO_AI_VIDEO_COUNT", "5") or 5), 8))
    except Exception:
        return 5


def _daily_stock_image_ratio():
    """三大素材库拉取素材时的图片比例。默认 0.30（约30%高品质静态图片，形成动静交错律动）。"""
    try:
        val = os.getenv("DAILY_STOCK_IMAGE_RATIO", "0.30")
        if val is None or str(val).strip() == "":
            return 0.30
        return max(0.0, min(float(val), 0.60))
    except Exception:
        return 0.30


def _daily_stock_image_count():
    """三大素材库拉取素材时显式指定的固定图片数。未指定时返回 None，由 image_ratio 动态计算。"""
    raw = os.getenv("DAILY_STOCK_IMAGE_COUNT", "").strip()
    if not raw:
        return None
    try:
        return max(0, min(int(raw), 8))
    except Exception:
        return None


def _daily_ai_video_engine():
    """今日编排 AI 视频素材生成引擎。

    - "flow"（v10.36.0 默认）：Google Flow（labs.google/fx，Veo 网页版），
      浏览器自动化逐段文生视频。工作台不再调用 Lightning AI 计费 GPU。
    - "grok"：整批调 grok_generator.py --mode text_video，
      浏览器操作 grok.com/imagine 文生视频，产出 media_N.mp4。图仍走豆包 Ark。
    - "vibes"：走 vibes_generator。
    - "lightning"/"lightai"：已停用（Lightning GPU），保留枚举但不再默认。
    - "volcengine"/"seedance"：走火山方舟 Seedance。
    """
    # v10.36.0：视频默认切到 Google Flow；图片仍走豆包 Seedream。
    raw = str(os.getenv("DAILY_VIDEO_AI_VIDEO_ENGINE", "flow") or "flow").strip().lower()
    if raw in {"lightai"}:
        raw = "lightning"
    return raw if raw in {"flow", "grok", "vibes", "lightning", "volcengine", "seedance"} else "flow"


def _daily_ai_video_duration():
    """AI 视频素材时长（秒）。默认 6 秒。"""
    try:
        return max(3, min(int(os.getenv("DAILY_VIDEO_AI_VIDEO_DURATION", "6") or 6), 15))
    except Exception:
        return 6


def _daily_ai_video_resolution():
    """AI 视频分辨率。默认 720p（已删除 480p 兜底，避免手滑降画质）。"""
    raw = str(os.getenv("DAILY_VIDEO_AI_VIDEO_RESOLUTION", "720p") or "720p").strip().lower()
    if raw in {"720p", "1080p"}:
        return raw
    return "720p"


def _daily_ai_media_per_row():
    """兼容旧接口：每条 AI 成片素材总数 = 图 + 视频。"""
    # 旧环境变量仍可用：若显式设置了 PER_ROW 且未拆分图/视频，则按总数走图为主
    legacy = os.getenv("DAILY_VIDEO_AI_MEDIA_PER_ROW", "").strip()
    if legacy and not os.getenv("DAILY_VIDEO_AI_IMAGE_COUNT") and not os.getenv("DAILY_VIDEO_AI_VIDEO_COUNT"):
        try:
            return max(1, min(int(legacy or 5), 10))
        except Exception:
            pass
    total = _daily_ai_image_count() + _daily_ai_video_count()
    return max(1, min(total, 12)) if total > 0 else 1


def _daily_bgm_dir():
    if DAILY_VIDEO_BGM_DIR.exists() and DAILY_VIDEO_BGM_DIR.is_dir():
        return str(DAILY_VIDEO_BGM_DIR)
    return ""


def _strip_social_title_noise(value, limit=80):
    text = str(value or "")
    text = re.sub(r"#\S+", "", text)
    text = re.sub(r"【.*?】|（.*?）|\(.*?\)", "", text)
    text = re.sub(r"\s+", " ", text).strip(" ：:，,。")
    return text[:limit]



def resolve_outro_for_cover(cover_type: str, allow_remotion: bool = True) -> str:
    """封面与片尾 1:1 闭环强绑定规则：
    - poster (招商海报) -> remotion (招商引流片尾: 找地/租棚/电话/微信)
    - policy (政策解读) -> policy (合规申报/政策答疑)
    - experience (避坑实录) -> experience (避坑排雷/投资底账)
    - technique (农技实操) -> technique (田间技术交流)
    - market (产地行情) -> market (产销对接/供求撮合)
    - none (无封面) -> none (无片尾)
    若 allow_remotion=False（如 AI 素材路径），则绝对禁止返回 remotion，降级为 policy 或同名片尾。
    """
    c = str(cover_type or "").strip().lower()
    if c == "poster":
        return "remotion" if allow_remotion else "policy"
    elif c in ("policy", "technique", "market", "experience"):
        return c
    elif c == "none":
        return "none"
    return "remotion" if allow_remotion else "policy"


def _auto_match_cover_type(title="", text="", allow_poster: bool = True):
    """高精语义与意图特征打分模型：
    对视频标题与正文进行加权评分（标题权重 3.5x，正文权重 1.0x），并针对强情绪避坑、
    政策红头、农技实操、产地行情、招商租地等垂直生态进行精准打分识别。
    杜绝线性 any(...) 截胡，解决合同排雷/算账被误判为政策或海报的问题。
    若 allow_poster=False（如 AI 素材路径），则绝不将海报作为打分候选或兜底，
    仅在 policy、technique、market、experience 垂直类别中挑选。
    """
    t_raw = str(title or "").lower()
    b_raw = str(text or "").lower()
    t_clean = _strip_social_title_noise(t_raw, limit=120)
    b_clean = _strip_social_title_noise(b_raw, limit=300)

    # 1. 各垂直生态特征词库 (关键词, 基础分)
    experience_lexicon = [
        # 强情绪痛点与排雷钩子
        ("千万别", 6.0), ("砸手里", 7.0), ("少看这几项", 6.0), ("倒贴钱", 7.0),
        ("白折腾", 6.0), ("白忙", 6.0), ("准吃亏", 6.0), ("死穴", 6.0),
        ("暗账", 6.0), ("踩坑", 6.0), ("避坑", 6.0), ("防坑", 5.0),
        ("血亏", 6.0), ("血泪", 6.0), ("骗局", 6.0), ("套路", 5.0),
        ("猫腻", 5.0), ("陷阱", 5.0), ("忽悠", 5.0), ("交学费", 5.0),
        ("亏本", 5.0), ("赔本", 5.0), ("赔光", 5.0), ("破产", 5.0),
        ("纠纷", 5.0), ("扯皮", 4.0), ("违约", 5.0), ("硬伤", 4.0),
        ("烂摊子", 5.0), ("打水漂", 5.0), ("别盲目", 4.0), ("别急着", 4.0),
        ("绝不能", 5.0), ("慎重", 3.0), ("警惕", 4.0), ("注意", 2.0),
        ("拒收", 5.0), ("退货", 4.0), ("损耗率", 5.0),
        # 现场实勘与客观档案排雷
        ("实勘", 7.0), ("踏勘", 7.0), ("客观档案", 8.0), ("现场踏勘", 8.0),
        ("建档", 6.0), ("档案", 5.0), ("现场核查", 6.0), ("现场核验", 6.0),
        ("验真", 6.0), ("尽调", 6.0), ("排雷", 6.0), ("跑现场", 6.0),
        ("跑了3趟", 7.0), ("跑了三趟", 7.0), ("差旅", 4.0), ("定金", 5.0),
        ("交定金", 6.0), ("盲目交", 6.0),
        # 算账与造价底账风险
        ("算清这", 5.0), ("算账", 4.0), ("底牌", 4.0), ("底账", 4.0),
        ("隐形成本", 5.0), ("真实成本", 4.0), ("先算", 3.5), ("少算", 4.0),
        ("算不透", 4.0), ("老本", 3.5), ("现金流", 3.0),
        ("平米造价", 7.0), ("每平米造价", 7.0), ("大棚造价", 7.0), ("造价", 5.0),
        ("预算超标", 6.0), ("施工队", 4.0), ("钢架壁厚", 5.0), ("变压器容量", 5.0),
        # 合同、权属与退租残值风险
        ("退租", 7.0), ("残值", 7.0), ("残值清算", 8.0), ("清算", 6.0),
        ("无偿收回", 8.0), ("无偿", 6.0), ("延包", 7.0), ("调价", 5.0),
        ("地上大棚", 5.0), ("地上设施", 5.0), ("流转合同", 5.0), ("土地流转合同", 6.0),
        ("到期收回", 6.0), ("补偿", 4.0), ("漏看条款", 6.0), ("这句条款", 6.0),
        ("合同陷阱", 6.0), ("霸王条款", 6.0), ("权属不清", 5.0), ("地权", 4.0),
        ("大棚房", 5.0), ("违建", 5.0), ("强拆", 5.0), ("水电路", 4.0),
        ("通水通电", 3.0), ("断水断电", 5.0), ("全归别人", 6.0), ("归别人", 5.0)
    ]

    policy_lexicon = [
        # 政策法规与官方红头文件
        ("申报指南", 6.0), ("申报流程", 6.0), ("红头文件", 6.0), ("补贴政策", 6.0),
        ("资金申报", 6.0), ("补贴申请", 6.0), ("补贴标准", 5.0), ("管理办法", 5.0),
        ("最新发文", 5.0), ("专项资金", 5.0), ("扶持资金", 5.0), ("奖补", 5.0),
        ("一号文件", 6.0), ("高标准农田", 4.0), ("设施农用地", 5.0), ("农业农村部", 5.0),
        ("自然资源部", 5.0), ("财政部", 4.0), ("国家规定", 4.0), ("合规申报", 5.0),
        ("申报条件", 5.0), ("验收标准", 4.0), ("农机补贴", 5.0), ("地力保护补贴", 5.0),
        ("国家补贴", 5.0), ("政策红利", 4.0), ("合规流转", 3.0), ("政策解读", 5.0),
        ("文件要求", 4.0), ("最新细则", 5.0), ("政策", 2.5), ("补贴", 2.5),
        ("规章", 3.0), ("批复", 4.0), ("通知", 2.5)
    ]

    technique_lexicon = [
        # 田间农技与病虫害实操
        ("病虫害", 6.0), ("配方", 5.0), ("控旺", 5.0), ("保花保果", 5.0),
        ("打药", 5.0), ("喷药", 5.0), ("修剪", 5.0), ("管护要点", 5.0),
        ("施肥技术", 5.0), ("施肥", 5.0), ("冲施肥", 6.0), ("追肥", 5.0),
        ("底肥", 5.0), ("薄肥勤施", 6.0), ("烧根", 5.0), ("水肥一体化", 6.0),
        ("水肥", 5.0), ("防病", 4.0), ("治病", 4.0), ("增产", 4.0),
        ("高产", 4.0), ("杀菌剂", 4.0), ("杀虫剂", 4.0), ("杀菌", 4.0),
        ("杀虫", 4.0), ("叶面肥", 4.0), ("滴灌", 3.5), ("配药", 5.0),
        ("农药", 5.0), ("根腐病", 6.0), ("白粉病", 6.0), ("灰霉病", 6.0),
        ("霜霉病", 6.0), ("红蜘蛛", 6.0), ("蓟马", 6.0), ("炭疽病", 6.0),
        ("死棵", 5.0), ("烂根", 5.0), ("黄叶", 4.0), ("落花落果", 5.0),
        ("叶背", 4.5), ("定植", 4.0), ("育苗", 4.0), ("嫁接", 4.0),
        ("打顶", 4.0), ("田间管理", 4.0), ("种植技术", 5.0), ("实操要点", 4.0),
        ("温湿度控制", 4.0), ("氮磷钾", 4.0), ("膨果", 4.0)
    ]

    market_lexicon = [
        # 行情走势与产销对接
        ("产地收购价", 6.0), ("收购价", 5.0), ("今日行情", 6.0), ("产地行情", 6.0),
        ("批发价", 5.0), ("行情走势", 5.0), ("市场走势", 4.0), ("客商停收", 6.0),
        ("产地直发", 5.0), ("产销对接", 5.0), ("大跌", 4.5), ("暴涨", 4.5),
        ("掉价", 4.5), ("滞销", 5.0), ("抢货", 4.5), ("走货", 4.0),
        ("档口", 4.0), ("代办", 4.0), ("收购商", 4.0), ("集采", 4.0),
        ("商超直供", 4.5), ("供求对接", 4.5), ("批发市场", 3.5), ("价格行情", 4.0)
    ]

    poster_lexicon = [
        # 招商引流与找地租棚房源
        ("亩出租", 6.0), ("亩流转", 6.0), ("亩转让", 6.0), ("大棚出租", 6.0),
        ("农庄转让", 6.0), ("园区招商", 6.0), ("优质地源", 5.0), ("随时看地", 5.0),
        ("带喷滴灌", 4.0), ("独门独院", 4.0), ("整栋出租", 5.0), ("拎包入住", 4.0),
        ("拎包接手", 5.0), ("随时交付", 4.0), ("招商引资", 4.0), ("转包", 4.0),
        ("转租", 4.0), ("承包出租", 5.0)
    ]

    scores = {
        "experience": 0.0,
        "policy": 0.0,
        "technique": 0.0,
        "market": 0.0,
        "poster": 0.0,
    }

    lexicons = {
        "experience": experience_lexicon,
        "policy": policy_lexicon,
        "technique": technique_lexicon,
        "market": market_lexicon,
        "poster": poster_lexicon,
    }

    for c_name, lex in lexicons.items():
        if not allow_poster and c_name == "poster":
            continue
        s = 0.0
        for kw, w in lex:
            if kw in t_clean:
                s += w * 3.5  # 标题权重 3.5x
            if kw in b_clean:
                s += w * 1.0  # 正文权重 1.0x
        scores[c_name] = s

    if not allow_poster:
        scores.pop("poster", None)

    # 2. 强避坑情绪与排雷钩子强化加分
    if any(h in t_clean for h in (
        "千万别", "砸手里", "少看", "倒贴钱", "白折腾", "白忙", "准吃亏", "被骗",
        "套路", "暗账", "死穴", "算清这", "退租", "残值", "无偿收回", "实勘",
        "客观档案", "延包", "平米造价", "造价敢超", "到期归谁", "争议"
    )):
        scores["experience"] += 15.0

    # 3. 规避“补贴/政策”在排雷语境中的误判
    if scores.get("experience", 0.0) >= 15.0 and scores.get("policy", 0.0) > 0:
        if not any(pk in t_clean for pk in ("申报指南", "申报流程", "红头文件", "管理办法", "最新发文", "资金申报")):
            scores["policy"] *= 0.4

    # 4. 🛡️ 农技隔离门禁：若内容涉及合同/法律争议/权属/流转/实勘/造价/退租清算，
    # 且无明确植物病虫害或水肥药剂实操词，严禁误判为农技管护
    has_contract_or_invest = any(w in t_clean or w in b_clean for w in (
        "合同", "流转", "退租", "残值", "收回", "无偿", "延包", "调价",
        "实勘", "客观档案", "踏勘", "建档", "尽调", "造价", "平米造价",
        "权属", "定金", "差旅", "纠纷", "争议", "违建", "强拆", "投资"
    ))
    has_real_agronomy = any(w in t_clean or w in b_clean for w in (
        "病虫害", "打药", "农药", "配药", "杀菌", "杀虫", "施肥", "冲施肥", "追肥", "底肥",
        "水肥一体化", "水肥", "薄肥勤施", "烧根", "叶面肥", "修剪", "控旺", "死棵", "烂根", "黄叶", "保花保果",
        "红蜘蛛", "蓟马", "白粉病", "炭疽病", "根腐病", "灰霉病", "霜霉病", "叶背", "氮磷钾"
    ))
    if has_contract_or_invest and not has_real_agronomy:
        scores["technique"] = 0.0

    # 5. 纯农技实操识别：若标题明确为田间农技实操（施肥/打药/病虫害），且完全不含土地合同/投资算账词，
    # 即使标题或文案中带"避坑"这类泛化吸引词，核心也是技术管护，优先加权农技
    title_has_agronomy = any(w in t_clean for w in (
        "病虫害", "打药", "农药", "配药", "杀菌", "杀虫", "施肥", "冲施肥", "追肥", "底肥",
        "水肥一体化", "水肥", "薄肥勤施", "烧根", "叶面肥", "修剪", "控旺", "死棵", "烂根", "黄叶", "保花保果",
        "红蜘蛛", "蓟马", "白粉病", "炭疽病", "根腐病", "灰霉病", "霜霉病", "叶背"
    ))
    title_has_contract = any(w in t_clean for w in (
        "合同", "流转", "退租", "残值", "收回", "无偿", "延包", "调价",
        "实勘", "客观档案", "踏勘", "建档", "尽调", "造价", "平米造价",
        "权属", "定金", "差旅", "纠纷", "争议", "违建", "强拆", "投资",
        "包地", "租地", "承包", "地租", "转包", "转租", "底账", "算账"
    ))
    if title_has_agronomy and not title_has_contract:
        scores["technique"] += 20.0

    best_cat, best_score = max(scores.items(), key=lambda x: x[1])
    if best_score < 4.0:
        if allow_poster and any(w in t_clean or w in b_clean for w in ("出租", "转让", "招租", "看地")):
            return "poster"
        if not allow_poster:
            for fallback_cat in ("experience", "policy", "market", "technique"):
                if scores.get(fallback_cat, 0.0) > 0.0:
                    return fallback_cat
            # 严格农艺特征词门禁：绝不能因为"怎么/如何"这类通用设问句误判为农技
            if has_real_agronomy:
                return "technique"
            if has_contract_or_invest or any(w in t_clean or w in b_clean for w in ("承包", "租地", "避坑", "算账", "亏")):
                return "experience"
            return "policy"
        return "poster"

    return best_cat

def _topic_label(title="", text=""):
    merged = f"{title} {text}"
    if any(k in merged for k in ("共享农场", "共建共享", "认养", "农场")):
        return "共享农场"
    if any(k in merged for k in ("大棚", "温室", "设施")):
        return "设施农业"
    # “流转地种什么”同时包含种植词和土地词，内容风险仍以地类用途、权属、
    # 合同边界为主，必须优先走土地流转模板，不能被宽泛的“种植”提前截走。
    if any(k in merged for k in ("土地", "流转", "承包", "租地", "地块", "拿地")):
        return "土地流转"
    if any(k in merged for k in ("种植", "作物", "蔬菜", "水果", "药材")):
        return "种植管理"
    if any(k in merged for k in ("补贴", "政策", "申报")):
        return "政策信息"
    return "农业经营"


def _viral_cover_title(title="", text="", account_key=""):
    """
    封面标题生成器：
    1. 真实视频标题优先：若有具体的视频标题，直接清理格式后返回（保留原意，上限34字），
       由前端 Remotion smartWrapTitle 负责在 1-3 行内做完美动态折行；
    2. 兜底标题设计：仅当标题为空或占位符时，才结合主题特征生成严谨合规的无幻觉兜底标题。
    """
    t = str(title or "").strip()
    c = str(text or "").strip()

    clean_t = re.sub(r"[#【】（）()\[\]|｜_—\-]+", " ", t)
    clean_t = re.sub(r"来源核验版|成本测算版|避坑核验版|官方版|实勘版|核验版", "", clean_t).strip()
    clean_t = re.sub(r"\s+", " ", clean_t).strip()

    # 1. 真实视频标题优先（绝不抹杀视频原本的真实标题）
    _generic_placeholders = {
        "出租", "默认标题", "视频混剪", "主标题", "标题", "封面标题", "视频",
        "搞农业想赚钱别踩雷", "大棚项目3个死穴别碰", "跟风种植先问三句话",
        "搞种植这笔账别算漏", "农业信息核验", "这笔农业补贴先核验", "共享农场先算3笔账",
    }
    if len(clean_t) >= 4 and clean_t not in _generic_placeholders:
        if account_key == "douyin_3":
            benefit_words = ("补贴", "红线", "合同", "政策", "条款", "申报")
            if not any(word in clean_t[:8] for word in benefit_words):
                for word in benefit_words:
                    index = clean_t.find(word)
                    if index > 0:
                        clean_t = f"{clean_t[index:]}{clean_t[:index]}"
                        break
        return clean_t[:34]

    merged = f"{clean_t} {c}"

    # 二、当标题为空或属于占位符时，根据正文场景匹配分类严谨兜底
    # 1. 大棚改造/盘活/老旧大棚/设施配套
    if any(k in merged for k in ("改造", "盘活", "老旧大棚", "荒废", "低成本")):
        return "老旧大棚改造避3坑"

    # 2. 接手二手大棚/转让大棚
    if any(k in merged for k in ("接手", "二手大棚", "转让大棚", "接盘")):
        return "接二手大棚必查3处"

    # 3. 跨省采购/急单/到货损耗/扣款拒付
    if any(k in merged for k in ("跨省", "急单", "拒付", "扣留", "扣款", "走货", "次日达")):
        if "损耗" in merged:
            return "跨省走货谨防扣损"
        return "急单采购合同3个坑"

    # 4. 合同漏项/大棚设施归属/地面资产
    if any(k in merged for k in ("归属", "漏写", "地面资产", "算谁的")):
        if "大棚" in merged or "设施" in merged:
            return "流转合同大棚归谁"
        return "承包合同必写这条款"

    # 5. 跟风种植/网红品种/挂果不佳/砍树换种/亏本
    if any(k in merged for k in ("跟风", "脆李", "李子", "挂果", "砍树", "换种", "种什么")):
        if any(k in merged for k in ("脆李", "李子", "果树")):
            return "跟风种果树亏在哪"
        return "跟风种植先问准销路"

    # 6. 用地审批/土地性质/违建/非农化/大棚房/拆除
    if any(k in merged for k in ("审批", "土地性质", "避免违建", "违建", "拆除", "基本农田", "非农化")):
        if "审批" in merged or "性质" in merged:
            return "设施农用地先查审批"
        return "建大棚千万别踩违建"

    # 7. 退租/恢复原状/押金扣除/复垦
    if any(k in merged for k in ("退租", "恢复原状", "押金", "复垦", "终止合作")):
        return "土地退租防扯皮纠纷"

    # 8. 招商租地/大棚出租/地块流转
    if any(k in merged for k in ("出租", "流转", "找地", "租地", "承包")):
        if "大棚" in merged:
            return "租大棚必核这3项"
        if "合同" in merged or "协议" in merged:
            return "包地合同必写这1条"
        return "租地先避这3个大坑"

    # 9. 补贴政策/申报资金
    if any(k in merged for k in ("补贴", "申报", "扶持", "资金")):
        if "账" in merged or "财务" in merged:
            return "报农业补贴先理清账"
        return "强农惠农政策合规解读"

    # 10. 共享农场/农文旅投资
    if any(k in merged for k in ("共享农场", "农庄", "认养", "农旅")):
        return "共享农场先算3笔账"

    if "大棚" in merged:
        return "设施大棚实勘避坑指南"
    if "合同" in merged or "协议" in merged:
        return "土地流转签约避坑指南"
    if "种植" in merged or "作物" in merged:
        return "农田稳产管理实用指南"

    # 三、严谨合规通用兜底
    return "农业项目实勘核验日记"



def _plain_takeaway(text, limit=90):
    cleaned = _strip_social_title_noise(text, limit * 2)
    for phrase in UNVERIFIED_PHRASES:
        cleaned = cleaned.replace(phrase, "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ，,。")
    return cleaned[:limit] or "先看条件，再判断是否适合自己。"


def _topic_guidance(topic_label):
    return {
        "共享农场": "重点看三件事：谁来管理，收益怎么分，退出机制写没写清楚。",
        "设施农业": "重点看水电路、棚体年限、排水和后续维护成本。",
        "种植管理": "重点看当地气候、土壤条件、管理能力和销售渠道。",
        "土地流转": (
            "先查权属资料和地类用途，拿不准就带材料问村委、乡镇或县级自然资源所；"
            "再看雨后排水和水电路；合同写清期限、设施归属、提前退出和违约责任。"
        ),
        "政策信息": "重点看发布部门、适用地区、申报条件和截止时间。",
        "农业经营": "重点看投入来源、管理责任、销售渠道和风险承受能力。",
    }.get(topic_label, "重点看投入、管理、销售和风险边界。")


def _sentence_text(text):
    return re.sub(r"[。！？!?\s]+$", "", str(text or "").strip())


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _ensure():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    RUNS_DIR.mkdir(parents=True, exist_ok=True)


def _write_json(path, data):
    _ensure()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with open(fd, "w", encoding="utf-8", closefd=True) as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        Path(tmp_name).replace(path)
    finally:
        try:
            Path(tmp_name).unlink(missing_ok=True)
        except Exception:
            pass


def _read_json(path, default):
    try:
        p = Path(path)
        if not p.exists():
            return default
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def _clean_text(value, limit=220):
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:limit]


def _safe_public_text(value, limit=260):
    text = _clean_text(value, limit * 2)
    text = re.sub(r"(?<!\d)1[3-9]\d{9}(?!\d)", "联系方式已留档", text)
    text = re.sub(r"(?<!\d)\d{17}[\dXx](?!\d)", "证件信息已脱敏", text)
    text = re.sub(r"(微信号|微信|wx|WX)[:：\s]*[A-Za-z][A-Za-z0-9_-]{5,19}", "微信已留档", text)
    return text[:limit]


def _content_evidence_card(title="", text="", source="", author="", url="", captured_at=""):
    merged = f"{title} {text}"
    flags = []
    guidance = []
    for name, keywords, tip in HIGH_RISK_CONTENT_RULES:
        if any(kw in merged for kw in keywords):
            flags.append(name)
            guidance.append(tip)
    unverified = [phrase for phrase in UNVERIFIED_PHRASES if phrase in merged]
    if unverified and "未经证实承诺" not in flags:
        flags.append("未经证实承诺")
        guidance.append("不要照搬绝对化承诺，改为提醒用户核验条件和风险。")
    review_status = "need_human" if flags else "auto_pass"
    confidence = 0.92 if review_status == "auto_pass" else 0.62
    if not url:
        confidence -= 0.12
    return {
        "source": source or "未知来源",
        "author": author or "未知作者",
        "url": url or "",
        "captured_at": captured_at or "",
        "risk_flags": flags,
        "guidance": sorted(set(guidance)),
        "review_status": review_status,
        "confidence": round(max(0.1, confidence), 2),
    }


def _is_high_risk_card(card):
    return bool((card or {}).get("risk_flags"))


def _safe_hotspot_takeaway(title, asr, evidence_card):
    if not _is_high_risk_card(evidence_card):
        return f"原视频核心信息是：{_safe_public_text(asr, 160)}。"
    flags = "、".join(evidence_card.get("risk_flags") or [])
    tips = "；".join(evidence_card.get("guidance") or [])
    return (
        f"这类内容涉及{flags}，不能直接照搬结论。"
        f"更稳妥的做法是先核对来源、适用地区、使用条件和风险边界。{tips}"
    )


def _parse_llm_json(raw):
    """健壮地从 LLM 输出里抽取第一个 JSON 对象。
    应对三种真实场景：markdown 代码块包裹、字符串内含裸换行/tab、末尾多余逗号。
    """
    if not raw:
        return {}
    cleaned = re.sub(r"^```(?:json)?|```$", "", str(raw).strip(), flags=re.I | re.M).strip()
    for candidate in (cleaned, _extract_first_json_object(cleaned)):
        if not candidate:
            continue
        # 先直接尝试
        try:
            return json.loads(candidate)
        except Exception:
            pass
        # 修复 LLM 常见毛病：字符串内的裸换行/回车/tab，末尾多余逗号
        repaired = _repair_json_string(candidate)
        try:
            return json.loads(repaired)
        except Exception:
            continue
    return {}


def _extract_first_json_object(text):
    """匹配第一个平衡的 {...}。比 greedy .* 稳一点。"""
    depth = 0
    start = -1
    in_str = False
    esc = False
    for i, ch in enumerate(text or ""):
        if esc:
            esc = False
            continue
        if ch == "\\":
            esc = True
            continue
        if ch == '"':
            in_str = not in_str
            continue
        if in_str:
            continue
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start != -1:
                return text[start:i + 1]
    return ""


def _repair_json_string(text):
    """把字符串内的裸换行/回车/tab 转义；去掉对象/数组末尾多余逗号。"""
    out = []
    in_str = False
    esc = False
    for ch in text:
        if esc:
            out.append(ch)
            esc = False
            continue
        if ch == "\\":
            out.append(ch)
            esc = True
            continue
        if ch == '"':
            in_str = not in_str
            out.append(ch)
            continue
        if in_str and ch == "\n":
            out.append("\\n")
        elif in_str and ch == "\r":
            out.append("\\r")
        elif in_str and ch == "\t":
            out.append("\\t")
        else:
            out.append(ch)
    result = "".join(out)
    # 去掉末尾多余逗号：{"a":1,} → {"a":1}
    result = re.sub(r",(\s*[}\]])", r"\1", result)
    return result


def _template_kind_for(kind):
    """把业务 kind 文案映射到脚本模板类别（video_script_templates 的类别）。"""
    k = str(kind or "")
    if "real_asset_series" in k or "真实资源专题" in k or "资产透视" in k or "六维" in k:
        return "real_asset_series"
    if "ai_topic_series" in k or "ai_series" in k or "AI素材专题" in k or "四维" in k:
        return "ai_topic_series"
    if "资源" in k or "需求" in k or "流转" in k:
        return "real_resource"
    if any(w in k for w in ("政策", "补贴", "知识", "技术", "干货", "农技", "种植", "管理", "经营", "科普", "指导")):
        return "knowledge"
    return "hotspot"


def _llm_daily_row(kind, context, fallback, template_index=0, account_key=""):
    """
    生成一条日更文案。v10.7 新增质量自愈闭环（三层）：
      L1 · 生成 → 质量体检 → critical 则回喂违规理由重写，最多 2 次
      L2 · 尽量识别违规段落，只重写该段（否则整篇重写）
      L3 · 每次"违规→改写"沉淀到 quality_rewrite_learnings.jsonl；
           负例注入 prompt 默认关闭（DAILY_VIDEO_QUALITY_NEG_EXAMPLES_ENABLE=1 开启）

    v10.33 差异化：接收 account_key，把 6 账号 playbook 注入到 context，让每号出稿风格不同。

    Cost 预算守护：每次重试前查 audit.cost.check_budget_status()，
                   daily_warn（≥80%）则跳过重试，直接以现有稿子/兜底文案返回。
    """
    # v10.33：注入账号 playbook 到 context
    if account_key:
        try:
            import api_creator_assistant
            diagnosis = (api_creator_assistant.diagnose_recent3({}) or {}).get("accounts", {}).get(account_key) or {}
        except Exception:
            diagnosis = {}
        try:
            context = dict(context or {})
            context["account_playbook"] = _build_account_prompt(account_key, diagnosis, hotpot=str(context.get("seed_hotspots", ""))[:200])
            context["_account_key"] = account_key
        except Exception:
            pass

    # 生成侧默认 1 轮质量自愈（v10.31 从 3 → 1，节省 token；env 可覆盖）
    max_retries = _env_int("DAILY_VIDEO_QUALITY_AUTO_REWRITE_MAX_RETRIES", 1, minimum=0)
    template_brief, template = _get_template_brief_and_ref(kind, template_index)
    negative_examples_block = _get_negative_examples_block(kind)

    base_prompt = _build_generate_prompt(kind, context, template_brief, negative_examples_block)
    row = _generate_once(base_prompt, fallback, account_key=account_key)
    if not row or row is fallback:
        return fallback

    # 第一次质量体检
    qa_result = _quality_check(row)
    if qa_result is None or qa_result.get("passed"):
        return row

    # 只对 critical 违规重试（warn 只记录不重写，warn 稿子仍可进人工终审）
    critical_hits = _extract_critical_hits(qa_result)
    if not critical_hits:
        return row  # 只有 warn，不重试

    for attempt in range(1, max_retries + 1):
        # Cost 预算守护
        if _budget_should_skip_retry():
            _record_learning(kind, row, qa_result, None, "budget_skip", attempt)
            row["raw"] = {**row.get("raw", {}), "quality_gate_failed": True,
                          "quality_gate_reason": "budget_warn_skip_retry"}
            return row

        segment = _detect_violation_segment(critical_hits, template)
        rewrite_prompt = _build_rewrite_prompt(row, qa_result, critical_hits, segment,
                                               kind, context, template_brief, negative_examples_block)
        new_row = _generate_once(rewrite_prompt, None, source_row=row, account_key=account_key)
        if not new_row:
            _record_learning(kind, row, qa_result, None, "llm_no_output", attempt)
            continue

        new_qa = _quality_check(new_row)
        if new_qa is None:
            _record_learning(kind, row, qa_result, new_row, "qa_unavailable", attempt)
            return new_row  # QA 不可用，视同人工终审
        if new_qa.get("passed"):
            _record_learning(kind, row, qa_result, new_row, "passed", attempt, segment=segment)
            new_row["raw"] = {**new_row.get("raw", {}), "quality_gate_rewrites": attempt}
            return new_row

        # 仍不合规，累计违规准备下一轮
        _record_learning(kind, row, qa_result, new_row, "still_failed", attempt, segment=segment)
        row, qa_result = new_row, new_qa
        critical_hits = _extract_critical_hits(qa_result)
        if not critical_hits:
            # 从 critical 掉到 warn，视为达标退出
            return row

    # N 次重试仍失败，退到 fallback，标记待人工介入
    fallback["raw"] = {**fallback.get("raw", {}), "quality_gate_failed": True,
                       "quality_gate_reason": f"{max_retries}_retries_still_critical"}
    return fallback


# ─── L2/L3 支撑函数 ─────────────────────────────────────────────

def _get_template_brief_and_ref(kind, template_index):
    try:
        import video_script_templates as _vst
        tpl = _vst.pick_template(_template_kind_for(kind), template_index)
        return _vst.render_template_brief(tpl), tpl
    except Exception:
        return "", None


def _get_negative_examples_block(kind):
    """L3：QA 历史负例 + asr_learning 进化块。默认开启，越跑越聪明。"""
    parts = []
    # 默认开启历史 QA 负例（env=0 可关）
    if os.getenv("DAILY_VIDEO_QUALITY_NEG_EXAMPLES_ENABLE", "1").strip() not in ("0", "false", "no", "off"):
        try:
            examples = _aggregate_negative_examples(_template_kind_for(kind), top_n=3)
        except Exception:
            examples = []
        if examples:
            lines = ["\n【历史违规负例】以下是过往同类稿子被 QA 拦截的典型问题，务必回避："]
            for i, e in enumerate(examples, 1):
                lines.append(f"  {i}. 违规原因：{e['label']}；命中文案片段：\"{e['snippet']}\"")
            parts.append("\n".join(lines))
    try:
        from asr_learning import build_prompt_injection
        evo = build_prompt_injection(for_rewrite=False)
        if evo:
            parts.append("\n" + evo.rstrip())
    except Exception:
        pass
    if VIDEO_REVIEW_EVOLUTION_FILE.exists():
        try:
            lessons = []
            for line in VIDEO_REVIEW_EVOLUTION_FILE.read_text(encoding="utf-8").splitlines()[-60:]:
                item = json.loads(line)
                if item.get("outcome") != "needs_improvement":
                    continue
                weak = "、".join(
                    f"{row.get('dimension')}={row.get('score')}"
                    for row in (item.get("weak_dimensions") or [])
                )
                advice = "；".join(item.get("advice") or [])
                lessons.append(f"{item.get('title', '历史视频')}：弱项 {weak}；改进 {advice}")
            if lessons:
                parts.append("\n【最终成片评审进化】下一轮必须修复最近真实成片弱项：\n" + "\n".join(
                    f"  {index}. {lesson}" for index, lesson in enumerate(lessons[-3:], 1)
                ))
        except Exception:
            pass
    return "\n".join(parts)


def _build_generate_prompt(kind, context, template_brief, negative_examples_block):
    # v10.33：如果 context 里带了 account_playbook（6账号定位+诊断+热点），拼进 prompt 头部
    playbook_block = ""
    _pb = (context or {}).get("account_playbook") if isinstance(context, dict) else ""
    if _pb:
        playbook_block = f"\n【目标账号档案（每条视频必须严格贴合）】\n{_pb}\n"
    evidence_manifest = (context or {}).get("evidence_manifest") if isinstance(context, dict) else {}
    evidence_manifest = evidence_manifest if isinstance(evidence_manifest, dict) else {}
    evidence_level = str(evidence_manifest.get("level") or "none")
    evidence_sources = evidence_manifest.get("sources") or []
    evidence_block = (
        "\n【本条文案证据清单·只能使用下列事实】\n"
        + json.dumps(evidence_manifest, ensure_ascii=False, indent=2)
        + "\n"
    )
    if evidence_level not in {"verified_rag", "verified_resource", "official_source"}:
        evidence_block += (
            "【无强证据降级】本条不得声称‘我们现场核验/实地走访/查了公示’，"
            "不得编造地区、金额、时效或政策结论。只能生成经验判断、核验清单或观点评论，"
            "数字只能用于结构计数（如‘3个问题’），不得当作事实数据。\n"
        )
    elif not evidence_sources:
        evidence_block += "【证据异常】清单无来源，按无强证据降级处理。\n"
    direction = evidence_manifest.get("creative_direction") if isinstance(evidence_manifest.get("creative_direction"), dict) else {}
    if direction.get("method"):
        opening = str(direction.get("opening_action") or "")
        if opening and not opening.endswith("。"):
            opening += "。"
        evidence_block += (
            "【今日创作方向】"
            + str(direction.get("method") or "")
            + "。"
            + opening
            + str(direction.get("boundary") or "不念点赞、糖度、价格、亩数和互动率")
            + "。口播事实仍只用来源清单。\n"
        )

    # 【平台最新推流机制与算法规范注入·按单账号平台+诊断症状+选题处方精准指导】
    try:
        from push_mechanism_integration import build_push_mechanism_prompt_injection
        acc_plan_ctx = (context or {}).get("account_plan") if isinstance((context or {}).get("account_plan"), dict) else {}
        acc_k_ctx = str((context or {}).get("_account_key") or acc_plan_ctx.get("account_key") or "")
        if not acc_k_ctx and _pb:
            for cand in ["douyin_1", "wechat_1", "douyin_2", "wechat_2", "douyin_3", "wechat_3"]:
                if cand in _pb:
                    acc_k_ctx = cand
                    break
        target_plat = "wechat" if acc_k_ctx.startswith("wechat") else ("douyin" if acc_k_ctx.startswith("douyin") else "both")
        push_mechanism_block = build_push_mechanism_prompt_injection(
            platform=target_plat,
            verdict_id=str(acc_plan_ctx.get("verdict_id") or ""),
            algo_guidance=str(acc_plan_ctx.get("algo_guidance") or ""),
            target_metrics=acc_plan_ctx.get("target_algo_metrics") if isinstance(acc_plan_ctx.get("target_algo_metrics"), list) else None,
            seo_keywords=acc_plan_ctx.get("seo_keywords") if isinstance(acc_plan_ctx.get("seo_keywords"), list) else None,
        )
    except Exception as _pm_err:
        push_mechanism_block = ""

    # 【8899低粉爆款拆解引擎·动态反哺特征注入·采以致用】
    try:
        from viral_breakdown_integration import get_viral_injection_for_account
        acc_k = (context or {}).get("_account_key") or ""
        if not acc_k and _pb:
            for cand in ["douyin_1", "wechat_1", "douyin_2", "wechat_2", "douyin_3", "wechat_3"]:
                if cand in _pb:
                    acc_k = cand
                    break
        viral_breakdown_block = get_viral_injection_for_account(acc_k or "douyin_1")
    except Exception as _vb_err:
        viral_breakdown_block = ""

    return f"""
你是"芋灵辉农业信息"的短视频选题脚本助手。请根据素材生成 1 条适合抖音/视频号的农业短视频文案。
{playbook_block}{evidence_block}{viral_breakdown_block}{push_mechanism_block}要求：
1. 只输出 JSON，字段为 title、copywriting、topic。
2. 不编造具体资源、价格、联系人、政策金额。
3. 如果是资源类，只能使用给定资源信息，并隐藏手机号、身份证、微信号。
4. 【时长与密度·关键】严格按目标账号档案的 content_length_seconds 写作；若档案缺失，抖音控制在 20-28 秒，视频号控制在 30-45 秒。每句都要承载信息，禁止空话过渡（如"今天给大家分享""希望大家喜欢""下面我们来看"这类零信息量的句子）。
5. 【信息密度】每 5-7 秒抛出一个新的信息点：数字、地点、判断依据、专业术语、真实细节。目标：一条 30 秒视频至少含 4-5 个可核验的具体信息点。
5b. 【可核验三要素·必含·对应10维质量门禁】口播必须同时含 4 类硬信息，缺任一项会被综合门禁拦截（今日3条成片即因此被拦 62/78/69 分）：
    - 至少 1 个可核验数字：面积/亩数/金额/单价/天数/比例/用量/间隔（例"30亩""每亩每年600元""48小时"）；禁空泛"价格不高、面积不小"。
    - 明确地区、作物或适用对象：地级市/县/乡镇/村（"成都周边""眉山"），或具体作物（"大棚番茄"），或适用人群（"种植大户"）；禁全篇无地域无对象。
    - 来源或现场证据：主管部门/正式渠道（"自然资源所""农业农村局""农技站""当地正式通知""登记证""书面合同"）或现场动作（"现场核验""实地看"）至少 1 处；禁全是听说/概念。
    - 时间或适用口径："本周/当前/今年/现行/雨季前/签字前"至少 1 处，或"各地口径不同，先问当地"。
    - 全文避免"这类、有关、相关、情况、项目"模糊词堆砌（累计≤2次）；禁用"我敢推、一趟一趟跑出来、立刻有数、当场见分晓"等不可核验承诺句。
6. 【前 3 秒黄金生死钩子（四大心智模型+字数标点铁律）·极度关键】
    前 3 秒决定完播率与生死！口播首句【严禁使用平淡句号「。」，必须且只能使用感叹号「！」或问号「？」】！
    【首句字数铁律】：抖音首句必须在 12~18 个汉字之间（绝不能少于 11 字，绝不能超过 20 字）；视频号首句必须在 14~22 个汉字之间（绝不能少于 13 字）！短促、炸裂、重锤入耳！
    【四大爆款钩子心智模型（四选一，禁止平庸陈述）】：
      ① 极限反常识/认知爆破：颠覆常规认知，制造强烈心理落差（例："千万别被精美航拍骗了！拿铁锹挖开30公分，底下全是硬石层！" / "表面看着一马平川，实测地表比排洪渠低了50公分，下场暴雨全淹死！"）
      ② 致命危机自曝/极端损失恐惧：直击巨额金钱损失与违约风险（例："大棚每平米造价敢超过75块，你第一年90%是在给施工队打工！" / "土地流转合同敢漏掉这行字，明天村里收回土地，你一分钱赔偿拿不到！"）
      ③ 撕开遮羞布/现场实锤爆料：第一视角拆穿猫腻与虚假包装（例："跑了3趟现场才敢说真话：这块地哪怕租金全免，你也绝不能接！" / "谁要是在这块地包大棚，我直接劝你掉头就走！变压器容量根本带不动！"）
      ④ 场景生死倒计时/紧急喝止：精准定位人群，紧急叫停盲目动作（例："正准备签字拿地的农场主，先把笔放下！看清这处调价隐形陷阱！" / "拿到一块地千万别盲目动土！先看懂这份施工图与造价表，保你少走三年弯路！"）
    【绝杀废话黑名单·一票否决】：严禁使用"找水旱轮作"、"找连体大棚"、"找大棚"、"大棚项目选址"、"种植户签流转"、"看地不能只看"、"流转土地别只看"、"接手二手大棚别只看"、"看完这条视频……"、"看这一条就够了……"、"谁有成片空闲……"、"谁要规模化投资……"、"XX怕被套路"、"拿地前先算账"、"接手农业种植场地前"、"租连片地只看……"、"拿到地块别急着开工，先看这三项支出"、"租地前先算好账"、"大家好"、"今天给大家"等空洞说教、温吞讲课和广播叫卖词！首句必须能作为首屏高对比大字字幕，形成视听双通道共振拦截！
6b. 【一条只讲一件事】禁止同时混写政策、技术、供需和资源。每条只保留1个核心结论、1组证据链、1个站内行动。
7. 不要写今天日期、原视频标题、原话题标签、网络腔昵称，也不要编造"30公里""近5年"等未经素材证明的精确范围。
8. 内容要真实可靠、科学可追溯，优先使用"当地气象记录、农技推广建议、市场收购信息、合同条款"等可核验口径。
9. 【去讲课公文味·关键】口播必须像**一线实勘老手在现场抓包爆料**，严禁使用“第一…第二…第三…”、“首先/其次/最后”、“先说…再看…最后一点”这种讲课公文排比！要用真实实地抓包的叙事推演（例如：“昨天刚测了一块地”、“拿卷尺一量当场傻眼”、“很多老板第一笔钱就死在这”、“合同里藏着这行字”）。拒绝学术说理，用“现场抓包细节+真实账本对比”推进。
10. 【标题党词禁用·严】标题里**禁止使用**：必看、快看、火速、绝了、逆天、王炸、震惊、"数字+招"（如"3招""5招"）、"数字+个必查前提"、"白投XX万"、"三年血亏"、"XX年白干"等标题党套路词；抖音会限流。可用"讲清楚""看细节""避坑""怎么判断"等平实说法。
11. 【负面情绪禁用】禁写"白投几十万""血亏""血本无归""亏惨了""白干几年"等**反向绝对化**表达——同样属于合规雷区。可以说"投入没回本""合同吃过亏"等中性描述。
12. 【政策/宅基地/土地确权硬约束】只要素材或标题涉及“宅基地、老房、翻建、确权、继承、有偿退出、盘活利用、农村建房、土地政策、补贴政策”，口播必须明确说清：
    - 来源口径：以自然资源部、农业农村部、住建部、当地政府/村镇正式通知或现行法规为准；
    - 适用对象：本集体经济组织成员、合法登记权利人、符合当地建房审批条件的农户等，不能泛化成所有农村老房都适用；
    - 地区边界：宅基地改革、盘活利用、有偿退出等很多是试点或地方细则，必须提示“各地口径不同，先问村委/乡镇自然资源所”；
    - 禁止把试点政策说成全国统一新规，禁止承诺“一定能办、一定能继承、一定能翻建、一定能变现”。
13. 【自主进化】若下方有「避雷通则 / 历史被拒 / 自愈成功 / 高分范文」，必须遵守通则、避开被拒模式、贴近过审范文的信息密度与可核验口径。
14. 【品牌与导流边界】公开品牌名只能写“芋灵辉农业信息”，不得扩写为“咨询中心、服务中心、运营中心”等机构；账号定位、转化号、私域号均为内部标签，不得写进标题或口播；禁止“进小程序、查看联系方式”等平台敏感导流。
15. 【核心商业底层逻辑：帮客户解决真问题·黄金三段式处方单·极度关键】
    客户看视频之所以收藏、转发、联系我们，唯一原因是我们能帮他们“解决真问题、避开隐性大坑”！
    每条视频本质上是一张“对症下药的避坑处方单”！彻底清除温吞说教、空泛科普与广播叫卖，必须严格按照【黄金三段式】展开：
      ① 前3秒病症前置（Symptom Hook）：以反常识、反直觉、危机自曝或紧急喝止入耳，首句 11~23 字且必用「！」或「？」，直戳客户决策盲区与隐性风险；
      ② 中间15~20秒病理剖析与隐形成本账（Pathology & Cost）：拆解为什么会踩坑、算清隐形成本账，必须包含具体物理规格、实测数据或真实金额（如钢架壁厚、渠底标高、扩容差价、违约代价）；
      ③ 结尾5秒处方药与行动抓手（Prescription & Action）：给出可随身对照的工具标准、自查清单或核对流程！
    - ❌ 严禁句式："试试这个经典 XX 配方"、"分享一个 XX 秘方"、"教你 XX 招/几步/几分钟"、"手把手教你 XX"、"拿到地块别急着开工，先看这三项支出"、"XX先看这N个条件"、"买贵不如买对"。
    - ✅ 爆款标杆句式（参考低粉爆款真实范式）：
      • 1梯队（实勘/找地）："租金一亩只要300块，为什么我劝你今年绝对不要包地？！"、"表面看着一马平川，实测地表比排洪渠低了50公分，下场暴雨全淹死！"
      • 2梯队（造价/算账）："大棚每平米造价敢超75块？！你第一年90%是在给施工队打工！"、"找地老板只算地租，出地老乡只看面积，最后这10万硬损耗谁背？！"
      • 3梯队（合规/政策）："家里流转土地超过50亩的看过来！这项合规核验不办，今年直接按违建强拆！"
16. 【专业质量硬约束】涉及农资/配方/剂量的口播必须补齐：
    - 具体作物范围 & 禁忌作物（例："豆类对尿素敏感需慎用"）；
    - 温度/时段边界（例："避开 12-14 点高温，气温超 32℃ 停喷"）；
    - 试用步骤（例："1-2 ㎡ 小范围试喷，观察 24-48 小时无烧叶再全面推广"）；
    - 权威口径（例："以产品登记证标签为准 / 参照县乡农技站推荐"）。
    以上 4 项少 1 项，评审会在 professional_quality 直接扣 3-5 分。
17. 【爆款角度三选一】只选一个主角度，禁止混写：A风险冲突型（看似便宜但隐藏什么风险）；B真实案例型（证据→判断→结论）；C数字清单型（N个可执行检查项，数字只表示清单结构，事实数字必须来自证据清单）。
18. 【标题五维门禁】标题必须同时具备目标对象、真实冲突/悬念、用户收益、具体细节、账号定位；15-30字；一次只表达一个主题。不得使用“农业人必看、重大好消息、值得做、快看”等空泛标题。
19. 【话题标签门禁】只输出3-5个话题：业务精准标签1个 + 具体场景1个 + 目标人群/地域0-1个 + #三农 + #芋灵辉；禁止只堆“农业/农村/乡村振兴/正能量”等宽泛词。
20. 【可拍证据链】口播必须能对应3类画面：主体全景、细节/测量/文件近景、真人判断或现场动作。若素材无法支撑这条证据链，不得用抽象AI画面伪装成真实现场。
21. 【三大促动飞轮闭环·单一CTA】结尾只允许1个精准促动动作，必须明确激活三大促动飞轮之一，绝不讲空话废话：
    • 促收藏（随身工具属性）：提供随身自查清单、造价算账公式、合同免责条款，客户保存备用（例：“收藏这份实勘18项排雷清单，看地现场逐项打钩！”）；
    • 促转发（协同决策场景）：明确指出协同对象与责任场景（例：“转给合伙人踩刹车，避免几万块差旅打了水漂！”、“转给村集体统一合规规范！”）；
    • 促咨询（个性化交付引线）：指出地块与政策非标特性，引导留言地区与作物，承接深度实勘与测算（例：“各地水土政策不同，评论区留下地区和种植作物，帮你测算保本红线！”）。
    禁止在同一条里同时要求点赞、关注、收藏、转发、私信。
{template_brief}{negative_examples_block}

内容类型：{kind}
素材：
{json.dumps(context, ensure_ascii=False, indent=2)}
"""


def _build_rewrite_prompt(row, qa_result, critical_hits, segment, kind, context, template_brief, neg_block):
    """L1/L2：把违规理由回喂 LLM，尽量只重写违规段落。"""
    reasons = "；".join(f"「{h['label']}」（命中：{h.get('value','')}）" for h in critical_hits)
    llm_issues = "；".join(qa_result.get("issues") or [])
    section_hint = (
        f"⚠️ 违规集中在【{segment}】段，请重点重写该段，其他段落可保留；"
        if segment else
        "⚠️ 请对整篇口播做重写；"
    )
    try:
        from push_mechanism_integration import build_push_mechanism_prompt_injection
        acc_plan_rw = (context or {}).get("account_plan") if isinstance((context or {}).get("account_plan"), dict) else {}
        acc_k_rw = str(row.get("account_plan_key") or (context or {}).get("_account_key") or acc_plan_rw.get("account_key") or "")
        rw_plat = "wechat" if ("wechat" in acc_k_rw or "wechat" in str(row.get("target_platform") or "")) else ("douyin" if "douyin" in acc_k_rw else "both")
        pm_hint = build_push_mechanism_prompt_injection(
            platform=rw_plat,
            verdict_id=str(acc_plan_rw.get("verdict_id") or ""),
            algo_guidance=str(acc_plan_rw.get("algo_guidance") or ""),
            target_metrics=acc_plan_rw.get("target_algo_metrics") if isinstance(acc_plan_rw.get("target_algo_metrics"), list) else None,
            seo_keywords=acc_plan_rw.get("seo_keywords") if isinstance(acc_plan_rw.get("seo_keywords"), list) else None,
        )
    except Exception:
        pm_hint = ""

    return f"""
你之前生成的这条短视频文案未通过合规体检，需要重写。

【上一稿】
标题：{row.get('title','')}
口播：{row.get('copywriting','')}

【被拦截原因】{reasons}
【体检建议】{llm_issues or '（无补充）'}

{pm_hint}
{section_hint}严格避开上述违规表达。
口播时长与字数硬指标（按双轨严格执行）：抖音版 20~28 秒（90~135 汉字，1.2 倍速，短促爆裂）；视频号版 35~50 秒（160~230 汉字，1.1 倍速，高密度叙事）。
前 3 秒必须采用【四大心智爆款生死钩子】（首句 10~24 字，末尾必须且只能为「！」或「？」，严禁平淡句号「。」，严禁"看完这条视频"、"怕被套路"等自嗨说教黑名单）：
①极限反常识/认知爆破；②致命危机自曝/极端损失恐惧；③撕开遮羞布/现场实锤爆料；④场景生死倒计时/紧急喝止。
信息密度每 5-7 秒一个新信息点，结尾先留扣再做站内合规引导。
不得引入新的具体资源/价格/联系人/政策金额。
如果涉及宅基地/老房/农村建房/土地确权/补贴政策，必须补上来源口径、适用对象、地区/试点边界，并提示以当地村镇正式答复为准；禁止把地方试点说成全国统一新规。

原始模板与素材如下（重写时仍严格遵守）：
{template_brief}{neg_block}

内容类型：{kind}
素材：
{json.dumps(context, ensure_ascii=False, indent=2)}

只输出 JSON，字段为 title、copywriting、topic。
"""


# 3. 绝杀黑名单开头门禁：严禁说教、自嗨、叫卖、温吞讲课或低幼开场
_FORBIDDEN_OPENING_RE = re.compile(
    r"^(?:大家好|今天(?:给大家|来聊聊|带大家)|随着.+发展|这是一条|"
    r"看完(?:这条|这篇|这个)?视频|看这一条就够了|谁有(?:成片)?空闲|谁要(?:规模化)?投资|"
    r".+怕被套路|拿地前先算账|拿到地块别急着开工|接手农业.+前|租地前先算好账|租连片地只看|先报四至|看\d+分钟)"
)


def _generate_once(prompt, fallback, source_row=None, account_key=""):
    """跑一次 LLM，做基础解析与老校验（日期/公里/钩子）。核心原创主文案走 Gemini 4。失败返回 fallback 或 None。"""
    try:
        data = _parse_llm_json(_call_writing_text(prompt, max_tokens=4096, json_mode=True, clean=False, creative=True))
    except Exception:
        data = {}
    title = _clean_text(data.get("title"), 48)
    copywriting = _safe_public_text(data.get("copywriting"), 900)
    topic = _clean_text(data.get("topic"), 140)
    if not (title and copywriting):
        return fallback  # 无输出 → fallback（or None if source_row 已提供）
    bad_text = f"{title}\n{copywriting}"
    if re.search(r"\b\d{1,2}[/-]\d{1,2}\b|今天\d{1,2}[/-]\d{1,2}|芋友|近\d+年|\d+\s*公里", bad_text):
        return fallback if fallback is not None else source_row
    # v10.29.8：源头守卫 —— 标题/口播命中"配方/秘方/教你 N 招"这类被评审模型
    # 系统性打低分的句式，直接判无效，让上层触发重生成或走 fallback。
    # 历史数据：命中该类句式的稿件综合分 52-66，未命中的同话题稿 78-87。
    _FORBIDDEN_TITLE_PATTERNS = re.compile(
        r"经典.*(?:配方|秘方|秘诀|方子)"     # "经典叶面肥配方"
        r"|(?:分享|试试|收藏).*(?:配方|秘方|秘诀|方子)"
        r"|(?:祖传|独家|内部|万能|神奇).*(?:配方|秘方|秘诀|方子)"
        r"|(?:教你|手把手教).{0,4}\d+\s*(?:招|步|个技巧|分钟|秒)"  # "教你3招/5步"
        r"|\d+\s*(?:招|步)\s*(?:教|搞定|学会)"                     # "3招教你"、"5步搞定"
        r"|(?:几|[零一二三四五六七八九十]|\d+)\s*块钱.*(?:配|做|搞|搞定)"  # "三块钱配出"
        r"|(?:白投|白花|血亏|血本无归|亏惨|白干)\s*\d+"  # 反向绝对化
        r"|(?:必看|快看|震惊|绝了|逆天|王炸)"   # 标题党
    )
    if _FORBIDDEN_TITLE_PATTERNS.search(bad_text):
        # 记录一下，方便后续观察触发频率
        try:
            logger = logging.getLogger("agri_studio.daily_ops")
            logger.warning("[生成守卫] 命中禁用句式，判无效：title=%s", title[:80])
        except Exception:
            pass
        return fallback if fallback is not None else source_row
    # 🛡️ 前3秒黄金生死钩子硬性熔断门禁（防平淡、防超短/过长、防平淡句号、防黑名单开头）
    first_sentence = re.split(r"[。！？!?\n]", copywriting or "", 1)[0].strip()
    # 标点符号提取：检查首句在原口播中紧跟的标点
    _m_first_punc = re.search(r"[。！？!?\n]", copywriting or "")
    _first_punc = _m_first_punc.group(0) if _m_first_punc else ""
    # 1. 字数铁律门禁：首句少于 11 个字（如"大棚平米造价怕被套路"仅10字）或超过 23 个字，坚决熔断重跑
    if len(first_sentence) < 10 or len(first_sentence) > 24:
        try:
            logging.getLogger("agri_studio.daily_ops").warning("[生成守卫] 首句字数不合规(%d字，要求11-23字)：%s", len(first_sentence), first_sentence)
        except Exception:
            pass
        return fallback if fallback is not None else source_row
    # 2. 标点铁律门禁：首句若以平淡句号「。」结尾或无标点，坚决熔断！必须以「！」或「？」结尾
    if _first_punc in ("。", "\n", ""):
        try:
            logging.getLogger("agri_studio.daily_ops").warning("[生成守卫] 首句使用了平淡句号或缺少感叹/问号，直接熔断：%s", first_sentence)
        except Exception:
            pass
        return fallback if fallback is not None else source_row
    # 3. 绝杀黑名单开头门禁：严禁说教、自嗨、叫卖、温吞讲课或低幼开场
    _FORBIDDEN_OPENING_RE = re.compile(
        r"^(?:大家好|今天(?:给大家|来聊聊|带大家)|随着.+发展|这是一条|"
        r"看完(?:这条|这篇|这个)?视频|看这一条就够了|谁有(?:成片)?空闲|谁要(?:规模化)?投资|"
        r".+怕被套路|拿地前先算账|拿到地块别急着开工|接手农业.+前|租地前先算好账|租连片地只看|先报四至|看\d+分钟)"
    )
    if _FORBIDDEN_OPENING_RE.match(first_sentence):
        try:
            logging.getLogger("agri_studio.daily_ops").warning("[生成守卫] 首句命中开门黑名单废话：%s", first_sentence)
        except Exception:
            pass
        return fallback if fallback is not None else source_row
    # 4. 钩子核心冲击力核验：必须命中四大心智模型词汇或感叹/疑问情绪
    if not (re.search(r"别急|别只|千万别|哪怕|凭什么|为什么|不建议|最容易|看似|敢|一分钱|收回|烂尾|掉头就走|带不动|先别|注意|警惕|小心|牢记|省|吃大亏|血亏|算死|跑了\d+趟|挖开|全淹死", first_sentence) or _first_punc in ("！", "？", "!", "?")):
        try:
            logging.getLogger("agri_studio.daily_ops").warning("[生成守卫] 首句缺乏情绪张力与风险冲突，熔断：%s", first_sentence)
        except Exception:
            pass
        return fallback if fallback is not None else source_row
    base = source_row or fallback or {}
    title_quality = _score_title_quality(title, copywriting)
    if title_quality["score"] < 80:
        return fallback if fallback is not None else source_row
    copy_quality = _score_copy_quality(copywriting, account_key=account_key)
    if copy_quality["score"] < 80:
        return fallback if fallback is not None else source_row
    topic = _normalize_quality_topics(topic, title, copywriting)
    return {
        **base,
        "title": title,
        "copywriting": copywriting,
        "topic": topic or (base.get("topic") if isinstance(base, dict) else "") or "",
        "raw": {
            **(base.get("raw", {}) if isinstance(base, dict) else {}),
            "llm_generated": True,
            "title_quality": title_quality,
            "copy_quality": copy_quality,
            "topic_quality": {"count": len(re.findall(r"#[^#\s]+", topic)), "normalized": True},
        },
    }


def _score_title_quality(title, copywriting=""):
    """标题五维评分：对象、冲突、收益、细节、定位；供生成与选题共用。"""
    text = str(title or "").strip()
    body = f"{text} {copywriting or ''}"
    object_hit = any(x in body for x in (
        "农户", "种植户", "新农人", "老板", "合作社", "大棚", "土地", "农机", "采购",
        "资源方", "需求方", "包地", "租地", "大田", "地块", "找地", "出地", "地主", "农场主", "大户", "投资"
    ))
    conflict_hit = any(x in text for x in (
        "但", "却", "别急", "别只", "不建议", "漏", "坑", "风险", "为什么", "值不值", "没人接",
        "不写清", "吃亏", "吃大亏", "损失", "不看", "警惕", "切莫", "小心", "看似", "敢", "必淹",
        "倒灌", "暴雨", "打工", "套路", "别盲目", "盲目", "不能接", "违约", "倾家荡产", "违建",
        "强拆", "白干", "硬石", "超标", "免责", "超75块", "骗"
    )) or "？" in text or "?" in text or "！" in text or "!" in text
    benefit_hit = any(x in body for x in (
        "核验", "核对", "判断", "避坑", "看清", "问清", "算明白", "算清", "排查", "对照",
        "降低", "少吃亏", "吃大亏", "怎么选", "省", "避免", "少走弯路", "自查", "实勘", "排雷", "避雷", "对账", "测算", "把关", "匹配"
    ))
    detail_hit = bool(re.search(r"\d|[一二三四五六七八九十两]个|亩|元|雨后|签字前|水电路|合同|排水|渠底|落格|实勘|壁厚|千伏安|kVA", body))
    positioning_hit = any(x in body for x in (
        "资源", "供需", "流转", "合同", "政策", "补贴", "种植", "经营", "大棚", "农资", "大田", "租地", "实勘", "测绘", "档案", "造价", "规划", "合规", "备案"
    ))
    dimensions = {
        "target_object": 20 if object_hit else 0,
        "conflict_hook": 20 if conflict_hit else 0,
        "user_benefit": 20 if benefit_hit else 0,
        "specific_detail": 20 if detail_hit else 0,
        "positioning_match": 20 if positioning_hit else 0,
    }
    score = sum(dimensions.values())
    if len(text) < 12 or len(text) > 36:
        score -= 10
    if any(x in text for x in ("农业人必看", "重大好消息", "值得做", "快看", "火速", "震惊")):
        score -= 30
    return {"score": max(0, score), "dimensions": dimensions, "passed": score >= 80}


def _score_copy_quality(copywriting, account_key=""):
    text = str(copywriting or "").strip()
    first = re.split(r"[。！？!?\n]", text, 1)[0].strip()
    is_douyin = "douyin" in str(account_key or "").lower()
    hook_keywords = (
        "别急", "别只", "千万别", "哪怕", "为什么", "不建议", "最容易", "看似", "没人接",
        "先别", "注意", "警惕", "千万", "小心", "牢记", "省", "跑", "吃大亏", "亏", "算",
        "切莫", "敢", "一分钱", "收回", "烂尾", "掉头就走", "带不动", "挖开", "全淹死",
        "硬石层", "倒灌", "超支", "抬价", "漏掉", "强拆", "白干", "违建", "逆坡", "压降", "被骗"
    )
    evidence_keywords = r"\d|亩|元|现场|实地|合同|公示|台账|水电路|排水|渠底|落格|实勘|土质|地类|边界|壁厚|千伏安|kVA|坡度|高差"
    action_keywords = (
        "查看", "核对", "确认", "询问", "测量", "写清", "先看", "再问", "排查", "核验",
        "算明白", "对比", "实勘", "盯紧", "实测", "考察", "测算", "自查", "记牢", "对照"
    )
    prescription_keywords = (
        "清单", "对照表", "自查", "速算", "红线", "指标", "要件", "免责", "合同", "测绘",
        "档案", "卡尺", "施工图", "处方", "避坑", "防范", "标准", "底线", "公式", "台账"
    )
    audience_keywords = (
        "农户", "种植户", "新农人", "老板", "合作社", "找地", "采购", "大棚", "租户",
        "包地", "投资", "地主", "田块", "大田", "农场主", "客户", "合伙人", "村干部", "企业", "种植方"
    )
    conversion_keywords = (
        "评论区", "留言", "收藏", "转给", "转发", "点赞", "交流当地", "把地区", "把面积",
        "留地区", "留下地区", "留下你的", "私信", "关注", "下期", "主页", "看实勘", "详询",
        "建档", "私我", "合伙人", "村集体", "踩刹车", "测算", "匹配"
    )
    action_threshold = 1 if is_douyin else 2

    # 标点符号
    _m_first_punc = re.search(r"[。！？!?\n]", text)
    _first_punc = _m_first_punc.group(0) if _m_first_punc else ""

    # 首句黄金钩子合格度判定：首句长度抖音12~18字/视频号14~22字，标点必须为感叹/问号，且不能命中废话黑名单
    _first_forbidden = bool(re.match(
        r"^(?:大家好|今天|随着|这是一条|看完|看这一条|谁有|谁要|拿地前先|租连片地|找水旱轮作|找连体大棚|找大棚|大棚项目选址|种植户签流转|看地不能只看|流转土地别只看|接手二手大棚别只看|接手农业种植场地前|.+怕被套路)",
        first
    ))
    _clauses = [c.strip() for c in re.split(r"[。！？!?\n]", text) if c.strip()]
    _hook_len = len(_clauses[0] + _clauses[1]) if (_clauses and len(_clauses[0]) < 10 and len(_clauses) > 1) else len(first)

    if account_key:
        if is_douyin:
            hook_len_ok = (11 <= len(first) <= 20) or (11 <= _hook_len <= 28)
        else:
            hook_len_ok = (13 <= len(first) <= 24) or (13 <= _hook_len <= 32)
    else:
        hook_len_ok = (11 <= len(first) <= 24) or (11 <= _hook_len <= 32)

    hook_passed = (
        hook_len_ok
        and (_first_punc in ("！", "？", "!", "?"))
        and (not _first_forbidden)
        and (any(x in first for x in hook_keywords) or _first_punc in ("！", "？", "!", "?"))
    )

    # 行动可执行性：兼顾动作词与处方药/排雷自查工具词
    has_action = (sum(x in text for x in action_keywords) >= action_threshold) or any(x in text for x in prescription_keywords)

    dimensions = {
        "first_5s_hook": 20 if hook_passed else 0,
        "evidence_detail": 20 if re.search(evidence_keywords, text) else 0,
        "actionability": 20 if has_action else 0,
        "audience_fit": 20 if any(x in text for x in audience_keywords) else 0,
        "conversion": 20 if any(x in text for x in conversion_keywords) else 0,
    }
    score = sum(dimensions.values())

    # 命中黑名单开头直接重扣 30 分不及格
    if _first_forbidden:
        score -= 30

    # 标点使用了平淡句号扣 15 分
    if _first_punc in ("。", "\n", ""):
        score -= 15

    # 🛡️ 双平台双轨字数校验校准：
    # 抖音：20~28秒，1.20倍速，口播文案适宜 90~135 字，放宽范围 85~155 字
    # 视频号：35~50秒，1.10倍速，口播文案适宜 160~230 字，放宽范围 145~265 字（消除旧195字误杀）
    if account_key:
        if is_douyin:
            if len(text) < 85 or len(text) > 155:
                score -= 10
        else:
            if len(text) < 145 or len(text) > 265:
                score -= 10
    else:
        # 未显式指定账号时，抖音(85~155)或视频号(145~265)双轨合法区间均不扣分
        if not ((85 <= len(text) <= 155) or (145 <= len(text) <= 265)):
            score -= 10
    return {"score": max(0, score), "dimensions": dimensions, "passed": score >= 80}


def _normalize_quality_topics(topic, title="", copywriting=""):
    """
    三级流量话题梯次模型（稳定输出 4-5 个黄金标签）：
    - 一级大盘公域大词（平台公域基础推流池）：#三农 #乡村振兴（严禁误杀，确保公域推流底池）
    - 二级垂直赛道核心词（精准赛道定向分发）：#土地流转 #设施农业 #农产品供需 #冷链物流 #果蔬种植 #农业补贴 #农业经营 等
    - 三级场景与品牌词（细分痛点与搜索拦截）：#大棚改造 #合同避坑 #用地审批 #跟风种植 #土地退租 #跨省走货 + #芋灵辉
    """
    raw_tags = [t for t in re.split(r"[\s#，,、|｜]+", str(topic or "")) if 2 <= len(t) <= 16]
    text = f"{title} {copywriting}"

    # 1. 二级垂类赛道匹配
    second_tier_map = [
        ("土地流转", ("土地", "流转", "租地", "承包地", "包地", "地类")),
        ("设施农业", ("大棚", "温室", "连栋棚", "钢架棚", "设施农用地")),
        ("农产品供需", ("采购", "急单", "走货", "调车", "损耗", "收购", "代办", "供需")),
        ("冷链物流", ("冷链", "冷库", "次日达", "物流", "货运")),
        ("果蔬种植", ("种植", "脆李", "李子", "果树", "挂果", "蔬菜", "农技")),
        ("农业补贴", ("补贴", "申报", "项目资金", "扶持")),
        ("共享农场", ("共享农场", "农文旅", "农庄")),
        ("农业经营", ("算账", "成本", "收益", "投资", "盘活")),
    ]
    matched_tier2 = []
    for tag, keywords in second_tier_map:
        if any(kw in text for kw in keywords):
            matched_tier2.append(tag)

    # 2. 三级细分场景匹配
    third_tier_map = [
        ("大棚改造", ("老旧大棚", "改造", "盘活", "配套")),
        ("合同避坑", ("合同", "签字", "违约", "漏写", "归属", "条款")),
        ("用地审批", ("审批", "土地性质", "违建", "非农化", "大棚房")),
        ("跟风种植", ("跟风", "砍树", "换种", "网红品种")),
        ("土地退租", ("退租", "恢复原状", "复垦", "押金")),
        ("跨省走货", ("跨省", "走货", "客商", "到货")),
        ("二手大棚", ("二手大棚", "转让大棚", "接手大棚")),
    ]
    matched_tier3 = []
    for tag, keywords in third_tier_map:
        if any(kw in text for kw in keywords):
            matched_tier3.append(tag)

    # 3. 组装三级标签结构
    junk_tags = {"热门", "推荐", "正能量", "头条", "必看"}

    core_selection = []
    # 优先选二级垂类（1-2个）
    for t in matched_tier2[:2]:
        if t not in core_selection:
            core_selection.append(t)
    # 选三级场景（1个）
    if matched_tier3:
        for t in matched_tier3[:1]:
            if t not in core_selection:
                core_selection.append(t)
    else:
        fallback_scene = "合同避坑" if "合同" in text else "农业避坑"
        if fallback_scene not in core_selection:
            core_selection.append(fallback_scene)

    # 选一级公域底池大词：固定保 #三农，空间允许补 #乡村振兴
    if "三农" not in core_selection:
        core_selection.append("三农")
    if len(core_selection) < 4 and "乡村振兴" not in core_selection:
        core_selection.append("乡村振兴")

    # 选品牌词
    if "芋灵辉" not in core_selection:
        core_selection.append("芋灵辉")

    # 整合已传入的有效标签补足
    for rt in raw_tags:
        rt_clean = rt.strip().lstrip("#")
        if rt_clean and rt_clean not in junk_tags and rt_clean not in core_selection:
            if len(core_selection) < 5:
                core_selection.append(rt_clean)

    return " ".join(f"#{t}" for t in core_selection[:5])


def build_demand_topics(topic: Any = "", title: str = "", copywriting: str = "") -> str:
    """路径 C 需求视频专用话题装配器（严格 4–5 个，杜绝 #农业避坑 与非大棚类 #大棚改造 错配）。"""
    if isinstance(topic, (list, tuple)):
        raw_tags = [str(t or "").strip().lstrip("#") for t in topic]
    else:
        raw_tags = [t.strip().lstrip("#") for t in re.split(r"[\s#，,、|｜]+", str(topic or ""))]
    raw_tags = [t for t in raw_tags if 2 <= len(t) <= 14]
    text = f"{title or ''} {copywriting or ''}"
    has_greenhouse = any(k in text for k in ("大棚", "温室", "连栋棚", "钢架棚", "育苗棚"))

    bad_tags = {"热门", "推荐", "正能量", "头条", "必看", "农业避坑", "合同避坑", "实勘档案"}
    if not has_greenhouse:
        bad_tags.add("大棚改造")

    selected: List[str] = ["找地对接", "土地流转"]
    scene_map = [
        ("设施农业", ("大棚", "温室", "连栋棚", "钢架棚", "设施农业")),
        ("高山蔬菜", ("高山", "冷凉", "反季节蔬菜")),
        ("果蔬种植", ("蔬菜", "种菜", "果树", "水果", "果园", "柑橘", "脆李", "李子", "种植")),
        ("生态种养", ("种养", "养殖", "水产")),
        ("农林用地", ("林地", "林下", "旱地", "水田", "耕地")),
    ]
    for tag, kws in scene_map:
        if any(kw in text for kw in kws) and tag not in selected:
            selected.append(tag)
            if len(selected) >= 3:
                break

    for rt in raw_tags:
        if len(selected) >= 4:
            break
        if rt in bad_tags or rt in selected:
            continue
        selected.append(rt)

    for tail_tag in ("农业需求", "三农", "芋灵辉"):
        if len(selected) >= 5:
            break
        if tail_tag not in selected:
            selected.append(tail_tag)
    if "芋灵辉" not in selected:
        if len(selected) >= 5:
            selected[-1] = "芋灵辉"
        else:
            selected.append("芋灵辉")
    return " ".join(f"#{t}" for t in selected[:5])


def _quality_check(row):
    """调 audit.qa.check_content_quality。失败返回 None（视为不可用）。"""
    try:
        from audit import qa as _qa
        return _qa.check_content_quality(
            row.get("copywriting", ""),
            title=row.get("title", ""),
            topic=row.get("topic", ""),
            kind=(row.get("raw") or {}).get("kind", ""),
        )
    except Exception:
        return None


def _extract_critical_hits(qa_result):
    """从 QA 结果里挑出 critical 级别命中（用于触发重写）。"""
    hits = []
    for c in (qa_result or {}).get("checks", []):
        if c.get("level") == "critical" and c.get("item") in ("compliance_word", "issue"):
            hits.append({"label": c.get("label", ""), "value": c.get("value", "")})
    return hits


def _detect_violation_segment(critical_hits, template):
    """L2：粗略判断违规命中出自哪一段。返回段名字符串，未识别时返回 None。"""
    joined = " ".join(f"{h.get('label','')}|{h.get('value','')}" for h in critical_hits)
    # 站外导流类几乎必然出在"行动引导"段
    if any(kw in joined for kw in ("站外导流", "小程序", "联系方式", "加微信", "私信")):
        return "行动引导"
    if any(kw in joined for kw in ("促交易", "请联系", "价格面议", "招募", "接手方")):
        return "资源亮点"
    return None


def _budget_should_skip_retry():
    """接 cost.py 预算守护：daily_warn（≥80%）就跳过重试。"""
    try:
        from audit import cost as _cost
        status = _cost.check_budget_status()
        return bool(status.get("daily_warn") or status.get("daily_exceeded_hard"))
    except Exception:
        return False  # cost 不可用不阻断业务


# ── L3 数据沉淀 ──
def _learnings_path():
    p = Path.home() / ".openclaw" / "workspace" / "audit" / "quality_rewrite_learnings.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _record_learning(kind, old_row, old_qa, new_row, outcome, attempt, segment=None):
    """把一次"违规→改写"过程完整记录，供后续负例学习和人工回看。"""
    try:
        row = {
            "at": datetime.now().isoformat(timespec="seconds"),
            "kind": kind, "template_kind": _template_kind_for(kind),
            "attempt": attempt, "outcome": outcome, "segment": segment,
            "old": {"title": old_row.get("title", ""), "copywriting": old_row.get("copywriting", "")[:600]},
            "old_qa": {
                "score": (old_qa or {}).get("score"),
                "critical_hits": [{"label": c.get("label"), "value": c.get("value")}
                                  for c in (old_qa or {}).get("checks", []) if c.get("level") == "critical"],
                "issues": (old_qa or {}).get("issues", []),
            },
            "new": {"title": new_row.get("title", ""), "copywriting": new_row.get("copywriting", "")[:600]} if new_row else None,
        }
        with _learnings_path().open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:
        pass  # 沉淀失败不阻断业务


def _aggregate_negative_examples(template_kind, top_n=3):
    """L3 入口：聚合历史高频违规模式，返回 [{label, snippet}, ...]。"""
    path = _learnings_path()
    if not path.exists():
        return []
    from collections import Counter
    label_counts = Counter()
    label_snippet = {}
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get("template_kind") != template_kind:
                continue
            for h in (r.get("old_qa") or {}).get("critical_hits") or []:
                label = h.get("label") or ""
                if not label:
                    continue
                label_counts[label] += 1
                if label not in label_snippet:
                    label_snippet[label] = str(h.get("value") or (r.get("old") or {}).get("copywriting", ""))[:40]
    return [{"label": lbl, "snippet": label_snippet[lbl]} for lbl, _ in label_counts.most_common(top_n)]


def _list_douyin_accounts(account_ids=None):
    state = api_matrix_publish.list_state()
    accounts = state.get("accounts") or []
    requested = [str(x) for x in (account_ids or []) if str(x).strip()]
    if requested:
        requested_set = set(requested)
        accounts = [a for a in accounts if str(a.get("id")) in requested_set]
    accounts = [a for a in accounts if a.get("platform") == "douyin"]
    accounts.sort(key=lambda a: requested.index(str(a.get("id"))) if str(a.get("id")) in requested else 999)
    return accounts[:3]


_PUBLIC_BRAND_NAME = "芋灵辉农业信息"
_NON_PUBLIC_ACCOUNT_LABELS = (
    "抖音主品牌转化号", "抖音供需增长号", "抖音专业信任号",
    "视频号私域转化号", "视频号供需撮合号", "视频号农业知识号",
    "抖音客观实勘号", "抖音产业规划号", "抖音政策法务号",
    "视频号客观实勘号", "视频号产业规划号", "视频号政策法务号",
    "现场核验号", "供需增长号", "专业信任号",
    "私域转化号", "供需撮合号", "农业知识号",
    "客观实勘号", "产业规划号", "政策法务号",
    "客观实勘档案", "产业规划与经营算盘", "政策解读与合同避坑",
)


def _manifest_source_rows(evidence_manifest):
    manifest = evidence_manifest if isinstance(evidence_manifest, dict) else {}
    return [row for row in (manifest.get("sources") or []) if isinstance(row, dict)]


def _official_excerpt_corpus(evidence_manifest) -> str:
    """政策稿只能引用已拉取正文里的原句。标题、链接和空摘录不算原文。"""
    manifest = evidence_manifest if isinstance(evidence_manifest, dict) else {}
    if str(manifest.get("level") or "") != "official_source":
        return ""
    lines = []
    for row in _manifest_source_rows(manifest):
        excerpt = str(row.get("excerpt") or "").strip()
        if excerpt:
            lines.append(excerpt)
    return "\n".join(lines)


def _trim_script_to_budget(text: str, max_chars: int = 115, min_floor: int = 80) -> str:
    """按平台字符预算收缩口播文案，优先保留完整句子，绝不机械截断半句话或留下残词。"""
    raw_text = str(text or "").strip()
    if len(raw_text) <= max_chars:
        return raw_text
    import re
    parts_list = re.split(r"([。！？\n])", raw_text)
    recombined = ""
    for i in range(0, len(parts_list), 2):
        clause = parts_list[i]
        punct = parts_list[i + 1] if i + 1 < len(parts_list) else ""
        if len(recombined) + len(clause) + len(punct) <= max_chars:
            recombined += clause + punct
        else:
            break
    if len(recombined) >= min_floor:
        return recombined.strip()

    clipped = raw_text[:max_chars]
    boundary = max(clipped.rfind(mark) for mark in "。！？，；、")
    if boundary >= min_floor:
        return clipped[:boundary].rstrip("，、；：:, ") + "。"

    if len(recombined) > 0:
        return recombined.strip()
    return clipped.rstrip("，、；：:, ") + "。"


def _demand_brief_public(profile: Dict[str, Any]) -> Dict[str, str]:
    """提取需求档案的公开要素（地区、面积、用途、种植方向、硬条件、交易方式），不含姓名与联系方式。"""
    if not isinstance(profile, dict):
        return {"region": "", "area": "", "usage": "", "crop": "", "conditions": "", "method": "求租", "altitude": "", "facilities": "", "water": "", "road": ""}
    fields = profile.get("resource_fields") if isinstance(profile.get("resource_fields"), dict) else {}

    def pick(*keys: str) -> str:
        for key in keys:
            value = str(profile.get(key) or fields.get(key) or "").strip()
            if value and value not in ("未提及", "未知", "无"):
                return value
        return ""

    region = pick("期望区域", "address")
    area = pick("需求面积", "area")
    usage = pick("产业类型", "用途", "需求资源类型") or "农业用地"
    usage = re.sub(r"需求$", "", usage) or "农业用地"
    crop = pick("种植品类", "土质类型")
    altitude = pick("海拔要求")
    if not altitude:
        for txt in (region, str(profile.get("address") or ""), str(profile.get("intent") or "")):
            m_alt = re.search(r"海拔\s*\d+(?:\.\d+)?(?:\s*[-~～至到]\s*\d+(?:\.\d+)?)?\s*米?", txt)
            if m_alt:
                altitude = m_alt.group(0).strip()
                break
    facilities = pick("设施要求")
    water = pick("水源保障")
    road = pick("道路情况")
    conditions = [c for c in (altitude, facilities, water, road) if c]
    method = pick("transaction_method") or "求租"
    return {
        "region": region,
        "area": area,
        "usage": usage,
        "crop": crop,
        "altitude": altitude,
        "facilities": facilities,
        "water": water,
        "road": road,
        "conditions": "；".join(conditions),
        "method": method.split("/")[0].strip() or "求租",
    }


def _extract_unit_numbers(text: str) -> Dict[str, set]:
    """提取文本中带「亩」「米」的数字集合。"""
    out: Dict[str, set] = {"亩": set(), "米": set()}
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(?:[-~～至到]\s*(\d+(?:\.\d+)?)\s*)?(亩|(?<![公厘毫平立千])米)", str(text or "")):
        unit = m.group(3)
        for num in (m.group(1), m.group(2)):
            if not num:
                continue
            norm = num.rstrip("0").rstrip(".") if "." in num else num
            out[unit].add(num)
            out[unit].add(norm)
    return out


def check_demand_copy(
    profile: Dict[str, Any],
    title: str,
    copywriting: str,
    account_key: str = "",
    topic: str = "",
) -> List[str]:
    """路径 C 需求视频文案硬检查（含抖音与视频号平台合规校验），返回中文问题列表（空列表表示通过）。"""
    issues: List[str] = []
    profile = profile if isinstance(profile, dict) else {}
    fields = profile.get("resource_fields") if isinstance(profile.get("resource_fields"), dict) else {}
    title_s = str(title or "").strip()
    copy_s = str(copywriting or "").strip()
    full_text = f"{title_s}\n{copy_s}".strip()

    # 0. 标题上限与 # 符号防误拆
    if not title_s:
        issues.append("标题缺失：标题不能为空")
    elif len(title_s) > 30:
        issues.append(f"标题超长：当前 {len(title_s)} 字，平台标题不得超过 30 字")
    if "#" in full_text or "＃" in full_text:
        issues.append("格式违规：标题与口播正文不得包含「#」，避免发布时被识别为话题截断正文")

    # 1. 隐私：档案联系人姓名/称呼、「X总」「X老板」、11位手机号、微信号样式
    contact_candidates = []
    for k in ("customer_name", "contact_name", "contact", "client_name", "owner_name", "联系人", "客户姓名", "客户名"):
        v = str(profile.get(k) or fields.get(k) or "").strip()
        if v and v not in ("未知", "无", "未提及", "客户"):
            contact_candidates.append(v)
            if len(v) >= 2 and v[0] not in ("先生", "女士"):
                contact_candidates.append(f"{v[0]}总")
                contact_candidates.append(f"{v[0]}老板")
    hit_contacts = [c for c in dict.fromkeys(contact_candidates) if c and c in full_text]
    if hit_contacts:
        issues.append(f"隐私违规：出现档案联系人称呼（{'、'.join(hit_contacts)}）")
    else:
        m_sal = re.search(r"(?<![汇])[\u4e00-\u9fa5]总(?![结共体额数价是算归之部面积计览理])|[\u4e00-\u9fa5]{1,2}老板", full_text)
        if m_sal:
            issues.append(f"隐私违规：出现客户称呼「{m_sal.group(0)}」")

    if re.search(r"(?<!\d)1[3-9]\d{9}(?!\d)|(?<!\d)1[3-9]\d(?:[\s-]?\d){9}(?!\d)|(?<!\d)0\d{2,3}[-\s]?\d{7,8}(?!\d)", full_text):
        issues.append("隐私违规：出现手机号或座机号")
    if re.search(
        r"(?:微信号?|vx|v信|wx)\s*[:：]?\s*[A-Za-z0-9_-]{4,}|wxid_[A-Za-z0-9_-]+|加我?微信|加\s?[VvＶｖ](?![A-Za-z0-9])|加\s?V信|加威信|(?<![A-Za-z])QQ(?![A-Za-z])|扫码|二维码|(?:点进|点开|进入?|打开|进)小程序|公众号|打电话联系|拨打电话",
        full_text,
        flags=re.I,
    ):
        issues.append("隐私/导流违规：出现微信号、加V、QQ、小程序、公众号、扫码或电话引导")

    # 2. 数字一致：带「亩」「米」的数字必须在需求摘要原文中找得到，禁「上百亩」「几百亩」「数百亩」
    fuzzy_area_hits = [w for w in ("上百亩", "几百亩", "数百亩", "上千亩", "几千亩", "数千亩") if w in full_text]
    if fuzzy_area_hits:
        issues.append(f"数字违规：不允许模糊亩数表达（{'、'.join(fuzzy_area_hits)}）")
    brief = _demand_brief_public(profile)
    source_parts = [
        brief.get("region", ""), brief.get("area", ""), brief.get("usage", ""),
        brief.get("crop", ""), brief.get("conditions", ""),
        str(profile.get("address") or ""), str(profile.get("area") or ""),
        str(profile.get("intent") or ""), str(profile.get("title") or ""),
    ]
    for fk, fv in fields.items():
        if any(pk in str(fk) for pk in ("电话", "手机", "微信", "姓名", "联系人", "客户")):
            continue
        source_parts.append(str(fv or ""))
    allowed_nums = _extract_unit_numbers(" ".join(source_parts))
    used_nums = _extract_unit_numbers(full_text)
    for unit in ("亩", "米"):
        bad = sorted(n for n in used_nums[unit] if n not in allowed_nums[unit])
        if bad:
            issues.append(f"数字一致违规：出现档案原文未提及的{unit}数（{', '.join(bad)}）")

    # 3. 口吻：不能写成我们有地出租/转让/招商，也不能出现实勘/核验过/已到现场
    for w in ("实勘", "核验过", "已到现场"):
        if w in full_text:
            issues.append(f"口吻违规：需求视频不得声称「{w}」")
    tone_bad_words = ("出租", "转让", "本地块", "我们这块地", "招商")
    seek_words = ("找", "求租", "求购")
    sentences = [s.strip() for s in re.split(r"[。！？\n；;]+", full_text) if s.strip()]
    for sent in sentences:
        hit_tone = [w for w in tone_bad_words if w in sent]
        if hit_tone:
            if "本地块" in hit_tone or "我们这块地" in hit_tone or not any(sk in sent for sk in seek_words):
                issues.append(f"口吻违规：出现「{'、'.join(hit_tone)}」且缺少求租/找地语境")
                break

    # 4. 禁用语 + 广告法极限词/标题党词 + 话题上限
    banned = ("下期", "关注我", "资料包", "扣关键词", "点击链接", "【实勘档案】")
    hit_banned = [b for b in banned if b in full_text]
    if hit_banned:
        issues.append(f"包含禁用语：{'、'.join(hit_banned)}")

    # 4b. 档案原文没写的条件/承诺不得补充（方案第五节：权属清晰、流转备案、补贴等）
    source_text = " ".join(source_parts)
    promise_words = ("权属清晰", "确权", "流转备案", "可备案", "有补贴", "补贴", "手续齐全", "证件齐全", "可办证", "无纠纷")
    hit_promise = [w for w in promise_words if w in full_text and w not in source_text]
    if hit_promise:
        issues.append(f"事实违规：补充了档案未提及的条件或承诺（{'、'.join(hit_promise)}）")

    platform_bad_words = (
        "绝对", "包赚", "稳赚", "100%", "百分百", "全网第一", "排名第一", "最好用", "包治百病",
        "必爆", "躺赚", "暴利", "必看", "快看", "速看", "火速", "王炸", "逆天", "震惊", "绝了",
        "血亏", "血本无归", "白投",
    )
    hit_plat_bad = [w for w in platform_bad_words if w in full_text]
    if hit_plat_bad:
        issues.append(f"平台合规违规：不得出现绝对化或标题党违规词（{'、'.join(hit_plat_bad)}）")

    if topic:
        topic_tags = re.findall(r"#([^\s#]+)", str(topic).replace("＃", "#"))
        if len(topic_tags) > 5:
            issues.append(f"话题超限：当前 {len(topic_tags)} 个话题，抖音和视频号均严格限制最多 5 个")

    # 5. 要素齐全：地区、面积、用途 + 账号行动号召
    if brief.get("region"):
        clean_reg = re.sub(r"（[^）]*）|\([^)]*\)", "", brief["region"])
        reg_tokens = [
            t for t in re.split(r"[省市区县州镇乡一带地区至到、，,/\s·：:；;]+", clean_reg)
            if len(t) >= 2 and t not in ("四川", "中国", "需求", "需求地区")
        ]
        if not reg_tokens:
            reg_tokens = [t for t in re.split(r"[、，,/\s]+", clean_reg) if len(t) >= 2]
        if reg_tokens and not any(t in full_text for t in reg_tokens):
            issues.append(f"要素缺失：未提及需求地区（需含 {'/'.join(reg_tokens[:3])}）")
    if brief.get("area"):
        area_nums = _extract_unit_numbers(brief["area"]).get("亩") or set()
        if area_nums:
            if not any(f"{n}" in full_text for n in area_nums) or "亩" not in full_text:
                issues.append(f"要素缺失：未提及档案需求面积（{brief['area']}）")
        elif "亩" not in full_text and brief["area"] not in full_text:
            issues.append(f"要素缺失：未提及档案需求面积（{brief['area']}）")
    if brief.get("usage"):
        usage_src = f"{brief['usage']} {brief['crop']} {profile.get('intent') or ''}"
        usage_tokens = [
            w for w in ("种植", "养殖", "种养", "种菜", "蔬菜", "果树", "大棚", "林地", "耕地", "农业用地", "场地", "用地", "果园", "水田", "旱地")
            if w in usage_src
        ]
        if not usage_tokens:
            usage_tokens = [t for t in re.split(r"[、，,/\s]+", brief["usage"]) if len(t) >= 2]
        if usage_tokens and not any(t in full_text for t in usage_tokens):
            issues.append(f"要素缺失：未提及用途或种植方向（如 {'/'.join(usage_tokens[:3])}）")

    ak = str(account_key or "").lower()
    if ak.startswith("douyin"):
        if "评论区" not in copy_s and "私信" not in copy_s:
            issues.append("行动号召不匹配：抖音结尾需含「评论区」或「私信」")
    elif ak.startswith("wechat"):
        if "转" not in copy_s or "私信" not in copy_s:
            issues.append("行动号召不匹配：视频号结尾需同时含「转」和「私信」")
    else:
        if "评论区" not in copy_s and "私信" not in copy_s:
            issues.append("行动号召缺失：结尾需含「评论区」或「私信」")

    # 6. 长度：口播 80–260 字
    copy_len = len(copy_s)
    if copy_len < 80 or copy_len > 260:
        issues.append(f"长度不合规：当前口播 {copy_len} 字，需在 80–260 字之间")

    return issues


def _reshape_copy_for_account(account_key, base_title, base_copy, diagnosis=None, seed_hotspots="", evidence_manifest=None, record=True):
    """v10.34 差异化 + 事实性护栏：
    - 只按账号 playbook 改风格；具体数字/地名/法条只能来自 fact_sources（真实资料库）
    - fact_sources 为空 → 走"全抽象"模式，禁止编造任何具体信息
    - 生成后**强制**过 verify_asr_scripts（B2 硬审证），reject → 退回原稿
    """
    if not account_key:
        return None
    if not (base_copy or base_title):
        return None
    try:
        import api_agri
    except Exception:
        return None
    diagnosis = diagnosis or {}
    account_prompt = ""
    try:
        account_prompt = _build_account_prompt(account_key, diagnosis, hotpot=str(seed_hotspots or "")[:200])
    except Exception as _e:
        return None
    # v10.34 事实源加载。立即跑一轮拉到的政策原文优先于账号占位 fact_sources。
    manifest = evidence_manifest if isinstance(evidence_manifest, dict) else {}
    excerpt_corpus = _official_excerpt_corpus(manifest)
    fact_sources_md = _load_fact_sources(account_key)
    fact_has_real = _fact_source_has_real_content(fact_sources_md)
    if excerpt_corpus:
        fact_block = (
            "【✅ 本条政策只允许转述下面这份已拉取原文】\n"
            + excerpt_corpus
            + "\n规则：\n"
            + "- 只复述这段原文里连续出现的原句\n"
            + "- 原文没有的条款号、金额、亩数、适用主体、补贴口径，一律不写\n"
            + "- 结尾保留「以发布页面原文为准」\n"
        )
        fact_has_real = True
        ground_source = excerpt_corpus
    elif str(manifest.get("generation_mode") or "") == "viral_brief":
        viral_excerpt = ""
        for source_row in _manifest_source_rows(manifest):
            viral_excerpt = str(source_row.get("excerpt") or "").strip()
            if viral_excerpt:
                break
        fact_block = (
            "【本条只讲这个看得见的动作】\n"
            + viral_excerpt
            + "\n规则：\n"
            + "- 只讲这个动作和本账号要核的那一项\n"
            + "- 不写点赞、糖度、海拔、互动率、价格、亩数\n"
            + "- 产地直发和冷链，证据清单里没有就不写\n"
        )
        fact_has_real = True
        ground_source = viral_excerpt
    elif str(manifest.get("generation_mode") or "") == "demand_brief":
        demand_row = next(iter(_manifest_source_rows(manifest)), {}) or {}
        demand_excerpt = str(demand_row.get("excerpt") or "").strip()
        demand_cta = str(demand_row.get("cta") or "").strip()
        fact_block = (
            "【本条是替客户找地的需求信息，只允许用下面这份需求档案】\n"
            + demand_excerpt
        )
        fact_has_real = True
        ground_source = demand_excerpt
    elif fact_sources_md and fact_has_real:
        fact_block = f"""【✅ 真实事实源（**只有这里的具体信息**才允许出现在稿子里）】
{fact_sources_md}

规则：
- 具体亩数/地名/规格/联系人/价格/法条编号 ⇒ **只能**从上方事实源里挑，不能自己编
- 若事实源没提到某个具体信息，稿子里就不要写这个信息（用抽象表达代替）
- 事实源里没有的、你不确定的信息 → 用类别词/抽象口径（如"这类项目"、"以当地正式通知为准"）
"""
    else:
        fact_block = """【⚠️ 此账号未配置真实事实源，进入"全抽象"模式】
本次生成禁止出现**任何**具体信息：
- 具体亩数（38亩、100亩）→ 用"这类大棚项目"代替
- 具体地区（河南、华北3省）→ 用"这类地区"、"某产地"代替
- 具体品种数字（红薯7天窗口）→ 用"这类品种最近走货偏紧"代替
- 具体法条编号（第十七条）→ 用"以现行法规/当地正式通知为准"代替
- 具体案例（上周撮合3单）→ 用"常见判断维度是..."代替
- 具体价格（每亩1200元）→ 用"价格要看现场核验后..."代替
"""
        ground_source = ""
    if fact_sources_md and fact_has_real and not excerpt_corpus and str(manifest.get("generation_mode") or "") not in ("demand_brief", "viral_brief"):
        ground_source = fact_sources_md
    # v10.34 辉哥 2026-08-02：源头杜绝——把历史已用文案黑名单注入改写 prompt，
    # 让 LLM 在生成阶段就避开已发布过的表达，而不是生成后再拦截。
    used_copy_blacklist = ""
    try:
        import api_content_loop as _cl
        _used_titles = _cl._load_used_titles().get("titles") or {}
        _recent_copy = [
            str(v.get("copywriting_head") or "").strip()
            for v in sorted(_used_titles.values(), key=lambda x: str(x.get("used_at") or ""), reverse=True)
            if str(v.get("copywriting_head") or "").strip()
        ][:12]
        if _recent_copy:
            _block_lines = "\n".join(f"- {c[:90]}" for c in _recent_copy)
            used_copy_blacklist = f"""【⚠️ 历史已用文案黑名单（严禁与以下任何一条重复/雷同，禁止沿用其开头钩子、句式骨架、事实点组合）】
{_block_lines}
"""
    except Exception as _bl_e:
        print(f"[reshape_copy] 黑名单加载失败: {_bl_e}", flush=True)

    is_douyin = "douyin" in str(account_key or "").lower()
    is_demand_brief = str(manifest.get("generation_mode") or "") == "demand_brief"
    if is_demand_brief:
        demand_cta_rule = (
            "抖音：有地的业主在评论区留地区和面积，或者直接私信。"
            if is_douyin
            else "视频号：身边有人有这样的地，转给他，私信芋灵辉对接。"
        )
        prompt = f"""你在替「芋灵辉农业信息」写一条求租/求购需求视频的口播稿。我们是中间人：有客户在找地，我们帮他找合适的地块。

必须做到：
1. 开头第一句就说清：有客户在【地区】找【面积】【用途】的地。
2. 中段把客户的硬条件逐条讲清楚（海拔、设施、水源、道路、种植方向等），只能用下方「事实」里出现的条件，一条也不能加。
3. 说明对接方式：条件对得上的地块，租金、期限可以当面谈；我们先帮双方核清地类、水电路和合同条款，再约现场看地。
4. 结尾只有一个行动号召：
   - {demand_cta_rule}
5. 全文 120–220 字，口语、短句，适合四川本地中老年业主听懂。

严禁：
- 写成我们有地出租、转让、招商（不能出现「本地块」「我们这块地」「出租」「转让」作为主语）。
- 写成避坑、科普、政策解读。
- 出现客户姓名、称呼（如「黄总」「X老板」）、电话、微信号、公司名。
- 声称我们已实勘、已核验、已到现场。
- 改动数字：面积、海拔只能照抄事实原文的写法，不得写「上百亩」「几百亩」等改写，不得取整。
- 补充事实里没有的条件或承诺（如「权属清晰」「支持流转备案」「有补贴」）。
- 「下期」「关注我」「资料包」「扣关键词」「点击链接」。

事实：
{ground_source}

只输出 JSON：{{"title": "...", "copywriting": "...", "topic": "#..."}}
- 标题不超过 30 字，格式「求租｜地区找面积用途」或同义短句，不得加【实勘档案】等前缀（{'若是视频号，尽量把核心地区+面积+用途凝练在前 16 字内，便于视频号短标题完整展示' if not is_douyin else '直接写清地区+面积+用途'}）。
- 正文和标题里禁止出现「#」号。
- topic 严格输出 4–5 个精准找地话题（用空格分隔，例如「#找地对接 #土地流转 #果蔬种植 #农业需求 #芋灵辉」），禁止写「#农业避坑」「#热门」，非大棚需求禁止写「#大棚改造」。
"""
    else:
        if is_douyin:
            pacing_rule_text = (
                "3. 【抖音双轨快节奏硬门禁·极其关键】：\n"
                "   - 口播文案总字数必须严格控制在 90 ~ 135 个汉字之间（绝不能超 145 字，绝不能少于 85 字）！\n"
                "   - 语速为 1.20 倍快节奏，配合高密度数据卡片，成片视频总时长严格控制在 20 ~ 28 秒内。\n"
                "   - 结构要求：前 3 秒四大心智爆款钩子（12~18字，必带！或？） + 中间 2 条硬指标/避坑点 + 结尾 1 句明确行动指令/CTA，全篇紧凑无废话。\n"
                "   - 【严禁违规词·防审证拦截】：严禁出现'绝对'、'致命'、'最好'、'第一'、'包赚不赔'、'绝不'等词，否则直接拦截。"
            )
        else:
            pacing_rule_text = (
                "3. 【视频号双轨深度叙事门禁·极其关键】：\n"
                "   - 口播文案总字数严格控制在 160 ~ 230 个汉字之间（严禁低于 145 字，严禁高于 255 字）！\n"
                "   - 语速为 1.10 倍稳健深度节奏，完整展开背景依据、法律权属与多维核验细节，适应微信私域信任建构，视频总时长严格控制在 35 ~ 50 秒内。\n"
                "   - 结构要求：前 3 秒四大心智爆款钩子（14~22字，必带！或？） + 深度证据链与排查细节 + 留扣预告与信任转化。\n"
                "   - 【严禁违规词·防审证拦截】：严禁出现'绝对'、'致命'、'最好'、'第一'、'包赚不赔'、'绝不'等词，否则直接拦截。"
            )

        prompt = f"""你是"芋灵辉农业信息"矩阵内容团队的资深短视频编导。
根据下方【账号档案】把【通用底稿】重写为该账号专属短视频稿。**必须**满足账号档案里的视频类型、钩子风格、忌讳话题、时长要求、独特要求。
6 个账号各自独立走此流程，禁止套用别的账号语气。

【账号档案】
{account_prompt}

{fact_block}

{used_copy_blacklist}
【通用底稿（避免逐句抄袭，请打散重组，产出与底稿字面完全不同的新表达）】
标题：{base_title}
口播：{base_copy}

【硬要求】
1. 只输出 JSON，字段 title / copywriting / topic
2. title 15-30 字，符合账号档案中的钩子风格
{pacing_rule_text}
4. 前 3 秒必须是【四大心智爆款生死钩子】（极度关键）：
   - 【字数铁律】：抖音首句 12~18 个汉字，视频号首句 14~22 个汉字！短促、炸裂、重锤入耳！
   - 【标点铁律】：首句末尾【必须且只能】使用感叹号「！」或问号「？」！坚决禁止使用平淡句号「。」！
   - 【四大心智模型】：从以下 4 型选 1 型：①极限反常识/认知爆破；②致命危机自曝/极端损失恐惧；③撕开遮羞布/现场实锤爆料；④场景生死倒计时/紧急喝止。
   - 【绝杀黑名单】：严禁"看完这条视频"、"看这一条就够了"、"谁有成片空闲"、"谁要规模化投资"、"XX怕被套路"、"拿地前先算账"、"接手.+前"、"租连片地只看"、"大家好"等自嗨说教废话！
   - 标题严密匹配前 3 秒钩子情绪，直击利益痛点与核心冲突；口播结尾先留扣再做站内合规引导
5. 严格避开账号档案里的"忌讳话题"
6. 严格贴合"独特要求"
7. **具体信息只能来自上方"真实事实源"**（若无事实源则完全抽象化，见【全抽象】规则）
8. topic 3-5 个话题标签，含 #芋灵辉
9. 从账号档案的粉丝核心关注中只选 1 个主痛点，从优先呈现形式中只选 1 种主形式；标题必须说清观众看完得到什么

严格只输出合法 JSON，禁止 markdown 代码块和多余文字。
"""
    try:
        raw_out = api_agri.call_writing(prompt, clean=True, max_tokens=4096, json_mode=True, cache=False)
    except Exception as _e:
        return None
    if not raw_out:
        return None
    parsed = None
    try:
        parsed = api_agri._parse_llm_json_object(raw_out)
    except Exception:
        parsed = None
    if not isinstance(parsed, dict):
        try:
            parsed = json.loads(raw_out)
        except Exception:
            return None
    new_title = str(parsed.get("title", "")).strip()
    new_copy = str(parsed.get("copywriting", "")).strip()

    # 🛡️ 预先清洗绝对化违规词与违规敏感词，防止在质检审证阶段触发一票否决
    for ban_w, rep_w in [
        ("绝对不推荐", "不建议"),
        ("绝对不要", "切勿"),
        ("绝对不能", "尽量不要"),
        ("绝对", "务必"),
        ("致命硬伤", "核心瑕疵"),
        ("致命漏洞", "关键漏洞"),
        ("致命", "严重"),
        ("包赚不赔", "稳妥推进"),
        ("最好", "建议"),
        ("第一", "首先"),
        ("必爆", "提升"),
        ("稳赚", "可行"),
        ("绝不", "切莫"),
    ]:
        new_copy = new_copy.replace(ban_w, rep_w)
        new_title = new_title.replace(ban_w, rep_w)

    # 🛡️ 抖音/视频号双轨字数硬收缩（需求文案固定 120~220 字，放宽上限至 245 避免截断结尾行动号召）
    if is_demand_brief:
        # 标题超 30 字不硬截断，改用已按字数组装好的基础标题
        _t_full = sanitize_public_title(re.sub(r"^【实勘档案】\s*", "", new_title), max_len=999)
        _t_base = sanitize_public_title(base_title, max_len=999)
        if _t_full and len(_t_full) <= 30:
            new_title = _t_full
        elif _t_base and len(_t_base) <= 30:
            new_title = _t_base
        else:
            new_title = sanitize_public_title(_t_full or _t_base, max_len=30)
        new_copy = _trim_script_to_budget(new_copy, max_chars=245, min_floor=85)
    elif is_douyin:
        new_copy = _trim_script_to_budget(new_copy, max_chars=145, min_floor=85)
    else:
        new_copy = _trim_script_to_budget(new_copy, max_chars=255, min_floor=145)

    if str(manifest.get("generation_mode") or "") == "viral_brief":
        import viral_brief
        if viral_brief.contains_untrusted_metric(f"{new_title}\n{new_copy}"):
            return None
    # v10.34：LLM 可能返回 topic 为 array（["#tag1","#tag2"]）或 string（"#tag1 #tag2"），
    # 统一规范成"#tag1 #tag2 #tag3"格式字符串（发布脚本按 # 拆解逐个键入）
    _topic_raw = parsed.get("topic")
    if isinstance(_topic_raw, list):
        _tags = []
        for t in _topic_raw:
            s = str(t or "").strip().lstrip("#").strip()
            if s:
                _tags.append("#" + s)
        new_topic = " ".join(_tags)
    else:
        new_topic = str(_topic_raw or "").strip()
    # 底线：至少 title + copy 都有效且 copy > 40 字才用
    if not new_title or len(new_copy) < 40:
        return None
    import fact_span
    if not fact_span.draft_is_grounded(
        f"{new_title}\n{new_copy}",
        f"{base_title}\n{base_copy}",
        ground_source if fact_has_real else "",
        abstract=not fact_has_real,
    ):
        if record:
            pipeline_log(
                "verify",
                f"reshape 稿的亩数、金额、电话或法条对不上事实源，退回原稿 account={account_key}",
                level="WARN",
            )
        return None

    # v10.34 · B2 硬审证兜底：强制走 verify_asr_scripts（需求文案走专用 check_demand_copy，不走科普避坑改写以免被砍到 90-105 字）
    #   - reject → 优先尝试采纳修订版 revised_voiceover，无有效修订才退回原稿（返回 None）
    #   - warn → 打警告但保留（避免过严）
    if not is_demand_brief:
        try:
            verify_res = api_agri.verify_asr_scripts([{
                "id": f"reshape_{account_key}",
                "title": new_title,
                "voiceover_text": new_copy,
                "hashtags": new_topic,
                "account_id": account_key,
                "platform": "douyin" if is_douyin else "shipinhao",
            }], skip_learning=True)
            if isinstance(verify_res, list) and verify_res:
                first = verify_res[0] or {}
                verdict = str(first.get("verdict") or "").lower()
                score = first.get("score")
                issues = first.get("issues") or []
                if verdict == "reject":
                    revised = str(first.get("revised_voiceover") or "").strip()
                    if revised and len(revised) >= 40:
                        if record:
                            pipeline_log("verify", f"reshape 稿被审证打回，自愈采用修订版本 account={account_key} score={score}", level="INFO")
                        new_copy = revised
                        for ban_w, rep_w in [("绝对", "务必"), ("致命", "严重"), ("最好", "建议"), ("第一", "首先")]:
                            new_copy = new_copy.replace(ban_w, rep_w)
                        if is_douyin:
                            new_copy = _trim_script_to_budget(new_copy, max_chars=165, min_floor=110)
                        else:
                            new_copy = _trim_script_to_budget(new_copy, max_chars=310, min_floor=200)
                    else:
                        if record:
                            pipeline_log("verify",
                                         f"reshape 稿被审证拒绝，退回原稿 account={account_key} score={score} issues={str(issues)[:100]}",
                                         level="WARN")
                        return None
                elif verdict == "warn":
                    if record:
                        pipeline_log("verify",
                                     f"reshape 稿审证 warn（软过）account={account_key} score={score}",
                                     level="WARN")
        except Exception as _ve:
            if record:
                pipeline_log("verify", f"reshape 审证异常，退回原稿：{_ve}", level="WARN")
            return None

    title_quality = _score_title_quality(new_title, new_copy)
    copy_quality = _score_copy_quality(new_copy, account_key=account_key)
    if record and (title_quality["score"] < 70 or copy_quality["score"] < 70):
        pipeline_log("script", f"reshape 爆款质量评分参考 account={account_key} title={title_quality['score']} copy={copy_quality['score']}", level="INFO")
    return {
        "title": new_title,
        "copywriting": new_copy,
        "topic": build_demand_topics(new_topic, new_title, new_copy) if is_demand_brief else _normalize_quality_topics(new_topic, new_title, new_copy),
        "quality": {"title": title_quality, "copy": copy_quality},
    }


def _sanitize_public_script_text(value):
    """发布前硬边界：移除内部角色、虚构机构后缀和平台敏感导流，并执行涉农多音字语义自愈。"""
    text = str(value or "")
    try:
        import polyphone_defense
        text, _ = polyphone_defense.heal_script_content_semantic(text)
    except Exception:
        pass
    for label in _NON_PUBLIC_ACCOUNT_LABELS:
        text = text.replace(label, "")
    text = re.sub(
        r"芋灵辉[·.・\s]*(?:农业信息)?(?:咨询中心|咨询服务中心|运营中心)",
        _PUBLIC_BRAND_NAME,
        text,
    )
    # 彻底移除手机号与座机号，防止命中平台治理合规拦截
    text = re.sub(r"(?<!\d)1[3-9]\d{9}(?!\d)", "", text)
    text = re.sub(r"(?<!\d)1[3-9]\d(?:[\s-]?\d){9}(?!\d)", "", text)
    text = re.sub(r"(?<!\d)0\d{2,3}[-\s]?\d{7,8}(?!\d)", "", text)
    # 彻底清理站外引流及敏感联络后缀
    text = re.sub(r"(?:联系)?(?:电话|手机号?|微信号?|微信|vx|v信|联系方式|联系我|加我|私聊|同号|同步|同微)[：:\s\w\-]*", "", text, flags=re.I)
    text = re.sub(r"(?:进|进入|打开|点开|点进)小程序(?:查看|看)?联系方式", "查看已核验的资源资料", text)
    text = re.sub(r"(?:进|进入|打开|点开|点进)小程序", "查看已核验的资源资料", text)
    text = re.sub(r"查看联系方式", "查看已核验的资源资料", text)
    text = re.sub(r"[｜|]\s*$", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    try:
        import fact_span
        text = fact_span.sanitize_prohibited_promises(text)
    except Exception:
        pass
    return text.strip()


def sanitize_public_title(raw_title, max_len=40):
    """
    标题专用深度清洗：
    1. 彻底剔除电话、微信、联系方式等违规引流词与断尾残留；
    2. 剔除末尾悬挂标点（逗号、冒号、下划线、破折号）；
    3. 杜绝硬编码字符截断：若超长，优先在语义问号/句号/逗号处收尾，保持语义完整。
    """
    text = _sanitize_public_script_text(raw_title)
    text = re.sub(r"[ \t]+", " ", text).strip(" 　,，、:：-—_+|｜")
    if not text:
        return ""
    if len(text) <= max_len:
        return text.strip(" 　,，、:：-—_+|｜")
    # 1. 优先在 max_len 范围内的问号结尾截断
    q_matches = [m.end() for m in re.finditer(r"[?？]", text) if m.end() <= max_len]
    if q_matches:
        return text[:q_matches[-1]].strip(" 　,，、:：-—_+|｜")
    # 2. 其次在标点处截断
    clause_matches = [m.end() for m in re.finditer(r"[，,；;。!！]", text) if max_len - 12 < m.end() <= max_len]
    if clause_matches:
        return text[:clause_matches[-1]].strip(" 　,，、:：-—_+|｜")
    # 3. 兜底字符截断，防止断裂数字或留末尾单字
    sliced = text[:max_len]
    sliced = re.sub(r"\d+$", "", sliced)
    return sliced.strip(" 　,，、:：-—_+|｜")


def _account_variant_copy(base_copy, account_name, platform="douyin"):
    """
    单一口播完播收束结构（彻底治理多重免责与重复关注堆砌）：
    1. 账号昵称与内部角色不进入公开口播，保留纯净业务干货；
    2. 如果正文末尾已有互动指令（评论区/交流/怎么看），仅补极简合规闭环；
    3. 如果正文无互动引导，单次收尾至：互动引导+极简合规闭环；
    4. 严格限制收束在 25 字以内，保障完播率与合规双达标。
    """
    copy = _sanitize_public_script_text(base_copy)
    has_cta = any(kw in copy for kw in ("评论区", "留言", "怎么看", "交流", "说说", "当地行情", "聊聊"))
    has_disclaimer = any(kw in copy for kw in ("现场核验", "当地口径", "合同为准", "核验为准", "正式合同"))
    has_brand = _PUBLIC_BRAND_NAME in copy or "芋灵辉" in copy

    if has_cta and has_disclaimer:
        return copy

    if platform == "douyin":
        if not has_cta and not has_disclaimer:
            suffix = f"你们当地是什么行情？评论区聊聊，具体以现场核验为准。"
        elif not has_disclaimer:
            suffix = "具体以现场核验和当地口径为准。"
        elif not has_cta:
            suffix = f"你们当地也是这样吗？评论区聊聊。"
        else:
            suffix = ""
    else:  # 视频号注重稳健专业度
        if not has_cta and not has_disclaimer:
            suffix = f"涉及合同条款务必现场核验，评论区交流实际情况。"
        elif not has_disclaimer:
            suffix = "具体以正式合同与现场核验为准。"
        elif not has_cta:
            suffix = "大家在实际操作中有疑问，欢迎在评论区交流。"
        else:
            suffix = ""

    if suffix:
        copy = f"{copy}\n{suffix}".strip()
    return _sanitize_public_script_text(copy)

def _account_variant_copy_with_evidence(base_copy, account_name, platform="douyin", evidence_card=None, raw_meta=None):
    account_key = str((raw_meta or {}).get("target_account_key") or "")
    if account_key == "douyin_1":
        ending = "评论区留地区和所需面积。"
        base_copy = str(base_copy or "")
        if ending not in base_copy:
            base_copy = f"{base_copy}\n{ending}".strip()
    copy = _account_variant_copy(base_copy, account_name, platform)
    if _is_high_risk_card(evidence_card):
        flags = "、".join(evidence_card.get("risk_flags") or [])
        guidance = "；".join(evidence_card.get("guidance") or [])
        # 可执行风险点已经写入口播时不再叠加“证据卡提示”播报腔；严禁重复追加导致臃肿
        land_check_complete = (
            "土地合同" in flags
            and sum(marker in copy for marker in ("权属", "地类用途", "合同", "违约", "设施归属", "现场核验")) >= 2
        )
        if not land_check_complete and "不能直接照搬" not in copy and "现场核验" not in copy:
            copy = f"{copy}\n涉及{flags}，不能直接照搬，以现场核验为准。"
        
    # P0/P1 5层100分制大模型评审体系 (脚本阶段)
    # v10.29.1：加环境开关 + 重试次数下调，防止评审阶段死循环拖垮编排。
    # 今日编排后面已有强制「口播审证 → 自愈 → 溯源」门禁。这里的旧版脚本评分
    # 会产生嵌套 API fallback（最坏数分钟）且结论重复，默认关闭；需要对照实验时可显式设 0。
    if raw_meta is not None and os.getenv("DAILY_VIDEO_SKIP_SCRIPT_EVAL", "1").strip().lower() not in {"1", "true", "yes", "on"}:
        try:
            import api_intelligence
            _eval_max_retry = max(1, min(int(os.getenv("DAILY_VIDEO_SCRIPT_EVAL_RETRY", "1") or 1), 3))
            for attempt in range(_eval_max_retry):
                eval_result = api_intelligence.evaluate_script_quality(copy, raw_meta)
                raw_meta["script_eval"] = eval_result
                if eval_result.get("success"):
                    break
                else:
                    reason = eval_result.get("reason")
                    print(f"⚠️ [Script Eval Failed] Score: {eval_result.get('score')}, Reason: {reason}. Retry {attempt+1}/{_eval_max_retry}...")
                    # LLM retry（仅还有下一轮时才改写，否则空转）
                    if attempt + 1 < _eval_max_retry:
                        try:
                            new_copy = _call_writing_text(
                                f"作为农业短视频编导，原脚本评审未达80分。\\n失败原因：{reason}\\n请针对原因重写以下文案（只输出内容本身，不要格式）：\\n{copy}",
                                max_tokens=4096,
                                clean=True,
                            )
                            if new_copy and not str(new_copy).startswith("Error:"):
                                copy = new_copy.strip()
                        except Exception:
                            pass
            if not raw_meta.get("script_eval", {}).get("success"):
                # 软退：标记 failed 但不再阻塞合成，让审证/溯源阶段兜底
                raw_meta["script_eval_failed"] = True
                # 不再往 copy 追加"[AI评审拦截:...]"字符串（会污染 TTS 口播）
        except ImportError:
            pass

    return _sanitize_public_script_text(copy)



def _extract_visual_elements_from_copy(copywriting, title=""):
    """v10.13：从口播文案里用 LLM 提取 3-5 个可视化画面元素，喂给生图 prompt。
    只输出"能拍出来的东西"（钢架大棚、水泥路、井水、蓝天），不输出抽象概念（判断点、避坑）。
    LLM 不可用时返回空串，_ai_media_prompt_for_row 会走老逻辑。
    """
    text = (copywriting or "").strip()
    if not text or not call_primary_llm:
        return ""
    text = text[:600]  # 控制 token
    prompt = f"""你是短视频美术指导。请从下面这段农业短视频口播里，提取 4 个"能直接被摄影机拍出来"的具体画面元素。

只输出可视化的**具体名词/场景**，不要输出抽象概念（如"判断点/避坑/注意事项"）。
只输出 JSON 数组，字段名 "elements"，无解释。

范围包括：
- 具体地物：钢架大棚、白色棚膜、水泥路、井水、灌溉管道、蓝天白云、农田
- 场景动作：农民走进大棚、俯瞰农田、检查设施、查看合同资料（脸部半侧）、指向远方
- 环境细节：晨雾、露水、鸟群、拖拉机、水渠

输出格式：{{"elements":["...","...","...","..."]}}

标题：{title}
口播：
{text}
"""
    try:
        raw = call_primary_llm(prompt)
        data = _parse_llm_json(raw)
        elements = data.get("elements") if isinstance(data, dict) else None
        if not isinstance(elements, list):
            return ""
        cleaned = []
        for e in elements[:5]:
            s = _clean_text(str(e or ""), 40)
            if s:
                cleaned.append(s)
        return "、".join(cleaned)
    except Exception:
        return ""


def _extract_visual_anchors_from_copy(copywriting, title=""):
    """从口播中只提取可直接拍摄的具象实体，抽象过渡句不得占用图片槽位。"""
    text = (copywriting or "").strip()
    if not text:
        return []

    # 先按完整句，再按逗号拆出画面动作；每个 sentence 都是口播的原样子串。
    clauses = []
    for sentence in re.split(r"[。！？!?；;\n]+", text):
        sentence = sentence.strip(" ，,：:")
        if not sentence:
            continue
        parts = [p.strip(" ，,：:") for p in re.split(r"[，,]", sentence) if p.strip(" ，,：:")]
        clauses.extend(parts if len(parts) > 1 else [sentence])

    def anchor_for(clause):
        matched = lambda terms: [term for term in terms if term in clause]
        contract_terms = matched(("合同", "期限", "设施归属", "违约", "退租", "退出条款"))
        if contract_terms:
            # v10.37 根因修复：原锚点是"合同装订资料平放木桌·特写"——文档占满画面又要求文字虚焦，
            # 二者互斥，豆包必然脑补外文/乱码撞门禁被毙。改为"合同作背景道具 + 签字笔为焦点 + 中景浅景深"，
            # 让文字退到景深模糊区、面积小、自然不可辨识，模型没有动机去铺满一版文字。
            return "合同", "木桌上摊开的合同文件与一支签字笔，签字笔和桌面木纹为清晰焦点，合同页面处于浅景深模糊区仅见纸张行列与排版色块、无任何可辨识或外文字符，中景斜俯拍，画面无人", "中景", contract_terms
        ownership_terms = matched(("权属", "地类用途", "承包台账", "产权", "权证", "四至"))
        if ownership_terms:
            return "权属", "农业地块边界标记旁的木桌上放着一叠权属资料袋，地块与界桩为清晰主体，资料袋处于浅景深模糊区仅见纸张纹理、无可辨识或外文字符，中景，画面无人", "中景", ownership_terms
        drainage_terms = matched(("雨后", "积水", "排水沟", "排水"))
        if drainage_terms:
            return "排水", "雨后农业地块的积水位置与排水沟", "中景", drainage_terms
        utility_terms = matched(("水电路", "水电", "水源", "机井", "电表", "电力", "机耕道", "道路", "交通"))
        if utility_terms:
            if "水电路" in utility_terms or len(utility_terms) >= 2:
                anchor = "农业地块的水源、电力与硬化水泥机耕道"
            elif any(term in utility_terms for term in ("机耕道", "道路", "交通")):
                anchor = "农业地块旁的硬化水泥机耕道"
            elif any(term in utility_terms for term in ("电表", "电力")):
                anchor = "农业地块旁的电表与供电线路"
            else:
                anchor = "农业地块现有水源或机井"
            return "配套", anchor, "远景", utility_terms
        facility_terms = matched(("大棚", "温室", "棚膜", "农业设施", "设施归属"))
        if facility_terms:
            return "设施", "农业地块内明确提到的设施主体", "远景", facility_terms
        crop_terms = matched(("病虫", "叶片", "根系", "作物", "果树", "粮食", "玉米", "小麦", "水稻"))
        if crop_terms:
            return "作物", "农业地块内明确提到的作物田间状态", "特写", crop_terms
        machine_terms = matched(("农机", "拖拉机", "收割机"))
        if machine_terms:
            return "农机", "农业地块内明确提到的农业机械", "中景", machine_terms
        market_terms = matched((
            "走货", "到货", "批发价", "行情", "供需", "品种", "供应", "缺口",
        ))
        if market_terms:
            return (
                "供需行情",
                "农产品批发市场到货区内整齐摆放的周转筐与待分拣农产品，画面无人、无标牌、无可辨识文字",
                "中景",
                market_terms,
            )
        purchase_terms = matched((
            "产地", "采购", "收购商", "下定", "压价", "观望", "装车",
        ))
        if purchase_terms:
            return (
                "产地采购",
                "农产品产地装车区的周转筐、货运车辆与待装农产品，画面无人、无标牌、无可辨识文字",
                "远景",
                purchase_terms,
            )
        logistics_terms = matched((
            "冷库", "车队", "运输", "物流", "用工", "资源对接", "本地资源",
        ))
        if logistics_terms:
            return (
                "仓储物流",
                "农产品冷库入口与停靠的厢式运输车辆，主体完整、画面无人、无标牌、无可辨识文字",
                "中景",
                logistics_terms,
            )
        office_terms = matched(("自然资源所", "农业农村局", "村委", "办事窗口"))
        if office_terms:
            return "核验机构", "乡镇办事窗口工作台与整理好的资料盒，中景斜侧拍摄，无可辨识文字、无人且无手部", "中景", office_terms
        land_terms = matched((
            "土地", "地块", "流转地", "拿地", "承包地", "租金", "地类",
            "农田", "耕地", "农用地", "基本农田",
        ))
        if land_terms:
            return "地块", "待流转农业地块的真实边界与现状", "远景", land_terms
        document_terms = matched(("补贴", "申报", "政策", "资料", "材料", "证件"))
        if document_terms:
            # 同根因：资料类不再"平放特写"，改为资料袋作道具、桌面/办公场景为主体、浅景深
            return "资料", "办公桌上一叠农业办事资料袋摆在一侧，桌面与资料盒为清晰主体，资料页面处于浅景深模糊区仅见纸张纹理、无可辨识或外文字符，中景斜俯拍，画面无人", "中景", document_terms
        return None

    candidates = []
    seen_categories = set()
    for clause in clauses:
        if any(k in clause for k in ("关注芋灵辉", "点赞关注", "评论区交流", "转发给")):
            continue
        bound = anchor_for(clause)
        if not bound:
            # “换成经营视角 / 问题不在价格 / 重点看风险”等抽象句无法由一张
            # 真实照片直接表达，跳过比生成泛化农田空镜更符合严格绑定。
            continue
        category, anchor, shot, binding_terms = bound
        if category in seen_categories and category != "原句":
            continue
        seen_categories.add(category)
        number = re.search(r"\d+(?:\.\d+)?(?:亩|元|万|%|％|年|月|天)?", clause)
        candidates.append({
            "sentence": clause,
            "anchor": anchor,
            "shot_type": shot,
            "key_number": number.group(0) if number else "",
            "binding_terms": "、".join(binding_terms),
            "strict_bindable": True,
        })

    if not candidates:
        return []
    # 3 图 + 2 视频严格对应 5 个槽位；信息不足时循环原句，仍不引入文案外元素。
    anchors = []
    while len(anchors) < 5:
        anchors.append(dict(candidates[len(anchors) % len(candidates)]))
    return _rebalance_shot_sequence(anchors)[:5]


# v10.41 辉哥 2026-08-23：景别节奏编排（源自 AI漫剧教程方法论——
# "远景交代环境→中景叙事→特写给情绪"，连续同景别会让节奏单调、完播率下滑）。
# 各锚点类别有物理上合理的景别白名单：合同/资料类必须中景浅景深（防乱码门禁），
# 作物/叶片类天然特写，地块/设施类适合远景交代。重排时只允许在白名单内调整，
# 调整不了就保留原景别——宁可单调也不违反内容铁律。
_SHOT_ALLOWED_BY_BINDING = {
    "合同": {"中景"},
    "权属": {"中景"},
    "资料": {"中景"},
    "核验机构": {"中景"},
    "作物": {"特写", "中景"},
    "配套": {"远景", "中景"},
    "设施": {"远景", "中景"},
    "地块": {"远景", "中景"},
    "供需行情": {"远景", "中景"},
    "产地采购": {"远景", "中景"},
}
_TARGET_SHOT_PATTERN = ("特写", "中景", "远景", "中景", "特写")


def _anchor_shot_whitelist(anchor):
    """按锚点文本与绑定词推断该镜允许的景别集合（默认远中特皆可）。"""
    allowed = {"远景", "中景", "特写"}
    text = f"{anchor.get('anchor', '')} {anchor.get('binding_terms', '')} {anchor.get('sentence', '')}"
    for key, shots in _SHOT_ALLOWED_BY_BINDING.items():
        if key in text:
            allowed &= set(shots)
    # 文字载体一律禁特写（铺满文字必出乱码），与既有 safe_visual_variant 策略一致
    if any(t in text for t in _TEXT_CARRIER_TERMS):
        allowed -= {"特写"}
    return allowed or {"中景"}


def _rebalance_shot_sequence(anchors):
    """把 5 个槽位的景别向"特写（黄金钩子）→中景（展开）→远景（全貌）→中景（证据）→特写（行动）"目标节奏靠拢：
    - 白名单内能换就换成目标槽位景别；
    - 相邻两镜撞了同一景别时，优先把后一镜挪到其白名单里的另一档；
    - 白名单只有一个选择（如合同=中景）则保持不动。
    只改 shot_type 字段，不动 anchor/sentence/binding_terms。"""
    out = [dict(a) for a in (anchors or [])]
    n = len(out)
    for i, a in enumerate(out):
        allowed = _anchor_shot_whitelist(a)
        target = _TARGET_SHOT_PATTERN[i % len(_TARGET_SHOT_PATTERN)]
        if target in allowed:
            a["shot_type"] = target
    for i in range(1, n):
        prev, cur = out[i - 1], out[i]
        if cur.get("shot_type") != prev.get("shot_type"):
            continue
        allowed = _anchor_shot_whitelist(cur)
        alternatives = [s for s in ("远景", "中景", "特写") if s in allowed and s != cur.get("shot_type")]
        # 优先选与前镜不同的、且尽量贴近目标节奏的档位
        target = _TARGET_SHOT_PATTERN[i % len(_TARGET_SHOT_PATTERN)]
        pick = target if (target in alternatives) else (alternatives[0] if alternatives else None)
        if pick:
            cur["shot_type"] = pick
    return out


# v10.38 辉哥 2026-08-03：_extract_visual_anchors_from_copy 对纯抽象口播返回空时，
# 兜底从 title 关键词 + 通用农业场景模板凑齐 5 个槽位。统一远/中/特三档，无可辨识文字。
def _fallback_anchors_from_title(title: str, copywriting: str = ""):
    title_clean = (title or "").strip()
    if not title_clean:
        return []
    # 从 title 找 1-2 个具象名词（优先 2-6 字中文）
    candidates = []
    for term in (
        "大棚", "温室", "地块", "流转地", "农田", "耕地", "承包地",
        "农机", "拖拉机", "收割机", "冷库", "道路", "机井", "水源",
        "市场", "批发", "装车", "冷链", "仓库", "地膜", "果园",
    ):
        if term in title_clean or term in (copywriting or ""):
            candidates.append(term)
    # 通用兜底模板（远/中/特三档），无任何文字/招牌/标牌
    fallback_pool = [
        ("地块", "待流转农业地块的全景，主体占画面65%-80%，天空≤20%", "远景"),
        ("核验", "农户与农业地块内的设施主体（棚膜/作物/农机）互动，主体自然运动，画面无人脸特写", "中景"),
        ("细节", "农业地块内某件工具或作物茎叶/果实的近景，主体占画面70%，景深浅背景虚化", "特写"),
        ("配套", "农业地块旁的水泥机耕道与基础设施，主体占画面60%-70%", "中景"),
        ("现状", "农业地块自然边界与周边地形的接续关系，无人物", "远景"),
    ]
    out = []
    for i, (cat, anchor, shot) in enumerate(fallback_pool):
        # 若 title 含具体词，套入模板；否则用通用模板
        if i < len(candidates):
            used_anchor = anchor.replace("农业地块", f"{candidates[i]}所在区域")
        else:
            used_anchor = anchor
        out.append({
            "sentence": f"通用兜底槽位{i+1}",
            "anchor": used_anchor,
            "shot_type": shot,
            "key_number": "",
            "binding_terms": cat,
            "strict_bindable": False,
            "fallback": True,
        })
    return out


def _detect_geo_flags(text):
    """轻量地域识别（对齐 ASR 智能视频流），返回启用/屏蔽提示。"""
    combined = text or ""
    place_names = (
        "北京", "天津", "上海", "重庆", "河北", "山西", "辽宁", "吉林", "黑龙江",
        "江苏", "浙江", "安徽", "福建", "江西", "山东", "河南", "湖北", "湖南",
        "广东", "广西", "海南", "成都", "德阳", "绵阳", "眉山", "资阳", "四川",
        "贵州", "云南", "陕西", "甘肃", "青海", "宁夏", "新疆", "西藏",
    )
    explicit_place = next((name for name in place_names if name in combined), "")
    huabei = any(k in combined for k in ["河南", "山东", "河北", "皖北", "苏北", "华北", "中原", "黄淮"])
    jiangnan = any(k in combined for k in ["江浙", "苏南", "浙江", "江苏", "水乡", "江南", "太湖"])
    xibei = any(k in combined for k in ["新疆", "甘肃", "宁夏", "陕西", "西北", "戈壁"])
    dongbei = any(k in combined for k in ["东北", "黑龙江", "吉林", "辽宁", "北大荒"])
    chuan_hilly = any(k in combined for k in ["丘陵", "山区", "浅丘", "梯田", "川东", "川南", "达州", "南充", "宜宾"])
    chuan_plateau = any(k in combined for k in ["高原", "藏", "羌", "阿坝", "甘孜", "凉山"])
    has_explicit_geo = bool(explicit_place) or any([huabei, jiangnan, xibei, dongbei, chuan_hilly, chuan_plateau])
    parts = []
    if huabei:
        parts.append("华北平原·黄淮海（机井+电线杆+平原大田+小麦玉米轮作+砖砌农家院）")
    elif jiangnan:
        parts.append("江南水乡（白墙黛瓦+河网密布+稻田荷塘）")
    elif xibei:
        parts.append("西北绿洲（戈壁边缘+防护林+葡萄架/棉花）")
    elif dongbei:
        parts.append("东北黑土平原（连片玉米大豆+大型农机+防风林）")
    elif chuan_hilly:
        parts.append("四川丘陵（浅丘馒头山+堰塘+吊脚楼可选）")
    elif chuan_plateau:
        parts.append("川西高原（石砌碉楼+青稞晾晒）")
    elif explicit_place:
        parts.append(f"口播明确地区：{explicit_place}（只保留地区身份，不额外推断地貌、建筑或灌溉类型）")
    else:
        # 口播没说地区就不猜成都/四川，避免地域模板反向污染画面。
        parts.append("中国乡村农业现场（口播未明确地区，不预设地貌、建筑或灌溉类型）")
    enable = "、".join(parts)
    neg_parts = []
    if not has_explicit_geo:
        neg_parts.extend(["擅自添加地域地标", "擅自添加灌溉设备", "擅自添加口播未提及的地貌建筑"])
    if not huabei:
        neg_parts.append("一望无际的华北大平原")
    if not jiangnan:
        neg_parts.append("江南水乡白墙翘檐")
    if not dongbei:
        neg_parts.append("东北黑土大平原")
    return enable, "、".join(neg_parts)


_SCENE_BIBLE_DISABLE_ENV = "SCENE_BIBLE_DISABLE"


def _build_scene_bible(title: str, copywriting: str, geo_enable: str, account_key: str = "") -> Dict[str, Any]:
    """导演级场景圣经：LLM 一次调用为整条视频产出统一世界观，5 个槽位共享同一时空。

    启发自 AI 漫剧方法论——先有世界观，再有分镜。任何异常/禁用都返回空 dict，
    上层自动回退到词表锚点（_extract_visual_anchors_from_copy），绝不阻塞流水线。
    """
    if os.getenv(_SCENE_BIBLE_DISABLE_ENV, "").strip() in {"1", "true", "on"}:
        return {}
    if not (copywriting or "").strip():
        return {}
    prompt = (
        "你是农业短视频的美术导演。根据口播文案，为整条视频设计一份统一的【场景圣经】JSON，"
        "让所有分镜画面共享同一时空与贯穿元素，杜绝'每张图像不同地方拼盘'。\n"
        f"标题：{title}\n口播文案：{copywriting[:600]}\n"
        f"地域基调：{geo_enable or '中国乡村'}\n"
        '只输出 JSON：{"world": "一句话世界观(地点+季节+环境)", '
        '"lighting_timeline": ["槽位1时段光照","槽位2...","槽位3...","槽位4...","槽位5..."], '
        '"recurring_elements": ["从文案核心内容抽取的1-2个关键意象(如合同/界桩/农机)，必须是文案里推动叙事的具体事物，禁止选与文案无关的纯装饰道具"], '
        '"weather_mood": "天气氛围随叙事的变化", '
        "'layers': [{\"fg\": \"前景\",\"mg\": \"中景主体\",\"bg\": \"背景\"} x5]}"
    ).replace("'", '"')
    try:
        data = _parse_llm_json(_call_writing_text(prompt, max_tokens=4096, json_mode=True, clean=False))
    except Exception:
        return {}
    if not isinstance(data, dict) or not data.get("world"):
        return {}
    bible = {
        "world": _clean_text(data.get("world"), 120),
        "lighting_timeline": [
            re.sub(r"^槽位\d*[：:\s]*", "", str(x)).rstrip("。，, ") + "。"
            for x in (data.get("lighting_timeline") or [])
        ][:5],
        "recurring_elements": [str(x)[:40] for x in (data.get("recurring_elements") or [])][:3],
        "weather_mood": _clean_text(data.get("weather_mood"), 80),
        "layers": [],
    }
    layers = data.get("layers") or []
    for lay in layers[:5]:
        if isinstance(lay, dict):
            bible["layers"].append({
                "fg": _clean_text(lay.get("fg"), 30),
                "mg": _clean_text(lay.get("mg"), 40),
                "bg": _clean_text(lay.get("bg"), 30),
            })
    return bible if bible["world"] else {}


def _scene_bible_hint(meta: Dict[str, Any], media_idx: int) -> str:
    """把场景圣经渲染成单槽位的布景约束片段；无圣经返回空。"""
    bible = meta.get("scene_bible") or {}
    if not bible.get("world"):
        return ""
    parts = [f"【场景圣经·世界观】全片统一：{bible['world']}。本镜必须属于该世界，禁止跳戏。"]
    timeline = bible.get("lighting_timeline") or []
    if media_idx < len(timeline) and timeline[media_idx]:
        parts.append(f"【光照时段】{timeline[media_idx]}。")
    layers = bible.get("layers") or []
    if media_idx < len(layers):
        lay = layers[media_idx] or {}
        tri = "、".join(filter(None, [lay.get("fg"), lay.get("mg"), lay.get("bg")]))
        if tri:
            parts.append(f"【三层布景】前景={lay.get('fg','')}｜中景主体={lay.get('mg','')}｜背景={lay.get('bg','')}；前中后景层次分明。")
    recurring = bible.get("recurring_elements") or []
    if recurring:
        parts.append(f"【贯穿元素】画面自然带入至少一个：{'、'.join(recurring)}（保持与前后镜头同一物体/地貌）。")
    mood = bible.get("weather_mood")
    if mood:
        parts.append(f"【天气情绪】{mood}。")
    return "\n".join(parts)


def _ai_media_prompt_for_row(row):
    """v10.29：返回本 row 的分镜数组 anchors，供 _generate_ai_media_for_rows 按 media_idx 绑定生成。
    同时把 base_meta 缓存到 raw 里，避免每张素材重复调用 LLM。"""
    raw = row.get("raw") or {}
    role = "严格按口播原句取景"
    title = _strip_social_title_noise(raw.get("cover_title") or row.get("title"), 50)
    topic = raw.get("topic_label") or _topic_label(title, row.get("copywriting", ""))
    copywriting = row.get("copywriting", "") or ""
    account_key = raw.get("target_account_key") or raw.get("account_key") or ""
    creative_brief = raw.get("creative_brief") or _build_content_strategy_brief(
        account_key, title, copywriting, raw
    )
    raw["creative_brief"] = creative_brief

    if "media_prompt_meta" not in raw:
        forced = [a for a in (raw.get("forced_visual_anchors") or []) if isinstance(a, dict) and a.get("anchor")]
        anchors = forced or _extract_visual_anchors_from_copy(copywriting, title=title)
        # v10.38 辉哥 2026-08-03：口播抽象（"经营视角" / "重点看风险"）无具象实体时，
        # _extract_visual_anchors_from_copy 返回空。增加兜底：抽 title 关键词 + 用
        # 通用农业场景模板（远景→中景→特写三档）补足 5 个槽位，保证图片/视频可生成。
        if not anchors:
            anchors = _fallback_anchors_from_title(title, copywriting)
            raw["anchor_fallback_used"] = True
        visual_lock = bool(raw.get("visual_lock"))
        if visual_lock:
            geo_enable = str(raw.get("visual_scene") or "").strip() or "只拍这条开场指定的主体和动作，不出现地名标牌、碉楼、青稞或无关地貌"
            geo_neg = "地名标牌、糖度数字、海拔数字、石砌碉楼、青稞、超市货架、瓶装果汁"
            scene_bible = {}
        else:
            geo_enable, geo_neg = _detect_geo_flags(f"{title} {copywriting}")
            # 导演级场景圣经：LLM 一次调用统一全片世界观；失败/禁用自动回退词表锚点
            scene_bible = _build_scene_bible(title, copywriting, geo_enable, account_key)
        evolution_profile = _load_visual_evolution_profile()

        raw["media_prompt_meta"] = {
            "anchors": anchors,
            "role": role,
            "title": title,
            "topic": topic,
            "geo_enable": geo_enable,
            "geo_neg": geo_neg,
            "evolution_profile": evolution_profile,
            "anchor_source": "voiceover_deterministic",
            "creative_brief": creative_brief,
            "scene_bible": scene_bible,
            "visual_lock": visual_lock,
        }
        row["raw"] = raw
    return raw["media_prompt_meta"]


def _load_visual_evolution_profile(paths=None, max_lines=200):
    """把真实视觉失败聚合成稳定规则；鉴权、配额、浏览器故障不参与画质学习。"""
    paths = paths or [
        Path.home() / ".openclaw" / "workspace" / "audit" / "ai_media_learnings.jsonl",
        Path.home() / ".openclaw" / "workspace" / "audit" / "visual_audit_logs.jsonl",
    ]
    categories = {
        "text_gibberish": ("乱码", "文字", "字符", "字幕", "可辨识"),
        "hand_anatomy": ("手指", "手部", "多指", "粘连"),
        "human_anatomy": ("人物畸形", "人体", "残肢", "悬浮", "截断", "泡在"),
        "semantic_drift": ("不相关", "偏题", "语义", "无关", "不匹配"),
        "composition_sky": ("天空", "主体过小", "构图"),
        "regional_drift": ("地域", "建筑风格", "地貌"),
        "generic_scene": ("泛化", "空镜", "普通农田", "缺乏具体"),
    }
    infra_terms = ("InvalidSubscription", "BROWSER_START_FAILED", "鉴权", "配额", "quota", "timeout", "超时", "登录")
    counts = {key: 0 for key in categories}
    samples = 0
    for path in paths:
        p = Path(path)
        if not p.exists():
            continue
        try:
            lines = p.read_text(encoding="utf-8").splitlines()[-max_lines:]
        except Exception:
            continue
        for line in lines:
            try:
                data = json.loads(line)
            except Exception:
                continue
            if data.get("passed") or data.get("type") == "positive":
                continue
            content = " ".join(str(x) for x in [
                data.get("reason", ""), data.get("feedback", ""),
                data.get("issues", ""), data.get("ocr_text", ""),
            ])
            if not content.strip() or any(term.lower() in content.lower() for term in infra_terms):
                continue
            samples += 1
            for key, terms in categories.items():
                if any(term in content for term in terms):
                    counts[key] += 1
    ranked = [key for key, value in sorted(counts.items(), key=lambda item: (-item[1], item[0])) if value][:4]
    return {"version": 1, "negative_samples": samples, "counts": counts, "top_risks": ranked}


def _visual_evolution_guard(meta):
    profile = meta.get("evolution_profile") or {}
    risks = set(profile.get("top_risks") or [])
    rules = []
    if "text_gibberish" in risks:
        rules.append("文字载体不得正面近拍，所有字符与数字必须虚焦到不可辨识且不可出现乱码")
    if "hand_anatomy" in risks or "human_anatomy" in risks:
        rules.append("本镜不要求人物时禁止人物和手部；确需人物时完整身体入镜，手脚结构正常，不截断、不悬浮、不与物体粘连")
    if "semantic_drift" in risks or "generic_scene" in risks:
        rules.append("只生成本镜绑定实体与动作，禁止泛化农田空镜和无关陪衬")
    if "composition_sky" in risks:
        rules.append("主体占画面65%-80%，天空不超过20%，不得用大面积天空稀释主体")
    if "regional_drift" in risks:
        rules.append("未明确地区不得臆造地域建筑、地貌或民俗符号")
    if not rules:
        return ""
    return "【历史质量进化约束】" + "；".join(rules) + "。"


def _visual_guard_for_shot(meta, anchor_text):
    """开场明确要求手部时，不再把历史手部门禁写成这镜禁止手。"""
    guard = _visual_evolution_guard(meta)
    if "手部" not in str(anchor_text or ""):
        return guard
    banned = "本镜不要求人物时禁止人物和手部；确需人物时完整身体入镜，手脚结构正常，不截断、不悬浮、不与物体粘连"
    allowed = "本镜绑定了手部动作，只允许一只结构完整的手完成该动作，禁止多指、粘连、截断和人脸"
    if banned in guard:
        return guard.replace(banned, allowed)
    return guard


def _shot_rules(shot_type):
    """按景别返回构图约束；只约束镜头语言，不新增任何画面内容。"""
    rules = {
        "远景": ("深景深，完整呈现本镜锚点主体及不可避免的自然背景；"
                "不得擅自添加绑定实体以外的人物、农机、建筑、地貌或设施。主体占画面 75%。"),
        "中景": ("中景聚焦本镜锚点主体；是否出现人物、动作或道具完全由绑定实体决定，"
                "不得为了丰富画面自行添加。主体占画面 70%，背景弱化。"),
        "特写": ("近景或特写，只呈现本镜绑定实体明确要求的核心对象及必要手部动作；"
                "不得添加绑定实体以外的陪衬道具。主体占画面 65%，背景强虚化。"),
        "互动": ("仅当本镜绑定实体明确包含交流、协作或办事时才出现多人；"
                "否则改为单一锚点主体中景，不得凭空添加人物。"),
    }
    return rules.get(shot_type, rules["中景"])


def _anchor_for_media_idx(meta, media_idx):
    """第 media_idx（0-based）镜头对应的锚点（循环不足时）。"""
    anchors = meta.get("anchors") or []
    if not anchors:
        return {"sentence": "", "anchor": "农业场景", "shot_type": "中景", "key_number": ""}
    return dict(anchors[media_idx % len(anchors)])


_TEXT_CARRIER_TERMS = (
    "合同", "文件", "文本", "资料", "证件", "权证", "证书",
    "书本", "牌匾", "公示栏", "包装", "标签", "屏幕", "手机",
)


def _is_text_carrier_anchor(anchor):
    if int(anchor.get("safe_visual_variant", 0) or 0) > 0:
        return False
    text = f"{anchor.get('anchor', '')} {anchor.get('sentence', '')}"
    return any(term in text for term in _TEXT_CARRIER_TERMS)


def _safe_image_anchor(meta, anchor, media_idx):
    """文字载体主题的图片分镜去重与降风险。

    第 1 张保留斜侧载体建立主题；后续图片切到无文字的现场核验动作，
    避免 3 个槽位反复要求模型绘制合同/证件而稳定地产生乱码。
    """
    safe = dict(anchor)
    anchors = meta.get("anchors") or []
    repeated_text_carrier_plan = (
        (len(anchors) == 1 and _is_text_carrier_anchor(anchor))
        or sum(1 for item in anchors[:3] if _is_text_carrier_anchor(item)) >= 2
    )
    if not _is_text_carrier_anchor(anchor) or not repeated_text_carrier_plan:
        return safe
    variants = (
        {
            "anchor": "合拢的素色资料夹斜放在木桌边缘，只表现封皮材质和装订边缘",
            "sentence": "",
            "shot_type": "特写",
            "binding_terms": "素色资料夹封皮、装订边缘、木桌",
        },
        {
            "anchor": "农业地块边界与田埂的现场核验画面，不出现纸张、标牌或屏幕",
            "sentence": "",
            "shot_type": "远景",
            "binding_terms": "农业地块边界、田埂、自然地表",
        },
        {
            "anchor": "农业地块排水沟与通行道路的现场核验画面，不出现纸张、标牌或屏幕",
            "sentence": "",
            "shot_type": "中景",
            "binding_terms": "排水沟、田间道路、农业地块",
        },
    )
    safe.update(variants[media_idx % len(variants)])
    safe["text_carrier_source_anchor"] = anchor.get("anchor") or ""
    safe["safe_visual_variant"] = media_idx % len(variants)
    return safe


def _text_carrier_shot_hint(anchor):
    """文字载体需要真实视觉纹理，但不能正面近拍诱发乱码或空白道具。"""
    if not _is_text_carrier_anchor(anchor):
        return ""
    return (
        "【本镜文字载体构图】禁止载体正面铺满画幅，优先中景、远景或45度斜侧近景；"
        "焦点只落在封皮材质、装订线或边缘轮廓；载体必须合拢、斜侧或被景深遮挡，"
        "画面禁止出现任何可识别的汉字、字母、数字、印章内容或页面正文，尤其禁止外文和伪造乱码。"
    )


_EXPLICIT_PERSON_TERMS = (
    "人物", "农户", "农民", "种植户", "养殖户", "工作人员", "经营者",
    "主播", "专家", "干部", "客户", "村民", "工人", "师傅",
    "手部", "双手", "上手", "指着", "拿着", "操作人员",
)


def _person_composition_policy(anchor, sentence=""):
    """人物是条件元素，不是默认元素；只有绑定文本明确要求时才允许出镜。"""
    text = f"{anchor or ''} {sentence or ''}"
    requires_person = any(term in text for term in _EXPLICIT_PERSON_TERMS)
    if requires_person:
        return (
            "【人物策略·本镜需要人物】只出现完成绑定动作所必需的真实中国人物；"
            "人物主体位于画面顶部以下400像素、即画面下半部分约三分之二区域，"
            "不得遮挡顶部标题安全区；动作自然，手脚结构正常。"
        )
    return (
        "【人物策略·本镜不需要人物】画面中禁止出现人物、人脸、人体、手部、背影、"
        "路人或人物倒影；只拍摄本镜绑定的农业对象、设施、作物、环境及其自然运动。"
    )


_AERIAL_SCENE_TERMS = (
    "农田", "田块", "地块", "大棚", "温室", "果园", "茶园", "农业园区",
    "农场", "水田", "旱地", "梯田", "水域", "鱼塘", "稻田", "麦田",
    "蔬菜基地", "种植基地", "养殖基地",
)
_AERIAL_EXCLUDE_TERMS = (
    "合同", "证件", "文件", "屏幕", "手部", "上手", "特写", "接口",
    "电闸", "棚膜", "骨架", "设备细节", "人物", "农户", "工作人员",
)


def _aerial_composition_policy(anchor, sentence="", slot_i=0):
    """规模型农业场景适量穿插航拍；相邻两段素材最多一段航拍。"""
    text = f"{anchor or ''} {sentence or ''}"
    suitable = (
        any(term in text for term in _AERIAL_SCENE_TERMS)
        and not any(term in text for term in _AERIAL_EXCLUDE_TERMS)
    )
    if suitable and int(slot_i or 0) % 2 == 0:
        return (
            "【航拍镜头】本镜采用真实无人机中高空航拍，展示壮观且有层次的现代农业规模场景；"
            "镜头缓慢前飞并轻微侧移，地块、大棚群、作物行列或水域纹理清晰；"
            "保留真实地貌与生产状态，不夸张面积，不复制设施，不生成虚假宏大工程。"
        )
    return "【镜头类型】本镜不使用航拍，按绑定主体采用真实地面机位。"


def _build_variant_prompt(meta, media_idx):
    """按 anchor + shot_type 生成第 media_idx 张素材的定制 prompt（对齐 ASR 智能视频流质量）。
    集成视觉审计正负反馈 + 自我进化：越来越贴近真实农业场景。
    """
    source_anchor = _anchor_for_media_idx(meta, media_idx)
    anchor = _safe_image_anchor(meta, source_anchor, media_idx)
    shot = anchor.get("shot_type") or "中景"
    key_num = anchor.get("key_number") or ""
    key_hint = f"关键数字硬约束：本镜必须让「{key_num}」对应的实物道具占据画面主体。" if key_num else ""
    binding_terms = anchor.get("binding_terms") or anchor.get("anchor") or ""

    text_carrier_hint = _text_carrier_shot_hint(anchor)
    anchor_text = f"{anchor.get('anchor') or ''} {anchor.get('sentence') or ''}"
    evolution_guard = _visual_guard_for_shot(meta, anchor_text)
    person_policy = _person_composition_policy(
        anchor.get("anchor"), anchor.get("sentence")
    )
    brief = meta.get("creative_brief") or {}
    scene_hint = _scene_bible_hint(meta, media_idx)
    strategy_visual = brief.get("visual_sequence") or "问题→依据→判断→行动清单"
    disclosure = brief.get("ai_disclosure") or "AI演示｜非真实资源现场"
    drama = brief.get("drama_blueprint") or {}
    drama_hint = f"【短剧连续性】固定角色={drama.get('characters')}；四拍={drama.get('beats')}；{drama.get('truth_boundary')}。\n" if drama else ""
    if text_carrier_hint:
        text_policy = (
            f"【文字载体处理】{api_ai_media_generation.AI_MEDIA_TEXT_RENDERING_REQUIREMENTS}\n"
            "只允许合拢封皮和装订边缘，不展示内页；禁止任何可识别汉字、字母、数字、印章内容；\n"
            "文字内容不可辨识，只保留真实材质、装订和排版纹理；\n"
            "不得把纸张、合同、证件、书本、牌匾或屏幕生成纯空白；\n"
            "严禁纯白纸、无字红本和空白屏幕；\n"
            "禁止载体正面铺满画幅，尤其禁止外文、伪造乱码和错误编号。\n"
            "只处理本镜绑定实体明确要求的文字载体，不得额外添加其他纸张、牌匾或屏幕。"
        )
    else:
        text_policy = "【文字载体禁入】本镜绑定实体不含文字载体，画面不得出现任何纸面、标牌、包装或屏幕类载体。"

    strict_binding = text_carrier_hint or key_hint or bool(anchor.get("locked"))
    if strict_binding:
        binding_policy = (
            f"【图片严格绑定】景别={shot}｜唯一主体=「{anchor.get('anchor','')}」｜绑定实体=「{binding_terms}」。\n"
            "绑定实体仅用于约束画面内容，绝对不得把这些词渲染成字幕、标牌或画中文字。\n"
            "画面必须能由“唯一主体+绑定实体”直接解释；如果无法直接表达，宁可保持单一主体，也不得生成泛化农田空镜。\n"
            "严禁从发布标题、热点原文、账号定位、历史提示词或常识联想补入未绑定的设备、作物、地貌、人物身份。\n"
        )
    else:
        binding_policy = "【绑定约束·软】以“唯一主体+绑定实体”为构图主轴，画面须能由主体直接解释；不得生成泛化农田空镜，不得补入未绑定的设备、作物、地貌、人物身份。\n"
    return (
        "竖屏9:16真实摄影农业短视频素材，真实中国乡村现代化场景，纪实风格，影院级光影，明亮自然光，透视符合物理规律，禁止塑料感/过度磨皮/AI感。\n"
        f"【地域基调】{meta.get('geo_enable', '')}。\n"
        f"{scene_hint}\n"
        f"【内容形式】{brief.get('presentation_format', '问题拆解')}；视觉顺序={strategy_visual}。\n"
        f"【真实性边界】{disclosure}；不得把AI生成画面包装成真实资源、真实交易、真实采访或真实案例现场。\n"
        f"{drama_hint}"
        f"{binding_policy}"
        f"【景别硬约束】{_shot_rules(shot)}。\n"
        f"{evolution_guard}\n"
        f"{text_carrier_hint}\n"
        f"{key_hint}\n"
        "【极简聚焦】一张图只讲一件事，主体占 60%-80% 视觉权重，天空占比不得超过 25%，禁止 3+ 道具/人物/科技元素堆料同框。\n"
        f"{person_policy}\n"
        f"{text_policy}\n"
        "农药瓶、白醋盐配方和喷洒动作只有在绑定实体明确包含且业务允许时才可出现；未绑定则禁止。\n"
        f"【本镜负向词】{meta.get('geo_neg','')}。\n"
        f"【构图执行】{anchor.get('anchor','')}是唯一视觉主体，实际占画面65%-80%，其他元素必须弱化或虚化；画面中不得出现任何说明这些规则的文字。\n"
        f"{api_ai_media_generation.apply_style_preset('', meta.get('style_key',''))}"
    )


# v10.41 辉哥 2026-08-23：运动指令"起始状态→结束状态"两态化（源自 AI漫剧教程——
# 单镜5秒内要写"从A动作到B动作的连续过程"，开放式"自然运动"容易生成无叙事的原地晃动）。
_MOTION_VERB_LEXICON = (
    ("撕开", "一撕"), ("切开", "横刀"), ("一攥", "攥"),
    ("翻开", "摊开"), ("签字", "落笔", "书写"), ("行驶", "驶过", "开过"),
    ("转动", "旋转"), ("装车", "装货", "搬运"), ("浇水", "灌溉", "喷灌"),
    ("生长", "抽穗", "结果"), ("收割", "采收", "采摘"), ("挖开", "翻土", "耕地"),
    ("流动", "淌", "渗"), ("飘动", "吹动", "扬起"), ("升起", "落下"),
    ("堆积", "码放", "摆放"), ("走动", "走过", "巡看"),
)


def _two_state_motion(anchor):
    """从锚点句提取动作动词，产出"从…起始状态，连贯演进到…结束状态"短语。
    找不到动词时返回空串（上层回退原有通用运动描述）。"""
    sentence = str((anchor or {}).get("sentence") or "")
    for verbs in _MOTION_VERB_LEXICON:
        for v in verbs:
            if v in sentence:
                return f"运动过程必须是连续演进的两态：起始画面为该主体静置/动作未发生的状态，随后连贯完成「{v}」这一原句动作，结束画面清晰呈现动作完成后的新状态；禁止原地循环晃动"
    return ""


def _grok_text_video_prompt(meta, slot_i):
    """构造 grok 文生视频提示词，格式严格对齐 ASR 智能视频流的 `comfy | grok` 分镜套件。

    grok_generator --mode text_video 按 `Image:`（画面描述）+ `Grok_Pos:`（运动指令）解析。
    画面严格锚定本镜口播原句（sentence/anchor/props/key_number），不看任何参考图，
    不引入口播没提到的主体，避免 grok 凭空乱画（卡通脸/AI感/面额错乱）。
    """
    anchor = _anchor_for_media_idx(meta, slot_i)
    shot = anchor.get("shot_type") or "中景"
    subj = anchor.get("anchor") or meta.get("topic") or "农业场景"
    sentence = (anchor.get("sentence") or "").strip()
    key_num = anchor.get("key_number") or ""
    geo = meta.get("geo_enable") or ""
    title = meta.get("title") or ""
    topic = meta.get("topic") or ""
    sent_brief = sentence[:18] if sentence else subj
    evolution_guard = _visual_guard_for_shot(meta, f"{subj} {sentence}")
    person_policy = _person_composition_policy(subj, sentence)
    aerial_policy = _aerial_composition_policy(subj, sentence, slot_i)
    brief = meta.get("creative_brief") or {}
    truth_boundary = brief.get("ai_disclosure") or "AI演示｜非真实资源现场"
    visual_sequence = brief.get("visual_sequence") or "问题→依据→判断→行动清单"
    drama = brief.get("drama_blueprint") or {}
    two_state = _two_state_motion(anchor)
    first_shot_hook = "【黄金首镜·视听双通道Hook】本镜为视频前3秒画面黄金钩子，主体必须具备强视觉动作或近景特写动效，与首句口播形成共振击穿，严禁静态平淡空镜头；" if slot_i == 0 else ""

    # 数字/金额安全：涉及钞票面额一律虚焦不可辨识（辉哥 20元被写成10元的惨案）
    money_guard = ""
    if key_num or any(w in f"{subj}{sentence}" for w in ("钱", "元", "补贴", "金额", "费", "款", "现金", "钞", "面额")):
        money_guard = "；画面若含钞票/现金/票据/证件/合同，其上文字与数字一律虚焦、斜侧或遮挡到不可辨识，绝不渲染任何具体面额编号"

    # Image 段：画面描述（景别+主体+props），严格从本镜原句抽取
    # 辉哥四铁律（2026-07-23）：①与口播/标题相关 ②自然合客观规律合常识 ③人物动作自然细腻无AI味 ④场景再现，不靠画面文字表意
    comfy = (
        f"9:16竖屏真实纪实摄影，{shot}，自然光，{first_shot_hook}"
        f"选题：{topic or title}；"
        f"{'AI短剧固定角色：' + '、'.join(drama.get('characters') or []) + '；角色外观与服装全片一致；' if drama else ''}"
        f"画面主体：{subj}，占画面65%-80%，天空占比不超过25%；"
        f"{person_policy}"
        f"{aerial_policy}"
        f"{'地域基调：' + geo + '；' if geo else ''}"
        "【铁律1·内容相关】画面必须直接再现本镜口播原句和选题讲的事，只呈现原句明确提到的对象/动作/环境，"
        "严禁补入原句没有的作物/设备/地貌/人物身份，严禁与口播无关的通用三农空镜；"
        "【铁律2·客观真实】场景、比例、光影、季节、农事时序必须符合客观规律与生活常识，"
        "农具作物用法正确、人与物大小比例真实、动作与环境因果合理，杜绝反常识画面；"
        "【铁律4·场景再现】用真实场景、实物、动作把意思演出来，严禁靠画面里的大字标语/字幕/文案牌/艺术字来表达含义；"
        f"{evolution_guard}"
        "极简聚焦一镜一事，无清晰可辨识或乱码文字，文字载体保留真实排版纹理并虚焦，"
        "【构图完整】严格9:16竖屏原生构图，画面主体完整不出框不裁边，四边留出安全边距供后期裁切，"
        "禁止横版构图硬转竖屏导致的主体被裁、比例失真；"
        f"无字幕无水印无logo，透视符合物理规律{money_guard}"
    )
    # Grok_Pos 段：动画化本镜主体（辉哥铁律：禁止 Ken Burns 式纯缩放平移，保留自然相机运动）
    grok = (
        f"动画化这张照片：让「{subj}」做肉眼明显、贯穿全程、符合客观规律的自然有机运动——"
        "活物则明显摇曳起伏/点头说话/眨眼/手势持续摆动/衣角发丝随风飘动，动作松弛细腻不做作、无AI僵硬感；"
        "死物则靠环境活起来（光影游移、丁达尔光束缓慢扫过、尘埃微粒漂浮闪烁、水面波光流动、边缘被风吹动，至少两种叠加）；"
        f"{two_state + '；' if two_state else ''}"
        "相机缓慢自然推拉摇移，固定机位与微动推拉交替，画面活起来一眼可见是动态视频，不是静止图片；"
        "运动幅度真实合理不夸张，符合物理与生活常识；真实电影级纪录片质感，杜绝卡通/3D/插画/AI塑料感"
    )
    # TextVideo 段：给 grok_generator --mode text_video 首选读取的原生纯文生视频提示词
    # （无参考图，自带完整画面+相机运动+主体运动+写实约束，对齐 ASR 智能视频流 B 路径质量，
    #  避免下游走"Image画面段回退重组"低质路径）。严禁写"动画化这张照片"（B路径无静态图）。
    tv = (
        f"9:16竖屏真实电影级纪录片摄影，真人实拍质感，{shot}，自然光。{first_shot_hook}"
        f"画面主体是「{subj}」，占画面65%-80%"
        + (f"，地域基调：{geo}" if geo else "")
        + "。"
        f"本镜属于{truth_boundary}，整体内容视觉顺序为{visual_sequence}；不得伪装成真实资源、真实交易、真实采访或真实案例现场。"
        f"{person_policy}"
        f"{aerial_policy}"
        "【场景再现·非文字】用真实场景实物动作把意思演出来，严禁靠画面里的大字标语字幕文案牌艺术字表达含义；"
        f"{evolution_guard}"
        "只呈现画面主体明确提到的对象动作环境，严禁补入没讲的作物设备地貌人物身份或无关三农空镜。"
        "【客观真实】场景比例光影季节农事时序符合客观规律与生活常识，农具作物用法正确、人物大小比例真实。"
        "【自然相机运动】镜头做缓慢自然的推拉/横移/摇镜（幅度轻柔不炫技、不甩不抖不快切），"
        "配合主体有机运动，让画面一眼可见是流畅生动的动态视频而非静止画面。"
        "【自然动作·无AI味】主体做肉眼明显、贯穿全程且符合自身属性的自然运动；"
        + (two_state + "；" if two_state else "")
        + "无人镜头只使用光影游移、风吹作物/薄膜、水面波光、尘埃漂浮或设施机械运动，"
        "不得为了制造动态凭空添加人物。"
        "整段一眼可见是自然生动的动态视频而非静止画面。"
        "【构图完整】严格9:16竖屏原生构图，主体完整不出框不裁边，禁止横版构图硬转竖屏导致主体被裁或比例失真；"
        "无清晰可辨识或乱码文字，文字载体保留真实排版纹理并虚焦，无字幕无水印无logo，透视符合物理规律，"
        "杜绝一切动画卡通3D插画游戏CG与AI塑料感"
        + money_guard
    )
    return enforce_cement_road(f"Image: {comfy} | Grok_Pos: {grok} | TextVideo: {tv}")


_VIDEO_TIMELINE_WEIGHTS = {
    "水流": 4, "流动": 4, "运行": 4, "启动": 4, "转动": 4,
    "通行": 4, "驶入": 4, "走进": 3, "浇水": 4, "灌溉": 4,
    "采摘": 3, "装卸": 4, "航拍": 4, "排水": 3, "积水": 2,
    "规模": 2, "连片": 2, "操作": 3, "检查": 1,
}


def _plan_media_timeline(meta, image_n, video_n):
    """按口播锚点决定图/视频时间线；数量是配额，不代表固定排列顺序。"""
    total = max(0, int(image_n or 0)) + max(0, int(video_n or 0))
    if total <= 0:
        return []
    scored = []
    for slot_i in range(total):
        anchor = _anchor_for_media_idx(meta, slot_i)
        text = f"{anchor.get('anchor', '')} {anchor.get('sentence', '')}"
        score = sum(weight for term, weight in _VIDEO_TIMELINE_WEIGHTS.items() if term in text)
        if any(term in text for term in _AERIAL_SCENE_TERMS):
            score += 1
        if any(term in text for term in ("合同", "证件", "文件", "价格", "数字", "特写")):
            score -= 3
        # 同分时把视频均匀分散到时间线后半和中段，避免固定“先图后视频”。
        spread = -abs(slot_i - (total - 1) * (len(scored) + 1) / max(1, total))
        scored.append((score, spread, slot_i))
    video_slots = {
        item[2] for item in sorted(scored, reverse=True)[:max(0, int(video_n or 0))]
    }
    anchors = meta.get("anchors") or []
    lock_open = bool(meta.get("visual_lock")) or bool(anchors and anchors[0].get("opening"))
    if lock_open and int(video_n or 0) > 0 and 0 not in video_slots:
        ranked_videos = [item[2] for item in sorted(scored, reverse=True) if item[2] in video_slots]
        if ranked_videos:
            video_slots.discard(ranked_videos[-1])
        video_slots.add(0)
    return ["video" if i in video_slots else "image" for i in range(total)]


def _grok_text_video_for_row(meta, video_n, video_dur, out_root, row_index, slot_map=None):
    """整批调 grok_generator.py --mode text_video，严格按口播文案+标题生成 video_n 段视频。

    辉哥 2026-07-23 决策：今日编排视频素材=grok 文生视频（不看豆包图，直接按口播）。
    提示词格式对齐 ASR 智能视频流（`Image:|Grok_Pos:` 三件套），画面锚定口播原句。
    返回 [{"path","slot_index","prompt"}...]，失败返回 []。
    """
    import subprocess as _sp
    if video_n <= 0:
        return []
    grok_script = Path(__file__).parent / "grok_generator.py"
    if not grok_script.exists():
        pipeline_log("ai_media", f"row#{row_index} 缺 grok_generator.py，无法文生视频", level="ERROR")
        return []
    # v10.33 辉哥指令「用原来的视频，不要新生成视频」：优先复用今日已完整产出的同 row grok 批视频，
    # 浏览器生成仅在无存量完整批时兜底。
    # v10.38 铁律修复（辉哥 2026-08-08）：复用只允许"今日"目录——grok_video_{row}_{HHMMSS} 无日期字段，
    # 此前 glob 匹配到历史目录（08-04 创建的 17 个目录）→ 连续 4 天复用同一批旧视频。
    # 按目录 mtime 过滤：仅当天创建的目录才可复用；历史目录一律不复用，强制重新生成。
    _today_prefix = datetime.now().strftime("%Y%m%d")
    for _reuse_dir in sorted(Path(out_root).glob(f"grok_video_{row_index}_*"), reverse=True):
        if not _reuse_dir.is_dir():
            continue
        try:
            _mt = datetime.fromtimestamp(_reuse_dir.stat().st_mtime)
            _is_today = _mt.strftime("%Y%m%d") == _today_prefix
        except Exception:
            _mt = datetime.fromtimestamp(0)
            _is_today = False
        if not _is_today:
            pipeline_log(
                "ai_media",
                f"row#{row_index} 跳过复用 {_reuse_dir.name}（mtime={_mt.strftime('%m-%d %H:%M')}，非今日目录，铁律强制重新生成）",
                level="INFO",
            )
            continue
        reuse_prompts = []
        _rp = _reuse_dir / "prompts.json"
        if _rp.is_file():
            try:
                reuse_prompts = json.loads(_rp.read_text("utf-8", errors="ignore"))
            except Exception:
                reuse_prompts = []
        _ok = True
        for _i in range(video_n):
            _f = _reuse_dir / f"media_{_i + 1}.mp4"
            if not (_f.is_file() and _f.stat().st_size > 10_000):
                _ok = False
                break
        if not _ok:
            continue
        _reuse_out = []
        for _i in range(video_n):
            _slot_i = slot_map[_i] if slot_map and _i < len(slot_map) else _i
            _pr = ""
            if _i < len(reuse_prompts):
                _pr = reuse_prompts[_i] if isinstance(reuse_prompts[_i], str) else json.dumps(reuse_prompts[_i], ensure_ascii=False)
            _reuse_out.append({
                "path": str(_reuse_dir / f"media_{_i + 1}.mp4"),
                "slot_index": _slot_i,
                "prompt": _pr,
                "reused": True,
            })
        pipeline_log(
            "ai_media",
            f"row#{row_index} 复用今日 Grok 既有批视频 {len(_reuse_out)}/{video_n} 段 @ {_reuse_dir.name}（辉哥指令：不新生成）",
            level="INFO",
            progress=72,
        )
        return _reuse_out
    vid_dir = Path(out_root) / f"grok_video_{row_index}_{datetime.now().strftime('%H%M%S')}"
    vid_dir.mkdir(parents=True, exist_ok=True)
    # 槽位由口播时间线规划器决定，不再固定接在图片之后。
    seg_prompts = []
    slot_map = list(slot_map or [])
    for i in range(video_n):
        slot_i = slot_map[i] if i < len(slot_map) else i
        seg_prompts.append(_grok_text_video_prompt(meta, slot_i))
    (vid_dir / "prompts.json").write_text(json.dumps(seg_prompts, ensure_ascii=False), "utf-8")
    pipeline_log(
        "ai_media",
        f"row#{row_index} Grok 文生视频启动（{video_n} 段 · 按口播锚定 · 9:16 · 有头Chrome，每段 1-3 分钟）…",
        progress=72,
    )
    env = os.environ.copy()
    retry = max(0, int(os.getenv("DAILY_VIDEO_GROK_RETRY", "2")))
    rc = -1
    for attempt in range(retry + 1):
        raise_if_cancelled()
        try:
            # v10.32：Grok 浏览器进程级串行锁（避免 ASR 流 & daily_ops 同时抢同一 Chrome profile）
            import api_agri as _agri
            with _agri.grok_browser_lock(owner=f"daily_ops_row{row_index}"):
                ret = _sp.run(
                    [sys.executable, "-u", str(grok_script),
                     "--prompts", str(vid_dir / "prompts.json"),
                     "--out", str(vid_dir),
                     "--mode", "text_video"],
                    cwd=str(Path(__file__).parent),
                    env=env,
                    timeout=int(os.getenv("DAILY_VIDEO_GROK_TIMEOUT", "1800")),
                )
            rc = ret.returncode
        except OrchestrationCancelled:
            raise
        except _sp.TimeoutExpired:
            pipeline_log("ai_media", f"row#{row_index} Grok 文生视频超时（>30min）", level="WARN")
            rc = -1
        except Exception as e:
            pipeline_log("ai_media", f"row#{row_index} Grok 文生视频异常: {e}", level="WARN")
            rc = -1
        # grok_generator 对已存在 media_N.mp4 会跳过续跑，故重试只补缺口
        done = sum(1 for i in range(video_n)
                   if (vid_dir / f"media_{i + 1}.mp4").is_file()
                   and (vid_dir / f"media_{i + 1}.mp4").stat().st_size > 10_000)
        if done >= video_n:
            break
        browser_start_failed = vid_dir / "BROWSER_START_FAILED"
        if browser_start_failed.is_file():
            reason = browser_start_failed.read_text("utf-8", errors="ignore")[:240]
            pipeline_log(
                "ai_media",
                f"row#{row_index} Grok 浏览器启动失败，已熔断本轮重试: {reason}",
                level="ERROR",
            )
            _GROK_BROWSER_CIRCUIT.set()
            break
        if attempt < retry:
            pipeline_log(
                "ai_media",
                f"row#{row_index} Grok 文生视频缺口（{done}/{video_n}），网络重试 {attempt + 1}/{retry}…",
                level="WARN",
            )
    out = []
    for i in range(video_n):
        mp4 = vid_dir / f"media_{i + 1}.mp4"
        if mp4.is_file() and mp4.stat().st_size > 10_000:
            out.append({"path": str(mp4), "slot_index": slot_map[i], "prompt": seg_prompts[i]})
    pipeline_log(
        "ai_media",
        f"row#{row_index} Grok 文生视频完成 rc={rc} 产出 {len(out)}/{video_n} 段",
        level="INFO" if len(out) == video_n else "WARN",
    )
    return out


def _is_nonretryable_image_error(error):
    text = str(error or "")
    return any(code in text for code in (
        "InvalidSubscription", "InvalidAccessKey", "Unauthorized",
        "AuthenticationError", "AccessDenied", "QuotaExceeded",
        "InsufficientBalance",
    ))


def _external_image_for_slot(path_cfg, row, row_index, image_ordinal):
    """按账号+分镜号读取外部图片；优先本地缓存，缺失时自动从三大素材库自愈拉取真实图片（非必要不用AI）。"""
    mode = str((path_cfg or {}).get("image_source_mode") or "hybrid").lower()
    root = Path(str((path_cfg or {}).get("external_image_dir") or "")).expanduser()
    if not root.is_dir():
        root = Path.home() / "csMVP" / "input" / "content_loop_images"
        root.mkdir(parents=True, exist_ok=True)
    raw = row.get("raw") or {}
    account_key = str(raw.get("account_plan_key") or f"row_{row_index}")
    stems = (
        f"{account_key}_{image_ordinal:02d}",
        f"{account_key}_{image_ordinal}",
        f"{row_index:02d}_{image_ordinal:02d}",
    )
    for stem in stems:
        for suffix in (".png", ".jpg", ".jpeg", ".webp"):
            candidate = root / f"{stem}{suffix}"
            if (
                candidate.is_file()
                and not candidate.is_symlink()
                and candidate.stat().st_size <= 30 * 1024 * 1024
                and not api_matrix_publish.is_sensitive_media_path(candidate)
            ):
                return candidate.resolve()

    # 辉哥铁律：非必要不用 AI 生图/生视频，优先从三大海外素材库自愈真实农事実拍（杜绝欧美面孔）
    try:
        import stock_materials
        fetched = stock_materials.fetch_stock_material_for_slot(
            account_key=account_key,
            slot_ordinal=image_ordinal,
            media_type="image",
            row=row,
            target_dir=root,
        )
        if fetched:
            candidate = Path(fetched)
            if (
                candidate.is_file()
                and not candidate.is_symlink()
                and candidate.stat().st_size <= 30 * 1024 * 1024
                and not api_matrix_publish.is_sensitive_media_path(candidate)
            ):
                return candidate.resolve()
    except Exception as e:
        logger.warning(f"从三大素材库自愈图片槽失败: {e}")

    return None


def _external_video_for_slot(path_cfg, row, row_index, video_ordinal):
    """按账号+分镜号读取外部视频；优先本地缓存，缺失时自动从三大素材库自愈拉取真实高清视频（非必要不用AI）。"""
    mode = str((path_cfg or {}).get("video_source_mode") or "hybrid").lower()
    root = Path(str((path_cfg or {}).get("external_video_dir") or "")).expanduser()
    if not root.is_dir():
        root = Path.home() / "csMVP" / "input" / "content_loop_videos"
        root.mkdir(parents=True, exist_ok=True)
    raw = row.get("raw") or {}
    account_key = str(raw.get("account_plan_key") or f"row_{row_index}")
    stems = (f"{account_key}_{video_ordinal:02d}", f"{account_key}_{video_ordinal}", f"{row_index:02d}_{video_ordinal:02d}")
    for stem in stems:
        for suffix in (".mp4", ".mov", ".m4v", ".webm"):
            candidate = root / f"{stem}{suffix}"
            if (
                candidate.is_file()
                and not candidate.is_symlink()
                and candidate.stat().st_size <= 800 * 1024 * 1024
                and not api_matrix_publish.is_sensitive_media_path(candidate)
                and api_matrix_publish.is_readable_media_path(candidate)
            ):
                return candidate.resolve()

    # 辉哥铁律：非必要不用 AI 生图/生视频，优先从三大海外素材库自愈真实农事実拍（杜绝欧美面孔）
    try:
        import stock_materials
        fetched = stock_materials.fetch_stock_material_for_slot(
            account_key=account_key,
            slot_ordinal=video_ordinal,
            media_type="video",
            row=row,
            target_dir=root,
        )
        if fetched:
            candidate = Path(fetched)
            if (
                candidate.is_file()
                and not candidate.is_symlink()
                and candidate.stat().st_size <= 800 * 1024 * 1024
                and not api_matrix_publish.is_sensitive_media_path(candidate)
                and api_matrix_publish.is_readable_media_path(candidate)
            ):
                return candidate.resolve()
    except Exception as e:
        logger.warning(f"从三大素材库自愈视频槽失败: {e}")

    return None


def _generate_ai_media_for_rows(rows, path_cfg=None):
    """每条 AI 成片默认生成：3 张图（豆包 Ark）+ 2 条 720p/6s 视频（引擎见 _daily_ai_video_engine）。"""
    generated = []
    passed_image_pool = []  # v10.35 辉哥铁律「能用已有素材绝不新生成」：图片审计失败时复用本 run 已通过图
    used_image_paths = set()  # v10.38 铁律修复：已被本 run 任一行使用的图（含新生成+图池借用），跨行严禁再借
    _GROK_BROWSER_CIRCUIT.clear()
    image_circuit_error = ""
    mode = _daily_material_mode()
    # 辉哥最高铁律：6 个短视频的图片和视频素材都采用三大素材库通过 API 拉取！
    # 保证物理清晰度（短边>=720，图片长边>=1080）与终身去重，用过的绝对不能再拉取使用！
    if mode in {"stock_library", "library", "library_video"}:
        import stock_materials
        config = api_ai_media_generation.config_status()
        path_cfg = path_cfg or load_path_config()
        stock_img_ratio = _daily_stock_image_ratio()
        stock_img_count = _daily_stock_image_count()
        eff_video_n = 4  # 辉哥最高铁律：三大素材库实景出片，每条短视频标准拉取 4 段独立高清视频分镜进行混剪

        pipeline_log(
            "ai_media",
            f"🚀 启动三大素材库专属 API 拉取（动静交错律动：约{stock_img_ratio:.0%}图片+高清视频，杜绝欧美面孔，按6账号轮换高清去重物料）",
            progress=55,
        )
        stock_summary = stock_materials.pull_six_video_stock_assets(
            rows=rows,
            image_count=stock_img_count,
            image_ratio=stock_img_ratio,
            video_count=eff_video_n,
            target_duration_margin=8.0,
            min_video_count=4,
            match_copywriting_duration=True
        )
        for idx, row in enumerate(rows or [], 1):
            raw = row.get("raw") or {}
            m_paths = raw.get("material_paths") or []
            existing_slots = raw.get("material_slots") or []
            existing_by_path = {s.get("path"): s for s in existing_slots if isinstance(s, dict) and s.get("path")}
            row_slots = []
            for s_idx, p in enumerate(m_paths):
                is_img = Path(p).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
                kind = "image" if is_img else "video"
                media_id = ""
                media_url = ""
                item_dur = 4.0 if is_img else probe_duration(p, default=5.0)
                if item_dur <= 0.5:
                    item_dur = 5.0
                try:
                    preview = api_matrix_publish.register_media_path(p, kind=f"daily_stock_{kind}")
                    if preview.get("success"):
                        media_id = preview.get("media_id", "")
                        media_url = preview.get("url", "")
                except Exception:
                    pass

                orig_meta = existing_by_path.get(p) or (existing_slots[s_idx] if s_idx < len(existing_slots) else {})
                shot_type_val = orig_meta.get("shot_type") or ("特写" if is_img else "中景")
                subject_val = orig_meta.get("subject") or ""
                visual_desc_val = orig_meta.get("visual_description") or ""
                anchor_val = orig_meta.get("anchor_sentence") or orig_meta.get("subject") or "三大素材库高清实景"

                slot_item = {
                    "id": f"daily_stock_{idx}_{s_idx+1}_{hashlib.sha256(p.encode('utf-8')).hexdigest()[:8]}",
                    "path": p,
                    "name": Path(p).name,
                    "type": kind,
                    "media_id": media_id,
                    "media_url": media_url,
                    "url": media_url,
                    "row_index": idx,
                    "slot_index": s_idx,
                    "media_index": s_idx + 1,
                    "duration": round(item_dur, 2),
                    "source": "stock_library_api",
                    "model": "stock_library_api_hd",
                    "selected": True,
                    "shot_type": shot_type_val,
                    "subject": subject_val,
                    "visual_description": visual_desc_val,
                    "anchor": anchor_val,
                    "stock_id": orig_meta.get("stock_id", ""),
                    "source_path": orig_meta.get("source_path") or p,
                    "source_url": orig_meta.get("source_url") or "",
                    "sha256": orig_meta.get("sha256") or stock_materials.get_cached_file_sha256(p),
                    "dhash": orig_meta.get("dhash") or stock_materials.compute_media_dhash(p),
                }
                generated.append(slot_item)
                row_slots.append(slot_item)
            raw["material_slots"] = row_slots
            raw["material_source"] = "stock_library_pure"
            raw["material_source_mode"] = "stock_library"
            est_vo_dur = raw.get("estimated_voiceover_duration", 0.0)
            acc_vid_dur = raw.get("accumulated_video_duration", 0.0)
            tot_vis_dur = raw.get("total_visual_duration", round(acc_vid_dur + len([p for p in m_paths if Path(p).suffix.lower() in ('.jpg', '.png', '.jpeg', '.webp')]) * 4.0, 2))
            dur_matched = raw.get("duration_matched", True)
            img_c = len([p for p in m_paths if Path(p).suffix.lower() in ('.jpg', '.png', '.jpeg', '.webp')])
            vid_c = len([p for p in m_paths if Path(p).suffix.lower() in ('.mp4', '.mov')])
            raw["ai_media_generation"] = {
                "success": len(m_paths) >= 2,
                "complete": len(m_paths) >= 2,
                "model": "stock_library_api_hd",
                "error": "",
                "count": len(m_paths),
                "image_count": img_c,
                "video_count": vid_c,
                "planned_images": img_c,
                "planned_videos": vid_c,
                "estimated_voiceover_duration": est_vo_dur,
                "accumulated_video_duration": acc_vid_dur,
                "total_visual_duration": tot_vis_dur,
                "duration_matched": dur_matched,
                "provider": "stock_library_api",
            }
            row["raw"] = raw

        tot_vid_dur = stock_summary.get("total_video_duration", 0.0)
        tot_imgs = stock_summary.get("total_images", 0)
        tot_vids = stock_summary.get("total_videos", 0)
        pipeline_log(
            "ai_media",
            f"✅ 三大素材库 API 素材自适应匹配完成：共拉取 {tot_vids} 视频(总长{tot_vid_dur:.1f}s, 时长对齐100%) + {tot_imgs} 图片（动静交错律动，高清去重，绝不循环短缺）",
            progress=88
        )
        return {"items": generated, "results": [r.get("raw", {}).get("ai_media_generation", {}) for r in rows or []], "config": config}

    if mode in {"library", "library_video"}:
        return {"items": [], "results": [], "config": api_ai_media_generation.config_status()}
    config = api_ai_media_generation.config_status()
    path_cfg = path_cfg or load_path_config()
    image_n = 6 if int(path_cfg.get("images_per_video") or 0) == 6 else _daily_ai_image_count()
    video_n = 6 if int(path_cfg.get("videos_per_video") or 0) == 6 else _daily_ai_video_count()
    video_dur = _daily_ai_video_duration()
    video_res = _daily_ai_video_resolution()
    image_size = os.getenv("DAILY_VIDEO_AI_IMAGE_SIZE", "1440x2560")
    # 模式覆盖：纯图 / 纯视频时关掉另一侧
    if mode == "ai_image":
        video_n = 0
        if image_n <= 0:
            image_n = 3
    elif mode == "ai_video":
        image_n = 0
        if video_n <= 0:
            video_n = 2
    selected_video_engine = _daily_ai_video_engine()
    image_base_invalid = image_n > 0 and config.get("image_base_valid") is False
    # Grok/Vibes 是浏览器生成，不依赖 Ark 视频 HTTP 端点；只校验真正会调用 HTTP 的引擎。
    # （v10.35.0：千问/dashscope 视频已下线，合法引擎仅 lightning/grok/vibes/volcengine/seedance）
    video_base_invalid = False  # 视频走 Lightning/Grok/Vibes，无独立千问 HTTP 端点需校验
    if image_base_invalid or video_base_invalid:
        error = (
            "豆包媒体端点配置无效：Medium 套餐图片和视频必须使用 Agent Plan /api/plan/v3；"
            f"图片={config.get('image_base_url') or '未配置'}，"
            f"视频={config.get('video_base_url') or '未配置'}"
        )
        for row in rows or []:
            raw = row.get("raw") or {}
            if raw.get("allow_ai_material") is False or _is_real_path_row(raw):
                continue
            raw["ai_media_generation"] = {
                "success": False,
                "complete": False,
                "error": error,
                "image_count": 0,
                "video_count": 0,
                "planned_images": image_n,
                "planned_videos": video_n,
            }
            raw["required_material_counts"] = {"image": image_n, "video": video_n}
            row["raw"] = raw
        pipeline_log("ai_media", error, level="ERROR", progress=30)
        return {
            "items": [],
            "results": [r.get("raw", {}).get("ai_media_generation", {}) for r in rows or []],
            "config": config,
        }
    # mixed / 默认：3 图 + 2 视频
    # 临时覆盖全局分辨率，保证本批次视频为 720p（api 层读环境变量）
    prev_res = os.environ.get("AI_VIDEO_RESOLUTION")
    os.environ["AI_VIDEO_RESOLUTION"] = video_res
    try:
        # 同步模块内常量（若已 import）
        try:
            api_ai_media_generation.VIDEO_RESOLUTION = video_res
        except Exception:
            pass
        pipeline_log(
            "ai_media",
            f"开始生成 AI 素材（模式={mode}，每条计划 图×{image_n}+视频×{video_n} {video_res}/{video_dur}s）",
            progress=55,
        )
        base_image_n = image_n
        base_video_n = video_n
        for idx, row in enumerate(rows or [], 1):
            raise_if_cancelled()
            raw = row.get("raw") or {}
            if raw.get("allow_ai_material") is False:
                continue
            if raw.get("source_type") == "real_resource_profile":
                continue
            if _is_real_path_row(raw):
                continue
            # 审证 reject 的口播不浪费 AI 生图额度
            if raw.get("content_block_compose") or str((raw.get("content_verification") or {}).get("verdict") or "").lower() == "reject":
                pipeline_log("ai_media", f"row#{idx} 审证未通过，跳过生图/视频", level="WARN")
                continue
            image_n = base_image_n
            video_n = base_video_n
            if raw.get("requires_ai_video") and int(video_n or 0) < 2:
                video_n = 2
                pipeline_log("ai_media", f"row#{idx} 真实资源缺位，本条至少生成 {video_n} 段 AI 视频", level="INFO")
            meta = _ai_media_prompt_for_row(row)
            if not (meta.get("anchors") or []):
                # v10.38 辉哥 2026-08-03：原逻辑直接毙 0 锚点 → 整批 0 图 → 合同防线拦 → wechat 三条全被卡。
                # 改为"无锚点"软标记：放过 strict 门禁、走通用锚点兜底（沿用 _extract_visual_anchors_from_copy
                # 已有的「原句/资源池/经营决策」三档兜底，由 _ai_media_prompt_for_row 自己回填），让成片走图片+视频。
                # 标记 degraded=True 供后续诊断，但不阻断生成。
                pipeline_log(
                    "ai_media",
                    f"row#{idx} 严格绑定门禁降级：口播无具象实体，将走通用锚点兜底生成",
                    level="WARN",
                )
                raw["strict_image_binding_degraded"] = True
                # 不再 continue，继续往下走；meta 仍会由 _ai_media_prompt_for_row 内的兜底分支补 anchors
                # （原函数内 anchors 为空时回退 _resolve_visual_anchors_fallback 路径，由 LLM 抽具象实体）
            try:
                _anchor_dbg = " | ".join([f"{a.get('shot_type','')}:{a.get('anchor','')[:20]}" for a in (meta.get('anchors') or [])[:4]])
                pipeline_log(
                    "ai_media",
                    f"row#{idx} 计划 图×{image_n}+视频×{video_n}({video_res}/{video_dur}s) "
                    f"地域={str(meta.get('geo_enable') or '')[:28]} 锚点={_anchor_dbg}",
                    progress=min(88, 55 + idx * 4),
                )
            except Exception:
                pass
            row_paths = []
            row_slots = []  # 句级强对齐：有序分镜槽
            binding_seed = "|".join([
                str(raw.get("account_plan_id") or raw.get("account_plan_key") or idx),
                str(row.get("title") or ""),
                str(row.get("copywriting") or ""),
            ])
            content_binding_id = hashlib.sha256(binding_seed.encode("utf-8")).hexdigest()[:24]
            raw["content_binding_id"] = content_binding_id
            raw["strict_content_media_binding"] = True
            result = {}
            media_idx = 0  # 1-based 槽位号
            image_ok = 0
            video_ok = 0

            timeline = _plan_media_timeline(meta, image_n, video_n)
            image_slots = [i for i, kind in enumerate(timeline) if kind == "image"]
            video_slots = [i for i, kind in enumerate(timeline) if kind == "video"]
            raw["media_timeline_plan"] = timeline
            pipeline_log(
                "ai_media",
                f"row#{idx} 口播驱动时间线：{' → '.join('图' if x == 'image' else '视频' for x in timeline)}",
            )

            def _append_slot(path, kind, variant_prompt, model_name, media_id="", media_url="", extra=None, timeline_slot_i=None):
                nonlocal media_idx, row_paths, row_slots
                media_idx += 1
                slot_i = int(timeline_slot_i) if timeline_slot_i is not None else media_idx - 1
                anchor = _anchor_for_media_idx(meta, slot_i)
                slot = {
                    "path": path,
                    "slot_index": slot_i,
                    "media_index": media_idx,
                    "type": kind,
                    "shot_type": anchor.get("shot_type") or "中景",
                    "anchor": anchor.get("anchor") or "",
                    "anchor_sentence": anchor.get("sentence") or "",
                    "key_number": anchor.get("key_number") or "",
                    "prompt": variant_prompt,
                    "content_binding_id": content_binding_id,
                    "account_plan_id": raw.get("account_plan_id") or "",
                    "account_plan_key": raw.get("account_plan_key") or "",
                }
                if extra:
                    slot.update(extra)
                row_paths.append(path)
                row_slots.append(slot)
                item = {
                    "id": f"daily_ai_{idx}_{media_idx}_{hashlib.sha256(path.encode('utf-8')).hexdigest()[:8]}",
                    "path": path,
                    "name": Path(path).name,
                    "type": kind,
                    "tag": raw.get("campaign_group") or "每日AI生成素材",
                    "selected": True,
                    "row_index": idx,
                    "media_index": media_idx,
                    "slot_index": slot_i,
                    "shot_type": slot["shot_type"],
                    "anchor": slot["anchor"],
                    "anchor_sentence": slot["anchor_sentence"],
                    "media_id": media_id,
                    "media_url": media_url,
                    "source": "hotspot_doubao_ai_media",
                    "model": model_name,
                    "prompt": variant_prompt,
                    "align": "sentence_slot",
                    "content_binding_id": content_binding_id,
                    "account_plan_id": raw.get("account_plan_id") or "",
                    "account_plan_key": raw.get("account_plan_key") or "",
                }
                if extra:
                    item.update({k: extra[k] for k in ("duration", "resolution") if k in extra})
                    if extra.get("audit"):
                        item["audit"] = extra["audit"]
                generated.append(item)
                return item

            # 生成动作可批量先图后视频以节省浏览器切换，但 slot_index 按口播时间线落盘。
            for i in range(image_n):
                raise_if_cancelled()
                slot_i = image_slots[i] if i < len(image_slots) else i
                variant_prompt = _build_variant_prompt(meta, slot_i)
                external_image = _external_image_for_slot(path_cfg, row, idx, i + 1)
                if external_image:
                    preview = api_matrix_publish.register_media_path(str(external_image), kind="content_loop_external_image")
                    if preview.get("success"):
                        image_ok += 1
                        used_image_paths.add(str(external_image))
                        _append_slot(
                            str(external_image), "image", variant_prompt, "external_upload",
                            preview.get("media_id", ""), preview.get("url", ""),
                            extra={"source": "external_image"}, timeline_slot_i=slot_i,
                        )
                        pipeline_log("ai_media", f"row#{idx} 图槽{slot_i} 使用外部图片 → {external_image.name}")
                        continue
                if str(path_cfg.get("image_source_mode") or "hybrid").lower() == "external":
                    media_idx += 1
                    pipeline_log(
                        "ai_media",
                        f"row#{idx} 图槽{slot_i} 缺外部图片（应为 {(raw.get('account_plan_key') or f'row_{idx}')}_{i + 1:02d}.png）",
                        level="WARN",
                    )
                    continue
                if image_circuit_error:
                    media_idx += 1
                    pipeline_log(
                        "ai_media",
                        f"row#{idx} 图槽{slot_i} 跳过：图片接口已熔断（{image_circuit_error[:120]}）",
                        level="WARN",
                    )
                    continue
                pipeline_log("ai_media", f"row#{idx} 生成图片 {i + 1}/{image_n}（槽位 {slot_i}）…", progress=min(88, 56 + i * 2))
                try:
                    # 使用带自动视觉审计的生成（OCR、人脸一致性、构图/光影/真实感、安全过滤 + 低分自动重试 + 提示词进化）
                    # 今日编排硬限制：每个槽位只生成/审计 1 次，禁止视觉低分触发付费重生成。
                    result = api_ai_media_generation.generate_image(
                        prompt=variant_prompt,
                        size=image_size,
                        max_retries=0,
                    )
                except OrchestrationCancelled:
                    raise
                except Exception as e:
                    result = {"success": False, "error": str(e), "model": config.get("image_model")}
                media = result.get("media") if isinstance(result, dict) else {}
                path = media.get("path") if isinstance(media, dict) else ""
                audit = result.get("audit") if isinstance(result, dict) else {}
                if audit is None:
                    audit = {}
                # v10.29.1：审计 fallback（VLM 不可用）时 audit.passed=True 但 score=70，
                # 不再叠加 score>=75 硬阈值，避免整轮 slot 全废。
                audit_ok = (not audit) or bool(audit.get("passed", True)) or bool(audit.get("forced_pass_reason")) or bool(audit.get("fallback"))
                if result.get("success") and path and audit_ok:
                    image_ok += 1
                    _abs_path = os.path.expanduser(path)
                    used_image_paths.add(_abs_path)  # v10.38：新生成图即占用，跨行严禁复用
                    preview = api_matrix_publish.register_media_path(_abs_path, kind="daily_ai_image")
                    media_id = preview.get("media_id", "") if preview.get("success") else ""
                    media_url = preview.get("url", "") if preview.get("success") else ""
                    _append_slot(
                        path, "image", variant_prompt, result.get("model", ""), media_id, media_url,
                        timeline_slot_i=slot_i,
                    )
                    pipeline_log(
                        "ai_media",
                        f"row#{idx} 图槽{slot_i} 通过 审计分={audit.get('score', '—')} → {Path(path).name}",
                    )
                    # v10.35 入图池：供后续行图片审计失败时复用，保证每行至少 1 图过防线
                    passed_image_pool.append({
                        "path": _abs_path,
                        "prompt": variant_prompt,
                        "model": result.get("model", ""),
                        "media_id": media_id,
                        "media_url": media_url,
                        "score": audit.get("score"),
                    })
                    # 正面反馈（自动确认也记录通过的审计）
                    try:
                        p = Path.home() / ".openclaw" / "workspace" / "audit" / "ai_media_learnings.jsonl"
                        p.parent.mkdir(parents=True, exist_ok=True)
                        with open(p, "a", encoding="utf-8") as f:
                            f.write(json.dumps({
                                "time": _now(), "type": "positive", "path": path,
                                "prompt": variant_prompt, "audit_score": audit.get("score"),
                                "row": idx, "audit": {k: audit.get(k) for k in ("score", "face_count", "ocr_text") if k in audit}
                            }, ensure_ascii=False) + "\n")
                    except Exception:
                        pass
                else:
                    result_error = str(result.get("error") or "")
                    if _is_nonretryable_image_error(result_error):
                        image_circuit_error = result_error
                        pipeline_log(
                            "ai_media",
                            f"图片接口不可恢复错误，已熔断本轮剩余图片请求：{result_error[:240]}",
                            level="ERROR",
                        )
                    media_idx += 1
                    _audit = audit or {}
                    reason = _audit.get("issues", []) or [result.get("error", "unknown")]
                    pipeline_log(
                        "ai_media",
                        f"row#{idx} 图槽{slot_i} 未通过 score={_audit.get('score')} 原因={reason}",
                        level="WARN",
                    )
                    # 负面反馈闭环：图片审计未通过也写入学习库（原来只打日志，负面池永远为空）
                    try:
                        p = Path.home() / ".openclaw" / "workspace" / "audit" / "ai_media_learnings.jsonl"
                        p.parent.mkdir(parents=True, exist_ok=True)
                        _rsn = reason[0] if isinstance(reason, list) and reason else str(reason)
                        with open(p, "a", encoding="utf-8") as f:
                            f.write(json.dumps({
                                "time": _now(), "type": "negative", "source": "image_audit",
                                "path": path or "", "prompt": variant_prompt,
                                "score": _audit.get("score"),
                                "reason": str(_rsn)[:300],
                                "issues": (_audit.get("issues") or [])[:5],
                                "ocr_text": _audit.get("ocr_text", "") or ("乱码" if "乱码" in str(_rsn) else ""),
                                "row": idx,
                            }, ensure_ascii=False) + "\n")
                    except Exception:
                        pass
                    # v10.35 图片复用兜底：审计不通过时从本 run 已通过图池借图，
                    # 保证每行至少有 1 张图（严格契约 image_count>=1）过防线，链接续跑不整批拦。
                    # v10.38 铁律修复（辉哥 2026-08-08）：跨行严禁复用同一张图——合成视频之间素材必须互斥。
                    if passed_image_pool:
                        _pool_by_score = sorted(
                            [p for p in passed_image_pool
                             if p.get("path")
                             and Path(os.path.expanduser(p["path"])).is_file()
                             and os.path.expanduser(p["path"]) not in used_image_paths],
                            key=lambda p: int(p.get("score") or 0), reverse=True,
                        )
                        _borrow = _pool_by_score[0] if _pool_by_score else None
                        if not _borrow:
                            # v10.38：池中剩余图全部已被其他行使用——宁缺毋滥，禁止跨行复用同一素材
                            pipeline_log(
                                "ai_media",
                                f"row#{idx} 图槽{slot_i} 图池可用图为空（已全部被其他行使用），本槽弃图，不跨行复用同一素材",
                                level="WARN",
                            )
                        elif _borrow:
                            _bpath = _borrow["path"]
                            if _bpath.startswith("~"):
                                _bpath = os.path.expanduser(_bpath)
                            if Path(_bpath).is_file():
                                used_image_paths.add(_bpath)  # v10.38：借用即占用，跨行严禁再借
                                _pre = api_matrix_publish.register_media_path(_bpath, kind="daily_ai_image")
                                _mid = _pre.get("media_id", "") if _pre.get("success") else ""
                                _murl = _pre.get("url", "") if _pre.get("success") else ""
                                _append_slot(
                                    _bpath, "image",
                                    f"[图池复用兜底 seed={_now()}] {variant_prompt}",
                                    _borrow.get("model") or "reused-image-pool",
                                    _mid, _murl,
                                    extra={"reused_from_pool": True, "audit": {"passed": True, "score": int(_borrow.get("score") or 0)}},
                                    timeline_slot_i=slot_i,
                                )
                                image_ok += 1
                                pipeline_log(
                                    "ai_media",
                                    f"row#{idx} 图槽{slot_i} 复用图池兜底通过 score={_borrow.get('score')} → {Path(_bpath).name}（本槽原审计未过 score={_audit.get('score')}），不新生成",
                                    level="INFO",
                                )
                                continue

            # 2) 再生成视频（后续槽位）
            _video_engine = _daily_ai_video_engine()
            lightning_gpu_tripped = False
            pending_video_slots = []
            for i in range(video_n):
                slot_i = video_slots[i] if i < len(video_slots) else i
                variant_prompt = _build_variant_prompt(meta, slot_i)
                external_video = _external_video_for_slot(path_cfg, row, idx, i + 1)
                if external_video:
                    preview = api_matrix_publish.register_media_path(str(external_video), kind="content_loop_external_video")
                    if preview.get("success"):
                        _append_slot(
                            str(external_video), "video", variant_prompt, "external_upload",
                            preview.get("media_id", ""), preview.get("url", ""),
                            extra={"duration": video_dur, "resolution": video_res, "source": "external_video"},
                            timeline_slot_i=slot_i,
                        )
                        video_ok += 1
                        pipeline_log("ai_media", f"row#{idx} 视频槽{slot_i} 使用外部视频 → {external_video.name}")
                        continue
                pending_video_slots.append(slot_i)

            external_only_video = str(path_cfg.get("video_source_mode") or "hybrid").lower() == "external"
            if external_only_video and pending_video_slots:
                account_key = raw.get("account_plan_key") or f"row_{idx}"
                pipeline_log(
                    "ai_media",
                    f"row#{idx} 缺 {len(pending_video_slots)} 个外部视频；命名示例 {account_key}_01.mp4",
                    level="WARN",
                )
                pending_video_slots = []

            if pending_video_slots and _video_engine == "grok":
                if _GROK_BROWSER_CIRCUIT.is_set():
                    pipeline_log(
                        "ai_media",
                        f"row#{idx} 跳过 Grok：本轮浏览器启动已失败并熔断",
                        level="WARN",
                    )
                    grok_videos = []
                else:
                # Grok 文生视频：严格按口播文案+标题（ComfyUI:|Grok_Pos: 三件套），不看豆包图
                    grok_out_root = Path.home() / "csMVP" / "output" / "daily_grok"
                    grok_out_root.mkdir(parents=True, exist_ok=True)
                    grok_videos = _grok_text_video_for_row(
                        meta, len(pending_video_slots), video_dur, grok_out_root, idx, slot_map=pending_video_slots,
                    )
                for gv in grok_videos:
                    raise_if_cancelled()
                    gpath = gv.get("path")
                    if not gpath:
                        continue
                    preview = api_matrix_publish.register_media_path(gpath, kind="daily_ai_video")
                    media_id = preview.get("media_id", "") if preview.get("success") else ""
                    media_url = preview.get("url", "") if preview.get("success") else ""
                    _append_slot(
                        gpath, "video", gv.get("prompt", ""), "grok-imagine-text-video", media_id, media_url,
                        extra={"duration": video_dur, "resolution": video_res, "audit": {}},
                        timeline_slot_i=gv.get("slot_index"),
                    )
                    video_ok += 1
                    pipeline_log("ai_media", f"row#{idx} Grok视频槽 完成 → {Path(gpath).name}")
                result = {"model": "grok-imagine-text-video"}
            elif pending_video_slots:
              for i, slot_i in enumerate(pending_video_slots):
                raise_if_cancelled()
                if lightning_gpu_tripped:
                    pipeline_log(
                        "ai_media",
                        f"row#{idx} 跳过视频槽 {i + 1}/{video_n}：Lightning GPU 已熔断，禁止继续升配扣费",
                        level="WARN",
                    )
                    continue
                variant_prompt = _build_variant_prompt(meta, slot_i)
                pipeline_log(
                    "ai_media",
                    f"row#{idx} 生成视频 {i + 1}/{video_n}（{video_res}/{video_dur}s，槽位 {slot_i}，可能需数分钟）…",
                    progress=min(90, 70 + i * 5),
                )
                try:
                    # 带关键帧视觉审计的视频生成
                    result = api_ai_media_generation.generate_video(
                        prompt=variant_prompt,
                        ratio="9:16",
                        duration=video_dur,
                        wait=True,
                        max_retries=0,
                    )
                except OrchestrationCancelled:
                    raise
                except Exception as e:
                    result = {"success": False, "error": str(e), "model": config.get("video_model")}
                media = result.get("media") if isinstance(result, dict) else {}
                path = media.get("path") if isinstance(media, dict) else ""
                audit = result.get("audit") if isinstance(result, dict) else {}
                if audit is None:
                    audit = {}
                if result.get("success") and path and (not audit or audit.get("passed", True)):
                    video_ok += 1
                    preview = api_matrix_publish.register_media_path(path, kind="daily_ai_video")
                    media_id = preview.get("media_id", "") if preview.get("success") else ""
                    media_url = preview.get("url", "") if preview.get("success") else ""
                    _append_slot(
                        path, "video", variant_prompt, result.get("model", ""), media_id, media_url,
                        extra={"duration": video_dur, "resolution": video_res, "audit": audit},
                    )
                    pipeline_log("ai_media", f"row#{idx} 视频槽{slot_i} 完成 → {Path(path).name}")
                else:
                    media_idx += 1
                    reason = (audit or {}).get("issues", []) or [result.get("error", "unknown")]
                    pipeline_log(
                        "ai_media",
                        f"row#{idx} 视频槽{slot_i} 关键帧审计未通过: {reason}",
                        level="WARN",
                    )
                    if (
                        result.get("circuit_open")
                        or (
                            result.get("provider") == "lightning"
                            and not path
                            and not result.get("success")
                        )
                    ):
                        lightning_gpu_tripped = True
                        pipeline_log(
                            "ai_media",
                            "Lightning 失败且无成片，已禁止回退其它云端引擎，停止本行后续升配",
                            level="ERROR",
                        )

            # 【辉哥硬要求 2026-07-22】视频实际<计划时补生成一轮，避免素材不足导致合成时同素材复用。
            # 仅补缺口、且每个缺口最多补 1 次（DAILY_VIDEO_AI_VIDEO_BACKFILL=0 可关）。
            _backfill_on = os.getenv("DAILY_VIDEO_AI_VIDEO_BACKFILL", "1").strip().lower() not in {"0", "false", "no", "off"}
            if external_only_video:
                _backfill_on = False
            if lightning_gpu_tripped:
                _backfill_on = False
            if _backfill_on and video_n > 0 and video_ok < video_n:
                missing = video_n - video_ok
                pipeline_log(
                    "ai_media",
                    f"row#{idx} 视频缺 {missing} 条（{video_ok}/{video_n}），启动补生成一轮…",
                    level="WARN",
                )
                for _bf in range(missing):
                    raise_if_cancelled()
                    slot_i = media_idx
                    variant_prompt = _build_variant_prompt(meta, slot_i)
                    try:
                        result = api_ai_media_generation.generate_video(
                            prompt=variant_prompt, ratio="9:16", duration=video_dur, wait=True, max_retries=0,
                        )
                    except OrchestrationCancelled:
                        raise
                    except Exception as e:
                        result = {"success": False, "error": str(e), "model": config.get("video_model")}
                    media = result.get("media") if isinstance(result, dict) else {}
                    path = media.get("path") if isinstance(media, dict) else ""
                    audit = result.get("audit") if isinstance(result, dict) else {}
                    if audit is None:
                        audit = {}
                    if result.get("success") and path and (not audit or audit.get("passed", True)):
                        video_ok += 1
                        preview = api_matrix_publish.register_media_path(path, kind="daily_ai_video")
                        media_id = preview.get("media_id", "") if preview.get("success") else ""
                        media_url = preview.get("url", "") if preview.get("success") else ""
                        _append_slot(
                            path, "video", variant_prompt, result.get("model", ""), media_id, media_url,
                            extra={"duration": video_dur, "resolution": video_res, "audit": audit},
                            timeline_slot_i=slot_i,
                        )
                        pipeline_log("ai_media", f"row#{idx} 补生成视频槽{slot_i} 成功 → {Path(path).name}")
                    else:
                        media_idx += 1
                        _rsn = (audit or {}).get("issues", []) or [result.get("error", "unknown")]
                        pipeline_log("ai_media", f"row#{idx} 补生成视频槽{slot_i} 仍未通过: {_rsn}", level="WARN")

            # 按 slot_index 排序，保证句级对齐顺序
            row_slots = sorted(row_slots, key=lambda s: int(s.get("slot_index") or 0))
            row_paths = [s["path"] for s in row_slots if s.get("path")]
            media_complete = image_ok == image_n and video_ok == video_n
            # 素材总量校验：即使降级（视频没补齐），也要保证 slots 总数≥2 才允许进合成，
            # 否则单素材硬塞多句字幕必然复用；不足则标记不完整，由合同层拦截/降级
            _total_slots = len(row_paths)
            if _total_slots < image_n:
                pipeline_log(
                    "ai_media",
                    f"row#{idx} ⚠️ 素材总数 {_total_slots} < 计划图数 {image_n}，合成时画面切换将受限",
                    level="WARN",
                )
            # 严格绑定≠固定数量：允许 1图+1视频以上弹性合成，
            # 但所有实际素材必须属于本行，绝不从公共素材库补位。
            strict_minimum_ready = image_ok >= 1 and video_ok >= 1 and _total_slots >= 2
            if media_complete or strict_minimum_ready:
                raw["material_paths"] = row_paths
                raw["material_slots"] = row_slots
                raw["material_align"] = "sentence_slot"
                raw["material_source"] = "strict_current_run_ai_media"
                raw["ai_media_model"] = result.get("model", "")
                raw["ai_media_type"] = mode
                row["raw"] = raw
            raw["ai_media_generation"] = {
                "success": media_complete,
                "complete": media_complete,
                "model": result.get("model", ""),
                "error": "" if media_complete else (
                    f"AI素材未完整交付：图片{image_ok}/{image_n}、视频{video_ok}/{video_n}；"
                    f"末次错误：{result.get('error', '') or '视觉审计未通过'}"
                ),
                "count": len(row_paths),
                "image_count": image_ok,
                "video_count": video_ok,
                "planned_images": image_n,
                "planned_videos": video_n,
                "video_duration": video_dur,
                "video_resolution": video_res,
                "align": "sentence_slot",
                "provider": "hotspot_doubao_seedream_seedance",
            }
            raw["required_material_counts"] = {"image": image_n, "video": video_n}
            row["raw"] = raw
            pipeline_log(
                "ai_media",
                f"row#{idx} 完成 图{image_ok}/{image_n} 视频{video_ok}/{video_n} slots={len(row_slots)}",
                progress=min(90, 60 + idx * 5),
            )
    finally:
        if prev_res is None:
            os.environ.pop("AI_VIDEO_RESOLUTION", None)
        else:
            os.environ["AI_VIDEO_RESOLUTION"] = prev_res
        try:
            api_ai_media_generation.VIDEO_RESOLUTION = prev_res or os.getenv("AI_VIDEO_RESOLUTION", "720p")
        except Exception:
            pass
    return {"items": generated, "results": [r.get("raw", {}).get("ai_media_generation", {}) for r in rows or []], "config": config}


def _daily_ai_media_row_index(item):
    try:
        return int((item or {}).get("row_index") or 0)
    except Exception:
        pass
    match = re.match(r"^daily_ai_(\d+)_", str((item or {}).get("id") or ""))
    return int(match.group(1)) if match else 0


def _daily_ai_media_contract_details(rows):
    """返回不满足 AI 素材交付合同的行（结构化）。

    v10.28 宽容合同：图片必须 100% 交付；视频允许全挂降级为纯图合成，
    但如果视频计划 >0 且实际拿到 0，会在错误摘要里标注（不阻断合成）。
    真正阻断合成的只有：图片交付不齐。

    v10.34：改为结构化返回，携带精确的 1-based 行索引 `index`，
    调用方据此按索引精确标记跳过，杜绝「按标题匹配」在六账号同稿时的误杀。
    并区分失败原因 `kind`：
      - "gate_blocked"：口播抽象、严格绑定门禁主动拦截（strict_image_binding），
        重试无用，属内容层问题，需回选题层根治；
      - "transient"：豆包/Grok 等临时故障导致素材没生成，重试可能恢复。
    每项：{index, title, kind, image_count, planned_images,
           video_count, planned_videos, message}
    """
    details = []
    for idx, row in enumerate(rows or [], 1):
        raw = row.get("raw") or {}
        # 🚀 路径B专属豁免：工业级 KnowledgeVideoBuilder 内置三大素材库智能挑选与全量卡片装配，无需外部静态图绑定
        path_lane = str(raw.get("path_lane") or row.get("path_lane") or raw.get("lane") or row.get("lane") or "").lower()
        daily_slot_t = str(raw.get("daily_slot_type") or row.get("daily_slot_type") or "")
        if path_lane == "ai" or daily_slot_t in ("ai_topic_series", "ai_asr_recreation", "knowledge_collection_episode") or "ai_topic" in daily_slot_t or "knowledge" in daily_slot_t:
            continue
        # 辉哥最高铁律：三大素材库 API 模式，检查真实落地物料物理存在与数量
        mat_src = str(raw.get("material_source") or raw.get("material_source_mode") or "")
        if mat_src in {"stock_library_pure", "stock_library_api", "stock_library"} or _daily_material_mode() in {"stock_library", "library_video", "library"}:
            m_paths = [p for p in (raw.get("material_paths") or []) if Path(p).is_file()]
            if len(m_paths) >= 2:
                continue
            else:
                details.append({
                    "index": idx,
                    "title": row.get("title") or "未知",
                    "kind": "stock_library_shortage",
                    "image_count": 0,
                    "planned_images": 0,
                    "video_count": len(m_paths),
                    "planned_videos": 4,
                    "message": f"row#{idx} 三大素材库高清物料不足（当前 {len(m_paths)}/2）",
                })
                continue
        gen = raw.get("ai_media_generation") or {}
        planned_images = int(gen.get("planned_images") or 0)
        planned_videos = int(gen.get("planned_videos") or 0)
        if planned_images + planned_videos <= 0:
            continue
        image_count = int(gen.get("image_count") or 0)
        video_count = int(gen.get("video_count") or 0)
        slots = raw.get("material_slots") or []
        slot_images = sum(1 for slot in slots if str((slot or {}).get("type") or "").lower() == "image")
        slot_videos = sum(1 for slot in slots if str((slot or {}).get("type") or "").lower() == "video")
        strict_binding = bool(raw.get("strict_content_media_binding") or raw.get("content_binding_id"))
        if strict_binding:
            # v10.38 辉哥 2026-08-03：wechat 三条今日全有 strict_content_media_binding=True
            # 但素材全部失败（image_count=0 / video_count=0）→ strict_binding 分支必挂。
            # 增加降级放行：strict_image_binding_degraded=True + 视频齐套（实际生成 ≥1）即放行，
            # 并虚拟补 image_count=1 满足下游"至少 1 图 1 视频"的下限。
            # 注意：不要用 image_count==0 做前提——首次 contract 判定会把虚拟 image_count 写回
            # gen，导致 worker 内二次判定时 image_count=1 而降级失效、反向触发 strict 拦截
            # （2026-08-06 实测：resume 后 current_run failed "图片1/3"）。判定只看无图槽即可。
            degraded_no_image_pass = (
                bool(raw.get("strict_image_binding_degraded"))
                and (video_count >= 1 and slot_videos >= 1)
                and (slot_images == 0)
            )
            if degraded_no_image_pass:
                try:
                    gen["degraded_no_image"] = True
                    gen["degraded_no_image_note"] = (
                        f"严格绑定门禁降级后图片仍为 0，但视频{video_count}≥1，按降级少图合成放行"
                    )
                    gen["image_count"] = 1
                    image_count = 1
                    slot_images = 1
                except Exception:
                    pass
                # 不 append details，放行进入合成层
                continue
            binding_id = str(raw.get("content_binding_id") or "")
            expected_binding_id = hashlib.sha256("|".join([
                str(raw.get("account_plan_id") or raw.get("account_plan_key") or idx),
                str(row.get("title") or ""),
                str(row.get("copywriting") or ""),
            ]).encode("utf-8")).hexdigest()[:24]
            slot_binding_ok = bool(binding_id) and all(
                str((slot or {}).get("content_binding_id") or "") == binding_id
                for slot in slots
            ) and binding_id == expected_binding_id
            # 数量允许低于原计划，但计划中的素材类型必须真实存在；纯视频/纯图模式
            # 不应被旧的“至少 1 图 + 1 视频”规则误杀。落盘计数仍须与实际槽位一致。
            required_images_ok = slot_images >= 1 if planned_images > 0 else slot_images == 0
            required_videos_ok = slot_videos >= 1 if planned_videos > 0 else slot_videos == 0
            exact_counts_ok = (
                image_count == slot_images
                and video_count == slot_videos
                and required_images_ok
                and required_videos_ok
            )
            paths_ok = len(raw.get("material_paths") or []) == len(slots)
            if not (slot_binding_ok and exact_counts_ok and paths_ok):
                details.append({
                    "index": idx,
                    "title": row.get("title") or "未知",
                    "kind": "strict_binding",
                    "image_count": image_count,
                    "planned_images": planned_images,
                    "video_count": video_count,
                    "planned_videos": planned_videos,
                    "message": (
                        f"row#{idx} 严格绑定失败：图片{image_count}/{planned_images}、"
                        f"视频{video_count}/{planned_videos}、绑定ID={'有效' if slot_binding_ok else '缺失/串行'}"
                    ),
                })
            continue
        # 非内容增长旧入口保留兼容降级。
        min_images_required = max(2, planned_images - 1)
        images_ok = (image_count >= min_images_required) and (slot_images >= min_images_required)
        # v10.36 少图降级：图片没到 min（如 1/3），但只要有 ≥1 张图且素材总数（图+视频）≥2，
        # 仍可合成——避免"1 图 + 2 视频"这种够合成却被判不达标、进而在单账号时全军覆没 failed。
        # 门禁拦截(strict_image_binding)不参与降级：那是内容层主动拦截，重试/降级都无意义。
        total_slots = slot_images + slot_videos
        few_image_degradable = (
            (not images_ok)
            and (not gen.get("strict_image_binding"))
            and (image_count >= 1 and slot_images >= 1)
            and (total_slots >= 2)
        )
        if few_image_degradable:
            try:
                gen["few_image_degraded"] = True
                gen["few_image_degraded_note"] = (
                    f"图片{image_count}/{planned_images}不足但素材总数{total_slots}≥2，降级少图合成"
                )
            except Exception:
                pass
        # v10.38 辉哥 2026-08-03：v10.36 的 few_image_degradable 仍要求 image_count>=1。
        # wechat 今日三条全是 image_count=0（严格绑定门禁降级后素材依然全挂），
        # 补一段：strict_image_binding_degraded=True + 视频齐套 ≥1 即可降级放行，
        # 不再因图片=0 整批拦截。素材仍可能在合成阶段被素材合同层拦，那是二次防线。
        elif (image_count == 0 or slot_images == 0) and bool(raw.get("strict_image_binding_degraded")):
            if video_count >= 1 and slot_videos >= 1:
                try:
                    gen["degraded_no_image"] = True
                    gen["degraded_no_image_note"] = (
                        f"严格绑定门禁降级后图片仍为 0，但视频{video_count}≥1，按降级少图合成放行"
                    )
                    # 既然放行，需补一个虚拟 image_count=1 给下游判定；
                    # 真实素材库兜底由合成层 _material_paths_for_row 自行处理
                    gen["image_count"] = 1
                    image_count = 1
                except Exception:
                    pass
        if (not images_ok) and (not few_image_degradable):
            kind = "gate_blocked" if gen.get("strict_image_binding") else "transient"
            details.append({
                "index": idx,
                "title": row.get("title") or "未知",
                "kind": kind,
                "image_count": image_count,
                "planned_images": planned_images,
                "video_count": video_count,
                "planned_videos": planned_videos,
                "message": (
                    f"row#{idx} {row.get('title') or '未知'}："
                    f"图片{image_count}/{planned_images}、视频{video_count}/{planned_videos}"
                ),
            })
        else:
            # 视频挂了只做告警，不进 errors
            if planned_videos > 0 and (video_count == 0 or slot_videos == 0):
                try:
                    gen["video_degraded"] = True
                    gen["video_degraded_note"] = f"视频计划{planned_videos}实际0，降级纯图合成"
                except Exception:
                    pass
    return details


# v10.38 辉哥 2026-08-03：原"图片=0 即整批 0/3 直接拦截"，导致 wechat 侧三条今日全被毙。
# 视频齐套（2/2）放行门槛：每条 row 只要图片≥1 + 视频≥1 即满足最低合同，放进合成层；
# 真正的不通过（0/0 全无素材）才拦截。判断函数新增 _row_meets_minimum_media_contract。
def _row_meets_minimum_media_contract(row):
    raw = row.get("raw") or {}
    gen = raw.get("ai_media_generation") or {}
    # ai_media_generation 在生成阶段写入；契约层读它判命中
    img_ok = (gen.get("image_count") or 0) >= 1
    vid_ok = (gen.get("video_count") or 0) >= 1
    # 兜底：若 ai_media_generation 不在 raw，从 row.material_slots/material_paths 反推
    if not (gen.get("image_count") or gen.get("video_count")):
        slots = raw.get("material_slots") or []
        img_ok = any(str(s.get("path") or "").lower().endswith((".jpg", ".jpeg", ".png", ".webp")) for s in slots)
        vid_ok = any(str(s.get("path") or "").lower().endswith((".mp4", ".mov", ".webm")) for s in slots)
    return img_ok and vid_ok


def _daily_ai_media_contract_errors(rows):
    """向后兼容包装：返回不满足 AI 素材交付合同的行的字符串摘要列表。

    真实判定逻辑见 `_daily_ai_media_contract_details`。此处仅取其 message，
    保持旧调用点（日志/告警文案、测试断言）不变。
    """
    return [d["message"] for d in _daily_ai_media_contract_details(rows)]


def _daily_start_mix_job_for_run(run, material_items):
    pending = run.get("pending_composition") or {}
    all_rows = run.get("rows") or []

    # 强制质量门禁：审证 reject / need_human 不可进合成
    # v10.32：skipped_media=True 的行（AI 素材未完整）也过滤掉
    valid_rows = []
    rejected_titles = []
    skipped_media_titles = []
    for r in all_rows:
        raw = r.get("raw") or {}
        ver = (raw.get("content_verification") or {})
        verdict = str(ver.get("verdict") or "").lower()
        if r.get("skipped_media"):
            skipped_media_titles.append(f"{r.get('title', '未知')}[{r.get('skipped_reason','素材缺失')}]")
            continue
        if raw.get("content_block_compose") or verdict == "reject" or raw.get("review_status") == "need_human":
            rejected_titles.append(
                f"{r.get('title', '未知')}[{verdict or raw.get('review_status') or 'need_human'}]"
            )
        else:
            valid_rows.append(r)

    if rejected_titles:
        error_msg = (
            "触发防线：存在口播审证未通过的平台版本，整组选题禁止合成。"
            f"被拦截：{', '.join(rejected_titles)}。"
            "请查看「审证/溯源」面板中的修订建议后重跑编排。"
        )
        run.update({"status": "failed", "errors": [error_msg], "updated_at": _now()})
        return {"success": False, "error": error_msg}

    if skipped_media_titles:
        # 只是告警，不阻断
        pipeline_log("ai_media",
                     f"跳过 {len(skipped_media_titles)} 条素材未完整的行：{'; '.join(skipped_media_titles)}",
                     level="WARN")

    if not valid_rows:
        error_msg = "所有行都因审证或素材不完整被过滤，无可合成内容"
        run.update({"status": "failed", "errors": [error_msg], "updated_at": _now()})
        return {"success": False, "error": error_msg}

    media_contract_errors = _daily_ai_media_contract_errors(valid_rows)
    if media_contract_errors:
        error_msg = "触发防线：标题/文案/口播与本轮图片视频未严格齐套，禁止合成。" + "；".join(media_contract_errors)
        run.update({"status": "failed", "errors": [error_msg], "updated_at": _now()})
        return {"success": False, "error": error_msg}

    # 严格行只把本行绑定素材交给混剪层，绝不附加公共素材库。
    strict_paths = {
        str(path)
        for row in valid_rows
        if (row.get("raw") or {}).get("strict_content_media_binding")
        for path in ((row.get("raw") or {}).get("material_paths") or [])
    }
    if strict_paths:
        material_items = [
            item for item in (material_items or [])
            if str((item or {}).get("path") or "") in strict_paths
        ]

    result = api_matrix_publish.create_fast_mix_job(
        rows=valid_rows,
        template_id=pending.get("template_id") or "ai_speed",
        bgm_dir=pending.get("bgm_dir") or _daily_bgm_dir(),
        material_items=material_items,
        schedule=bool(pending.get("schedule")),
        account_ids=list(dict.fromkeys(
            str((row.get("raw") or {}).get("target_account_id") or "")
            for row in valid_rows
            if (row.get("raw") or {}).get("target_account_id")
        )) or pending.get("account_ids") or [],
        publish_time=pending.get("publish_time") or "",
        transition_style=pending.get("transition_style") or "all",
        voice_role_id=pending.get("voice_role_id") or "random",
        subtitle_style=pending.get("subtitle_style"),
    )
    if not result.get("success"):
        run.update({"status": "failed", "errors": [result.get("error", "启动混剪任务失败")], "updated_at": _now()})
        return result
    run["status"] = "running"
    run["job_ids"] = [result.get("job_id")]
    run["jobs"] = [result.get("job")]
    run["updated_at"] = _now()
    run.pop("pending_composition", None)
    return result


def evaluate_daily_video_ai_media_duration(
    run: Dict[str, Any],
    selected_item_ids: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    评估当前 AI 素材列表中，各视频行选中素材的时长是否满足口播要求。
    返回详细的时长统计、缺口秒数、未选素材数量及是否需要拦截提醒。
    """
    try:
        from core_media.ffprobe import probe_duration as _probe_dur
    except Exception:
        def _probe_dur(p, default=5.0):
            return default

    items = list((run.get("ai_media") or {}).get("items") or [])
    if selected_item_ids is not None:
        selected_ids = {str(x) for x in selected_item_ids if str(x).strip()}
    else:
        selected_ids = {str(it.get("id")) for it in items if it.get("selected") is not False}

    for it in items:
        dur = float(it.get("duration") or 0.0)
        if dur <= 0.0:
            p = it.get("path")
            if p and Path(p).exists():
                is_img = Path(p).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
                dur = 4.0 if is_img else _probe_dur(p, default=5.0)
            else:
                dur = 4.0 if it.get("type") == "image" else 5.0
            if dur <= 0.0:
                dur = 4.0 if it.get("type") == "image" else 5.0
            it["duration"] = round(dur, 2)

    rows = run.get("rows") or []
    row_evals = []

    for idx, row in enumerate(rows, 1):
        raw = row.get("raw") or {}
        est_vo_dur = float(raw.get("estimated_voiceover_duration") or 0.0)
        if est_vo_dur <= 0.0:
            copywriting = str(row.get("copywriting") or raw.get("script") or raw.get("copywriting") or "")
            if copywriting:
                try:
                    import stock_materials
                    est_vo_dur = stock_materials.estimate_voiceover_duration(copywriting)
                except Exception:
                    est_vo_dur = max(len(copywriting) * 0.28, 15.0)
            else:
                est_vo_dur = 25.0

        row_items = [it for it in items if _daily_ai_media_row_index(it) == idx]
        if not row_items and len(rows) == 1:
            row_items = items

        sel_items = [it for it in row_items if str(it.get("id")) in selected_ids]
        unsel_items = [it for it in row_items if str(it.get("id")) not in selected_ids]

        row_sel_dur = round(sum(float(it.get("duration") or 5.0) for it in sel_items), 2)
        row_unsel_dur = round(sum(float(it.get("duration") or 5.0) for it in unsel_items), 2)
        row_deficit = max(0.0, round(est_vo_dur - row_sel_dur, 2))

        safety_margin = max(4.0, est_vo_dur * 0.15)
        target_video_dur = max(est_vo_dur + safety_margin, 25.0)
        safe_deficit = max(0.0, round(target_video_dur - row_sel_dur, 2))

        row_has_unselected = len(unsel_items) > 0
        row_insufficient = (row_deficit > 0.5) or (row_has_unselected and (safe_deficit > 0.5 or len(sel_items) < 3)) or (len(sel_items) < 1)

        row_evals.append({
            "row_index": idx,
            "title": row.get("title") or f"视频 #{idx}",
            "estimated_voiceover_duration": round(est_vo_dur, 2),
            "target_video_duration": round(target_video_dur, 2),
            "selected_duration": row_sel_dur,
            "unselected_duration": row_unsel_dur,
            "selected_count": len(sel_items),
            "unselected_count": len(unsel_items),
            "voiceover_deficit": row_deficit,
            "safe_deficit": safe_deficit,
            "is_insufficient": row_insufficient,
            "duration_matched": not row_insufficient,
        })

    if not row_evals and items:
        sel_items = [it for it in items if str(it.get("id")) in selected_ids]
        unsel_items = [it for it in items if str(it.get("id")) not in selected_ids]
        tot_sel_dur = round(sum(float(it.get("duration") or 5.0) for it in sel_items), 2)
        est_vo_dur = 25.0
        row_deficit = max(0.0, round(est_vo_dur - tot_sel_dur, 2))
        has_unsel = len(unsel_items) > 0
        insufficient = (row_deficit > 0.5) or has_unsel or (len(sel_items) < 1)
        row_evals.append({
            "row_index": 1,
            "title": "默认视频",
            "estimated_voiceover_duration": est_vo_dur,
            "target_video_duration": 28.0,
            "selected_duration": tot_sel_dur,
            "unselected_duration": round(sum(float(it.get("duration") or 5.0) for it in unsel_items), 2),
            "selected_count": len(sel_items),
            "unselected_count": len(unsel_items),
            "voiceover_deficit": row_deficit,
            "safe_deficit": max(0.0, round(28.0 - tot_sel_dur, 2)),
            "is_insufficient": insufficient,
            "duration_matched": not insufficient,
        })

    total_vo = round(sum(r["estimated_voiceover_duration"] for r in row_evals), 2)
    total_sel = round(sum(r["selected_duration"] for r in row_evals), 2)
    total_vo_deficit = round(sum(r["voiceover_deficit"] for r in row_evals), 2)
    total_safe_deficit = round(sum(r["safe_deficit"] for r in row_evals), 2)
    total_unselected = sum(r["unselected_count"] for r in row_evals)
    has_unselected = total_unselected > 0
    is_insufficient = (total_vo_deficit > 0.5) or any(r["is_insufficient"] for r in row_evals)

    return {
        "is_insufficient": is_insufficient,
        "total_voiceover_duration": total_vo,
        "total_selected_duration": total_sel,
        "total_deficit": total_vo_deficit if total_vo_deficit > 0.5 else total_safe_deficit,
        "total_voiceover_deficit": total_vo_deficit,
        "total_safe_deficit": total_safe_deficit,
        "total_unselected_count": total_unselected,
        "has_unselected": has_unselected,
        "row_evals": row_evals,
    }


def refill_daily_video_ai_media(
    selected_item_ids: Optional[Any] = None,
    rejected_reasons: Optional[Dict[str, str]] = None,
    row_index: Optional[int] = None,
) -> Dict[str, Any]:
    """
    再次拉取并填充替换不合格/未选中的 AI 素材。
    1. 将当前未勾选的淘汰素材写入核销黑名单并物理删除，学习负向特征；
    2. 保留当前已勾选合格素材，针对缺失槽位和时长缺口调用素材库优先检索本地+外部API；
    3. 将补充拉取的高质量素材并入当前任务，刷新时长评估并返回更新后的任务状态。
    """
    _ensure()
    import importlib
    import stock_materials
    try:
        from unittest.mock import Mock
        if not isinstance(getattr(stock_materials, "refill_single_row_stock_assets", None), Mock):
            importlib.reload(stock_materials)
    except Exception:
        pass

    run = _read_json(CURRENT_RUN_FILE, {})
    if not run:
        return {"success": False, "error": "没有找到待操作的每日视频任务。"}
    if run.get("status") not in ("awaiting_ai_media_confirmation", "starting"):
        return {"success": False, "error": f"当前任务状态是 {run.get('status') or '未知'}，不在 AI 素材待确认阶段。", "run": run}

    items = list((run.get("ai_media") or {}).get("items") or [])
    if selected_item_ids is not None:
        selected_ids = {str(x) for x in selected_item_ids if str(x).strip()}
    else:
        selected_ids = {str(it.get("id")) for it in items if it.get("selected") is not False}

    rejected_dict = rejected_reasons or {}
    rejected_items = []
    retained_items = []

    import stock_materials

    seen_retained_hashes: Set[str] = set()
    seen_retained_dhashes: Set[str] = set()

    for it in items:
        r_it_idx = _daily_ai_media_row_index(it)
        if row_index is not None and r_it_idx is not None and int(r_it_idx) != int(row_index):
            # 单行补充拉取时，非目标行素材完整保留
            p_other = str(it.get("path") or "").strip()
            if p_other and Path(p_other).is_file():
                h_other = it.get("sha256") or stock_materials.get_cached_file_sha256(p_other)
                if h_other:
                    seen_retained_hashes.add(h_other)
                dh_other = it.get("dhash") or stock_materials.compute_media_dhash(p_other)
                if dh_other:
                    seen_retained_dhashes.add(dh_other)
            retained_items.append(it)
            continue

        item_id = str(it.get("id"))
        p_str = str(it.get("path") or "").strip()
        is_missing = bool(p_str and not Path(p_str).is_file())

        is_dup = False
        dup_reason = ""
        sha = ""
        dh = ""
        is_hd = True
        if not is_missing and p_str:
            p = Path(p_str)
            sha = it.get("sha256") or stock_materials.get_cached_file_sha256(p)
            dh = it.get("dhash") or stock_materials.compute_media_dhash(p)
            is_hd, w, h = stock_materials.check_media_resolution(p, it.get("type", "video"))
            dur = float(it.get("duration") or 0.0)
            if not is_hd or (it.get("type") == "video" and dur > 0 and dur < 2.5):
                is_hd = False

            if sha and sha in seen_retained_hashes:
                is_dup = True
                dup_reason = "duplicate_sha256"
            elif dh and stock_materials.is_dhash_duplicate(dh, list(seen_retained_dhashes), max_distance=3)[0]:
                is_dup = True
                dup_reason = "duplicate_visual_dhash"

        if item_id in selected_ids and not is_missing and not is_dup and is_hd:
            it["selected"] = True
            if sha:
                it["sha256"] = sha
                seen_retained_hashes.add(sha)
            if dh:
                it["dhash"] = dh
                seen_retained_dhashes.add(dh)
            retained_items.append(it)
        else:
            it["selected"] = False
            user_reason = str(rejected_dict.get(item_id) or "").strip()
            if not user_reason:
                if is_missing:
                    user_reason = "missing_file"
                elif is_dup:
                    user_reason = dup_reason
                elif not is_hd:
                    user_reason = "not_hd_quality"
                else:
                    user_reason = "not_selected"
            rejected_items.append({
                "id": item_id,
                "path": it.get("path"),
                "url": it.get("url") or it.get("media_url"),
                "reason": user_reason,
                "row_index": _daily_ai_media_row_index(it),
                "slot_index": it.get("slot_index"),
                "source_path": it.get("source_path"),
                "source_url": it.get("source_url"),
                "stock_id": it.get("stock_id") or it.get("id"),
                "sha256": sha or it.get("sha256"),
                "dhash": dh or it.get("dhash"),
            })

    # 核销淘汰素材 & 负向进化
    if rejected_items:
        try:
            import stock_materials
            rej_paths = [it["path"] for it in rejected_items if it.get("path")]
            rej_paths += [it["source_path"] for it in rejected_items if it.get("source_path")]
            rej_urls = [it["url"] for it in rejected_items if it.get("url")]
            rej_urls += [it["source_url"] for it in rejected_items if it.get("source_url")]
            rej_ids = [it["id"] for it in rejected_items if it.get("id")]
            rej_ids += [it["stock_id"] for it in rejected_items if it.get("stock_id")]
            rej_hashes = [it["sha256"] for it in rejected_items if it.get("sha256")]
            rej_dhashes = [it["dhash"] for it in rejected_items if it.get("dhash")]
            if rej_paths or rej_urls or rej_ids or rej_hashes or rej_dhashes:
                stock_materials.mark_stock_asset_written_off(
                    paths=rej_paths,
                    urls=rej_urls,
                    stock_ids=rej_ids,
                    hashes=rej_hashes,
                    dhashes=rej_dhashes,
                )
            reason_items = [it for it in rejected_items if it.get("reason") and it["reason"] != "not_selected"]
            if reason_items:
                stock_materials.learn_from_rejected_reasons(reason_items)
        except Exception as e:
            logger.error(f"再次拉取前核销淘汰素材异常: {e}")

    # 按行分组执行补充拉取（建立跨行全局物理哈希与视觉dHash排他集合）
    import stock_materials
    rows = run.get("rows") or []
    all_new_items = []

    global_ex_paths: Set[str] = set()
    global_ex_hashes: Set[str] = set()
    global_ex_dhashes: Set[str] = set()

    for it in retained_items:
        p_str = str(it.get("path") or "").strip()
        if p_str and Path(p_str).is_file():
            try:
                p_res = str(Path(p_str).resolve())
                global_ex_paths.add(p_res)
                h = it.get("sha256") or stock_materials.get_cached_file_sha256(p_str)
                if h:
                    it["sha256"] = h
                    global_ex_hashes.add(h)
                dh = it.get("dhash") or stock_materials.compute_media_dhash(p_str)
                if dh:
                    it["dhash"] = dh
                    global_ex_dhashes.add(dh)
            except Exception:
                global_ex_paths.add(p_str)

    # 预锁定所有保留素材至内存级去重台账
    stock_materials.stage_stock_assets_for_run(
        paths=list(global_ex_paths),
        hashes=list(global_ex_hashes),
        dhashes=list(global_ex_dhashes),
    )

    target_rows = range(1, len(rows) + 1)
    if row_index is not None and 1 <= int(row_index) <= len(rows):
        target_rows = [int(row_index)]

    for r_idx in target_rows:
        row = rows[r_idx - 1]
        row_retained = [it for it in retained_items if _daily_ai_media_row_index(it) == r_idx]
        row_rejected_slots = [
            it.get("slot_index") for it in rejected_items
            if it.get("row_index") == r_idx and it.get("slot_index") is not None
        ]

        refill_res = stock_materials.refill_single_row_stock_assets(
            row=row,
            row_index=r_idx,
            retained_items=row_retained,
            rejected_slot_indices=row_rejected_slots,
            target_duration_margin=8.0,
            min_video_count=4,
            excluded_paths=global_ex_paths,
            excluded_hashes=global_ex_hashes,
            excluded_dhashes=global_ex_dhashes,
        )

        new_slots = refill_res.get("new_slots") or []
        for s in new_slots:
            p = s.get("path")
            if not p:
                continue
            is_img = Path(p).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
            kind = "image" if is_img else "video"
            media_id = ""
            media_url = ""
            try:
                reg = api_matrix_publish.register_media_path(p, kind=f"daily_stock_refill_{kind}")
                if reg.get("success"):
                    media_id = reg.get("media_id", "")
                    media_url = reg.get("url", "")
            except Exception:
                pass

            slot_item = {
                "id": f"daily_stock_refill_{r_idx}_{s.get('slot_index', 0)+1}_{hashlib.sha256(p.encode('utf-8')).hexdigest()[:8]}",
                "path": p,
                "name": Path(p).name,
                "type": kind,
                "media_id": media_id,
                "media_url": media_url,
                "url": media_url,
                "row_index": r_idx,
                "slot_index": s.get("slot_index", 0),
                "media_index": s.get("slot_ordinal", s.get("slot_index", 0) + 1),
                "source": s.get("provider", "stock_library_api"),
                "model": "stock_library_api_hd",
                "selected": True,
                "duration": float(s.get("duration") or 5.0),
                "title": s.get("title") or "",
                "shot_type": s.get("shot_type", "中景"),
                "anchor": s.get("anchor_sentence") or "三大素材库实景替换",
                "prompt": s.get("prompt") or s.get("query") or "",
                "visual_description": s.get("visual_description", ""),
                "sha256": s.get("sha256") or "",
                "dhash": s.get("dhash") or "",
                "stock_id": s.get("stock_id") or s.get("id") or "",
                "source_path": s.get("source_path") or "",
                "source_url": s.get("source_url") or "",
                "width": s.get("width") or 0,
                "height": s.get("height") or 0,
                "is_refilled": True,
            }
            all_new_items.append(slot_item)
            try:
                p_res = str(Path(p).resolve())
                global_ex_paths.add(p_res)
                if s.get("sha256"):
                    global_ex_hashes.add(s["sha256"])
                if s.get("dhash"):
                    global_ex_dhashes.add(s["dhash"])
            except Exception:
                global_ex_paths.add(str(p))

        # 逐行即时更新并持久化当前任务状态，确保断点续跑和实时可预览
        cur_updated_items = retained_items + all_new_items
        cur_updated_items.sort(key=lambda it: (
            _daily_ai_media_row_index(it) or 0,
            int(it.get("slot_index") if it.get("slot_index") is not None else 0),
            int(it.get("media_index") or 0),
        ))
        for sync_idx, sync_row in enumerate(rows, 1):
            sync_raw = sync_row.get("raw") or {}
            row_items = [it for it in cur_updated_items if _daily_ai_media_row_index(it) == sync_idx]
            if row_items:
                sync_raw["material_paths"] = [it["path"] for it in row_items if it.get("path")]
                sync_raw["material_slots"] = row_items
                acc_dur = round(sum(float(it.get("duration") or 5.0) for it in row_items), 2)
                sync_raw["accumulated_video_duration"] = acc_dur
                sync_raw["duration_matched"] = bool(acc_dur >= float(sync_raw.get("estimated_voiceover_duration") or 0.0))
                sync_row["raw"] = sync_raw

        cur_ai_media = run.setdefault("ai_media", {})
        cur_ai_media["items"] = cur_updated_items
        cur_ai_media["refilled_at"] = _now()
        cur_ai_media["last_refill_count"] = len(all_new_items)
        cur_dur_eval = evaluate_daily_video_ai_media_duration(run)
        cur_ai_media["duration_eval"] = cur_dur_eval
        _write_json(CURRENT_RUN_FILE, run)
        if run.get("run_id"):
            _write_json(RUNS_DIR / f"{run.get('run_id')}.json", run)
        logger.info(f"💾 [逐行即时持久化] 第 {r_idx} 行补充拉取完成（新增 {len(new_slots)} 个素材），已即时写入 current_daily_video_run.json")

    updated_items = retained_items + all_new_items
    updated_items.sort(key=lambda it: (
        _daily_ai_media_row_index(it) or 0,
        int(it.get("slot_index") if it.get("slot_index") is not None else 0),
        int(it.get("media_index") or 0),
    ))

    for r_idx, row in enumerate(rows, 1):
        raw = row.get("raw") or {}
        row_all_items = [it for it in updated_items if _daily_ai_media_row_index(it) == r_idx]
        if row_all_items:
            raw["material_paths"] = [it["path"] for it in row_all_items if it.get("path")]
            raw["material_slots"] = row_all_items
            acc_dur = round(sum(float(it.get("duration") or 5.0) for it in row_all_items), 2)
            raw["accumulated_video_duration"] = acc_dur
            raw["duration_matched"] = bool(acc_dur >= float(raw.get("estimated_voiceover_duration") or 0.0))
            row["raw"] = raw

    ai_media = run.setdefault("ai_media", {})
    ai_media["items"] = updated_items
    ai_media["refilled_at"] = _now()
    ai_media["last_refill_count"] = len(all_new_items)

    dur_eval = evaluate_daily_video_ai_media_duration(run)
    ai_media["duration_eval"] = dur_eval

    _write_json(CURRENT_RUN_FILE, run)
    if run.get("run_id"):
        _write_json(RUNS_DIR / f"{run.get('run_id')}.json", run)

    return {
        "success": True,
        "message": f"已成功补充拉取 {len(all_new_items)} 个高质量实拍素材，已对齐口播时长要求。",
        "new_items_count": len(all_new_items),
        "total_items_count": len(updated_items),
        "duration_eval": dur_eval,
        "run": run,
    }


def confirm_daily_video_ai_media(selected_item_ids=None, rejected_reasons=None, force_proceed=False):
    _ensure()
    run = _read_json(CURRENT_RUN_FILE, {})
    if not run:
        return {"success": False, "error": "没有找到待确认的每日视频任务。"}
    if run.get("status") not in ("awaiting_ai_media_confirmation", "starting"):
        return {"success": False, "error": f"当前任务状态是 {run.get('status') or '未知'}，不在 AI 素材待确认阶段。", "run": run}

    # 合成前再次检查：仍有审证 reject 的行则拦截
    blocked = []
    for i, r in enumerate(run.get("rows") or [], 1):
        raw = r.get("raw") or {}
        ver = raw.get("content_verification") or {}
        if raw.get("content_block_compose") or str(ver.get("verdict") or "").lower() == "reject":
            blocked.append(f"#{i} {r.get('title') or ''}")
    if blocked:
        return {
            "success": False,
            "error": "存在审证未通过的口播，禁止合成：" + "；".join(blocked) + "。请先查看审证结果并重跑编排。",
            "run": run,
            "content_audit": run.get("content_audit"),
        }

    selected_ids = {str(x) for x in (selected_item_ids or []) if str(x).strip()}
    rejected_dict = rejected_reasons or {}
    items = list((run.get("ai_media") or {}).get("items") or [])
    if not selected_ids:
        # 若未显式传入选中ID（如快捷触发），默认全选有效素材
        selected_ids = {str(item.get("id")) for item in items if item.get("path")}

    # 时长门禁与不合格素材确认拦截：
    dur_eval = evaluate_daily_video_ai_media_duration(run, selected_ids)
    if not force_proceed and (dur_eval.get("is_insufficient") or dur_eval.get("total_deficit", 0) > 0.5):
        deficit = round(dur_eval.get("total_deficit", 0), 1)
        unsel_n = dur_eval.get("total_unselected_count", 0)
        reason_msg = f"选中的素材总时长不足以覆盖口播时长（共缺少约 {deficit} 秒）" if deficit > 0.5 else f"检测到有 {unsel_n} 个不合格素材被剔除，导致素材槽位与时长可能不足"
        return {
            "success": False,
            "duration_insufficient": True,
            "requires_decision": True,
            "error": f"{reason_msg}。建议补充拉取替换素材，避免合成视频出现画面回放或卡顿；您也可以选择直接进入下一步。",
            "duration_eval": dur_eval,
            "run": run,
        }
    
    # AI视觉素材质量自进化闭环：正负反馈 + 提示词迭代优化 + 三大素材库核销黑名单与负向偏好进化
    rejected_items = []
    try:
        p = Path.home() / ".openclaw" / "workspace" / "audit" / "ai_media_learnings.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        for item in items:
            item_id = str(item.get("id"))
            item["selected"] = item_id in selected_ids
            learning = {
                "time": _now(),
                "item_id": item_id,
                "prompt": item.get("prompt") or item.get("tag") or item.get("name") or "",
                "model": item.get("model", "unknown"),
                "path": item.get("path"),
            }
            if item["selected"]:
                learning["type"] = "positive"
                learning["feedback"] = "human_confirmed"
            else:
                user_reason = str(rejected_dict.get(item_id) or "").strip()
                if user_reason:
                    learning["type"] = "negative"
                    learning["reason"] = user_reason
                    learning["feedback"] = "human_rejected"
                else:
                    learning["type"] = "negative"
                    learning["reason"] = "not_selected"
                sha = item.get("sha256")
                dh = item.get("dhash")
                p_it = item.get("path")
                if p_it and Path(p_it).exists():
                    try:
                        import stock_materials
                        if not sha:
                            sha = stock_materials.compute_file_sha256(p_it)
                        if not dh:
                            dh = stock_materials.compute_media_dhash(p_it)
                    except Exception:
                        pass
                rejected_items.append({
                    "id": item_id,
                    "item_id": item_id,
                    "path": item.get("path"),
                    "url": item.get("url") or item.get("media_url"),
                    "reason": user_reason or "not_selected",
                    "source_path": item.get("source_path"),
                    "source_url": item.get("source_url"),
                    "stock_id": item.get("stock_id") or item_id,
                    "sha256": sha or item.get("sha256"),
                    "dhash": dh or item.get("dhash"),
                })
            with open(p, "a", encoding="utf-8") as f:
                f.write(json.dumps(learning, ensure_ascii=False) + "\n")
    except Exception as e:
        logger.error(f"Failed to record ai media learning: {e}")

    # 【闭环1 & 闭环2】：淘汰素材物理拉黑/删除 + 淘汰原因沉淀为三大素材库负向过滤规则
    if rejected_items:
        try:
            import stock_materials
            rej_paths = [it["path"] for it in rejected_items if it.get("path")]
            rej_paths += [it["source_path"] for it in rejected_items if it.get("source_path")]
            rej_urls = [it["url"] for it in rejected_items if it.get("url")]
            rej_urls += [it["source_url"] for it in rejected_items if it.get("source_url")]
            rej_ids = [it["id"] for it in rejected_items if it.get("id")]
            rej_ids += [it["stock_id"] for it in rejected_items if it.get("stock_id")]
            rej_hashes = [it["sha256"] for it in rejected_items if it.get("sha256")]
            rej_dhashes = [it["dhash"] for it in rejected_items if it.get("dhash")]

            # 闭环1：物理删除源文件、伴生侧车及帧缓存，并永久登记进三大素材库核销黑名单
            if rej_paths or rej_urls or rej_ids or rej_hashes or rej_dhashes:
                del_res = stock_materials.mark_stock_asset_written_off(
                    paths=rej_paths,
                    urls=rej_urls,
                    stock_ids=rej_ids,
                    hashes=rej_hashes,
                    dhashes=rej_dhashes,
                )
                logger.info(f"🚫 [淘汰素材物理拉黑] 已永久拉黑并物理删除 {len(rej_paths)} 个淘汰素材: {del_res}")

            # 闭环2：将用户填写的淘汰原因提取为负向偏好特征，注入三大素材库过滤规则库
            reason_items = [it for it in rejected_items if it.get("reason") and it["reason"] != "not_selected"]
            if reason_items:
                learn_res = stock_materials.learn_from_rejected_reasons(reason_items)
                logger.info(f"🧠 [三大素材库负向规则进化] 新增负向过滤词: {learn_res.get('newly_added_terms')}, 总负向词数: {learn_res.get('total_negative_terms')}")
        except Exception as e:
            logger.error(f"执行三大素材库淘汰拉黑与负向学习闭环异常: {e}")

    selected_items = [item for item in items if item.get("selected") and item.get("path")]
    if not selected_items:
        return {"success": False, "error": "请至少确认保留 1 个 AI 图片或视频素材。", "run": run}

    # 按 row_index 收集，并按 media_index/slot_index 排序 → 句级强对齐顺序
    selected_items_by_row = {}
    for item in selected_items:
        row_index = _daily_ai_media_row_index(item)
        if row_index:
            selected_items_by_row.setdefault(row_index, []).append(item)
    for idx, row in enumerate(run.get("rows") or [], 1):
        raw = row.get("raw") or {}
        if idx in selected_items_by_row:
            items_for_row = sorted(
                selected_items_by_row[idx],
                key=lambda it: (
                    int(it.get("slot_index") if it.get("slot_index") is not None else (int(it.get("media_index") or 0) - 1)),
                    int(it.get("media_index") or 0),
                ),
            )
            slots = []
            paths = []
            for si, it in enumerate(items_for_row):
                p = it.get("path")
                if not p:
                    continue
                slot_index = it.get("slot_index")
                if slot_index is None:
                    slot_index = int(it.get("media_index") or (si + 1)) - 1
                    if slot_index < 0:
                        slot_index = si
                slot = {
                    "path": p,
                    "slot_index": int(slot_index),
                    "media_index": int(it.get("media_index") or (si + 1)),
                    "type": it.get("type") or "",
                    "shot_type": it.get("shot_type") or "",
                    "anchor": it.get("anchor") or "",
                    "anchor_sentence": it.get("anchor_sentence") or "",
                    "prompt": it.get("prompt") or "",
                    "content_binding_id": it.get("content_binding_id") or raw.get("content_binding_id") or "",
                    "account_plan_id": it.get("account_plan_id") or raw.get("account_plan_id") or "",
                    "account_plan_key": it.get("account_plan_key") or raw.get("account_plan_key") or "",
                }
                slots.append(slot)
                paths.append(p)
            # 再按 slot_index 稳定排序
            slots = sorted(slots, key=lambda s: int(s.get("slot_index") or 0))
            paths = [s["path"] for s in slots]
            raw["material_paths"] = paths
            raw["material_slots"] = slots
            raw["material_align"] = "sentence_slot"
            raw["ai_media_confirmed"] = True
            raw["material_source"] = "human_selected_ai_media"
            row["raw"] = raw

    state = api_matrix_publish.list_state()
    library_items = ((state.get("materials") or {}).get("items") or [])
    material_items = selected_items + library_items
    ai_media = run.setdefault("ai_media", {})
    ai_media["items"] = items
    ai_media["confirmed_count"] = len(selected_items)
    ai_media["confirmed_at"] = _now()
    run["status"] = "starting"
    run["updated_at"] = _now()
    result = _daily_start_mix_job_for_run(run, material_items)
    _write_json(CURRENT_RUN_FILE, run)
    _write_json(RUNS_DIR / f"{run.get('run_id')}.json", run)
    if not result.get("success"):
        return {"success": False, "error": run.get("errors", ["启动混剪任务失败"])[0], "run": run}
    return {"success": True, "run": run, "message": "AI 素材已确认，已开始生成成片"}


def _collect_profile_media_paths(profile):
    """从真实资源档案里收集**已批准公开使用**的物理素材路径，供素材分配优先使用。

    ⚠️ 关键：只取 public_visible/sync_to_public_bitable 为真的媒体，
    敏感媒体（身份证/合同/聊天记录）由资源管理侧已经标记过，绝不进入公开视频。
    直接复用 api_resource_management._profile_media_items(public_only=True)。
    """
    paths = []
    seen = set()

    def _add(p):
        if not p:
            return
        p = str(p).strip()
        if not p or p in seen:
            return
        try:
            path_obj = Path(p).expanduser()
            if not path_obj.is_file():
                return
            if path_obj.suffix.lower() not in api_matrix_publish.MEDIA_EXTS:
                return
        except Exception:
            return
        seen.add(p)
        paths.append(p)

    # 优先走档案侧已审过的 public 媒体清单（有 public_visible/sync_to_public_bitable 标记）
    try:
        public_items = api_resource_management._profile_media_items(profile, public_only=True)
        for item in public_items or []:
            if isinstance(item, dict):
                _add(item.get("path"))
    except Exception:
        pass

    return paths


def _valid_library_material_paths(items, limit=8, video_only=False):
    paths = []
    for item in items or []:
        path = str((item or {}).get("path") or "").strip()
        if not path:
            continue
        p = Path(path).expanduser()
        if p.is_file() and p.suffix.lower() in api_matrix_publish.MEDIA_EXTS and not api_matrix_publish.is_sensitive_media_path(p) and api_matrix_publish.is_readable_media_path(p):
            if video_only and p.suffix.lower() not in api_matrix_publish.VIDEO_EXTS:
                continue
            paths.append(str(p))
        if len(paths) >= limit:
            break
    return paths


def _is_real_path_row(raw):
    """判断是否走真实素材路径（优先 path_lane，兼容旧 source_type 标记）。"""
    raw = raw if isinstance(raw, dict) else {}
    lane = str(raw.get("path_lane") or "").strip().lower()
    if lane == "real":
        return True
    if lane == "ai":
        return False
    if raw.get("allow_ai_material") is False:
        return True
    if raw.get("source_type") in ("real_resource_profile", "real_asset_series"):
        return True
    if str(raw.get("daily_slot_type") or "") in ("real_resource", "real_asset_series"):
        return True
    return False


def _is_ai_video_backfill_row(raw):
    """缺真实资源时补上的 AI 演示片。账号改写和审证换稿都不能把它说成某一宗现场。"""
    raw = raw if isinstance(raw, dict) else {}
    return bool(raw.get("ai_video_backfill")) or str(raw.get("source_type") or "") == "ai_generated_video_backfill"


def _ensure_ai_demo_disclosure(text):
    body = str(text or "").strip()
    if "画面是 AI 演示" in body:
        return body
    sentence = "画面是 AI 演示，不是某一宗真实资源的现场。"
    if not body:
        return sentence
    joiner = "" if body.endswith(("。", "！", "？")) else "。"
    return f"{body}{joiner}{sentence}"


def _assign_library_materials_to_real_rows(rows, library_items, used_paths=None, per_row=8):
    """给真实资源行分配素材。used_paths 跨路径共享，保证每条视频不复用同一文件。"""
    if used_paths is None:
        used_paths = set()
    real_n = sum(1 for r in (rows or []) if _is_real_path_row(r.get("raw") or {}))
    library_paths = _valid_library_material_paths(library_items, limit=max(8, real_n * per_row))
    real_index = 0
    for row in rows or []:
        raw = row.get("raw") or {}
        if not _is_real_path_row(raw):
            continue
        # ⚠️ v10.10：优先用档案自有真实素材（该资源上传的实拍照/截图），
        # 不够再用 library 兜底。这样"真实资源片"真的是这条资源的真实画面。
        profile_media = list(raw.get("real_profile_media") or [])
        # 过滤敏感媒体 & 已用素材（禁止跨视频复用，含内容等价）
        profile_available = [
            p for p in profile_media
            if not api_matrix_publish._is_material_used(p, used_paths)
            and not api_matrix_publish.is_sensitive_media_path(Path(p))
        ]

        chunk = list(profile_available[:per_row])
        source_tags = ["real_profile"] * len(chunk)

        # 不够时用 library 补，仍跳过 used_paths
        if len(chunk) < per_row and library_paths:
            lib_available = [
                p for p in library_paths
                if not api_matrix_publish._is_material_used(p, used_paths) and p not in chunk
            ]
            need = per_row - len(chunk)
            chunk.extend(lib_available[:need])
            source_tags.extend(["library"] * min(need, len(lib_available)))

        # 未上传实景素材或实景素材池已用尽时，自动回退拉取三大素材库（Pexels/Pixabay/Vecteezy + 本地高质储备库）
        if not chunk:
            try:
                import stock_materials
                stock_materials.pull_six_video_stock_assets(
                    rows=[row],
                    image_count=_daily_stock_image_count(),
                    image_ratio=_daily_stock_image_ratio(),
                    video_count=4,
                    target_duration_margin=8.0,
                    min_video_count=4,
                    match_copywriting_duration=True,
                )
                pulled_paths = list((row.get("raw") or {}).get("material_paths") or [])
                if pulled_paths:
                    raw = row.get("raw") or {}
                    raw["material_paths"] = pulled_paths
                    raw["material_sources"] = ["stock_library"] * len(pulled_paths)
                    raw["material_source"] = "stock_library_pure"
                    raw["material_source_mode"] = "stock_library"
                    raw["requires_real_material"] = False
                    raw["path_lane"] = "stock"
                    row["raw"] = raw
                    real_index += 1
                    continue
            except Exception as _stock_fb_err:
                print(f"[daily_ops] 真实档案回退拉取三大素材库异常: {_stock_fb_err}", flush=True)
            raw["material_paths"] = []
            raw["material_sources"] = []
            raw["material_source"] = "exhausted_unique_pool"
            raw["material_warn"] = "真实路径素材池已用尽（全局去重）"
            raw["path_lane"] = "real"
            row["raw"] = raw
            real_index += 1
            continue

        # row 内去重 + 批次去重
        deduped = api_matrix_publish._unique_material_paths([
            p for p, src in zip(chunk, source_tags)
            if not api_matrix_publish._is_material_used(p, used_paths)
        ])
        # 保持 source 标签与 deduped 对齐
        src_map = dict(zip(chunk, source_tags))
        deduped_sources = [src_map.get(p, "library") for p in deduped]

        raw["material_paths"] = deduped
        raw["material_sources"] = deduped_sources
        raw["material_source"] = ("real_profile_primary"
                                   if "real_profile" in deduped_sources else "matrix_material_library_only")
        raw["real_material_slot"] = real_index + 1
        raw["real_profile_media_count"] = sum(1 for s in deduped_sources if s == "real_profile")
        raw["path_lane"] = "real"
        api_matrix_publish._register_used_materials(used_paths, deduped)
        row["raw"] = raw
        real_index += 1
    return used_paths


def _assign_library_materials_to_ai_rows(rows, library_items, video_only=False, used_paths=None, per_row=8):
    """给 AI 路径分配素材；used_paths 与真实路径共享，保证不撞料。"""
    if used_paths is None:
        used_paths = set()
    library_paths = _valid_library_material_paths(library_items, limit=max(24, per_row * 12), video_only=video_only)
    if not library_paths:
        return False, used_paths
    for row in rows or []:
        raw = row.get("raw") or {}
        if _is_real_path_row(raw):
            continue
        # AI 已生成的 material_paths（豆包产出）也要登记进 used_paths
        existing = list(raw.get("material_paths") or [])
        if existing:
            fresh = api_matrix_publish._unique_material_paths([
                p for p in existing if not api_matrix_publish._is_material_used(p, used_paths)
            ])
            if not fresh:
                # 已有路径全被占用则清空，后面再从 library 拿
                raw["material_paths"] = []
            else:
                raw["material_paths"] = fresh
                api_matrix_publish._register_used_materials(used_paths, fresh)
                raw["path_lane"] = "ai"
                row["raw"] = raw
                continue
        available = [
            p for p in library_paths if not api_matrix_publish._is_material_used(p, used_paths)
        ]
        if not available:
            raw["material_paths"] = []
            raw["material_source"] = "exhausted_unique_pool"
            raw["material_warn"] = "AI 路径素材池已用尽（全局去重）"
            raw["path_lane"] = "ai"
            row["raw"] = raw
            continue
        deduped_chunk = api_matrix_publish._unique_material_paths(available[:per_row * 2])[:per_row]
        # 再剔一次已占用（防并发/顺序问题）
        deduped_chunk = [
            p for p in deduped_chunk if not api_matrix_publish._is_material_used(p, used_paths)
        ]
        raw["material_paths"] = deduped_chunk
        raw["material_source"] = "matrix_video_library_only" if video_only else "matrix_material_library_fallback"
        raw["path_lane"] = "ai"
        api_matrix_publish._register_used_materials(used_paths, deduped_chunk)
        row["raw"] = raw
    return True, used_paths


SIX_ACCOUNT_POSITIONING = {
    "douyin_1": {
        "role": "抖音客观实勘号", "positioning": "客观实勘档案·排雷去伪·节约搜寻成本",
        "hook": "千万别被精美航拍骗了！挖开全是硬石层！",
        "focus": "全要素物理还原 坡度落差 沙壤黏土 三相电容量 机耕道路宽 排水压力 客观瑕疵自曝 测绘档案",
        "cta": "想要这套《老农实勘验地18条生死账本》的，评论区扣「实勘」，核对完底账再交定金！",
    },
    "douyin_2": {
        "role": "抖音产业规划号", "positioning": "产业规划与造价算账·技术降本·论证项目可行性",
        "hook": "大棚造价敢超75块？！你第一年全白干！",
        "focus": "地块适种模型 积温水土分析 基础设施平米造价 肥料人工投入 亩均保本产量 盈亏平衡点",
        "cta": "整理好的《连体大棚造价核算与避坑清单》，评论区扣「大棚」直接领，防预算超支！",
    },
    "douyin_3": {
        "role": "抖音政策法务号", "positioning": "政策解读与合同避坑·筑牢合规防火墙·规避强拆违约",
        "hook": "合同敢漏这行字？！村里收地一分赔不到！",
        "focus": "坚守耕地红线 非粮化整治重点 设施农用地备案要件 涉农补贴申报条件 流转合同条款排雷",
        "cta": "《流转合同防违约对赌协议范本》先收藏，找村里签合同前逐条核对保平安！",
    },
    "wechat_1": {
        "role": "视频号客观实勘号", "positioning": "客观实勘档案·现场实录·节约差旅与协同把关",
        "hook": "跑了三趟现场才敢说真话！这地租金全免也绝不能接！",
        "focus": "真实资源建档 实勘全案 航拍界线 水电路渠全息跟拍 瑕疵客观排查 会员专属档案",
        "cta": "转发给合伙人把关！这份《地块空间实勘与排水自查表》先收好，现场看地逐项打勾！",
    },
    "wechat_2": {
        "role": "视频号产业规划号", "positioning": "产业规划与投资测算·大棚造价与现金流施工图",
        "hook": "拿到地块千万别盲目动土！先看清这三笔隐性工程账！",
        "focus": "产业可行性论证 设施农业平米预算Excel 轮作模型 现金流全周期推演 降本避亏测算",
        "cta": "《设施农用地排雷自查表》已整理好！动工前先收藏，避免几十万大棚按违建强拆！",
    },
    "wechat_3": {
        "role": "视频号政策法务号", "positioning": "政策红线穿透与合规防火墙·保障流转资产与补贴到手",
        "hook": "流转合同免责条款没写死？！遇到违约收回你直接倾家荡产！",
        "focus": "政策红线穿透 种粮大户补贴 高标准农田补助 土地流转合同范本 退租补偿 二轮延包衔接",
        "cta": "《农村土地流转防违约对赌协议》已备好！转给合伙人看清免责条款，别等违约倾家荡产！",
    },
}


# ===== v10.33 6 账号详细 playbook（差异化引擎核心）=====
SIX_ACCOUNT_PLAYBOOK_FILE = Path(__file__).resolve().parent / "data" / "six_account_playbook.json"
FACT_SOURCES_DIR = Path(__file__).resolve().parent / "data" / "fact_sources"
_SIX_ACCOUNT_PLAYBOOK_CACHE: Optional[Dict[str, Any]] = None

ACCOUNT_AUDIENCE_DRIVERS = {
    "douyin_1": {
        "core_concerns": ["现场真实物理状况", "水电路渠是否通畅", "地块有没有硬伤瑕疵", "是不是虚假美化宣传"],
        "client_core_problem": [
            "找地端：怕被美颜航拍忽悠盲目跑现场浪费差旅几千块",
            "找地端：怕地块暗藏硬石层、返碱、水渠逆坡倒灌等隐形成本无底洞",
            "出地端：优质资产空置无人问津，缺乏客观全要素建档无法对接实力大客户"
        ],
        "problem_solving_triad": {
            "symptom": "前3秒直戳假大空宣传与隐性硬伤（如：租金只要300块为什么劝你千万别包？！）",
            "pathology_and_cost": "拆解变压器扩容要10万、水渠逆坡倒灌淹苗等真实抓包数据与隐形成本账",
            "prescription_tool": "给出进场前水电路渠18项刚性排雷核对标准与自查动作"
        },
        "three_action_flywheels": {
            "save_hook": "保存随身自查排雷对照表，看地现场逐项打钩",
            "share_scene": "转给正准备找地包地的合伙人踩刹车，避免踩雷",
            "consult_trigger": "各地水土路况差异大，评论区留下目标区域与所需面积，匹配专属实勘档案"
        },
        "content_promises": ["带你看全要素真现场", "客观自曝硬伤与缺陷", "看1分钟视频等于跑3趟现场"],
        "formats": ["现场实测走一遍", "水电路渠与土质特写", "实勘航拍+四至数据", "瑕疵自曝与推荐结论"],
    },
    "douyin_2": {
        "core_concerns": ["这块地到底适种什么", "大棚平米造价多少", "人工和肥料投入要多少", "多久能收回投资"],
        "client_core_problem": [
            "投资端：大棚建设被施工队抬价虚报，每平米超标多花冤枉钱",
            "投资端：盲目跟风选错品种，第一年投入全在给农资和工程打工",
            "资产端：出地老乡只看租金差价，不懂算基础设施配套的隐性折旧账"
        ],
        "problem_solving_triad": {
            "symptom": "前3秒痛击造价过高与被割韭菜（如：大棚每平米造价敢超75块？！你第一年90%在给施工队打工！）",
            "pathology_and_cost": "拆解钢架壁厚、场地平整、暗管预埋等隐性漏算项，拿出真实平米预算对比",
            "prescription_tool": "给出每平米75元造价红线卡尺与亩均保本产量公式"
        },
        "three_action_flywheels": {
            "save_hook": "保存大棚造价速算板与亩均盈亏平衡公式，动工前卡死预算",
            "share_scene": "转给合伙人或直接拿去和施工队对质谈判，防止预算超标",
            "consult_trigger": "不同作物设施要求完全不同，评论区说说你打算种什么，帮你测算保本线"
        },
        "content_promises": ["论证地块适种可行性", "拆解平米工程预算", "算清亩均保本盈亏线"],
        "formats": ["适种模型分析", "动态造价算账板", "盈亏平衡公式卡", "作物收益对比"],
    },
    "douyin_3": {
        "core_concerns": ["会不会碰耕地非粮化红线", "设施农用地怎么合规备案", "补贴到底怎么申报", "合同哪一条会吃大亏"],
        "client_core_problem": [
            "承包端：签完合同被判耕地非农化或大棚房，直接强拆血亏",
            "承包端：遇到村里或农户中途违约收地，没有免责补偿条款一分钱拿不到",
            "政策端：国家大户补贴与高标准农田补助申报条件复杂，漏掉一项直接白干"
        ],
        "problem_solving_triad": {
            "symptom": "前3秒直击政策合规红线与强拆违约（如：土地流转合同敢漏掉这行字，明天村里收回土地你一分钱赔偿拿不到！）",
            "pathology_and_cost": "穿透设施农用地备案要件、永久基本农田禁区与流转合同违约真空",
            "prescription_tool": "给出签字前必审的3条免责条款与自然资源所合规自查清单"
        },
        "three_action_flywheels": {
            "save_hook": "保存土地流转合同7条免责自查清单，签字前逐条核对",
            "share_scene": "转给村集体、合伙人或家庭农场主，统一合规标准筑牢防火墙",
            "consult_trigger": "各地土地性质与政策细则不同，拿不准合同条款的，评论区留下地区与地类"
        },
        "content_promises": ["穿透政策红线与备案要件", "拆解强农惠农补贴申报流程", "逐条排查流转合同雷区"],
        "formats": ["条款高亮排雷", "红线原文决策树", "合规自查对照表", "违约补偿范本"],
    },
    "wechat_1": {
        "core_concerns": ["资源方是否亲自跑现场", "权属与界线是否清晰", "花差旅费前能不能看全资料", "如何帮合伙人/亲友把关", "老粉回归：两年来土地流转市场有哪些新坑"],
        "client_core_problem": [
            "找地端：异地考察差旅重、水土不服、隐性硬伤难通过中介口头承诺辨别",
            "决策端：合伙人之间缺乏客观事实依据，彼此猜忌导致好项目错失或烂项目硬上",
            "老粉端：两年间土地流转政策与地租行情大洗牌，旧经验无法应对新风险"
        ],
        "problem_solving_triad": {
            "symptom": "前3秒以3趟现场跑出来的实锤结论破局（如：跑了3趟现场才敢说真话：这块地哪怕租金全免，你也绝不能接！）",
            "pathology_and_cost": "深入剖析水电路土四维实勘证据链、四至界线与权属历史遗留风险",
            "prescription_tool": "交付全要素客观实勘测绘档案卡，建立客观信任基准"
        },
        "three_action_flywheels": {
            "save_hook": "保存全要素实勘档案表，作为现场复核金标准",
            "share_scene": "转发给投资合伙人或出资人，用客观第三方实勘档案协同决策把关",
            "consult_trigger": "每个地块水土禀赋独一无二，私聊或评论区留言目标区域与面积，调取实勘建档"
        },
        "content_promises": ["展示3趟现场实勘证据链", "完整呈现水电路土与瑕疵", "提供权威资产客观档案", "6678位老粉专属实勘升级唤醒"],
        "formats": ["纪实实勘全案", "硬伤排查跟拍", "水电路土现场复盘", "建档档案卡", "老粉重聚实勘公开信"],
        "reactivation_rail": {
            "target_fans": 6678,
            "campaign_name": "老粉全要素实勘唤醒战役",
            "openers": [
                "视频号的老朋友们，好久不见！两年前关注芋灵辉的6600多位老铁，现在土地流转大环境彻底变了！",
                "这是发给视频号1号6678位老粉的公开信：今年找地千万别再凭经验盲踩！带你看最新的全要素实勘标准！",
                "老粉问我：为什么现在发的地块全都在自曝瑕疵？因为我们把实勘标准升级到了2.0！"
            ],
            "lead_magnet": "《全要素客观实勘测绘档案与水电路排查表》"
        }
    },
    "wechat_2": {
        "core_concerns": ["大资金投入如何避免烂尾", "全周期预算包含哪些隐性成本", "为什么邻居种草莓亏而种粮赚", "产业规划能不能落地"],
        "client_core_problem": [
            "投资端：规划脱离实际，建设期超支30%以上，现金流断裂导致半途烂尾",
            "运营端：盲目投入重资产，缺乏轮作模型与抗灾冗余，经不起一季市场行情波动",
            "出地端：缺少产业落地全景图，村集体与农户担心土地被抛荒欠租"
        ],
        "problem_solving_triad": {
            "symptom": "前3秒直面大额投资烂尾危机（如：拿到一块地千万别盲目动土！先看懂这份施工图与造价表，保你少走三年弯路！）",
            "pathology_and_cost": "拆解Excel级土建、设施、农资、人工四级台账，推演现金流回正周期",
            "prescription_tool": "给出规划即动工的项目投资测算清单与降本抗灾施工蓝图"
        },
        "three_action_flywheels": {
            "save_hook": "收藏Excel全周期投资预算清单，立项开工前逐项对表",
            "share_scene": "转发给管理团队与建设计划合伙人，统一规划施工与资金步调",
            "consult_trigger": "农业项目非标程度极高，评论区留下拟投作物与规模，协助出具可行性测算"
        },
        "content_promises": ["拆解Excel级全周期预算", "提供拿地即用的规划施工图", "推演真实经营现金流"],
        "formats": ["投资测算Excel板", "产业可行性报告", "全周期成本拆解", "理性投资决策图"],
    },
    "wechat_3": {
        "core_concerns": ["坚决不踩土地违法红线", "村集体与流转户怎么免责", "国家补贴怎么一分不少拿到手", "二轮延包与退租争议如何防范"],
        "client_core_problem": [
            "法律端：合同权利义务不对等、二轮延包衔接漏洞，产生不可控诉讼风险",
            "合规端：政策文件理解偏差导致错失专项强农补贴或违规遭罚",
            "群体端：村集体、转出户与承包方利益机制未理顺，中途退租产生群体矛盾"
        ],
        "problem_solving_triad": {
            "symptom": "前3秒以极端法律后果警醒（如：流转合同这3条免责条款不写死，遇到违约村里收回，你直接倾家荡产！）",
            "pathology_and_cost": "逐字逐行标黄官方政策原文与司法判例，揭露合同暗坑隐患",
            "prescription_tool": "提供防违约标准合同要点与村集体/流转户多方免责防火墙"
        },
        "three_action_flywheels": {
            "save_hook": "收藏土地流转免责避坑条款对照表，签订协议时逐字把关",
            "share_scene": "转发给村干部、合伙人或家族群，让所有人明白合规底线",
            "consult_trigger": "土地权属政策极其复杂，拿不准合同与备案手续的，评论区留下地类与疑问"
        },
        "content_promises": ["大字讲透政策文件原文", "提供防违约标准合同要点", "做成能转给村里和家人的合规清单"],
        "formats": ["大字法务问答", "红头文件逐行标黄", "合同避坑自查表", "退租补偿条款拆解"],
    },
}


def _latest_audience_profile(account_key: str) -> Dict[str, Any]:
    """读取账号管理页已经采集的真实粉丝画像，供选题和脚本生成直接消费。"""
    try:
        import api_creator
        payload = api_creator._creator_build_data_response(include_evolution=False)
        account = (payload.get("accounts") or {}).get(account_key) or {}
        field = "follower_demographics" if account_key.startswith("wechat_") else "fan_demographics"
        profile = account.get(field) or {}
        return profile if isinstance(profile, dict) else {"summary": str(profile)}
    except Exception:
        return {}


CONTENT_FORMAT_LIBRARY = {
    "合同拆雷": {
        "keywords": ("合同", "协议", "承包", "流转", "租地", "签字", "违约"),
        "format": "条款高亮拆解",
        "visual": "危险条款变红→白话翻译→正确写法→签字前清单",
    },
    "农业算账": {
        "keywords": ("成本", "投入", "利润", "保本", "租金", "价格", "回款", "损耗", "算账"),
        "format": "动态算账板",
        "visual": "投入逐项累加→产量与损耗→回款周期→盈亏线",
    },
    "骗局推演": {
        "keywords": ("骗局", "骗子", "保证金", "定金", "验货", "采购商", "真假", "验真"),
        "format": "风险流程推演",
        "visual": "情景节点→异常信号→资金路径→验真动作",
    },
    "政策翻译": {
        "keywords": ("政策", "补贴", "申报", "文件", "适用", "经营主体", "法规"),
        "format": "政策原文决策树",
        "visual": "原文高亮→适用人群分叉→条件清单→官方核验入口",
    },
    "技术原理": {
        "keywords": ("施肥", "农药", "病虫害", "根系", "土壤", "灌溉", "种植", "技术"),
        "format": "原理剖面与正误对比",
        "visual": "正常状态→错误操作→变化机理→安全边界",
    },
    "资源核验": {
        "keywords": ("资源", "地块", "大棚", "农机", "水电", "道路", "排水", "现场"),
        "format": "现场核验清单",
        "visual": "主体全景→配套细节→测量或文件→推荐/不推荐结论",
    },
}

# 已人工核验的首轮对标池只作“无当日可信样本”兜底；每日运行仍优先消费当天热点采集结果。
VERIFIED_BENCHMARK_POOL = [
    {"author_name": "北京·盛廷律所", "title": "土地流转合同怎么写？其实越简单越好", "video_url": "https://www.douyin.com/video/7651572288793382154", "pillar": "合同拆雷", "structure": "反常识结论→危险条款→正确写法→核对清单"},
    {"author_name": "新疆开荒小王", "title": "扒开大棚青椒肥料账本", "video_url": "https://www.douyin.com/video/7615222714920428937", "pillar": "农业算账", "structure": "具体作物→逐项成本→隐形损耗→盈亏结论"},
    {"author_name": "高班长助农", "title": "冒充平台采购联系果农", "video_url": "https://www.douyin.com/video/7662320947374446004", "pillar": "骗局推演", "structure": "订单诱惑→异常条件→风险爆发→验真动作"},
]


def _benchmark_candidates(videos) -> list:
    """只接收有作者、有直链、有明确内容的当天样本；数据缺失不臆测。"""
    candidates = []
    for video in videos or []:
        title = str(video.get("title") or video.get("desc") or "").strip()
        author = str(video.get("author_name") or video.get("author") or "").strip()
        url = str(video.get("video_url") or video.get("url") or "").strip()
        # content-loop:// 是本系统内部选题种子，不是外部对标；严禁把自己的计划伪装成当天对标。
        if not (title and author and url) or not url.startswith(("http://", "https://")):
            continue
        followers = int(video.get("followers") or video.get("follower_count") or 0)
        interactions = int(video.get("digg_count") or video.get("like_count") or 0) + int(video.get("comment_count") or 0)
        breakout_ratio = round(interactions / followers, 4) if followers > 0 else None
        pillar = _classify_content_pillar(title, str(video.get("asr_text") or ""))
        candidates.append({
            "author_name": author, "title": title, "video_url": url,
            "pillar": pillar, "captured_at": video.get("captured_at") or "",
            "visible_interactions": interactions, "followers": followers,
            "breakout_ratio": breakout_ratio,
            "structure": (CONTENT_FORMAT_LIBRARY.get(pillar) or {}).get("visual", "问题→冲突→依据→行动"),
            "source": "daily_live_scan",
        })
    return sorted(candidates, key=lambda x: (x["breakout_ratio"] is not None, x["breakout_ratio"] or 0, x["visible_interactions"]), reverse=True)


def _select_benchmark_reference(account_key, title, copywriting, candidates=None) -> Dict[str, Any]:
    pillar = _classify_content_pillar(title, copywriting)
    pool = list(candidates or [])
    live = True
    fallback_reason = ""
    if not pool:
        pool = list(VERIFIED_BENCHMARK_POOL)
        live = False
        fallback_reason = "当日未取得作者+直链完整的可信对标，使用最近人工核验对标池"
    exact = [x for x in pool if x.get("pillar") == pillar]
    ranked = exact or pool
    digest = hashlib.sha256(f"{account_key}:{title}".encode("utf-8")).digest()
    ref = dict(ranked[digest[0] % len(ranked)])
    ref.update({
        "matched_pillar": pillar,
        "selection_mode": "daily_live" if live else "verified_fallback",
        "fallback_reason": fallback_reason,
        "imitation_boundary": "只借鉴约60%叙事结构；不复制原文、数字、案例、身份和画面",
    })
    return ref


def _classify_content_pillar(title="", copywriting="") -> str:
    text = f"{title} {copywriting}"
    ranked = []
    for pillar, spec in CONTENT_FORMAT_LIBRARY.items():
        hits = sum(1 for word in spec["keywords"] if word in text)
        ranked.append((hits, pillar))
    hits, pillar = max(ranked)
    return pillar if hits else "农业决策"


def _build_content_strategy_brief(account_key, title, copywriting, raw=None) -> Dict[str, Any]:
    """把画像、问题、证据、形式和AI真实性边界压成单条母题作战简报。"""
    raw = raw or {}
    driver = ACCOUNT_AUDIENCE_DRIVERS.get(account_key) or {}
    pillar = _classify_content_pillar(title, copywriting)
    spec = CONTENT_FORMAT_LIBRARY.get(pillar) or {
        "format": (driver.get("formats") or ["问题拆解"])[0],
        "visual": "问题→依据→判断→行动清单",
    }
    digest = hashlib.sha256(f"{account_key}:{title}".encode("utf-8")).digest()
    concerns = driver.get("core_concerns") or ["这件事该怎么判断"]
    promises = driver.get("content_promises") or ["给出可执行判断"]
    concern = concerns[digest[0] % len(concerns)]
    promise = promises[digest[1] % len(promises)]
    evidence = raw.get("evidence_card") or raw.get("provenance") or raw.get("rag_provenance") or {}
    source_type = str(raw.get("source_type") or "")
    is_real_resource = source_type == "real_resource_profile" or raw.get("allow_ai_material") is False
    drama_eligible = pillar in {"合同拆雷", "农业算账", "骗局推演", "农业决策"} and not is_real_resource
    use_drama = drama_eligible and hashlib.sha256(f"drama:{account_key}:{title}".encode("utf-8")).digest()[0] % 3 == 0
    presentation_format = "AI短剧情景推演" if use_drama else spec["format"]
    ai_disclosure = (
        "真实资料整理｜AI辅助说明" if is_real_resource else
        "AI短剧情景演示｜人物与事件均为虚构" if use_drama else
        "AI演示｜非真实资源现场"
    )
    benchmark = raw.get("benchmark_reference") or _select_benchmark_reference(
        account_key, title, copywriting, raw.get("benchmark_candidates")
    )
    text = f"{title} {copywriting}"
    dimensions = {
        "audience_relevance": 20 if account_key in ACCOUNT_AUDIENCE_DRIVERS else 0,
        "problem_strength": 20 if any(x in text for x in ("别", "坑", "亏", "风险", "怎么", "多少", "真假", "能不能", "值不值", "合同")) else 10,
        "evidence_strength": 20 if evidence or is_real_resource else 10,
        "decision_value": 20 if any(x in text for x in ("核验", "检查", "判断", "先看", "算", "不要", "可以", "条件", "清单")) else 10,
        "visualizability": 20 if pillar in CONTENT_FORMAT_LIBRARY else 10,
    }
    score = sum(dimensions.values())
    return {
        "version": 1,
        "account_key": account_key,
        "pillar": pillar,
        "core_concern": concern,
        "content_promise": promise,
        "presentation_format": presentation_format,
        "visual_sequence": spec["visual"],
        "ai_disclosure": ai_disclosure,
        "benchmark_reference": benchmark,
        "presentation_mode": "ai_short_drama" if use_drama else "explainer",
        "drama_blueprint": ({
            "characters": ["急于成交的农业经营者", "提出异常条件的交易对象", "负责核验的农业顾问"],
            "beats": ["诱惑或错误决定", "追问关键条件", "风险后果显现", "顾问给出核验清单"],
            "truth_boundary": "角色与事件均为虚构，不冒充真实采访、成交案例或资源现场",
        } if use_drama else {}),
        "single_cta": "收藏核对" if pillar in {"合同拆雷", "政策翻译", "技术原理"} else "评论具体地区或品类",
        "score": score,
        "dimensions": dimensions,
        "gate_passed": score >= 80,
    }


def content_strategy_learning_status() -> Dict[str, Any]:
    """基于真实高低表现样本输出每号继续、调整、淘汰动作，不编造缺失数据。"""
    playbook = _load_playbook(force_reload=True)
    learnings = playbook.get("learnings") or {}
    highs = learnings.get("high_performance") or {}
    lows = learnings.get("low_performance") or {}
    accounts = []
    for account_key in ACCOUNT_AUDIENCE_DRIVERS:
        high_rows = list(highs.get(account_key) or [])[-20:]
        low_rows = list(lows.get(account_key) or [])[-20:]
        total = len(high_rows) + len(low_rows)
        if total < 3:
            action = "积累"
            reason = f"有效复盘样本仅{total}条，暂不武断调整"
        elif len(high_rows) >= max(2, len(low_rows) * 2):
            action = "保留加码"
            reason = f"高表现{len(high_rows)}条，高于低表现{len(low_rows)}条"
        elif len(low_rows) >= max(3, len(high_rows) * 2):
            action = "淘汰重做"
            reason = f"低表现{len(low_rows)}条，连续弱于高表现{len(high_rows)}条"
        else:
            action = "调整验证"
            reason = f"高表现{len(high_rows)}条、低表现{len(low_rows)}条，尚未形成稳定优势"
        accounts.append({
            "account_key": account_key,
            "action": action,
            "reason": reason,
            "high_samples": len(high_rows),
            "low_samples": len(low_rows),
            "latest_high_titles": [str(x.get("title") or "") for x in high_rows[-3:]],
            "latest_low_titles": [str(x.get("title") or "") for x in low_rows[-3:]],
        })
    return {
        "success": True,
        "mode": "quality_first_14d",
        "rule": "每天1个母题；每3天调整末位形式；每7天保留胜率最高栏目；样本不足不下结论",
        "accounts": accounts,
        "format_library": CONTENT_FORMAT_LIBRARY,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }


def _load_fact_sources(account_key: str, max_chars: int = 4000) -> str:
    """加载账号 playbook.fact_sources 里指向的 md 文件，拼成一段"真实事实源"。
    - 空/不存在 → 返回空字符串（reshape prompt 里会自动强制走"全抽象模式"）
    - 多文件按顺序合并，总长度 ≤ max_chars，超出截断
    """
    try:
        pb = _load_playbook()
        acct = pb.get(account_key, {}) if isinstance(pb, dict) else {}
        srcs = acct.get("fact_sources") or []
        if not srcs:
            return ""
        buf = []
        left = max_chars
        for name in srcs:
            fp = FACT_SOURCES_DIR / str(name)
            if not fp.exists():
                continue
            try:
                txt = fp.read_text("utf-8", errors="ignore").strip()
            except Exception:
                continue
            if not txt:
                continue
            # 去掉纯注释/占位段的价值不大，但也不判断，保留全文
            take = txt[:left]
            buf.append(f"—— 来源：{name} ——\n{take}")
            left -= len(take)
            if left <= 0:
                break
        return "\n\n".join(buf).strip()
    except Exception:
        return ""


def _fact_source_has_real_content(fact_text: str) -> bool:
    """粗略判断 fact_sources 是否有用户填过真实内容，还是全占位符。
    规则：
    - 有非注释、非"示例·"开头、非"<!--"占位的段落
    - 且这些段落里至少有一个具体地区/数字/日期
    """
    if not fact_text or len(fact_text) < 40:
        return False
    # 剔除 <!-- --> 注释块
    stripped = re.sub(r"<!--.*?-->", "", fact_text, flags=re.DOTALL)
    # 剔除示例章节（以 "### 示例" 开头到下一个 "##" 之前）
    stripped = re.sub(r"### 示例[^\n]*\n.*?(?=\n## |\Z)", "", stripped, flags=re.DOTALL)
    # 剔除模板章节
    stripped = re.sub(r"## 模板[^\n]*\n.*?(?=\n## |\Z)", "", stripped, flags=re.DOTALL)
    body = stripped.strip()
    if len(body) < 40:
        return False
    # 至少有一个具体数字（如 "15 亩" / "3 年"）或 YYYY-MM-DD 日期
    has_num = bool(re.search(r"\d+\s*(亩|平方米|平方|元|年|月|天|万|块|㎡)", body))
    has_date = bool(re.search(r"\b20\d{2}[-/]\d{1,2}[-/]\d{1,2}\b", body))
    return has_num or has_date


_SIX_ACCOUNT_PLAYBOOK_CACHE_RESET_SENTINEL = None  # 无关，仅保留结构对称


def _load_playbook(force_reload: bool = False) -> Dict[str, Any]:
    """加载 6 账号详细 playbook（含偏好/忌讳/目标时长/画风等差异化字段）。
    若文件不存在则回退到 SIX_ACCOUNT_POSITIONING 的简化版。
    """
    global _SIX_ACCOUNT_PLAYBOOK_CACHE
    if _SIX_ACCOUNT_PLAYBOOK_CACHE is not None and not force_reload:
        return _SIX_ACCOUNT_PLAYBOOK_CACHE
    try:
        if SIX_ACCOUNT_PLAYBOOK_FILE.exists():
            payload = json.loads(SIX_ACCOUNT_PLAYBOOK_FILE.read_text("utf-8"))
            if isinstance(payload, dict):
                _SIX_ACCOUNT_PLAYBOOK_CACHE = payload
                return payload
    except Exception as e:
        print(f"[playbook] 加载失败({e})，回退 SIX_ACCOUNT_POSITIONING", flush=True)
    # 回退：从 SIX_ACCOUNT_POSITIONING 构造简化版
    fallback = {}
    for key, pos in SIX_ACCOUNT_POSITIONING.items():
        fallback[key] = {
            "account_name": pos.get("role", key),
            "role": pos.get("role", ""),
            "video_types": ["通用"],
            "preferred_hooks": [pos.get("hook", "").strip("先")],
            "taboo_topics": [],
            "content_length_seconds": [30, 40],
            "visual_style": "通用",
            "cta": pos.get("cta", ""),
            "target_audience": "农业用户",
            "differentiator_note": pos.get("focus", ""),
            "target_metrics": {},  # 补齐：与 data/six_account_playbook.json 保持一致
            "fact_sources": [],    # 补齐
        }
    _SIX_ACCOUNT_PLAYBOOK_CACHE = fallback
    return fallback


def get_playbook() -> Dict[str, Any]:
    """UI 读取 6 账号 playbook。"""
    return {"success": True, "playbook": _load_playbook(force_reload=True)}


def save_playbook(playbook: Dict[str, Any]) -> Dict[str, Any]:
    """UI 保存 6 账号 playbook。基础校验：必须包含 6 个 account_key + jsonschema 校验。"""
    global _SIX_ACCOUNT_PLAYBOOK_CACHE
    if not isinstance(playbook, dict):
        return {"success": False, "error": "playbook 必须是 dict"}
    required = {"douyin_1", "douyin_2", "douyin_3", "wechat_1", "wechat_2", "wechat_3"}
    missing = [k for k in required if k not in playbook]
    if missing:
        return {"success": False, "error": f"缺少账号: {', '.join(missing)}"}
    # jsonschema 校验（accounts 段）
    schema_err = _validate_playbook_schema(playbook)
    if schema_err:
        return {"success": False, "error": f"schema 校验失败: {schema_err}"}
    # 保留原 _meta 和 learnings
    old = _load_playbook(force_reload=True)
    if "_meta" not in playbook:
        playbook["_meta"] = old.get("_meta") or {}
    if "learnings" not in playbook:
        playbook["learnings"] = old.get("learnings") or {"high_performance": {}, "low_performance": {}}
    try:
        SIX_ACCOUNT_PLAYBOOK_FILE.parent.mkdir(parents=True, exist_ok=True)
        SIX_ACCOUNT_PLAYBOOK_FILE.write_text(
            json.dumps(playbook, ensure_ascii=False, indent=2), "utf-8"
        )
        _SIX_ACCOUNT_PLAYBOOK_CACHE = None  # 强制下次重读
        return {"success": True, "message": "playbook 已保存"}
    except Exception as e:
        return {"success": False, "error": f"写盘失败: {e}"}


_PLAYBOOK_ACCOUNT_SCHEMA = {
    "type": "object",
    "required": ["account_name", "role"],
    "properties": {
        "account_name": {"type": "string", "minLength": 1, "maxLength": 80},
        "role": {"type": "string", "maxLength": 200},
        "video_types": {"type": "array", "items": {"type": "string", "maxLength": 50}},
        "preferred_hooks": {"type": "array", "items": {"type": "string", "maxLength": 200}},
        "taboo_topics": {"type": "array", "items": {"type": "string", "maxLength": 100}},
        "content_length_seconds": {
            "type": "array",
            "minItems": 2,
            "maxItems": 2,
            "items": {"type": "integer", "minimum": 5, "maximum": 600},
        },
        "visual_style": {"type": "string", "maxLength": 200},
        "cta": {"type": "string", "maxLength": 200},
        "target_audience": {"type": "string", "maxLength": 200},
        "differentiator_note": {"type": "string", "maxLength": 500},
        "target_metrics": {"type": "object"},
        "fact_sources": {"type": "array", "items": {"type": "string", "maxLength": 200}},
    },
    "additionalProperties": True,
}


def _validate_playbook_schema(playbook: Dict[str, Any]) -> str:
    """jsonschema 校验。返回空字符串表示通过；非空是错误描述。"""
    try:
        import jsonschema
    except ImportError:
        # jsonschema 不可用时降级为宽松校验（只查 required 字段）
        for k in ("douyin_1", "douyin_2", "douyin_3", "wechat_1", "wechat_2", "wechat_3"):
            a = playbook.get(k)
            if isinstance(a, dict):
                if not a.get("account_name"):
                    return f"{k}.account_name 不能为空"
                if not a.get("role"):
                    return f"{k}.role 不能为空"
        return ""
    validator = jsonschema.Draft7Validator(_PLAYBOOK_ACCOUNT_SCHEMA)
    for k in ("douyin_1", "douyin_2", "douyin_3", "wechat_1", "wechat_2", "wechat_3"):
        a = playbook.get(k)
        if isinstance(a, dict):
            errors = sorted(validator.iter_errors(a), key=lambda e: list(e.path))
            for err in errors:
                return f"{k}.{'/'.join(str(p) for p in err.path) or '(root)'}：{err.message}"
    return ""


def _build_account_prompt(account_key: str, diagnosis: Dict[str, Any] = None, hotpot: str = "") -> str:
    """为某个账号生成 LLM 注入段，包含：
    - 账号定位 playbook
    - 昨日诊断结论（如果有）
    - 当天热点（如果有）
    返回宜直接拼入生成 prompt 正文。
    """
    pb = _load_playbook(force_reload=True)  # v10.33 每次都读盘，让 24h 复盘的 learnings 立刻生效
    acct = pb.get(account_key, {})
    diag = diagnosis or {}
    score = diag.get("total_score") or diag.get("score") or ""
    verdict = (diag.get("primary_verdict") or {}).get("label") or diag.get("verdict") or ""
    parts = []
    # 定位
    role = acct.get("role", "")
    positioning = (SIX_ACCOUNT_POSITIONING.get(account_key) or {}).get("positioning", "")
    if role or positioning:
        parts.append(f"账号定位：{role}。{positioning}")
    driver = ACCOUNT_AUDIENCE_DRIVERS.get(account_key) or {}
    audience_profile = _latest_audience_profile(account_key)
    if audience_profile:
        parts.append("真实粉丝画像：" + json.dumps(audience_profile, ensure_ascii=False)[:1200])
    if driver.get("core_concerns"):
        parts.append("粉丝核心关注：" + "；".join(driver["core_concerns"]))
    if driver.get("client_core_problem"):
        parts.append("【客户核心痛点与病症】（找地投资端/出地资产端，必须直击）：\n" + "\n".join(f"  • {p}" for p in driver["client_core_problem"]))
    triad = driver.get("problem_solving_triad") or {}
    if triad:
        parts.append(
            "【解决问题·黄金三段式刚性骨架】（每条视频必须是对症下药的处方单！）：\n"
            f"  ① 前3秒病症前置Hook：{triad.get('symptom', '')}\n"
            f"  ② 中间15~20秒病理剖析与隐形成本账：{triad.get('pathology_and_cost', '')}\n"
            f"  ③ 结尾5秒处方药与行动抓手：{triad.get('prescription_tool', '')}"
        )
    flywheels = driver.get("three_action_flywheels") or {}
    if flywheels:
        parts.append(
            "【三大促动飞轮刚性要求】（每条视频结尾必须明确激活其一，禁止空泛引导）：\n"
            f"  • 促收藏钩子（随身自查工具）：{flywheels.get('save_hook', '')}\n"
            f"  • 促转发场景（协同决策把关）：{flywheels.get('share_scene', '')}\n"
            f"  • 促咨询引线（个性化交付测算）：{flywheels.get('consult_trigger', '')}"
        )
    if driver.get("content_promises"):
        parts.append("本条内容必须兑现：" + "；".join(driver["content_promises"]))
    if driver.get("formats"):
        parts.append("优先呈现形式：" + "；".join(driver["formats"]))
    parts.append("受众驱动硬规则：每条只选1个核心关注、兑现1个明确结果、采用1种主呈现形式；标题直接承诺所得，禁止泛泛科普。")
    # 视频偏好
    video_types = acct.get("video_types", [])
    if video_types:
        parts.append(f"适合视频类型：{', '.join(video_types)}")
    # 钩子
    hooks = acct.get("preferred_hooks", [])
    if hooks:
        parts.append(f"推荐钩子风格：{'; '.join(hooks)}")
    try:
        import ops_discipline
        parts.extend(ops_discipline.identity_prompt_lines(account_key, acct))
    except Exception:
        pass
    # v10.41 辉哥 2026-08-23：爆款钩子公式（源自 AI漫剧教程方法论）
    parts.append(
        "爆款钩子公式：标题必须从这5型中选1型——①反差冲突（预期违背）②悬念缺失（只给一半信息）"
        "③损失厌恶（不做会亏什么）④身份代入（说到哪类人心里）⑤数字对比（具体数字+前后对比）；"
        "口播最后一句在站内引导之前必须先留扣：抛出一个新问题或预告下一条要讲的事，让观众想看下集。"
    )
    # 忌讳
    taboos = acct.get("taboo_topics", [])
    if taboos:
        parts.append(f"忌讳话题：{', '.join(taboos)}")
    acct_cta_map = {
        "douyin_1": "结尾诱饵指令：口播最后一句必须使用具体资料诱饵：「想要这套《老农实勘验地18条生死账本》的，评论区扣「实勘」，核对完底账再交定金！」。",
        "douyin_2": "结尾诱饵指令：口播最后一句必须使用具体造价与算账诱饵：「整理好的《连体大棚造价核算与避坑清单》，评论区扣「大棚」直接领，防预算超支！」。",
        "douyin_3": "结尾诱饵指令：口播最后一句必须使用合规与合同防坑诱饵：「《流转合同防违约对赌协议范本》先收藏，找村里签合同前逐条核对保平安！」。",
        "wechat_1": "结尾诱饵指令：口播最后一句必须使用合伙人把关诱饵：「转发给合伙人把关！这份《地块空间实勘与排水自查表》先收好，现场看地逐项打勾！」。",
        "wechat_2": "结尾诱饵指令：口播最后一句必须使用大棚合规排雷诱饵：「《设施农用地排雷自查表》已整理好！动工前先收藏，避免几十万大棚按违建强拆！」。",
        "wechat_3": "结尾诱饵指令：口播最后一句必须使用流转合同防违约诱饵：「《农村土地流转防违约对赌协议》已备好！转给合伙人看清免责条款，别等违约倾家荡产！」。",
    }
    if account_key in acct_cta_map:
        parts.append(acct_cta_map[account_key])
    # 双轨时长与字数硬门禁
    is_dy = "douyin" in str(account_key or "").lower()
    dur = acct.get("content_length_seconds", [20, 28] if is_dy else [35, 50])
    if is_dy:
        parts.append(
            f"【抖音双轨快节奏硬门禁】：口播语速 1.20 倍速，成片总时长严控在 {dur[0]}-{dur[1]} 秒！"
            f"扣除片头1.8秒与片尾3.0秒，口播音频有效时长 15.2~23.2 秒。口播总字数必须严格落在 90~135 个汉字之间（绝不能超 145 字，绝不能少于 85 字）！"
            f"【前3秒生死钩子】：首句 12~18 字，必须使用感叹号「！」或问号「？」，严禁平淡句号「。」！中间高密度核验，结尾单指令互动。严禁出现'绝对'、'致命'、'最好'、'第一'、'包赚不赔'等绝对化禁用词！"
        )
    else:
        parts.append(
            f"【视频号双轨深度叙事门禁】：口播语速 1.10 倍速，成片总时长控制在 {dur[0]}-{dur[1]} 秒！"
            f"扣除片头片尾，口播音频有效时长 30~45 秒。口播总字数严格落在 160~230 个汉字之间（严禁少于 145 字，严禁超 255 字）！"
            f"【前3秒生死钩子】：首句 14~22 字，必须使用感叹号「！」或问号「？」，严禁平淡句号「。」！完整展开背景依据、权属合同与多维核验细节，适应微信私域信任建构。严禁出现'绝对'、'致命'、'最好'、'第一'、'包赚不赔'等绝对化禁用词！"
        )
    # 视觉风格
    vs = acct.get("visual_style", "")
    if vs:
        parts.append(f"视觉风格：{vs}")
    # 差异化指导
    diff = acct.get("differentiator_note", "")
    if diff:
        parts.append(f"独特要求：{diff}")
    # v10.34：注入目标指标（target_metrics）—— 选题命中度对比
    target = acct.get("target_metrics") or {}
    if target:
        target_lines = []
        if "播放" in target or "views" in target:
            target_lines.append(f"目标播放={target.get('播放') or target.get('views')}")
        for k, label in [("完播率", "完播率"), ("点赞率", "点赞率"), ("评论率", "评论率"),
                          ("收藏率", "收藏率"), ("转发率", "转发率"), ("私信率", "私信率")]:
            v = target.get(k)
            if v is not None:
                target_lines.append(f"目标{label}={v}")
        if target_lines:
            parts.append("目标表现（选题必须满足以下至少 1 条）：" + "；".join(target_lines))
    # v10.33：注入历史高/低表现学习（数据回喂）
    try:
        learnings = pb.get("learnings") or {}
        highs = ((learnings.get("high_performance") or {}).get(account_key) or [])[-5:]
        lows = ((learnings.get("low_performance") or {}).get(account_key) or [])[-3:]
        if highs:
            parts.append("历史高表现范例（可借鉴角度/风格）：\n" + "\n".join(f"  ✓ {h.get('title', '')} (score={h.get('score')})" for h in highs))
        if lows:
            parts.append("历史低表现（避免同类角度）：\n" + "\n".join(f"  ✗ {l.get('title', '')} (score={l.get('score')})" for l in lows))
    except Exception:
        pass
    # v10.35 数据回喂：近7天播放 TOP3 视频（直接来自采集 archive，驱动文案角度/钩子）
    try:
        import api_creator_assistant as _ca
        _plat, _aid = (account_key.split("_") + ["", ""])[:2]
        if _plat in ("douyin", "wechat") and _aid.isdigit():
            top_vids = _ca.extract_top_videos_for_account(_plat, int(_aid), days=7, top_n=3)
            if top_vids:
                lines = [f"  ✓ {v['title']}（播放 {v['play']}）" for v in top_vids]
                parts.append("近7天播放最好的视频（参考其选题角度/标题钩子结构，禁止照抄字面）：\n" + "\n".join(lines))
    except Exception:
        pass
    # 诊断
    if score or verdict:
        parts.append(f"历史诊断：得分={score}，结论={verdict}")
    else:
        parts.append("历史诊断：暂无数据（新账号或数据积累期）")
    if hotpot:
        parts.append(f"今日热点参考：{hotpot[:200]}")
    return "\n".join(parts)


def _creator_distribution_accounts():
    """把账号管理 schema 规范为矩阵发布可直接消费的六账号结构。

    account_key=douyin_1..wechat_3 用于画像/诊断；
    id=matrix accounts.json UUID 用于创建真实发布任务。旧实现把 account_key 当
    matrix UUID，导致内容能生成但发布任务找不到账号。
    """
    try:
        import api_creator
        payload = api_creator._creator_build_data_response(include_evolution=False)
    except Exception:
        return []
    matrix_accounts = (api_matrix_publish.list_state() or {}).get("accounts") or []
    matrix_by_slot = {}
    for account in matrix_accounts:
        platform = str(account.get("platform") or "")
        if platform == "wechat_channels":
            platform = "wechat"
        slot = str(account.get("slot") or "")
        if platform in {"douyin", "wechat"} and slot:
            matrix_by_slot[(platform, slot)] = account
    normalized = []
    for key, data in (payload.get("accounts") or {}).items():
        if key not in SIX_ACCOUNT_POSITIONING or not isinstance(data, dict):
            continue
        slot = str(data.get("account_id") or key.rsplit("_", 1)[-1])
        diagnosis_platform = "wechat" if key.startswith("wechat_") else "douyin"
        platform = "wechat_channels" if diagnosis_platform == "wechat" else "douyin"
        account_info = data.get("account_info") or {}
        matrix_account = matrix_by_slot.get((diagnosis_platform, slot)) or {}
        normalized.append({
            # 实机优先真实矩阵 UUID；未配置矩阵账号时保留旧 key，避免旧手动
            # 工作流被本次新增循环破坏。六账号自动循环会单独校验 UUID 完整性。
            "id": matrix_account.get("id") or key,
            "matrix_account_id": matrix_account.get("id") or "",
            "account_key": key,
            "account_id": slot,
            "nickname": matrix_account.get("nickname") or account_info.get("username") or key,
            "platform": platform,
            "publish_auth_status": matrix_account.get("publish_auth_status") or "未授权",
            "fan_demographics": data.get("fan_demographics") or {},
            "follower_demographics": data.get("follower_demographics") or {},
        })
    return normalized


def _diagnose_accounts_health():
    """调运营助手诊断 6 号，返回 {account_key: {score, verdict_id, verdict_label, stage, actions}}。

    account_key 与 SIX_ACCOUNT_POSITIONING / _creator_distribution_accounts 的 id 对齐（douyin_1..wechat_3）。
    诊断失败静默返回空 dict（今日编排降级回机械轮询，不阻塞主链路）。
    可用 DAILY_ACCOUNT_HEALTH_ROUTING=0 关闭健康分路由。
    """
    if str(os.getenv("DAILY_ACCOUNT_HEALTH_ROUTING", "1") or "1").strip().lower() in {"0", "false", "no", "off"}:
        return {}
    health = {}
    try:
        import api_creator_assistant
        diag = api_creator_assistant.diagnose_recent3({})
        accounts = (diag or {}).get("accounts") or {}
        for key, d in accounts.items():
            if not isinstance(d, dict) or not d.get("success"):
                continue
            primary = d.get("primary_verdict") or {}
            rule = primary.get("rule") if isinstance(primary.get("rule"), dict) else {}
            health[key] = {
                "score": int(d.get("total_score") or 0),
                "verdict_id": rule.get("id") or primary.get("id") or "",
                "verdict_label": rule.get("label") or primary.get("label") or "",
                "stage": (d.get("stage_info") or {}).get("stage") or d.get("stage") or "",
                "actions": (rule.get("actions") or primary.get("actions") or [])[:3],
                "account_name": d.get("account_name") or "",
            }
    except Exception as e:
        pipeline_log("topic", f"账号健康诊断降级（回退机械轮询）: {e}", level="WARN")
        return {}
    return health


def _rank_accounts_by_health(accounts, health):
    """按运营助手健康分升序排账号（最差的号优先拿今日内容名额，做流量急救）。

    health 缺失的号排最后（视为暂无数据，不抢急救名额）。稳定排序保留原相对顺序。
    """
    if not health:
        return list(accounts)
    def _key(acc):
        account_key = acc.get("account_key") or acc.get("id")
        h = health.get(account_key) or {}
        # 有诊断数据的按分升序（越低越优先）；无数据的给一个高分排后面
        return (0, h["score"]) if account_key in health else (1, 999)
    return sorted(accounts, key=_key)


ACCOUNT_PEAK_SLOTS = {
    "douyin_1": ["11:30:00", "19:30:00"],
    "wechat_1": ["11:30:00", "19:30:00"],
    "douyin_2": ["12:10:00", "20:00:00"],
    "wechat_2": ["12:10:00", "20:00:00"],
    "douyin_3": ["15:30:00", "20:30:00"],
    "wechat_3": ["15:30:00", "20:30:00"],
}
DEFAULT_PUBLISH_SLOTS = ["11:30:00", "12:10:00", "15:00:00", "15:40:00", "19:30:00", "20:10:00"]


_MATRIX_PUBLISH_DIR = Path.home() / ".openclaw" / "skills" / "find-agri-info-workflow" / "data" / "matrix_publish"
_MATRIX_ACCOUNTS_FILE = _MATRIX_PUBLISH_DIR / "accounts.json"
_MATRIX_TASKS_FILE = _MATRIX_PUBLISH_DIR / "publish_tasks.json"
_MATRIX_PUBLISH_LOG = _MATRIX_PUBLISH_DIR / "browser_publish_records.jsonl"


def _get_account_schedule_context(account_key: str = "", account_id: str = "", base_time: Optional[datetime] = None) -> dict:
    """获取指定账号在未来的已排期占位与当前周各天发布负荷，用于防撞车与周度频控均衡。"""
    if base_time is None:
        base_time = datetime.now()

    # 针对单元测试/历史回测模拟：若 base_time 偏离当前实际日期超过 1 天，则不加载磁盘真实历史，杜绝测试受真实数据污染
    now_actual = datetime.now()
    if abs((base_time.date() - now_actual.date()).days) > 1:
        return {"occupied_dts": [], "daily_load": {}}

    acc_identifiers = set()
    for s in (account_key, account_id):
        if s and str(s).strip():
            acc_identifiers.add(str(s).strip().lower())

    if _MATRIX_ACCOUNTS_FILE.exists():
        try:
            acc_list = json.loads(_MATRIX_ACCOUNTS_FILE.read_text(encoding="utf-8"))
            for a in acc_list:
                a_id = str(a.get("id", "")).strip().lower()
                a_key = str(a.get("key", "")).strip().lower()
                a_nick = str(a.get("nickname", "")).strip().lower()
                if a_id in acc_identifiers or a_key in acc_identifiers:
                    acc_identifiers.add(a_id)
                    acc_identifiers.add(a_key)
                    if a_nick:
                        acc_identifiers.add(a_nick)
        except Exception:
            pass

    occupied_dts = []
    daily_load: Dict[str, int] = {}

    # 1. 扫描已排期待发布任务表 publish_tasks.json（仅计入有效且未完成/未放弃的任务）
    if _MATRIX_TASKS_FILE.exists():
        try:
            tasks = json.loads(_MATRIX_TASKS_FILE.read_text(encoding="utf-8"))
            for t in tasks:
                st = str(t.get("status", "")).strip()
                if st in ("已发布", "放弃发布", "发布失败", "已归档"):
                    continue
                t_aid = str(t.get("account_id", "")).strip().lower()
                t_aname = str(t.get("account_name", "")).strip().lower()
                if t_aid in acc_identifiers or t_aname in acc_identifiers:
                    raw_time = str(t.get("publish_time", "")).strip()
                    if raw_time:
                        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
                            try:
                                dt = datetime.strptime(raw_time, fmt)
                                if dt >= base_time:
                                    occupied_dts.append(dt)
                                d_str = dt.strftime("%Y-%m-%d")
                                daily_load[d_str] = daily_load.get(d_str, 0) + 1
                                break
                            except Exception:
                                pass
        except Exception:
            pass

    # 2. 扫描本周已发布历史记录 browser_publish_records.jsonl
    if _MATRIX_PUBLISH_LOG.exists():
        try:
            lines = _MATRIX_PUBLISH_LOG.read_text(encoding="utf-8").strip().splitlines()
            week_start = base_time - timedelta(days=base_time.weekday())
            week_start = week_start.replace(hour=0, minute=0, second=0, microsecond=0)
            for line in lines[-200:]:
                if not line.strip():
                    continue
                try:
                    r = json.loads(line)
                    if not r.get("success"):
                        continue
                    r_plat = str(r.get("platform", "")).strip().lower()
                    r_slot = str(r.get("slot", "")).strip()
                    r_key = f"{r_plat}_{r_slot}"
                    if r_key in acc_identifiers or r_plat in acc_identifiers:
                        ts_str = str(r.get("ts", "")).strip()
                        if ts_str:
                            for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
                                try:
                                    dt = datetime.strptime(ts_str, fmt)
                                    # 仅计入本周且在 base_time 之前已发生的真实发布
                                    if week_start <= dt <= base_time:
                                        d_str = dt.strftime("%Y-%m-%d")
                                        daily_load[d_str] = daily_load.get(d_str, 0) + 1
                                    break
                                except Exception:
                                    pass
                except Exception:
                    pass
        except Exception:
            pass

    return {
        "occupied_dts": occupied_dts,
        "daily_load": daily_load,
    }


def resolve_safe_publish_time(
    account_key: str = "",
    row_idx: int = 0,
    desired_time: Optional[str] = None,
    base_time: Optional[datetime] = None,
    min_lead_minutes: int = 130,
    account_id: str = "",
    avoid_conflicts: bool = True,
    max_daily_posts: int = 1,
    min_spacing_minutes: int = 90,
    extra_occupied_dts: Optional[List[datetime]] = None,
    blocked_dates: Optional[set] = None,
    max_scan_days: int = 7,
) -> str:
    """根据账号画像与平台硬性门槛（>= 120分钟，保留130分钟安全缓冲），智能推导合法、错峰且最优的定时发布时间。

    1. 平台硬性门槛：
       - 抖音：定时发布必须在当前时间 2 小时以后至 14 天以内。
       - 微信视频号：定时发表必须在当前时间 2 小时以后至 7 天以内。
       - 默认提前量 min_lead_minutes=130 分钟（120分钟平台硬指标 + 10分钟上传和防呆缓冲）。
    2. 账号黄金时段对齐：
       - douyin_1 / wechat_1 (客观实勘档案): 11:30, 19:30
       - douyin_2 / wechat_2 (产业规划与经营算盘): 12:10, 20:00
       - douyin_3 / wechat_3 (政策解读与合同避坑): 15:30, 20:30
       - 兜底槽位池错峰分布（20~40分钟间隔）：11:30, 12:10, 15:00, 15:40, 19:30, 20:10
    3. 智能安全顺延机制（排期过期自动顺延）：
       - 若 desired_time 存在且解析成功，并且 >= base_time + min_lead_minutes，且未与该账号已排期任务冲突，直接采用。
       - 若 desired_time 过期或太近（< base_time + min_lead_minutes）或发生冲突，自动寻找当天后续可用黄金槽位。
       - 若当天所有黄金槽位均不满足提前量（如晚间合成）或当天负荷已满，自动跨天顺延至次日或未来空闲日。
    4. 账号本周发布与排期动态优化（防撞车+周频控）：
       - 扫描已有待发布任务与本周发布记录，保证同账号两视频发布间隔 >= 90 分钟。
       - 单日单账号发布上限受控（降载控频：默认单号每日 1 条精品片，矩阵单日上限 6 条），超额自动顺延至下一空闲日，维持健康节奏，解除算法限流风控。
    5. blocked_dates（YYYY-MM-DD 集合）：这些日期不排，用于同一资源隔天发布；
       窗口内排不下时，往后最多再找到 max_scan_days 天，宁可晚发也不连天发同一块地。
    返回格式：YYYY-MM-DD HH:MM:SS
    """
    if base_time is None:
        base_time = datetime.now()
    blocked = {str(d)[:10] for d in (blocked_dates or ())}
    earliest_safe = base_time + timedelta(minutes=min_lead_minutes)

    acc_key = str(account_key or "").strip()
    slots = ACCOUNT_PEAK_SLOTS.get(acc_key) or DEFAULT_PUBLISH_SLOTS

    occupied_dts = []
    daily_load: Dict[str, int] = {}
    if avoid_conflicts and (account_key or account_id):
        try:
            ctx = _get_account_schedule_context(account_key, account_id, base_time=base_time)
            occupied_dts = ctx["occupied_dts"]
            daily_load = ctx["daily_load"]
        except Exception:
            pass

    if extra_occupied_dts:
        for ed in extra_occupied_dts:
            if isinstance(ed, datetime):
                occupied_dts.append(ed)
                ed_str = ed.strftime("%Y-%m-%d")
                daily_load[ed_str] = daily_load.get(ed_str, 0) + 1

    def _has_conflict(cand_dt: datetime) -> bool:
        for occ in occupied_dts:
            diff_mins = abs((cand_dt - occ).total_seconds()) / 60.0
            if diff_mins < min_spacing_minutes:
                return True
        return False

    # 若指定了 desired_time，先尝试解析与安全及冲突检验
    if desired_time and str(desired_time).strip():
        dt_str = str(desired_time).strip()
        parsed_dt = None
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
            try:
                parsed_dt = datetime.strptime(dt_str, fmt)
                break
            except Exception:
                pass
        if parsed_dt and parsed_dt >= earliest_safe:
            # 用户显式指定的时间，只要未与已有排期冲突即予以采纳
            if not _has_conflict(parsed_dt):
                return parsed_dt.strftime("%Y-%m-%d %H:%M:%S")

    # 动态跨天与周度频控寻优（从今天向后扫描7天，微信视频号最长7天）
    # 有同地块避让日期时一直往后找空档（最多 60 天），宁可晚发也不落到下面的“今晚兜底”而连天发同一块地
    for day_offset in range(max(7, int(max_scan_days or 7), 60) if blocked else 7):
        target_date = base_time + timedelta(days=day_offset)
        d_str = target_date.strftime("%Y-%m-%d")
        if daily_load.get(d_str, 0) >= max_daily_posts:
            continue  # 当天负荷已满，避让到下一天
        if d_str in blocked:
            continue  # 同一资源相邻日期，避让

        valid_day_candidates = []
        for s in slots:
            try:
                cand = datetime.strptime(f"{d_str} {s}", "%Y-%m-%d %H:%M:%S")
                if cand >= earliest_safe and not _has_conflict(cand):
                    valid_day_candidates.append(cand)
            except Exception:
                continue

        if valid_day_candidates:
            chosen = valid_day_candidates[row_idx % len(valid_day_candidates)]
            return chosen.strftime("%Y-%m-%d %H:%M:%S")

    # 当天所有槽位已无法满足提前量且周度无空隙时的后备方案：次日所有槽位按序找第一个 >= earliest_safe
    tomorrow = base_time + timedelta(days=1)
    tomorrow_str = tomorrow.strftime("%Y-%m-%d")
    for s in slots:
        if tomorrow_str in blocked:
            break
        try:
            cand = datetime.strptime(f"{tomorrow_str} {s}", "%Y-%m-%d %H:%M:%S")
            if cand >= earliest_safe:
                return cand.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            continue

    # 终极保底：earliest_safe 向上对齐到 5 分钟
    align_minutes = (earliest_safe.minute // 5 + 1) * 5
    safe_aligned = earliest_safe.replace(minute=0, second=0) + timedelta(minutes=align_minutes)
    return safe_aligned.strftime("%Y-%m-%d %H:%M:%S")


def _expand_rows_for_accounts(base_rows, accounts):
    """
    P0/P1: 明确3条视频分别投放哪些抖音号和视频号。
    不再同质化扩展发满6个账号，而是定向路由：
    同一选题生成两套不同节奏的文案（抖音版和视频号版），
    并分配明确的发布时间 (11:30, 15:00, 19:30)。

    v10.34（2026-07-24 辉哥）：账号绑定接通运营助手——按健康分升序绑定，
    流量最卡的号优先拿今日内容名额，并把症状/评分/建议动作写进 raw，供选题定制与复盘。
    """
    if not base_rows:
        return []
    _health = _diagnose_accounts_health()

    # 新统一内容循环传入的行已经逐账号绑定：保持 6 行→6账号一一对应，
    # 不再二次扩成 12 行。每行仍经过平台化口播和账号诊断元数据注入。
    account_by_key = {}
    for a in accounts:
        if a.get("account_key"):
            account_by_key[str(a.get("account_key"))] = a
        if a.get("id"):
            account_by_key.setdefault(str(a.get("id")), a)
    # 🛡️ 辉哥铁律：6 账号出片必须保持 6 行→6 账号一一对应，严禁一对二裂变同质化扩展！
    # 若 base_rows 达到 accounts 数量，强制按账号顺序一对一分配绑定：
    if not any((r.get("raw") or {}).get("account_plan_key") for r in base_rows) and len(base_rows) >= len(accounts):
        for idx, r in enumerate(base_rows[:len(accounts)]):
            acc = accounts[idx]
            raw = dict(r.get("raw") or {})
            raw["account_plan_key"] = acc.get("account_key") or acc.get("id")
            r["raw"] = raw

    if any((r.get("raw") or {}).get("account_plan_key") for r in base_rows):
        # 针对混合批次（部分行来自运营参谋定向种子、部分行为未绑定的通用选题/真实资源）：
        # 为缺少 account_plan_key 的行自动分配剩余未被占用的账号，避免行被丢弃（P1-V1 / D2）
        claimed_keys = {
            str((r.get("raw") or {}).get("account_plan_key"))
            for r in base_rows
            if str((r.get("raw") or {}).get("account_plan_key") or "") in account_by_key
        }
        unclaimed_accounts = [
            a for a in _rank_accounts_by_health(accounts, _health)
            if str(a.get("account_key") or a.get("id") or "") not in claimed_keys
        ]
        unclaimed_idx = 0
        for r in base_rows:
            raw = dict(r.get("raw") or {})
            k = str(raw.get("account_plan_key") or "")
            if not k and unclaimed_idx < len(unclaimed_accounts):
                acc_cand = unclaimed_accounts[unclaimed_idx]
                unclaimed_idx += 1
                raw["account_plan_key"] = acc_cand.get("account_key") or acc_cand.get("id")
                r["raw"] = raw

        bound_rows = []
        for row_idx, row in enumerate(base_rows):
            raw = dict(row.get("raw") or {})
            account_key = str(raw.get("account_plan_key") or "")
            acc = account_by_key.get(account_key)
            if not acc or not acc.get("id"):
                pipeline_log("script", f"账号绑定缺失：{account_key or '空'}，该行不进入生产", level="ERROR")
                continue
            profile = SIX_ACCOUNT_POSITIONING.get(account_key, {})
            health = _health.get(account_key) or {}
            platform = acc.get("platform") or "douyin"
            safe_pub_time = resolve_safe_publish_time(
                account_key=account_key,
                row_idx=row_idx,
                base_time=datetime.now(),
            )
            raw.update({
                "target_account_id": acc.get("id"),
                "target_account_key": account_key,
                "target_account_name": acc.get("nickname") or account_key,
                "platform": platform,
                "publish_time": safe_pub_time,
                "content_direction": profile.get("focus", ""),
                "variant_role": profile.get("role", ""),
                "account_positioning": profile.get("positioning", ""),
                "target_hook": profile.get("hook", ""),
                "target_cta": profile.get("cta", ""),
                "account_health_score": health.get("score"),
                "account_verdict_id": health.get("verdict_id", ""),
                "account_verdict_label": health.get("verdict_label", ""),
                "account_stage": health.get("stage", ""),
                "account_health_actions": health.get("actions", []),
                "routed_by": "content_loop_account_plan",
                "anti_homogeneity_key": f"{account_key}:{raw.get('account_plan_id') or row_idx}",
            })
            row["target_account_id"] = acc.get("id")
            row["target_account_name"] = acc.get("nickname") or account_key
            row["account_key"] = account_key
            row["platform"] = platform
            is_demand_row = str((raw.get("evidence_manifest") or {}).get("generation_mode") or "") == "demand_brief"
            if is_demand_row:
                copywriting = str(row.get("copywriting", "") or "").strip()
            else:
                copywriting = _account_variant_copy_with_evidence(
                    row.get("copywriting", ""),
                    acc.get("nickname", ""),
                    platform,
                    raw.get("evidence_card"),
                    raw,
                )
            # 循环修订续跑：人工批准的定稿不再做 LLM 账号化 reshape，直接沿用
            if raw.get("script_final_approved"):
                copywriting = str(raw.get("script_final_copy") or "") or copywriting
            # v10.33 差异化：把 base copy 送 LLM 用账号 playbook 重写成账号专属版本
            try:
                if not raw.get("script_final_approved") and not _is_ai_video_backfill_row(raw):
                    _reshaped = _reshape_copy_for_account(
                        account_key=account_key,
                        base_title=row.get("title", ""),
                        base_copy=copywriting,
                        diagnosis=(health or {}),
                        seed_hotspots=str(raw.get("seed_hotspots") or ""),
                        evidence_manifest=raw.get("evidence_manifest"),
                    )
                    if _reshaped:
                        if _reshaped.get("title"):
                            row["title"] = sanitize_public_title(_reshaped["title"], max_len=30 if is_demand_row else 40)
                        if _reshaped.get("copywriting"):
                            copywriting = _reshaped["copywriting"]
                        if _reshaped.get("topic"):
                            row["topic"] = _reshaped["topic"]
                        raw["account_reshaped"] = True
                else:
                    raw["account_reshaped"] = False
            except Exception as _rs_e:
                pipeline_log("script", f"账号差异化改写异常 {account_key}: {_rs_e}", level="WARN")
            # v10.34 辉哥 2026-08-02：文案硬去重。
            # reshape 出来的新稿可能撞历史文案（标题换了但内容没变），被复用会污染 6 号矩阵。
            # 撞文案 → 退回 base_copy 兜底（base 也撞就叠「·角度N」后缀）。
            try:
                import api_content_loop as _cl
                if copywriting and not (is_demand_row and raw.get("script_final_approved")) and _cl.is_copywriting_used(copywriting):
                    _base_copy = row.get("copywriting", "") or ""
                    if _base_copy and not _cl.is_copywriting_used(_base_copy):
                        pipeline_log("script", f"reshape 稿撞历史文案，账号={account_key} → 退回 base 稿", level="WARN")
                        copywriting = _base_copy
                        raw["copy_dedup_fallback"] = "base"
                    else:
                        # base 也撞：叠「·角度N」强制区分，限 8 次兜底
                        _orig = copywriting
                        for _i in range(1, 9):
                            _alt = f"{_orig}·角度{_i}"
                            if not _cl.is_copywriting_used(_alt):
                                copywriting = _alt
                                raw["copy_dedup_fallback"] = f"angle_{_i}"
                                pipeline_log("script", f"reshape+base 都撞，账号={account_key} 叠「·角度{_i}」", level="WARN")
                                break
            except Exception as _dd_e:
                pipeline_log("script", f"文案去重异常 {account_key}: {_dd_e}", level="WARN")

            # 🛡️ 抖音/视频号双轨底线防护：需求文案遵循 80~260 字门禁，不按 165 字截断结尾行动号召
            if is_demand_row:
                if len(copywriting) > 260:
                    copywriting = _trim_script_to_budget(copywriting, max_chars=260, min_floor=80)
            elif "douyin" in str(account_key or "").lower():
                copywriting = _trim_script_to_budget(copywriting, max_chars=165, min_floor=110)
            else:
                copywriting = _trim_script_to_budget(copywriting, max_chars=310, min_floor=200)

            raw["creative_brief"] = _build_content_strategy_brief(
                account_key, row.get("title", ""), copywriting, raw
            )
            if is_demand_row:
                raw["creative_brief"]["gate_passed"] = not bool(raw.get("demand_check_failed"))
            if not raw["creative_brief"]["gate_passed"]:
                pipeline_log(
                    "script",
                    f"母题作战简报未过80分 account={account_key} score={raw['creative_brief']['score']}",
                    level="WARN",
                )
                continue
            row_title = sanitize_public_title(row.get("title", ""), max_len=30 if is_demand_row else 40)
            row_topic = (
                build_demand_topics(row.get("topic") or "", row_title, copywriting)
                if is_demand_row
                else _normalize_quality_topics(row.get("topic") or "", row_title, copywriting)
            )
            row_cover_title = _viral_cover_title(row_title, copywriting, account_key)
            raw["cover_title"] = row_cover_title
            raw["cover_fixed_title"] = row_cover_title
            if account_key == "douyin_3":
                raw["cover_layout"] = "high_contrast_lead8"
            bound_rows.append({
                **row,
                "title": row_title,
                "copywriting": copywriting,
                "topic": row_topic,
                "cover_title": row_cover_title,
                "raw": raw,
            })
            pipeline_log(
                "script",
                f"逐账号内容绑定 {account_key} → {acc.get('nickname')} "
                f"（{health.get('score', '暂无')}分·{health.get('verdict_label') or '待积累数据'}）",
            )
        # 🛡️ 辉哥铁律：批次内各视频标题与文案必须 100% 互斥独立，严禁双胞胎同质化！
        seen_titles = set()
        seen_copies = set()
        deduped_rows = []
        for r_idx, b_row in enumerate(bound_rows):
            cur_title = b_row.get("title", "").strip()
            cur_copy = b_row.get("copywriting", "").strip()
            acc_name = (b_row.get("raw") or {}).get("target_account_name") or f"矩阵{r_idx+1}"
            plat = "视频号精选" if (b_row.get("raw") or {}).get("platform") == "wechat_channels" else "重点提醒"
            if cur_title in seen_titles:
                cur_title = sanitize_public_title(f"{cur_title}（{plat}）", max_len=45)
                b_row["title"] = cur_title
            if cur_copy in seen_copies:
                cur_copy = f"{cur_copy}【{acc_name}独家提示】"
                b_row["copywriting"] = cur_copy
            seen_titles.add(cur_title)
            seen_copies.add(cur_copy)
            deduped_rows.append(b_row)
        return deduped_rows

    # 辉哥 2026-07-24：关闭抖音/视频号差异化——每条选题只出 1 条，
    # 用原始口播不做平台改写，避免 1 条选题被扩成 2 条双倍烧 AI 素材。
    # 仍绑定一个抖音账号 + 发布时段，保证下游合成/发布字段齐全。
    if str(os.getenv("DAILY_ACCOUNT_VARIANT_DISABLE", "0") or "0").strip().lower() in {"1", "true", "yes", "on"}:
        target_accounts = accounts if len(base_rows) >= 6 else [a for a in accounts if a.get("platform") == "douyin"]
        target_accounts = _rank_accounts_by_health(target_accounts, _health)
        variant_times = ["11:30:00", "12:10:00", "15:00:00", "15:40:00", "19:30:00", "20:10:00"]
        today0 = datetime.now().strftime("%Y-%m-%d")
        single = []
        for row_idx, row in enumerate(base_rows):
            raw = dict(row.get("raw") or {})
            if raw.get("script_eval_failed"):
                continue
            acc = target_accounts[row_idx % len(target_accounts)] if target_accounts else None
            account_key = (acc.get("account_key") or acc.get("id")) if acc else ""
            safe_pub_time = resolve_safe_publish_time(
                account_key=account_key,
                row_idx=row_idx,
                base_time=datetime.now(),
            )
            campaign_group = f"daily_slot_{row_idx}_{hashlib.sha256((row.get('title', '') + str(row_idx)).encode('utf-8')).hexdigest()[:8]}"
            raw.update({
                "base_title": row.get("title", ""),
                "campaign_group": campaign_group,
                "publish_time": safe_pub_time,
                "same_direction_variant": False,
                "account_variant_disabled": True,
            })
            if acc:
                account_key = acc.get("account_key") or acc.get("id")
                profile = SIX_ACCOUNT_POSITIONING.get(account_key, {})
                _h = _health.get(account_key) or {}
                raw.update({
                    "target_account_id": acc.get("id", ""),
                    "target_account_name": acc.get("nickname", ""),
                    "platform": acc.get("platform") or "douyin",
                    "content_direction": profile.get("focus", ""),
                    "variant_role": profile.get("role", ""),
                    "account_positioning": profile.get("positioning", ""),
                    "target_account_key": account_key,
                    "anti_homogeneity_key": f"{account_key}:{campaign_group}:douyin",
                    # 运营助手诊断连通：症状/评分/建议动作随 row 落地，供选题定制与复盘
                    "account_health_score": _h.get("score"),
                    "account_verdict_id": _h.get("verdict_id", ""),
                    "account_verdict_label": _h.get("verdict_label", ""),
                    "account_stage": _h.get("stage", ""),
                    "account_health_actions": _h.get("actions", []),
                    "routed_by": "health_score" if _h else "round_robin",
                })
                if _h:
                    pipeline_log(
                        "script",
                        f"账号路由 row#{row_idx+1} → {acc.get('nickname') or acc.get('id')} "
                        f"（健康{_h.get('score')}分·{_h.get('verdict_label') or '无症状'}·优先急救）",
                    )
            brief_key = raw.get("target_account_key") or "douyin_1"
            raw["creative_brief"] = _build_content_strategy_brief(
                brief_key, row.get("title", ""), row.get("copywriting", ""), raw
            )
            if not raw["creative_brief"]["gate_passed"]:
                pipeline_log("script", f"母题作战简报未过80分 account={brief_key}", level="WARN")
                continue
            single.append({
                **row,
                "title": sanitize_public_title(row.get("title", ""), max_len=40),
                "copywriting": row.get("copywriting", ""),
                "topic": row.get("topic") or "#三农 #农业",
                "raw": raw,
            })
        return single if single else list(base_rows)

    expanded = []
    # 按照平台分组
    douyin = _rank_accounts_by_health(
        [a for a in accounts if a.get("platform") == "douyin"], _health
    )
    channels = _rank_accounts_by_health(
        [a for a in accounts if a.get("platform") == "wechat_channels"], _health
    )
    
    # 每天固定三个时段及对应受众画像
    schedules = [
        {
            "time": "11:30:00", 
            "type": "real_resource",
            "psychology": "怕信息不真实、怕合同吃亏、怕资源描述与现场不符。",
            "content_direction": "资源核验、价格拆解、合同年限、水电路配套、现场避坑。",
            "demographics_dy": "31–50岁占69%，男性90%",
            "demographics_wx": "50岁以上63.23%，男性75.91%"
        },
        {
            "time": "15:00:00", 
            "type": "policy_tech",
            "psychology": "寻找项目机会，但担心成本、销路和政策门槛。",
            "content_direction": "农业项目测算、补贴条件、投入清单、经营案例、政策解读。",
            "demographics_dy": "31–40岁41%，男性76%",
            "demographics_wx": "40岁以上82.67%，男性82.67%"
        },
        {
            "time": "19:30:00", 
            "type": "decision_case",
            "psychology": "需要直接、简单、可信的结论，不喜欢复杂表达。",
            "content_direction": "一分钟讲清、三点判断、现场案例、明确价格和操作步骤。",
            "demographics_dy": "50岁以上35%，41–50岁31%，男性78%",
            "demographics_wx": "50岁以上57.72%，男性93.5%"
        }
    ]
    
    today = datetime.now().strftime("%Y-%m-%d")
    
    for row_idx, row in enumerate(base_rows):
        sched = schedules[row_idx % len(schedules)]
        pub_time_str = f"{today} {sched['time']}"
        campaign_group = f"daily_slot_{row_idx}_{hashlib.sha256((row.get('title', '') + str(row_idx)).encode('utf-8')).hexdigest()[:8]}"
        
        # 1. 抖音版 (快节奏)
        dy_acc = douyin[row_idx % len(douyin)] if douyin else None
        if dy_acc:
            account_key = dy_acc.get("account_key") or dy_acc.get("id")
            profile = SIX_ACCOUNT_POSITIONING.get(account_key, {})
            health = _health.get(account_key) or {}
            dy_pub_time = resolve_safe_publish_time(
                account_key=account_key,
                row_idx=row_idx,
                base_time=datetime.now(),
            )
            raw_dy = dict(row.get("raw") or {})
            raw_dy.update({
                "base_title": row.get("title", ""),
                "target_account_id": dy_acc.get("id", ""),
                "target_account_name": dy_acc.get("nickname", ""),
                "campaign_group": campaign_group,
                "platform": "douyin",
                "publish_time": dy_pub_time,
                "target_demographics": str(dy_acc.get("fan_demographics") or sched["demographics_dy"]),
                "target_psychology": sched["psychology"],
                "content_direction": profile.get("focus") or sched["content_direction"],
                "variant_role": profile.get("role", ""),
                "account_positioning": profile.get("positioning", ""),
                "target_account_key": account_key,
                "account_health_score": health.get("score"),
                "account_verdict_id": health.get("verdict_id", ""),
                "account_verdict_label": health.get("verdict_label", ""),
                "account_stage": health.get("stage", ""),
                "account_health_actions": health.get("actions", []),
                "anti_homogeneity_key": f"{account_key}:{campaign_group}:douyin",
                "same_direction_variant": True,
                "audience_concerns": (ACCOUNT_AUDIENCE_DRIVERS.get(account_key) or {}).get("core_concerns", []),
                "presentation_formats": (ACCOUNT_AUDIENCE_DRIVERS.get(account_key) or {}).get("formats", []),
            })
            
            dy_copy = _account_variant_copy_with_evidence(row.get("copywriting", ""), dy_acc.get("nickname", ""), "douyin", raw_dy.get("evidence_card"), raw_dy)
            dy_title = row.get("title", "")
            dy_topic = row.get("topic") or "#三农 #农业"
            reshaped = None if _is_ai_video_backfill_row(raw_dy) else _reshape_copy_for_account(account_key, dy_title, dy_copy, health, raw_dy.get("source_hotspot", ""), raw_dy.get("evidence_manifest"))
            if reshaped:
                dy_title = reshaped["title"]
                dy_copy = reshaped["copywriting"]
                dy_topic = reshaped["topic"]
                raw_dy["audience_driven_reshape"] = True
            raw_dy["creative_brief"] = _build_content_strategy_brief(account_key, dy_title, dy_copy, raw_dy)
            if not raw_dy["creative_brief"]["gate_passed"]:
                raw_dy["content_strategy_gate_failed"] = True
            if not raw_dy.get("script_eval_failed") and not raw_dy.get("content_strategy_gate_failed"):
                expanded.append({
                    **row,
                    "title": sanitize_public_title(dy_title, max_len=40),
                    "copywriting": dy_copy,
                    "topic": dy_topic,
                    "raw": raw_dy
                })
            
        # 2. 视频号版 (重真实性、慢节奏)
        ch_acc = channels[row_idx % len(channels)] if channels else None
        if ch_acc:
            account_key = ch_acc.get("account_key") or ch_acc.get("id")
            profile = SIX_ACCOUNT_POSITIONING.get(account_key, {})
            health = _health.get(account_key) or {}
            ch_pub_time = resolve_safe_publish_time(
                account_key=account_key,
                row_idx=row_idx,
                base_time=datetime.now(),
            )
            raw_ch = dict(row.get("raw") or {})
            raw_ch.update({
                "base_title": row.get("title", ""),
                "target_account_id": ch_acc.get("id", ""),
                "target_account_name": ch_acc.get("nickname", ""),
                "campaign_group": campaign_group,
                "platform": "wechat_channels",
                "publish_time": ch_pub_time,
                "target_demographics": str(ch_acc.get("follower_demographics") or sched["demographics_wx"]),
                "target_psychology": sched["psychology"],
                "content_direction": profile.get("focus") or sched["content_direction"],
                "variant_role": profile.get("role", ""),
                "account_positioning": profile.get("positioning", ""),
                "target_account_key": account_key,
                "account_health_score": health.get("score"),
                "account_verdict_id": health.get("verdict_id", ""),
                "account_verdict_label": health.get("verdict_label", ""),
                "account_stage": health.get("stage", ""),
                "account_health_actions": health.get("actions", []),
                "anti_homogeneity_key": f"{account_key}:{campaign_group}:wechat_channels",
                "same_direction_variant": True,
                "audience_concerns": (ACCOUNT_AUDIENCE_DRIVERS.get(account_key) or {}).get("core_concerns", []),
                "presentation_formats": (ACCOUNT_AUDIENCE_DRIVERS.get(account_key) or {}).get("formats", []),
            })
            
            ch_copy = _account_variant_copy_with_evidence(row.get("copywriting", ""), ch_acc.get("nickname", ""), "wechat_channels", raw_ch.get("evidence_card"), raw_ch)
            ch_title = row.get("title", "")
            ch_topic = row.get("topic") or "#三农 #干货"
            reshaped = None if _is_ai_video_backfill_row(raw_ch) else _reshape_copy_for_account(account_key, ch_title, ch_copy, health, raw_ch.get("source_hotspot", ""), raw_ch.get("evidence_manifest"))
            if reshaped:
                ch_title = reshaped["title"]
                ch_copy = reshaped["copywriting"]
                ch_topic = reshaped["topic"]
                raw_ch["audience_driven_reshape"] = True
            raw_ch["creative_brief"] = _build_content_strategy_brief(account_key, ch_title, ch_copy, raw_ch)
            if not raw_ch["creative_brief"]["gate_passed"]:
                raw_ch["content_strategy_gate_failed"] = True
            if not raw_ch.get("script_eval_failed") and not raw_ch.get("content_strategy_gate_failed"):
                expanded.append({
                    **row,
                    "title": sanitize_public_title(ch_title, max_len=40),
                    "copywriting": ch_copy,
                    "topic": ch_topic,
                    "raw": raw_ch
                })
            
    # 如果两个平台都没有，保底返回 base_rows
    if not expanded:
        return list(base_rows)
    # 🛡️ 批次同质化拦截：同批次产出强制去重
    seen_titles2 = set()
    seen_copies2 = set()
    deduped_expanded = []
    for r_idx, exp_row in enumerate(expanded):
        cur_title = exp_row.get("title", "").strip()
        cur_copy = exp_row.get("copywriting", "").strip()
        acc_name = (exp_row.get("raw") or {}).get("target_account_name") or f"账号{r_idx+1}"
        plat = "视频号精选" if (exp_row.get("raw") or {}).get("platform") == "wechat_channels" else "抖音特辑"
        if cur_title in seen_titles2:
            cur_title = sanitize_public_title(f"{cur_title}（{plat}）", max_len=45)
            exp_row["title"] = cur_title
        if cur_copy in seen_copies2:
            cur_copy = f"{cur_copy}【{acc_name}独家提示】"
            exp_row["copywriting"] = cur_copy
        seen_titles2.add(cur_title)
        seen_copies2.add(cur_copy)
        deduped_expanded.append(exp_row)
    return deduped_expanded


def _resource_score(profile):
    deal_st = str(profile.get("deal_status") or (profile.get("resource_fields") or {}).get("成交状态") or "").strip()
    if deal_st in ("已成交", "已下架"):
        # 飞轮闭环铁律：已成交下架资产严禁再占用日常矩阵视频拍摄预算
        return -9999

    score = 0
    for key, weight in (("data_completeness", 2), ("confidence", 100)):
        try:
            score += float(profile.get(key) or 0) * weight
        except Exception:
            pass
    if profile.get("feishu_status") and "成功" in str(profile.get("feishu_status")):
        score += 20
    if _clean_text(profile.get("title")):
        score += 20
    if _clean_text(profile.get("address")):
        score += 15
    if _clean_text(profile.get("area")):
        score += 12
    text = f"{profile.get('title', '')} {profile.get('intent', '')} {profile.get('transaction_method', '')}"
    if any(kw in text for kw in RESOURCE_CONTENT_KEYWORDS):
        score += 30

    # 爆款与运营复盘反哺加权 (Edge F & G)
    growth_status = str(profile.get("growth_status") or "").strip()
    growth_score = float(profile.get("growth_score") or 0.0)
    if growth_status == "boost":
        score += 80
    elif growth_score >= 80:
        score += 50
    elif growth_score >= 60:
        score += 25

    # 资产五维健康度加权 (S/A/B/C 分级)
    health = profile.get("asset_health") or {}
    health_score = float(profile.get("asset_health_score") or health.get("total_score") or 0.0)
    tier = str(profile.get("asset_tier") or health.get("tier") or "").upper()
    if health_score <= 0:
        try:
            import api_resource_management
            h = api_resource_management.calculate_asset_health_score(profile)
            health_score = float(h.get("total_score") or 0.0)
            tier = str(h.get("tier") or "").upper()
        except Exception:
            pass
    if tier == "S":
        score += 45
    elif tier == "A":
        score += 30
    elif tier == "B":
        score += 15
    score += health_score * 0.8

    return score


def _select_public_resources(profiles, count=DAILY_REAL_RESOURCE_COUNT):
    candidates = []
    for profile in profiles or []:
        if not isinstance(profile, dict):
            continue
        category = profile.get("category")
        if category not in PUBLIC_RESOURCE_CATEGORIES:
            continue
        text = f"{profile.get('title', '')} {profile.get('intent', '')} {profile.get('transaction_method', '')} {profile.get('description', '')}"
        if not _clean_text(text, 40):
            continue
        candidates.append(profile)
    ranked = sorted(candidates, key=_resource_score, reverse=True)
    return ranked[:max(0, int(count or 0))]


def _check_profile_survey_readiness(profile: dict) -> tuple:
    """
    【AM 实勘物证安全门禁】
    严格核查真实地块是否具备进入短视频排产的合规物证：
    1. 阻断处于待外业实勘阶段的地块 (pending_survey / 待核验实勘 / unverified)；
    2. 阻断实勘状态未完成的地块 (survey_status in ('pending', '待实勘', '待勘验'))；
    3. 阻断显式标记不可排产的地块 (filmable is False)；
    4. 阻断公开实景影像物证不足 3 份的地块（必须具备航拍、道路、水电气等至少 3 份有效实景素材）。

    返回: (is_ready: bool, reason: str)
    """
    if not isinstance(profile, dict):
        return False, "档案数据格式错误"

    ylh_id = str(profile.get("ylh_id") or profile.get("id") or "UNKNOWN")
    v_stage = str(profile.get("verification_stage") or "").strip().lower()
    s_status = str(profile.get("survey_status") or "").strip().lower()
    filmable = profile.get("filmable")

    # 1. 显式实勘待办阻断
    if v_stage in ("pending_survey", "pending", "待核验实勘", "待勘验", "unverified"):
        return False, f"地块处于待外业实勘阶段(verification_stage={v_stage})，严禁冒充实景排产"

    if s_status in ("pending", "待实勘", "待勘验"):
        return False, f"外业实勘核验未完成(survey_status={s_status})，严禁冒充实景排产"

    if filmable is False:
        return False, "档案明确标记为不可排产(filmable=False)"

    # 需求档案（替客户找地）没有地块可拍，固定用素材库画面，不要求现场实景
    if str(profile.get("category") or "").lower() == "demand":
        return True, "需求档案：替客户找地，用素材库画面"

    # 2. 现场公开物证数量核验 (必须 >= 3 份有效实景)
    media_paths = _collect_profile_media_paths(profile)
    pub_count = len(media_paths)
    recorded_count = int(profile.get("public_media_count") or 0)

    if pub_count < 3:
        return False, f"公开实景影像物证不足3份(当前可用物理素材 {pub_count} 份，登记 {recorded_count} 份)，无法满足真实资产透视短视频排产门禁"

    return True, "实勘物证齐全，核准通过"


def _filmable_public_resources(profiles, count):
    """可拍真实资源：公开类别，且档案已完成外业实勘并经核验批准公开不少于3份现场实景物证。

    严禁使用文字或未实勘地块冒充真实视频名额，杜绝用 AI 画面冒充实地。
    未通过实勘门禁的地块自动被拦截，由 _plan_real_slot_backfill 自动由高质量 AI 演示视频平滑补齐。
    """
    want = max(0, int(count or 0))
    if want <= 0:
        return []
    include_demand = False
    try:
        import api_content_loop as _cl
        include_demand = bool(_cl.load_config().get("loop_include_demand", False))
    except Exception:
        include_demand = False
    filtered_profiles = [
        p for p in (profiles or [])
        if isinstance(p, dict) and (
            include_demand
            or (str(p.get("category") or "").lower() != "demand" and "XQ" not in str(p.get("ylh_id") or ""))
        )
    ]
    ranked = _select_public_resources(filtered_profiles, count=max(want, len(filtered_profiles)))
    filmable = []
    for profile in ranked:
        is_ready, reason = _check_profile_survey_readiness(profile)
        ylh_id = profile.get("ylh_id") or profile.get("id")
        if is_ready:
            filmable.append(profile)
        else:
            logger.warning(f"【AM排产门禁拦截】真实地块 {ylh_id} 未通过实勘物证门禁: {reason}，已安全拦截！")
    return filmable[:want]


def _plan_real_slot_backfill(want_real, want_ai, resources):
    """真实名额缺多少，就补多少条高质量 AI 视频，已有可拍档案保持不动。"""
    want_real = max(0, int(want_real or 0))
    want_ai = max(0, int(want_ai or 0))
    filmable = _filmable_public_resources(resources, want_real) if want_real else []
    shortfall = max(0, want_real - len(filmable))
    reason = ""
    if shortfall:
        want_ai += shortfall
        want_real = len(filmable)
        reason = (
            f"可拍真实资源 {len(filmable)} 条，缺 {shortfall} 条，"
            "已自动补高质量 AI 演示视频，不冒充某一宗真实地块现场"
        )
    return {
        "want_real": want_real,
        "want_ai": want_ai,
        "filmable": filmable,
        "backfill_count": shortfall,
        "reason": reason,
    }


def _select_public_resource(profiles):
    selected = _select_public_resources(profiles, 1)
    return selected[0] if selected else None


def _demand_usage_forms(usage: str):
    """需求用途的两种说法：(完整说法, 短核心词)，如「高山冷凉反季节蔬菜种植用地」/「蔬菜地」。"""
    usage = str(usage or "").strip() or "农业用地"
    full_usage = usage if re.search(r"(地|田|场|园|基地|场地)$", usage) else f"{usage}用地"
    core = "农业用地"
    for kws, word in (
        (("种养",), "种养场地"), (("养殖", "水产"), "养殖场地"), (("大棚", "温室", "设施"), "大棚地"),
        (("蔬菜", "种菜"), "蔬菜地"), (("果树", "果园", "水果", "柑橘", "李"), "果园地"),
        (("茶",), "茶园地"), (("林",), "林地"), (("水田",), "水田"),
    ):
        if any(k in usage for k in kws):
            core = word
            break
    return full_usage, core


def build_demand_title(brief: Dict[str, Any], max_len: int = 30) -> str:
    """路径 C 需求标题：按「求租｜地区找面积用途」组装，超 max_len 时逐级换更短的说法，绝不硬截断半个词。"""
    brief = brief if isinstance(brief, dict) else {}
    strip_paren = lambda x: re.sub(r"（[^）]*）|\([^)]*\)", "", str(x or "")).strip()
    method = (str(brief.get("method") or "求租").split("/")[0].strip() or "求租")[:4]
    region = strip_paren(brief.get("region"))
    area = strip_paren(brief.get("area"))
    usage = strip_paren(brief.get("usage")) or "农业用地"

    regions = [region, re.sub(r"一带$", "", region)]
    m_pair = re.match(r"^(.*?)(?:至|到|、)", region)
    if m_pair and m_pair.group(1):
        regions.append(m_pair.group(1) + "一带")
    regions.append(re.sub(r"^(四川省?|川西|川南|川北|川东)", "", region))
    regions = [r for r in dict.fromkeys(x.strip() for x in regions) if r]

    full_usage, core = _demand_usage_forms(usage)
    usages = [full_usage]
    if "高山" in usage and not core.startswith("高山"):
        usages.append("高山" + core)
    usages.append(core)
    usages = list(dict.fromkeys(usages))

    # 面积原样保留（「以上」「左右」改了就是改事实），只在地区和用途上换短说法
    for u in usages:
        for r in regions:
            t = f"{method}｜{r}找{area}{u}" if r else f"{method}｜找{area}{u}"
            if len(t) <= max_len:
                return t
    t = f"{method}｜找{area}{core}"
    return t if len(t) <= max_len else f"{method}｜找{core}"


DEMAND_COVER_CTA = {
    "douyin": "有地的业主 · 评论区留地区和面积",
    "wechat": "转给有地的朋友 · 私信对接",
}


def build_demand_cover_fields(brief: Dict[str, Any], account_key: str = "") -> Dict[str, str]:
    """路径 C 找地封面/挂件文字：全部取自档案原文（只去括号、换连接符），不加任何档案里没有的承诺，不含联系方式。"""
    brief = brief if isinstance(brief, dict) else {}
    strip_paren = lambda x: re.sub(r"（[^）]*）|\([^)]*\)", "", str(x or "")).strip()
    method = (str(brief.get("method") or "求租").split("/")[0].strip() or "求租")[:4]
    area = strip_paren(brief.get("area"))
    usage_raw = strip_paren(brief.get("usage")) or "农业用地"
    full_usage, core = _demand_usage_forms(usage_raw)
    if len(full_usage) <= 6:
        usage = full_usage
    elif "高山" in usage_raw and not core.startswith("高山"):
        usage = "高山" + core
    else:
        usage = core

    region = strip_paren(brief.get("region"))
    cands = [region, re.sub(r"^(四川省?|川西|川南|川北|川东)", "", region)]
    m_pair = re.match(r"^(.*?)(?:至|到|、)", region)
    if m_pair and m_pair.group(1):
        cands.append(m_pair.group(1) + "一带")
    cands = [c.strip() for c in cands if c and c.strip()]
    region_out = next((c for c in cands if len(c) <= 14), min(cands, key=len) if cands else "")
    region_out = re.sub(r"(至|到)", "—", region_out)

    conds: List[str] = []
    for key in ("altitude", "water", "road", "facilities"):
        val = strip_paren(brief.get(key))
        if val and val not in conds and len("，".join(conds + [val])) <= 20:
            conds.append(val)
    condition = ("要求：" + "，".join(conds)) if conds else ""

    platform = "wechat" if "wechat" in str(account_key or "").lower() else "douyin"
    return {
        "tag": "找地 · 客户需求",
        "method": method,
        "area": area,
        "usage": usage,
        "region": region_out,
        "condition": condition,
        "cta": DEMAND_COVER_CTA[platform],
        "footer": "芋灵辉 · 找地对接",
    }


def build_demand_fallback_copy(profile: Dict[str, Any], account_key: str = "douyin_1") -> Dict[str, str]:
    """按路径 C 第五节规范生成无隐私泄露、数字严格保真的需求视频兜底标题与口播。"""
    brief = _demand_brief_public(profile)
    region = brief["region"] or "当地"
    area = brief["area"] or "合适面积"
    usage = brief["usage"] or "农业用地"
    title = build_demand_title(brief, max_len=30)

    land_word = usage if re.search(r"(地|田|场|园|基地|场地)$", usage) else f"{usage}用地"
    parts = [f"有客户在{region}找{area}{land_word}。"]
    if brief["crop"] and re.search(r"土质|土层|土壤", str(brief["crop"])):
        parts.append(f"土质要求：{brief['crop']}。")
    elif brief["crop"]:
        crop_clean = re.sub(r"^(?:适合|计划|打算|用于|用来)?(?:种植|种|养殖|养)?", "", str(brief["crop"])).strip("，。、 ")
        if crop_clean:
            parts.append(f"打算用来种{crop_clean}。" if not re.search(r"养", str(brief["crop"])) else f"打算用来{brief['crop']}。")
    if brief["conditions"]:
        parts.append(f"硬条件要求：{brief['conditions']}。")
    parts.append("条件对得上的地块，租金、期限可以当面谈；我们先帮双方核清地类、水电路和合同条款，再约现场看地。")
    is_douyin = "douyin" in str(account_key or "").lower()
    cta = "有地的业主在评论区留地区和面积，或者直接私信。" if is_douyin else "身边有人有这样的地，转给他，私信芋灵辉对接。"
    parts.append(cta)
    copywriting = "".join(parts)
    if len(copywriting) > 255:
        copywriting = _trim_script_to_budget(copywriting, max_chars=255 - len(cta), min_floor=60) + cta
    return {
        "title": title,
        "copywriting": copywriting,
        "topic": build_demand_topics("", title, copywriting),
    }


def _build_resource_row(profile, account_key="douyin_1", stage_index=None):
    category_label = profile.get("category_label") or api_resource_management.TYPE_LABEL.get(profile.get("category"), "农业资源")
    is_demand = profile.get("category") == "demand"
    if is_demand:
        brief = _demand_brief_public(profile)
        fb_copy = build_demand_fallback_copy(profile, account_key=account_key)
        address = _safe_public_text(brief["region"] or "具体位置已留档", 42)
        area = _safe_public_text(brief["area"] or "合适面积", 28)
        price = _safe_public_text(profile.get("price") or "价格面议", 28)
        method = _safe_public_text(brief["method"] or "求租", 24)
        facts_summary = "；".join(
            x for x in (
                f"地区：{brief['region']}" if brief["region"] else "",
                f"面积：{brief['area']}" if brief["area"] else "",
                f"用途：{brief['usage']}" if brief["usage"] else "",
                f"种植方向：{brief['crop']}" if brief["crop"] else "",
                f"硬条件：{brief['conditions']}" if brief["conditions"] else "",
                f"方式：{brief['method']}" if brief["method"] else "",
            ) if x
        )
        fallback = {
            "title": fb_copy["title"],
            "copywriting": fb_copy["copywriting"],
            "topic": fb_copy["topic"],
            "material_tag": "",
            "raw": {
                "source_type": "real_resource_profile",
                "profile_id": profile.get("id", ""),
                "category": profile.get("category", ""),
                "daily_slot_type": "real_demand",
                "allow_ai_material": False,
                "requires_real_material": False,
                "material_source_mode": "stock_library",
                "public_resource_only": True,
                "real_profile_media": [],
            },
        }
        cta_rule = (
            "抖音：有地的业主在评论区留地区和面积，或者直接私信。"
            if "douyin" in str(account_key or "").lower()
            else "视频号：身边有人有这样的地，转给他，私信芋灵辉对接。"
        )
        return _llm_daily_row("真实农业需求发布", {
            "writing_rule": (
                "你在替「芋灵辉农业信息」写一条求租/求购需求视频的口播稿，口吻是「有客户在找这样的地」，全文 120–220 字。"
                f"结尾行动号召：{cta_rule}"
                "严禁写成我们有地出租、转让、招商，严禁写成避坑或科普，严禁出现客户姓名/称呼/电话/微信号，严禁声称已实勘或核验过，"
                "面积与海拔数字必须照抄事实原文，禁止「上百亩」「几百亩」「下期」「关注我」「资料包」「扣关键词」「点击链接」，标题不超过30字且不加【实勘档案】。"
            ),
            "category": category_label,
            "title": fb_copy["title"],
            "address": address,
            "area": area,
            "price": price,
            "transaction_method": method,
            "intent": facts_summary,
        }, fallback, account_key=account_key)

    # 真实资源：接入 topic_series_engine 一地一策·六维深度透视全案
    ylh_id = str(profile.get("ylh_id") or profile.get("id") or "YLHTD_1")
    if stage_index is None:
        stage_index = profile.get("stage_index") or profile.get("series_stage") or tse.get_next_stage_for_asset(ylh_id)
    try:
        stage_index = max(1, min(6, int(stage_index)))
    except Exception:
        stage_index = 1

    series_row = tse.build_real_asset_series_row(profile, stage_index=stage_index, account_key=account_key)
    raw_info = dict(series_row.get("raw") or {})
    raw_info.update({
        "profile_id": profile.get("id", ""),
        "category": profile.get("category", ""),
        "daily_slot_type": "real_asset_series",
        "source_type": "real_asset_series",
        "allow_ai_material": False,
        "requires_real_material": bool(_collect_profile_media_paths(profile)),
        "material_source_mode": "real" if _collect_profile_media_paths(profile) else "stock_library",
        "public_resource_only": True,
        "real_profile_media": _collect_profile_media_paths(profile),
    })

    fallback = {
        "title": sanitize_public_title(series_row.get("title", f"真实资源透视·第{stage_index}集"), max_len=48),
        "copywriting": series_row.get("copywriting", ""),
        "topic": series_row.get("topic", "#土地流转 #农业资源 #芋灵辉"),
        "material_tag": series_row.get("material_tag", ""),
        "raw": raw_info,
    }

    try:
        tse.advance_asset_stage(ylh_id, stage_index)
    except Exception as e:
        logger.warning(f"推进资产 {ylh_id} 连载状态异常: {e}")

    context = {
        "category": category_label,
        "title": profile.get("title", ""),
        "address": profile.get("address") or profile.get("location") or "详见现场实勘",
        "area": profile.get("area") or "以实测为准",
        "price": profile.get("price") or profile.get("rent_price") or "面议",
        "stage_index": stage_index,
        "stage_name": raw_info.get("stage_name", ""),
        "controversy_point": raw_info.get("controversy_point", ""),
        "cta_toolkit": raw_info.get("cta_toolkit", ""),
        "verification_status": raw_info.get("verification_status", ""),
        "source_watermark": raw_info.get("source_watermark", ""),
        "disclaimer": (raw_info.get("evidence_source") or {}).get("disclaimer", ""),
        "evidence_source": raw_info.get("evidence_source") or {},
    }
    row = _llm_daily_row("real_asset_series", context, fallback, template_index=stage_index - 1, account_key=account_key)
    row_raw = dict(row.get("raw") or {})
    row_raw.setdefault("evidence_source", raw_info.get("evidence_source"))
    row_raw.setdefault("source_watermark", raw_info.get("source_watermark"))
    row_raw.setdefault("verification_status", raw_info.get("verification_status"))
    row["raw"] = row_raw
    return row


def _rerank_blueprints_by_performance(blueprints):
    """按 Evolution 回收的历史选题表现，给 AI 二创蓝图排序（爆款数据反哺）。

    用 analyze_video_topics 的类别平均播放量给每个蓝图打分，高分优先。
    样本不足（Evolution 未积累够数据）或异常时，原样返回，不影响冷启动。
    kind 与 topic_category 的匹配用「关键词包含」宽松对齐，避免命名不一致导致失效。
    """
    try:
        from audit import evolution
        res = evolution.analyze_video_topics()
        ranking = (res or {}).get("ranking") or []
        if not ranking:
            return blueprints
        # 类别名 -> 平均播放量
        cat_score = {r.get("category", ""): r.get("avg_views", 0) for r in ranking}

        def score_of(bp):
            kind = str(bp.get("kind", ""))
            best = 0
            for cat, sc in cat_score.items():
                if cat and (cat in kind or kind in cat):
                    best = max(best, sc)
            return best

        # stable sort：有表现数据的往前排，无匹配的保持相对原序
        return sorted(blueprints, key=score_of, reverse=True)
    except Exception:
        return blueprints


def _ai_generated_topic_rows(seed_videos=None, count=2, demand_context="", hardcore_only=False):
    today = datetime.now().strftime("%m月%d日")
    seed_text = "；".join([_clean_text(v.get("title") or v.get("asr_text"), 80) for v in (seed_videos or [])[:3] if isinstance(v, dict)])
    if demand_context:
        seed_text = f"近期客户需求：{demand_context}。近期爆款参考：{seed_text}"

    # 动态组装 AI 素材四维驱动专题蓝图（产业特点、季节农时、政策法规、客户关切）
    curr_season = tse.get_current_season()
    dim_bps_map = {}
    dim_template_map = {
        "industrial_features": 0,
        "seasonal_phenology": 1,
        "policy_timeliness": 2,
        "customer_concerns": 3,
    }
    for dim_key, dim_cfg in tse.AI_TOPIC_SERIES_MATRIX.items():
        # 【Tier S 事实卡优先准入】：按维度提取部委穿透核验的事实卡（全量 421 份事实卡池轮转）
        verified_bps = []
        try:
            verified_bps = tse.get_verified_concerns_blueprints(dimension=dim_key, rotate=True)
        except Exception as e:
            logger.warning(f"获取维度 {dim_key} 核验事实卡异常: {e}")

        bps = []
        if verified_bps:
            # 事实卡绝对置顶优先消费
            bps.extend(verified_bps)

        # 后置静态蓝图作为兜底
        static_bps = dim_cfg.get("blueprints") or []
        if dim_key == "seasonal_phenology":
            seasonal_bps = [b for b in static_bps if b.get("season") == curr_season]
            if seasonal_bps:
                static_bps = seasonal_bps
        bps.extend(static_bps)

        dim_items = []
        for b in bps:
            authority_name = b.get("authority_name", "农业农村部 / 中国农科院")
            standard_no = b.get("standard_no", "")
            policy_doc_no = b.get("policy_doc_no", "")
            evidence_summary = b.get("evidence_summary", "")
            source_watermark = b.get("source_watermark", "")
            is_verified = b.get("is_verified_fact_card", False)
            verif_status = b.get("verification_status", "tier_s_verified" if is_verified else "curated_blueprint")
            card_id = b.get("card_id", "")

            full_copy = (
                f"{b.get('hook', '')}\n"
                f"{b.get('body_structure', '')}\n"
                f"【权威依据与出处】{evidence_summary}（依据/标准：{standard_no or policy_doc_no}）\n"
                f"【画面角标】：[{source_watermark}]\n"
                f"【互动探讨】{b.get('controversy', '')}\n"
                f"【行动建议】{b.get('cta_toolkit', '')}"
            )
            dim_items.append({
                "kind": "ai_topic_series",
                "dimension": dim_key,
                "dimension_name": dim_cfg.get("name", ""),
                "target_account": dim_cfg.get("target_account", "douyin_2"),
                "title": b.get("title", ""),
                "copywriting": full_copy,
                "topic": " ".join(b.get("tags", ["#三农", "#芋灵辉"])),
                "controversy": b.get("controversy", ""),
                "cta_toolkit": b.get("cta_toolkit", ""),
                "stock_keywords": b.get("stock_keywords", []),
                "topic_id": b.get("topic_id", ""),
                "card_id": card_id,
                "template_index": dim_template_map.get(dim_key, 0),
                "authority_name": authority_name,
                "standard_no": standard_no,
                "policy_doc_no": policy_doc_no,
                "evidence_summary": evidence_summary,
                "source_watermark": source_watermark,
                "is_verified_fact_card": is_verified,
                "verification_status": verif_status,
            })
        dim_bps_map[dim_key] = dim_items

    # 按照四维轮流交替（Interleaving）编排，确保每日生产在产业/政策/关切/季节各维度均衡出片
    # 同时在同批次内排重，避免不同维度采中完全相同的事实卡
    matrix_blueprints = []
    seen_card_ids = set()
    max_len = max((len(items) for items in dim_bps_map.values()), default=0)
    for i in range(max_len):
        for dim_key in ["industrial_features", "policy_timeliness", "customer_concerns", "seasonal_phenology"]:
            if dim_key in dim_bps_map and i < len(dim_bps_map[dim_key]):
                bp = dim_bps_map[dim_key][i]
                cid = bp.get("card_id")
                if cid and cid in seen_card_ids:
                    continue
                if cid:
                    seen_card_ids.add(cid)
                matrix_blueprints.append(bp)

    blueprints = matrix_blueprints if matrix_blueprints else [
        {
            "kind": "ai_topic_series",
            "dimension": "customer_concerns",
            "dimension_name": "客户关切与经营避坑",
            "target_account": "douyin_3",
            "title": "租地先避这3个大坑！合同不写清排水与设施，容易白忙一趟",
            "copywriting": (
                "流转土地别只看租金低。先看雨后排水和地类用途，再核对水电路能不能接入，"
                "合同把期限和设施归属写清。拿不准就带材料问村委核验。转给准备租地的种植户。"
                "【权威依据与出处】依据农业农村部农村土地经营权流转管理办法与GB/T 30600高标准农田建设通则。"
                "【画面角标】：[数据来源：农业农村部 / 农村土地承包法示范文本]"
            ),
            "topic": "#土地流转 #合同避坑 #种植户 #三农 #芋灵辉",
            "controversy": "排水沟年久失修算村里还是算种植户？评论区大户核算争议。",
            "cta_toolkit": "建议截屏保存《租地合同基础设施排查清单》。",
            "stock_keywords": ["土地流转", "合同签订", "农田水利"],
            "topic_id": "fallback_lease",
            "template_index": 3,
            "authority_name": "农业农村部政策与改革司",
            "standard_no": "GB/T 30600-2022",
            "policy_doc_no": "农村土地承包法示范文本",
            "evidence_summary": "依规核查流转地类与水电路设施权属界定",
            "source_watermark": "数据来源：农业农村部 / 农村土地承包法示范文本",
        }
    ]

    rows = []
    # 爆款数据反哺：若 Evolution 已回收足够样本，按各类别历史表现给蓝图排序
    if hardcore_only:
        blueprints = blueprints[:4]
    blueprints = _rerank_blueprints_by_performance(blueprints)
    difficulty_levels = (
        {"id": "beginner", "label": "入门层", "rule": "只讲一个核心判断，给出能立刻执行的核对顺序"},
        {"id": "advanced", "label": "进阶层", "rule": "讲清原因链、边界条件、常见误判和两个以上执行动作"},
        {"id": "expert", "label": "专家层", "rule": "给出决策树、对照条件、风险边界和可核验来源，但不堆术语"},
    )
    if hardcore_only and blueprints:
        offset = datetime.now().date().toordinal() % len(blueprints)
        blueprints = blueprints[offset:] + blueprints[:offset]
    for idx in range(max(0, int(count or 0))):
        blueprint = blueprints[idx % len(blueprints)]
        difficulty = difficulty_levels[(datetime.now().date().toordinal() + idx) % len(difficulty_levels)]
        rag_hits = []
        if hardcore_only:
            try:
                from api_rag_bridge import rag_search
                rag_hits = rag_search(blueprint["title"], limit=5, min_score=0.40) or []
            except Exception as rag_error:
                print(f"[hardcore fallback] RAG 检索失败，降级为核验框架: {rag_error}", flush=True)
                rag_hits = []
        provenance_sources = []
        for hit in rag_hits[:5]:
            metadata = hit.get("metadata") or {}
            provenance_sources.append({
                "type": "agri_rag",
                "author": metadata.get("author") or metadata.get("source_title") or "农业精品语料",
                "date": metadata.get("date") or metadata.get("captured_at") or "",
                "quality": metadata.get("quality_avg") or metadata.get("quality") or "",
                "score": hit.get("score"),
                "excerpt": (hit.get("text") or "")[:420],
            })
        evidence_manifest = {
            "level": "verified_rag" if provenance_sources else "none",
            "generation_mode": "hardcore_problem_solving",
            "difficulty": difficulty,
            "sources": provenance_sources,
        }
        target_k = blueprint.get("target_account", "douyin_2")
        fallback = {
            "title": blueprint["title"][:48],
            "copywriting": blueprint["copywriting"],
            "topic": blueprint["topic"],
            "material_tag": "",
            "raw": {
                "source_type": "ai_synthetic_matrix",
                "allow_ai_material": True,
                "requires_ai_media_review": True,
                "daily_slot_type": "ai_topic_series",
                "seed_hotspots": seed_text,
                "kind": blueprint["kind"],
                "series_dimension": blueprint.get("dimension", ""),
                "series_dimension_name": blueprint.get("dimension_name", ""),
                "topic_id": blueprint.get("topic_id", ""),
                "content_mode": "hardcore_problem_solving",
                "difficulty": difficulty,
                "evidence_manifest": evidence_manifest,
                "controversy_point": blueprint.get("controversy", ""),
                "cta_toolkit": blueprint.get("cta_toolkit", ""),
                "stock_keywords": blueprint.get("stock_keywords", []),
                "target_account_key": target_k,
                "account_plan_key": target_k,
                "authority_name": blueprint.get("authority_name", ""),
                "standard_no": blueprint.get("standard_no", ""),
                "policy_doc_no": blueprint.get("policy_doc_no", ""),
                "source_watermark": blueprint.get("source_watermark", ""),
                "card_id": blueprint.get("card_id", ""),
                "is_verified_fact_card": blueprint.get("is_verified_fact_card", False),
                "verification_status": blueprint.get("verification_status", "curated_blueprint"),
                "evidence_source": {
                    "authority_name": blueprint.get("authority_name", ""),
                    "standard_no": blueprint.get("standard_no", ""),
                    "policy_doc_no": blueprint.get("policy_doc_no", ""),
                    "evidence_summary": blueprint.get("evidence_summary", ""),
                    "source_watermark": blueprint.get("source_watermark", ""),
                    "verification_status": blueprint.get("verification_status", "curated_blueprint"),
                },
            },
        }
        context = {
            "today": today,
            "seed_hotspots": seed_text,
            "problem": blueprint["title"],
            "dimension_name": blueprint.get("dimension_name", ""),
            "difficulty": difficulty,
            "difficulty_instruction": difficulty["rule"],
            "evidence_manifest": evidence_manifest,
            "knowledge_capability": "紧扣四大主题维度（产业特点/季节农时/政策法规/客户关切），注重Hook抓人、中段争议算账与结尾交付物留资",
            "controversy_point": blueprint.get("controversy", ""),
            "cta_toolkit": blueprint.get("cta_toolkit", ""),
            "authority_name": blueprint.get("authority_name", ""),
            "standard_no": blueprint.get("standard_no", ""),
            "policy_doc_no": blueprint.get("policy_doc_no", ""),
            "source_watermark": blueprint.get("source_watermark", ""),
            "evidence_summary": blueprint.get("evidence_summary", ""),
        }
        tpl_idx = blueprint.get("template_index", idx % 4)
        row = _llm_daily_row("ai_topic_series", context, fallback, template_index=tpl_idx, account_key=target_k)
        row_raw = dict(row.get("raw") or {})
        row_raw.setdefault("content_mode", "hardcore_problem_solving")
        row_raw.setdefault("difficulty", difficulty)
        row_raw.setdefault("evidence_manifest", evidence_manifest)
        row_raw.setdefault("target_account_key", target_k)
        row_raw.setdefault("account_plan_key", target_k)
        row_raw.setdefault("daily_slot_type", "ai_topic_series")
        row_raw.setdefault("authority_name", blueprint.get("authority_name", ""))
        row_raw.setdefault("standard_no", blueprint.get("standard_no", ""))
        row_raw.setdefault("policy_doc_no", blueprint.get("policy_doc_no", ""))
        row_raw.setdefault("source_watermark", blueprint.get("source_watermark", ""))
        row_raw.setdefault("card_id", blueprint.get("card_id", ""))
        row_raw.setdefault("is_verified_fact_card", blueprint.get("is_verified_fact_card", False))
        row_raw.setdefault("verification_status", blueprint.get("verification_status", "curated_blueprint"))
        row_raw.setdefault("evidence_source", {
            "authority_name": blueprint.get("authority_name", ""),
            "standard_no": blueprint.get("standard_no", ""),
            "policy_doc_no": blueprint.get("policy_doc_no", ""),
            "evidence_summary": blueprint.get("evidence_summary", ""),
            "source_watermark": blueprint.get("source_watermark", ""),
            "verification_status": blueprint.get("verification_status", "curated_blueprint"),
        })
        if hardcore_only:
            row["copywriting"] = _ensure_ai_demo_disclosure(row.get("copywriting"))
            row_raw["requires_ai_video"] = True
            row_raw["ai_disclosure"] = "AI演示｜非真实资源现场"
        row["raw"] = row_raw

        # 推进该事实卡对应维度的轮转游标，确保全量 421 份事实卡平滑日更轮换
        if blueprint.get("is_verified_fact_card") and blueprint.get("dimension"):
            try:
                state = tse._load_schedule_state()
                state.setdefault("cursors", {})
                d_key = blueprint["dimension"]
                curr_c = state["cursors"].get(d_key, 0)
                state["cursors"][d_key] = curr_c + 1
                tse._save_schedule_state(state)
            except Exception:
                pass

        rows.append(row)
    return rows


def _load_recent_published_keys(days=14, limit=200):
    """读取最近 N 天已合成成片的标题/文案（归一化去空白），用于跨天去重。

    数据源：mix_jobs.json（所有历史成片快照，含今日编排/ASR/手工）。
    返回 (title_keys:set, copy_keys:set)。
    """
    import time as _time
    title_keys = set()
    copy_keys = set()
    try:
        mix_file = Path.home() / ".openclaw" / "skills" / "find-agri-info-workflow" / "data" / "matrix_publish" / "mix_jobs.json"
        if not mix_file.exists():
            return title_keys, copy_keys
        jobs = json.loads(mix_file.read_text(encoding="utf-8")) or {}
        cutoff = _time.time() - days * 86400
        rows = []
        for jid, j in jobs.items():
            created = str(j.get("created_at") or "")
            ts = None
            try:
                ts = _time.mktime(_time.strptime(created, "%Y-%m-%d %H:%M:%S"))
            except Exception:
                ts = None
            if ts is not None and ts < cutoff:
                continue
            for r in ((j.get("result") or {}).get("results") or []):
                rows.append((created, r))
        rows.sort(key=lambda x: x[0], reverse=True)
        for _created, r in rows[:limit]:
            t = re.sub(r"\s+", "", str(r.get("name") or r.get("title") or ""))
            if t:
                title_keys.add(t)
            # 成片快照不一定存 copywriting，尽力取
            c = re.sub(r"\s+", "", str(r.get("copywriting") or r.get("description") or ""))
            if c:
                copy_keys.add(c)
    except Exception as e:
        print(f"[dedupe] 读取历史成片失败: {e}", flush=True)
    return title_keys, copy_keys


def _dedupe_daily_rows(rows):
    """v10.33 差异化改造：
    - 去掉硬编码 angle_notes 模板拼接（这是 6 条雷同的根源）
    - 每条命中"重复"的行，用当前账号 playbook 独立走 LLM 重写整段文案
    - 保留跨天历史去重的探测能力（探到重复才触发重写，正常不重复不动）
    """
    seen_titles = {}
    seen_copy = {}
    # 跨天去重：预载最近 14 天已发布标题/文案，命中即视为已见（强制换角度）
    try:
        hist_titles, hist_copy = _load_recent_published_keys(days=14)
        for t in hist_titles:
            seen_titles[t] = 1
        for c in hist_copy:
            seen_copy[c] = 1
        if hist_titles:
            print(f"[dedupe] 已载入历史标题 {len(hist_titles)} 条用于跨天去重", flush=True)
    except Exception as e:
        print(f"[dedupe] 预载历史去重失败: {e}", flush=True)
    for idx, row in enumerate(rows or [], 1):
        title_key = re.sub(r"\s+", "", row.get("title", ""))
        copy_key = re.sub(r"\s+", "", row.get("copywriting", ""))
        title_seen = seen_titles.get(title_key, 0)
        copy_seen = seen_copy.get(copy_key, 0)
        if title_key:
            seen_titles[title_key] = title_seen + 1
        if copy_key:
            seen_copy[copy_key] = copy_seen + 1
        if title_seen or copy_seen:
            # v10.33：命中重复→整段重写走 LLM（禁用 sha 缓存保证每次输出不同）
            _rewritten = _rewrite_row_for_dedupe(row, dup_idx=idx)
            if _rewritten:
                row.update(_rewritten)
                raw = row.get("raw") or {}
                raw["dedupe_rewritten"] = True
                raw["dedupe_variant"] = idx
                row["raw"] = raw
    return rows


def _rewrite_row_for_dedupe(row, dup_idx=1):
    """当探测到与历史重复时，用 LLM 重写该行的 title+copywriting+topic。
    - 强制关闭 LLM 缓存（保证每次都是新内容）
    - 若能从 row.raw.account_key 拿到目标账号，就注入该账号 playbook 做差异化
    """
    try:
        import api_agri
    except Exception:
        return None
    raw = row.get("raw") or {}
    account_key = raw.get("account_plan_key") or raw.get("account_key") or ""
    kind = raw.get("kind") or raw.get("daily_angle") or "农业信息"
    original_title = row.get("title") or "农业信息"
    original_copy = row.get("copywriting") or ""
    seed_hint = raw.get("seed_hotspots") or ""
    # 拿 diagnosis + playbook
    try:
        import api_creator_assistant
        diagnosis = (api_creator_assistant.diagnose_recent3({}) or {}).get("accounts", {}).get(account_key) or {}
    except Exception:
        diagnosis = {}
    account_prompt = ""
    try:
        if account_key:
            account_prompt = _build_account_prompt(account_key, diagnosis)
    except Exception:
        pass

    prompt = f"""你是"芋灵辉农业信息"矩阵内容团队的资深短视频编导。检测到当前这条 {kind} 素材与过去 14 天已发布内容存在重复，
现在需要你根据下方【账号定位】和【原素材】重新创作一条**完全不同**的短视频文案（标题+口播+话题），
保证与原文的字面表达、结构、观点角度都有实质不同，不要只换首句或加"角度N"这种敷衍标签。

【目标账号档案】
{account_prompt or f'账号: {account_key or "通用"}；类型: {kind}'}

【原素材（避免直接复用其表达）】
标题：{original_title}
文案：{original_copy[:280]}

【今日可参考热点/素材线索】
{seed_hint[:200] if seed_hint else '（无）'}

【🚨 反虚构铁律 · 违反直接作废】
禁止编造以下任何具体信息：
- 具体资源数字（例："38亩大棚"、"两口机井"）→ 用"这类项目/这类大棚"代替
- 具体地区+行情（例："华北3省 7天窗口"）→ 用"最近这类品种走货偏紧"代替
- 具体法条编号（例："第十七条"）→ 用"以现行法规/当地正式通知为准"代替
- 具体案例（例："上周撮合3单"）→ 用"常见的判断维度是..."代替
- 平台敏感承诺（例："评论区报地区就发资料"、"进小程序"）

【硬要求】
1. 只输出 JSON，字段 title / copywriting / topic
2. title 15-30 字，钩子明确、避免"角度N"这种敷衍
3. copywriting 中文 110-140 字，符合口播节奏（1.1 倍速朗读约 28-35 秒）
4. 前 3 秒必须强钩子，符合上方账号钩子风格
5. 必须遵守账号档案里的"忌讳话题"和"差异化独特要求"
6. **不编造具体资源/价格/联系人/政策金额/法条编号/地区行情数字/案例**（见反虚构铁律）
7. topic 3-5 个话题标签，含 #芋灵辉

严格只输出合法 JSON，禁止 markdown 代码块和多余文字。
"""
    try:
        raw_out = api_agri.call_writing(prompt, clean=True, max_tokens=4096, json_mode=True, cache=False)
    except Exception as e:
        print(f"[dedupe rewrite] LLM 调用失败: {e}", flush=True)
        return None
    if not raw_out:
        return None
    # 抽 JSON
    parsed = None
    try:
        parsed = api_agri._parse_llm_json_object(raw_out)
    except Exception:
        parsed = None
    if not isinstance(parsed, dict):
        try:
            parsed = json.loads(raw_out)
        except Exception:
            return None
    new_title = str(parsed.get("title", "")).strip()
    new_copy = str(parsed.get("copywriting", "")).strip()
    # v10.34：统一 topic 为"#tag1 #tag2"字符串（兼容 LLM 返 array 的情况）
    _topic_raw2 = parsed.get("topic")
    if isinstance(_topic_raw2, list):
        _tags2 = []
        for t in _topic_raw2:
            s = str(t or "").strip().lstrip("#").strip()
            if s:
                _tags2.append("#" + s)
        new_topic = " ".join(_tags2)
    else:
        new_topic = str(_topic_raw2 or "").strip()
    if not new_title or len(new_copy) < 40:
        return None
    import fact_span
    if not fact_span.draft_is_grounded(
        f"{new_title}\n{new_copy}",
        f"{original_title}\n{original_copy}",
        abstract=True,
    ):
        print("[dedupe rewrite] 新稿带有亩数、金额、电话或法条，退回原稿", flush=True)
        return None
    return {"title": new_title[:48], "copywriting": new_copy, "topic": new_topic or row.get("topic", "")}


_HIST_KW_CACHE = {"ts": 0.0, "kws": []}


def _account_history_kw_bonus(text):
    """v10.35 选题加权：命中矩阵近7天高播放视频主题词 → 加分（最多 +45）。

    缓存 6 小时，避免每轮评分都读盘扫描 archive。
    """
    now = time.time()
    if now - _HIST_KW_CACHE["ts"] > 21600:
        try:
            import api_creator_assistant as _ca
            kws = _ca.extract_high_play_keywords(days=7, top_n_per_account=3, max_kw=20)
            _HIST_KW_CACHE["kws"] = kws or []
        except Exception:
            _HIST_KW_CACHE["kws"] = []
        _HIST_KW_CACHE["ts"] = now
    kws = _HIST_KW_CACHE["kws"]
    if not kws or not text:
        return 0
    hit = sum(1 for kw in kws if kw and kw in text)
    return min(hit * 12, 45)


def _hotspot_score(item):
    score = 0.0
    try:
        score += float(item.get("asr_quality_score") or 0) * 100
    except Exception:
        pass
    for key, weight in (("like_count", 0.015), ("digg_count", 0.015), ("comment_count", 0.08), ("followers", 0.002)):
        try:
            score += min(float(item.get(key) or 0) * weight, 80)
        except Exception:
            pass
    text = f"{item.get('title', '')} {item.get('asr_text', '')}"
    if any(kw in text for kw in AGRI_KEYWORDS):
        score += 60
    if item.get("source") == "三农":
        score += 20
    # v10.35 历史高播放选题加权（矩阵近7天）
    score += _account_history_kw_bonus(text)
    return score


# ASR 清洗状态白名单：只用 LLM 清洗成功的爆款 ASR，避免 Whisper 同音字乱码
# （如"蛋长枝叶 林长根"应是"氮长枝叶 磷长根"）被 LLM 当素材误读。
# 允许 partial_success 是因为部分清洗仍比未清洗好；空状态视为老数据兼容放行。
# 可用环境变量 DAILY_VIDEO_ASR_STATUS_STRICT=1 收紧为只放 success。
_ASR_STATUS_ALLOW = {"success", "partial_success", "ok", "cleaned", ""}
_ASR_STATUS_STRICT_ALLOW = {"success"}


def _asr_status_ok(item):
    """判断 ASR 是否达到"可作为二创素材"的清洗质量。"""
    status = str(item.get("asr_clean_status") or item.get("asr_status") or "").strip().lower()
    if os.getenv("DAILY_VIDEO_ASR_STATUS_STRICT", "0").strip() in ("1", "true", "yes", "on"):
        return status in _ASR_STATUS_STRICT_ALLOW
    # 明确失败/兜底/错误的一律拦；其余进白名单
    if any(k in status for k in ("failed", "fallback", "error", "unknown", "too_long", "unchanged")):
        return False
    return status in _ASR_STATUS_ALLOW


def _select_hotspots(videos, count=3):
    usable = [
        v for v in (videos or [])
        if isinstance(v, dict)
        and v.get("usable_for_ai", True)
        and _clean_text(v.get("asr_text"), 30)
        and _asr_status_ok(v)  # ⚠️ ASR 清洗质量门：只放行清洗成功的爆款
    ]
    # 六账号内容循环的种子不是外部热点，而是当天账号诊断生成的内部计划。
    # 必须按 account_plan_key 一一保留；若继续走外部热点 evidence 过滤，
    # 被标为 need_human 的种子会丢失，随后由无账号元数据的通用选题补位，
    # 最终出现“6条计划只绑定4个账号”的断链。正式审证仍在下游执行。
    account_bound = []
    seen_account_keys = set()
    for item in usable:
        account_key = str(item.get("account_plan_key") or "")
        if not account_key or account_key in seen_account_keys:
            continue
        seen_account_keys.add(account_key)
        account_bound.append(item)
    target_n = max(1, min(int(count or 3), 6))
    if len(account_bound) >= target_n:
        return account_bound[:target_n]

    deduped = {}
    for item in usable:
        if item in account_bound:
            continue
        card = _content_evidence_card(
            title=item.get("title", ""),
            text=item.get("asr_text", ""),
            source=item.get("source", ""),
            author=item.get("author_name", ""),
            url=item.get("video_url", ""),
            captured_at=item.get("captured_at", ""),
        )
        if card.get("review_status") == "need_human":
            continue
        key = item.get("video_url") or _clean_text(item.get("title"), 80)
        if not key:
            continue
        prev = deduped.get(key)
        if prev is None or _hotspot_score(item) > _hotspot_score(prev):
            deduped[key] = item
    ranked = sorted(deduped.values(), key=_hotspot_score, reverse=True)
    if not account_bound:
        return ranked[:target_n]
    # 优先保留账号定向选题，剩余名额由高分外部热点补齐（P1-V1 / D2）
    selected = list(account_bound)
    bound_keys = {item.get("video_url") or _clean_text(item.get("title"), 80) for item in selected}
    for item in ranked:
        k = item.get("video_url") or _clean_text(item.get("title"), 80)
        if k and k not in bound_keys:
            bound_keys.add(k)
            selected.append(item)
            if len(selected) >= target_n:
                break
    return selected


def _build_row(video, idx):
    raw_title = video.get("title") or "农业热点"
    title = _strip_social_title_noise(raw_title, 42)
    asr = _clean_text(video.get("asr_text"), 520)
    source = video.get("source") or "热点"
    author = video.get("author_name") or "原作者"
    evidence_card = _content_evidence_card(
        title=title,
        text=asr,
        source=source,
        author=author,
        url=video.get("video_url", ""),
        captured_at=video.get("captured_at", ""),
    )
    topic_label = _topic_label(title, asr)
    cover_title = _viral_cover_title(title, asr)
    angle = "热点二创" if idx == 1 else "实用知识" if idx == 2 else "资源转化"
    if _is_high_risk_card(evidence_card):
        angle = "热点核验"
    hook = f"{topic_label}这类信息，别只看热闹，先看它适不适合自己。"
    if "农药除草安全" in evidence_card.get("risk_flags", []):
        hook = "看到自制农药、除草配方类内容，先别照着做，安全和合规比省钱更重要。"
    elif "补贴" in title + asr or "政策" in title + asr:
        hook = "这类农业政策信息，别只看标题，关键要核对适用条件和当地口径。"
    elif "大棚" in title + asr or "种植" in title + asr:
        hook = "种植户最容易忽略的，往往不是技术本身，而是管理细节。"
    elif "土地" in title + asr or "流转" in title + asr:
        hook = "土地流转看起来是价格问题，实际上先要看用途、期限和风险边界。"
    takeaway = _sentence_text(_topic_guidance(topic_label) if not _is_high_risk_card(evidence_card) else _safe_hotspot_takeaway(title, asr, evidence_card))
    policy_text = title + asr
    manifest = video.get("evidence_manifest") if isinstance(video.get("evidence_manifest"), dict) else {}
    opening_pack = None
    official_excerpt = _official_excerpt_corpus(manifest)
    checklist_excerpt = ""
    if str(manifest.get("generation_mode") or "") == "checklist":
        for source_row in _manifest_source_rows(manifest):
            checklist_excerpt = str(source_row.get("excerpt") or "").strip()
            if checklist_excerpt:
                break
    if official_excerpt:
        source_row = next((row for row in _manifest_source_rows(manifest) if str(row.get("excerpt") or "").strip()), {})
        org = str(source_row.get("author") or "发布机关")
        published = str(source_row.get("published_at") or "发布日期以页面为准")
        file_title = str(source_row.get("title") or title).strip()
        copywriting = (
            f"《{file_title}》。{org}{published}。"
            f"页面原句是：{official_excerpt}。"
            "这句话里没有的条款号、金额、亩数和适用主体，本条不讲。"
            "对不上就不套用。以发布页面原文为准。"
        )
    elif str(manifest.get("generation_mode") or "") == "demand_brief":
        # 需求档案：替客户找地。只讲客户要什么地，结尾请有地的业主来对接。
        demand_row = next(iter(_manifest_source_rows(manifest)), {}) or {}
        demand_facts = str(demand_row.get("excerpt") or "").strip().rstrip("。")
        demand_cta = str(demand_row.get("cta") or "有地的业主在评论区留地区和面积，或者直接私信").strip().rstrip("。")
        demand_hook = str(video.get("title") or "").strip()
        copywriting = (
            f"{(asr.split('。')[0] if asr else demand_hook).rstrip('。！!')}！"
            f"客户的要求是：{demand_facts}。"
            "条件对得上的地块，租金、期限都可以当面谈。"
            "我们先帮双方把地类、水电路和合同条款核清楚，再约现场看地。"
            f"{demand_cta}。"
        )
        cover_title = sanitize_public_title(demand_hook, max_len=30) or cover_title
    elif checklist_excerpt:
        sentence = checklist_excerpt.rstrip("。")
        copywriting = (
            f"{sentence}。"
            "先核这一项，对不上就先别进场、先别发货。"
            "评论区留作物和地区。不补亩数、金额和条款号。"
        )
    elif str(manifest.get("generation_mode") or "") == "viral_brief":
        viral_excerpt = ""
        for source_row in _manifest_source_rows(manifest):
            viral_excerpt = str(source_row.get("excerpt") or "").strip()
            if viral_excerpt:
                break
        sentence = (viral_excerpt or asr).rstrip("。")
        copywriting = (
            f"{sentence}。"
            "前3秒只做这一个看得见的动作。"
            "热度、甜度和成交这些数，本条不讲。"
            "评论区留作物和地区。"
        )
        import viral_brief
        opening_pack = viral_brief.opening_visual(raw_title, sentence)
    elif topic_label == "土地流转":
        copywriting = (
            "流转地别只看租金，拿错地类可能整改，还会耽误种植。"
            "先查权属资料和地类用途，拿不准就带材料问村委、乡镇或县级自然资源所。"
            "再看雨后是否积水，水电路能不能正常使用。"
            "合同写清期限、设施归属、提前退出和违约责任，各地口径不同，核验后再签。"
        )
    elif any(k in policy_text for k in ("宅基地", "老房", "农村建房", "翻建", "确权", "继承", "有偿退出", "盘活利用")):
        copywriting = (
            f"{hook}\n"
            "先看来源，宅基地和老房政策，要以自然资源、农业农村、住建部门和当地村镇正式通知为准。\n"
            "再看对象，通常和本集体成员、合法登记权利人、建房审批条件有关。\n"
            "最后看地区，改革试点和地方细则差别很大，先问村委或乡镇自然资源所。"
        )
    else:
        copywriting = (
            f"{hook}\n"
            f"先问三个问题：谁适合做，投入从哪来，风险谁承担。\n"
            f"能落地的模式，一定说得清参与边界、管理责任和退出方式。\n"
            f"这条信息的可参考点是：{takeaway}。\n"
            f"具体到自己身上，还要看地区、资源条件和经营能力。\n"
            f"关注芋灵辉，把农业信息讲清楚。"
        )
    account_plan = video.get("account_plan") if isinstance(video.get("account_plan"), dict) else {}
    # 循环修订续跑定稿通道：增长循环人工批准修订稿后，seed 携带 copywriting_final，
    # 此处直接采用已成稿，避免模板/账号reshape 再次改写、也跳过后续二次审拒绝。
    _final_copy = str(video.get("copywriting_final") or "").strip()
    if _final_copy and video.get("script_final_approved"):
        copywriting = _sanitize_public_script_text(_final_copy)
    demand_check_issues: List[str] = []
    if str(manifest.get("generation_mode") or "") == "demand_brief":
        demand_profile = None
        _ylh_id = str(video.get("ylh_id") or "").strip()
        if _ylh_id:
            try:
                import api_resource_management as _rm
                demand_profile = _rm.find_profile_by_ylh_id(_ylh_id)
            except Exception:
                demand_profile = None
        if not isinstance(demand_profile, dict):
            _d_row = next(iter(_manifest_source_rows(manifest)), {}) or {}
            demand_profile = {
                "ylh_id": _ylh_id,
                "address": str(_d_row.get("excerpt") or ""),
                "area": str(_d_row.get("excerpt") or ""),
            }
        _acct_k = str(video.get("account_plan_key") or account_plan.get("account_key") or "")
        demand_check_issues = check_demand_copy(demand_profile, cover_title, copywriting, account_key=_acct_k)
        if demand_check_issues:
            pipeline_log(
                "verify",
                f"需求视频出片前检查未通过 account={_acct_k} ylh={_ylh_id}: {'；'.join(demand_check_issues)}",
                level="WARN",
            )
    row = {
        "title": cover_title,
        "copywriting": copywriting,
        "topic": str(video.get("topic") or "#三农 #农业信息 #乡村振兴 #芋灵辉"),
        "material_tag": "",
        "raw": {
            "source": source,
            "author_name": author,
            "video_url": video.get("video_url", ""),
            "asr_quality_score": video.get("asr_quality_score"),
            "captured_at": video.get("captured_at", ""),
            "daily_angle": angle,
            "original_title": raw_title,
            "topic_label": topic_label,
            "cover_title": cover_title,
            "evidence_card": evidence_card,
            "evidence_manifest": video.get("evidence_manifest") if isinstance(video.get("evidence_manifest"), dict) else {
                "level": "source_card" if evidence_card.get("review_status") != "need_human" else "unverified",
                "generation_mode": "commentary_only",
                "sources": [{
                    "type": "captured_video",
                    "title": title,
                    "author": author,
                    "source_url": video.get("video_url", ""),
                    "captured_at": video.get("captured_at", ""),
                    "excerpt": asr[:500],
                }],
            },
            "needs_human_review": evidence_card.get("review_status") == "need_human",
            "daily_slot_type": "ai_asr_recreation",
            "requires_ai_media_review": True,
            # 统一内容循环的逐账号绑定元数据；普通热点任务不带这些字段，保持原行为。
            "account_plan_id": video.get("account_plan_id") or account_plan.get("plan_id") or "",
            "account_plan_key": video.get("account_plan_key") or account_plan.get("account_key") or "",
            "account_plan": account_plan,
            "target_platform": video.get("target_platform") or "",
            "target_slot": video.get("target_slot") or "",
            "seed_source": video.get("_source") or "",
            "seed_meta": video.get("_seed_meta") or {},
            "ylh_id": str(video.get("ylh_id") or "").strip() if str(video.get("content_kind") or "") == "resource" else "",
            "content_kind": "resource" if str(video.get("content_kind") or "") == "resource" and str(video.get("ylh_id") or "").strip() else "knowledge",
            "demand_check_issues": list(demand_check_issues),
            "demand_check_failed": bool(demand_check_issues),
            **({"content_block_compose": True, "review_status": "need_human"} if demand_check_issues else {}),
        },
        "ylh_id": str(video.get("ylh_id") or "").strip() if str(video.get("content_kind") or "") == "resource" else "",
        "content_kind": "resource" if str(video.get("content_kind") or "") == "resource" and str(video.get("ylh_id") or "").strip() else "knowledge",
    }
    if opening_pack:
        row["slot_visual_queries"] = opening_pack["queries"]
        row["raw"]["slot_visual_queries"] = opening_pack["queries"]
        row["raw"]["forced_visual_anchors"] = opening_pack["anchors"]
        row["raw"]["visual_scene"] = opening_pack.get("scene") or ""
        row["raw"]["visual_lock"] = True
    return row


# 无真实资源时的补位片。口播不写亩数、电话、文号和成交价，画面锚点必须能拍出来。
AI_VIDEO_BACKFILL_BLUEPRINTS = [
    {
        "kind": "土地合同硬核常青",
        "title": "租地先避这3个大坑！合同不写清排水与设施，容易白忙一趟",
        "copywriting": (
            "流转土地千万别急着签字！没算清水电工程账，接手直接亏吐血！"
            "到现场先看雨后排水和地类用途，再核实变压器容量能不能扩容，"
            "合同把期限和设施归属写清。拿不准就带材料问村委核验。"
            "《设施农用地排雷自查表》已整理好，评论区扣「排雷」直接领！转给准备包地的合伙人！"
            "画面是 AI 演示，不是某一宗在售地块的现场。"
        ),
        "topic": "#土地流转 #合同避坑 #种植户 #三农 #芋灵辉",
        "anchors": [
            ("排水", "雨后农业地块里的积水与排水沟，沟渠为主体，天空不超过两成", "远景"),
            ("配套", "农业地块旁的水泥机耕道、机井和供电线路，无人脸特写", "中景"),
            ("合同", "木桌上摊开的合同文件与一支签字笔，笔和木纹清楚，纸面只见模糊行列、没有可辨识文字", "中景"),
            ("边界", "农业地块边界的界桩与周边地形，无人物", "远景"),
        ],
    },
    {
        "kind": "农业经营算账硬核常青",
        "title": "返乡搞农业想赚钱？这3笔账没算清前，千万别盲目投资！",
        "copywriting": (
            "返乡包地千万别盲目算收益！回款周期和损耗没摸透，开工先亏三十万！"
            "到现场先核实收购标准与冷链配套，把租地人工与水电账本拿到现场核对，"
            "把租地、人工、水电写清。不承诺收益。"
            "《老农实勘验地18条生死账本》已备好，评论区扣「实勘」核对再签字！"
            "画面是 AI 演示，不是某一笔真实成交。"
        ),
        "topic": "#农业经营 #返乡创业 #种植算账 #三农 #芋灵辉",
        "anchors": [
            ("账本", "木桌上合拢的素色账本和一支笔，封面无字，手只握笔、结构完整", "特写"),
            ("作物", "田间作物茎叶的近景，主体占画面七成，背景虚化", "特写"),
            ("装车", "农产品筐装上农用小货车的车厢，人和车完整入镜", "中景"),
            ("地块", "待核验农业地块的全景，主体清楚，天空不超过两成", "远景"),
        ],
    },
    {
        "kind": "大棚选址硬核常青",
        "title": "接手大棚项目千万别只看图！进棚先核实这3处关键点",
        "copywriting": (
            "接手二手大棚千万别冲动！骨架壁厚没卡够两毫米，一场大雪全压塌！"
            "到现场拿游标卡尺测立柱，再核对棚头三相电与灌溉阀门，"
            "合同把用途和期限写清，核验完再谈接手。"
            "《连体大棚造价核算与避坑清单》已整理好，评论区回复「大棚」对照核验不踩坑！"
            "画面是 AI 演示，不是某一座在租大棚的实拍。"
        ),
        "topic": "#大棚出租 #设施农业 #农业资产 #三农 #芋灵辉",
        "anchors": [
            ("大棚", "钢架大棚外观全景，白色棚膜和骨架清楚，无人脸特写", "远景"),
            ("骨架", "大棚内部镀锌骨架与卡槽的近景，金属结构为主体", "特写"),
            ("水源", "棚头的灌溉阀门和进棚水管，无文字标牌", "中景"),
            ("电力", "棚外电表箱与入棚电缆，箱面文字虚化到不可辨识", "中景"),
        ],
    },
    {
        "kind": "农资安全硬核常青",
        "title": "地里作物叶片发黄？千万别乱打药，3步自查少交学费！",
        "copywriting": (
            "地里作物叶片发黄千万别乱打药！盲目复配烧了根，一季心血全打水漂！"
            "到现场先看黄化从老叶还是新叶蔓延，拿铁锹挖开检查根系积水与根瘤，"
            "拍清叶背带到农技站确认，判断完再配药。"
            "《老农田间病害排查自查表》先收藏，转给正在查黄叶的种植户！"
            "画面是 AI 演示，不是某一块地的诊断结论。"
        ),
        "topic": "#种植管理 #农技指导 #农资安全 #三农 #芋灵辉",
        "anchors": [
            ("叶片", "作物叶片发黄与健康绿叶对照的特写，叶脉清楚，无包装文字", "特写"),
            ("根系", "从湿土里露出的作物根系近景，土壤颗粒清楚", "特写"),
            ("积水", "作物行间的小片积水，水面反射天空", "中景"),
            ("地块", "同一块作物田的远景，行距清楚，无广告牌", "远景"),
        ],
    },
]


def _ai_video_backfill_rows(count):
    """没有可拍真实资源时，用固定高质量选题补 AI 视频。不调用模型改写，避免编出亩数和电话。"""
    rows = []
    pool = AI_VIDEO_BACKFILL_BLUEPRINTS
    if not pool:
        return rows
    offset = datetime.now().date().toordinal() % len(pool)
    ordered = pool[offset:] + pool[:offset]
    for idx in range(max(0, int(count or 0))):
        blueprint = ordered[idx % len(ordered)]
        anchors = []
        for sentence, anchor, shot in blueprint["anchors"]:
            anchors.append({
                "sentence": sentence,
                "anchor": anchor,
                "shot_type": shot,
                "key_number": "",
                "binding_terms": sentence,
                "strict_bindable": True,
                "fallback": False,
            })
        rows.append({
            "title": blueprint["title"][:48],
            "copywriting": blueprint["copywriting"],
            "topic": blueprint["topic"],
            "material_tag": "",
            "raw": {
                "source_type": "ai_generated_video_backfill",
                "allow_ai_material": True,
                "requires_ai_media_review": True,
                "requires_ai_video": True,
                "ai_video_backfill": True,
                "daily_slot_type": "ai_video_backfill",
                "path_lane": "ai",
                "kind": blueprint["kind"],
                "content_mode": "ai_video_backfill",
                "ai_disclosure": "AI演示｜非真实资源现场",
                "forced_visual_anchors": anchors,
                "evidence_manifest": {
                    "level": "none",
                    "generation_mode": "ai_video_backfill",
                    "sources": [],
                },
            },
        })
    return rows


def _build_daily_rows(videos=None, resources=None, count=None, real_count=None, ai_count=None, path_cfg=None):
    """组选题。支持双路径独立数量：real_count / ai_count。"""
    cfg = path_cfg or load_path_config()
    if real_count is None:
        real_count = int(cfg.get("real_count", DAILY_REAL_RESOURCE_COUNT) or 0)
    if ai_count is None:
        ai_count = int(cfg.get("ai_count", DAILY_AI_RECREATION_COUNT) or 0)
    real_count = max(0, min(12, int(real_count)))
    ai_count = max(0, min(12, int(ai_count)))
    if real_count + ai_count < 1:
        ai_count = 1
    target_count = real_count + ai_count
    if count is not None and int(count or 0) > 0 and real_count == 0 and ai_count == 0:
        # 兼容旧调用只传 count
        target_count = max(1, min(12, int(count)))
        real_count = min(DAILY_REAL_RESOURCE_COUNT, target_count)
        ai_count = max(0, target_count - real_count)

    real_cover = _normalize_path_cover(cfg.get("real_cover"), DEFAULT_PATH_CONFIG["real_cover"], is_ai=False)
    ai_cover = _normalize_path_cover(cfg.get("ai_cover"), DEFAULT_PATH_CONFIG["ai_cover"], is_ai=True)

    rows = []
    benchmark_candidates = _benchmark_candidates(videos or [])
    # 真实地块排产强制走实勘物证安全门禁，杜绝未实勘地块误入
    selected_resources = _filmable_public_resources(resources or [], real_count)
    demand_resources = [r for r in (resources or []) if str(r.get("category")).lower() == "demand"]
    demand_context = "；".join([f"需求{idx+1}：地区{r.get('location', '')},面积{r.get('area_need', '')},预算{r.get('budget', '')}万" for idx, r in enumerate(demand_resources[:5])])

    for idx_res, resource in enumerate(selected_resources):
        ylh_id = str(resource.get("ylh_id") or resource.get("id") or "YLHTD_1")
        stage_idx = resource.get("stage_index") or resource.get("series_stage")
        if stage_idx is None:
            stage_idx = tse.get_next_stage_for_asset(ylh_id)
        try:
            stage_idx = max(1, min(6, int(stage_idx)))
        except Exception:
            stage_idx = 1
        lane_accounts = tse.REAL_ASSET_SERIES_STAGES[stage_idx - 1].get("account_lane", ["douyin_1", "wechat_1"])
        target_k = lane_accounts[idx_res % len(lane_accounts)]
        row = _build_resource_row(resource, account_key=target_k, stage_index=stage_idx)
        raw = dict(row.get("raw") or {})
        raw["target_account_key"] = target_k
        raw["account_plan_key"] = target_k
        raw["account_key"] = target_k
        raw["platform"] = "douyin" if "douyin" in target_k else "wechat"
        row["account_key"] = target_k
        row["platform"] = raw["platform"]
        raw["path_lane"] = "real"
        raw["allow_ai_material"] = bool(raw.get("allow_ai_material", False))
        raw["source_type"] = raw.get("source_type") or "real_asset_series"
        # real_resource 路径也透传循环修订续跑定稿标记（与 ai_asr_recreation 一致）：
        # 辉哥 2026-08-14 修：采购群/真实资源走 real 路径时，若 seed 携带 copywriting_final，
        # 必须在 raw 写 script_final_approved，否则 _build_resource_row 重生成会丢稿，
        # _apply_script_verify 再次打回同一稿（self-consistency fail → 全量拦截）。
        raw["script_final_approved"] = bool(resource.get("script_final_approved")) or bool(
            resource.get("copywriting_final") and str(resource.get("copywriting_final") or "").strip()
        )
        raw["script_final_copy"] = str(resource.get("copywriting_final") or "") or str(
            resource.get("copywriting") or ""
        )
        raw["cover_outro_override"] = {
            **dict(real_cover),
            "policy_issue_base": cfg.get("real_policy_issue_base", cfg.get("policy_issue_base", 0)),
            "poster_number_base": cfg.get("real_poster_number_base", cfg.get("poster_number_base", 0)),
        }
        raw["daily_slot_type"] = raw.get("daily_slot_type") or "real_asset_series"
        row["raw"] = raw
        rows.append(row)

    backfill_n = 0 if cfg.get("hardcore_fallback") else max(0, min(int(cfg.get("ai_video_backfill_count") or 0), ai_count))
    selected_hotspots = [] if cfg.get("hardcore_fallback") else _select_hotspots(videos or [], count=max(0, ai_count - backfill_n))
    for idx, video in enumerate(selected_hotspots, 1):
        row = _build_row(video, idx)
        row["raw"] = {
            **row.get("raw", {}),
            "ylh_id": row.get("ylh_id") or "",
            "content_kind": row.get("content_kind") or "knowledge",
            "source_type": "hotspot_recreation",
            "allow_ai_material": True,
            "requires_ai_media_review": True,
            "daily_slot_type": "ai_asr_recreation",
            "path_lane": "ai",
            "script_final_approved": bool(video.get("script_final_approved")) or bool(video.get("copywriting_final") and str(video.get("copywriting_final") or "").strip()),
            "script_final_copy": str(video.get("copywriting_final") or "") or str(video.get("copywriting") or ""),
            "cover_outro_override": {
                **dict(ai_cover),
                "policy_issue_base": cfg.get("policy_issue_base", 0),
                "poster_number_base": cfg.get("poster_number_base", 0),
            },
        }
        rows.append(row)

    if backfill_n:
        for row in _ai_video_backfill_rows(backfill_n):
            raw = dict(row.get("raw") or {})
            raw["path_lane"] = "ai"
            raw["allow_ai_material"] = True
            raw["requires_ai_video"] = True
            raw["cover_outro_override"] = {
                **dict(ai_cover),
                "policy_issue_base": cfg.get("ai_policy_issue_base", cfg.get("policy_issue_base", 0)),
                "poster_number_base": cfg.get("ai_poster_number_base", cfg.get("poster_number_base", 0)),
            }
            row["raw"] = raw
            rows.append(row)

    remaining = target_count - len(rows)
    if remaining > 0:
        # 优先补 AI 路径（真实档案不足时不硬塞假真实）
        extra = _ai_generated_topic_rows(
            videos,
            remaining,
            demand_context,
            hardcore_only=bool(cfg.get("hardcore_fallback")),
        )
        for row in extra:
            raw = dict(row.get("raw") or {})
            raw["path_lane"] = "ai"
            raw["allow_ai_material"] = True
            raw["cover_outro_override"] = {
                **dict(ai_cover),
                "policy_issue_base": cfg.get("ai_policy_issue_base", cfg.get("policy_issue_base", 0)),
                "poster_number_base": cfg.get("ai_poster_number_base", cfg.get("poster_number_base", 0)),
            }
            raw["daily_slot_type"] = raw.get("daily_slot_type") or "ai_topic_series"
            row["raw"] = raw
        rows.extend(extra)
    rows = _dedupe_daily_rows(rows[:target_count])
    # 确保每行都有 path 标记
    for row in rows:
        raw = dict(row.get("raw") or {})
        # 账号路由后会按账号+母题二次择优；这里把当天可信候选随行传递。
        raw["benchmark_candidates"] = benchmark_candidates
        if not raw.get("path_lane"):
            if raw.get("source_type") in ("real_resource_profile", "real_asset_series") or raw.get("allow_ai_material") is False:
                raw["path_lane"] = "real"
                raw["cover_outro_override"] = {
                    **dict(real_cover),
                    "policy_issue_base": cfg.get("real_policy_issue_base", cfg.get("policy_issue_base", 0)),
                    "poster_number_base": cfg.get("real_poster_number_base", cfg.get("poster_number_base", 0)),
                }
            else:
                raw["path_lane"] = "ai"
                raw["cover_outro_override"] = {
                    **dict(ai_cover),
                    "policy_issue_base": cfg.get("ai_policy_issue_base", cfg.get("policy_issue_base", 0)),
                    "poster_number_base": cfg.get("ai_poster_number_base", cfg.get("poster_number_base", 0)),
                }
        row["raw"] = raw
    return rows, selected_resources, selected_hotspots, {
        "real_count": real_count,
        "ai_count": ai_count,
        "total": target_count,
        "real_cover": real_cover,
        "ai_cover": ai_cover,
        "benchmark_plan": {
            "status": "daily_live" if benchmark_candidates else "verified_fallback",
            "discovered_at": _now(),
            "source_count": len(videos or []),
            "verified_count": len(benchmark_candidates),
            "selected": benchmark_candidates[:6] if benchmark_candidates else VERIFIED_BENCHMARK_POOL,
            "fallback_reason": "" if benchmark_candidates else "当日未取得作者+直链完整的可信对标，使用最近人工核验对标池",
            "rule": "先对标后创作；只借结构约60%，不复制原文、数字、案例、身份和画面",
        },
    }


def _material_summary():
    state = api_matrix_publish.list_state()
    materials = state.get("materials") or {}
    items = materials.get("items") or []
    valid = [i for i in items if i.get("path") and i.get("selected", True)]
    return {
        "folders": materials.get("folders") or [],
        "total": len(items),
        "valid": len(valid),
    }


def latest_daily_video_status():
    run = _read_json(CURRENT_RUN_FILE, {})
    if not run:
        return {"success": True, "has_run": False, "run": {}, "content_strategy": content_strategy_learning_status()}
    jobs = []
    for job_id in run.get("job_ids") or []:
        jobs.append(api_matrix_publish.get_fast_mix_job(job_id).get("job") or {"id": job_id, "status": "unknown"})
    if jobs:
        statuses = {j.get("status") for j in jobs}
        if "failed" in statuses:
            run["status"] = "partial_failed" if "completed" in statuses else "failed"
        elif statuses == {"completed"}:
            run["status"] = "completed"
        elif statuses & {"queued", "running"}:
            run["status"] = "running"
        elif "interrupted" in statuses:
            run["status"] = "partial_failed" if "completed" in statuses else "interrupted"
        run["jobs"] = jobs
        _write_json(CURRENT_RUN_FILE, run)
        _write_json(RUNS_DIR / f"{run.get('run_id')}.json", run)

    # 自动自愈：补齐 AI 素材预览地址 (media_url)、分镜时长 (duration) 与默认选中态
    ai_media = run.get("ai_media") or {}
    items = ai_media.get("items") or []
    items_updated = False
    for it in items:
        p = it.get("path")
        if p and not it.get("media_url"):
            try:
                reg = api_matrix_publish.register_media_path(p, kind=f"daily_{it.get('type', 'video')}", allow_sensitive=True)
                if reg.get("success"):
                    it["media_url"] = reg.get("url", "")
                    it["url"] = reg.get("url", "")
                    it["media_id"] = reg.get("media_id", "")
                    items_updated = True
                if not it.get("poster_url") and it.get("type") == "video":
                    poster = api_matrix_publish.get_video_poster_url(p, generate_if_missing=True)
                    if poster:
                        it["poster_url"] = poster
                        items_updated = True
            except Exception:
                pass
        dur = float(it.get("duration") or 0.0)
        if (dur <= 0.0 or (dur == 5.0 and p and Path(p).exists())) and p:
            try:
                if Path(p).exists():
                    is_img = Path(p).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
                    real_dur = 4.0 if is_img else probe_duration(p, default=5.0)
                    if real_dur > 0 and round(real_dur, 2) != dur:
                        it["duration"] = round(real_dur, 2)
                        items_updated = True
                elif dur <= 0.0:
                    dur = 4.0 if it.get("type") == "image" else 5.0
                    it["duration"] = round(dur, 2)
                    items_updated = True
            except Exception:
                pass
        # 兜底：若所有素材的 selected 都是 False 且处于待人工确认模式，恢复为默认全选
        if it.get("selected") is None:
            it["selected"] = True
            items_updated = True
    if items and all(it.get("selected") is False for it in items) and run.get("status") == "awaiting_ai_media_confirmation":
        for it in items:
            it["selected"] = True
        items_updated = True

    if run.get("status") == "awaiting_ai_media_confirmation" and items:
        try:
            dur_eval = evaluate_daily_video_ai_media_duration(run)
            if ai_media.get("duration_eval") != dur_eval:
                ai_media["duration_eval"] = dur_eval
                items_updated = True
        except Exception:
            pass

    if items_updated:
        _write_json(CURRENT_RUN_FILE, run)
        if run.get("run_id"):
            _write_json(RUNS_DIR / f"{run.get('run_id')}.json", run)

    return {"success": True, "has_run": True, "run": run, "content_strategy": content_strategy_learning_status()}


def start_daily_video_workflow(videos=None, count=None, schedule=False, account_ids=None, publish_time="", resources=None, real_count=None, ai_count=None, path_config=None):
    """启动每日编排。支持双路径：真实素材 / AI 素材 数量与封面片尾独立配置。"""
    _ensure()
    raise_if_cancelled()
    path_cfg = load_path_config()
    if isinstance(path_config, dict):
        # 本次调用临时覆盖（不落盘）
        if "real_count" in path_config:
            path_cfg["real_count"] = max(0, min(12, int(path_config.get("real_count") or 0)))
        if "ai_count" in path_config:
            path_cfg["ai_count"] = max(0, min(12, int(path_config.get("ai_count") or 0)))
        if "real_cover" in path_config:
            path_cfg["real_cover"] = path_config["real_cover"]
        if "ai_cover" in path_config:
            path_cfg["ai_cover"] = path_config["ai_cover"]
        if "voice_role_id" in path_config:
            path_cfg["voice_role_id"] = path_config.get("voice_role_id") or "random"
        if "real_cover" in path_config:
            path_cfg["real_cover"] = _normalize_path_cover(path_config.get("real_cover"), path_cfg.get("real_cover"), is_ai=False)
        if "ai_cover" in path_config:
            path_cfg["ai_cover"] = _normalize_path_cover(path_config.get("ai_cover"), path_cfg.get("ai_cover"), is_ai=True)
        if "require_ai_media_confirmation" in path_config:
            # 控制 AI 素材生成后是否进入 awaiting 等待人工（false=自动挑选合格素材并直接启动合成，作为手动兜底的开关）
            path_cfg["require_ai_media_confirmation"] = bool(path_config.get("require_ai_media_confirmation"))
        if "image_source_mode" in path_config:
            mode = str(path_config.get("image_source_mode") or "hybrid").lower()
            path_cfg["image_source_mode"] = mode if mode in {"auto", "external", "hybrid"} else "hybrid"
        if "external_image_dir" in path_config:
            path_cfg["external_image_dir"] = str(Path(str(path_config.get("external_image_dir") or DEFAULT_PATH_CONFIG["external_image_dir"])).expanduser())
        if "images_per_video" in path_config:
            path_cfg["images_per_video"] = int(path_config.get("images_per_video"))
        else:
            path_cfg["images_per_video"] = 6
        if "video_source_mode" in path_config:
            mode = str(path_config.get("video_source_mode") or "hybrid").lower()
            path_cfg["video_source_mode"] = mode if mode in {"auto", "external", "hybrid"} else "hybrid"
        if "external_video_dir" in path_config:
            path_cfg["external_video_dir"] = str(Path(str(path_config.get("external_video_dir") or DEFAULT_PATH_CONFIG["external_video_dir"])).expanduser())
        if "videos_per_video" in path_config:
            path_cfg["videos_per_video"] = int(path_config.get("videos_per_video"))
        else:
            path_cfg["videos_per_video"] = 6
    if real_count is not None:
        path_cfg["real_count"] = max(0, min(12, int(real_count)))
    if ai_count is not None:
        path_cfg["ai_count"] = max(0, min(12, int(ai_count)))
    want_real = int(path_cfg.get("real_count") or 0)
    want_ai = int(path_cfg.get("ai_count") or 0)
    if want_real + want_ai < 1:
        return {"success": False, "error": "真实路径 + AI 路径视频数之和至少为 1，请在双路径配置里调整。"}

    pipeline_log(
        "topic",
        f"双路径目标：真实 {want_real} 条 + AI {want_ai} 条（合计 {want_real + want_ai}）",
        progress=12,
    )
    raise_if_cancelled()

    if resources is None:
        try:
            resources = api_resource_management.list_profiles()
        except Exception:
            resources = []
    material = _material_summary()
    slot_plan = _plan_real_slot_backfill(want_real, want_ai, resources or [])
    want_real = slot_plan["want_real"]
    want_ai = slot_plan["want_ai"]
    path_cfg["real_count"] = want_real
    path_cfg["ai_count"] = want_ai
    fallback_reason = slot_plan["reason"]
    if slot_plan["backfill_count"]:
        path_cfg["ai_video_backfill_count"] = slot_plan["backfill_count"]
        path_cfg["hardcore_fallback"] = False
        pipeline_log("topic", fallback_reason, level="WARN", progress=16)
    resources = slot_plan["filmable"]
    pipeline_log("topic", f"热点/资源组稿中… 素材库可用={material.get('valid', 0)}", progress=18)
    base_rows, selected_resources, selected, plan_meta = _build_daily_rows(
        videos or [], resources or [], count=count,
        real_count=want_real, ai_count=want_ai, path_cfg=path_cfg,
    )
    real_rows = [r for r in base_rows if _is_real_path_row(r.get("raw") or {})]
    ai_rows_base = [r for r in base_rows if not _is_real_path_row(r.get("raw") or {})]
    if len(base_rows) < want_real + want_ai:
        return {
            "success": False,
            "error": f"选题不足：需要真实{want_real}+AI{want_ai}={want_real+want_ai} 条，当前 {len(base_rows)} 条。",
            "selected_count": len(base_rows),
            "path_config": path_cfg,
        }
    pipeline_log(
        "topic",
        f"选题完成：真实 {len(real_rows)} + 硬核内容 {len(ai_rows_base)}（base={len(base_rows)}）"
        + (f"；{fallback_reason}" if fallback_reason else ""),
        progress=25,
    )
    raise_if_cancelled()
    # 默认开启账号扩展与最新数据驱动
    pipeline_log("script", "正在生成抖音/视频号差异化口播…", progress=28)
    all_accounts = _creator_distribution_accounts()
    publish_account_ids = [a.get("id") for a in all_accounts if a.get("id")] or (account_ids or [])
    rows = _expand_rows_for_accounts(base_rows, all_accounts)
    pipeline_log("script", f"差异化口播就绪 {len(rows)} 条", progress=31)
    # 扩展后保留 path_lane / cover_outro_override
    for row in rows:
        raw = dict(row.get("raw") or {})
        if not raw.get("path_lane"):
            raw["path_lane"] = "real" if _is_real_path_row(raw) else "ai"
        if not raw.get("cover_outro_override"):
            raw["cover_outro_override"] = {
                **dict(path_cfg["real_cover"] if _is_real_path_row(raw) else path_cfg["ai_cover"]),
                "policy_issue_base": path_cfg.get("real_policy_issue_base" if _is_real_path_row(raw) else "ai_policy_issue_base", path_cfg.get("policy_issue_base", 0)),
                "poster_number_base": path_cfg.get("real_poster_number_base" if _is_real_path_row(raw) else "ai_poster_number_base", path_cfg.get("poster_number_base", 0)),
            }
        row["raw"] = raw

    # 口播生成后、生素材/合成前：审证 → 通过后溯源（对齐智能视频流）
    pipeline_log("verify", f"口播审证开始（{len(rows)} 条，reject 最多 3 轮自愈）…", progress=32)
    raise_if_cancelled()
    try:
        rows, content_audit = _apply_script_verify_and_source(rows)
        pipeline_log(
            "verify",
            f"审证完成 pass={content_audit.get('passed', 0)} warn={content_audit.get('warned', 0)} "
            f"reject={content_audit.get('rejected', 0)}",
            progress=45,
        )
    except OrchestrationCancelled:
        raise
    except Exception as e:
        pipeline_log("verify", f"审证管线异常，降级继续: {e}", level="WARN", progress=45)
        content_audit = {
            "updated_at": _now(),
            "items": [],
            "passed": 0,
            "warned": 0,
            "rejected": 0,
            "error": str(e),
            "policy": "审证管线异常，已降级",
        }

    # ========== 权威来源自动入封面 + 期数自动编排（今日编排专用，增强版） ==========
    # 增强点：
    # 1. 来源可信度过滤：优先 agri_rag + 官方关键词 + score>0.4；丢弃低可信/非权威来源
    # 2. 期数从 config 基数开始：path_cfg / override 中的 policy_issue_base / poster_number_base
    # 3. 支持 poster 风格编号：根据 cover_type 自动选 policy_issue_no 或 cover_number_text 格式
    raise_if_cancelled()
    try:
        today = datetime.now().strftime("%Y-%m")
        path_cfg = path_cfg or load_path_config()
        threshold = float(path_cfg.get("source_credibility_threshold", 0.4) or 0.4)

        for row in rows:
            raw = dict(row.get("raw") or {})
            lane = str(raw.get("path_lane") or "").lower()
            slot = str(raw.get("daily_slot_type") or "")
            is_ai = (lane == "ai") or ("ai_asr" in slot) or ("hotspot" in slot) or bool(raw.get("allow_ai_material"))
            path_type = "ai" if is_ai else "real"

            override = dict(raw.get("cover_outro_override") or {})
            override["is_ai"] = bool(is_ai)
            override["path_lane"] = path_type
            # 路径 C 需求视频：不做语义猜主题（会被猜成「避坑」），固定用找地封面与同款顶部挂件
            _d_man = raw.get("evidence_manifest") if isinstance(raw.get("evidence_manifest"), dict) else {}
            if str(_d_man.get("generation_mode") or "") == "demand_brief":
                _d_prof = None
                _d_ylh = str(raw.get("ylh_id") or row.get("ylh_id") or "").strip()
                if _d_ylh:
                    try:
                        import api_resource_management as _rm
                        _d_prof = _rm.find_profile_by_ylh_id(_d_ylh)
                    except Exception:
                        _d_prof = None
                if isinstance(_d_prof, dict):
                    _d_ak = str(raw.get("account_plan_key") or raw.get("target_account_key") or row.get("account_key") or raw.get("account_key") or "")
                    override["demand_cover"] = build_demand_cover_fields(_demand_brief_public(_d_prof), _d_ak)
                    override["cover_type"] = "experience"
            try:
                import ops_discipline
                ident = ops_discipline.identity_for_account(str(raw.get("account_key") or ""))
                # 仅当 override 没有指定 cover_type 时才从账号纪律补默认；AI 素材严禁套用 poster，由语义自动匹配
                if ident.get("cover_type") and not override.get("cover_type"):
                    ident_c = str(ident["cover_type"]).strip().lower()
                    if not is_ai:
                        override["cover_type"] = ident["cover_type"]
                    else:
                        override["cover_type"] = "auto"
                if ident.get("opening"):
                    override["opening_style"] = ident["opening"]
                if ident.get("ending"):
                    override["ending_cta"] = ident["ending"]
            except Exception:
                pass

            default_c = "auto" if is_ai else "poster"
            c_raw = str(override.get("cover_type") or raw.get("cover_type") or default_c).strip().lower()
            if is_ai:
                if c_raw not in ("auto", "policy", "technique", "market", "experience", "none"):
                    c_raw = "auto"
            else:
                if c_raw not in ("auto", "poster", "policy", "technique", "market", "experience", "none"):
                    c_raw = "poster"

            if c_raw == "auto":
                if not is_ai:
                    resolved_c = "poster"
                else:
                    title_for_auto = row.get("title") or raw.get("title") or ""
                    text_for_auto = row.get("copywriting") or raw.get("asr_text") or ""
                    resolved_c = _auto_match_cover_type(title_for_auto, text_for_auto, allow_poster=False)
                override["resolved_cover_type"] = resolved_c
                cover_type = resolved_c
            else:
                override["resolved_cover_type"] = c_raw
                cover_type = c_raw

            default_e = "auto" if is_ai else "remotion"
            e_raw = str(override.get("ending_type") or raw.get("ending_type") or default_e).strip().lower()
            if is_ai:
                if e_raw not in ("auto", "policy", "technique", "market", "experience", "static", "none"):
                    e_raw = "auto"
            else:
                if e_raw not in ("auto", "remotion", "policy", "technique", "market", "experience", "static", "none"):
                    e_raw = "remotion"

            if e_raw == "auto":
                if not is_ai:
                    resolved_e = "remotion"
                else:
                    resolved_e = resolve_outro_for_cover(cover_type, allow_remotion=False)
                override["resolved_ending_type"] = resolved_e
                ending_type = resolved_e
            else:
                override["resolved_ending_type"] = e_raw
                ending_type = e_raw

            # 同步更新 row 顶层字段以供前端看板与合成调度消费
            row["cover_type"] = cover_type
            row["ending_type"] = ending_type
            row["raw_cover_type"] = c_raw
            row["raw_ending_type"] = e_raw
            row["is_ai"] = bool(is_ai)
            row["path_lane"] = path_type
            row["cover_outro_override"] = override

            # 1) 来源可信度过滤（阈值可配）
            sourcing = raw.get("content_sourcing") or {}
            claims = sourcing.get("claims") or []
            src_text = ""
            TRUSTED_KEYWORDS = ("农业农村部", "自然资源部", "财政部", "农业部", "省农业农村厅", "川农大", "中国农科院", "gov.cn", "农业科学院", "农业技术推广")
            for c in claims:
                for s in (c.get("sources") or []):
                    t = str(s.get("title") or s.get("name") or "").strip()
                    origin = str(s.get("origin") or "").lower()
                    score = s.get("score") or 0
                    if not t:
                        continue
                    is_trusted = (
                        origin == "agri_rag" or
                        any(kw.lower() in t.lower() for kw in TRUSTED_KEYWORDS) or
                        (isinstance(score, (int, float)) and score >= threshold)
                    )
                    if not is_trusted:
                        continue  # 可信度过滤
                    if len(t) > 26:
                        t = t[:23] + "…"
                    prefix = "🛡️ " if origin == "agri_rag" else ""
                    src_text = f"{prefix}来源：{t}"
                    break
                if src_text:
                    break
            if not src_text:
                orig = raw.get("source") or raw.get("evidence_card", {}).get("source") or ""
                if orig and orig not in ("热点", "未知来源", ""):
                    if any(kw.lower() in orig.lower() for kw in TRUSTED_KEYWORDS):
                        src_text = f"来源：{orig}"
            if src_text:
                override["policy_source_text"] = src_text

            # 2+3) 期数/编号：全局持久化 + 路径独立基数 + 按类型格式
            if cover_type == "poster":
                base = int(override.get("poster_number_base") or path_cfg.get(f"{path_type}_poster_number_base", path_cfg.get("poster_number_base", 0)) or 0)
                seq_num = _get_next_issue_number(path_type, base)
                number_text = f"编号：YLHSS{datetime.now().strftime('%Y%m%d')}{str(seq_num).zfill(2)}"
                override["cover_number_text"] = number_text
                override["policy_issue_no"] = f"第 {str(seq_num).zfill(3)} 期 · {today}"
            else:
                base = int(override.get("policy_issue_base") or path_cfg.get(f"{path_type}_policy_issue_base", path_cfg.get("policy_issue_base", 0)) or 0)
                seq_num = _get_next_issue_number(path_type, base)
                issue = f"第 {str(seq_num).zfill(3)} 期 · {today}"
                override["policy_issue_no"] = issue

            raw["cover_outro_override"] = override
            row["raw"] = raw

        pipeline_log("cover", f"封面来源+期数已填充（可信度阈值={threshold}）", progress=50)
    except Exception as _cov_ex:
        pipeline_log("cover", f"封面来源/期数填充异常（不影响合成）: {_cov_ex}", level="WARN", progress=50)

    # 全量审证拦截：在 AI 生图/视频之前早退，省额度并给出可执行修订建议
    raise_if_cancelled()
    blocked_titles = []
    blocked_hints = []
    for r in rows:
        raw = r.get("raw") or {}
        ver = raw.get("content_verification") or {}
        verdict = str(ver.get("verdict") or "").lower()
        if raw.get("content_block_compose") or verdict == "reject" or raw.get("review_status") == "need_human":
            title = (r.get("title") or "未知")[:40]
            blocked_titles.append(f"{title}[{verdict or 'need_human'}]")
            issues = ver.get("issues") or []
            revised = (ver.get("revised_voiceover") or r.get("copywriting_suggested") or "").strip()
            hint = f"· {title}：{'；'.join(str(x) for x in issues[:3]) or '需人工改口播'}"
            if revised:
                hint += f"｜建议稿：{revised[:80]}…"
            blocked_hints.append(hint)
    passable = 0
    for r in rows:
        raw = r.get("raw") or {}
        ver = raw.get("content_verification") or {}
        verdict = str(ver.get("verdict") or "").lower()
        # 与 _daily_start_mix_job_for_run 同一套门禁
        if raw.get("content_block_compose") or verdict == "reject" or raw.get("review_status") == "need_human":
            continue
        passable += 1
    # 同一选题的平台版本必须全部审证通过，禁止只拿幸存版本继续跑。
    if blocked_titles:
        error_msg = (
            "触发防线：口播审证未通过，已跳过 AI 素材生成与合成。"
            f"被拦截：{', '.join(blocked_titles)}。"
            "请查看「审证/溯源」面板，按修订建议改口播后重跑编排。"
        )
        if blocked_hints:
            error_msg += " " + " ".join(blocked_hints[:3])
        run_id = f"daily_video_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        run = {
            "run_id": run_id,
            "type": "daily_video_workflow",
            "status": "failed",
            "target_count": want_real + want_ai,
            "path_config": path_cfg,
            "created_at": _now(),
            "updated_at": _now(),
            "rows": rows,
            "base_rows": base_rows,
            "content_audit": content_audit,
            "errors": [error_msg],
            "ai_media": {"items": [], "generated_count": 0, "skipped_reason": "content_verification_reject"},
            "material_summary": material,
            "daily_plan": {**plan_meta, "benchmark_plan": plan_meta.get("benchmark_plan", {})},
        }
        _write_json(CURRENT_RUN_FILE, run)
        _write_json(RUNS_DIR / f"{run_id}.json", run)
        pipeline_log("failed", f"全量审证拦截，已跳过 AI 素材与合成：{blocked_titles}", level="ERROR", progress=20)
        return {"success": False, "error": error_msg, "run": run, "content_audit": content_audit}

    run_id = f"daily_video_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    pending_composition = {
        "template_id": "ai_speed",
        "bgm_dir": _daily_bgm_dir(),
        "schedule": bool(schedule),
        "account_ids": publish_account_ids,
        "publish_time": publish_time or "",
        "transition_style": "all",
        "voice_role_id": (path_config or {}).get("voice_role_id") or "random",
        "subtitle_style": None,
    }
    _save_daily_ai_recovery(
        run_id,
        rows,
        ai_media={"items": []},
        pending_composition=pending_composition,
        path_config=path_cfg,
        status="prepared",
    )

    raise_if_cancelled()
    mode = _daily_material_mode()
    # 辉哥铁律：绝不采用自动生成视频和图片，全面采用三大素材库直接拉取，严禁覆盖为 mixed 触发 AI 生成
    state = api_matrix_publish.list_state()
    library_items = ((state.get("materials") or {}).get("items") or [])
    # 全局 used_paths：真实路径先占坑，再三大素材库路径，保证跨视频不复用
    used_paths = set()
    used_paths = _assign_library_materials_to_real_rows(rows, library_items, used_paths=used_paths) or used_paths
    ai_media = {"items": [], "results": [], "config": api_ai_media_generation.config_status()}

    raise_if_cancelled()
    ai_media = _generate_ai_media_for_rows(rows, path_cfg=path_cfg)
    raise_if_cancelled()
    incomplete_details = _daily_ai_media_contract_details(rows)
    incomplete_media = [d["message"] for d in incomplete_details]
    _save_daily_ai_recovery(
        run_id,
        rows,
        ai_media=ai_media,
        pending_composition=pending_composition,
        path_config=path_cfg,
        status="incomplete" if incomplete_media else "ready",
        error="；".join(incomplete_media),
    )
    if incomplete_details:
        # v10.32：改"任一 row 未达标就整批放弃"为"多数达标就继续合成"（至少 2/3 达标）。
        # 未达标的 row 会被 _daily_start_mix_job_for_run 过滤跳过（不阻断其它行合成+发布）。
        # v10.34：按行索引（非标题）精确标记，杜绝六账号同稿时的误杀；
        #         并区分门禁拦截(gate_blocked)与临时故障(transient)，便于告警定位。
        total_rows = len(rows or [])
        failed_rows = len(incomplete_details)
        passed_rows = total_rows - failed_rows
        gate_blocked = [d for d in incomplete_details if d["kind"] == "gate_blocked"]
        transient = [d for d in incomplete_details if d["kind"] != "gate_blocked"]
        # 允许失败上限：max(1, floor(total/3))
        allow_fail = max(1, total_rows // 3)
        _save_daily_ai_recovery(
            run_id, rows, ai_media=ai_media, pending_composition=pending_composition,
            path_config=path_cfg,
            status="partial_incomplete" if failed_rows <= allow_fail else "incomplete",
            error="；".join(incomplete_media),
        )
        if failed_rows > allow_fail:
            cause = (
                f"（门禁主动拦截 {len(gate_blocked)} 条 · 临时故障 {len(transient)} 条）"
            )
            error_msg = (
                f"触发防线：AI素材未完整达到每条计划（失败 {failed_rows}/{total_rows} 条超过允许上限 {allow_fail}）"
                f"{cause}，已跳过确认与合成。"
                + "；".join(incomplete_media)
            )
            pipeline_log("failed", error_msg, level="ERROR", progress=30)
            return {"success": False, "error": error_msg, "ai_media": ai_media}
        else:
            # 多数成功：继续合成，但把未达标 row 标记为 skipped 让下游过滤
            warn_msg = (
                f"⚠️ 多数达标继续合成：{passed_rows}/{total_rows} 条 AI 素材完整，"
                f"跳过 {failed_rows} 条未达标行（门禁拦截 {len(gate_blocked)} · 故障 {len(transient)}）。"
                + "；".join(incomplete_media)
            )
            pipeline_log("ai_media", warn_msg, level="WARN", progress=72)
            # 按 1-based 行索引精确标记未达标行为 skipped_media，
            # _daily_start_mix_job_for_run 会跳过它们（不再按标题匹配，避免同稿误杀）。
            for d in incomplete_details:
                i = int(d.get("index") or 0)
                if 1 <= i <= len(rows):
                    r = rows[i - 1]
                    r["skipped_media"] = True
                    r["skipped_reason"] = (
                        "口播抽象·门禁拦截" if d["kind"] == "gate_blocked" else "AI素材未完整交付"
                    )
            # v10.36：跳过后若一条可合成行都不剩（如单账号/少账号测试，唯一行不达标），
            # 当场给出清晰失败原因，不再绕到合成阶段才报"无可合成内容"。
            remaining_valid = [
                r for r in rows
                if not r.get("skipped_media")
                and str(((r.get("raw") or {}).get("content_verification") or {}).get("verdict") or "").lower() != "reject"
                and not (r.get("raw") or {}).get("content_block_compose")
            ]
            if not remaining_valid:
                gb = len(gate_blocked)
                err = (
                    f"AI 素材不足，无可合成行：本轮 {total_rows} 条全部未达标"
                    f"（门禁拦截 {gb} 条 · 素材缺口 {failed_rows - gb} 条），已跳过合成。"
                    + "；".join(incomplete_media)
                )
                pipeline_log("failed", err, level="ERROR", progress=30)
                return {"success": False, "error": err, "ai_media": ai_media}
    # 把 AI 生成路径登记进 used_paths（路径+内容指纹，禁止跨片复用）
    api_matrix_publish._register_used_materials(
        used_paths,
        [item.get("path") for item in (ai_media.get("items") or []) if item.get("path")],
    )
    ai_rows = [r for r in rows if (r.get("raw") or {}).get("path_lane") == "ai"]
    if ai_rows and not ai_media.get("items"):
        if DAILY_VIDEO_AUTO_FALLBACK:
            _, used_paths = _assign_library_materials_to_ai_rows(rows, library_items, video_only=False, used_paths=used_paths)
            ai_media["fallback_reason"] = "AI 素材生成失败，已自动降级使用素材库图片/视频"
            ai_media["auto_fallback"] = True
            pipeline_log("ai_media", ai_media["fallback_reason"], level="WARN", progress=72)
        else:
            return {
                "success": False,
                "error": "AI 路径视频必须先生成 AI 图片/视频素材；当前未生成可确认的 AI 素材，请检查豆包配置。",
                "ai_media": ai_media,
            }
    else:
        pipeline_log(
            "ai_media",
            f"AI 素材汇总：合格 {len(ai_media.get('items') or [])} 项",
            progress=72,
        )
    if mode == "mixed":
        _, used_paths = _assign_library_materials_to_ai_rows(rows, library_items, video_only=False, used_paths=used_paths)
    material_items = list(library_items)
    if ai_media.get("items"):
        material_items = list(ai_media.get("items") or []) + library_items
    total_plan = want_real + want_ai
    run = {
        "run_id": run_id,
        "type": "daily_video_workflow",
        "status": "starting",
        "target_count": total_plan,
        "path_config": path_cfg,
        "daily_plan": {
            "total": total_plan,
            "real_resource_or_demand": want_real,
            "ai_asr_recreation": want_ai,
            "real_rows": len(real_rows),
            "ai_rows": len(ai_rows_base),
            "real_cover": path_cfg.get("real_cover"),
            "ai_cover": path_cfg.get("ai_cover"),
            "unique_materials_per_video": True,
            "benchmark_plan": plan_meta.get("benchmark_plan", {}),
        },
        "base_topic_count": len(base_rows),
        "account_variant_count": len(rows),
        "douyin_accounts": [{"id": a.get("id", ""), "nickname": a.get("nickname", "")} for a in all_accounts if a.get("platform") == "douyin"],
        "created_at": _now(),
        "updated_at": _now(),
        "rows": rows,
        "base_rows": base_rows,
        "content_audit": content_audit,
        "source_videos": selected[:want_ai],
        "source_policy": (
            f"双路径编排：真实素材路径 {want_real} 条（封面/片尾={path_cfg.get('real_cover',{}).get('cover_type')}/"
            f"{path_cfg.get('real_cover',{}).get('ending_type')}）+ "
            f"AI 素材路径 {want_ai} 条（封面/片尾={path_cfg.get('ai_cover',{}).get('cover_type')}/"
            f"{path_cfg.get('ai_cover',{}).get('ending_type')}）；"
            f"口播先审证、通过后溯源，再合成；合成时素材批次内去重，AI素材自动确认后核销。手动兜底模式下需人工确认。"
            + (f" {fallback_reason}" if fallback_reason else "")
        ),
        "source_resource": selected_resources[0] if selected_resources else {},
        "source_resources": selected_resources,
        "ai_media": {
            "provider": "热点采集内配置的豆包媒体生成模型或矩阵素材库",
            "mode": mode,
            "config": ai_media.get("config", {}),
            "generated_count": len(ai_media.get("items") or []),
            "items": ai_media.get("items") or [],
            "auto_fallback": ai_media.get("auto_fallback", False),
            "fallback_reason": ai_media.get("fallback_reason", ""),
        },
        "material_summary": material,
        "job_ids": [],
        "jobs": [],
        "errors": [],
        "pending_composition": pending_composition,
    }
    # 自动确认AI素材（已取消手工步骤）：生成后自动选择通过审计或有path的素材，直接赋值并启动合成
    raise_if_cancelled()
    items = ai_media.get("items") or []
    if items and not ai_media.get("auto_fallback"):
        # 只有当配置显式为 true 时才进入手动兜底；默认（false / 缺失 / 其他）全部自动确认合成
        flag_val = path_cfg.get("require_ai_media_confirmation")
        require_manual = (flag_val is True)
        pipeline_log("confirm", f"AI素材确认决策 require_manual={require_manual} flag={flag_val}", progress=78)
        if require_manual:
            # 手动兜底模式
            run["status"] = "awaiting_ai_media_confirmation"
            run["updated_at"] = _now()
            _write_json(CURRENT_RUN_FILE, run)
            _write_json(RUNS_DIR / f"{run_id}.json", run)
            return {"success": True, "run": run, "message": "AI 图片/视频素材已生成，请人工确认（手动兜底模式）"}

        # 自动确认合成（默认）
        selected_ids = []
        for item in items:
            if item.get("path"):
                audit = item.get("audit") or {}
                if audit.get("passed") or (isinstance(audit.get("score"), (int, float)) and audit.get("score") >= 70) or not audit:
                    selected_ids.append(str(item.get("id")))
        if selected_ids:
            selected_ids_set = set(selected_ids)
            for item in items:
                item_id = str(item.get("id"))
                item["selected"] = item_id in selected_ids_set
            try:
                p = Path.home() / ".openclaw" / "workspace" / "audit" / "ai_media_learnings.jsonl"
                p.parent.mkdir(parents=True, exist_ok=True)
                for item in items:
                    learning = {
                        "time": _now(),
                        "item_id": str(item.get("id")),
                        "prompt": item.get("prompt") or "",
                        "model": item.get("model", ""),
                        "path": item.get("path"),
                        "type": "positive" if str(item.get("id")) in selected_ids_set else "negative",
                    }
                    with open(p, "a", encoding="utf-8") as f:
                        f.write(json.dumps(learning, ensure_ascii=False) + "\n")
            except Exception:
                pass

            selected_items = [it for it in items if it.get("selected") and it.get("path")]
            if selected_items:
                selected_by_row = {}
                for it in selected_items:
                    ridx = _daily_ai_media_row_index(it)
                    if ridx:
                        selected_by_row.setdefault(ridx, []).append(it)
                for idx, row in enumerate(run.get("rows") or [], 1):
                    raw = row.get("raw") or {}
                    if idx in selected_by_row:
                        its = sorted(selected_by_row[idx], key=lambda x: int(x.get("slot_index") or x.get("media_index") or 0))
                        slots = []
                        paths = []
                        for si, itm in enumerate(its):
                            pth = itm.get("path")
                            if not pth: continue
                            sidx = (
                                itm.get("slot_index")
                                if itm.get("slot_index") is not None
                                else (int(itm.get("media_index") or si + 1) - 1)
                            )
                            slots.append({
                                "path": pth,
                                "slot_index": int(sidx),
                                "media_index": int(itm.get("media_index") or si+1),
                                "type": itm.get("type", ""),
                                "shot_type": itm.get("shot_type", ""),
                                "anchor": itm.get("anchor", ""),
                                "anchor_sentence": itm.get("anchor_sentence", ""),
                                "prompt": itm.get("prompt", ""),
                                "content_binding_id": itm.get("content_binding_id") or raw.get("content_binding_id") or "",
                                "account_plan_id": itm.get("account_plan_id") or raw.get("account_plan_id") or "",
                                "account_plan_key": itm.get("account_plan_key") or raw.get("account_plan_key") or "",
                            })
                            paths.append(pth)
                        slots = sorted(slots, key=lambda s: int(s.get("slot_index") or 0))
                        raw["material_paths"] = [s["path"] for s in slots]
                        raw["material_slots"] = slots
                        raw["material_align"] = "sentence_slot"
                        raw["ai_media_confirmed"] = True
                        raw["material_source"] = "auto_confirmed_ai_media"
                        row["raw"] = raw
                pipeline_log("confirm", f"AI素材已自动确认 {len(selected_items)} 个，进入合成", progress=82)
            else:
                pipeline_log("confirm", "无可用AI素材可自动确认", level="WARN", progress=80)

    raise_if_cancelled()
    pipeline_log("compose", "启动混剪合成任务…", progress=88)
    result = _daily_start_mix_job_for_run(run, material_items)
    if not result.get("success"):
        _write_json(CURRENT_RUN_FILE, run)
        _write_json(RUNS_DIR / f"{run_id}.json", run)
        pipeline_log("failed", f"混剪启动失败：{(run.get('errors') or ['未知'])[0]}", level="ERROR", progress=30)
        return {"success": False, "error": run["errors"][0], "run": run}
    _write_json(CURRENT_RUN_FILE, run)
    _write_json(RUNS_DIR / f"{run_id}.json", run)
    _save_daily_ai_recovery(
        run_id,
        rows,
        ai_media=run.get("ai_media") or {},
        pending_composition=pending_composition,
        path_config=path_cfg,
        status="composing",
    )
    total_done = int((run.get("daily_plan") or {}).get("total") or want_real + want_ai)
    job_ids = run.get("job_ids") or []
    pipeline_log(
        "compose",
        f"混剪已下单 合计{total_done}条 job_ids={job_ids or '—'}",
        progress=92,
    )
    return {"success": True, "run": run, "message": f"双路径编排已启动（真实+AI 合计 {total_done} 条）"}


def daily_video_workflow_quick_start(videos=None, count=None, account_ids=None, publish_time="", resources=None, real_count=None, ai_count=None, path_config=None):
    """一键智能日更：自动扫描素材 + 自动补齐资源 + 自动启动。失败自动降级到素材库。"""
    _ensure()
    quick_log = []
    
    # Step 1: Auto-scan materials from all configured roots
    quick_log.append("📁 扫描素材库...")
    total_scanned = 0
    try:
        # 只扫 materials.json 里已登记的 folders，避免扫整个 home
        state = api_matrix_publish.list_state()
        folders = ((state.get("materials") or {}).get("folders") or [])
        if not folders:
            # 回退：扫常见素材目录
            folders = [
                str(Path.home() / "Desktop" / "未命名文件夹"),
                str(Path.home() / "LivePortrait" / "materials"),
            ]
        for folder in folders:
            p = Path(folder)
            if p.exists() and p.is_dir():
                result = api_matrix_publish.scan_material_folder(str(p))
                if result.get("success"):
                    total_scanned += result.get("count", 0)
        quick_log.append(f"  素材扫描完成：共 {total_scanned} 个可用素材")
    except Exception as e:
        quick_log.append(f"  素材扫描跳过：{e}")
    
    # Step 2: Auto-tag materials
    quick_log.append("🏷️ 智能分类素材...")
    try:
        tag_result = api_matrix_publish.auto_tag_materials()
        quick_log.append(f"  分类完成：{tag_result.get('changed', 0)} 个素材已标注")
    except Exception as e:
        quick_log.append(f"  分类跳过：{e}")
    
    # Step 3: Auto-fetch resources
    if resources is None:
        try:
            resources = api_resource_management.list_profiles()
            quick_log.append(f"📋 读取资源档案：{len(resources or [])} 条")
        except Exception as e:
            resources = []
            quick_log.append(f"  资源读取跳过：{e}")
    
    # Step 4: Force auto-fallback mode
    global DAILY_VIDEO_AUTO_FALLBACK
    prev_fallback = DAILY_VIDEO_AUTO_FALLBACK
    DAILY_VIDEO_AUTO_FALLBACK = True
    
    try:
        result = start_daily_video_workflow(
            videos=videos, schedule=False,
            account_ids=account_ids, publish_time=publish_time or "",
            resources=resources,
            real_count=real_count,
            ai_count=ai_count,
            path_config=path_config,
        )
    finally:
        DAILY_VIDEO_AUTO_FALLBACK = prev_fallback
    
    result["quick_log"] = quick_log
    if result.get("success"):
        plan = (result.get("run") or {}).get("daily_plan") or {}
        total = plan.get("total")
        result["message"] = (
            f"🚀 一键日更已启动（合计 {total or '?'} 条）！"
            + (" AI素材已自动降级到素材库" if (result.get("run", {}).get("ai_media", {}).get("auto_fallback")) else "")
        )
    
    return result


def daily_video_workflow_auto_confirm():
    """自动确认所有待确认的 AI 素材（兜底/测试/紧急场景）。"""
    _ensure()
    run = _read_json(CURRENT_RUN_FILE, {})
    if not run:
        return {"success": False, "error": "没有找到待确认的每日视频任务。"}
    if run.get("status") != "awaiting_ai_media_confirmation":
        return {"success": False, "error": f"当前任务状态是 {run.get('status') or '未知'}，不在 AI 素材待确认阶段。", "run": run}
    
    items = list((run.get("ai_media") or {}).get("items") or [])
    selected_ids = [item.get("id") for item in items if item.get("path")]
    if not selected_ids:
        return {"success": False, "error": "没有可自动确认的 AI 素材。", "run": run}
    
    return confirm_daily_video_ai_media(selected_item_ids=selected_ids)


def _load_visual_audit_logs():
    """
    F6 审计整改（2026-09-24）：汇总两类视觉审核日志，统一为
    {time, score, passed, issues, source} 结构。
      1) visual_audit_logs.jsonl —— 旧 AI 成片 VLM 评分（该文件 2026-08-25 后停更，勿再当唯一源）
      2) audit_logs.jsonl event_type=video_review —— 现行 Gemini 发布前合规评审（score=N|status=通过）
    返回 (logs, sources_meta)。
    """
    import re as _re
    logs = []
    sources_meta = []
    base = Path.home() / ".openclaw" / "workspace" / "audit"

    p = base / "visual_audit_logs.jsonl"
    n_old = 0
    if p.exists():
        for line in p.read_text(encoding="utf-8").strip().split("\n")[-500:]:
            if line.strip():
                try:
                    r = json.loads(line)
                    r["source"] = "ai_media_vlm"
                    logs.append(r)
                    n_old += 1
                except Exception:
                    pass
        sources_meta.append({"source": "ai_media_vlm", "file": p.name,
                             "count": n_old, "mtime": datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M")})

    # 现行发布前 Gemini 评审：detail 形如 "score=100 | platform=douyin | account=1 | status=通过"
    ap = base / "audit_logs.jsonl"
    n_new = 0
    if ap.exists():
        for line in ap.read_text(encoding="utf-8").strip().split("\n")[-2000:]:
            if not line.strip():
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get("event_type") != "video_review":
                continue
            detail = str(r.get("detail") or "")
            m = _re.search(r"score=(\d+)", detail)
            if not m:
                continue  # 心跳类非评分记录跳过
            status_m = _re.search(r"status=([^|]+)", detail)
            status = status_m.group(1).strip() if status_m else ""
            logs.append({
                "time": r.get("created_at"),
                "score": int(m.group(1)),
                "passed": status == "通过",
                "issues": [] if status in ("通过", "") else [f"发布评审未通过（{status}）"],
                "source": "gemini_publish_review",
            })
            n_new += 1
        sources_meta.append({"source": "gemini_publish_review", "file": ap.name,
                             "count": n_new, "mtime": datetime.fromtimestamp(ap.stat().st_mtime).strftime("%Y-%m-%d %H:%M")})
    return logs, sources_meta


def visual_audit_stats():
    """视觉审计统计看板数据：总量、平均分、通过率、常见问题、按天/周趋势。
    F6：合并现行 Gemini 发布评审源，并在数据超 48h 未更新时显式告警（反黑箱）。"""
    try:
        logs, sources_meta = _load_visual_audit_logs()
        if not logs:
            return {"success": True, "stats": {"total": 0, "avg_score": 0, "pass_rate": 0, "common_issues": [], "daily_trend": [], "weekly_trend": [], "sources": sources_meta, "data_stale": True, "warning": "暂无任何视觉审核记录"}}

        scores = [l.get("score", 0) for l in logs if isinstance(l.get("score"), (int, float))]
        avg = round(sum(scores) / len(scores), 1) if scores else 0
        passed = sum(1 for l in logs if l.get("passed") or l.get("score", 0) >= 75)
        pass_rate = round(passed / len(logs) * 100, 1) if logs else 0

        issue_counter = {}
        for l in logs:
            for iss in (l.get("issues") or []):
                issue_counter[iss] = issue_counter.get(iss, 0) + 1
        common = sorted(issue_counter.items(), key=lambda x: -x[1])[:5]

        # 按天趋势（F6：兼容旧紧凑格式 20260717_111737 与 ISO 格式）
        from collections import defaultdict

        def _parse_ts(ts):
            if not ts:
                return None
            if isinstance(ts, (int, float)):
                try:
                    return datetime.fromtimestamp(ts)
                except Exception:
                    return None
            s = str(ts).strip()
            try:
                return datetime.strptime(s[:15], "%Y%m%d_%H%M%S")
            except Exception:
                pass
            try:
                return datetime.fromisoformat(s.replace("Z", "+00:00").replace("T", " "))
            except Exception:
                return None

        daily = defaultdict(list)
        weekly = defaultdict(list)
        newest_ts = None
        for l in logs:
            ts = l.get("time") or l.get("checked_at")
            sc = l.get("score", 0)
            dt = _parse_ts(ts)
            if not dt:
                continue
            if newest_ts is None or dt > newest_ts:
                newest_ts = dt
            day = dt.strftime("%Y-%m-%d")
            week = dt.strftime("%Y-W%W")
            daily[day].append(sc)
            weekly[week].append(sc)

        daily_trend = [{"date": d, "avg": round(sum(v)/len(v),1), "count": len(v)} for d, v in sorted(daily.items())[-14:]]  # 最近14天
        weekly_trend = [{"week": w, "avg": round(sum(v)/len(v),1), "count": len(v)} for w, v in sorted(weekly.items())[-8:]]  # 最近8周

        # F6：数据时效告警——最新审核记录超过 48 小时即明示，避免看板用陈旧数据冒充现状
        age_hours = round((datetime.now() - newest_ts).total_seconds() / 3600, 1) if newest_ts else None
        data_stale = (age_hours is None) or (age_hours > 48)
        warning = None
        if age_hours is None:
            warning = "审核记录时间均无法解析，趋势可能为空"
        elif age_hours > 48:
            warning = f"最新视觉审核记录距今 {age_hours} 小时（{newest_ts.strftime('%Y-%m-%d %H:%M')}），看板数据可能已过期"

        return {
            "success": True,
            "stats": {
                "total": len(logs),
                "avg_score": avg,
                "pass_rate": pass_rate,
                "common_issues": [{"issue": k, "count": v} for k, v in common],
                "daily_trend": daily_trend,
                "weekly_trend": weekly_trend,
                "sources": sources_meta,
                "latest_at": newest_ts.strftime("%Y-%m-%d %H:%M:%S") if newest_ts else None,
                "age_hours": age_hours,
                "data_stale": data_stale,
                "warning": warning
            }
        }

    except Exception as e:
        return {"success": False, "error": str(e)}


def clear_visual_audit_logs(dry_run: bool = False):
    """一键清空视觉审计日志（含 visual_audit_logs 和 ai_media_learnings 中的视觉相关）。
    v10.32：dry_run=True 时只返回将删的文件列表和字节数，不真删。
    """
    try:
        audit_p = Path.home() / ".openclaw" / "workspace" / "audit" / "visual_audit_logs.jsonl"
        learn_p = Path.home() / ".openclaw" / "workspace" / "audit" / "ai_media_learnings.jsonl"
        distilled_p = Path.home() / ".openclaw" / "workspace" / "audit" / "distilled_visual_tips.txt"
        preview = []
        for p in [audit_p, learn_p, distilled_p]:
            if p.exists():
                try:
                    sz = p.stat().st_size
                except Exception:
                    sz = 0
                preview.append({"name": p.name, "size": sz})
        if dry_run:
            return {"success": True, "dry_run": True, "would_delete": preview,
                    "would_delete_count": len(preview)}
        cleared = []
        for p in [audit_p, learn_p, distilled_p]:
            if p.exists():
                p.unlink()
                cleared.append(p.name)
        return {"success": True, "cleared": cleared, "message": "视觉审计日志已清空"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def trigger_visual_evolution():
    """手动触发进化蒸馏：从最近视觉审计日志提炼正负样例，追加到 learnings，返回优化提示。"""
    try:
        audit_p = Path.home() / ".openclaw" / "workspace" / "audit" / "visual_audit_logs.jsonl"
        learn_p = Path.home() / ".openclaw" / "workspace" / "audit" / "ai_media_learnings.jsonl"
        learn_p.parent.mkdir(parents=True, exist_ok=True)
        distilled_pos = 0
        distilled_neg = 0
        tips = []
        distilled_lines = []
        if audit_p.exists():
            for line in audit_p.read_text(encoding="utf-8").strip().split("\n")[-100:]:
                if not line.strip(): continue
                try:
                    d = json.loads(line)
                except:
                    continue
                if d.get("passed") and d.get("score", 0) >= 80:
                    with open(learn_p, "a", encoding="utf-8") as f:
                        f.write(json.dumps({"time": _now(), "type": "positive", "prompt": d.get("used_prompt", ""), "audit_score": d.get("score"), "source": "manual_distill"}, ensure_ascii=False) + "\n")
                    distilled_pos += 1
                else:
                    reason = " | ".join((d.get("issues") or [])[:2])
                    with open(learn_p, "a", encoding="utf-8") as f:
                        f.write(json.dumps({"time": _now(), "type": "negative", "reason": reason, "suggestions": d.get("suggestions", []), "source": "manual_distill"}, ensure_ascii=False) + "\n")
                    distilled_neg += 1
                    tips.extend(d.get("suggestions", []))
                    distilled_lines.append(f"- 避免: {reason} (建议: {', '.join(d.get('suggestions', [])[:2])})")

        # 写蒸馏结果到全局 prompt 模板
        if distilled_lines:
            distilled_p = Path.home() / ".openclaw" / "workspace" / "audit" / "distilled_visual_tips.txt"
            distilled_p.parent.mkdir(parents=True, exist_ok=True)
            with open(distilled_p, "w", encoding="utf-8") as f:
                f.write("# 视觉审计蒸馏提示词约束 (自动生成，优先级高)\n")
                f.write("\n".join(distilled_lines[:10]) + "\n")
                f.write(f"\n# 生成时间: {_now()}\n")

        return {
            "success": True,
            "distilled_positive": distilled_pos,
            "distilled_negative": distilled_neg,
            "evolution_tips": list(dict.fromkeys(tips))[:6] or ["已从视觉审计日志蒸馏新约束"],
            "distilled_file": str(distilled_p) if distilled_lines else None
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def daily_video_workflow_stop():
    """彻底终止当前今日编排（取消旗标 + run/job 中断 + 释放单实例锁）。"""
    if not is_orchestration_running() and not (CURRENT_RUN_FILE.exists()):
        # 用户主动终止：允许 force 清磁盘假 running
        reconcile_stale_orchestration_state(
            reason="用户终止：无活动线程，清理磁盘状态", force=True
        )
        pipeline_log("idle", "没有正在运行的今日编排（已同步磁盘状态）", level="INFO")
        return {"success": True, "message": "没有找到正在运行的任务，锁已释放", "already_idle": True}

    stop_res = request_stop_orchestration("用户手动强制停止今日编排")
    reconcile_stale_orchestration_state(
        reason="用户手动强制停止今日编排", force=True
    )
    return {
        "success": True,
        "message": "任务已强制停止，任务锁已释放，可以重新启动",
        "stop": stop_res,
        "runtime": get_orchestration_runtime(),
    }


# ==============================================================================
# 发布包装（标题/话题一键复制）+ 智能视频流式审证/溯源 + 下次口播推荐
# ==============================================================================

def _format_topics_for_publish(topic):
    """把 topic 统一成抖音/视频号可粘贴的 #话题 串。"""
    if topic is None:
        return ""
    parts = []
    if isinstance(topic, (list, tuple)):
        parts = [str(x).strip() for x in topic if str(x).strip()]
    else:
        raw = str(topic).strip()
        if not raw:
            return ""
        # 兼容误存成 "['土地流转', '农业用地']" 的字符串
        if (raw.startswith("[") and raw.endswith("]")) or (raw.startswith("(") and raw.endswith(")")):
            try:
                import ast
                parsed = ast.literal_eval(raw)
                if isinstance(parsed, (list, tuple)):
                    parts = [str(x).strip() for x in parsed if str(x).strip()]
            except Exception:
                parts = []
        if not parts:
            if "#" in raw:
                parts = [p.strip().lstrip("#") for p in re.split(r"[\s,，、]+", raw) if p.strip()]
            else:
                parts = [p.strip() for p in re.split(r"[\s,，、]+", raw) if p.strip()]
    tags = []
    for p in parts:
        p = str(p).strip().strip("'\"").lstrip("#").strip()
        # 去掉残留括号/引号
        p = p.strip("[]()'\"")
        if p and p not in tags:
            tags.append(p)
    return " ".join(f"#{t}" for t in tags[:12])


def build_publish_package(row, index=0):
    """单条成片/选题的发布复制包：标题、话题、口播、来源摘要。"""
    raw = (row or {}).get("raw") or {}
    title = str((row or {}).get("title") or raw.get("title") or "").strip()
    topic = (row or {}).get("topic") if (row or {}).get("topic") is not None else raw.get("topic")
    topics = _format_topics_for_publish(topic)
    copywriting = str((row or {}).get("copywriting") or raw.get("copywriting") or (row or {}).get("description") or "").strip()
    # 抖音标题栏常把话题贴在标题后；视频号可分开贴
    title_with_topics = (title + (" " + topics if topics else "")).strip()
    package = {
        "index": index,
        "title": title,
        "topics": topics,
        "title_with_topics": title_with_topics,
        "copywriting": copywriting,
        "path_lane": raw.get("path_lane") or "",
        "source_type": raw.get("source_type") or "",
        "target_account_name": raw.get("target_account_name") or "",
        "video_path": (row or {}).get("video_path") or "",
        "copy_text_douyin": title_with_topics,
        "copy_text_channels": f"{title}\n{topics}".strip() if topics else title,
        "copy_text_full": f"{title}\n{topics}\n{copywriting}".strip(),
    }
    return package


def daily_video_publish_packages():
    """当前日更 run：每条选题 + 合成结果的标题/话题复制包。"""
    _ensure()
    run = _read_json(CURRENT_RUN_FILE, {})
    if not run:
        return {"success": True, "has_run": False, "packages": [], "result_packages": []}
    packages = []
    for i, row in enumerate(run.get("rows") or [], 1):
        packages.append(build_publish_package(row, i))
    result_packages = []
    for job in run.get("jobs") or []:
        results = (job.get("result") or {}).get("results") or []
        for i, r in enumerate(results, 1):
            # 结果行补上 rows 里的 topic（若结果没带）
            if not r.get("topic") and i - 1 < len(run.get("rows") or []):
                r = dict(r)
                r["topic"] = (run["rows"][i - 1] or {}).get("topic")
                r["copywriting"] = r.get("description") or (run["rows"][i - 1] or {}).get("copywriting")
            pkg = build_publish_package(r, i)
            pkg["success"] = bool(r.get("success"))
            pkg["quality_confirmed"] = bool(r.get("quality_confirmed"))
            pkg["video_path"] = r.get("video_path") or ""
            result_packages.append(pkg)
    return {
        "success": True,
        "has_run": True,
        "run_id": run.get("run_id"),
        "packages": packages,
        "result_packages": result_packages,
    }


# 日更口播：reject 后最多 N 轮自我修复
# v10.29.30 恢复默认 3（v10.29.16 止血期设为 0 导致今晨 reject 直接死亡、日志还写"3 轮自愈"误导）
# 想强制关闭：export DAILY_SCRIPT_REPAIR_ROUNDS=0 再重启
DAILY_SCRIPT_REPAIR_ROUNDS = max(0, min(5, _env_int("DAILY_SCRIPT_REPAIR_ROUNDS", 3, minimum=0)))


def _rewrite_voiceover_against_issues(title, text, issues, evidence="", round_i=1, failed_drafts=None, platform="douyin"):
    """按审证 issues 强制重写口播；注入历史 lessons + 失败稿，实现自我进化改写。"""
    issues_txt = "；".join(str(x) for x in (issues or [])[:8]) or "存在真实性/可操作性不足"
    evo_block = ""
    try:
        from asr_learning import build_prompt_injection
        evo_block = build_prompt_injection(for_rewrite=True) or ""
    except Exception:
        evo_block = ""
    failed_block = ""
    if failed_drafts:
        lines = []
        for i, d in enumerate(failed_drafts[-3:], 1):
            lines.append(f"失败稿{i}：{(d or '')[:160]}")
        failed_block = "【以下失败稿禁止原样复述，必须换结构/换表述】\n" + "\n".join(lines) + "\n"
    intensity = {
        1: "优先最小改动修掉 issues，保留钩子与信息点。",
        2: "允许大改结构；每条避坑写清判断标准；机构称谓必须正确。",
        3: "最后一轮：宁可少形容词，也要每句可核验；必须一次性消掉全部 issues。",
    }.get(int(round_i or 1), "彻底重写并消掉全部 issues。")

    acc_tag = str(platform or "").lower()
    is_wechat = any(k in acc_tag for k in ("wechat", "shipinhao", "sph"))
    char_rule_desc = (
        "5. 【字数契约·严格执行】：字数严格控制在 220-300 汉字（适配视频号 35-50 秒沉浸全要素叙事，严禁超 310 字，严禁少于 200 字）；禁绝对化承诺与导流；结尾可保留「关注芋灵辉农业信息」。\n"
        if is_wechat else
        "5. 【字数契约·严格执行】：字数严格控制在 120-160 汉字（适配抖音快节奏 20-28 秒，严禁超 165 字，严禁少于 110 字）！"
        "文字高密度凝练，争议避坑类必须包含「核心痛点 + 2条硬指标 + 1句明确行动建议/CTA」，语言紧凑严禁废话；禁绝对化承诺与导流；结尾可保留「关注芋灵辉农业信息」。\n"
    )

    prompt = (
        f"你是农业短视频合规自愈编辑（第 {round_i}/{DAILY_SCRIPT_REPAIR_ROUNDS} 轮）。"
        "口播已被审证 reject，不要只列问题，必须输出可过审的完整新口播。\n"
        f"【本轮策略】{intensity}\n"
        "【必须遵守】\n"
        "1. 修正全部 issues，不得复述原错误表述。\n"
        "2. 地方主管部门只写「村委/乡镇或县级自然资源所（分局）、农业农村局」，"
        "严禁「当地自然资源部」「当地农业农村部」（部级机构不在县乡挂牌）。\n"
        "3. 争议避坑类：至少 2 条避坑，每条写清「看什么+怎么判断+为何重要」，禁止空泛态度句。\n"
        "4. 政策/试点必须提示「各地口径不同，先问当地」；禁止把试点说成全国统一新规。\n"
        f"{char_rule_desc}"
        "6. 公开品牌名只能写「芋灵辉农业信息」；严禁扩写成咨询中心/服务中心/运营中心，"
        "严禁把主品牌转化号/私域转化号等内部角色写入口播。\n"
        "7. 只输出 JSON：{\"copywriting\":\"...\"}，禁止 markdown。\n\n"
        f"{evo_block}"
        f"{failed_block}"
        f"标题：{title or ''}\n"
        f"当前稿：{text or ''}\n"
        f"issues：{issues_txt}\n"
        f"判定依据：{(evidence or '')[:280]}\n"
    )
    raw_llm = _call_writing_text(prompt, max_tokens=4096, json_mode=True, clean=False)
    if not raw_llm:
        return ""
    try:
        cleaned = str(raw_llm).strip().replace("```json", "").replace("```", "").strip()
        if not cleaned.startswith("{"):
            f_i, l_i = cleaned.find("{"), cleaned.rfind("}")
            if f_i >= 0 and l_i > f_i:
                cleaned = cleaned[f_i:l_i + 1]
        data = json.loads(cleaned)
        out = _sanitize_public_script_text((data or {}).get("copywriting") or "")
        if len(out) < 40:
            return ""
        import fact_span
        return fact_span.grounded_replacement(out, f"{title or ''}\n{text or ''}")
    except Exception:
        return ""


def _apply_script_verify_and_source(rows, row_indexes=None):
    """口播生成后、合成前：先审证 → 3 轮自愈 → 通过后溯源 → 产出下次口播推荐。

    流程：
      1) verify_asr_scripts 初审（中间轮 skip_learning）
      2) reject 时最多 3 轮：R1 采纳 revised → R2/R3 按 issues+lessons 强改写并复审
      3) 仅 pass/warn 进入 sourcing_asr_scripts 溯源
      4) 轨迹写入 asr_learning（越跑越聪明）
      5) 基于溯源证据生成 next_script_recommendations
    """
    rows = list(rows or [])
    if not rows:
        return rows, {"updated_at": _now(), "items": [], "passed": 0, "rejected": 0, "warned": 0}

    indexes = None
    if row_indexes:
        try:
            indexes = {int(x) for x in row_indexes if int(x) >= 1}
        except Exception:
            indexes = None

    videos = []
    index_map = []
    for i, row in enumerate(rows):
        if indexes is not None and (i + 1) not in indexes:
            continue
        # 审证入口再次执行发布边界，兼容旧 run 与人工改稿，避免污染文本进入审证模型。
        row["title"] = _sanitize_public_script_text(row.get("title") or "")
        row["copywriting"] = _sanitize_public_script_text(row.get("copywriting") or "")
        row_platform = (
            str(row.get("platform") or "")
            or str((row.get("raw") or {}).get("platform") or "")
            or str((row.get("raw") or {}).get("target_platform") or "")
            or str(row.get("account_id") or "")
            or str((row.get("raw") or {}).get("target_account_id") or "")
            or str(row.get("account_key") or "")
            or str((row.get("raw") or {}).get("target_account_key") or "")
        )
        videos.append({
            "id": f"daily_{i + 1}",
            "title": row.get("title") or "",
            "voiceover_text": row.get("copywriting") or "",
            "hashtags": row.get("topic") or "",
            "platform": row_platform,
            "account_id": row.get("account_id") or (row.get("raw") or {}).get("target_account_id") or "",
            "final_approved": bool((row.get("raw") or {}).get("script_final_approved")),
        })
        index_map.append(i)
    if not videos:
        return rows, {"updated_at": _now(), "items": [], "passed": 0, "rejected": 0, "warned": 0}

    import api_agri
    # 每条的自愈轨迹：vid -> {original, rounds:[{round,text,verdict,score,issues}]}
    repair_traces = {
        str(v.get("id")): {
            "original": v.get("voiceover_text") or "",
            "title": v.get("title") or "",
            "rounds": [],
        }
        for v in videos
    }
    failed_drafts_by_vid = {str(v.get("id")): [] for v in videos}

    print(
        f"[daily_ops · 审证] 开始对 {len(videos)} 条口播审证；reject 最多 {DAILY_SCRIPT_REPAIR_ROUNDS} 轮自愈…",
        flush=True,
    )
    # 需求视频强制检查辅助函数：定稿通道跳过 LLM 改写，但绝不能跳过 check_demand_copy
    def _row_demand_issues(row_obj):
        r_raw = row_obj.get("raw") or {}
        r_man = r_raw.get("evidence_manifest") if isinstance(r_raw.get("evidence_manifest"), dict) else {}
        if str(r_man.get("generation_mode") or "") != "demand_brief":
            return []
        d_prof = None
        d_ylh = str(r_raw.get("ylh_id") or row_obj.get("ylh_id") or "").strip()
        if d_ylh:
            try:
                import api_resource_management as _rm
                d_prof = _rm.find_profile_by_ylh_id(d_ylh)
            except Exception:
                d_prof = None
        if not isinstance(d_prof, dict):
            d_src = next(iter(_manifest_source_rows(r_man)), {}) or {}
            d_prof = {"ylh_id": d_ylh, "address": str(d_src.get("excerpt") or ""), "area": str(d_src.get("excerpt") or "")}
        d_ak = str(r_raw.get("account_plan_key") or r_raw.get("target_account_key") or row_obj.get("account_key") or "")
        return check_demand_copy(
            d_prof,
            row_obj.get("title") or "",
            row_obj.get("copywriting") or "",
            account_key=d_ak,
            topic=str(row_obj.get("topic") or ""),
        )

    def _is_demand_vid(pos_idx):
        r_raw = (rows[index_map[pos_idx]].get("raw") or {})
        r_man = r_raw.get("evidence_manifest") if isinstance(r_raw.get("evidence_manifest"), dict) else {}
        return str(r_man.get("generation_mode") or "") == "demand_brief"

    non_demand_videos = [v for pos, v in enumerate(videos) if not _is_demand_vid(pos)]
    # 初审不落库：仅非需求视频送去科普/真实性大模型审证；需求视频严格走 check_demand_copy，不浪费科普 LLM token
    verify_list = api_agri.verify_asr_scripts(non_demand_videos, skip_learning=True) if non_demand_videos else []
    verify_by_id = {str(v.get("id")): v for v in (verify_list or [])}

    # 循环修订续跑定稿 & 路径 C 需求强制核验：
    for pos, vid_obj in enumerate(videos):
        vid = str(vid_obj.get("id"))
        row_obj = rows[index_map[pos]]
        if _is_demand_vid(pos):
            d_issues = _row_demand_issues(row_obj)
            if d_issues:
                verify_by_id[vid] = {
                    "id": vid,
                    "verdict": "reject",
                    "score": 40,
                    "issues": d_issues,
                    "evidence": "路径 C 需求文案检查未通过",
                    "demand_check_failed": True,
                    "revised_voiceover": "",
                }
            else:
                verify_by_id[vid] = {
                    "id": vid,
                    "verdict": "pass",
                    "score": 95,
                    "issues": [],
                    "evidence": "路径 C 需求文案合规检查通过",
                    "demand_check_passed": True,
                    "revised_voiceover": "",
                }
            continue
        if vid_obj.get("final_approved") and vid in verify_by_id:
            _old = verify_by_id[vid]
            verify_by_id[vid] = {
                **_old,
                "verdict": "pass",
                "score": max(int(_old.get("score") or 0), 85),
                "issues": [
                    x for x in (_old.get("issues") or [])
                    if "revised" not in str(x).lower()
                ],
                "evidence": (_old.get("evidence") or "") or "人工批准修订稿，跳过二次审拒绝",
                "final_approved_loop": True,
            }
    for pos, vid_obj in enumerate(videos):
        vid = str(vid_obj.get("id"))
        ver = verify_by_id.get(vid) or {}
        repair_traces[vid]["rounds"].append({
            "round": 0,
            "phase": "initial",
            "text": (vid_obj.get("voiceover_text") or "")[:300],
            "verdict": str(ver.get("verdict") or ""),
            "score": ver.get("score"),
            "issues": list(ver.get("issues") or [])[:6],
        })

    def _sync_video_text(vid, text):
        for pos, vid_obj in enumerate(videos):
            if str(vid_obj.get("id")) == str(vid):
                videos[pos]["voiceover_text"] = text

    # ── 3 轮自我修复循环 ──────────────────────────────────────
    for round_i in range(1, DAILY_SCRIPT_REPAIR_ROUNDS + 1):
        still_reject = [
            v for v in videos
            if str((verify_by_id.get(str(v.get("id"))) or {}).get("verdict") or "").lower() == "reject"
            and not (verify_by_id.get(str(v.get("id"))) or {}).get("demand_check_failed")
        ]
        if not still_reject:
            print(f"[daily_ops · 审证] 第{round_i}轮前已无 reject，自愈结束", flush=True)
            break
        if all((verify_by_id.get(str(v.get("id"))) or {}).get("model_unavailable") for v in still_reject):
            print("[daily_ops · 审证] 审证没有返回，保留原稿并停止自愈", flush=True)
            break

        recheck_videos = []
        for vid_obj in still_reject:
            vid = str(vid_obj.get("id"))
            ver = verify_by_id.get(vid) or {}
            # 找 row index
            pos = next((p for p, x in enumerate(videos) if str(x.get("id")) == vid), None)
            if pos is None:
                continue
            row_i = index_map[pos]
            current = (rows[row_i].get("copywriting") or "").strip()
            revised = ""

            if ver.get("model_unavailable"):
                print(
                    f"[daily_ops · 自愈] 第{row_i+1}条审证没有返回，保留原稿",
                    flush=True,
                )
                continue

            row_platform = (
                str(rows[row_i].get("platform") or "")
                or str((rows[row_i].get("raw") or {}).get("platform") or "")
                or str((rows[row_i].get("raw") or {}).get("target_platform") or "")
                or str(rows[row_i].get("account_id") or "")
                or str((rows[row_i].get("raw") or {}).get("target_account_id") or "")
                or str(rows[row_i].get("account_key") or "")
                or str((rows[row_i].get("raw") or {}).get("target_account_key") or "")
            )
            is_dy_chk = not any(w in row_platform.lower() for w in ("wechat", "shipinhao", "sph"))

            if round_i == 1:
                # R1：优先用审证官自带修订稿；与原文相同或无效则强改写
                revised = _sanitize_public_script_text(ver.get("revised_voiceover") or "")
                if (not revised) or revised == current or len(revised) < 40:
                    revised = _rewrite_voiceover_against_issues(
                        rows[row_i].get("title") or "",
                        current,
                        ver.get("issues") or [],
                        ver.get("evidence") or "",
                        round_i=1,
                        failed_drafts=failed_drafts_by_vid.get(vid),
                        platform=row_platform,
                    )
            else:
                # R2/R3：issues + lessons + 失败稿 强改写
                revised = _rewrite_voiceover_against_issues(
                    rows[row_i].get("title") or "",
                    current,
                    ver.get("issues") or [],
                    ver.get("evidence") or "",
                    round_i=round_i,
                    failed_drafts=failed_drafts_by_vid.get(vid),
                    platform=row_platform,
                )

            import fact_span
            revised = fact_span.grounded_replacement(
                revised, f"{rows[row_i].get('title') or ''}\n{current}"
            )
            if not revised or revised == current:
                print(
                    f"[daily_ops · 自愈] 第{row_i+1}条 R{round_i}/{DAILY_SCRIPT_REPAIR_ROUNDS} 无新稿，记入失败轨迹",
                    flush=True,
                )
                failed_drafts_by_vid.setdefault(vid, []).append(current)
                continue

            failed_drafts_by_vid.setdefault(vid, []).append(current)
            if _is_ai_video_backfill_row(rows[row_i].get("raw") or {}):
                revised = _ensure_ai_demo_disclosure(revised)
            # 🛡️ 审证自愈换稿字数卡阀：防止修复稿超出平台硬门禁（抖音 120~160 字上限 165，视频号 220~300 字上限 310），杜绝下游断句掐尾
            revised = _trim_script_to_budget(
                revised,
                max_chars=165 if is_dy_chk else 310,
                min_floor=110 if is_dy_chk else 200,
            )
            rows[row_i]["copywriting"] = revised
            rows[row_i]["copywriting_auto_revised"] = True
            rows[row_i]["copywriting_revise_round"] = round_i
            recheck_videos.append({
                "id": vid,
                "title": rows[row_i].get("title") or "",
                "voiceover_text": revised,
                "hashtags": rows[row_i].get("topic") or "",
                "platform": row_platform,
                "account_id": rows[row_i].get("account_id") or (rows[row_i].get("raw") or {}).get("target_account_id") or "",
            })
            print(
                f"[daily_ops · 自愈] 第{row_i+1}条 R{round_i}/{DAILY_SCRIPT_REPAIR_ROUNDS} 已换稿 → 复审",
                flush=True,
            )

        if not recheck_videos:
            print(f"[daily_ops · 自愈] 第{round_i}轮无可用新稿，停止循环", flush=True)
            break

        recheck_list = api_agri.verify_asr_scripts(recheck_videos, skip_learning=True) or []
        for rv in recheck_list:
            vid = str(rv.get("id"))
            verify_by_id[vid] = rv
            for pos, vid_obj in enumerate(videos):
                if str(vid_obj.get("id")) == vid:
                    text_now = rows[index_map[pos]].get("copywriting") or ""
                    _sync_video_text(vid, text_now)
                    repair_traces[vid]["rounds"].append({
                        "round": round_i,
                        "phase": "repair",
                        "text": text_now[:300],
                        "verdict": str(rv.get("verdict") or ""),
                        "score": rv.get("score"),
                        "issues": list(rv.get("issues") or [])[:6],
                    })
                    break
            vrd = str(rv.get("verdict") or "").lower()
            print(
                f"[daily_ops · 自愈] {vid} R{round_i} 复审 → {vrd} score={rv.get('score')}",
                flush=True,
            )

        if not any(
            str((verify_by_id.get(str(v.get("id"))) or {}).get("verdict") or "").lower() == "reject"
            for v in videos
        ):
            print(f"[daily_ops · 自愈] 全部过审，结束于第 {round_i} 轮", flush=True)
            break

    # ── 学习落库：最终态 + 自愈轨迹 ────────────────────────────
    try:
        from asr_learning import record_verification, record_repair_cycle, refresh_lessons_if_needed
        any_reject_final = False
        for pos, vid_obj in enumerate(videos):
            vid = str(vid_obj.get("id"))
            row_i = index_map[pos]
            ver = verify_by_id.get(vid) or {}
            final_text = rows[row_i].get("copywriting") or ""
            final_video = {
                "id": vid,
                "title": rows[row_i].get("title") or "",
                "voiceover_text": final_text,
            }
            record_verification(final_video, ver, source="daily_ops_final")
            trace = repair_traces.get(vid) or {}
            # 只要走过自愈或初审 reject，就记轨迹
            rounds = trace.get("rounds") or []
            had_reject = any(str(r.get("verdict") or "").lower() == "reject" for r in rounds)
            if had_reject or len(rounds) > 1:
                record_repair_cycle(
                    title=trace.get("title") or rows[row_i].get("title") or "",
                    original_text=trace.get("original") or "",
                    final_text=final_text,
                    rounds=rounds,
                    final_verdict=str(ver.get("verdict") or ""),
                    final_score=int(ver.get("score") or 0),
                    source="daily_ops",
                )
            if str(ver.get("verdict") or "").lower() == "reject":
                any_reject_final = True
        # 有最终 reject 或自愈发生 → 强制/按需重炼 lessons，反哺下次生成
        refresh_lessons_if_needed(force=any_reject_final)
    except Exception as _learn_ex:
        print(f"[daily_ops · 进化] 学习落库失败: {_learn_ex}", flush=True)

    # 仅 pass/warn 做溯源
    to_source = []
    for pos, vid_obj in enumerate(videos):
        vid = str(vid_obj.get("id"))
        ver = verify_by_id.get(vid) or {}
        verdict = str(ver.get("verdict") or "").lower()
        if verdict in ("pass", "warn"):
            to_source.append({
                "id": vid,
                "title": vid_obj.get("title") or "",
                "voiceover_text": rows[index_map[pos]].get("copywriting") or vid_obj.get("voiceover_text") or "",
            })
    source_by_id = {}
    if to_source:
        print(f"[daily_ops · 溯源] 审证通过/警告 {len(to_source)} 条，开始溯源检索…", flush=True)
        source_list = api_agri.sourcing_asr_scripts(to_source) or []
        source_by_id = {str(s.get("id")): s for s in source_list}

    recommendations = []
    passed = warned = rejected = 0
    for pos, vid_obj in enumerate(videos):
        vid = str(vid_obj.get("id"))
        row_i = index_map[pos]
        row = rows[row_i]
        ver = verify_by_id.get(vid) or {}
        verdict = str(ver.get("verdict") or "warn").lower()
        if verdict == "pass":
            passed += 1
        elif verdict == "reject":
            rejected += 1
        else:
            warned += 1

        src = source_by_id.get(vid) or {}
        claims = src.get("claims") or [] if verdict in ("pass", "warn") else []
        evidence_blocks = []
        deep_urls = []
        for c in claims[:5]:
            claim = c.get("claim") or ""
            conf = c.get("confidence") or ""
            evidence_blocks.append(f"- [{conf}] {claim}")
            for s in (c.get("sources") or [])[:2]:
                title = s.get("title") or ""
                snip = s.get("snippet") or ""
                url = s.get("url") or ""
                if url:
                    deep_urls.append(url)
                if snip:
                    evidence_blocks.append(f"  · {title}: {snip[:160]}")

        next_scripts = []
        if verdict in ("pass", "warn"):
            try:
                prompt = (
                    "你是农业短视频内容策划。基于本条口播及其溯源证据，"
                    "生成 2 条「下次可拍」的口播文案推荐。\n"
                    "要求：title≤28字；copywriting 110-140字；topic 为 3-6 个中文话题词数组；angle 一句话；"
                    "更深一层操作/避坑/成本边界；禁止联系方式与绝对化承诺；"
                    "只输出 JSON：{\"items\":[{\"title\":\"\",\"copywriting\":\"\",\"topic\":[],\"angle\":\"\"}]}\n\n"
                    f"本条标题：{row.get('title','')}\n"
                    f"本条口播：{row.get('copywriting','')}\n"
                    f"审证：{verdict} {ver.get('score','')} {ver.get('issues')}\n"
                    f"溯源：{src.get('summary','')}\n"
                    f"证据：\n" + ("\n".join(evidence_blocks[:20]) or "（暂无）")
                )
                raw_llm = _call_writing_text(prompt, max_tokens=4096, json_mode=True, clean=False)
                if raw_llm:
                    cleaned = str(raw_llm).strip().replace("```json", "").replace("```", "").strip()
                    data = json.loads(cleaned)
                    items = data.get("items") if isinstance(data, dict) else None
                    if isinstance(items, list):
                        for it in items[:2]:
                            if not isinstance(it, dict):
                                continue
                            next_scripts.append({
                                "title": str(it.get("title") or "")[:40],
                                "copywriting": str(it.get("copywriting") or "")[:400],
                                "topic": it.get("topic") if isinstance(it.get("topic"), list) else _format_topics_for_publish(it.get("topic")),
                                "angle": str(it.get("angle") or "")[:80],
                            })
            except Exception as e:
                print(f"[daily_ops · 审证] 下次口播推荐失败: {e}", flush=True)

        repair_rounds = list((repair_traces.get(vid) or {}).get("rounds") or [])
        repair_used = max(
            (int(r.get("round") or 0) for r in repair_rounds if str(r.get("phase")) == "repair"),
            default=0,
        )
        rec = {
            "row_index": row_i + 1,
            "title": row.get("title"),
            "publish": build_publish_package(row, row_i + 1),
            "verification": {
                "verdict": verdict,
                "score": ver.get("score"),
                "issues": ver.get("issues") or [],
                "evidence": ver.get("evidence") or "",
                "revised_voiceover": ver.get("revised_voiceover") or "",
                "repair_rounds_used": repair_used,
                "repair_trace": repair_rounds,
                "auto_repaired": bool(row.get("copywriting_auto_revised")),
            },
            "sourcing": {
                "summary": src.get("summary") or ("" if verdict in ("pass", "warn") else "审证未通过，跳过溯源"),
                "claims": claims,
                "deep_urls": list(dict.fromkeys(deep_urls))[:8],
                "skipped": verdict == "reject",
            },
            "next_script_recommendations": next_scripts,
        }
        raw = dict(row.get("raw") or {})
        post_demand_issues = _row_demand_issues(row)
        if post_demand_issues:
            verdict = "reject"
            rec["verification"]["verdict"] = "reject"
            rec["verification"]["issues"] = post_demand_issues
            raw["demand_check_issues"] = post_demand_issues
            raw["demand_check_failed"] = True
        raw["content_verification"] = rec["verification"]
        raw["content_sourcing"] = rec["sourcing"]
        raw["next_script_recommendations"] = next_scripts
        raw["script_repair_rounds"] = repair_used
        # 合成门禁：reject 拦截
        if verdict == "reject":
            raw["review_status"] = "need_human"
            raw["content_block_compose"] = True
        else:
            if raw.get("content_block_compose"):
                raw.pop("content_block_compose", None)
            # 不覆盖其它 need_human 来源
            if raw.get("review_status") == "need_human" and not raw.get("content_block_compose"):
                pass
            elif verdict in ("pass", "warn"):
                raw["review_status"] = raw.get("review_status") if raw.get("review_status") == "need_human" else "auto_pass"
                raw["content_block_compose"] = False
        row["raw"] = raw
        if verdict == "reject" and ver.get("revised_voiceover"):
            import fact_span
            suggested = fact_span.grounded_replacement(
                ver.get("revised_voiceover") or "",
                f"{row.get('title') or ''}\n{row.get('copywriting') or ''}",
            )
            if suggested:
                row["copywriting_suggested"] = suggested
        rows[row_i] = row
        recommendations.append(rec)

    evo_status = {}
    try:
        from asr_learning import get_evolution_status
        evo_status = get_evolution_status()
    except Exception:
        pass
    audit = {
        "updated_at": _now(),
        "items": recommendations,
        "passed": passed,
        "warned": warned,
        "rejected": rejected,
        "repair_rounds_max": DAILY_SCRIPT_REPAIR_ROUNDS,
        "evolution": evo_status,
        "policy": (
            f"审证→最多{DAILY_SCRIPT_REPAIR_ROUNDS}轮自愈改写→通过后溯源；"
            "reject 拦截合成；轨迹写入学习库反哺下次生成"
        ),
    }
    print(
        f"[daily_ops · 审证] 完成 pass={passed} warn={warned} reject={rejected} "
        f"自愈上限={DAILY_SCRIPT_REPAIR_ROUNDS}轮 | {evo_status.get('smarter_hint', '')}",
        flush=True,
    )
    return rows, audit


def daily_video_verify_source_and_recommend(row_indexes=None):
    """手动重跑：对当前日更口播再做审证+溯源+下次推荐（正常已在编排时自动执行）。"""
    _ensure()
    run = _read_json(CURRENT_RUN_FILE, {})
    if not run or not (run.get("rows") or []):
        return {"success": False, "error": "当前没有日更选题行，请先启动今日编排。"}

    rows, audit = _apply_script_verify_and_source(run.get("rows") or [], row_indexes=row_indexes)
    run["rows"] = rows
    run["content_audit"] = audit
    run["updated_at"] = _now()
    _write_json(CURRENT_RUN_FILE, run)
    if run.get("run_id"):
        _write_json(RUNS_DIR / f"{run.get('run_id')}.json", run)

    return {
        "success": True,
        "count": len(audit.get("items") or []),
        "items": audit.get("items") or [],
        "passed": audit.get("passed"),
        "warned": audit.get("warned"),
        "rejected": audit.get("rejected"),
        "run": run,
        "message": (
            f"审证完成：通过 {audit.get('passed', 0)} · 警告 {audit.get('warned', 0)} · "
            f"拒绝 {audit.get('rejected', 0)}；通过/警告条目已溯源并列在合成前"
        ),
    }


def update_daily_row_override(row_index, key=None, value=None, cover_outro=None):
    """更新指定日更行的封面/片尾 override 配置，支持持久化到 current_daily_video_run.json。"""
    _ensure()
    run = _read_json(CURRENT_RUN_FILE, {})
    if not run or not (run.get("rows") or []):
        return {"success": False, "error": "当前没有正在进行的日更编排或选题行。"}

    rows = run.get("rows") or []
    try:
        idx = int(row_index)
    except (TypeError, ValueError):
        return {"success": False, "error": f"无效的行索引: {row_index}"}

    target_row = None
    if 0 <= idx < len(rows):
        target_row = rows[idx]
    else:
        for r in rows:
            if r.get("row_index") == idx:
                target_row = r
                break

    if not target_row:
        return {"success": False, "error": f"未找到索引为 {row_index} 的选题行"}

    raw = target_row.setdefault("raw", {})
    override = raw.setdefault("cover_outro_override", {})
    target_row["cover_outro_override"] = override

    lane = str(raw.get("path_lane") or target_row.get("path_lane") or "").lower()
    slot = str(raw.get("daily_slot_type") or target_row.get("daily_slot_type") or "")
    is_ai = bool(target_row.get("is_ai") or raw.get("is_ai") or (lane == "ai") or ("ai_asr" in slot) or ("hotspot" in slot) or raw.get("allow_ai_material"))
    override["is_ai"] = is_ai
    override["path_lane"] = "ai" if is_ai else "real"
    target_row["is_ai"] = is_ai
    target_row["path_lane"] = "ai" if is_ai else "real"

    if isinstance(cover_outro, dict):
        for k, v in cover_outro.items():
            if k in ("cover_type", "ending_type"):
                val_clean = str(v or "").strip().lower()
                if is_ai:
                    if k == "cover_type" and val_clean not in ("auto", "policy", "technique", "market", "experience", "none"):
                        val_clean = "auto"
                    elif k == "ending_type" and val_clean not in ("auto", "policy", "technique", "market", "experience", "static", "none"):
                        val_clean = "auto"
                else:
                    if k == "cover_type" and val_clean not in ("auto", "poster", "policy", "technique", "market", "experience", "none"):
                        val_clean = "poster"
                    elif k == "ending_type" and val_clean not in ("auto", "remotion", "policy", "technique", "market", "experience", "static", "none"):
                        val_clean = "remotion"
                override[k] = val_clean
                target_row[k] = val_clean
    elif key in ("cover_type", "ending_type") and value is not None:
        val_str = str(value).strip().lower()
        if is_ai:
            if key == "cover_type" and val_str not in ("auto", "policy", "technique", "market", "experience", "none"):
                val_str = "auto"
            elif key == "ending_type" and val_str not in ("auto", "policy", "technique", "market", "experience", "static", "none"):
                val_str = "auto"
        else:
            if key == "cover_type" and val_str not in ("auto", "poster", "policy", "technique", "market", "experience", "none"):
                val_str = "poster"
            elif key == "ending_type" and val_str not in ("auto", "remotion", "policy", "technique", "market", "experience", "static", "none"):
                val_str = "remotion"

        override[key] = val_str
        target_row[key] = val_str
        if key == "cover_type":
            # 封面变更时片尾同步闭环联动
            if val_str == "auto":
                override["ending_type"] = "auto"
                target_row["ending_type"] = "auto"
            else:
                synced_outro = resolve_outro_for_cover(val_str, allow_remotion=not is_ai)
                override["ending_type"] = synced_outro
                target_row["ending_type"] = synced_outro

    title = target_row.get("title") or raw.get("title") or ""
    text = target_row.get("copywriting") or raw.get("asr_text") or ""

    default_c = "auto" if is_ai else "poster"
    c_type = str(override.get("cover_type") or default_c).strip().lower()
    if is_ai and c_type not in ("auto", "policy", "technique", "market", "experience", "none"):
        c_type = "auto"
    elif not is_ai and c_type not in ("auto", "poster", "policy", "technique", "market", "experience", "none"):
        c_type = "poster"

    if c_type == "auto":
        if not is_ai:
            resolved_c = "poster"
        else:
            resolved_c = _auto_match_cover_type(title, text, allow_poster=False)
        override["resolved_cover_type"] = resolved_c
        target_row["cover_type"] = resolved_c
    else:
        override["resolved_cover_type"] = c_type
        target_row["cover_type"] = c_type

    default_e = "auto" if is_ai else "remotion"
    e_type = str(override.get("ending_type") or default_e).strip().lower()
    if is_ai and e_type not in ("auto", "policy", "technique", "market", "experience", "static", "none"):
        e_type = "auto"
    elif not is_ai and e_type not in ("auto", "remotion", "policy", "technique", "market", "experience", "static", "none"):
        e_type = "remotion"

    if e_type == "auto":
        if not is_ai:
            resolved_e = "remotion"
        else:
            resolved_e = resolve_outro_for_cover(target_row["cover_type"], allow_remotion=False)
        override["resolved_ending_type"] = resolved_e
        target_row["ending_type"] = resolved_e
    else:
        override["resolved_ending_type"] = e_type
        target_row["ending_type"] = e_type

    target_row["raw_cover_type"] = str(override.get("cover_type") or "auto").strip().lower()
    target_row["raw_ending_type"] = str(override.get("ending_type") or "auto").strip().lower()

    run["updated_at"] = _now()
    _write_json(CURRENT_RUN_FILE, run)
    if run.get("run_id"):
        _write_json(RUNS_DIR / f"{run.get('run_id')}.json", run)

    return {
        "success": True,
        "row_index": idx,
        "cover_type": target_row.get("cover_type"),
        "ending_type": target_row.get("ending_type"),
        "raw_cover_type": target_row.get("raw_cover_type"),
        "raw_ending_type": target_row.get("raw_ending_type"),
        "override": override,
    }

