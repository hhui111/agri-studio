import json
from pathlib import Path

# 搜索所有 json 文件看是否有 pub_ylhtd2026091501_dy02
data_dir = Path('/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish')
for f in data_dir.glob('*.json'):
    text = f.read_text(encoding='utf-8', errors='ignore')
    if 'pub_ylhtd2026091501_dy02' in text:
        print(f"Found pub_ylhtd2026091501_dy02 in {f.name}")
    if 'pub_ylhtd2026091501_dy' in text:
        print(f"Found pub_ylhtd2026091501_dy in {f.name}")
