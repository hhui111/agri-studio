#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""安全重启 8899（agri_studio）。

重启前先做两项检查，不通过就不重启：
1. 没有合成或发布任务在跑（合成线程在 Studio 进程内，重启会直接杀掉）；
2. 核心文件没有语法错误和未定义变量（曾因 NameError 让 6 条发布全部失败）。

用法：
  restart_8899.py            检查通过后重启
  restart_8899.py --check    只检查，不重启
  restart_8899.py --force    跳过“任务在跑”检查（代码检查不可跳过）
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

STUDIO_DIR = Path(__file__).resolve().parent
LAUNCHD_LABEL = "com.csmvp.agri.studio"
HEALTH_URL = "http://127.0.0.1:8899/api/health"
STATE_FILE = Path("/tmp/real_shot_4promos_active_state.json")
CORE_FILES = [
    STUDIO_DIR / "agri_studio.py",
    STUDIO_DIR / "api_browser_publish.py",
    STUDIO_DIR / "api_matrix_publish.py",
    STUDIO_DIR / "real_shot_promo_engine.py",
    STUDIO_DIR / "real_shot_dedup.py",
    STUDIO_DIR.parent / "publish_draft.py",
]


def active_jobs():
    """返回正在进行的任务描述，空列表表示可以重启。"""
    jobs = []
    try:
        req = urllib.request.Request(
            "http://127.0.0.1:8899/api",
            data=json.dumps({"action": "matrix_real_shot_4promos_status"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            state = json.load(resp)
    except Exception:
        # Studio 没响应时看状态文件，但进程已不在的话也没什么可保护的
        try:
            state = json.loads(STATE_FILE.read_text("utf-8"))
        except Exception:
            state = {}
        state = {} if not listener_pids() else state
    if state.get("status") == "running":
        jobs.append(f"路径A合成中：{state.get('ylh_id')} {state.get('progress')}%")

    # 路径B知识视频合成检查
    try:
        req_b = urllib.request.Request(
            "http://127.0.0.1:8899/api",
            data=json.dumps({"action": "matrix_knowledge_video_status"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req_b, timeout=5) as resp_b:
            state_b = json.load(resp_b)
        if state_b.get("status") == "running":
            jobs.append(f"路径B知识视频合成中：{state_b.get('series_title') or state_b.get('series_id')} ({state_b.get('progress')}%)")
    except Exception:
        kb_state_file = STUDIO_DIR / "output" / "knowledge_video_active_state.json"
        try:
            state_b = json.loads(kb_state_file.read_text("utf-8"))
            if state_b.get("status") == "running" and listener_pids():
                jobs.append(f"路径B知识视频合成中：{state_b.get('series_title') or state_b.get('series_id')} ({state_b.get('progress')}%)")
        except Exception:
            pass

    # 路径B知识视频合成检查
    try:
        req_b = urllib.request.Request(
            "http://127.0.0.1:8899/api",
            data=json.dumps({"action": "matrix_knowledge_video_status"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req_b, timeout=5) as resp_b:
            state_b = json.load(resp_b)
        if state_b.get("status") == "running":
            jobs.append(f"路径B知识视频合成中：{state_b.get('series_title') or state_b.get('series_id')} ({state_b.get('progress')}%)")
    except Exception:
        kb_state_file = STUDIO_DIR / "output" / "knowledge_video_active_state.json"
        try:
            state_b = json.loads(kb_state_file.read_text("utf-8"))
            if state_b.get("status") == "running" and listener_pids():
                jobs.append(f"路径B知识视频合成中：{state_b.get('series_title') or state_b.get('series_id')} ({state_b.get('progress')}%)")
        except Exception:
            pass
    found = subprocess.run(["pgrep", "-fl", "publish_draft.py"], capture_output=True, text=True).stdout.strip()
    if found:
        jobs.append(f"发布进程运行中：{found.splitlines()[0][:80]}")
    return jobs


def preflight():
    """语法和未定义变量检查，返回错误文本，空串表示通过。"""
    files = [str(p) for p in CORE_FILES if p.exists()]
    ruff = shutil.which("ruff") or "/opt/miniconda3/bin/ruff"
    if Path(ruff).exists():
        res = subprocess.run([ruff, "check", "--select", "F821,F823,E9", "--no-cache", *files],
                             capture_output=True, text=True)
        return "" if res.returncode == 0 else (res.stdout or res.stderr)[-3000:]
    res = subprocess.run([sys.executable, "-m", "py_compile", *files], capture_output=True, text=True)
    return "" if res.returncode == 0 else res.stderr[-3000:]


def listener_pids():
    out = subprocess.run(["lsof", "-nP", "-t", "-iTCP:8899", "-sTCP:LISTEN"], capture_output=True, text=True).stdout
    return [int(p) for p in out.split() if p.isdigit()]


def main():
    args = set(sys.argv[1:])
    problems = preflight()
    if problems:
        print("❌ 代码检查未通过，不重启：\n" + problems)
        return 2
    print("✅ 代码检查通过")
    jobs = active_jobs()
    if jobs and "--force" not in args:
        print("❌ 有任务在跑，不重启（等任务结束，或确认可以中断后加 --force）：")
        for job in jobs:
            print("  - " + job)
        return 3
    print("✅ 没有任务在跑" if not jobs else f"⚠️ 强制重启，将中断：{jobs}")
    if "--check" in args:
        return 0

    # 只结束监听进程。不要按端口杀全部连接，那会误杀连着 8899 的浏览器和其他程序。
    for pid in listener_pids():
        print(f"结束 Studio 进程 {pid}")
        os.kill(pid, signal.SIGTERM)
    for _ in range(20):
        if not listener_pids():
            break
        time.sleep(0.5)
    else:
        for pid in listener_pids():
            os.kill(pid, signal.SIGKILL)
        time.sleep(1)

    subprocess.run(["launchctl", "kickstart", f"gui/{os.getuid()}/{LAUNCHD_LABEL}"], check=False)
    for _ in range(40):
        time.sleep(1)
        try:
            with urllib.request.urlopen(HEALTH_URL, timeout=2) as resp:
                if resp.status == 200:
                    print(f"✅ 8899 已恢复，进程 {listener_pids()}")
                    return 0
        except Exception:
            pass
    print("❌ 40 秒内 8899 没有恢复，请看 launchd 日志")
    return 1


if __name__ == "__main__":
    sys.exit(main())
