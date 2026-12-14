from pathlib import Path

STUDIO_DIR = Path("/path/to/home/csMVP/agri_studio")
with open(STUDIO_DIR / "api_matrix_publish.py", "r", encoding="utf-8") as f:
    text = f.read()

pos = text.find("def list_publishable_videos")
if pos != -1:
    print(text[pos:pos+1500])
