# -*- coding: utf-8 -*-
"""F1 启动器离线单测：重试/失败/护栏纯逻辑路径，不触生产总控、不触网。"""
import importlib.util
import sys
from pathlib import Path

LAUNCHER = Path.home() / ".hermes" / "scripts" / "start_serial_scheduler.py"
spec = importlib.util.spec_from_file_location("serial_launcher", LAUNCHER)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

passed, failed = [], []
def check(name, cond):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name)

waited = []
mod.time.sleep = lambda s: waited.append(s)  # 去掉真实等待

# 1) 首次 Chrome 冷启动失败、第二次成功
calls = {"n": 0}
def flaky():
    calls["n"] += 1
    return {"success": False, "error": "真实 Chrome 守护失败，12s 内未检测到主进程"} if calls["n"] == 1 \
        else {"success": True, "message": "✅ 串行调度已启动"}
rc, resp = mod.start_with_retry(flaky, sleep_fn=lambda s: waited.append(s))
check("首次失败重试后成功 → rc=0", rc == 0 and calls["n"] == 2 and resp["success"])
check("重试间隔 30s", waited == [30])

# 2) 三次全失败
waited.clear(); calls["n"] = 0
rc, resp = mod.start_with_retry(lambda: (calls.__setitem__("n", calls["n"] + 1),
                                         {"success": False, "error": "chrome fail"})[1],
                                sleep_fn=lambda s: waited.append(s))
check("三次失败 → rc=1 且恰好3次", rc == 1 and calls["n"] == 3 and len(waited) == 2)

# 3) 真实护栏：当前生产总控在运行
g = mod.already_running()
check("真实护栏识别运行中的总控", bool(g and g.get("already_running")))

# 4) 死 pid 的心跳不应被误判为运行（造临时假心跳）
import json as _json, os, time as _time
from datetime import datetime as _dt
hb = Path.home() / "csMVP" / "serial_main" / "heartbeat.json"
orig = hb.read_text()
try:
    hb.write_text(_json.dumps({"pid": 999999, "updated_at": _dt.now().isoformat(),
                               "current_stage": "fake"}), encoding="utf-8")
    assert mod.already_running() is None
    check("死 pid 心跳 → 不判运行（放行启动）", True)
finally:
    hb.write_text(orig, encoding="utf-8")
assert mod.already_running().get("already_running")  # 真心跳恢复
check("真心跳恢复后仍正确识别", True)

print(f"\n结果：{len(passed)} 通过 / {len(failed)} 失败")
sys.exit(1 if failed else 0)
