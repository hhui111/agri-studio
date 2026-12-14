"""
主动获客模块 API
- 评论掘客：从他人视频评论区挖掘高意向客户 → 识别业主 → 主动私信草稿
- 统一走 agri_studio ACTION_HANDLERS（POST /api {action:...}）
- 客户端进程写 ~/.openclaw/workspace/active_mining/stats.json
"""

from __future__ import annotations

import datetime
import json
import os
import signal
import subprocess
import time
from pathlib import Path

_CANDIDATE_DIRS = [
    Path(__file__).resolve().parent.parent / "active_mining",
    Path(__file__).resolve().parent / "active_mining",
    Path.home() / "csMVP" / "active_mining",
]

WORK_DIR = Path.home() / ".openclaw" / "workspace" / "active_mining"
STATS_FILE = WORK_DIR / "stats.json"
STOP_FILE = WORK_DIR / "STOP"
DESIRED_STATE_FILE = WORK_DIR / "daemon_desired_state.json"
DAEMON_PID_FILE = WORK_DIR / "active_mining_daemon.pid"
LOG_FILE = Path("/tmp/active_mining_runtime.log")
HEARTBEAT_STALE_SECONDS = 120


def _module_dir() -> Path | None:
    for p in _CANDIDATE_DIRS:
        if p.is_dir() and (p / "client_douyin.py").exists():
            return p
    for p in _CANDIDATE_DIRS:
        if p.is_dir():
            return p
    return None


active_mining_state = {
    "douyin_pid": None,
    "wechat_pid": None,
    "demand_pool_pid": None,
    "multi_pids": {},  # {platform: pid}
    "last_error": "",
}


def _pid_alive(pid) -> bool:
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


def _pgrep(pattern: str) -> list[int]:
    try:
        r = subprocess.run(
            ["pgrep", "-f", pattern],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            return []
        out = []
        for line in (r.stdout or "").splitlines():
            line = line.strip()
            if line.isdigit():
                out.append(int(line))
        return out
    except Exception:
        return []


def _discover_client_pids() -> dict[str, list[int]]:
    """只发现主动获客几个明确脚本，停止时不再使用宽泛 pkill。"""
    return {
        "douyin": sorted(set(_pgrep("active_mining/client_douyin.py"))),
        "wechat": sorted(set(_pgrep("active_mining/client_wechat.py"))),
        "demand_pool": sorted(set(_pgrep("active_mining/client_demand_pool.py"))),
        "multi": sorted(set(_pgrep("active_mining/client_multi.py"))),
    }


def _terminate_pid(pid: int, timeout: float = 2.0) -> bool:
    """按 PID 优雅退出；超时后只强杀该 PID。"""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 1:
        return False
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    except Exception:
        return False
    deadline = time.monotonic() + max(0.0, timeout)
    while time.monotonic() < deadline:
        if not _pid_alive(pid):
            return True
        time.sleep(0.05)
    try:
        os.kill(pid, signal.SIGKILL)
        return True
    except ProcessLookupError:
        return True
    except Exception:
        return False


def _parse_iso(value: str) -> datetime.datetime | None:
    try:
        return datetime.datetime.fromisoformat(str(value or ""))
    except (TypeError, ValueError):
        return None


def _account_health(accounts: dict, live_pids: set[int], platform_running: bool) -> dict:
    now = datetime.datetime.now()
    result = {}
    for account, raw in (accounts or {}).items():
        item = dict(raw) if isinstance(raw, dict) else {}
        pid = int(item.get("pid") or 0)
        heartbeat_at = item.get("heartbeat_at") or item.get("updated_at") or ""
        heartbeat_dt = _parse_iso(heartbeat_at)
        age = (now - heartbeat_dt).total_seconds() if heartbeat_dt else None
        running = bool(pid and (pid in live_pids or _pid_alive(pid)))
        stale = bool(platform_running and (age is None or age > HEARTBEAT_STALE_SECONDS))
        item.update({
            "pid": pid or None,
            "running": running,
            "stale": stale,
            "heartbeat_age_sec": round(age, 1) if age is not None else None,
            "heartbeat_at": heartbeat_at,
        })
        result[str(account)] = item
    return result


def _read_disk_stats() -> dict:
    base = {
        "comments": 0,
        "dms": 0,
        "leads": 0,
        "skipped": 0,
        "douyin_running": False,
        "wechat_running": False,
        "demand_pool_running": False,
        "multi_running": False,
        "updated_at": "",
        "last_message": "",
        "stats_date": datetime.date.today().isoformat(),
        "douyin_accounts": {},
        "wechat_accounts": {},
        "demand_accounts": {},
        "multi_accounts": {},
    }
    if STATS_FILE.exists():
        try:
            data = json.loads(STATS_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                base.update(data)
        except Exception:
            pass
    return base


def _write_disk_stats(patch: dict):
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    cur = _read_disk_stats()
    cur.update(patch or {})
    cur["updated_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    tmp = STATS_FILE.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATS_FILE)


def _refresh_running_flags() -> dict:
    """结合 pid / pgrep / disk stats 判定运行态。"""
    disk = _read_disk_stats()
    discovered = _discover_client_pids()
    dy_pids = discovered.get("douyin", [])
    wx_pids = discovered.get("wechat", [])
    dm_pids = discovered.get("demand_pool", [])
    mu_pids = discovered.get("multi", [])

    dy_run = bool(dy_pids) or (
        _pid_alive(active_mining_state.get("douyin_pid")) and bool(disk.get("douyin_running"))
    )
    wx_run = bool(wx_pids) or (
        _pid_alive(active_mining_state.get("wechat_pid")) and bool(disk.get("wechat_running"))
    )
    dm_run = bool(dm_pids) or (
        _pid_alive(active_mining_state.get("demand_pool_pid")) and bool(disk.get("demand_pool_running"))
    )
    mu_run = bool(mu_pids) or bool(disk.get("multi_running"))

    # 进程已死则纠正磁盘标志
    if disk.get("douyin_running") and not dy_pids and not _pid_alive(active_mining_state.get("douyin_pid")):
        dy_run = False
    if disk.get("wechat_running") and not wx_pids and not _pid_alive(active_mining_state.get("wechat_pid")):
        wx_run = False
    if disk.get("demand_pool_running") and not dm_pids and not _pid_alive(active_mining_state.get("demand_pool_pid")):
        dm_run = False
    if disk.get("multi_running") and not mu_pids and not active_mining_state.get("multi_pids"):
        mu_run = False

    if dy_pids:
        active_mining_state["douyin_pid"] = dy_pids[0]
    if wx_pids:
        active_mining_state["wechat_pid"] = wx_pids[0]
    if dm_pids:
        active_mining_state["demand_pool_pid"] = dm_pids[0]

    dy_accounts = _account_health(
        disk.get("douyin_accounts") or {}, set(dy_pids), bool(dy_run)
    )
    wx_accounts = _account_health(
        disk.get("wechat_accounts") or {}, set(wx_pids), bool(wx_run)
    )
    dm_accounts = _account_health(
        disk.get("demand_accounts") or {}, set(dm_pids), bool(dm_run)
    )
    mu_accounts = _account_health(
        disk.get("multi_accounts") or {}, set(mu_pids), bool(mu_run)
    )
    stale = any(x.get("stale") for x in [*dy_accounts.values(), *wx_accounts.values(), *dm_accounts.values(), *mu_accounts.values()])
    return {
        **disk,
        "douyin_running": bool(dy_run),
        "wechat_running": bool(wx_run),
        "demand_pool_running": bool(dm_run),
        "multi_running": bool(mu_run),
        "douyin_pid": active_mining_state.get("douyin_pid"),
        "wechat_pid": active_mining_state.get("wechat_pid"),
        "demand_pool_pid": active_mining_state.get("demand_pool_pid"),
        "douyin_accounts": dy_accounts,
        "wechat_accounts": wx_accounts,
        "demand_accounts": dm_accounts,
        "multi_accounts": mu_accounts,
        "health": "degraded" if stale else ("running" if dy_run or wx_run or dm_run or mu_run else "stopped"),
    }


def start_active_mining(body=None):
    """启动主动获客（抖音 + 视频号后台进程）"""
    body = body or {}
    stats = _refresh_running_flags()
    if stats.get("douyin_running") or stats.get("wechat_running") or stats.get("demand_pool_running"):
        return {
            "success": False,
            "error": "已有进程在运行，请停止后再启动",
            "stats": stats,
        }

    module_path = _module_dir()
    douyin_script = (module_path / "client_douyin.py") if module_path else None
    wechat_script = (module_path / "client_wechat.py") if module_path else None
    demand_script = (module_path / "client_demand_pool.py") if module_path else None
    multi_script = (module_path / "client_multi.py") if module_path else None

    WORK_DIR.mkdir(parents=True, exist_ok=True)
    # 清 STOP，重置统计并设置期望运行状态
    try:
        if STOP_FILE.exists():
            STOP_FILE.unlink()
    except Exception:
        pass
    try:
        DESIRED_STATE_FILE.write_text(
            json.dumps({"enabled": True, "updated_at": datetime.datetime.now().isoformat()}, ensure_ascii=False),
            encoding="utf-8"
        )
    except Exception:
        pass

    # 加载页签持久化配置 → 注入子进程 env
    rt_cfg = {}
    try:
        import sys
        if module_path and str(module_path) not in sys.path:
            sys.path.insert(0, str(module_path))
        from runtime_config import config_to_env, load_runtime_config  # type: ignore
        rt_cfg = load_runtime_config()
        cfg_env = config_to_env(rt_cfg)
    except Exception as e:
        cfg_env = {
            "ACTIVE_MINING_DRY_RUN": "1",
            "ACTIVE_MINING_AUTO_DM": "0",
            "ACTIVE_MINING_ENABLE_BROWSER": "0",
            "ACTIVE_MINING_CYCLE_SLEEP": "20",
            "PYTHONUNBUFFERED": "1",
        }
        active_mining_state["last_error"] = f"runtime_config: {e}"

    try:
        with open(LOG_FILE, "w", encoding="utf-8") as f:
            f.write(f"=== 主动获客启动 {datetime.datetime.now().isoformat()} ===\n")
            f.write(f"module_dir={module_path}\n")
            safe_cfg = {
                k: (rt_cfg or {}).get(k)
                for k in (
                    "dry_run", "auto_dm", "live_outreach_accepted",
                    "demand_pool_enable", "demand_pool_platforms",
                    "enable_browser", "ambush_enable", "multi_platforms_on",
                )
            }
            f.write(f"config={json.dumps(safe_cfg or {k: cfg_env.get(k) for k in ('ACTIVE_MINING_DRY_RUN', 'ACTIVE_MINING_AUTO_DM', 'ACTIVE_MINING_DEMAND_PLATFORMS')}, ensure_ascii=False)}\n")
            dry = str(cfg_env.get("ACTIVE_MINING_DRY_RUN", "1")) != "0"
            f.write(("DRY_RUN 开启：只掘客+草稿，不真实发私信\n" if dry else "⚠ DRY_RUN 关闭：允许真实私信（仍需 AUTO_DM=1 且已验收）\n"))
    except Exception as e:
        return {"success": False, "error": f"无法写日志: {e}"}

    current = _read_disk_stats()
    today = datetime.date.today().isoformat()
    daily_reset = current.get("stats_date") != today
    _write_disk_stats({
        **({"comments": 0, "dms": 0, "leads": 0, "skipped": 0} if daily_reset else {}),
        "stats_date": today,
        "douyin_running": False,
        "wechat_running": False,
        "demand_pool_running": False,
        "multi_running": False,
        "douyin_accounts": {},
        "wechat_accounts": {},
        "demand_accounts": {},
        "last_message": "启动中…",
    })
    active_mining_state["last_error"] = ""

    started = []
    errors = []

    env = os.environ.copy()
    env.update(cfg_env)
    # 启动后首轮别睡太久，方便页面立即看到日志
    if float(env.get("ACTIVE_MINING_CYCLE_SLEEP") or 45) > 30:
        env["ACTIVE_MINING_CYCLE_SLEEP"] = "20"
    env["PYTHONUNBUFFERED"] = "1"

    def _spawn(script: Path, label: str, extra_args: list[str] | None = None):
        """纯后台无窗口守护进程模式（start_new_session=True, close_fds=True）。
        脱离任何前台终端窗口，用户关闭终端不会中断任务。"""
        try:
            log_fh = open(LOG_FILE, "a", encoding="utf-8")
            proc = subprocess.Popen(
                ["python3", "-u", str(script), *(extra_args or [])],
                stdout=log_fh,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                close_fds=True,
                cwd=str(module_path),
                env=env,
            )
            return {"success": True, "pid": proc.pid, "message": f"纯后台守护已启动({label})"}
        except Exception as e:
            print(f"[active_mining] 后台派生失败({label}): {e}", flush=True)
            return {"success": False, "error": str(e)}

    # 统一启动：抖音 / 视频号 / 需求池 / 多平台评论掘客
    spawn_specs = [
        (douyin_script, "抖音", "douyin_pid", "douyin_running"),
        (wechat_script, "视频号", "wechat_pid", "wechat_running"),
        (demand_script, "需求池", "demand_pool_pid", "demand_pool_running"),
    ]
    # 多平台（B站/快手/小红书）：每平台一个 client_multi.py 进程
    multi_platforms = [p.strip() for p in str(rt_cfg.get("multi_platforms") or "bilibili,kuaishou,xhs").split(",") if p.strip()]
    for plat in multi_platforms:
        spawn_specs.append((multi_script, f"多平台-{plat}", f"multi_pids.{plat}", f"multi_running"))
    expected = 0
    for script, label, pid_key, run_key in spawn_specs:
        plat = pid_key.split(".", 1)[1] if pid_key.startswith("multi_pids.") else ""
        if not (script and script.exists()):
            errors.append(f"未找到 {label} 客户端脚本（{script}）")
            continue
        expected += 1
        if pid_key == "demand_pool_pid" and not rt_cfg.get("demand_pool_enable"):
            print("[active_mining] 需求池掘客未开启（demand_pool_enable=false），跳过", flush=True)
            continue
        try:
            sp = _spawn(script, label, extra_args=[plat] if plat else None)
            pid = int(sp.get("pid") or 0)
            if plat:
                active_mining_state.setdefault("multi_pids", {})[plat] = pid
            else:
                active_mining_state[pid_key] = pid
            _write_disk_stats({run_key: True})
            via = "·终端派生" if sp.get("via_terminal") else ""
            started.append(f"{label} pid={pid}{via}")
        except Exception as e:
            errors.append(f"{label}启动失败: {e}")
    if not started:
        active_mining_state["last_error"] = "; ".join(errors)
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write("[ERROR] " + active_mining_state["last_error"] + "\n")
        except Exception:
            pass
        return {
            "success": False,
            "error": active_mining_state["last_error"] or "启动失败：客户端脚本不可用",
        }

    dry = str(cfg_env.get("ACTIVE_MINING_DRY_RUN", "1")) != "0"
    auto = str(cfg_env.get("ACTIVE_MINING_AUTO_DM", "0")) == "1"
    browser = str(cfg_env.get("ACTIVE_MINING_ENABLE_BROWSER", "0")) == "1"
    mode_bits = []
    mode_bits.append("dry-run" if dry else "live")
    mode_bits.append("AUTO_DM" if auto else "手动草稿")
    if browser:
        mode_bits.append("浏览器掘客")
    msg = "主动获客已启动：" + "、".join(started) + f"（{'/'.join(mode_bits)}）"
    if errors:
        msg += "；注意：" + "；".join(errors)
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write("[WARN] " + "；".join(errors) + "\n")
        except Exception:
            pass

    complete = expected == len(started) and not errors
    return {
        "success": complete,
        "partial_success": bool(started) and not complete,
        "message": msg,
        "error": "；".join(errors) if errors else "",
        "started": started,
        "stats": _refresh_running_flags(),
        "config": rt_cfg or cfg_env,
    }


def stop_active_mining(body=None):
    """停止主动获客"""
    try:
        STOP_FILE.parent.mkdir(parents=True, exist_ok=True)
        STOP_FILE.write_text(datetime.datetime.now().isoformat(), encoding="utf-8")
    except Exception:
        pass
    try:
        DESIRED_STATE_FILE.write_text(
            json.dumps({"enabled": False, "updated_at": datetime.datetime.now().isoformat()}, ensure_ascii=False),
            encoding="utf-8"
        )
    except Exception:
        pass

    discovered = _discover_client_pids()
    targets = []
    for pid in [
        *discovered.get("douyin", []),
        *discovered.get("wechat", []),
        *discovered.get("demand_pool", []),
        *discovered.get("multi", []),
        active_mining_state.get("douyin_pid"),
        active_mining_state.get("wechat_pid"),
        active_mining_state.get("demand_pool_pid"),
        *[p for p in (active_mining_state.get("multi_pids") or {}).values()],
    ]:
        if pid and int(pid) not in targets:
            targets.append(int(pid))
    stopped = [_terminate_pid(pid) for pid in targets]

    active_mining_state["douyin_pid"] = None
    active_mining_state["wechat_pid"] = None
    active_mining_state["demand_pool_pid"] = None
    active_mining_state["multi_pids"] = {}
    _write_disk_stats({
        "douyin_running": False,
        "wechat_running": False,
        "demand_pool_running": False,
        "multi_running": False,
        "last_message": "已停止",
    })

    # 终止守护进程自身
    if DAEMON_PID_FILE.exists():
        try:
            dpid = int(DAEMON_PID_FILE.read_text(encoding="utf-8").strip())
            _terminate_pid(dpid)
            DAEMON_PID_FILE.unlink()
        except Exception:
            pass

    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"=== 主动获客停止 {datetime.datetime.now().isoformat()} ===\n")
    except Exception:
        pass

    return {
        "success": True,
        "message": "主动获客已停止",
        "terminated_pids": targets,
        "all_terminated": all(stopped),
        "stats": _refresh_running_flags(),
    }


def _historical_lead_counts() -> dict | None:
    """停机且当日计数被清零时，用 leads.jsonl 还原历史合计。不把 dry_run 算成已发私信。"""
    path = WORK_DIR / "leads.jsonl"
    if not path.is_file():
        return None
    leads = dms = skipped = comments = 0
    try:
        with open(path, "r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(row, dict):
                    continue
                leads += 1
                dm_status = str(row.get("dm_status") or "")
                status = str(row.get("status") or "")
                if dm_status == "sent":
                    dms += 1
                if dm_status == "skipped" or status == "skipped":
                    skipped += 1
                if str(row.get("comment") or "").strip():
                    comments += 1
    except OSError:
        return None
    if leads <= 0:
        return None
    return {"comments": comments, "dms": dms, "leads": leads, "skipped": skipped}


def get_active_mining_stats(body=None):
    """获取当前统计（磁盘 + 进程）"""
    stats = _refresh_running_flags()
    comments = int(stats.get("comments") or 0)
    dms = int(stats.get("dms") or 0)
    leads = int(stats.get("leads") or 0)
    skipped = int(stats.get("skipped") or 0)
    counts_source = "session"
    running = any(
        stats.get(key)
        for key in ("douyin_running", "wechat_running", "demand_pool_running", "multi_running")
    )
    if stats.get("health") == "stopped" and not running and comments == dms == leads == skipped == 0:
        historical = _historical_lead_counts()
        if historical:
            comments = historical["comments"]
            dms = historical["dms"]
            leads = historical["leads"]
            skipped = historical["skipped"]
            counts_source = "ledger"
    return {
        "success": True,
        "stats": {
            "comments": comments,
            "dms": dms,
            "leads": leads,
            "skipped": skipped,
            "counts_source": counts_source,
            "douyin_running": bool(stats.get("douyin_running")),
            "wechat_running": bool(stats.get("wechat_running")),
            "demand_pool_running": bool(stats.get("demand_pool_running")),
            "multi_running": bool(stats.get("multi_running")),
            "daemon_running": bool(DAEMON_PID_FILE.exists() and _pid_alive(int(DAEMON_PID_FILE.read_text(encoding="utf-8").strip() or 0))),
            "daemon_pid": int(DAEMON_PID_FILE.read_text(encoding="utf-8").strip()) if DAEMON_PID_FILE.exists() and _pid_alive(int(DAEMON_PID_FILE.read_text(encoding="utf-8").strip() or 0)) else None,
            "module_dir": str(_module_dir() or ""),
            "last_error": active_mining_state.get("last_error") or "",
            "last_message": stats.get("last_message") or "",
            "updated_at": stats.get("updated_at") or "",
            "leads_file": str(WORK_DIR / "leads.jsonl"),
            "stats_date": stats.get("stats_date") or "",
            "health": stats.get("health") or "unknown",
            "douyin_accounts": stats.get("douyin_accounts") or {},
            "wechat_accounts": stats.get("wechat_accounts") or {},
            "demand_accounts": stats.get("demand_accounts") or {},
            "multi_accounts": stats.get("multi_accounts") or {},
        },
    }


def get_active_mining_logs(body=None):
    """获取运行日志"""
    if not LOG_FILE.exists():
        return {"success": True, "logs": "暂无日志"}
    try:
        with open(LOG_FILE, "r", encoding="utf-8", errors="ignore") as f:
            logs = f.read()
        if len(logs) > 50000:
            logs = logs[-50000:]
        return {"success": True, "logs": logs or "暂无日志"}
    except Exception as e:
        return {"success": False, "error": str(e), "logs": ""}


def update_active_mining_stats(**kwargs):
    """兼容旧调用"""
    patch = {}
    for k, v in kwargs.items():
        if k in {"comments", "dms", "leads", "skipped"}:
            cur = _read_disk_stats()
            patch[k] = int(cur.get(k, 0) or 0) + int(v)
        else:
            patch[k] = v
    _write_disk_stats(patch)


def _import_mining_module(name: str):
    import importlib
    import sys
    module_path = _module_dir()
    if not module_path:
        raise RuntimeError("active_mining 模块目录不存在")
    # 防命名空间污染：如果 sys.modules['classifier'] 被其他模块（如 asr_corpus）抢占，主动清理，确保加载 active_mining 自身版本
    if "classifier" in sys.modules:
        clf = sys.modules.get("classifier")
        clf_file = getattr(clf, "__file__", "") or ""
        if str(module_path) not in clf_file:
            del sys.modules["classifier"]
    if str(module_path) not in sys.path:
        sys.path.insert(0, str(module_path))
    return importlib.import_module(name)


def list_active_mining_leads(body=None):
    body = body or {}
    try:
        lead_store = _import_mining_module("lead_store")
        limit = int(body.get("limit") or 80)
        leads = lead_store.list_leads(
            limit=limit,
            status=str(body.get("status") or ""),
            dm_status=str(body.get("dm_status") or ""),
        )
        return {"success": True, "leads": leads, "total": len(leads)}
    except Exception as e:
        return {"success": False, "error": str(e), "leads": []}


def update_active_mining_lead(body=None):
    body = body or {}
    lead_id = str(body.get("id") or body.get("lead_id") or "")
    if not lead_id:
        return {"success": False, "error": "缺少 id"}
    patch = body.get("patch") if isinstance(body.get("patch"), dict) else {
        k: body[k] for k in ("status", "dm_status", "dm_draft", "note", "operator") if k in body
    }
    try:
        lead_store = _import_mining_module("lead_store")
        return lead_store.update_lead(lead_id, patch)
    except Exception as e:
        return {"success": False, "error": str(e)}


def get_active_mining_config(body=None):
    try:
        runtime_config = _import_mining_module("runtime_config")
        return {"success": True, "config": runtime_config.load_runtime_config()}
    except Exception as e:
        return {"success": False, "error": str(e), "config": {}}


def save_active_mining_config(body=None):
    body = body or {}
    patch = body.get("config") if isinstance(body.get("config"), dict) else body
    try:
        runtime_config = _import_mining_module("runtime_config")
        wanted_live = (patch.get("dry_run") is False) or (patch.get("auto_dm") is True)
        cfg = runtime_config.save_runtime_config(patch)
        locked = not runtime_config.live_outreach_accepted()
        if locked and wanted_live:
            return {
                "success": True,
                "config": cfg,
                "warning": "实发未验收，服务端仍强制 Dry-run 并关闭自动私信。验收后设置 ACTIVE_MINING_LIVE_OUTREACH_ACCEPTED=1 并重启 8899。",
                "message": "配置已保存（实发仍锁定）",
            }
        return {"success": True, "config": cfg, "message": "配置已保存（下次启动生效）"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def process_active_mining_dm_queue(body=None):
    """手动触发私信队列处理（dry-run 或 live 取决于配置）。"""
    body = body or {}
    account = str(body.get("account") or "1")
    limit = body.get("limit")
    # 手动处理队列时清掉掘客 STOP，避免残留 STOP 导致 0 处理
    try:
        if STOP_FILE.exists():
            STOP_FILE.unlink()
    except Exception:
        pass
    try:
        dm_sender = _import_mining_module("dm_sender")
        res = dm_sender.process_dm_queue(
            account=account,
            limit=int(limit) if limit else None,
            force=True,  # 仅绕过 AUTO_DM 关闭；未验收时 dm_sender 仍强制 dry-run
        )
        # 同步 dms 计数
        if res.get("sent"):
            update_active_mining_stats(dms=int(res["sent"]))
        return res if isinstance(res, dict) else {"success": True, "result": res}
    except Exception as e:
        return {"success": False, "error": str(e)}


def route(action: str, body=None):
    body = body or {}
    handlers = {
        "start_active_mining": start_active_mining,
        "stop_active_mining": stop_active_mining,
        "get_active_mining_stats": get_active_mining_stats,
        "get_active_mining_logs": get_active_mining_logs,
        "list_active_mining_leads": list_active_mining_leads,
        "update_active_mining_lead": update_active_mining_lead,
        "get_active_mining_config": get_active_mining_config,
        "save_active_mining_config": save_active_mining_config,
        "process_active_mining_dm_queue": process_active_mining_dm_queue,
    }
    fn = handlers.get(action)
    if not fn:
        return {"success": False, "error": f"Unknown active_mining action: {action}"}
    return fn(body)


def register_routes(app):
    def _wrap(fn):
        def view():
            from flask import jsonify, request
            body = request.get_json(silent=True) or {}
            return jsonify(fn(body))
        view.__name__ = fn.__name__ + "_view"
        return view

    app.add_url_rule("/api/start_active_mining", "start_active_mining", _wrap(start_active_mining), methods=["POST"])
    app.add_url_rule("/api/stop_active_mining", "stop_active_mining", _wrap(stop_active_mining), methods=["POST"])
    app.add_url_rule("/api/get_active_mining_stats", "get_active_mining_stats", _wrap(get_active_mining_stats), methods=["GET", "POST"])
    app.add_url_rule("/api/get_active_mining_logs", "get_active_mining_logs", _wrap(get_active_mining_logs), methods=["GET", "POST"])
