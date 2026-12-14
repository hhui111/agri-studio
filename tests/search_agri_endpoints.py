from pathlib import Path

content = Path("/path/to/home/csMVP/agri_studio/agri_studio.py").read_text(encoding="utf-8")
for i, line in enumerate(content.splitlines(), 1):
    if any(k in line.lower() for k in ["reload", "restart", "shutdown", "exit", "matrix_real_shot"]):
        print(f"{i:5d}: {line[:100]}")
