#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
芋灵辉 · 真实农业资产朋友圈九宫格图文生成与刷新引擎 (Moments Grid Generator)
功能：
1. 依据真实资产档案生成标准 3x3 朋友圈九宫格高清视觉图片集 (1080x1080)
2. 生成符合微信私域/朋友圈真实人设的高转化配套文案 (支持16种视角切入)
3. 支持一键刷新/重新制作一套 (不同视觉重心、文案风格和印章切换)
4. 输出合成九宫格预览图 (3x3 Collage) 与打包 ZIP 下载
"""

import os
import sys
import re
import json
import time
import random
import zipfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter

try:
    import cv2
except ImportError:
    cv2 = None

import api_resource_management as arm
import moments_facts as mf

# 静态输出目录配置（若外置 SSD 未挂载导致软链失效，则自动降级到本地临时目录，不阻断 8899 启动）
STATIC_BASE_DIR = Path(__file__).resolve().parent / "web" / "static"
MOMENTS_OUT_DIR = STATIC_BASE_DIR / "moments_grids"
try:
    if MOMENTS_OUT_DIR.is_symlink() and not MOMENTS_OUT_DIR.exists():
        MOMENTS_OUT_DIR = STATIC_BASE_DIR / "moments_grids_local"
    MOMENTS_OUT_DIR.mkdir(parents=True, exist_ok=True)
    FRAME_CACHE_DIR = MOMENTS_OUT_DIR / ".frame_cache"
    FRAME_CACHE_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    MOMENTS_OUT_DIR = Path("/tmp/agri_studio_moments_grids")
    MOMENTS_OUT_DIR.mkdir(parents=True, exist_ok=True)
    FRAME_CACHE_DIR = MOMENTS_OUT_DIR / ".frame_cache"
    FRAME_CACHE_DIR.mkdir(parents=True, exist_ok=True)

# 字体加载
FONT_PATH_MEDIUM = "/System/Library/Fonts/STHeiti Medium.ttc"
FONT_PATH_LIGHT = "/System/Library/Fonts/STHeiti Light.ttc"
FONT_PATH_SONG = "/System/Library/Fonts/Supplemental/Songti.ttc"

def get_font(size=28, bold=False):
    """安全获取本地支持的中文字体"""
    fpath = FONT_PATH_MEDIUM if bold else FONT_PATH_LIGHT
    if not Path(fpath).exists():
        fpath = "/Library/Fonts/Arial Unicode.ttf"
    try:
        return ImageFont.truetype(fpath, size)
    except Exception:
        return ImageFont.load_default()

# 16 个差异化朋友圈切入视角。前 4 个键保持原顺序，刷新计数仍按这个列表轮换。
PERSPECTIVE_KEYS = [
    "practical_profit", "risk_warning", "field_inspection", "grand_vision",
    "price_anchor", "utility_ready", "access_first", "lease_clock",
    "fit_check", "decision_list", "pros_cons", "owner_voice",
    "ready_handover", "peer_lens", "dm_deepdive", "visit_invite",
]

def _pc(key, name, accent, bg, badge, title, subtitle, stamp, stamp_color):
    return {
        "key": key,
        "name": name,
        "accent_color": accent,
        "bg_gradient": bg,
        "card_badge": badge,
        "c_title": title,
        "c_subtitle": subtitle,
        "stamp_text": stamp,
        "stamp_color": stamp_color,
    }

PERSPECTIVE_CONFIGS = {
    "practical_profit": _pc(
        "practical_profit", "【捡漏算盘流】这笔账，摊开你自己算",
        (16, 185, 129), ((10, 30, 22), (4, 15, 10)),
        "细算账", "这笔账摊开\n你自己算值不值", "面积·租金·转让费·报价",
        "照档算账", (245, 158, 11)),
    "risk_warning": _pc(
        "risk_warning", "【避坑排雷流】看地前，这几条先问清",
        (245, 158, 11), ((35, 20, 10), (18, 10, 5)),
        "风险提示", "看地之前\n这几条先问清", "限制和优点照档案并列",
        "先问清楚", (239, 68, 68)),
    "field_inspection": _pc(
        "field_inspection", "【实拍说话流】不吹不黑，图就是现场",
        (14, 165, 233), ((12, 28, 45), (6, 14, 25)),
        "实拍素材", "图就是现场\n档案怎么写就怎么放", "配图均来自档案实拍素材",
        "实拍原图", (16, 185, 129)),
    "grand_vision": _pc(
        "grand_vision", "【产业对口流】这块地，到底适合干什么",
        (168, 85, 247), ((25, 15, 45), (12, 6, 25)),
        "产业方向", "适合干什么\n只按档案写明的", "适合产业·现有基础·期限",
        "对口产业", (217, 119, 6)),
    "price_anchor": _pc(
        "price_anchor", "【报价锚点流】价钱写在明处，自己比",
        (234, 179, 8), ((40, 32, 8), (18, 14, 4)),
        "报价锚点", "价钱写明处\n自己拿去比", "报价·租金·转让费·付款",
        "报价公开", (234, 179, 8)),
    "utility_ready": _pc(
        "utility_ready", "【水电路流】通不通，一条一条对",
        (6, 182, 212), ((8, 32, 40), (4, 16, 22)),
        "水电路", "水电路\n一条一条对", "水源·用电·现有配套",
        "水电对完", (6, 182, 212)),
    "access_first": _pc(
        "access_first", "【进场优先流】车进不去，后面都白谈",
        (249, 115, 22), ((42, 20, 8), (20, 10, 4)),
        "先进场", "先进得去\n再谈后面的事", "通行·道路·车辆能否到达",
        "先看进场", (249, 115, 22)),
    "lease_clock": _pc(
        "lease_clock", "【租期流】还剩几年，先把期限看完",
        (244, 63, 94), ((40, 12, 18), (18, 6, 10)),
        "看租期", "还剩几年\n期限先看完", "租期·合同期限·权证",
        "期限看清", (244, 63, 94)),
    "fit_check": _pc(
        "fit_check", "【对号入座流】不是谁都合适",
        (132, 204, 22), ((22, 36, 8), (10, 18, 4)),
        "对不对口", "不是谁都合适\n先看对不对口", "适合产业·用途·限制",
        "对号入座", (132, 204, 22)),
    "decision_list": _pc(
        "decision_list", "【决策清单流】看地带上这张清单",
        (99, 102, 241), ((18, 18, 42), (8, 8, 22)),
        "决策清单", "看地带上\n这张清单", "面积报价·配套·期限·限制",
        "决策清单", (99, 102, 241)),
    "pros_cons": _pc(
        "pros_cons", "【优缺并陈流】好处和限制，一次说完",
        (56, 189, 248), ((8, 28, 42), (4, 14, 24)),
        "优缺并陈", "好处和限制\n一次说完", "优点与短板同一条说清",
        "优缺并陈", (56, 189, 248)),
    "owner_voice": _pc(
        "owner_voice", "【业主原话流】业主怎么说，原文给你",
        (236, 72, 153), ((40, 12, 28), (18, 6, 14)),
        "业主原话", "业主原话\n档案里怎么写", "业主说明原文摘录",
        "业主原话", (236, 72, 153)),
    "ready_handover": _pc(
        "ready_handover", "【现成接手流】配套在不在，少走弯路",
        (20, 184, 166), ((8, 36, 32), (4, 16, 16)),
        "现成接手", "配套在不在\n接手少走弯路", "现有设施·地面现状",
        "现成接手", (20, 184, 166)),
    "peer_lens": _pc(
        "peer_lens", "【同行走看流】进门先看路、水、电",
        (139, 92, 246), ((28, 16, 48), (12, 8, 24)),
        "同行视角", "进门先看\n路、水、电", "通行·水源·用电",
        "同行三看", (139, 92, 246)),
    "dm_deepdive": _pc(
        "dm_deepdive", "【私聊深挖流】公开到这份上，其余微信细聊",
        (34, 197, 94), ((10, 36, 18), (4, 18, 10)),
        "私聊深挖", "公开到这儿\n其余微信细聊", "公开事实 · 细项私聊",
        "私聊深挖", (34, 197, 94)),
    "visit_invite": _pc(
        "visit_invite", "【约看地流】资料看完，约个时间到现场",
        (251, 113, 133), ((42, 16, 22), (20, 8, 12)),
        "约看地", "资料看完\n约个时间看地", "区位·面积·怎么对接",
        "约去看地", (251, 113, 133)),
}

def generalize_address_to_town(addr: str) -> str:
    """
    朋友圈对外脱敏：信息地址最多到镇/乡/街道，严禁泄露村、组、门牌号、路名、桥等微观坐标（防跳单及隐私合规）
    例如：
    - 成都市青白江区城厢镇双石桥 -> 成都市青白江区城厢镇
    - 四川省成都市新津区永商镇九莲村（4A级梨花溪文化旅游区核心区） -> 四川省成都市新津区永商镇
    - 四川省成都市崇州市道明镇天民村九组天民村九组 -> 四川省成都市崇州市道明镇
    - 四川省成都市双流区彭镇岷江村6组 -> 四川省成都市双流区彭镇
    - 眉山市仁寿县富加乡金鹅村 -> 眉山市仁寿县富加乡
    - 成都市温江区万春镇红专村7组88号 -> 成都市温江区万春镇
    """
    if not addr:
        return "四川省优质农业示范区"
    s = str(addr).strip()
    if s.lower() in ["none", "null", "undefined", "详询", "面议", ""]:
        return "四川省优质农业示范区"

    # 1. 去除括号说明与备注 (如 4A景区、组别备注等)
    s = re.sub(r"[\(（\[【].*?[\)）\]】]", "", s).strip()

    # 2. 优先匹配到 镇 / 街道 / 乡 (且不能是 景德镇市、镇江市、乡城县 等特殊地名)
    town_matches = list(re.finditer(r"(.+?(?:(?<!景德)镇|街道|(?<!乡)乡))(?!市|县|区|州|盟|城|江)", s))
    if town_matches:
        town_str = town_matches[0].group(1).strip()
        if len(town_str) >= 3:
            return town_str

    # 3. 若无镇/乡/街道，匹配到最底层的 区 / 县 / 旗
    district_matches = list(re.finditer(r"(.+?(?:区|县|旗))(?!市|州|盟)", s))
    if district_matches:
        dist_str = district_matches[0].group(1).strip()
        if len(dist_str) >= 3:
            return dist_str

    # 4. 若无区/县，匹配到 市 / 州 / 盟
    city_matches = list(re.finditer(r"(.+?(?:市|州|盟))", s))
    if city_matches:
        city_str = city_matches[0].group(1).strip()
        rem = s[len(city_str):].strip()
        if rem and not any(k in rem for k in ["村", "组", "队", "号", "路", "桥", "弄", "社", "湾", "坝", "沟"]):
            return s
        return city_str

    # 5. 兜底通用过滤：截断 村、组、队、号、路、桥、社、湾、坝、沟 等微观地名
    for delimiter in ["村", "组", "队", "号", "路", "桥", "弄", "社", "湾", "坝", "沟", "院"]:
        if delimiter in s:
            s = s.split(delimiter)[0].strip()

    return s if s else "四川省优质农业示范区"

PERSPECTIVE_BRIEFS = {
    "practical_profit": "捡漏算盘：第一句用档案里的面积和报价做成“这笔账你自己算”的钩子。正文只摊租金、转让费、报价、付款，不估算能省多少、收益或回本。",
    "risk_warning": "避坑排雷：第一句用档案里写明的一条限制当钩子，问读者看地前问过没有。优点和限制放在相邻两段，档案没写的风险不要编。",
    "field_inspection": "实拍说话：第一句点明配图就是这宗资源的实拍。按图里能对上的地块、路、水和电来写。不要声称本人去过、踩过泥、测过什么，不写现场经历和人物。",
    "grand_vision": "产业对口：第一句直接问“你是想做档案里写的那类事吗”。只写档案点名的适合产业和用途，不新编业态、政策或补贴。",
    "price_anchor": "报价锚点：第一句把报价原样抛出来，让对方拿去和自己的预算比。只列报价、租金、转让费、付款方式，不说贵不贵、值不值的结论。",
    "utility_ready": "水电路：第一句问水、电、路通到什么程度。按档案逐条写水源、用电、配套，没写的那一项就说档案没记、私聊再对。",
    "access_first": "进场优先：第一句把档案里的通行条件当成进门第一问。只写道路和通行，不编距离、高速或车程。",
    "lease_clock": "租期：第一句用租期或合同期限做钩子，问还来不来得及做一季。只写档案里的期限，不推算还能赚几年。",
    "fit_check": "对号入座：第一句说“不是谁都合适”。用适合产业和限制帮读者自己对号，不劝所有人都来。",
    "decision_list": "决策清单：写成看地要核对的三四条，每条一个档案事实。像清单，不像广告。",
    "pros_cons": "优缺并陈：第一句承诺好处和限制一次说完。先一段优点，紧接一段限制，让人觉得信息摊开了才愿意私聊。",
    "owner_voice": "业主原话：第一句说下面是档案里的业主说明。尽量沿用业主描述的原句，不添油加醋，不替业主加承诺。",
    "ready_handover": "现成接手：第一句问现有配套能不能接着用。只写档案里的设施和现状，不说“拎包入住”或“马上能赚钱”。",
    "peer_lens": "同行走看：用内行进门先看的顺序写——路、水、电，再带一句适合做什么。语气像懂行的人提醒同行。",
    "dm_deepdive": "私聊深挖：先把最硬的三五个事实公开，第一句就说“公开到这份上”。结尾把没写进档案的细项收成微信私聊，不在正文里编。",
    "visit_invite": "约看地：第一句用区位和面积邀请对方来对现场。正文短，把看地要核对的两三条列出来，结尾只约时间，不催单。",
}

PERSPECTIVE_FOCUS = {
    "practical_profit": ["土地租金", "转让费", "租金", "付款方式", "报价"],
    "risk_warning": ["限制", "当前使用状态", "可改造性", "合同期限"],
    "field_inspection": ["通行", "道路", "水源", "电力", "配套"],
    "grand_vision": ["适合", "产业用途", "建议适种", "适种"],
    "price_anchor": ["土地租金", "转让费", "报价", "付款方式", "租金"],
    "utility_ready": ["水源", "电力", "配套", "设施", "排灌"],
    "access_first": ["通行", "道路", "交通"],
    "lease_clock": ["合同期限", "权证", "租期", "信息有效期"],
    "fit_check": ["适合", "产业用途", "限制"],
    "decision_list": ["土地租金", "通行", "水源", "电力", "适合", "限制"],
    "pros_cons": ["适合", "配套", "限制", "当前使用"],
    "owner_voice": ["业主", "说明"],
    "ready_handover": ["配套", "设施", "地面设施", "当前使用", "地上作物"],
    "peer_lens": ["通行", "水源", "电力", "土地租金", "适合"],
    "dm_deepdive": ["土地租金", "转让费", "限制", "适合", "配套"],
    "visit_invite": ["通行", "配套", "面积", "适合"],
}


def _copy_prompt(facts, perspective_key, problems=None):
    brief = PERSPECTIVE_BRIEFS.get(perspective_key, PERSPECTIVE_BRIEFS["practical_profit"])
    fix = ""
    if problems:
        fix = "\n上一稿有这些问题，必须改掉：\n- " + "\n- ".join(problems[:12]) + "\n"
    return f"""你在写一条让人滑到就停住、看完愿意私聊的微信朋友圈。下面是这宗资源的档案（唯一事实来源）：

{mf.facts_json(facts)}

写法：
1. {brief}
2. 第一句就是钩子，不超过 22 个字：用档案里真正有的一个事实（面积、报价、期限、配套或限制）做成口语问句或反差。这项档案里没有，就换下一项，不许编。
3. 正文正好 3 段，每段用一个表情开头，每段只讲一件事，段与段之间空一行。短句，像发给熟人，不要“综上所述”，不要公文腔。
4. 同一条里既写优点也写档案里的限制。敢把限制写出来，比全是好话更容易让人私聊。
5. 只能使用档案里写明的信息。没写的一律不写：不编数字、距离、产值、收益、补贴、政策、合规结论、手续、人物和经历。不许写“能省、回本、利润、稀缺、唯一、绝无、保底、马上能赚”。
6. 每个数字必须原样出自档案。不要用 1️⃣2️⃣ 这类数字表情。
7. 地点只写到“区位”字段这一级，不写村、组、路名、地标；不写任何人名、电话、微信号。
8. 全文 160~260 字。最后单独一行：想对一下适不适合你的项目，微信私聊我，发完整资料、约看地。
9. 只输出正文，不要标题，不要解释。
{fix}"""


def _hook_line(facts, perspective_key):
    """兜底文案的第一句：只用档案里有的字段，做成停下来的钩子。"""
    c = facts["core"]
    area, price, loc = c.get("面积"), c.get("报价"), c.get("区位")
    lease = c.get("租期至")
    lead = "，".join(x for x in (area, f"报价{price}" if price else "", loc) if x)
    hooks = {
        "practical_profit": f"这笔账摊开了，你自己算。{lead}" if lead else "这笔账摊开了，你自己算。",
        "risk_warning": "看地之前，先把限制问清楚。",
        "field_inspection": "配图就是这宗的实拍，不另编故事。",
        "grand_vision": "先问一句：档案里写的这些方向，是你要做的吗？",
        "price_anchor": f"报价写在这儿：{price}。你拿去比。" if price else "报价以档案为准，你拿去比。",
        "utility_ready": "水、电、路，通到哪一步，按档案一条条对。",
        "access_first": "先进不进得去，再谈后面的事。",
        "lease_clock": f"期限先看：{lease}。" if lease else "期限先看完，再决定要不要跑一趟。",
        "fit_check": "不是谁都合适。先对对你要做的事。",
        "decision_list": "看地就带这几条，对得上再约。",
        "pros_cons": "好处和限制，这一次说完。",
        "owner_voice": "下面是档案里的业主说明，原文摘给你。",
        "ready_handover": "现有配套在不在，决定你要不要另起炉灶。",
        "peer_lens": "内行进门，先看路、水、电。",
        "dm_deepdive": "能公开的先放这儿，细项微信里对。",
        "visit_invite": f"{loc}这一宗，资料看完可以约时间到现场。" if loc else "资料看完，约个时间到现场对。",
    }
    return hooks.get(perspective_key, f"这宗先看事实。{lead}".strip())


def _fallback_copy(facts, perspective_key):
    """模型不可用或核对没过时的兜底：钩子 + 档案事实，不编数字。"""
    c = facts["core"]
    lines = [_hook_line(facts, perspective_key), ""]
    head = []
    for label, key in (("📍", "区位"), ("📐", "面积"), ("💰", "报价"), ("🤝", "交易方式"), ("⏱️ 租至", "租期至")):
        if c.get(key):
            head.append(f"{label}{c[key]}")
    if head:
        lines.append(" ".join(head))
        lines.append("")
    focus = PERSPECTIVE_FOCUS.get(perspective_key) or ["土地租金", "转让费", "通行", "水源", "电力", "配套", "适合", "限制"]
    extra = mf.pick(facts, focus, limit=4)
    if not extra:
        extra = mf.pick(facts, ["土地租金", "转让费", "通行", "道路", "水源", "电力", "配套", "适合", "产业用途", "限制"], limit=4)
    icons = ("①", "②", "③", "④")
    for i, (k, v) in enumerate(extra):
        lines.append(f"{icons[i]} {k}：{mf.clip(v, 48)}")
    if perspective_key == "owner_voice" and c.get("业主描述"):
        lines.append(f"业主说明：{mf.clip(c['业主描述'], 90)}")
    elif c.get("业主描述") and perspective_key in ("pros_cons", "grand_vision", "fit_check"):
        lines.append(f"业主说明：{mf.clip(c['业主描述'], 70)}")
    lines += ["", "想对一下适不适合你的项目，微信私聊我，发完整资料、约看地。"]
    return "\n".join(lines)


def generate_moments_copywriting(profile, perspective_key, return_meta=False):
    """生成朋友圈配套文案：只用档案事实，写完逐条核对，核对不过就用事实清单兜底。"""
    facts = mf.build_facts(profile, generalize_address_to_town(profile.get("address")))
    text, source, problems = "", "fallback", []
    try:
        import llm_router
        for _ in range(2):
            res = llm_router.complete_writing(_copy_prompt(facts, perspective_key, problems),
                                              max_tokens=1500, thinking_level="low", timeout=90)
            cand = (res or {}).get("text", "").strip() if (res or {}).get("success") else ""
            if not cand:
                problems = problems or ["模型没有返回内容"]
                break
            problems = mf.check_copy(cand, facts)
            if not problems:
                text, source = cand, "ai"
                break
    except Exception as exc:  # 模型故障不影响出图
        problems = [f"模型调用失败：{exc}"]
    if not text:
        text = _fallback_copy(facts, perspective_key)
    if return_meta:
        return text, {"copy_source": source, "copy_check_problems": problems if source != "ai" else []}
    return text

def _draw_rounded_rect(draw, bbox, radius, fill, outline=None, width=1):
    """绘制圆角矩形"""
    draw.rounded_rectangle(bbox, radius=int(radius), fill=fill, outline=outline, width=int(width))

def _draw_glass_box(base_rgba, bbox, radius=14, fill=(10, 16, 28, 140), outline=(255, 255, 255, 45), width=1):
    """
    通过 RGBA 通道混合绘制通透磨砂玻璃容器，既保证底层真实照片/视频帧清晰可见，又提供清晰文字衬底
    """
    overlay = Image.new("RGBA", base_rgba.size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    odraw.rounded_rectangle(bbox, radius=int(radius), fill=fill, outline=outline, width=int(width))
    return Image.alpha_composite(base_rgba, overlay)

def _draw_text_shadow(draw, pos, text, font, fill=(255, 255, 255), shadow_fill=(0, 0, 0, 160)):
    """绘制带柔和微阴影的高清晰文字，无惧复杂照片背景"""
    x, y = pos
    draw.text((x + 1, y + 1), text, font=font, fill=shadow_fill)
    draw.text((x, y), text, font=font, fill=fill)

def _draw_stamp(canvas_rgba, text="实勘验真", position=(820, 820), size=180, color=(239, 68, 68)):
    """在 RGBA 图片上加盖防伪与验真专属印章"""
    overlay = Image.new("RGBA", canvas_rgba.size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    x, y = position
    r = size // 2

    # 画双层圆圈
    odraw.ellipse([x - r, y - r, x + r, y + r], outline=(*color, 230), width=5)
    odraw.ellipse([x - r + 8, y - r + 8, x + r - 8, y + r - 8], outline=(*color, 180), width=2)

    # 中间五角星
    star_font = get_font(26, bold=True)
    odraw.text((x - 13, y - 55), "★", font=star_font, fill=(*color, 220))

    # 印章文字
    font = get_font(28, bold=True)
    chars = list(text)
    if len(chars) == 4:
        odraw.text((x - 30, y - 20), chars[0] + " " + chars[1], font=font, fill=(*color, 240))
        odraw.text((x - 30, y + 16), chars[2] + " " + chars[3], font=font, fill=(*color, 240))
    else:
        odraw.text((x - 40, y - 10), text, font=font, fill=(*color, 240))

    # 印章边缘微小杂点营造复古真实感
    for _ in range(30):
        rx = x + random.randint(-r + 10, r - 10)
        ry = y + random.randint(-r + 10, r - 10)
        odraw.point((rx, ry), fill=(*color, random.randint(100, 200)))

    return Image.alpha_composite(canvas_rgba, overlay)

def extract_video_frame(video_path: str, ratio: float = 0.35) -> str:
    """从视频中在指定进度(0.0~1.0)提取高质量清晰一帧并缓存，返回本地图片路径"""
    vp = Path(video_path)
    if not vp.exists():
        return None
    stem = vp.stem
    ratio_tag = int(round(ratio * 100))
    cache_file = FRAME_CACHE_DIR / f"{stem}_r{ratio_tag:02d}.jpg"
    if cache_file.exists() and cache_file.stat().st_size > 1000:
        return str(cache_file)
    
    if cv2 is None:
        return None

    cap = cv2.VideoCapture(str(vp))
    if not cap.isOpened():
        return None
    try:
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total_frames <= 0:
            return None
        target_frame = min(total_frames - 1, max(0, int(total_frames * ratio)))
        cap.set(cv2.CAP_PROP_POS_FRAMES, target_frame)
        ret, frame = cap.read()
        if ret and frame is not None:
            cv2.imwrite(str(cache_file), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
            return str(cache_file)
    except Exception as e:
        print(f"Error extracting frame from {video_path}: {e}")
    finally:
        cap.release()
    return None

def find_asset_folder(ylh_id: str):
    """查找资产在本地硬盘中的专属存放目录"""
    if not ylh_id:
        return None
    root = getattr(arm, "AGRI_ASSET_ROOT", None)
    if not root or not root.is_dir():
        return None
    matches = [p for p in root.rglob(f"{ylh_id}*") if p.is_dir() and p.name.startswith(f"{ylh_id}_")]
    return matches[0] if matches else None

_PUBLIC_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".heic"}
_PUBLIC_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".flv", ".m4v", ".webm"}
# 只扫正本目录。分批制作库是硬链接副本，扫进去会把同一张图算很多遍。
_PUBLIC_SOURCE_DIRS = ("images", "videos", "02_高质精炼切片库")
_FRAME_RATIOS = (0.18, 0.36, 0.52, 0.70, 0.86)


def _inode_key(path: Path):
    try:
        st = path.stat()
    except OSError:
        return None
    if st.st_size < 4096:
        return None
    return (st.st_dev, st.st_ino)


def _is_public_media_record(media) -> bool:
    if not isinstance(media, dict):
        return False
    if media.get("is_sensitive"):
        return False
    if media.get("public_visible") is False:
        return False
    if media.get("sync_to_public_bitable") is False:
        return False
    if str(media.get("classification") or "").startswith("sensitive"):
        return False
    return True


def _visual_kind(path: Path) -> str:
    if "02_高质精炼切片库" in path.parts or "切片" in path.name:
        return "slice"
    ext = path.suffix.lower()
    if ext in _PUBLIC_IMAGE_EXTS:
        return "image"
    if ext in _PUBLIC_VIDEO_EXTS:
        return "video"
    return ""


def _append_visual(buckets, path, seen_inodes, seen_paths):
    p = Path(path)
    if not p.is_file() or p.name.startswith(".") or ".frames" in p.parts:
        return
    kind = _visual_kind(p)
    if not kind:
        return
    key = _inode_key(p)
    if key is None:
        return
    try:
        resolved = str(p.resolve())
    except OSError:
        resolved = str(p)
    if resolved in seen_paths or key in seen_inodes:
        return
    seen_paths.add(resolved)
    seen_inodes.add(key)
    buckets[kind].append({"path": str(p), "name": p.name, "kind": kind})


def _spread_indices(n, count, start):
    """在整段素材上隔段取样，避免总是取文件夹最前面的几张。"""
    if n <= 0 or count <= 0:
        return []
    count = min(count, n)
    step = max(1, n // count)
    picked = []
    used = set()
    cursor = int(start or 0) % n
    for _ in range(n):
        if cursor not in used:
            used.add(cursor)
            picked.append(cursor)
            if len(picked) >= count:
                return picked
        cursor = (cursor + step) % n
    for offset in range(n):
        idx = (int(start or 0) + offset) % n
        if idx not in used:
            used.add(idx)
            picked.append(idx)
            if len(picked) >= count:
                break
    return picked


def _slot_plan(n_img, n_vid, n_slice, total=9):
    """一套九张里，图、原片截图、切片截图都要出现；缺哪一类就把名额让出来。"""
    caps = {"image": n_img, "video": n_vid, "slice": n_slice}
    if n_img and n_vid and n_slice:
        plan = {"image": 5, "video": 2, "slice": 2}
    elif n_img and n_vid:
        plan = {"image": 5, "video": 4, "slice": 0}
    elif n_img and n_slice:
        plan = {"image": 5, "video": 0, "slice": 4}
    elif n_vid and n_slice:
        plan = {"image": 0, "video": 5, "slice": 4}
    elif n_img:
        plan = {"image": total, "video": 0, "slice": 0}
    elif n_vid:
        plan = {"image": 0, "video": total, "slice": 0}
    elif n_slice:
        plan = {"image": 0, "video": 0, "slice": total}
    else:
        plan = {"image": 0, "video": 0, "slice": 0}
    for key in plan:
        plan[key] = min(plan[key], caps[key])
    while sum(plan.values()) < total:
        progressed = False
        for key in ("image", "video", "slice"):
            if plan[key] < caps[key]:
                plan[key] += 1
                progressed = True
                if sum(plan.values()) >= total:
                    break
        if not progressed:
            break
    return plan


def _materialize_visual(item, ordinal, seed):
    kind = item["kind"]
    if kind == "image":
        return {
            "path": item["path"],
            "name": item["name"],
            "type": "image",
            "matched_source": f"实拍图片 · {item['name']}",
        }
    ratio = _FRAME_RATIOS[(int(seed or 0) + ordinal) % len(_FRAME_RATIOS)]
    frame = extract_video_frame(item["path"], ratio=ratio)
    if not frame:
        return None
    tag = "视频切片截图" if kind == "slice" else "实拍视频截图"
    return {
        "path": frame,
        "name": item["name"],
        "type": "video_frame",
        "matched_source": f"🎥 {tag} · {item['name']} ({int(ratio * 100)}%处)",
    }


def collect_profile_visual_pool(profile, refresh_counter=0, perspective=None):
    """
    从档案可公开的全部图片、原片和精炼切片里抽 9 张，供九宫格使用。
    敏感证件和内部对话不进入。分批目录里的硬链接不重复计数。
    刷新或更换视角时，取样起点在全库上往后挪，不会永远停在项目图集的前几张。
    返回 (本套 9 张, 全库数量统计)。
    """
    buckets = {"image": [], "video": [], "slice": []}
    seen_inodes = set()
    seen_paths = set()

    for it in arm._profile_media_items(profile, public_only=True):
        if not _is_public_media_record(it):
            continue
        _append_visual(buckets, it.get("path") or "", seen_inodes, seen_paths)

    asset_dir = find_asset_folder(profile.get("ylh_id", ""))
    pub_dir = asset_dir / "01_公开多媒体素材" if asset_dir else None
    if pub_dir and pub_dir.is_dir():
        for sub in _PUBLIC_SOURCE_DIRS:
            folder = pub_dir / sub
            if not folder.is_dir():
                continue
            for f in sorted(folder.rglob("*")):
                _append_visual(buckets, f, seen_inodes, seen_paths)

    for key in buckets:
        buckets[key].sort(key=lambda item: item["name"])

    stats = {
        "images": len(buckets["image"]),
        "videos": len(buckets["video"]),
        "slices": len(buckets["slice"]),
    }
    seed = int(refresh_counter or 0)
    if perspective in PERSPECTIVE_KEYS:
        seed += PERSPECTIVE_KEYS.index(perspective)
    plan = _slot_plan(stats["images"], stats["videos"], stats["slices"])

    chosen = {key: [] for key in buckets}
    chosen_paths = set()
    for key, bucket in buckets.items():
        for idx in _spread_indices(len(bucket), plan[key], seed):
            item = bucket[idx]
            chosen[key].append(item)
            chosen_paths.add(item["path"])

    visual_pool = []
    cursors = {key: 0 for key in buckets}

    def take_chosen(preferred):
        order = [preferred] + [k for k in ("image", "video", "slice") if k != preferred]
        for key in order:
            while cursors[key] < len(chosen[key]):
                item = chosen[key][cursors[key]]
                cursors[key] += 1
                made = _materialize_visual(item, len(visual_pool), seed)
                if made:
                    return made
        return None

    def take_spare(preferred):
        order = [preferred] + [k for k in ("image", "video", "slice") if k != preferred]
        for key in order:
            for item in buckets[key]:
                if item["path"] in chosen_paths:
                    continue
                chosen_paths.add(item["path"])
                made = _materialize_visual(item, len(visual_pool), seed)
                if made:
                    return made
        return None

    turn = 0
    while len(visual_pool) < 9:
        preferred = ("image", "video", "slice")[turn % 3]
        made = take_chosen(preferred) or take_spare(preferred)
        if made is None:
            break
        visual_pool.append(made)
        turn += 1

    return visual_pool, stats

def _create_base_card(profile, photo_info, cfg, card_idx, total_cards=9):
    """
    为单张九宫格图片生成高清实景底图与通透轻量 Header/Footer。
    优化原则：
    1. 坚决取消整图暗化滤镜，保留 100% 自然纯净的实拍风景与作物色彩。
    2. 仅在画幅顶端 (0~120) 与底端 (960~1080) 渲染极微弱渐变光晕，确保文字可读性的同时将画面空间完全留给实拍素材。
    3. 状态栏与标签全部采用 RGBA 磨砂玻璃通透药丸设计。
    """
    W, H = 1080, 1080
    ylh_id = profile.get("ylh_id") or "YLHTD-PRO"
    accent = cfg["accent_color"]

    photo_path = None
    matched_source = ""
    if isinstance(photo_info, dict):
        photo_path = photo_info.get("path")
        matched_source = photo_info.get("matched_source") or photo_info.get("name") or ""
    elif isinstance(photo_info, (str, Path)):
        photo_path = str(photo_info)
        matched_source = Path(photo_path).name

    has_photo = False
    if photo_path and Path(photo_path).exists():
        try:
            with Image.open(photo_path) as p_img:
                p_img = p_img.convert("RGB")
                pw, ph = p_img.size
                min_side = min(pw, ph)
                left = (pw - min_side) // 2
                top = (ph - min_side) // 2
                cropped = p_img.crop((left, top, left + min_side, top + min_side))
                bg = cropped.resize((W, H), Image.Resampling.LANCZOS)

                # 仅保留顶部与底部微羽化阴影，中间核心视觉区零遮挡
                overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                odraw = ImageDraw.Draw(overlay)
                for y in range(120):
                    alpha = int(110 * (1.0 - y / 120.0))
                    odraw.line([(0, y), (W, y)], fill=(0, 0, 0, alpha))
                for y in range(H - 120, H):
                    alpha = int(130 * ((y - (H - 120)) / 120.0))
                    odraw.line([(0, y), (W, y)], fill=(0, 0, 0, alpha))

                canvas = Image.alpha_composite(bg.convert("RGBA"), overlay)
                has_photo = True
        except Exception:
            has_photo = False

    if not has_photo:
        c1, c2 = cfg["bg_gradient"]
        bg = Image.new("RGB", (W, H), c1)
        draw = ImageDraw.Draw(bg)
        for y in range(H):
            ratio = y / float(H)
            r = int(c1[0] * (1 - ratio) + c2[0] * ratio)
            g = int(c1[1] * (1 - ratio) + c2[1] * ratio)
            b = int(c1[2] * (1 - ratio) + c2[2] * ratio)
            draw.line([(0, y), (W, y)], fill=(r, g, b))
        for gx in range(0, W, 80):
            draw.line([(gx, 0), (gx, H)], fill=(255, 255, 255, 8), width=1)
        for gy in range(0, H, 80):
            draw.line([(0, gy), (W, gy)], fill=(255, 255, 255, 8), width=1)
        canvas = bg.convert("RGBA")

    # 1. 边缘极细科技边框 (RGBA 透明度叠加)
    canvas = _draw_glass_box(canvas, (30, 30, W - 30, H - 30), radius=22, fill=(0, 0, 0, 0), outline=(*accent, 120), width=2)

    # 2. 顶部 Header 状态栏药丸
    canvas = _draw_glass_box(canvas, (50, 48, 480, 94), radius=10, fill=(10, 16, 28, 140), outline=(*accent, 150), width=1)
    canvas = _draw_glass_box(canvas, (W - 290, 48, W - 50, 94), radius=10, fill=(*accent, 220), outline=None, width=0)

    # 3. 底部 Footer 状态栏药丸
    canvas = _draw_glass_box(canvas, (50, H - 90, W - 50, H - 46), radius=10, fill=(10, 16, 28, 140), outline=(255, 255, 255, 35), width=1)

    # 文字绘制
    draw = ImageDraw.Draw(canvas)
    _draw_text_shadow(draw, (68, 60), f"🌾 一户一档 | {ylh_id}", get_font(20, bold=True), fill=(241, 245, 249))
    _draw_text_shadow(draw, (W - 270, 60), f"图 {card_idx:02d}/09 · {cfg['card_badge']}", get_font(20, bold=True), fill=(255, 255, 255))

    _draw_text_shadow(draw, (70, H - 75), "🌾 芋灵辉三农产业中心 · 信息以档案为准", get_font(18), fill=(148, 163, 184))
    if has_photo:
        # 素材文件名常带村组、路名、地标，卡片上只标素材类型
        kind = photo_info.get("type") if isinstance(photo_info, dict) else "image"
        src_label = "🎥 实拍视频截帧" if kind == "video_frame" else "📷 实拍图片"
        _draw_text_shadow(draw, (520, H - 75), src_label, get_font(17), fill=(203, 213, 225))
    _draw_text_shadow(draw, (W - 220, H - 75), f"V2R-{ylh_id[:10]}", get_font(18, bold=True), fill=accent)

    return canvas

def _fit(draw, text, font, max_w=930):
    """单行放不下就截断加省略号。"""
    if draw.textlength(text, font=font) <= max_w:
        return text
    while text and draw.textlength(text + "…", font=font) > max_w:
        text = text[:-1]
    return text + "…"


def _joined(pairs, sep="；"):
    return sep.join(v for _, v in pairs)


def _detail_bits(facts, words, limit=2):
    """从档案说明里摘出含关键词的分句。"""
    bits = re.split(r"[；;。\n•，,]", facts.get("detail") or "")
    out = []
    for b in bits:
        b = re.sub(r"^.*?[：:]", "", b.strip())
        b = re.sub(r"^[一二三四五六七八九]是", "", b).strip(" ，,")
        if b and any(w in b for w in words) and b not in out:
            out.append(b)
            if len(out) >= limit:
                break
    return out


def _line(icon, label, pairs, missing="档案暂未记录，请私聊核实"):
    return f"{icon} {label}：{_joined(pairs) if pairs else missing}"


def _card_lines(facts, card_idx):
    """返回 (标题条文字, [底部4行])，全部取自档案。"""
    c = facts["core"]
    P = lambda keys, n=2: mf.pick(facts, keys, limit=n)  # noqa: E731
    title = c.get("标题", "农业资源")
    area, price = c.get("面积", "详询"), c.get("报价", "面议")

    if card_idx == 1:
        desc = c.get("业主描述") or (_detail_bits(facts, ["适合", "地块", "现有"], 1) or ["配图为档案实拍素材"])[0]
        return (f"01 | 实拍全貌 · {title}", [
            f"📍 区位：{c.get('区位', '详询')}",
            f"🏷️ {c.get('资源类别', '农业资源')}  |  📐 面积：{area}  |  💰 报价：{price}",
            f"🤝 交易方式：{c.get('交易方式', '详询')}" + (f"  |  ⏱️ 租期至：{c['租期至']}" if c.get("租期至") else ""),
            f"💬 {desc}",
        ])
    if card_idx == 2:
        rows = [f"🚚 {k}：{v}" for k, v in P(["通行条件", "道路情况", "交通路网", "主干道", "交通"], 3)]
        rows += [f"🛣️ {b}" for b in _detail_bits(facts, ["交通", "国道", "高速", "地铁", "通达", "货车"], 3 - len(rows))]
        env = P(["环境条件"], 1)
        if env and len(rows) < 3:
            rows.append(f"🌿 环境条件：{env[0][1]}")
        if not rows:
            rows = ["🚚 交通通行：档案暂未记录", "看地前请私聊核实具体路况和车辆能否到达"]
        return ("02 | 交通通行 · 照档案原文", rows[:3] + ["💡 以上为档案所载，路况以现场为准，欢迎预约看地"])
    if card_idx == 3:
        rows = [
            _line("💧", "水源", P(["水源保障", "排灌"], 2)),
            _line("⚡", "用电", P(["电力保障"], 1)),
            _line("🏗️", "配套", P(["配套设施", "基础设施", "地面设施", "设施类型"], 2)),
        ]
        extra = P(["设备清单", "温室/大棚配置", "管理设施"], 1)
        rows.append(f"🔧 {extra[0][0]}：{extra[0][1]}" if extra else "🔧 设施实际状况以现场查看为准")
        return ("03 | 水电配套 · 照档案原文", rows)
    if card_idx == 4:
        fee = P(["土地租金", "租金", "转让费"], 2)
        return ("04 | 核心信息 · 档案原文公开", [
            f"📊 面积：{area}  |  报价：{price}",
            f"🤝 方式：{c.get('交易方式', '详询')}  |  租期至：{c.get('租期至', '请私聊核实')}",
            _line("💰", "费用", fee, "以报价为准，细项请私聊"),
            f"📑 档案编号：{c.get('编号', '')} · 一户一档，信息以档案及合同原件为准",
        ])
    if card_idx == 6:
        return ("06 | 费用与限制 · 照档案列明", [
            _line("💰", "租金", P(["土地租金", "租金报价", "租金"], 1), price),
            _line("🧾", "转让/付款", P(["转让费", "付款方式"], 2), "档案暂未记录，请私聊核实"),
            _line("🏚️", "现状", P(["当前使用状态", "可改造性", "基础工程", "地上作物"], 2)),
            _line("⚠️", "限制", P(["限制"], 1), "档案未写明限制，签约前请自行核实"),
        ])
    if card_idx == 7:
        return ("07 | 适合产业 · 档案所载", [
            _line("🌱", "适合", P(["适合产业", "建议适种", "适合业态", "适种验证", "适合种植", "适合"], 2)),
            _line("🏷️", "用途", P(["产业用途"], 1)),
            f"💬 业主说明：{c['业主描述']}" if c.get("业主描述") else _line("📋", "现状", P(["地上作物", "既往种植", "当前使用"], 1)),
            "💡 经营收益与自身项目相关，档案不作测算承诺，请自行评估",
        ])
    if card_idx == 8:
        return ("08 | 权属与合同 · 档案所载", [
            _line("🏷️", "产业类型", P(["产业类型"], 1)),
            _line("📜", "期限", P(["合同期限", "权证终止", "信息有效期"], 1), c.get("租期至", "请私聊核实")),
            _line("🔎", "权属", P(["资产所有权", "合规备案", "签约合作主体", "流转主体", "转让标的"], 2)),
            "📄 合同与权属原件请私聊索取，签约前务必自行核验",
        ])
    # 9
    return ("09 | 看地对接 · 私聊索取完整资料", [
        f"📑 档案编号：{c.get('编号', '')}",
        "① 微信私聊索取完整档案  ② 查看更多实拍素材  ③ 预约看地",
        "📞 对接方式：微信私聊 芋灵辉三农产业中心",
        "🛡️ 所有信息以档案及合同原件为准，签约前请自行核实",
    ])


def _c_spot_checklist(facts):
    c = facts["core"]
    P = lambda keys, n=1: mf.pick(facts, keys, limit=n)  # noqa: E731
    items = [
        ("✓ 面积报价：", f"{c.get('面积', '详询')} · {c.get('报价', '面议')}"),
        ("✓ 现有配套：", _joined(P(["配套设施", "基础设施", "地面设施"])) or "请私聊核实"),
        ("✓ 期限合同：", _joined(P(["合同期限", "权证终止", "信息有效期"])) or c.get("租期至") or "请私聊核实"),
        ("✓ 适合产业：", _joined(P(["适合产业", "建议适种", "适合业态", "适合", "产业用途"])) or "请私聊核实"),
    ]
    return items


def render_grid_card(profile, photo_info, cfg, card_idx, facts=None):
    """绘制第 card_idx 张卡片（1~9）。所有文字取自档案，档案没有的写“请私聊核实”。"""
    W, H = 1080, 1080
    accent = cfg["accent_color"]
    if facts is None:
        facts = mf.build_facts(profile, generalize_address_to_town(profile.get("address")))

    canvas = _create_base_card(profile, photo_info, cfg, card_idx)

    if card_idx == 5:
        canvas = _draw_glass_box(canvas, (65, 120, W - 65, 965), radius=22, fill=(10, 16, 28, 140), outline=(*accent, 180), width=3)
        canvas = _draw_glass_box(canvas, (90, 145, 340, 195), radius=10, fill=accent, outline=None, width=0)
        canvas = _draw_glass_box(canvas, (90, 480, W - 90, 770), radius=16, fill=(5, 10, 20, 120), outline=(255, 255, 255, 40), width=1)
        canvas = _draw_glass_box(canvas, (110, 795, W - 110, 875), radius=16, fill=(*accent, 225), outline=(255, 255, 255, 80), width=1)
        draw = ImageDraw.Draw(canvas)
        _draw_text_shadow(draw, (112, 158), "★ 关键信息一览", get_font(24, bold=True), fill=(255, 255, 255))
        c_lines = cfg["c_title"].split("\n")
        _draw_text_shadow(draw, (95, 225), c_lines[0], get_font(52, bold=True), fill=(255, 255, 255))
        if len(c_lines) > 1:
            _draw_text_shadow(draw, (95, 305), c_lines[1], get_font(48, bold=True), fill=accent)
        _draw_text_shadow(draw, (95, 410), f"—— {cfg['c_subtitle']} ——", get_font(26, bold=True), fill=(251, 191, 36))
        f_head, f_desc = get_font(23, bold=True), get_font(22)
        for c_idx, (chk_head, chk_desc) in enumerate(_c_spot_checklist(facts)):
            cy = 510 + c_idx * 62
            _draw_text_shadow(draw, (115, cy), chk_head, f_head, fill=accent)
            _draw_text_shadow(draw, (295, cy), _fit(draw, chk_desc, f_desc, W - 120 - 295), f_desc, fill=(241, 245, 249))
        _draw_text_shadow(draw, (145, 822), "👉 信息以档案为准 · 微信私聊预约看地 👈", get_font(27, bold=True), fill=(255, 255, 255))
        canvas = _draw_stamp(canvas, text=cfg["stamp_text"], position=(W - 200, 715), size=175, color=cfg["stamp_color"])
        return canvas.convert("RGB")

    header, rows = _card_lines(facts, card_idx)
    canvas = _draw_glass_box(canvas, (50, 110, W - 50, 172), radius=12, fill=(10, 16, 28, 140), outline=(255, 255, 255, 45), width=1)
    canvas = _draw_glass_box(canvas, (50, 760, W - 50, 975), radius=18, fill=(10, 16, 28, 145), outline=(*accent, 140), width=2)
    draw = ImageDraw.Draw(canvas)
    f_head = get_font(25, bold=True)
    _draw_text_shadow(draw, (70, 126), _fit(draw, header, f_head, W - 140), f_head, fill=(255, 255, 255))
    styles = [
        (780, get_font(22, bold=True), (251, 191, 36)),
        (825, get_font(22), (226, 232, 240)),
        (870, get_font(21), (203, 213, 225)),
        (918, get_font(20, bold=True), accent),
    ]
    for (y, font, color), text in zip(styles, rows):
        _draw_text_shadow(draw, (75, y), _fit(draw, text, font), font, fill=color)
    if card_idx == 9:
        canvas = _draw_stamp(canvas, text="私聊对接", position=(W - 140, 865), size=160, color=(16, 185, 129))
    return canvas.convert("RGB")

def create_3x3_collage(card_images):
    """
    将 9 张 1080x1080 卡片拼合成一张 3x3 九宫格预览大图 (模拟微信朋友圈排版效果)
    尺寸：1160x1160，每格 360x360，留白 10px 间距，背景纯黑微透明
    """
    grid_size = 360
    gap = 10
    total_size = grid_size * 3 + gap * 4
    collage = Image.new("RGB", (total_size, total_size), (15, 23, 42))

    for idx, card in enumerate(card_images):
        row = idx // 3
        col = idx % 3
        x = gap + col * (grid_size + gap)
        y = gap + row * (grid_size + gap)
        thumb = card.resize((grid_size, grid_size), Image.Resampling.LANCZOS)
        collage.paste(thumb, (x, y))

    return collage

def generate_moments_grid_set(profile_id, perspective=None, refresh_counter=0):
    """
    主入口：一键生成指定真实资产的朋友圈九宫格图文全案
    - profile_id: 资产档案 ID
    - perspective: 16 个视角之一，见 PERSPECTIVE_KEYS；未指定时按 refresh_counter 轮换
    - refresh_counter: 刷新计数，用于切换视角
    """
    profile = arm.get_profile(profile_id, public=False)
    if not profile:
        # 尝试按 ylh_id 查找
        all_profiles = arm.list_profiles(public=False)
        profile = next((p for p in all_profiles if p.get("ylh_id") == profile_id or p.get("id") == profile_id), None)

    if not profile:
        return {"success": False, "error": f"未找到指定真实资产档案: {profile_id}"}

    ylh_id = profile.get("ylh_id") or "YLHTD-PRO"

    # 确定本次切入视角 (若未指定，按 refresh_counter 轮换)
    if not perspective or perspective not in PERSPECTIVE_CONFIGS:
        p_idx = int(refresh_counter or 0) % len(PERSPECTIVE_KEYS)
        perspective = PERSPECTIVE_KEYS[p_idx]

    cfg = PERSPECTIVE_CONFIGS[perspective]

    # 从公开素材库全量里抽 9 张（图片 + 视频截图），刷新时换一批
    visual_pool, pool_stats = collect_profile_visual_pool(
        profile, refresh_counter=refresh_counter, perspective=perspective
    )

    # 准备工作目录
    timestamp = int(time.time())
    job_id = f"{ylh_id}_{perspective}_{timestamp}"
    out_dir = MOMENTS_OUT_DIR / job_id
    out_dir.mkdir(parents=True, exist_ok=True)

    # 生成 9 张卡片
    card_images = []
    cards_meta = []
    card_titles = [
        "实拍全貌",
        "交通通行",
        "水电配套",
        "核心信息",
        "关键信息一览",
        "费用与限制",
        "适合产业",
        "权属与合同",
        "看地对接"
    ]

    facts = mf.build_facts(profile, generalize_address_to_town(profile.get("address")))
    copywriting, copy_meta = generate_moments_copywriting(profile, perspective, return_meta=True)

    for i in range(1, 10):
        photo_info = None
        if visual_pool:
            photo_info = visual_pool[i - 1] if i - 1 < len(visual_pool) else visual_pool[(i - 1) % len(visual_pool)]

        card_img = render_grid_card(profile, photo_info, cfg, i, facts=facts)
        card_images.append(card_img)

        # 保存单张高清大图 (1080x1080)
        card_file = f"card_{i}.jpg"
        card_path = out_dir / card_file
        card_img.save(str(card_path), quality=92)

        matched_source = photo_info.get("matched_source") if photo_info else "系统底图"
        source_type = photo_info.get("type") if photo_info else "gradient"
        source_file = photo_info.get("name") if photo_info else "系统合成"

        cards_meta.append({
            "index": i,
            "pos_label": f"图 {i} (九宫格第 {i} 位)",
            "title": card_titles[i - 1],
            "file_name": card_file,
            "image_url": f"/static/moments_grids/{job_id}/{card_file}",
            "local_path": str(card_path),
            "matched_source": matched_source,
            "source_type": source_type,
            "source_file": source_file,
            "is_c_spot": (i == 5),
            "badge": cfg["card_badge"],
            "stamp": cfg["stamp_text"] if i == 5 else ""
        })

    # 统计素材匹配情况
    img_count = sum(1 for c in cards_meta if c["source_type"] == "image")
    vid_count = sum(1 for c in cards_meta if c["source_type"] == "video_frame")
    if img_count + vid_count > 0:
        library = [f"{pool_stats['images']} 张图片"]
        if pool_stats["videos"]:
            library.append(f"{pool_stats['videos']} 条视频")
        if pool_stats["slices"]:
            library.append(f"{pool_stats['slices']} 段切片")
        matched_summary = (
            f"公开素材库共 {'、'.join(library)}，本套从全库抽取图片 {img_count} 张 + 视频截图 {vid_count} 张"
        )
    else:
        matched_summary = "档案暂无实拍图或视频，卡片使用纯色底图"

    # 生成 3x3 缩略拼图 (Collage)
    collage_img = create_3x3_collage(card_images)
    collage_file = "collage_3x3.jpg"
    collage_path = out_dir / collage_file
    collage_img.save(str(collage_path), quality=90)

    # 打包所有 9 张大图为 ZIP 供一键下载
    zip_file = f"{ylh_id}_朋友圈九宫格_{cfg['stamp_text']}.zip"
    zip_path = out_dir / zip_file
    with zipfile.ZipFile(str(zip_path), "w", zipfile.ZIP_DEFLATED) as zf:
        for cm in cards_meta:
            zf.write(cm["local_path"], arcname=f"{cm['index']:02d}_{cm['title']}.jpg")
        zf.write(str(collage_path), arcname="00_九宫格效果全览图.jpg")

        # 同时将配套朋友圈文案存入 txt 方便打包
        zf.writestr("朋友圈配套文案.txt", copywriting.encode("utf-8"))

    return {
        "success": True,
        "job_id": job_id,
        "profile_id": profile.get("id"),
        "ylh_id": ylh_id,
        "title": profile.get("title"),
        "area": profile.get("area"),
        "price": profile.get("price"),
        "address": generalize_address_to_town(profile.get("address")),
        "perspective": perspective,
        "perspective_name": cfg["name"],
        "stamp_text": cfg["stamp_text"],
        "copywriting": copywriting,
        "copy_source": copy_meta["copy_source"],
        "copy_check_problems": copy_meta["copy_check_problems"],
        "preview_collage_url": f"/static/moments_grids/{job_id}/{collage_file}",
        "download_zip_url": f"/static/moments_grids/{job_id}/{zip_file}",
        "cards": cards_meta,
        "matched_summary": matched_summary,
        "img_count": img_count,
        "vid_count": vid_count,
        "pool_images": pool_stats["images"],
        "pool_videos": pool_stats["videos"],
        "pool_slices": pool_stats["slices"],
        "available_perspectives": [
            {"key": k, "name": v["name"], "badge": v["card_badge"], "stamp": v["stamp_text"]}
            for k, v in PERSPECTIVE_CONFIGS.items()
        ]
    }

if __name__ == "__main__":
    # 独立测试生成
    print("Testing Moments Grid Generator...")
    all_p = arm.list_profiles()
    if all_p:
        sample_id = all_p[0].get("id")
        res = generate_moments_grid_set(sample_id, refresh_counter=0)
        print("Generated set:", res.get("success"), res.get("job_id"), res.get("perspective_name"))
        print("Copywriting preview:\n", res.get("copywriting")[:120])
