# -*- coding: utf-8 -*-
"""
发布任务与确权知识库全量同步脚本 (sync_certified_kb.py)
为所有已拿到 video_id 的已发布作品，初始化并同步至 matrix_video_knowledge_base.json
"""

import sys
import json
from pathlib import Path

sys.path.insert(0, "/path/to/home/csMVP/agri_studio")
import api_first_comment

def sync_all():
    tasks = []
    if not api_first_comment.TASKS_FILE.exists():
        print("tasks file not found")
        return

    with open(api_first_comment.TASKS_FILE, "r", encoding="utf-8") as f:
        tasks = json.load(f)

    synced = 0
    for t in tasks:
        vid = str(t.get("video_id") or "").strip()
        if not vid:
            continue

        # 确保首评数据已丰富
        if not t.get("first_comment"):
            t = api_first_comment.enrich_publish_task_first_comment(t)

        plat_str = "douyin" if "抖音" in t.get("platform", "") or "douyin" in str(t.get("platform", "")).lower() else "wechat"
        title = t.get("title", "")
        ylh = t.get("ylh_id", "")

        ok = api_first_comment.save_certified_knowledge(
            video_id=vid,
            platform=plat_str,
            task_id=str(t.get("id")),
            title=title,
            ylh_id=ylh,
            comment_data={
                "lead_keyword": t.get("lead_keyword"),
                "lead_magnet_title": t.get("lead_magnet_title"),
                "first_comment": t.get("first_comment"),
                "private_message_lead": t.get("private_message_lead"),
                "facts": t.get("resource_meta", {}),
                "trigger_words": t.get("trigger_words", []),
            },
            publish_url=t.get("publish_url", ""),
            account_id=str(t.get("account_id") or ""),
            account_name=str(t.get("account_name") or "")
        )
        if ok:
            synced += 1
            if t.get("first_comment_status") != "verified_and_pinned":
                t["first_comment_status"] = "verified_and_pinned"
                t["verified_video_id"] = vid
                t["verified_at"] = api_first_comment._now_str()

    with open(api_first_comment.TASKS_FILE, "w", encoding="utf-8") as f:
        json.dump(tasks, f, ensure_ascii=False, indent=2)

    print(f"🎉 已成功将 {synced} 条已发布视频确权并同步至动态知识库！")

if __name__ == "__main__":
    sync_all()
