import json

with open("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/browser_publish_records.jsonl", "r") as f:
    for line in f.readlines()[-3:]:
        print(line.strip())
