from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

out = Path('/path/to/home/csMVP/agri_studio/.lake_overlays')
out.mkdir(exist_ok=True)
font_path = '/System/Library/Fonts/STHeiti Medium.ttc'
title_font = ImageFont.truetype(font_path, 58)
caption_font = ImageFont.truetype(font_path, 52)
title = '临湖农旅项目 · 航拍实景'
captions = [
    '一镜看清项目整体环境',
    '临湖布局 · 景观视野开阔',
    '园区道路连接外部主干道',
    '周边绿地与农田资源丰富',
    '真实航拍素材 · 实景呈现',
]

for index, caption in enumerate(captions):
    image = Image.new('RGBA', (1080, 1920), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1080, 190), fill=(0, 0, 0, 100))
    draw.rectangle((0, 1450, 1080, 1700), fill=(0, 0, 0, 125))
    title_box = draw.textbbox((0, 0), title, font=title_font)
    caption_box = draw.textbbox((0, 0), caption, font=caption_font)
    draw.text(((1080 - (title_box[2] - title_box[0])) / 2, 78), title,
              font=title_font, fill=(255, 217, 74, 255), stroke_width=2, stroke_fill=(0, 0, 0, 220))
    draw.text(((1080 - (caption_box[2] - caption_box[0])) / 2, 1515), caption,
              font=caption_font, fill=(255, 255, 255, 255), stroke_width=3, stroke_fill=(0, 0, 0, 255))
    image.save(out / f'overlay_{index}.png')
