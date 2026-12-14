#!/usr/bin/env python3
from PIL import Image, ImageDraw, ImageFont
from pathlib import Path

font_path = "/System/Library/Fonts/PingFang.ttc"
if not Path(font_path).exists():
    font_path = "/System/Library/Fonts/Hiragino Sans GB.ttc"

def main():
    print("Testing subtitle design with rounded capsule...")
    
    # Create empty transparent overlay
    ov = Image.new("RGBA", (1080, 1920), (0,0,0,0))
    od = ImageDraw.Draw(ov)
    
    font_sub = ImageFont.truetype(font_path, 42)
    sub = "四川成都温江高标准水田正式对外招商啦！"
    
    # Calculate bounding box
    bbox = od.textbbox((540, 1780), sub, font=font_sub, anchor="mm")
    pad_x = 30
    pad_y = 15
    box = [bbox[0] - pad_x, bbox[1] - pad_y, bbox[2] + pad_x, bbox[3] + pad_y]
    
    # Draw rounded rectangle
    od.rounded_rectangle(box, radius=20, fill=(0, 0, 0, 130))
    # Draw text
    od.text((540, 1780), sub, font=font_sub, fill="white", anchor="mm")
    
    # Save to file
    out_path = Path("/tmp/subtitle_style_test.png")
    ov.save(str(out_path))
    print("Successfully generated subtitle test image:", out_path.exists())

if __name__ == "__main__":
    main()
