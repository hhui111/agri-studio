# -*- coding: utf-8 -*-
"""F6 验证：视觉审核看板合并现行 Gemini 评审源 + 数据时效告警。只读真实数据，不改文件。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import api_daily_ops as ops  # noqa: E402

passed, failed = [], []
def check(name, cond):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name)

r = ops.visual_audit_stats()
check("接口返回 success", r.get("success") is True)
st = r["stats"]
print("总量:", st["total"], "| 均分:", st["avg_score"], "| 通过率:", st["pass_rate"])
print("sources:", st["sources"])
print("latest_at:", st["latest_at"], "| age_hours:", st["age_hours"], "| stale:", st["data_stale"])
print("warning:", st["warning"])
print("daily_trend 末尾3天:", st["daily_trend"][-3:])

srcs = {s["source"]: s for s in st["sources"]}
check("含旧 VLM 源", "ai_media_vlm" in srcs)
check("含现行 Gemini 发布评审源", "gemini_publish_review" in srcs)
check("Gemini 源记录数>0（184条量级）", srcs.get("gemini_publish_review", {}).get("count", 0) > 50)
check("总量 = 两源之和", st["total"] == sum(s["count"] for s in st["sources"]))
# 今天（09-24）最新记录是 09-23，age 应 <48h，不 stale
check("时效判定正确（最新09-23距今<48h => not stale）", st["data_stale"] is False)
check("9月趋势有点位（合并源生效）", any(d["date"] >= "2026-09-20" for d in st["daily_trend"]))
check("均分在合理区间 0-100", 0 <= st["avg_score"] <= 100)

print(f"\n结果：{len(passed)} 通过 / {len(failed)} 失败")
sys.exit(1 if failed else 0)
