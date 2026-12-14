import json
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, "/path/to/home/csMVP/agri_studio")
import api_video

# 1. 拟定一篇真实短视频口播文案（包含黄金三秒钩子、核心避坑实体、数字量词、专业动作与收尾）
title = "新手包果园别只看挂果率：这三个合同死穴漏看直接血本无归"
raw_copy = """
看中两百亩现成老果园千万别头脑发热！
很多人交了五十万定金才发现根本办不下设施农用地备案。
第一点，必须去当地自然资源所核验地类红线，
严禁占用永久基本农田硬化建看护房或冷库！
第二点，地上附着物残值必须在合同里写死清算标准，
否则合同到期后几百个温室大棚全部被村里无偿没收。
第三点，五年一次的租金递增必须锁死调价上限，
约定涨幅超过百分之十的霸王条款坚决拒签！
接手前把这三笔账算透，
关注老辉，带你避开流转重坑。
"""

# 2. 按短视频标点规则切分口播分句
import re
sentences = [
    re.sub(r'^[。！？!?，,；;：:、.\s]+|[。！？!?，,；;：:、.\s]+$', '', s).strip()
    for s in re.split(r'[,，。！？!?；;：:、\n]', raw_copy)
    if s.strip()
]

print("=== 1. 口播台词分句列表 ===")
for i, s in enumerate(sentences):
    print(f"[{i:02d}] {s}")

# 3. 调用文案内容智能识别与主动提取引擎
print("\n=== 2. 正在调用文案内容智能识别引擎主动提炼视觉焦点... ===")
kws_map = api_video.extract_script_keywords(sentences, title=title, use_llm=True)

print("\n=== 3. 智能提取关键词与分词染色切片 ===")
results_table = []
for idx, s in enumerate(sentences):
    kws = kws_map.get(idx, [])
    tokens = api_video.segment_and_identify_keywords(s, target_keywords=kws)
    visual_display = ""
    for w, is_k in tokens:
        if is_k:
            visual_display += f"【🔥{w}】"
        else:
            visual_display += w
    print(f"[{idx:02d}] 提取关键词: {kws}")
    print(f"     视觉切分: {visual_display}\n")
    results_table.append({
        "index": idx,
        "sentence": s,
        "keywords": kws,
        "tokens": tokens,
        "visual_display": visual_display
    })

# 4. 渲染几张最具代表性的字幕胶囊帧，作为视觉证据
artifact_dir = Path("/path/to/home/.gemini/antigravity/brain/7b285c57-d5e7-4d8d-99c1-9b258568f925")
pf_candidates = [
    "/System/Library/AssetsV2/com_apple_MobileAsset_Font8/86ba2c91f017a3749571a82f2c6d890ac7ffb2fb.asset/AssetData/PingFang.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc"
]
font_sub_reg = None
font_sub_bold = None
for pfp in pf_candidates:
    if Path(pfp).exists():
        try:
            font_sub_reg = ImageFont.truetype(pfp, 46, index=7 if "PingFang" in pfp else 0)
            font_sub_bold = ImageFont.truetype(pfp, 46, index=11 if "PingFang" in pfp else 0)
            break
        except Exception:
            pass

keyword_color = (255, 222, 50, 255)
white_color = (255, 255, 255, 255)
bg_fill = (0, 0, 0, 160)

src_bg = Path("/path/to/home/LivePortrait/matrix_publish/mix_1792813831656_8497/ai_asr_recreation/v01/frames/bg_004.jpg")
base_canvas = Image.open(src_bg).convert("RGBA") if src_bg.exists() else Image.new("RGBA", (1080, 1920), (28, 38, 48, 255))

demo_frames = [
    (0, "demo_hl_00_hook.png"),
    (1, "demo_hl_01_deposit.png"),
    (3, "demo_hl_03_farmland.png"),
    (5, "demo_hl_05_confiscation.png"),
    (7, "demo_hl_07_rent_cap.png"),
    (9, "demo_hl_09_account.png")
]

for idx, out_name in demo_frames:
    text = sentences[idx]
    kws = kws_map.get(idx, [])
    tokens = api_video.segment_and_identify_keywords(text, target_keywords=kws)
    
    img = base_canvas.copy()
    draw = ImageDraw.Draw(img)
    total_w = sum(draw.textlength(w, font=font_sub_bold if is_k else font_sub_reg) for w, is_k in tokens)
    box_w = total_w + 56
    box_h = 76
    y_pos = 1344
    box = [540 - box_w/2, y_pos - box_h/2, 540 + box_w/2, y_pos + box_h/2]
    draw.rounded_rectangle(box, radius=18, fill=bg_fill)
    
    x = 540 - total_w / 2
    y_text = y_pos - 46/2 - 2
    for w, is_k in tokens:
        f = font_sub_bold if is_k else font_sub_reg
        color = keyword_color if is_k else white_color
        draw.text((x, y_text), w, font=f, fill=color)
        x += draw.textlength(w, font=f)
        
    crop_box = (0, 1180, 1080, 1500)
    cropped = img.crop(crop_box)
    out_path = artifact_dir / out_name
    cropped.save(out_path)
    print(f"Rendered image: {out_path}")

print("Demo script executed successfully!")
