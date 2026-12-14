#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 mix_jobs.json 的历史快照重合成一条视频（用当前最新代码）。

用法：
    python rerender_from_job.py <job_id>

原理：create_fast_mix_job 已把整条任务（标题/话题/文案/素材路径/字幕样式/封面配置）
深拷贝进 job["params"]，AI 素材未合格确认前不会被核销删除，因此可无损重合成。
直接调用 generate_fast_mix（同步版），产出新成片。
"""
import sys
import json
from pathlib import Path

import api_matrix_publish as m


def main():
    if len(sys.argv) < 2:
        print("用法: python rerender_from_job.py <job_id>")
        sys.exit(1)
    job_id = sys.argv[1].strip()

    jobs = json.loads(Path(m.MIX_JOBS_FILE).read_text("utf-8"))
    job = jobs.get(job_id)
    if not job:
        print(f"❌ 找不到 job: {job_id}")
        sys.exit(2)

    params = job.get("params") or {}
    rows = params.get("rows") or []
    if not rows:
        print("❌ 该 job 快照里没有 rows，无法重合成")
        sys.exit(3)

    for r in rows:
        print(f"🎬 重合成标题: {r.get('title')}")

    # 素材存活校验（未核销的 AI 素材应仍在磁盘）
    for r in rows:
        for p in (r.get("raw") or {}).get("material_paths") or []:
            fp = Path(p).expanduser()
            print(("  ✅存活 " if fp.exists() else "  ❌丢失 ") + str(fp))

    # 直接同步重合成（走最新代码：标题数字保护 + TTS 年份逐位念）
    kwargs = {
        "rows": rows,
        "template_id": params.get("template_id", "ai_speed"),
        "bgm_dir": params.get("bgm_dir", ""),
        "material_items": params.get("material_items"),
        "schedule": False,  # 只重合成，不重新排期发布
        "account_ids": [],
        "publish_time": params.get("publish_time", ""),
        "transition_style": params.get("transition_style", "all"),
        "voice_role_id": params.get("voice_role_id", "random"),
        "subtitle_style": params.get("subtitle_style"),
        "subtitle_style_preset_key": params.get("subtitle_style_preset_key"),
        "subtitle_style_presets": params.get("subtitle_style_presets"),
        "cover_cfg_override": params.get("cover_cfg_override"),
    }
    result = m.generate_fast_mix(**kwargs)
    print("=" * 50)
    print("重合成结果:")
    for res in (result.get("results") or []):
        print(f"  成片: {res.get('name')}")
        print(f"  success: {res.get('success')}  status: {res.get('status')}")
        print(f"  video_path: {res.get('video_path')}")
    print("batch_id:", result.get("batch_id"))


if __name__ == "__main__":
    main()
