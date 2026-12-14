from pathlib import Path

js_files = list(Path("/path/to/home/csMVP/agri_studio/web/static/js").rglob("*.js"))
for f in js_files:
    text = f.read_text(encoding="utf-8")
    for keyword in ["ACCOUNT_PEAK_SLOTS", "11:30", "publish_time"]:
        if keyword in text:
            print(f"{f.name} contains {keyword}")
            break
