#!/usr/bin/env python3
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

# Load font
font_path = "/System/Library/Fonts/PingFang.ttc"
if not Path(font_path).exists():
    font_path = "/System/Library/Fonts/Hiragino Sans GB.ttc"

def make_gradient(size, color1, color2):
    # Create a vertical gradient
    base = Image.new("RGBA", size, color1)
    top = Image.new("RGBA", size, color2)
    mask = Image.new("L", size)
    for y in range(size[1]):
        mask.paste(int(255 * (y / size[1])), (0, y, size[0], y+1))
    return Image.alpha_composite(base, Image.composite(top, base, mask))

def generate_cover_slide(title, bg_path, logo_path, out_path):
    # 1. Background
    if bg_path and Path(bg_path).exists():
        img = Image.open(bg_path).convert("RGBA")
        # Crop to 1080x1920
        w, h = img.size
        tr = 1080/1920
        if w/h > tr:
            nw = int(h*tr)
            img = img.crop(((w-nw)//2, 0, (w+nw)//2, h))
        else:
            nh = int(w/tr)
            img = img.crop((0, (h-nh)//2, w, (h+nh)//2))
        img = img.resize((1080, 1920), Image.LANCZOS)
    else:
        # Fallback to dark green gradient
        img = make_gradient((1080, 1920), (12, 45, 28, 255), (25, 80, 50, 255))
    
    # 2. Glassmorphism overlay card (semi-transparent white/black with blur look)
    overlay = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    
    # Card in the center
    card_y1 = 660
    card_y2 = 1260
    draw.rectangle([(80, card_y1), (1000, card_y2)], fill=(0, 0, 0, 180), outline=(34, 197, 94, 255), width=4)
    
    # Accent green lines
    draw.line([(120, card_y1 + 40), (960, card_y1 + 40)], fill=(34, 197, 94, 255), width=3)
    draw.line([(120, card_y2 - 40), (960, card_y2 - 40)], fill=(34, 197, 94, 255), width=3)
    
    # Fonts
    font_title = ImageFont.truetype(font_path, 60)
    font_sub = ImageFont.truetype(font_path, 36)
    font_badge = ImageFont.truetype(font_path, 28)
    
    # Badge: "芋灵辉精品地块"
    draw.rectangle([(400, card_y1 - 30), (680, card_y1 + 10)], fill=(34, 197, 94, 255))
    draw.text((540, card_y1 - 10), "芋灵辉农业", font=font_badge, fill="white", anchor="mm")
    
    # Title (wrap if long)
    display_title = title
    if len(display_title) > 10:
        display_title = display_title[:10] + "\n" + display_title[10:20]
    draw.text((540, 930), display_title, font=font_title, fill="white", anchor="mm", align="center")
    
    # Subtitle
    draw.text((540, card_y2 - 80), "✦ 精品招商 · 现场直拍 ✦", font=font_sub, fill=(200, 200, 200, 255), anchor="mm")
    
    # Merge
    final_img = Image.alpha_composite(img, overlay)
    
    # Logo
    if logo_path and Path(logo_path).exists():
        try:
            logo = Image.open(logo_path).convert("RGBA")
            logo = logo.resize((120, int(120 * logo.height / logo.width)), Image.LANCZOS)
            final_img.paste(logo, (480, 480), logo)
        except Exception as e:
            print(f"Error loading logo: {e}")
            
    final_img.convert("RGB").save(out_path, "JPEG", quality=95)
    print(f"Saved cover slide to {out_path}")

def generate_ending_slide(logo_path, out_path):
    # Outro with premium dark green gradient
    img = make_gradient((1080, 1920), (10, 35, 20, 255), (15, 60, 35, 255))
    draw = ImageDraw.Draw(img)
    
    # Draw simple circles as decor
    draw.ellipse((540 - 150, 800 - 150, 540 + 150, 800 + 150), outline=(34, 197, 94, 60), width=6)
    draw.ellipse((540 - 170, 800 - 170, 540 + 170, 800 + 170), outline=(34, 197, 94, 30), width=2)
    
    # Paste logo in center of decoration
    if logo_path and Path(logo_path).exists():
        try:
            logo = Image.open(logo_path).convert("RGBA")
            logo = logo.resize((180, int(180 * logo.height / logo.width)), Image.LANCZOS)
            img.paste(logo, (540 - 90, 800 - int(90 * logo.height / logo.width)), logo)
        except Exception as e:
            print(f"Error logo ending: {e}")
            
    # Fonts
    font_main = ImageFont.truetype(font_path, 48)
    font_sub = ImageFont.truetype(font_path, 30)
    
    # Outro text
    draw.text((540, 1100), "芋灵辉 · 懂地更懂你", font=font_main, fill=(245, 200, 80, 255), anchor="mm") # Gold text
    draw.text((540, 1200), "关注我们，科学种植 科技兴农", font=font_sub, fill=(200, 200, 200, 255), anchor="mm")
    draw.text((540, 1260), "热线咨询：400-888-9999", font=font_sub, fill=(160, 160, 160, 255), anchor="mm")
    
    img.convert("RGB").save(out_path, "JPEG", quality=95)
    print(f"Saved ending slide to {out_path}")

if __name__ == "__main__":
    logo_file = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts/assets/logo.png")
    if not logo_file.exists():
        # Make a dummy one
        logo = Image.new("RGBA", (100, 100), (34, 197, 94, 255))
        logo.save(logo_file)
    generate_cover_slide("四川成都双流高标准水稻田", None, logo_file, "/tmp/cover_test.jpg")
    generate_ending_slide(logo_file, "/tmp/ending_test.jpg")
