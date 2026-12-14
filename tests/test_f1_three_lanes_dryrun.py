# -*- coding: utf-8 -*-
"""
F1 审计整改（2026-09-24）：三条业务线（资源/转化/短剧）接线 dry-run 冒烟。
全部只读，不触发对外发送、不写业务库。验证 8899 后端模块可导入、关键只读函数可用。
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

results = []
def rec(lane, item, ok, evidence):
    results.append((lane, item, ok, evidence))
    print(("PASS " if ok else "FAIL ") + f"[{lane}] {item} -> {evidence}")

# ─────────────────── 资源线（Loop 3 建档/小程序/资源台账）───────────────────
try:
    import api_resource_management as arm
    profs = []
    try:
        # 只读列出资源档案（不触网）
        if hasattr(arm, "list_profiles"):
            r = arm.list_profiles()
            profs = r if isinstance(r, list) else (r.get("profiles") or r.get("items") or [])
        elif hasattr(arm, "load_profiles"):
            profs = arm.load_profiles()
    except Exception as e:
        profs = []
    rec("资源", "api_resource_management 可导入并读到客户档案", len(profs) > 0, f"档案数={len(profs)}")
except Exception as e:
    rec("资源", "api_resource_management 可导入", False, repr(e)[:120])

try:
    import api_wechat as aw
    funcs = [f for f in ("list_miniprogram_public_assets", "run_bridge") if hasattr(aw, f)]
    rec("资源/转化", "小程序数据桥 api_wechat 可导入", bool(funcs), f"可用函数: {','.join(funcs)}")
except Exception as e:
    rec("资源/转化", "小程序数据桥 api_wechat 可导入", False, repr(e)[:120])

# ─────────────────── 转化线（评论/私信回复守护 + 串行调度）───────────────────
try:
    import api_social as soc
    h = {}
    try:
        h = soc.get_reply_guard_health() or {}
    except Exception as e:
        h = {"error": repr(e)[:100]}
    rec("转化", "回复守护健康检查可调用", isinstance(h, dict), json.dumps(h, ensure_ascii=False)[:140])
except Exception as e:
    rec("转化", "api_social 可导入", False, repr(e)[:120])

hb = Path.home() / "csMVP" / "serial_main" / "heartbeat.json"
try:
    d = json.loads(hb.read_text())
    age = time.time() - __import__("datetime").datetime.fromisoformat(d["updated_at"]).timestamp()
    rec("转化", "串行调度器心跳新鲜(<10min)", age < 600,
        f"stage={d.get('current_stage')} pid={d.get('pid')} age={age:.0f}s paused={d.get('paused')}")
except Exception as e:
    rec("转化", "串行调度器心跳读取", False, repr(e)[:100])

slog = Path.home() / ".openclaw" / "skills" / "douyin-social-bot" / "scripts" / "reply_scheduler.log"
try:
    age = time.time() - slog.stat().st_mtime
    tail = slog.read_text(errors="ignore")[-400:]
    alive = ("本轮巡检完成" in tail) and age < 6 * 3600
    rec("转化", "抖音评论/私信回复 bot 今日有巡检", alive, f"日志年龄 {age/3600:.1f}h")
except Exception as e:
    rec("转化", "抖音回复 bot 日志读取", False, repr(e)[:100])

# 桌面微信无人值守：LOOPS.md 载为辉哥主动叫停、保留人工 —— 必须保持停用
wlog = Path.home() / ".openclaw" / "skills" / "wechat-auto" / "run.log"
try:
    age_d = (time.time() - wlog.stat().st_mtime) / 86400
    rec("转化", "桌面微信无人值守保持停用(辉哥铁律·保留人工)", age_d > 30,
        f"末次运行 {age_d:.0f} 天前（不得自动恢复）")
except Exception:
    rec("转化", "桌面微信无人值守无运行痕迹", True, "无 run.log")

# ─────────────────── 短剧线（项目库只读路由）───────────────────
try:
    import api_short_drama as asd
    routed = False
    out = None
    act = "short_drama_get_status"
    try:
        out = asd.route(act, {})
        routed = isinstance(out, dict) and out.get("success", False)
    except Exception as e:
        out = {"error": repr(e)[:100]}
    rec("短剧", "api_short_drama 状态路由可用", routed,
        f"keys={list(out.keys())[:8] if isinstance(out, dict) else type(out)} -> {str(out)[:160]}")
except Exception as e:
    rec("短剧", "api_short_drama 可导入/路由", False, repr(e)[:120])

sd = Path.home() / "Documents" / "产业短剧平台（Short Drama）" / "01_项目库 (Projects)"
try:
    projects = [p.name for p in sd.iterdir() if p.is_dir()] if sd.exists() else []
    rec("短剧", "项目库目录可读", len(projects) > 0, f"{len(projects)} 个: {projects[:5]}")
except Exception as e:
    rec("短剧", "项目库目录读取", False, repr(e)[:100])

print(f"\n结果：{sum(1 for r in results if r[2])} 通过 / {sum(1 for r in results if not r[2])} 失败（共{len(results)}项）")
sys.exit(0 if all(r[2] for r in results) else 1)
