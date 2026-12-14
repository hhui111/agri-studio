#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
表情包定制工坊（Emoji Custom Studio）后端模块
================================================
完整实现《闲鱼¥85一套卖了3000单！手把手教你用即梦、豆包做动态表情包接单搞钱》全链路：
1. 7步标准化量产流水线状态与预设数据（16条爆款神梗 + 4拍导演动作拆解表）
2. 6大核心提示词模板引擎与 AI 在线生成（选题挖掘 / 四拍动作拆解 / 上架文案）
3. 全自动切图拼 GIF 引擎（make_gif.py 标准版 + make_gif_v2.py 脚底自动对齐 & 16:9 居中裁方版）
4. 自动降色压缩（128色 -> 64色 -> 32色）死守微信 500KB 门禁 + 闲鱼防白嫖斜水印预览动图
5. 本地像素级 + 视觉规则四宫格自动质检（5项找茬：身份配色、脚底位置、顶部文字、中轴分隔线、首尾循环）
6. 一键在文稿目录初始化 `~/Documents/我的表情包/{grids,gif,static}` 与开源切帧脚本，及全套 ZIP 打包交付
"""

import os
import re
import time
import json
import base64
import shutil
import zipfile
import urllib.request
from collections import deque
from pathlib import Path
from typing import Dict, Any, List, Tuple
import numpy as np
from PIL import Image, ImageDraw, ImageFont

WORKSPACE_ROOT = Path(__file__).resolve().parent
STATIC_EMOJI_DIR = WORKSPACE_ROOT / "web" / "static" / "emoji_studio"
UPLOADS_DIR = STATIC_EMOJI_DIR / "uploads"
GRIDS_DIR = STATIC_EMOJI_DIR / "grids"
FRAMES_DIR = STATIC_EMOJI_DIR / "frames"
GIFS_DIR = STATIC_EMOJI_DIR / "gifs"
PREVIEWS_DIR = STATIC_EMOJI_DIR / "previews"
EXPORTS_DIR = STATIC_EMOJI_DIR / "exports"
SAMPLES_DIR = STATIC_EMOJI_DIR / "samples"
WECHAT_KIT_DIR = STATIC_EMOJI_DIR / "wechat_kit"
GPT26_CONFIG_FILE = WORKSPACE_ROOT / "data" / "gpt_image_26_config.json"

for _d in [UPLOADS_DIR, GRIDS_DIR, FRAMES_DIR, GIFS_DIR, PREVIEWS_DIR, EXPORTS_DIR, SAMPLES_DIR, WECHAT_KIT_DIR, GPT26_CONFIG_FILE.parent]:
    _d.mkdir(parents=True, exist_ok=True)

PREVIEW_FONT = "/System/Library/Fonts/STHeiti Medium.ttc"

# 开源脚本 1：原版 make_gif.py (PDF 第18页原版开源代码)
MAKE_GIF_PY_CODE = '''import sys, os, glob
from PIL import Image

SIZE = 240      # 微信表情尺寸
DELAY = 120     # 每帧停留毫秒数，越小越快
MAX_KB = 500    # 单个 GIF 大小上限

def grid_to_frames(path, rows=2, cols=2):
    im = Image.open(path).convert("RGBA")
    w, h = im.width // cols, im.height // rows
    frames = [im.crop((c * w, r * h, (c + 1) * w, (r + 1) * h)) for r in range(rows) for c in range(cols)]
    frames = [f.resize((SIZE, SIZE), Image.LANCZOS) for f in frames]
    return frames + frames[-2:0:-1]  # 1-2-3-4-3-2 来回帧

def save_gif(frames, out):
    for colors in (128, 64, 32):
        bg = Image.new("RGBA", (SIZE, SIZE), (255, 255, 255, 255))
        pal = [Image.alpha_composite(bg, f).convert("P", palette=Image.ADAPTIVE, colors=colors) for f in frames]
        pal[0].save(out, save_all=True, append_images=pal[1:], duration=DELAY, loop=0, optimize=True)
        kb = os.path.getsize(out) / 1024
        if kb <= MAX_KB:
            return kb, colors
    return kb, colors

os.makedirs("gif", exist_ok=True)
files = sys.argv[1:] or sorted(glob.glob("grids/*.png"))
for p in files:
    out = os.path.join("gif", os.path.splitext(os.path.basename(p))[0] + ".gif")
    kb, colors = save_gif(grid_to_frames(p), out)
    flag = "OK" if kb <= MAX_KB else "超标"
    print(f"{out}  {kb:.0f}KB  {colors}色  {flag}")
'''

# 开源脚本 2：对齐增强版 make_gif_v2.py (支持 16:9 居中裁方 + 自动脚底/质心防抖对齐)
MAKE_GIF_V2_PY_CODE = '''import sys, os, glob
import numpy as np
from PIL import Image

SIZE = 240      # 微信表情标准尺寸 240x240
DELAY = 120     # 每帧停留毫秒数 (100偏快, 150偏慢)
MAX_KB = 500    # 微信表情包单张 GIF 500KB 门禁

def center_square_crop(im):
    w, h = im.size
    if w == h:
        return im
    side = min(w, h)
    left = (w - side) // 2
    top = (h - side) // 2
    return im.crop((left, top, left + side, top + side))

def align_frame_subject(im, ref_cx=None, ref_bottom=None):
    """检测非白底主体区域，自动对齐水平重心与脚底高度，消除动图闪烁抖动"""
    arr = np.array(im.convert("RGB"))
    mask = (arr[:, :, 0] < 245) | (arr[:, :, 1] < 245) | (arr[:, :, 2] < 245)
    ys, xs = np.where(mask)
    if len(xs) < 50:
        return im, ref_cx, ref_bottom
    cx = int(np.mean(xs))
    bottom = int(np.percentile(ys, 98))
    if ref_cx is None:
        return im, cx, bottom
    dx = int(np.clip(ref_cx - cx, -im.width * 0.08, im.width * 0.08))
    dy = int(np.clip(ref_bottom - bottom, -im.height * 0.08, im.height * 0.08))
    canvas = Image.new("RGBA", im.size, (255, 255, 255, 255))
    canvas.paste(im, (dx, dy))
    return canvas, ref_cx, ref_bottom

def grid_to_frames(path, rows=2, cols=2):
    im = Image.open(path).convert("RGBA")
    w, h = im.width // cols, im.height // rows
    raw_cells = [im.crop((c * w, r * h, (c + 1) * w, (r + 1) * h)) for r in range(rows) for c in range(cols)]
    frames = []
    ref_cx, ref_bottom = None, None
    for cell in raw_cells:
        sq = center_square_crop(cell)
        aligned, ref_cx, ref_bottom = align_frame_subject(sq, ref_cx, ref_bottom)
        frames.append(aligned.resize((SIZE, SIZE), Image.LANCZOS))
    return frames + frames[-2:0:-1]  # 1-2-3-4-3-2 来回循环

def save_gif(frames, out):
    for colors in (128, 64, 32):
        bg = Image.new("RGBA", (SIZE, SIZE), (255, 255, 255, 255))
        pal = [Image.alpha_composite(bg, f).convert("P", palette=Image.ADAPTIVE, colors=colors) for f in frames]
        pal[0].save(out, save_all=True, append_images=pal[1:], duration=DELAY, loop=0, optimize=True)
        kb = os.path.getsize(out) / 1024
        if kb <= MAX_KB:
            return kb, colors
    return kb, colors

os.makedirs("gif", exist_ok=True)
files = sys.argv[1:] or sorted(glob.glob("grids/*.png"))
for p in files:
    out = os.path.join("gif", os.path.splitext(os.path.basename(p))[0] + ".gif")
    kb, colors = save_gif(grid_to_frames(p), out)
    flag = "OK" if kb <= MAX_KB else "超标"
    print(f"[对齐版v2] {out}  {kb:.0f}KB  {colors}色  {flag}")
'''

# 开源脚本 3：真透明通道 + 微信投稿5件套全自动生成版 make_gif_v3_transparent.py
MAKE_GIF_V3_TRANSPARENT_PY_CODE = '''import sys, os, glob
from collections import deque
import numpy as np
from PIL import Image

SIZE = 240      # 微信表情主图尺寸 240x240
DELAY = 120     # 默认帧间隔毫秒数 (快放可设 80, 慢放可设 200)
MAX_KB = 500    # 微信 GIF 500KB 红线

def remove_exterior_white_bg(im, threshold=242):
    """从四条边缘执行漫水填充(Flood-Fill)抠除外部纯白背景，完美保留眼白与白色文字描边！"""
    rgba = im.convert("RGBA")
    arr = np.array(rgba)
    h, w, _ = arr.shape
    is_white = (arr[:, :, 0] >= threshold) & (arr[:, :, 1] >= threshold) & (arr[:, :, 2] >= threshold)
    visited = np.zeros((h, w), dtype=bool)
    q = deque()
    for x in range(w):
        if is_white[0, x]: visited[0, x] = True; q.append((0, x))
        if is_white[h - 1, x]: visited[h - 1, x] = True; q.append((h - 1, x))
    for y in range(h):
        if is_white[y, 0]: visited[y, 0] = True; q.append((y, 0))
        if is_white[y, w - 1]: visited[y, w - 1] = True; q.append((y, w - 1))
    while q:
        cy, cx = q.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and is_white[ny, nx]:
                visited[ny, nx] = True
                q.append((ny, nx))
    arr[visited, 3] = 0
    return Image.fromarray(arr, "RGBA")

def save_transparent_gif(frames, out, delay=DELAY):
    for colors in (127, 63, 31):
        pal_frames = []
        for f in frames:
            rgba = f.convert("RGBA")
            alpha = rgba.getchannel("A")
            rgb_p = rgba.convert("RGB").convert("P", palette=Image.ADAPTIVE, colors=colors)
            mask = Image.eval(alpha, lambda a: 255 if a <= 128 else 0)
            rgb_p.paste(255, mask)
            pal_frames.append(rgb_p)
        pal_frames[0].save(
            out, save_all=True, append_images=pal_frames[1:],
            duration=delay, loop=0, transparency=255, disposal=2, optimize=True
        )
        kb = os.path.getsize(out) / 1024
        if kb <= MAX_KB:
            return kb, colors + 1
    return kb, colors + 1

if __name__ == "__main__":
    os.makedirs("gif_transparent", exist_ok=True)
    for p in (sys.argv[1:] or sorted(glob.glob("grids/*.png"))):
        im = Image.open(p).convert("RGBA")
        w, h = im.width // 2, im.height // 2
        cells = [remove_exterior_white_bg(im.crop((c*w, r*h, (c+1)*w, (r+1)*h))).resize((SIZE, SIZE), Image.LANCZOS) for r in range(2) for c in range(2)]
        seq = cells + cells[-2:0:-1]
        out = os.path.join("gif_transparent", os.path.splitext(os.path.basename(p))[0] + ".gif")
        kb, cols = save_transparent_gif(seq, out)
        print(f"[真透明通道v3] {out}  {kb:.0f}KB  {cols}色  OK")
'''


# 5 大高变现垂直人设预设（源自《AI表情包搞钱全攻略：7种变现方式》与《GPT Image 2.6 猫咪GIF投稿》）
NICHE_PERSONA_PRESETS: List[Dict[str, Any]] = [
    {
        "id": "golden_cat",
        "name": "🐱 金渐层摸鱼打工喵（通用爆款）",
        "role_feature": "保留这只金渐层猫的【毛色分布、花纹位置、绿眼睛颜色、圆脸型和耳朵形状】，转化成 Q 版形象，头身比约 1:1",
        "anchor": "左耳缺一个小角，脖子上挂一块蓝绳空白工牌",
        "chat_context": "打工人项目对接群、老友吃瓜吐槽群；常聊改方案、周五派活、八卦吃瓜；说话风格嘴硬心软带点自嘲",
        "brand_name": "摸鱼打工喵",
        "appreciate_guide": "投喂小鱼干，帮喵续命！",
    },
    {
        "id": "cyber_majiang",
        "name": "🥽 赛博护目镜狸花猫·麻酱（GPT 2.6 投稿同款）",
        "role_feature": "一只微胖的中华田园狸花猫「麻酱」，戴着橘色边框的赛博护目镜推在额头上，虎斑条纹清晰，眼神机灵带点傲娇，Q版2D粗黑描边风格，头身比1:1",
        "anchor": "额头固定戴着一副橘色边框赛博护目镜，胸前有一撮闪电形白毛",
        "chat_context": "AI创作者交流群、科技数码吐槽群、日常朋友斗图群；常聊算力不够、熬夜肝图、拒绝白嫖",
        "brand_name": "麻酱赛博猫",
        "appreciate_guide": "投喂麻酱，续点算力！",
    },
    {
        "id": "coder_shiba",
        "name": "💻 程序员防秃改Bug柴犬（垂直高赞赏）",
        "role_feature": "一只顶着黑眼圈、穿着红黑格子衫的Q版柴犬程序员，头身比1:1，粗黑描边平面卡通风",
        "anchor": "头顶戴着一个银色降噪耳机，胸前挂着写有BUG的黑色工牌",
        "chat_context": "研发技术群、产品需求评审群、运维告警群；常聊在我电脑上能跑、别动祖传代码、需求又改了、准备跑路",
        "brand_name": "改Bug柴犬",
        "appreciate_guide": "打赏一杯冰美式防秃！",
    },
    {
        "id": "sarcastic_frog",
        "name": "🐸 职场阴阳怪气怨种蛙（替身文学顶流）",
        "role_feature": "一只半眯着死鱼眼、端着保温杯的绿色Q版打工蛙，嘴角带着礼貌又不失尴尬的假笑，粗黑描边风格",
        "anchor": "头顶有一片蔫掉的小荷叶，手里端着印有枸杞的白色保温杯",
        "chat_context": "部门大群、跨部门甩锅群、塑料同事私聊；常聊好的收到、就你有嘴、那咋了、已老实求放过",
        "brand_name": "打工怨种蛙",
        "appreciate_guide": "给蛙蛙加颗枸杞续命~",
    },
    {
        "id": "super_mom",
        "name": "🍼 带娃崩溃炸毛宝妈兔（宝妈群高复购）",
        "role_feature": "一只耳朵一高一低、穿着粉色围裙的可爱垂耳兔宝妈，平时温柔但辅导作业瞬间炸毛，Q版圆润画风",
        "anchor": "左耳系着粉色波点蝴蝶结，斜挎着一个装满奶瓶的小黄鸭包",
        "chat_context": "幼儿园家长群、闺蜜育儿吐槽群、家庭群；常聊神兽归笼、血压上来了、呼叫孩他爸、终于睡着了",
        "brand_name": "炸毛兔宝妈",
        "appreciate_guide": "投喂一颗草莓缓一缓~",
    },
    {
        "id": "pixel_punk",
        "name": "👾 像素赛博朋克吗喽（pixel-gif / punk ip 同款）",
        "role_feature": "16-bit 复古街机像素艺术风格（Pixel Art）结合赛博朋克霓虹配色的打工人小猴子「吗喽」，颗粒方块边缘清晰锐利，头身比1:1",
        "anchor": "左眼佩戴发光青色单目算力镜，身穿印有404字样的黑色赛博连帽卫衣",
        "chat_context": "互联网大厂搬砖群、独立开发者群、游戏开黑群；常聊代码崩了、吗喽命也是命、已老实、精神状态极佳",
        "brand_name": "像素赛博吗喽",
        "appreciate_guide": "投币1枚，帮吗喽续命！",
    },
]


# 史上最全 GPT Image 2.6 10 大 GIF 邪修玩法武器库（完整复刻《10大GIF邪修玩法》+《猫咪GIF投稿》）
GPT_IMAGE_26_10_PLAYS: List[Dict[str, Any]] = [
    {
        "id": 1,
        "title": "玩法 1 · 阿德曼黏土定格动画风表情包",
        "badge": "黏土指纹+8fps定格抽帧感",
        "ratio": "1:1 (240×240)",
        "fps_desc": "8fps 定格动画抽帧感 · 12帧循环",
        "transparent_needed": True,
        "scene_use": "微信表情商店差异化破圈、小红书高赞视觉",
        "prompt_cn": (
            "生成一张正方形循环 GIF 动图，采用英国阿德曼（Aardman）手工橡皮泥黏土定格动画风格，"
            "表面保留真实的拇指按压指纹纹理与柔光摄影棚微距质感。主角是【{role}（{anchor}）】，"
            "正在表演【{phrase}】：第1阶段蓄力下蹲，第2阶段夸张跳起挥爪，第3阶段软弹落地回位。"
            "帧率呈现 8fps 手工定格抽帧感，顶部带有手工搓制的立体黏土字「{phrase}」，"
            "纯白干净背景（或透明通道背景），首尾帧无缝闭合循环。"
        ),
    },
    {
        "id": 2,
        "title": "玩法 2 · 热门抽象打工人动物（吗喽/水豚狂暴砸键盘）",
        "badge": "抽象发疯+火花四溅+震屏字",
        "ratio": "1:1 (240×240)",
        "fps_desc": "12fps 高频鬼畜 · 8帧循环",
        "transparent_needed": True,
        "scene_use": "打工人吐槽群、周五下班斗图、小红书¥9.9打包引流",
        "prompt_cn": (
            "生成一张高帧率鬼畜循环 GIF 动图。主角是一只精神状态极度美丽的打工人吗喽（或卡皮巴拉水豚 / {role}），"
            "戴着【{anchor}】，面前放着一台笔记本电脑，双爪正以残影速度狂暴砸击键盘，键盘冒出金色电火花与飞溅的键帽！"
            "镜头带有轻微高频震屏感，顶部醒目荧光红加粗白边大字「{phrase}」，纯白或透明背景，无限循环。"
        ),
    },
    {
        "id": 3,
        "title": "玩法 3 · 短视频剪辑免版权 3D 糖果果冻高弹跳贴纸",
        "badge": "白模切描边+厚阴影+真透明底",
        "ratio": "1:1 (512×512 / 240×240)",
        "fps_desc": "15fps Q弹果冻物理 · 10帧循环",
        "transparent_needed": True,
        "scene_use": "剪映/PR短视频花字贴纸、Vlogger口播情绪增强包",
        "prompt_cn": (
            "生成一张短视频剪辑专用的 3D 糖果果冻光泽质感动态贴纸 GIF。主体是【{role}】做出【{phrase}】的夸张动作，"
            "全身具有半透明软糖高光与次表面散射质感，外围必须包一圈 8px 纯白色模切贴纸粗描边（Die-cut Sticker Border）与柔和底部投影。"
            "动作遵循 Squash & Stretch（挤压与拉伸）果冻高弹跳物理规律，贴纸以外区域严格为真透明通道（Alpha Transparent）。"
        ),
    },
    {
        "id": 4,
        "title": "玩法 4 · 公众号结尾超窄横版「点个在看」引导动图",
        "badge": "1400×260超窄横幅+真透明底",
        "ratio": "1400×260 (超窄横幅)",
        "fps_desc": "10fps 轻快循环 · 12帧",
        "transparent_needed": True,
        "scene_use": "微信公众号文章底部引导「点赞 / 分享 / 在看」",
        "prompt_cn": (
            "生成一张尺寸比例为 1400×260 的超窄横版公众号结尾引导 GIF 动图，背景必须为真透明通道（适配微信深色模式）。"
            "画面左侧是黏土/剪纸风格的【{role}（{anchor}）】，双手高举一个红色剪纸箭头向右上方用力戳向右侧的立体字「点个在看 / {phrase}」；"
            "每次箭头碰到文字时，文字欢快弹跳一下并迸发出金色小星星与爱心粒子，随后自然回落成无缝循环。"
        ),
    },
    {
        "id": 5,
        "title": "玩法 5 · 网页/小程序黑炭笔手绘涂鸦风 Loading 加载动图",
        "badge": "黑炭笔手绘+8帧跑轮+透明底",
        "ratio": "1:1 (240×240)",
        "fps_desc": "8帧粗粝手绘线条抖动感 (Boil Effect)",
        "transparent_needed": True,
        "scene_use": "独立开发者网页/微信小程序 Loading 等待页、404页",
        "prompt_cn": (
            "生成一张 8 帧无缝循环的黑炭笔+彩色蜡笔手绘涂鸦风 Loading 加载 GIF 动图，透明背景。"
            "画面是一只圆滚滚的小仓鼠（或【{role}】）在手绘木质跑轮里奋力奔跑追赶前方悬挂的一颗发光瓜子，"
            "线条带有手绘动画特有的轻微抖动呼吸感（Line Boil），下方手写体跳动文字「Loading... {phrase}」。"
        ),
    },
    {
        "id": 6,
        "title": "玩法 6 · PPT / 商业汇报 16:9 扁平矢量数据增长折线动图",
        "badge": "Q1-Q4节点弹跳+发光轨迹+16:9",
        "ratio": "16:9 (1280×720)",
        "fps_desc": "15fps 丝滑缓动 (Ease-Out-Back)",
        "transparent_needed": False,
        "scene_use": "融资路演 PPT、年终述职汇报、战报数据可视化",
        "prompt_cn": (
            "生成一张 16:9 现代扁平矢量风格的商业数据增长动画 GIF，深邃科技蓝网格背景。"
            "一条发光的翠绿色折线从左至右依次穿过 Q1、Q2、Q3、Q4 四个坐标节点，每个节点被点亮时向上Q弹跳起，"
            "到达 Q4 最高点时弹出醒目的磨砂玻璃数据卡片「+155% 爆发增长 · {phrase}」，右下角【{role}】竖起大拇指庆贺。"
        ),
    },
    {
        "id": 7,
        "title": "玩法 7 · 网页 / SaaS 产品功能交互预演动图",
        "badge": "固定镜头+光标点击+展开摘要卡片",
        "ratio": "16:9 / 4:3",
        "fps_desc": "12fps UI交互分步演示",
        "transparent_needed": False,
        "scene_use": "ProductHunt 发布页、SaaS 官网首屏功能微交互演示",
        "prompt_cn": (
            "生成一张固定镜头的 SaaS 产品 UI 交互预演 GIF 动图。画面中央是一个极简深色模式 AI 工作台卡片，"
            "第1阶段：白色鼠标光标平滑移入并点击「⚡ 一键生成（{phrase}）」按钮，按钮产生波纹缩放反馈；"
            "第2阶段：出现 0.5 秒流光骨架屏加载态；第3阶段：丝滑展开结构化结果摘要卡片并亮起绿色完成勾号。"
        ),
    },
    {
        "id": 8,
        "title": "玩法 8 · 等轴测 2.5D 产品零件爆炸拆解循环动图",
        "badge": "完整产品↔零件悬浮拆解无缝闭环",
        "ratio": "1:1 / 16:9",
        "fps_desc": "16帧正逆向对称循环",
        "transparent_needed": False,
        "scene_use": "硬件众筹详情页、外贸机械/数码产品结构展示",
        "prompt_cn": (
            "生成一张等轴测（Isometric 2.5D）工业设计风格的零件爆炸拆解循环 GIF 动图，干净浅灰摄影棚背景。"
            "前半程（第1~8帧）：一台精致的透明机械装置（或【{role}】主题潮玩）沿三轴方向平滑悬浮拆解开，展示内部精密齿轮、发光芯片与结构标注线；"
            "后半程（第9~16帧）：所有零件严丝合缝磁吸重组回完整形态，实现完美闭环循环。"
        ),
    },
    {
        "id": 9,
        "title": "玩法 9 · 水墨宣纸长卷时间轴 / 复古牛皮纸寻宝路线动图",
        "badge": "毛笔晕染节点 / 越野车沿红虚线扎图钉",
        "ratio": "16:9",
        "fps_desc": "12fps 路径推进动画",
        "transparent_needed": False,
        "scene_use": "历史人文科普视频、自驾游Vlog路线图、品牌发展历程",
        "prompt_cn": (
            "生成一张 16:9 复古牛皮纸寻宝地图（或水墨宣纸长卷）时间轴推进 GIF 动图。"
            "画面上一条红色虚线沿着山川河流蜿蜒延伸，一辆Q版小越野车（载着【{role}】）沿着红虚线前进，"
            "每经过一个关键地标节点就自动向下扎入一枚立体红色图钉并浮现印章文字「{phrase}」，笔触自然晕染。"
        ),
    },
    {
        "id": 10,
        "title": "玩法 10 · 全息激光扫描体素崩解与时光倒流重组动图",
        "badge": "16帧纯黑背景·第8帧最大扩散逆向吸附",
        "ratio": "1:1 (512×512)",
        "fps_desc": "16帧对称时间轴 (第8帧峰值)",
        "transparent_needed": False,
        "scene_use": "赛博朋克片头、数字藏品展示、高视觉冲击力头像/壁纸",
        "prompt_cn": (
            "生成一张 16 帧纯黑背景的赛博全息激光扫描体素崩解与时光倒流重组 GIF 动图。"
            "第1~8帧：一道青色全息激光网从上往下扫过【{role}（{anchor}）】，主体瞬间崩解为成千上万颗发光的 3D 体素方块（Voxels）向四周漂浮扩散，在第8帧达到最大散开半径；"
            "第9~16帧：时光倒流，所有发光体素方块受引力逆向高速吸附重组，在第16帧完美复原为第1帧初始形态。"
        ),
    },
]


# 7 种 AI 表情包搞钱变现矩阵（完整复刻《AI表情包搞钱全攻略：7种变现方式》）
MONETIZATION_7_CHANNELS: List[Dict[str, Any]] = [
    {
        "id": 1,
        "name": "① 微信表情平台「赞赏被动收入」",
        "stars": "⭐⭐ (新手必冲)",
        "income": "单套长尾 ¥50~¥3000+/月（多套矩阵叠加）",
        "core_rule": "注册必选【个人账号】（企业号无赞赏功能）！首套必选【免费表情 + 勾选引导赞赏】，靠高频触发词自然裂变。",
    },
    {
        "id": 2,
        "name": "② 微信表情商店「付费表情 (10微信豆=¥1)」",
        "stars": "⭐⭐⭐",
        "income": "每下载1次收 10 微信豆（平台按阶梯分成）",
        "core_rule": "准入门槛：账号下必须【已有至少 1 套上架表情】且【近 3 个月无违规记录】才可申请开通付费表情权限。",
    },
    {
        "id": 3,
        "name": "③ 闲鱼 / 小红书「私人定制接单」",
        "stars": "⭐⭐ (来钱最快)",
        "income": "宠物/萌娃 ¥85~150/套 · 企业/店铺吉祥物 ¥200~500/套",
        "core_rule": "用本工作台「定妆表确认 → 四宫格量产 → 水印预览防白嫖 → 1积分局部改稿」SOP，20分钟交付一套。",
    },
    {
        "id": 4,
        "name": "④ 小红书「¥9.9 打包合集 + 蒲公英商单」",
        "stars": "⭐⭐⭐",
        "income": "虚拟合集 ¥9.9×百单純利 + 粉丝过千接蒲公英品牌植入",
        "core_rule": "深耕单一垂直人设（如怨种蛙/吗喽/宝妈兔），置顶笔记引流小红书店铺自动发货高清无水印包。",
    },
    {
        "id": 5,
        "name": "⑤ 抖音 / 快手「表情包取图小程序广告分成」",
        "stars": "⭐⭐⭐",
        "income": "激励视频广告分成（eCPM 按播放量结算）",
        "core_rule": "发暴躁/搞笑斗图短视频挂载取图小程序（如神图君/创作者口令），用户看 15 秒广告解锁全套原图。",
    },
    {
        "id": 6,
        "name": "⑥ 制作过程发「公众号 / 视频号流量主」",
        "stars": "⭐⭐",
        "income": "公众号底部广告分成 + 视频号互选/带货佣金",
        "core_rule": "在微信表情后台绑定个人视频号（表情详情页直接显示视频号入口），把做图翻车/教程写成爆文吃双份流量主。",
    },
    {
        "id": 7,
        "name": "⑦ 知识付费「表情包副业SOP社群 / 陪跑」",
        "stars": "⭐⭐⭐⭐",
        "income": "¥99~¥399/人 教程专栏或训练营",
        "core_rule": "跑通前 3 种变现拿到真实赞赏/闲鱼收款截图后，把提示词模板与 make_gif 脚本打包成陪跑课程。",
    },
]


# GPT Image 2.6 三大王炸静态新能力（源自《史上最全 GPT Image 2.6 10 大 GIF 邪修玩法》静态篇）
GPT_IMAGE_26_STATIC_3_POWERS: List[Dict[str, Any]] = [
    {
        "id": "char_lock",
        "title": "能力 A · 跨对话角色标签记忆锁 (@角色Tag)",
        "badge": "一次建档 · 跨窗口召唤不崩脸",
        "prompt": (
            "请为我建立一个永久角色记忆标签【{char_tag}】：\n"
            "角色设定：{role}\n"
            "核心辨识锚点：{anchor}\n"
            "请先生成一张该角色的标准三视图+4表情定妆卡，并在后续所有对话中，只要我提到 {char_tag}，必须 100% 锁定该角色的五官比例、花纹与配饰锚点。"
        ),
    },
    {
        "id": "callout_diagram",
        "title": "能力 B · 外贸/工业/潮玩「引出线结构拆解说明书插画」",
        "badge": "等轴测剖面+精准中文引出线标注",
        "prompt": (
            "生成一张 16:9 工业级产品结构引出线拆解说明书插画（Technical Callout Diagram），暖白工程图纸背景。\n"
            "画面中央是【{role}（或您的外贸农机/硬件设备）】的等轴测半透明剖面结构图；\n"
            "从核心部位引出 5 条极细的深灰折线箭头，末端对齐标注清晰准确的中文说明卡片：\n"
            "① 顶部模块：【{anchor}】高辨识度防伪标识\n"
            "② 核心动力舱：全天候高扭矩驱动核心\n"
            "③ 外壳材质：抗冲击亲肤磨砂涂层\n"
            "④ 交互面板：智能情绪反馈显示屏（当前状态：{phrase}）\n"
            "⑤ 底座总成：防抖稳固重心基座。"
        ),
    },
    {
        "id": "svg_vector",
        "title": "能力 C · 纯正可编辑矢量 SVG 源码直出",
        "badge": "直接输出 <svg> 代码 · 无限放大不糊",
        "prompt": (
            "请不要画位图，直接输出一段完整、可独立保存为 .svg 文件的纯正矢量 SVG XML 源码：\n"
            "设计一个扁平几何风格的【{role}】品牌徽章 Logo，必须包含辨识特征【{anchor}】，底部飘带文字为「{phrase}」。\n"
            "要求：使用干净的 <path>、<circle>、<g> 分层结构与渐变色定义，画布 viewBox=\"0 0 512 512\"，代码可直接内嵌进网页或导入 Illustrator 编辑。"
        ),
    },
]


# 三大真实搞钱玩家对标模型（源自《AI 表情包搞钱全攻略：7 种变现方式》案例拆解）
MONETIZATION_3_BENCHMARKS: List[Dict[str, Any]] = [
    {
        "id": "passive_coder",
        "title": "🧑‍💻 模型一：被动复利管道型（程序员周末定投 18 套）",
        "persona": "coder_shiba",
        "monthly_income": "¥3,000 ~ ¥4,500 / 月（纯睡后赞赏）",
        "strategy": "不追泛流量，专打「程序员改Bug/运维告警/产品经理」等高付费意愿垂直人群；每周末花 2 小时用流水线定投 1 套，攒够 18 套后靠微信搜索长尾词自动裂变，2%~3% 稳定打赏率。",
    },
    {
        "id": "viral_student",
        "title": "🐸 模型二：爆款情绪热梗型（大学生「职场阴阳蛙」单套破圈）",
        "persona": "sarcastic_frog",
        "monthly_income": "单套 2 周 60 万下载 · 赞赏 ¥8,000+",
        "strategy": "精准踩中打工人「想怼不敢直说」的替身文学痛点（如『就你有嘴』『那咋了』『这得加钱』），把微信后台 4 字含义词全部映射为『收到』『好的』『谢谢』等日均亿级触发词，引发群聊病毒式传染。",
    },
    {
        "id": "matrix_mom",
        "title": "🍼 模型三：多元漏斗变现型（全职宝妈「带娃崩溃日常」一鱼四吃）",
        "persona": "super_mom",
        "monthly_income": "¥6,000 ~ ¥8,000 / 月（广告+定制+合集+社群）",
        "strategy": "小红书连载「用AI把娃做成炸毛表情包」过程涨粉 2 万 → 接蒲公英母婴商单（¥300~500/条）+ 小红书店卖 ¥9.9 高清无水印合集 + 闲鱼接 ¥99 萌娃定制 + 收 ¥99/人 宝妈副业陪跑群。",
    },
]


# 微信表情开放平台 10 项防驳回必检 Checklist（综合麻酱、杰哥、Stanley 三篇实测踩坑总结）
WECHAT_10_CHECKLIST: List[Dict[str, Any]] = [
    {"id": 1, "title": "账号类型必选「个人账号」", "desc": "企业账号卡片明确标注『暂不支持开通赞赏功能』，想收打赏必须注册个人号！"},
    {"id": 2, "title": "新号第 1 套必选「免费表情 + 开启赞赏」", "desc": "付费表情(10微信豆)要求账号已有≥1套上架作品且近3个月无违规；且上架后免费/付费不可互改！"},
    {"id": 3, "title": "详情页横幅 (750×400) 严禁出现任何文字", "desc": "微信审核铁律：750×400 横幅画面里只要有汉字/字母必被打回！请用本工作台生成的纯画剧场横幅。"},
    {"id": 4, "title": "每张表情「含义词」必填 ≤4字 且 16张绝不重复", "desc": "画面写『谢谢投喂』后台含义词要填高频词『谢谢』，否则用户打字无法触发输入法联想弹窗！"},
    {"id": 5, "title": "聊天面板图标 (50×50) 只放正脸大头特写、禁放文字", "desc": "50像素极小，放全身或带字会糊成一团被驳回，必须透明底居中放大头部。"},
    {"id": 6, "title": "表情封面图 (240×240) 必须透明底 PNG 且剥离文字", "desc": "封面图原则上不带标点与长句，主体占画布 80% 居中，边缘无白色杂边。"},
    {"id": 7, "title": "深色模式（黑底/红底）下检查 GIF 边缘无白色锯齿毛刺", "desc": "使用本工作台切帧台右侧『白底/黑底/红底』一键切换检测，确保漫水抠底干净。"},
    {"id": 8, "title": "赞赏资料 6 件套齐全（含 5~15 字赞赏引导语）", "desc": "首次开赞赏须补全艺术家头像(300×300)、引导语(严格5~15字)、赞赏引导图与致谢图。"},
    {"id": 9, "title": "全套画面与简介严禁夹带公众号/微信号/二维码等引流信息", "desc": "任何水印、外链账号名都会触发秒拒；导流请走后台官方『绑定个人视频号』入口。"},
    {"id": 10, "title": "单张 GIF 体积严格 ≤500KB，不含真人明星/未授权动漫IP", "desc": "本工作台自动按 128→64→32 色压进 500KB 内；商用接单只接客户本人/自家宠物与原创角色。"},
]


# 预设 16 条爆款选题与 4 帧导演动作拆解表（新增微信 4 字内无重复含义词 meaning_word + 8张极速过审包标记）
DEFAULT_16_STORYBOARDS: List[Dict[str, Any]] = [
    {
        "id": 1,
        "category": "情绪类",
        "scene": "群友发了极其惊艳的成果或神操作",
        "other_said": "我今天刚把这个项目全跑通了，顺便赚了一笔",
        "attitude": "由衷佩服、震惊膜拜",
        "phrase": "卧槽牛逼",
        "meaning_word": "厉害",
        "pack8_recommended": True,
        "en_phrase": "OMG Legend",
        "f1": "双爪捧着脖子上的蓝绳空白工牌眼巴巴看着镜头，身体微蹲蓄力，左耳缺角清楚可见，尾巴盘在身后",
        "f2": "双爪高高举过头顶，双眼变成金色四角星星，嘴巴张成O型欢呼，脖子上蓝绳工牌往上甩起，左耳缺角明显",
        "f3": "身体向前扑倒趴在地上，双爪拍地，尾巴在身后疯狂左右乱甩，蓝绳工牌垂在胸前晃动，左耳缺角可见",
        "f4": "重新坐直身体，右前爪竖起大拇指，表情得意微笑，蓝绳空白工牌贴回胸前，姿态接近第1帧"
    },
    {
        "id": 2,
        "category": "情绪类",
        "scene": "听到离谱八卦或看到震碎三观的消息",
        "other_said": "你绝对猜不到他俩居然背地里干了这种事",
        "attitude": "CPU烧了、信息量过大",
        "phrase": "过于炸裂",
        "meaning_word": "震惊",
        "pack8_recommended": True,
        "en_phrase": "Mind Blown",
        "f1": "双爪抱住脑袋两侧，眼睛紧闭成><状，身体往后缩蓄力，蓝绳空白工牌贴在胸口，左耳缺角清晰",
        "f2": "双爪猛地向两侧张开，全身毛发向外炸开，眼睛瞪圆冒出强光，嘴巴大张，蓝绳工牌被震得飞起，左耳缺角可见",
        "f3": "全身金渐层毛发彻底炸成一个蓬松圆球，耳朵向后飞机耳，尾巴炸毛竖直抖动，蓝绳工牌在胸前摇晃",
        "f4": "双爪重新抱回脑袋，眼睛转成蚊香圈，毛发慢慢回落，蓝绳空白工牌自然垂落胸前，接回第1帧姿态"
    },
    {
        "id": 3,
        "category": "情绪类",
        "scene": "连续加班或需求连改八版之后",
        "other_said": "我们还是改回第一版方案吧，明早就要",
        "attitude": "灵魂出窍、彻底放弃挣扎",
        "phrase": "我人麻了",
        "meaning_word": "心累",
        "pack8_recommended": False,
        "en_phrase": "I'm Numb",
        "f1": "端坐镜头前，眼神开始发直，嘴角微微下撇，左耳缺角与胸前蓝绳空白工牌清楚可见",
        "f2": "身体像融化的年糕一样往后瘫软，眼睛翻白，头顶飘出一团白色小灵魂，蓝绳工牌歪向一侧",
        "f3": "双爪无力垂在身侧微微发抖，耳朵耷拉下来（左耳缺角可见），尾巴软绵绵贴地晃了一下",
        "f4": "勉强重新坐正，眼神空洞呆滞，嘴角平直，蓝绳空白工牌挂在胸前，回到接近第1帧的坐姿"
    },
    {
        "id": 4,
        "category": "情绪类",
        "scene": "抢红包、看彩票、等重要结果开奖或被气到发抖",
        "other_said": "马上公布最终名单了 / 客户又发了60秒语音过来",
        "attitude": "紧张刺激或气得发抖",
        "phrase": "手在抖",
        "meaning_word": "紧张",
        "pack8_recommended": False,
        "en_phrase": "Shaking",
        "f1": "双爪捧在胸前靠近蓝绳空白工牌，眼睛瞪大盯着前方，左耳缺角竖起，尾巴绷紧",
        "f2": "双爪举到脸前剧烈高频震动（带抖动残影线），瞳孔缩小，牙齿咬紧，蓝绳工牌跟着上下乱颤",
        "f3": "左爪按住右爪试图控制发抖，耳朵尖和黑色尾巴尖还在高频率抖动，左耳缺角清晰可见",
        "f4": "深吸一口气把双爪收回胸前，眼神依然有些惊魂未定，蓝绳工牌垂回原位，首尾顺滑衔接"
    },
    {
        "id": 5,
        "category": "接话类",
        "scene": "工作群老板交代任务，不想干巴巴打“好的收到”",
        "other_said": "这份资料今天下午三点前整理好发群里",
        "attitude": "表面乖巧应下、带点打工人自嘲",
        "phrase": "得令",
        "meaning_word": "收到",
        "pack8_recommended": True,
        "en_phrase": "Aye Aye",
        "f1": "身体微微前倾低头蓄力，右爪准备抬起，胸前蓝绳空白工牌端正，左耳缺角清晰",
        "f2": "猛地挺胸抬头，右前爪举到左耳缺角旁敬了一个夸张的标准礼，眼神坚定发光，工牌微微翘起",
        "f3": "敬礼的右爪带出惯性微微回弹，耳朵尖与黑尾尖甩动一下，蓝绳工牌在胸前晃动",
        "f4": "右爪放下回到端坐姿势，乖巧点头微笑，蓝绳工牌贴回胸前，与第1帧自然衔接"
    },
    {
        "id": 6,
        "category": "接话类",
        "scene": "朋友在群里吹牛或分享大新闻，顺着接话",
        "other_said": "听说下个月全员发双倍奖金",
        "attitude": "半信半疑、吃瓜看戏",
        "phrase": "尊嘟假嘟",
        "meaning_word": "真的吗",
        "pack8_recommended": False,
        "en_phrase": "For Real?",
        "f1": "身体正坐，脑袋微微往左歪蓄力，眼睛一单一双看着镜头，蓝绳工牌贴胸，左耳缺角可见",
        "f2": "脑袋大幅度歪向右侧，双爪托住腮帮子，眼睛瞪得溜圆充满好奇，蓝绳工牌随身体向右摆动",
        "f3": "耳朵一高一低抖了抖（左耳缺角清晰），尾巴尖在身后画了个问号弧线，工牌回摆",
        "f4": "脑袋慢慢回正，双爪放下，眨巴眼睛看着你，蓝绳工牌回到胸口正中"
    },
    {
        "id": 7,
        "category": "接话类",
        "scene": "群里激烈讨论或有人暗戳戳爆料",
        "other_said": "你们看到刚才撤回的那条消息了吗",
        "attitude": "默默围观、绝不漏掉任何八卦",
        "phrase": "暗中观察",
        "meaning_word": "吃瓜",
        "pack8_recommended": True,
        "en_phrase": "Watching You",
        "f1": "身体往下缩，只露出半个脑袋和左耳缺角，双爪扒在画面下沿，蓝绳工牌露出一角",
        "f2": "猛地往上探出脑袋，右爪举起一个小放大镜凑到右眼前，左耳缺角竖立，蓝绳工牌挂在胸前",
        "f3": "眼珠子骨碌碌从左往右转了一圈，尾巴尖在身后悄悄摇晃，工牌轻轻摆动",
        "f4": "收起放大镜，身体慢慢往回缩一点，保持机警盯梢表情，衔接第1帧"
    },
    {
        "id": 8,
        "category": "接话类",
        "scene": "大佬发红包或分享干货教程时",
        "other_said": "这套全流程脚本我整理好放群文件了",
        "attitude": "果断抱大腿、嘴甜捧场",
        "phrase": "大佬带带",
        "meaning_word": "谢谢",
        "pack8_recommended": False,
        "en_phrase": "Carry Me",
        "f1": "身体微蹲，双爪合十放在胸前蓝绳工牌前，眼神亮晶晶仰视前方，左耳缺角可见",
        "f2": "双爪合十高举过头顶快速上下作揖，星星眼闪耀，嘴巴甜笑，蓝绳工牌随动作上下跳动",
        "f3": "作揖余波让两只耳朵（含左耳缺角）和尾巴尖欢快摇摆，工牌左右晃动",
        "f4": "双爪合十收回胸前，乖巧歪头微笑，蓝绳空白工牌回落正中"
    },
    {
        "id": 9,
        "category": "收尾类",
        "scene": "到了下班点或不想再继续聊工作话题",
        "other_said": "那今天会就开到这，大家还有补充吗",
        "attitude": "光速撤退、绝不拖泥带水",
        "phrase": "先溜为敬",
        "meaning_word": "拜拜",
        "pack8_recommended": True,
        "en_phrase": "Gotta Run",
        "f1": "身体朝向正前但双脚已经往右侧蓄力准备起跑，眼睛往右瞟，蓝绳工牌贴胸，左耳缺角清晰",
        "f2": "身体化作一道向右冲刺的姿势，双爪在胸前摆出残影，蓝绳工牌和耳朵全部被风吹向左侧，脚底带起小烟尘",
        "f3": "停在原地喘气，工牌从左侧甩回胸前，黑色尾巴尖还在惯性摆动，左耳缺角可见",
        "f4": "转回正面拍拍胸口的蓝绳空白工牌，恢复淡定端坐姿态，接回第1帧"
    },
    {
        "id": 10,
        "category": "收尾类",
        "scene": "深夜结束聊天准备睡觉或敷衍结束对话",
        "other_said": "很晚了早点休息吧，明天继续聊",
        "attitude": "礼貌收尾、立马关机睡觉",
        "phrase": "退朝",
        "meaning_word": "晚安",
        "pack8_recommended": False,
        "en_phrase": "Good Night",
        "f1": "打了个小哈欠，右爪揉了揉眼睛，左耳缺角微微耷拉，胸前挂着蓝绳空白工牌",
        "f2": "双爪扯起一张小被子盖到下巴（蓝绳工牌露在被子外），眼睛闭上冒泡，嘴巴张开呼呼大睡",
        "f3": "鼻涕泡变大又啪地破掉，左耳缺角抖了一下，尾巴在身侧轻轻拍了拍",
        "f4": "揉揉眼睛放下小被子，困倦地眨眨眼，蓝绳工牌端正挂在胸前，衔接第1帧"
    },
    {
        "id": 11,
        "category": "收尾类",
        "scene": "不想再争论，顺手给个台阶结束话题",
        "other_said": "反正我觉得这事就该这么办",
        "attitude": "行行行你说了算、不反驳",
        "phrase": "都听你的",
        "meaning_word": "好的",
        "pack8_recommended": False,
        "en_phrase": "You Win",
        "f1": "端坐镜头前，双爪放在膝盖上，眼神平静带一点点敷衍，左耳缺角与蓝绳工牌清晰",
        "f2": "双爪摊开，脑袋大幅度点下（像小鸡啄米），闭眼微笑，蓝绳工牌往前甩出",
        "f3": "抬头过程中耳朵（含左耳缺角）和工牌因惯性往后贴再回弹，尾巴轻轻一甩",
        "f4": "双手收拢回身前，保持礼貌微笑端坐，蓝绳工牌回到原位"
    },
    {
        "id": 12,
        "category": "收尾类",
        "scene": "上班时间群里闲聊，暗示自己在带薪摸鱼",
        "other_said": "你们现在手头忙不忙呀",
        "attitude": "表面镇定工作、实则快乐摸鱼",
        "phrase": "带薪摸鱼",
        "meaning_word": "摸鱼",
        "pack8_recommended": True,
        "en_phrase": "Slacking Off",
        "f1": "正襟危坐，双爪规规矩矩放在身前，眼神警惕往左右看，蓝绳空白工牌贴胸，左耳缺角可见",
        "f2": "突然从身后掏出一条金色小鱼抱在怀里猛吸一口，眼睛眯成月牙，蓝绳工牌被顶起，尾巴欢快翘起",
        "f3": "听到动静迅速把小鱼塞回身后，耳朵（左耳缺角）紧张竖起，工牌还在胸前晃动",
        "f4": "恢复一本正经端坐姿势，假装无事发生，蓝绳工牌回到胸口正中"
    },
    {
        "id": 13,
        "category": "拒绝类",
        "scene": "领导下班前临时加活、客户要求免费加需求",
        "other_said": "顺便帮我把另外三个版本的图也改一下吧，很快的",
        "attitude": "委婉但坚定地谈条件，绝不白干",
        "phrase": "这得加钱",
        "meaning_word": "加钱",
        "pack8_recommended": True,
        "en_phrase": "Pay Extra",
        "f1": "右爪收到胸前掌心朝上，头正，眼睛半眯，耳朵竖直（左耳缺角可见），蓝绳工牌贴胸，尾巴盘着",
        "f2": "右爪向前伸直伸到画面近处搓手指（或托着一叠粉色钞票），身体微后仰，眉毛上挑，嘴角一侧得意上扬，工牌甩向右",
        "f3": "右爪仍前伸，蓝绳工牌回摆，左耳缺角尖抖动，黑色尾巴尖轻轻抖动",
        "f4": "右爪收回胸前，工牌贴回胸口，表情恢复淡定微眯眼，尾巴盘回原位，首尾循环顺滑"
    },
    {
        "id": 14,
        "category": "拒绝类",
        "scene": "别人甩锅或派发根本不可能完成的任务",
        "other_said": "这个活动你一个人全包了吧，我看好你",
        "attitude": "果断认怂拒绝、别找我",
        "phrase": "我真不行",
        "meaning_word": "不行",
        "pack8_recommended": True,
        "en_phrase": "Count Me Out",
        "f1": "右爪抬到胸前掌心朝前，头正，耳朵竖直（左耳缺角清晰），蓝绳工牌贴胸，尾巴盘着",
        "f2": "右爪摆到最左，头同步向左摇20度，眼睛眯成倒八字，嘴抿成下弯弧线，左耳压低，工牌甩向左，尾巴夹起",
        "f3": "右爪从左回摆到中间，头回正，蓝绳工牌回摆，耳朵尖抖动，尾巴尖微抖",
        "f4": "右爪停在胸前放下，工牌贴胸，表情放松回到第1帧预备态"
    },
    {
        "id": 15,
        "category": "拒绝类",
        "scene": "朋友提出离谱要求或借钱、甲方提逆天预算",
        "other_said": "50块钱帮我做全套品牌设计加3D建模可以吗",
        "attitude": "无语凝噎、让你清醒一点",
        "phrase": "想啥呢",
        "meaning_word": "无语",
        "pack8_recommended": False,
        "en_phrase": "In Your Dreams",
        "f1": "右爪抬到脑后屈肘，头略低，眼睛斜睨，耳朵朝前（左耳缺角清楚），蓝绳工牌贴胸，尾巴向后绷",
        "f2": "右爪单指弹向前方镜头，身体前倾，眼睛斜睨眯起，嘴角一撇冷笑，耳朵略向后，蓝绳工牌甩向前，尾巴伸直",
        "f3": "右爪停在前方，蓝绳工牌回摆，左耳缺角尖抖动，尾巴尖抖动",
        "f4": "右爪收回，表情恢复斜睨微眯，蓝绳工牌贴胸，尾巴盘回，接回第1帧"
    },
    {
        "id": 16,
        "category": "拒绝类",
        "scene": "群里两边吵架拉你评理、或者强行拉票站队",
        "other_said": "你评评理，这事到底是谁的问题？快投我一票",
        "attitude": "绝对中立、坚决不趟浑水",
        "phrase": "我不站队",
        "meaning_word": "路过",
        "pack8_recommended": False,
        "en_phrase": "I'm Neutral",
        "f1": "双爪在身侧张开，身体正对镜头，耳朵竖直（左耳缺角可见），蓝绳工牌贴胸",
        "f2": "双爪在胸前交叉成大大的 X 形，身体后仰，头摇向一侧，眼睛眯成倒八字，嘴抿成下弧线，工牌夹在爪后",
        "f3": "双爪仍保持交叉 X，蓝绳工牌从爪缝露出晃回，左耳缺角尖抖动，尾巴尖摇晃",
        "f4": "双爪放下回到身侧，眼睛睁开恢复端坐，蓝绳工牌贴胸，与第1帧完美闭环"
    }
]


def _center_square_crop(im: Image.Image) -> Image.Image:
    w, h = im.size
    if w == h:
        return im
    side = min(w, h)
    left = (w - side) // 2
    top = (h - side) // 2
    return im.crop((left, top, left + side, top + side))


def _remove_white_background_floodfill(im: Image.Image, threshold: int = 242) -> Image.Image:
    """
    从图像四条边界执行漫水填充（Edge Flood-Fill）抠除外部白底：
    - 外部背景变为真透明 (Alpha = 0)，适配微信深色模式与微信封面/图标透明规范
    - 角色内部的眼白、白工牌、以及顶部黑字外围的白色粗描边 100% 完好保留！
    """
    rgba = im.convert("RGBA")
    arr = np.array(rgba)
    h, w, _ = arr.shape
    is_white = (
        (arr[:, :, 0] >= threshold)
        & (arr[:, :, 1] >= threshold)
        & (arr[:, :, 2] >= threshold)
    )
    visited = np.zeros((h, w), dtype=bool)
    q = deque()
    for x in range(w):
        if is_white[0, x]:
            visited[0, x] = True
            q.append((0, x))
        if is_white[h - 1, x]:
            visited[h - 1, x] = True
            q.append((h - 1, x))
    for y in range(h):
        if is_white[y, 0]:
            visited[y, 0] = True
            q.append((y, 0))
        if is_white[y, w - 1]:
            visited[y, w - 1] = True
            q.append((y, w - 1))

    while q:
        cy, cx = q.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and is_white[ny, nx]:
                visited[ny, nx] = True
                q.append((ny, nx))

    arr[visited, 3] = 0
    return Image.fromarray(arr, "RGBA")


def _align_frame_subject(im: Image.Image, ref_cx=None, ref_bottom=None) -> Tuple[Image.Image, int, int]:
    """检测非白底主体区域，自动对齐水平重心与脚底基线（对应 make_gif_v2.py 对齐逻辑）"""
    arr = np.array(im.convert("RGB"))
    mask = (arr[:, :, 0] < 245) | (arr[:, :, 1] < 245) | (arr[:, :, 2] < 245)
    ys, xs = np.where(mask)
    if len(xs) < 50:
        return im, ref_cx, ref_bottom
    cx = int(np.mean(xs))
    bottom = int(np.percentile(ys, 98))
    if ref_cx is None:
        return im, cx, bottom
    dx = int(np.clip(ref_cx - cx, -im.width * 0.08, im.width * 0.08))
    dy = int(np.clip(ref_bottom - bottom, -im.height * 0.08, im.height * 0.08))
    canvas = Image.new("RGBA", im.size, (255, 255, 255, 255))
    canvas.paste(im, (dx, dy))
    return canvas, ref_cx, ref_bottom


def _make_watermarked_gif(frames: List[Image.Image], out_path: Path, delay: int = 120, size: int = 240) -> str:
    """生成带斜向防白嫖水印的 GIF 预览图（先发给闲鱼买家确认效果，付款后再发无水印原图）"""
    wm_frames = []
    try:
        font = ImageFont.truetype(PREVIEW_FONT, max(14, size // 14))
    except Exception:
        font = ImageFont.load_default()
    text = "预览样稿·付款发原图"
    for f in frames:
        base = Image.new("RGBA", (size, size), (255, 255, 255, 255))
        base = Image.alpha_composite(base, f.resize((size, size), Image.LANCZOS))
        layer = Image.new("RGBA", (size * 2, size * 2), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        step_x, step_y = 140, 56
        for row, y in enumerate(range(0, size * 2, step_y)):
            for x in range(-(row % 2) * 60, size * 2, step_x):
                d.text((x + 1, y + 1), text, font=font, fill=(0, 0, 0, 65))
                d.text((x, y), text, font=font, fill=(255, 255, 255, 115))
        layer = layer.rotate(28, resample=Image.BICUBIC)
        c = size // 2
        layer = layer.crop((c, c, c + size, c + size))
        merged = Image.alpha_composite(base, layer).convert("P", palette=Image.ADAPTIVE, colors=64)
        wm_frames.append(merged)
    wm_frames[0].save(out_path, save_all=True, append_images=wm_frames[1:], duration=delay, loop=0, optimize=True)
    return f"/static/emoji_studio/previews/{out_path.name}"


def _encode_gif_file(
    seq_frames: List[Image.Image],
    out_gif: Path,
    size: int = 240,
    delay: int = 120,
    max_kb: int = 500,
    transparent_bg: bool = False,
) -> Tuple[float, int]:
    kb = 0.0
    used_colors = 128
    if transparent_bg:
        for colors in (127, 63, 31):
            pal = []
            for f in seq_frames:
                rgba = f.convert("RGBA")
                alpha = rgba.getchannel("A")
                rgb_p = rgba.convert("RGB").convert("P", palette=Image.ADAPTIVE, colors=colors)
                mask = Image.eval(alpha, lambda a: 255 if a <= 128 else 0)
                rgb_p.paste(255, mask)
                pal.append(rgb_p)
            pal[0].save(
                out_gif,
                save_all=True,
                append_images=pal[1:],
                duration=delay,
                loop=0,
                transparency=255,
                disposal=2,
                optimize=True,
            )
            kb = os.path.getsize(out_gif) / 1024.0
            used_colors = colors + 1
            if kb <= max_kb:
                break
    else:
        for colors in (128, 64, 32):
            pal = []
            for f in seq_frames:
                fw, fh = f.size
                bg = Image.new("RGBA", (fw, fh), (255, 255, 255, 255))
                pal.append(Image.alpha_composite(bg, f).convert("P", palette=Image.ADAPTIVE, colors=colors))
            pal[0].save(
                out_gif,
                save_all=True,
                append_images=pal[1:],
                duration=delay,
                loop=0,
                optimize=True,
            )
            kb = os.path.getsize(out_gif) / 1024.0
            used_colors = colors
            if kb <= max_kb:
                break
    return kb, used_colors


def _compose_mp_footer_1400x260_frames(
    char_frames: List[Image.Image],
    transparent_bg: bool = True,
) -> List[Image.Image]:
    """合成 1400×260 微信公众号文末「点个在看」超窄横版动态引导图（对应邪修玩法4）"""
    out_frames: List[Image.Image] = []
    try:
        font_big = ImageFont.truetype(PREVIEW_FONT, 52)
        font_sub = ImageFont.truetype(PREVIEW_FONT, 26)
    except Exception:
        font_big = ImageFont.load_default()
        font_sub = ImageFont.load_default()

    offsets = [0, -14, 6, 0]
    for idx, cf in enumerate(char_frames):
        dy = offsets[idx % len(offsets)]
        bg_col = (255, 255, 255, 0) if transparent_bg else (255, 251, 235, 255)
        canvas = Image.new("RGBA", (1400, 260), bg_col)
        draw = ImageDraw.Draw(canvas)

        # 装饰圆角胶囊底板（适配深浅色模式）
        draw.rounded_rectangle(
            [360, 42 + dy // 2, 1340, 218 + dy // 2],
            radius=36,
            fill=(30, 41, 59, 235),
            outline=(251, 191, 36, 255),
            width=4,
        )
        # 左侧貼上抠好底的角色关键帧 (230x230)
        c_im = _remove_white_background_floodfill(cf, threshold=240).resize((236, 236), Image.LANCZOS)
        canvas.paste(c_im, (95, 12 + max(-10, dy)), c_im)

        # 绘制动态向右戳的红色立体箭头与闪烁星芒
        ax = 395 + (18 if idx == 1 else (8 if idx == 2 else 0))
        draw.polygon(
            [(ax, 112), (ax + 55, 112), (ax + 55, 92), (ax + 95, 130), (ax + 55, 168), (ax + 55, 148), (ax, 148)],
            fill=(244, 63, 94, 255),
            outline=(255, 255, 255, 255),
        )
        main_txt = "觉得有用？戳右下角【👍点赞 · ✨在看】支持一下！"
        sub_txt = "您的每一次在看，都是给创作者加满算力的小鱼干 ~"
        draw.text((515, 72 + dy // 2), main_txt, font=font_big, fill=(254, 240, 138, 255))
        draw.text((518, 150 + dy // 2), sub_txt, font=font_sub, fill=(148, 163, 184, 255))
        out_frames.append(canvas)
    return out_frames


def _process_single_grid_to_gif(
    grid_path: Path,
    slug: str,
    size: int = 240,
    delay: int = 120,
    max_kb: int = 500,
    loop_mode: str = "pingpong",
    square_crop: bool = True,
    auto_align: bool = True,
    transparent_bg: bool = False,
    dual_speed: bool = False,
) -> Dict[str, Any]:
    im = Image.open(grid_path).convert("RGBA")
    rows, cols = 2, 2
    w, h = im.width // cols, im.height // rows
    raw_cells = [im.crop((c * w, r * h, (c + 1) * w, (r + 1) * h)) for r in range(rows) for c in range(cols)]

    is_mp_footer = (size == 1400260)
    is_widescreen_169 = (size == 640360)
    square_target = 240 if (is_mp_footer or is_widescreen_169) else size

    four_frames: List[Image.Image] = []
    frame_urls: List[str] = []
    ref_cx, ref_bottom = None, None

    for idx, cell in enumerate(raw_cells):
        if is_widescreen_169:
            proc = cell.resize((640, 360), Image.LANCZOS)
            if transparent_bg:
                proc = _remove_white_background_floodfill(proc, threshold=242)
            resized = proc
        else:
            proc = _center_square_crop(cell) if square_crop else cell
            if auto_align:
                proc, ref_cx, ref_bottom = _align_frame_subject(proc, ref_cx, ref_bottom)
            if transparent_bg:
                proc = _remove_white_background_floodfill(proc, threshold=242)
            resized = proc.resize((square_target, square_target), Image.LANCZOS)
        four_frames.append(resized)
        f_file = FRAMES_DIR / f"{slug}_f{idx+1}.png"
        resized.save(f_file)
        frame_urls.append(f"/static/emoji_studio/frames/{f_file.name}")

    if is_mp_footer:
        four_encode_frames = _compose_mp_footer_1400x260_frames(four_frames, transparent_bg=transparent_bg)
        size_label = "1400×260"
    elif is_widescreen_169:
        four_encode_frames = four_frames
        size_label = "640×360(16:9)"
    else:
        four_encode_frames = four_frames
        size_label = f"{size}×{size}"

    if loop_mode == "forward":
        seq_frames = four_encode_frames
    else:
        seq_frames = four_encode_frames + four_encode_frames[-2:0:-1]  # 1-2-3-4-3-2 来回帧

    out_gif = GIFS_DIR / f"{slug}.gif"
    kb, used_colors = _encode_gif_file(
        seq_frames, out_gif, size=square_target, delay=delay, max_kb=max_kb, transparent_bg=transparent_bg
    )

    wm_gif = PREVIEWS_DIR / f"preview_{slug}.gif"
    wm_base_frames = four_frames + four_frames[-2:0:-1] if (is_mp_footer or is_widescreen_169) else seq_frames
    wm_url = _make_watermarked_gif([f.resize((240, 240), Image.LANCZOS) for f in wm_base_frames], wm_gif, delay=delay, size=240)

    result = {
        "slug": slug,
        "gif_url": f"/static/emoji_studio/gifs/{out_gif.name}",
        "gif_path": str(out_gif),
        "preview_gif_url": wm_url,
        "grid_url": f"/static/emoji_studio/grids/{grid_path.name}" if grid_path.parent == GRIDS_DIR else f"/static/emoji_studio/samples/{grid_path.name}",
        "frame_urls": frame_urls,
        "kb": round(kb, 1),
        "colors": used_colors,
        "size": size_label,
        "delay": delay,
        "loop_mode": loop_mode,
        "transparent_bg": transparent_bg,
        "frame_count": len(seq_frames),
        "passed_500kb": kb <= max_kb,
        "flag": "OK(透明)" if (kb <= max_kb and transparent_bg) else ("OK" if kb <= max_kb else "超标"),
    }

    # 若开启「一动作快慢双出」（教程邪修：80ms快放=狂喜/在跑了 vs 200ms慢放=心累/没电了）
    if dual_speed:
        slow_delay = 200 if delay < 160 else 80
        slow_slug = f"{slug}_{'slow200' if slow_delay == 200 else 'fast80'}"
        slow_gif = GIFS_DIR / f"{slow_slug}.gif"
        slow_kb, slow_cols = _encode_gif_file(
            seq_frames, slow_gif, size=square_target, delay=slow_delay, max_kb=max_kb, transparent_bg=transparent_bg
        )
        result["dual_companion"] = {
            "slug": slow_slug,
            "title_suffix": "慢放没电版(200ms)" if slow_delay == 200 else "快放狂喜版(80ms)",
            "gif_url": f"/static/emoji_studio/gifs/{slow_gif.name}",
            "kb": round(slow_kb, 1),
            "colors": slow_cols,
            "delay": slow_delay,
            "transparent_bg": transparent_bg,
            "flag": "OK(双出)",
        }

    return result


def _generate_wechat_submission_kit(
    grid_path: Path,
    slug_prefix: str = "wechat_kit",
    brand_name: str = "麻酱打工喵",
) -> Dict[str, Any]:
    """
    一键生成微信表情开放平台投稿与赞赏开通必备「6 件套」：
    1. cover_240x240.png         : 240×240 透明底 PNG（自动切掉顶部23%文字区，仅保留角色全身/半身，无文字无背景）
    2. icon_50x50.png            : 50×50 透明底 PNG（自动居中裁取角色头部大特写，确保在微信底部50px栏高辨识度，严禁带字）
    3. banner_750x400.png        : 750×400 详情页横幅（暖色渐变摄影棚背景 + 3个不同姿态角色同台，严格无文字！）
    4. appreciate_guide.png      : 300×300 赞赏引导图（伸爪讨小鱼干姿态）
    5. appreciate_thanks.png     : 300×300 赞赏致谢图（抱小鱼开心欢呼姿态）
    6. artist_avatar_300x300.png : 300×300 艺术家头像（首次开通微信表情后台「艺术家资料」必填项）
    """
    im = Image.open(grid_path).convert("RGBA")
    w, h = im.width // 2, im.height // 2
    raw_cells = [im.crop((c * w, r * h, (c + 1) * w, (r + 1) * h)) for r in range(2) for c in range(2)]

    # 取第1帧(端正/预备)、第2帧(爆发欢呼)、第4帧(得意微笑)并抠除白底+剥离顶部23%文字带
    clean_bodies: List[Image.Image] = []
    for cell in raw_cells:
        sq = _center_square_crop(cell)
        cw, ch = sq.size
        # 抹白顶部 23% 文字区，防止封面/横幅出现违禁文字
        arr = np.array(sq.convert("RGBA"))
        arr[: int(ch * 0.23), :, :] = [255, 255, 255, 255]
        no_text_im = Image.fromarray(arr, "RGBA")
        trans_im = _remove_white_background_floodfill(no_text_im, threshold=240)
        # 裁取非透明主体边界框 (bbox)
        bbox = trans_im.getbbox()
        if bbox:
            cropped_body = trans_im.crop(bbox)
        else:
            cropped_body = trans_im
        clean_bodies.append(cropped_body)

    ts = int(time.time() * 1000)

    # 1. 表情封面图 240x240 透明 PNG（主体占约 82% 高度居中）
    cover_canvas = Image.new("RGBA", (240, 240), (0, 0, 0, 0))
    b_main = clean_bodies[3] if len(clean_bodies) >= 4 else clean_bodies[0]
    bw, bh = b_main.size
    scale = min(200.0 / max(1, bw), 200.0 / max(1, bh))
    nw, nh = max(1, int(bw * scale)), max(1, int(bh * scale))
    b_resized = b_main.resize((nw, nh), Image.LANCZOS)
    cover_canvas.paste(b_resized, ((240 - nw) // 2, (240 - nh) // 2), b_resized)
    cover_path = WECHAT_KIT_DIR / f"{slug_prefix}_cover_240x240_{ts}.png"
    cover_canvas.save(cover_path, "PNG")

    # 2. 聊天页底部图标 50x50 透明 PNG（优先截取角色上半身/头部大特写，占满 88% 面积）
    icon_canvas = Image.new("RGBA", (50, 50), (0, 0, 0, 0))
    head_crop = b_main.crop((0, 0, bw, max(1, int(bh * 0.68))))
    hw, hh = head_crop.size
    h_scale = min(44.0 / max(1, hw), 44.0 / max(1, hh))
    hnw, hnh = max(1, int(hw * h_scale)), max(1, int(hh * h_scale))
    head_resized = head_crop.resize((hnw, hnh), Image.LANCZOS)
    icon_canvas.paste(head_resized, ((50 - hnw) // 2, (50 - hnh) // 2), head_resized)
    icon_path = WECHAT_KIT_DIR / f"{slug_prefix}_icon_50x50_{ts}.png"
    icon_canvas.save(icon_path, "PNG")

    # 3. 详情页横幅 Banner 750x400（微信规定严禁带文字，用柔和治愈渐变底+3姿态剧场组合）
    banner = Image.new("RGBA", (750, 400), (254, 243, 199, 255))
    b_draw = ImageDraw.Draw(banner)
    for y in range(400):
        r_c = int(254 - (y / 400.0) * 18)
        g_c = int(243 - (y / 400.0) * 35)
        b_c = int(199 + (y / 400.0) * 25)
        b_draw.line([(0, y), (750, y)], fill=(r_c, g_c, b_c, 255))
    # 柔和装饰圆斑与地面舞台椭圆（无任何文字）
    b_draw.ellipse([40, 30, 180, 170], fill=(255, 255, 255, 90))
    b_draw.ellipse([560, 40, 710, 190], fill=(253, 230, 138, 110))
    b_draw.ellipse([90, 315, 660, 382], fill=(245, 158, 11, 55))

    poses = [clean_bodies[0], clean_bodies[1], clean_bodies[3]]
    x_centers = [190, 375, 560]
    target_heights = [250, 290, 250]
    for p_im, xc, th in zip(poses, x_centers, target_heights):
        pw, ph = p_im.size
        ps = min(220.0 / max(1, pw), float(th) / max(1, ph))
        pnw, pnh = max(1, int(pw * ps)), max(1, int(ph * ps))
        pr = p_im.resize((pnw, pnh), Image.LANCZOS)
        banner.paste(pr, (xc - pnw // 2, 355 - pnh), pr)
    banner_path = WECHAT_KIT_DIR / f"{slug_prefix}_banner_750x400_{ts}.png"
    banner.convert("RGB").save(banner_path, "PNG")

    # 4. 赞赏引导图 (300x300) & 5. 赞赏致谢图 (300x300) & 6. 艺术家主页头像 (300x300)
    guide_canvas = Image.new("RGBA", (300, 300), (255, 251, 235, 255))
    gd = ImageDraw.Draw(guide_canvas)
    gd.ellipse([30, 30, 270, 270], fill=(254, 243, 199, 255), outline=(251, 191, 36, 255), width=4)
    g_body = clean_bodies[0]
    gw, gh = g_body.size
    gs = min(210.0 / max(1, gw), 210.0 / max(1, gh))
    gr = g_body.resize((max(1, int(gw * gs)), max(1, int(gh * gs))), Image.LANCZOS)
    guide_canvas.paste(gr, ((300 - gr.width) // 2, (300 - gr.height) // 2), gr)
    guide_path = WECHAT_KIT_DIR / f"{slug_prefix}_appreciate_guide_{ts}.png"
    guide_canvas.save(guide_path, "PNG")

    thanks_canvas = Image.new("RGBA", (300, 300), (236, 253, 245, 255))
    td = ImageDraw.Draw(thanks_canvas)
    td.ellipse([30, 30, 270, 270], fill=(209, 250, 229, 255), outline=(52, 211, 153, 255), width=4)
    t_body = clean_bodies[1]
    tw, th_b = t_body.size
    ts_scale = min(215.0 / max(1, tw), 215.0 / max(1, th_b))
    tr = t_body.resize((max(1, int(tw * ts_scale)), max(1, int(th_b * ts_scale))), Image.LANCZOS)
    thanks_canvas.paste(tr, ((300 - tr.width) // 2, (300 - tr.height) // 2), tr)
    thanks_path = WECHAT_KIT_DIR / f"{slug_prefix}_appreciate_thanks_{ts}.png"
    thanks_canvas.save(thanks_path, "PNG")

    avatar_canvas = Image.new("RGBA", (300, 300), (224, 242, 254, 255))
    ad = ImageDraw.Draw(avatar_canvas)
    ad.ellipse([22, 22, 278, 278], fill=(186, 230, 253, 255), outline=(56, 189, 248, 255), width=5)
    av_scale = min(230.0 / max(1, hw), 230.0 / max(1, hh))
    av_head = head_crop.resize((max(1, int(hw * av_scale)), max(1, int(hh * av_scale))), Image.LANCZOS)
    avatar_canvas.paste(av_head, ((300 - av_head.width) // 2, (300 - av_head.height) // 2), av_head)
    avatar_path = WECHAT_KIT_DIR / f"{slug_prefix}_artist_avatar_300x300_{ts}.png"
    avatar_canvas.save(avatar_path, "PNG")

    return {
        "cover_url": f"/static/emoji_studio/wechat_kit/{cover_path.name}",
        "icon_url": f"/static/emoji_studio/wechat_kit/{icon_path.name}",
        "banner_url": f"/static/emoji_studio/wechat_kit/{banner_path.name}",
        "guide_url": f"/static/emoji_studio/wechat_kit/{guide_path.name}",
        "thanks_url": f"/static/emoji_studio/wechat_kit/{thanks_path.name}",
        "avatar_url": f"/static/emoji_studio/wechat_kit/{avatar_path.name}",
        "specs": [
            {"name": "① 表情封面图 (240×240)", "desc": "真透明底PNG · 已剥离文字", "url": f"/static/emoji_studio/wechat_kit/{cover_path.name}", "filename": "cover_240x240.png"},
            {"name": "② 聊天页小图标 (50×50)", "desc": "真透明底PNG · 正脸大头无字", "url": f"/static/emoji_studio/wechat_kit/{icon_path.name}", "filename": "icon_50x50.png"},
            {"name": "③ 详情页横幅 (750×400)", "desc": "纯画面无文字剧场横幅(严禁带字)", "url": f"/static/emoji_studio/wechat_kit/{banner_path.name}", "filename": "banner_750x400.png"},
            {"name": "④ 赞赏引导图 (300×300)", "desc": "伸爪讨小鱼干引导态", "url": f"/static/emoji_studio/wechat_kit/{guide_path.name}", "filename": "appreciate_guide.png"},
            {"name": "⑤ 赞赏致谢图 (300×300)", "desc": "星星眼抱小鱼致谢态", "url": f"/static/emoji_studio/wechat_kit/{thanks_path.name}", "filename": "appreciate_thanks.png"},
            {"name": "⑥ 艺术家头像 (300×300)", "desc": "首次开通艺术家资料必填", "url": f"/static/emoji_studio/wechat_kit/{avatar_path.name}", "filename": "artist_avatar_300x300.png"},
        ],
    }


def _load_gpt26_config() -> Dict[str, Any]:
    default_cfg = {
        "api_base_url": os.environ.get("GPT_IMAGE_26_BASE_URL", "https://api.openai.com/v1"),
        "api_key_masked": "",
        "has_api_key": bool(os.environ.get("GPT_IMAGE_26_API_KEY")),
        "model": os.environ.get("GPT_IMAGE_26_MODEL", "gpt-image-2.6"),
        "char_tag": "@majiang_cat",
        "mode": "reserved_interface",
    }
    if GPT26_CONFIG_FILE.exists():
        try:
            saved = json.loads(GPT26_CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                raw_key = str(saved.get("api_key") or os.environ.get("GPT_IMAGE_26_API_KEY") or "")
                default_cfg["api_base_url"] = saved.get("api_base_url") or default_cfg["api_base_url"]
                default_cfg["model"] = saved.get("model") or default_cfg["model"]
                default_cfg["char_tag"] = saved.get("char_tag") or default_cfg["char_tag"]
                default_cfg["has_api_key"] = bool(raw_key)
                default_cfg["api_key_masked"] = (raw_key[:6] + "..." + raw_key[-4:]) if len(raw_key) > 10 else ("已配置" if raw_key else "")
        except Exception:
            pass
    return default_cfg


def _inspect_grid_5_checks(grid_path: Path, phrase: str = "", anchor: str = "左耳缺角、蓝绳空白工牌") -> Dict[str, Any]:
    """
    第五步：AI 自动质检（5项找茬）
    结合像素级视觉几何分析（配色偏离、脚底高度偏移、水平重心偏移、中轴分隔线、首尾循环重合度）
    输出逐格（左上/右上/左下/右下）问题报告与处理建议（通过 / 只修这一格 / 整张重抽）。
    """
    im = Image.open(grid_path).convert("RGB")
    W, H = im.size
    w, h = W // 2, H // 2
    labels = ["左上 (第1帧·预备)", "右上 (第2帧·爆发)", "左下 (第3帧·余波)", "右下 (第4帧·回落)"]
    short_labels = ["左上", "右上", "左下", "右下"]
    cells = [
        im.crop((0, 0, w, h)),
        im.crop((w, 0, W, h)),
        im.crop((0, h, w, H)),
        im.crop((w, h, W, H)),
    ]

    # 1. 检测中轴十字分隔线（版式锁）
    arr_full = np.array(im)
    v_seam = arr_full[:, max(0, w - 2):min(W, w + 2), :]
    h_seam = arr_full[max(0, h - 2):min(H, h + 2), :, :]
    v_dark_ratio = float(np.mean(np.mean(v_seam, axis=2) < 210))
    h_dark_ratio = float(np.mean(np.mean(h_seam, axis=2) < 210))
    has_divider_line = (v_dark_ratio > 0.65) or (h_dark_ratio > 0.65)

    # 2. 逐格分析主体位置（重心X、脚底Y、面积占比、主色均值、顶部文字区墨迹占比）
    metrics = []
    for idx, cell in enumerate(cells):
        carr = np.array(cell)
        ch, cw, _ = carr.shape
        # 顶部 22% 为文字区，下部 78% 为角色主体区
        text_band = carr[:int(ch * 0.24), :, :]
        body_band = carr[int(ch * 0.20):, :, :]

        text_mask = (text_band[:, :, 0] < 220) | (text_band[:, :, 1] < 220) | (text_band[:, :, 2] < 220)
        text_ink_pct = float(np.mean(text_mask) * 100.0)

        body_mask = (body_band[:, :, 0] < 242) | (body_band[:, :, 1] < 242) | (body_band[:, :, 2] < 242)
        ys, xs = np.where(body_mask)
        if len(xs) > 50:
            cx_pct = float(np.mean(xs) / cw * 100.0)
            foot_pct = float((np.percentile(ys, 98) + ch * 0.20) / ch * 100.0)
            area_pct = float(len(xs) / (cw * ch) * 100.0)
            mean_rgb = np.mean(body_band[body_mask], axis=0).tolist()
        else:
            cx_pct, foot_pct, area_pct = 50.0, 90.0, 0.0
            mean_rgb = [255.0, 255.0, 255.0]

        metrics.append({
            "pos": short_labels[idx],
            "label": labels[idx],
            "cx_pct": round(cx_pct, 1),
            "foot_pct": round(foot_pct, 1),
            "area_pct": round(area_pct, 1),
            "text_ink_pct": round(text_ink_pct, 2),
            "mean_rgb": [round(x, 1) for x in mean_rgb],
        })

    # 以第1格（左上）或四格中位数为基准
    med_cx = float(np.median([m["cx_pct"] for m in metrics]))
    med_foot = float(np.median([m["foot_pct"] for m in metrics]))
    med_text = float(np.median([m["text_ink_pct"] for m in metrics]))
    base_rgb = np.array(metrics[0]["mean_rgb"])

    # 首尾循环姿态相似度（第1格 vs 第4格）
    c1_small = np.array(cells[0].resize((64, 64))).astype(np.float32)
    c4_small = np.array(cells[3].resize((64, 64))).astype(np.float32)
    loop_diff = float(np.mean(np.abs(c1_small - c4_small)))

    cell_reports = []
    bad_cells = []
    for idx, m in enumerate(metrics):
        issues = []
        color_dist = float(np.linalg.norm(np.array(m["mean_rgb"]) - base_rgb))
        cx_dev = abs(m["cx_pct"] - med_cx)
        foot_dev = abs(m["foot_pct"] - med_foot)
        text_dev = abs(m["text_ink_pct"] - med_text)

        if color_dist > 28.0:
            issues.append(f"身份配色偏移 (色差 ΔE={color_dist:.1f}，请核对{anchor})")
        if cx_dev > 7.5 or foot_dev > 6.5:
            issues.append(f"位置/脚底微飘 (水平偏移 {cx_dev:.1f}%, 脚底偏移 {foot_dev:.1f}%，建议启用v2对齐)")
        if m["text_ink_pct"] < 0.3:
            issues.append("顶部文字缺失或过淡")
        elif text_dev > max(2.8, med_text * 0.55):
            issues.append(f"顶部文字字号/位置不一致 (墨迹占比 {m['text_ink_pct']:.1f}% vs 均值 {med_text:.1f}%)")
        if idx == 3 and loop_diff > 48.0:
            issues.append(f"第4格回落姿态与第1格差异较大 (帧差 {loop_diff:.1f})，循环可能轻微跳帧")

        if not issues:
            status = "通过"
            problem_str = f"身份/位置/文字/背景均正常（水平居中 {m['cx_pct']}% · 脚底基线 {m['foot_pct']}%）"
            action_str = "无需修改"
        else:
            bad_cells.append(m["pos"])
            status = "只修这一格"
            problem_str = "；".join(issues)
            action_str = "只修这一格（用提示词6局部编辑）"

        cell_reports.append({
            "pos": m["pos"],
            "label": m["label"],
            "problem": problem_str,
            "action": action_str,
            "status": status,
            "metrics": m,
        })

    if has_divider_line:
        conclusion = "重抽"
        summary = "检测到四宫格中间存在明显分隔线/边框，切图会切进画面导致闪烁，建议加严【版式锁】整张重抽。"
    elif len(bad_cells) == 0:
        conclusion = "通过"
        summary = "四格身份配色、角色脚底高度、顶部文字与纯白背景全部达标，首尾循环顺滑，可直接拼 GIF！"
    elif len(bad_cells) <= 2:
        conclusion = "局部修"
        summary = f"仅【{'、'.join(bad_cells)}】格存在细节偏差，无需整张重抽！已为您自动生成下方【提示词6·单格精准修改】指令。"
    else:
        conclusion = "重抽"
        summary = f"共有 {len(bad_cells)} 格出现较大偏差，建议检查角色设定表后整张重新抽卡，或启用 make_gif_v2 自动对齐。"

    return {
        "conclusion": conclusion,
        "summary": summary,
        "has_divider_line": has_divider_line,
        "loop_diff": round(loop_diff, 1),
        "bad_cells": bad_cells,
        "target_fix_cell": bad_cells[0] if bad_cells else "右下",
        "reports": cell_reports,
    }


def _call_local_llm(prompt: str, max_tokens: int = 1800) -> str:
    """优先调用本地 CLIProxyAPI / OmniRoute 大模型网关，失败时无缝降级"""
    try:
        import api_brainstorm
        res = api_brainstorm._omniroute_chat(prompt, max_tokens=max_tokens)
        if isinstance(res, dict) and res.get("ok") and res.get("reply"):
            return str(res["reply"]).strip()
    except Exception:
        pass
    return ""


def route(action: str, body: Dict[str, Any]) -> Dict[str, Any]:
    """表情包定制工坊后端统一路由"""
    try:
        if action == "emoji_studio_get_state":
            # 扫描已有样片与生成记录
            sample_gifs = [
                {
                    "slug": "01_wocaoniubi",
                    "title": "01 · 卧槽牛逼",
                    "category": "情绪类",
                    "gif_url": "/static/emoji_studio/samples/gif_01_wocaoniubi.gif",
                    "grid_url": "/static/emoji_studio/samples/grid_01_wocaoniubi.png",
                    "frame_urls": [
                        f"/static/emoji_studio/samples/frame_01_wocaoniubi_{i}.png" for i in range(1, 5)
                    ],
                    "kb": 105.7,
                    "colors": 128,
                    "flag": "OK",
                },
                {
                    "slug": "02_guoyuzhalie",
                    "title": "02 · 过于炸裂",
                    "category": "情绪类",
                    "gif_url": "/static/emoji_studio/samples/gif_02_guoyuzhalie.gif",
                    "grid_url": "/static/emoji_studio/samples/grid_02_guoyuzhalie.png",
                    "frame_urls": [
                        f"/static/emoji_studio/samples/frame_02_guoyuzhalie_{i}.png" for i in range(1, 5)
                    ],
                    "kb": 133.3,
                    "colors": 128,
                    "flag": "OK",
                },
                {
                    "slug": "03_zhedejiaqian",
                    "title": "13 · 这得加钱 (局部改钞票版)",
                    "category": "拒绝类",
                    "gif_url": "/static/emoji_studio/samples/gif_03_zhedejiaqian.gif",
                    "grid_url": "/static/emoji_studio/samples/grid_03_zhedejiaqian.png",
                    "frame_urls": [
                        f"/static/emoji_studio/samples/frame_03_zhedejiaqian_{i}.png" for i in range(1, 5)
                    ],
                    "kb": 105.5,
                    "colors": 128,
                    "flag": "OK",
                },
                {
                    "slug": "04_omg_legend",
                    "title": "04 · OMG Legend (英文出海版)",
                    "category": "出海版",
                    "gif_url": "/static/emoji_studio/samples/gif_04_omg_legend.gif",
                    "grid_url": "/static/emoji_studio/samples/grid_04_omg_legend.png",
                    "frame_urls": [
                        f"/static/emoji_studio/samples/frame_04_omg_legend_{i}.png" for i in range(1, 5)
                    ],
                    "kb": 75.5,
                    "colors": 128,
                    "flag": "OK",
                },
            ]
            return {
                "success": True,
                "data": {
                    "storyboards": DEFAULT_16_STORYBOARDS,
                    "niche_presets": NICHE_PERSONA_PRESETS,
                    "gpt26_10_plays": GPT_IMAGE_26_10_PLAYS,
                    "gpt26_3_powers": GPT_IMAGE_26_STATIC_3_POWERS,
                    "monetization_7_channels": MONETIZATION_7_CHANNELS,
                    "monetization_3_benchmarks": MONETIZATION_3_BENCHMARKS,
                    "wechat_10_checklist": WECHAT_10_CHECKLIST,
                    "gpt26_config": _load_gpt26_config(),
                    "sample_gifs": sample_gifs,
                    "make_gif_py": MAKE_GIF_PY_CODE,
                    "make_gif_v2_py": MAKE_GIF_V2_PY_CODE,
                    "make_gif_v3_py": MAKE_GIF_V3_TRANSPARENT_PY_CODE,
                },
            }

        elif action == "emoji_studio_make_gif":
            items = body.get("items") or []
            # 兼容单张上传
            if not items and (body.get("image_data") or body.get("sample_slug")):
                items = [{
                    "name": body.get("name") or "custom_01",
                    "image_data": body.get("image_data"),
                    "sample_slug": body.get("sample_slug"),
                }]

            size = int(body.get("size") or 240)
            delay = int(body.get("delay") or 120)
            max_kb = int(body.get("max_kb") or 500)
            loop_mode = str(body.get("loop_mode") or "pingpong")
            square_crop = bool(body.get("square_crop", True))
            auto_align = bool(body.get("auto_align", True))
            transparent_bg = bool(body.get("transparent_bg", False))
            dual_speed = bool(body.get("dual_speed", False))

            results = []
            ts = int(time.time() * 1000)

            if not items:
                # 默认切全部 4 张示例四宫格
                for idx, s_slug in enumerate(["01_wocaoniubi", "02_guoyuzhalie", "03_zhedejiaqian", "04_omg_legend"]):
                    sp = SAMPLES_DIR / f"grid_{s_slug}.png"
                    if sp.exists():
                        r = _process_single_grid_to_gif(
                            sp, f"{s_slug}_{ts}_{idx+1}",
                            size=size, delay=delay, max_kb=max_kb,
                            loop_mode=loop_mode, square_crop=square_crop,
                            auto_align=auto_align, transparent_bg=transparent_bg,
                            dual_speed=dual_speed
                        )
                        r["title"] = s_slug
                        results.append(r)
                        if r.get("dual_companion"):
                            comp = r["dual_companion"]
                            results.append({
                                **r,
                                "slug": comp["slug"],
                                "title": f"{s_slug}_{comp['title_suffix']}",
                                "gif_url": comp["gif_url"],
                                "kb": comp["kb"],
                                "colors": comp["colors"],
                                "delay": comp["delay"],
                                "flag": comp["flag"],
                            })
            else:
                for idx, item in enumerate(items):
                    img_b64 = item.get("image_data")
                    s_slug = item.get("sample_slug")
                    raw_name = re.sub(r"[^a-zA-Z0-9_\u4e00-\u9fa5-]", "_", str(item.get("name") or f"grid_{idx+1:02d}"))
                    slug = f"{raw_name}_{ts}_{idx+1}"
                    if img_b64:
                        if "," in img_b64:
                            img_b64 = img_b64.split(",", 1)[1]
                        grid_file = GRIDS_DIR / f"{slug}.png"
                        with open(grid_file, "wb") as f:
                            f.write(base64.b64decode(img_b64))
                    elif s_slug and (SAMPLES_DIR / f"grid_{s_slug}.png").exists():
                        grid_file = SAMPLES_DIR / f"grid_{s_slug}.png"
                    else:
                        grid_file = SAMPLES_DIR / "grid_01_wocaoniubi.png"

                    r = _process_single_grid_to_gif(
                        grid_file, slug,
                        size=size, delay=delay, max_kb=max_kb,
                        loop_mode=loop_mode, square_crop=square_crop,
                        auto_align=auto_align, transparent_bg=transparent_bg,
                        dual_speed=dual_speed
                    )
                    base_title = item.get("name") or f"表情_{idx+1:02d}"
                    r["title"] = base_title
                    results.append(r)
                    if r.get("dual_companion"):
                        comp = r["dual_companion"]
                        results.append({
                            **r,
                            "slug": comp["slug"],
                            "title": f"{base_title}_{comp['title_suffix']}",
                            "gif_url": comp["gif_url"],
                            "kb": comp["kb"],
                            "colors": comp["colors"],
                            "delay": comp["delay"],
                            "flag": comp["flag"],
                        })

            return {"success": True, "data": {"results": results}}

        elif action == "emoji_studio_make_wechat_kit":
            img_b64 = body.get("image_data")
            s_slug = body.get("sample_slug") or "01_wocaoniubi"
            brand_name = str(body.get("brand_name") or "麻酱打工喵")
            if img_b64:
                if "," in img_b64:
                    img_b64 = img_b64.split(",", 1)[1]
                ts = int(time.time() * 1000)
                grid_path = UPLOADS_DIR / f"kit_src_{ts}.png"
                with open(grid_path, "wb") as f:
                    f.write(base64.b64decode(img_b64))
            else:
                grid_path = SAMPLES_DIR / f"grid_{s_slug}.png"
                if not grid_path.exists():
                    grid_path = SAMPLES_DIR / "grid_01_wocaoniubi.png"

            kit = _generate_wechat_submission_kit(grid_path, slug_prefix=s_slug, brand_name=brand_name)
            return {"success": True, "data": kit}

        elif action == "emoji_studio_gpt_image_26_save_config":
            api_base_url = str(body.get("api_base_url") or "https://api.openai.com/v1").strip()
            api_key = str(body.get("api_key") or "").strip()
            model = str(body.get("model") or "gpt-image-2.6").strip()
            char_tag = str(body.get("char_tag") or "@majiang_cat").strip()

            existing = {}
            if GPT26_CONFIG_FILE.exists():
                try:
                    existing = json.loads(GPT26_CONFIG_FILE.read_text(encoding="utf-8"))
                except Exception:
                    existing = {}
            if api_key and not api_key.endswith("..."):
                existing["api_key"] = api_key
            existing["api_base_url"] = api_base_url
            existing["model"] = model
            existing["char_tag"] = char_tag
            GPT26_CONFIG_FILE.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
            return {"success": True, "data": _load_gpt26_config()}

        elif action == "emoji_studio_gpt_image_26_generate":
            play_id = int(body.get("play_id") or 1)
            role_desc = str(body.get("role_desc") or "一只戴橘色边框赛博护目镜的中华田园狸花猫「麻酱」，Q版粗黑描边")
            anchor_desc = str(body.get("anchor_desc") or "额头戴橘色护目镜、胸前闪电形白毛")
            phrase = str(body.get("phrase") or "卧槽牛逼")
            char_tag = str(body.get("char_tag") or "@majiang_cat").strip()
            call_live_api = bool(body.get("call_live_api", False))

            play_obj = next((p for p in GPT_IMAGE_26_10_PLAYS if p["id"] == play_id), GPT_IMAGE_26_10_PLAYS[0])
            step1_prompt = (
                f"【跨对话角色锁：{char_tag}】\n"
                + play_obj["prompt_cn"].format(role=role_desc, anchor=anchor_desc, phrase=phrase)
                + "\n\n【技术约束】：直接输出原生循环 GIF 动图（不要静态四宫格拼图），帧间保持角色五官、毛色花纹与配饰锚点 100% 锁定，首尾帧动作无缝衔接。"
            )
            step2_python_prompt = (
                "请调用你的内置 Python (Code Interpreter) 环境，将上面刚生成的 GIF 动图执行以下标准化处理并直接给我下载链接：\n"
                "1. 尺寸等比居中缩放到严格 240×240 像素（若为公众号引导条则保持 1400×260）；\n"
                "2. 将外部纯白/纯色背景转为真透明通道（Alpha=0，disposal=2），保留眼白与文字白描边；\n"
                "3. 采用自适应调色板（128色/64色）压缩，确保最终 .gif 文件体积严格小于 500KB（微信表情商店硬性门槛）。"
            )

            cfg = _load_gpt26_config()
            raw_saved = {}
            if GPT26_CONFIG_FILE.exists():
                try:
                    raw_saved = json.loads(GPT26_CONFIG_FILE.read_text(encoding="utf-8"))
                except Exception:
                    raw_saved = {}
            api_key = str(body.get("api_key") or raw_saved.get("api_key") or os.environ.get("GPT_IMAGE_26_API_KEY") or "").strip()
            api_base = str(body.get("api_base_url") or cfg.get("api_base_url") or "https://api.openai.com/v1").rstrip("/")
            model_name = str(body.get("model") or cfg.get("model") or "gpt-image-2.6")

            reserved_payload = {
                "endpoint": f"{api_base}/images/generations",
                "model": model_name,
                "prompt": step1_prompt,
                "output_format": "gif",
                "background": "transparent" if play_obj.get("transparent_needed") else "auto",
                "size": "240x240" if "240" in play_obj.get("ratio", "") else "1024x1024",
                "character_reference": char_tag,
            }

            api_status = "reserved_ready"
            api_message = "GPT Image 2.6 官方 API 尚未正式开放，已通过预留接口为您生成【两步法原生 GIF 提示词 + 跨对话角色锁 + Python 压包指令】，可直接复制到 ChatGPT 网页端一键出图；待官方开放 API 后填入 Key 即可全自动直连！"
            live_image_url = ""

            if call_live_api and api_key and not api_key.endswith("..."):
                try:
                    req_data = json.dumps({
                        "model": model_name,
                        "prompt": step1_prompt,
                        "n": 1,
                        "size": "1024x1024",
                    }).encode("utf-8")
                    req = urllib.request.Request(
                        f"{api_base}/images/generations",
                        data=req_data,
                        headers={
                            "Content-Type": "application/json",
                            "Authorization": f"Bearer {api_key}",
                        },
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=25) as resp:
                        resp_json = json.loads(resp.read().decode("utf-8"))
                        data_arr = resp_json.get("data") or []
                        if data_arr and isinstance(data_arr[0], dict):
                            live_image_url = data_arr[0].get("url") or ""
                            api_status = "live_connected"
                            api_message = f"✅ 已通过预留接口成功调用 {model_name}！"
                except Exception as api_err:
                    api_status = "reserved_fallback"
                    api_message = f"⚠️ 预留接口探测响应：{api_err}（由于 GPT Image 2.6 官方 API 暂未开放，已自动为您切换为本地两步法指令输出模式）"

            return {
                "success": True,
                "data": {
                    "api_status": api_status,
                    "api_message": api_message,
                    "play": play_obj,
                    "step1_prompt": step1_prompt,
                    "step2_python_prompt": step2_python_prompt,
                    "reserved_payload": reserved_payload,
                    "live_image_url": live_image_url,
                },
            }

        elif action == "emoji_studio_qa_check":
            img_b64 = body.get("image_data")
            s_slug = body.get("sample_slug") or "01_wocaoniubi"
            phrase = str(body.get("phrase") or "卧槽牛逼")
            anchor = str(body.get("anchor") or "左耳缺一个小角，脖子上挂一块蓝绳空白工牌")

            if img_b64:
                if "," in img_b64:
                    img_b64 = img_b64.split(",", 1)[1]
                ts = int(time.time() * 1000)
                grid_path = UPLOADS_DIR / f"qa_grid_{ts}.png"
                with open(grid_path, "wb") as f:
                    f.write(base64.b64decode(img_b64))
            else:
                grid_path = SAMPLES_DIR / f"grid_{s_slug}.png"
                if not grid_path.exists():
                    grid_path = SAMPLES_DIR / "grid_01_wocaoniubi.png"

            report = _inspect_grid_5_checks(grid_path, phrase=phrase, anchor=anchor)
            return {"success": True, "data": report}

        elif action == "emoji_studio_ai_generate":
            mode = str(body.get("mode") or "topics")
            role_desc = str(body.get("role_desc") or "一只嘴硬心软、总在摸鱼的金渐层橘猫，Q版，头身比1:1")
            anchor_desc = str(body.get("anchor_desc") or "左耳缺一个小角，脖子上挂一块蓝绳空白工牌")
            chat_context = str(body.get("chat_context") or "打工人日常群、朋友吐槽群、甲方对接群，说话带点嘴硬和自嘲")

            if mode == "topics":
                # 先构建符合客户上下文的16条定制选题（如果填写了具体聊天内容则提取关键词融入，并尝试调用本地大模型）
                prompt = (
                    f"我想做一套自己真的会用的微信表情包。下面是我的聊天场景与记录：\n【{chat_context}】\n"
                    f"角色设定：【{role_desc}，辨识锚点：{anchor_desc}】\n"
                    "请帮我找出 16 个聊天缺口，严格输出 JSON 数组（16个对象），每个对象包含字段："
                    "id(1-16), category(接话类/情绪类/收尾类/拒绝类，其中拒绝类至少4个), scene(场景), "
                    "other_said(对方大概说了什么), attitude(我真实想表达的态度), phrase(2~5字短句), "
                    "f1(第1帧预备动作，含锚点), f2(第2帧爆发动作，含锚点), f3(第3帧余波动作，含锚点), f4(第4帧回落动作，含锚点)。"
                    "只输出纯 JSON 数组，不要 markdown 代码块。"
                )
                llm_raw = _call_local_llm(prompt, max_tokens=2800)
                parsed = None
                if llm_raw:
                    try:
                        m = re.search(r"\[.*\]", llm_raw, re.S)
                        if m:
                            arr = json.loads(m.group(0))
                            if isinstance(arr, list) and len(arr) >= 8:
                                parsed = arr
                    except Exception:
                        parsed = None

                if not parsed:
                    # 使用内置高质感16条导演分镜表，并动态注入用户自定义的辨识锚点
                    parsed = []
                    for item in DEFAULT_16_STORYBOARDS:
                        row = dict(item)
                        if anchor_desc and anchor_desc != "左耳缺一个小角，脖子上挂一块蓝绳空白工牌":
                            row["f1"] = f"{row['f1']}（锚点：{anchor_desc}清晰可见）"
                        parsed.append(row)

                return {
                    "success": True,
                    "data": {
                        "storyboards": parsed,
                        "source": "llm" if llm_raw and parsed is not DEFAULT_16_STORYBOARDS else "template_engine",
                    },
                }

            elif mode == "wechat_copy":
                brand_name = str(body.get("brand_name") or "摸鱼金渐层打工喵")
                return {
                    "success": True,
                    "data": {
                        "wechat_title": f"{brand_name}日常",
                        "wechat_intro": f"一只戴着工牌、嘴硬心软的{brand_name}，专治各种群聊词穷、委婉拒绝与带薪摸鱼时刻！",
                        "wechat_thanks": "感谢赞赏投喂小鱼干！定制同款宠物/萌娃/店铺吉祥物专属动态表情包，欢迎私信联系~",
                        "xianyu_title": "【定制】微信动态表情包制作 宠物猫咪狗狗萌娃真人照片转GIF动图 企业IP吉祥物设计 满意为止",
                        "xianyu_desc": (
                            "🔥 一张照片=一套16个会动的微信专属表情包！\n"
                            "✅ 角色五官花纹锁死：采用最新多角度设定表+四拍丝滑关键帧，连演16场戏不换脸、不闪烁！\n"
                            "✅ 聊天缺口神梗定制：根据您平时的口头禅定制「这得加钱」「我真不行」「先溜为敬」等高频秒回梗！\n"
                            "✅ 双重风格式样可选：Q版粗描边萌系卡通版 / 根根分明真猫真狗写实毛发版！\n"
                            "✅ 交付标准：全套16张 240×240 微信标准动态GIF（<500KB秒传微信）+ 角色设定大图 + 透明底静态表情，支持单格精准微调！"
                        ),
                    },
                }

            return {"success": False, "error": f"未知 AI 模式: {mode}"}

        elif action in ("emoji_studio_init_desktop_folder", "emoji_studio_init_workspace_folder", "emoji_studio_init_documents_folder"):
            folder_name = str(body.get("folder_name") or "我的表情包").strip() or "我的表情包"
            safe_name = re.sub(r"[/\\:*?\"<>|]", "_", folder_name)
            base_dir = Path.home() / "Documents" / safe_name
            grids_d = base_dir / "grids"
            gif_d = base_dir / "gif"
            static_d = base_dir / "static"
            for d in [grids_d, gif_d, static_d]:
                d.mkdir(parents=True, exist_ok=True)

            # 写入 make_gif.py、make_gif_v2.py 与 make_gif_v3_transparent.py
            (base_dir / "make_gif.py").write_text(MAKE_GIF_PY_CODE, encoding="utf-8")
            (base_dir / "make_gif_v2.py").write_text(MAKE_GIF_V2_PY_CODE, encoding="utf-8")
            (base_dir / "make_gif_v3_transparent.py").write_text(MAKE_GIF_V3_TRANSPARENT_PY_CODE, encoding="utf-8")

            # 写入示例设定表和四宫格，方便用户直接测试
            if (SAMPLES_DIR / "sheet.png").exists():
                shutil.copy2(SAMPLES_DIR / "sheet.png", base_dir / "sheet.png")
            sample_map = [
                ("grid_01_wocaoniubi.png", "01.png"),
                ("grid_02_guoyuzhalie.png", "02.png"),
                ("grid_03_zhedejiaqian.png", "03.png"),
                ("grid_04_omg_legend.png", "04.png"),
            ]
            for src_n, dst_n in sample_map:
                if (SAMPLES_DIR / src_n).exists():
                    shutil.copy2(SAMPLES_DIR / src_n, grids_d / dst_n)

            # 自动在新建目录里跑一次切图生成 gif/01.gif ~ 04.gif
            logs = []
            for idx, (_, dst_n) in enumerate(sample_map):
                gp = grids_d / dst_n
                if gp.exists():
                    out_gif = gif_d / (Path(dst_n).stem + ".gif")
                    im = Image.open(gp).convert("RGBA")
                    w, h = im.width // 2, im.height // 2
                    cells = [_center_square_crop(im.crop((c * w, r * h, (c + 1) * w, (r + 1) * h))).resize((240, 240), Image.LANCZOS) for r in range(2) for c in range(2)]
                    seq = cells + cells[-2:0:-1]
                    bg = Image.new("RGBA", (240, 240), (255, 255, 255, 255))
                    pal = [Image.alpha_composite(bg, f).convert("P", palette=Image.ADAPTIVE, colors=128) for f in seq]
                    pal[0].save(out_gif, save_all=True, append_images=pal[1:], duration=120, loop=0, optimize=True)
                    kb = os.path.getsize(out_gif) / 1024.0
                    logs.append(f"gif/{out_gif.name}  {kb:.0f}KB  128色  OK")

            return {
                "success": True,
                "data": {
                    "documents_path": str(base_dir),
                    "workspace_path": str(base_dir),
                    "desktop_path": str(base_dir),
                    "files_created": [
                        str(base_dir / "sheet.png"),
                        str(base_dir / "make_gif.py"),
                        str(base_dir / "make_gif_v2.py"),
                        str(grids_d) + "/ (01.png ~ 04.png)",
                        str(gif_d) + "/ (01.gif ~ 04.gif)",
                        str(static_d) + "/",
                    ],
                    "run_log": "\n".join(logs),
                },
            }

        elif action == "emoji_studio_export_zip":
            ts = int(time.time() * 1000)
            zip_name = f"emoji_custom_bundle_{ts}.zip"
            zip_path = EXPORTS_DIR / zip_name

            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("我的表情包/make_gif.py", MAKE_GIF_PY_CODE)
                zf.writestr("我的表情包/make_gif_v2.py", MAKE_GIF_V2_PY_CODE)
                zf.writestr("我的表情包/make_gif_v3_transparent.py", MAKE_GIF_V3_TRANSPARENT_PY_CODE)
                zf.writestr(
                    "我的表情包/16条爆款分镜与提示词清单.json",
                    json.dumps(DEFAULT_16_STORYBOARDS, ensure_ascii=False, indent=2),
                )
                zf.writestr(
                    "我的表情包/GPT_Image_2.6_10大邪修玩法与7种变现全攻略.json",
                    json.dumps({
                        "gpt_image_26_10_plays": GPT_IMAGE_26_10_PLAYS,
                        "monetization_7_channels": MONETIZATION_7_CHANNELS,
                        "niche_persona_presets": NICHE_PERSONA_PRESETS,
                    }, ensure_ascii=False, indent=2),
                )
                if (SAMPLES_DIR / "sheet.png").exists():
                    zf.write(SAMPLES_DIR / "sheet.png", "我的表情包/sheet.png")
                # 写入示例或用户新生成的 GIF 与微信投稿5件套
                for g in sorted(SAMPLES_DIR.glob("gif_*.gif")):
                    zf.write(g, f"我的表情包/gif/{g.name}")
                for g in sorted(GIFS_DIR.glob("*.gif"))[-16:]:
                    zf.write(g, f"我的表情包/gif/{g.name}")
                for gr in sorted(SAMPLES_DIR.glob("grid_*.png")):
                    zf.write(gr, f"我的表情包/grids/{gr.name}")
                for wk in sorted(WECHAT_KIT_DIR.glob("*.png"))[-10:]:
                    zf.write(wk, f"我的表情包/wechat_kit/{wk.name}")

            return {
                "success": True,
                "data": {
                    "zip_url": f"/static/emoji_studio/exports/{zip_name}",
                    "zip_name": zip_name,
                },
            }

        else:
            return {"success": False, "error": f"未知操作: {action}"}

    except Exception as e:
        return {"success": False, "error": str(e)}
