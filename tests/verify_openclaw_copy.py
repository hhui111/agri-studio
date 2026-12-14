with open("/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts/api_matrix_publish.py", "r", encoding="utf-8") as f:
    content = f.read()

print("openclaw api_matrix_publish has _parse_ts_epoch:", "_parse_ts_epoch" in content)
print("openclaw api_matrix_publish has pub_epoch > 0.0:", "pub_epoch > 0.0" in content)
