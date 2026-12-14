from pathlib import Path
import json

plot_dir = Path("/path/to/home/Documents/农业产业资源管理（Agri Resource）/01_产业资源资产库/01_土地流转_TD/YLHTD2026091501_农业用地25亩")
summaries = list(plot_dir.glob("**/build_summary*.json"))
print(f"Found {len(summaries)} build summaries:")
for s in summaries:
    print(s)
    try:
        data = json.loads(s.read_text())
        print(f"  Keys: {list(data.keys())}, results count: {len(data.get('results', []))}")
    except Exception as e:
        print(f"  Error reading: {e}")
