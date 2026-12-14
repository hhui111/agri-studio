from pathlib import Path

log_file = Path("/path/to/home/csMVP/agri_studio/agri_studio.log")
lines = log_file.read_text(encoding="utf-8", errors="ignore").splitlines()
for line in lines[-25:]:
    print(line)
