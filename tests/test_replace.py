from pathlib import Path
import os
import tempfile

target = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish/test_dummy.json")
target.write_text("initial", encoding="utf-8")
print("Target created:", target.exists())

fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
print("tmp_name created:", tmp_name)

try:
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("replaced_content")
    print("wrote to tmp")
    Path(tmp_name).replace(target)
    print("replace succeeded!")
    print("target content:", target.read_text(encoding="utf-8"))
except Exception as e:
    print("Error during replace:", type(e), e)
finally:
    if target.exists():
        target.unlink()
    if Path(tmp_name).exists():
        Path(tmp_name).unlink()
