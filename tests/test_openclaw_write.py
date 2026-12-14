from pathlib import Path
import json

p = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/test_write.json")
try:
    p.write_text(json.dumps({"test": 123}))
    print("Write succeeded!")
    print("Read back:", p.read_text())
    p.unlink()
    print("Unlink succeeded!")
except Exception as e:
    print("Failed:", e)
