from pathlib import Path

text = Path("/path/to/home/csMVP/agri_studio/api_matrix_publish.py").read_text(encoding="utf-8")
lines = text.splitlines()

for idx, line in enumerate(lines):
    if "reconcile_expired_schedule_times" in line:
        print(f"L{idx+1}: {line.strip()[:100]}")
