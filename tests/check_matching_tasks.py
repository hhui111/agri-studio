import json
from pathlib import Path
import sys

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import api_matrix_publish

tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])

vps = [
    "/path/to/home/Documents/农业产业资源管理（Agri Resource）/01_产业资源资产库/01_土地流转_TD/YLHTD2026091501_农业用地25亩/04_混剪成片与发布记录/YLHTD2026091501_抖音推广01_实景直推_青白江25亩净地半年付.mp4",
    "/path/to/home/Documents/农业产业资源管理（Agri Resource）/01_产业资源资产库/01_土地流转_TD/YLHTD2026091501_农业用地25亩/04_混剪成片与发布记录/YLHTD2026091501_抖音推广02_算账对比_半年付省一半启动金.mp4",
    "/path/to/home/Documents/农业产业资源管理（Agri Resource）/01_产业资源资产库/01_土地流转_TD/YLHTD2026091501_农业用地25亩/04_混剪成片与发布记录/YLHTD2026091501_抖音推广03_交地避坑_3项硬指标现场实勘.mp4",
    "/path/to/home/Documents/农业产业资源管理（Agri Resource）/01_产业资源资产库/01_土地流转_TD/YLHTD2026091501_农业用地25亩/04_混剪成片与发布记录/YLHTD2026091501_抖音推广04_同城急寻_替青白江陈哥找种地人.mp4",
]

for idx, vp in enumerate(vps, 1):
    matched = [t for t in tasks if t.get("video_path") == vp]
    print(f"\n=== Video 0{idx} matched {len(matched)} tasks ===")
    for m in matched:
        print(f"  id: {m.get('id')}, status: {m.get('status')}, platform: {m.get('platform')}, created_at: {m.get('created_at')}, updated_at: {m.get('updated_at')}, published_at: {m.get('published_at')}")
