with open("/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts/agri_studio.py", "r", encoding="utf-8") as f:
    for idx, line in enumerate(f, 1):
        if line.startswith("@app.route") or line.startswith("@app.post"):
            print(f"{idx}: {line.strip()}")
