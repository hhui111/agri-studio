import json
from pathlib import Path
from datetime import datetime
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

# Load jobs and existing tasks
jobs = api_matrix_publish._read_json(api_matrix_publish.MIX_JOBS_FILE, {})
job = jobs.get("job_ylhtd2026091501_douyin4_latest", {})
results = (job.get("result") or {}).get("results", [])

tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])

video_metas = [
    {
        "idx": 1,
        "lead_keyword": "【合同】",
        "lead_magnet_title": "《坚守耕地红线自查表与流转合同避坑条款》",
        "private_message_lead": "老铁好！看到你在政策与合同避坑视频下的留言。为您送上《坚守耕地红线自查清单与土地流转合同排雷范本》，帮您逐条排查设施备案、退租补偿与不可抗力条款，签长约也能安心无忧！",
        "dy_publish_time": "2026-10-29 11:30:00",
        "wx_publish_time": "2026-10-29 19:30:00",
        "resource_meta": {
            "area": "25亩",
            "location": "青白江城厢镇",
            "soil_type": "水田",
            "rent_price": "800",
            "payment_term": "支持半年一付",
            "rent_free": "可谈整地免租期",
            "delivery_standard": "晚稻刚收割完，地面干净直接下种",
            "infrastructure": [
                "地下水、蓄水池、紧邻秀川河（村社协调自流灌溉与提灌）",
                "三相动力电已通，村社负责协助接电"
            ],
            "risk_points": [
                "严格遵守耕地保护与非农化底线，承租须走正规村集体网签流转合同"
            ],
            "crop_suggestions": [],
            "ylh_id": "YLHTD2026091501"
        }
    },
    {
        "idx": 2,
        "lead_keyword": "【算账】",
        "lead_magnet_title": "《地块产业适种模型与大棚基建测算Excel》",
        "private_message_lead": "老铁好！看到你在产业规划与经营算账视频下的留言。已为您准备好《地块适种模型推荐与全周期经营测算Excel表》，涵盖大棚造价预算、肥料人工配比及保本产量测算公式，帮您把每一分投资都算得明明白白！",
        "dy_publish_time": "2026-10-30 11:30:00",
        "wx_publish_time": "2026-10-30 19:30:00",
        "resource_meta": {
            "area": "25亩",
            "location": "青白江城厢镇",
            "soil_type": "水田",
            "rent_price": "800元/亩/年",
            "payment_term": "支持半年一付",
            "rent_free": "可谈整地免租期",
            "delivery_standard": "业主陈哥直签无中介差价",
            "infrastructure": [
                "临河常态自流排灌，水渠通畅",
                "三相动力电已通，村社负责协助接电"
            ],
            "risk_points": [
                "签约前务必核对村集体备案权属证明与合同代持防坑条款"
            ],
            "crop_suggestions": [],
            "ylh_id": "YLHTD2026091501"
        }
    },
    {
        "idx": 3,
        "lead_keyword": "【实勘】",
        "lead_magnet_title": "《全要素客观实勘测绘档案与水电路排查表》",
        "private_message_lead": "老铁好！看到你在客观实勘视频下的留言。为您送上《全要素客观实勘测绘档案与水电路排查表》，包含地块实测四至、高低落差、排灌暗渠及三相电容量。如需安排实地勘察或查看更多地块档案随时沟通！",
        "dy_publish_time": "2026-10-31 11:30:00",
        "wx_publish_time": "2026-10-31 19:30:00",
        "resource_meta": {
            "area": "25亩",
            "location": "青白江城厢镇",
            "soil_type": "水田",
            "rent_price": "800元/亩/年",
            "payment_term": "支持半年一付",
            "rent_free": "可谈整地免租期",
            "delivery_standard": "旋耕机、收割机进出便利，机耕道宽阔",
            "infrastructure": [
                "临河常态自流排灌，水渠通畅",
                "机耕道直达田头，大车无障碍掉头",
                "三相动力电已通"
            ],
            "risk_points": [
                "签约前务必核对村集体备案权属证明与合同代持防坑条款"
            ],
            "crop_suggestions": [],
            "ylh_id": "YLHTD2026091501"
        }
    },
    {
        "idx": 4,
        "lead_keyword": "【自检】",
        "lead_magnet_title": "《三农规模种植接手土地10项必查清单》",
        "private_message_lead": "老铁好！感谢在视频下留言。送您一份《农村规模流转土地10项必查自检清单》，帮助排查权属、排灌、电网和农机通行等常见隐患，如需了解该视频地块详情随时沟通！",
        "dy_publish_time": "2026-11-01 11:30:00",
        "wx_publish_time": "2026-11-01 19:30:00",
        "resource_meta": {
            "area": "25亩",
            "location": "青白江城厢镇",
            "soil_type": "水田",
            "rent_price": "800",
            "payment_term": "支持半年一付",
            "rent_free": "免租整地期好商量",
            "delivery_standard": "秋收打谷净地交付，无权属纠纷",
            "infrastructure": [
                "地下水、蓄水池、紧邻秀川河（村社协调自流灌溉与提灌）",
                "三相动力电已通，村社负责协助接电"
            ],
            "risk_points": [
                "严格遵守耕地保护与非农化底线，承租须走正规村集体网签流转合同"
            ],
            "crop_suggestions": [],
            "ylh_id": "YLHTD2026091501"
        }
    }
]

common_triggers = [
    "合同", "实勘", "算账", "档案", "测算", "模型", "红线", "资料", "自检", "清单",
    "多少钱", "租金", "在哪", "位置", "电话", "微信", "联系", "合规", "报备", "免租期",
    "水电路", "动力电", "黑沙土", "大棚", "25亩", "青白江城厢镇"
]

target_task_ids = set()
new_eight_tasks = []

now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
now_iso = datetime.now().isoformat()

for r in results:
    vp = str(r.get("video_path"))
    idx = 1
    if "推广02" in vp: idx = 2
    elif "推广03" in vp: idx = 3
    elif "推广04" in vp: idx = 4

    meta = video_metas[idx - 1]
    tid_dy = f"pub_ylhtd2026091501_dy{idx:02d}"
    tid_wx = f"pub_ylhtd2026091501_wx{idx:02d}"
    target_task_ids.add(tid_dy)
    target_task_ids.add(tid_wx)

    synth_time = r.get("synthesized_at") or now_str

    task_dy = {
        "id": tid_dy,
        "job_id": "job_ylhtd2026091501_douyin4_latest",
        "title": r.get("title"),
        "copywriting": r.get("copywriting"),
        "clauses": r.get("clauses", []),
        "voice": r.get("voice"),
        "voice_name": r.get("voice_name"),
        "voice_role": r.get("voice_role"),
        "bgm": r.get("bgm"),
        "bgm_name": r.get("bgm_name"),
        "bgm_path": r.get("bgm_path"),
        "topic": r.get("topic"),
        "first_comment": r.get("first_comment"),
        "video_path": vp,
        "cover_path": str(r.get("cover_path")),
        "media_id": r.get("media_id"),
        "poster_url": r.get("poster_url"),
        "platform": "抖音",
        "platform_key": "douyin",
        "account_id": "dy_yulinghui_center",
        "account_key": "douyin_1",
        "account_name": "芋灵辉·农业信息咨询中心",
        "slot": str(idx),
        "status": "待发布",
        "publish_time": meta["dy_publish_time"],
        "created_at": synth_time,
        "synthesized_at": synth_time,
        "updated_at": now_iso,
        "ylh_id": "YLHTD2026091501",
        "score": 100,
        "publish_eligible": True,
        "lead_keyword": meta["lead_keyword"],
        "lead_magnet_title": meta["lead_magnet_title"],
        "private_message_lead": meta["private_message_lead"],
        "resource_meta": meta["resource_meta"],
        "trigger_words": common_triggers,
        "first_comment_status": "pending"
    }

    task_wx = {
        "id": tid_wx,
        "job_id": "job_ylhtd2026091501_douyin4_latest",
        "title": r.get("title"),
        "copywriting": r.get("copywriting"),
        "clauses": r.get("clauses", []),
        "voice": r.get("voice"),
        "voice_name": r.get("voice_name"),
        "voice_role": r.get("voice_role"),
        "bgm": r.get("bgm"),
        "bgm_name": r.get("bgm_name"),
        "bgm_path": r.get("bgm_path"),
        "topic": r.get("topic"),
        "first_comment": r.get("first_comment"),
        "video_path": vp,
        "cover_path": str(r.get("cover_path")),
        "media_id": r.get("media_id"),
        "poster_url": r.get("poster_url"),
        "platform": "视频号",
        "platform_key": "wechat",
        "account_id": "wx_yulinghui_center",
        "account_key": "wechat_1",
        "account_name": "芋灵辉.农业信息咨询中心",
        "slot": str(idx),
        "status": "待发布",
        "publish_time": meta["wx_publish_time"],
        "created_at": synth_time,
        "synthesized_at": synth_time,
        "updated_at": now_iso,
        "ylh_id": "YLHTD2026091501",
        "score": 100,
        "publish_eligible": True,
        "lead_keyword": meta["lead_keyword"],
        "lead_magnet_title": meta["lead_magnet_title"],
        "private_message_lead": meta["private_message_lead"],
        "resource_meta": meta["resource_meta"],
        "trigger_words": common_triggers,
        "first_comment_status": "pending"
    }

    new_eight_tasks.extend([task_dy, task_wx])

print(f"Target task IDs to add: {len(target_task_ids)}")
print(f"New tasks generated: {len(new_eight_tasks)}")
for t in new_eight_tasks:
    print(f"  Generated: {t['id']} | {t['platform']}")

# Filter existing tasks
filtered_tasks = [t for t in tasks if str(t.get("id")) not in target_task_ids]
combined_tasks = new_eight_tasks + filtered_tasks

print(f"Combined total: {len(combined_tasks)}")

# Write to file
api_matrix_publish._write_json(api_matrix_publish.TASKS_FILE, combined_tasks)

# Verify immediately
read_back = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
print(f"Read back total: {len(read_back)}")
for tid in target_task_ids:
    found = any(t.get("id") == tid for t in read_back)
    print(f"  Verifying {tid}: {found}")
