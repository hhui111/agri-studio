from PIL import ImageFont
from pathlib import Path

fonts_to_try = [
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/Supplemental/Songti.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"
]

for fp in fonts_to_try:
    if Path(fp).exists():
        try:
            f = ImageFont.truetype(fp, 36)
            print("Loaded:", fp)
        except Exception as e:
            print("Failed to load", fp, "-", e)
    else:
        print("Missing:", fp)
