import os
from pathlib import Path
import unicodedata

dir_path = Path.home() / "ComfyUI" / "output"
files = os.listdir(dir_path)

print("Checking files...")
for f in files:
    if "草莓" in f:
        print(f"File found: {f}")
        
name = "agri_草莓种植基质选择技术_1773198731_0_00001_.png"
p1 = dir_path / name

print(f"Path using exactly string from API: {p1}")
print(f"exists(): {p1.exists()}")

import glob
print(f"glob test: {glob.glob(str(dir_path / '*1773198731*'))}")
