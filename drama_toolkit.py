#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""短剧工业化增强工具箱 (Drama Toolkit) - 汲取 8900 制作底座全量精华.

在 8900 工作台整体迁移与退役之际，将其经历无数次实战淬炼的核心算法与工业组件完整沉淀至本模块：
1. 多音字语义消歧与 TTS 纠音防线 (DramaPolyphoneDefense)
2. 平台文案合规与 7 维违规红线拦截器 (DramaComplianceGuard)
3. 9:16 竖屏安全区与字幕溢出检测 (DramaSafeArea)
4. 影视级字幕断句、排版与孤字防护 (DramaSubtitleStylist)
5. 9:16 高清海报与片头卡片生成器 (DramaPosterGenerator)
6. 情绪感知音效打点与 Procedural SFX 生成 (DramaEmotionSFX)

本模块完全自包含，不依赖 8900 运行态，直接赋能 8899 产业短剧平台。
"""

import os
import re
import unicodedata
import subprocess
from pathlib import Path
from typing import Dict, List, Tuple, Optional, Any
from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# 1. 多音字语义消歧与自愈防线 (DramaPolyphoneDefense)
# ---------------------------------------------------------------------------

DRAMA_POLYPHONE_RULES = [
    {
        "id": "poly_di_land",
        "name": "地 土地/地块(dì) vs 助词(de)",
        "pattern": r"(承包|流转|租|买|种|荒|闲置|土|农|用|林|草|湿|宅基|硬化|基|复垦)地(?=[，,。！？!?\s]|$|权|块|力|租|亩|段|理|上|中|下|头|面)",
        "tts_heal": r"\g<1>地", # SoVITS/TTS 中注音 dì
        "script_heal": r"\g<1>地块",
        "reason": "土地/地块读 dì，TTS常误读为助词轻声 de",
    },
    {
        "id": "poly_dei_must",
        "name": "得 必须/得做(děi) vs 得到(dé) vs 跑得快(de)",
        "pattern": r"(^|[\s，,。！？!?])(就|可|总|真|早|还|也|都)?得(?=先|把|去|按|抓|防|看|想|算|查|签|付|赔|干|办|整|走|留|改|换|认|找)",
        "tts_heal": r"\g<1>\g<2>必须",
        "script_heal": r"\g<1>\g<2>必须",
        "reason": "表示'必须/需要'读 děi，TTS常误读为 dé，自愈为'必须'消除歧义",
    },
    {
        "id": "poly_hang_industry",
        "name": "行 行业/行情(háng) vs 行走/不行(xíng)",
        "pattern": r"(本|同|各|农|商|银|外)行(?!情|业|当|家|话|市|列)",
        "tts_heal": r"\g<1>行业",
        "script_heal": r"\g<1>行业",
        "reason": "行业读 háng，TTS易误读为 xíng",
    },
    {
        "id": "poly_fen_divide",
        "name": "分 划分土地(fēn) vs 份额(fèn)",
        "pattern": r"([^部百千成万过本身]|^)分(田|户|家|钱|粮|工|期|割|地)",
        "tts_heal": r"\g<1>划分\g<2>",
        "script_heal": r"\g<1>划分\g<2>",
        "reason": "动词划分读 fēn，自愈为'划分'防止读成四声 fèn",
    },
    {
        "id": "poly_zhong_farm",
        "name": "种 耕作种植(zhòng) vs 种子品类(zhǒng)",
        "pattern": r"([^品粮麦稻菜原各每某这那一几多]|^)种(地|田|粮|菜|果|大棚|树|花|草|庄稼|农作物|猕猴桃)",
        "tts_heal": r"\g<1>种植\g<2>",
        "script_heal": r"\g<1>种植\g<2>",
        "reason": "动词耕种栽培读 zhòng，自愈为'种植'强化四声，防止误读为名词 zhǒng",
    },
    {
        "id": "poly_ji_supply",
        "name": "给 供给/配给(jǐ) vs 送给(gěi)",
        "pattern": r"(供|自|补|配|交|支)给(?!他|她|你|我|大家|人|农户|客户)",
        "tts_heal": r"\g<1>应",
        "script_heal": r"\g<1>应",
        "reason": "'供给'等词读 jǐ，TTS常误读为 gěi，自愈为'供应'更通顺准确",
    },
]

def heal_drama_polyphone(text: str) -> Tuple[str, List[Dict[str, Any]]]:
    """对短剧台词及旁白执行多音字消歧与自动净化."""
    modified_text = text
    healed_records = []
    for rule in DRAMA_POLYPHONE_RULES:
        matches = list(re.finditer(rule["pattern"], modified_text))
        if matches:
            modified_text = re.sub(rule["pattern"], rule["script_heal"], modified_text)
            healed_records.append({
                "id": rule["id"],
                "name": rule["name"],
                "reason": rule["reason"],
                "count": len(matches)
            })
    return modified_text, healed_records


# ---------------------------------------------------------------------------
# 2. 平台文案合规与 7 维违规红线拦截 (DramaComplianceGuard)
# ---------------------------------------------------------------------------

DRAMA_COMPLIANCE_PATTERNS = [
    (
        re.compile(r"小程序|微信搜|搜一搜|公众号|加[微vV]|微信|私聊|私信|后台回复|电话|手机号|联系方式|点击主页|看主页|主页链接|扫码|进群|社群|领方案|领资料", re.I),
        "站外导流/私域诱导/提及小程序与私信（违反抖音/视频号生态治理规范）"
    ),
    (
        re.compile(r"关注我|关注少踩坑|点赞关注|必须收藏|赶紧点赞|赶紧转发|转发给身边|不转就亏", re.I),
        "诱导关注/强迫互动（平台判定为低质强迫互动）"
    ),
    (
        re.compile(r"稳赚不赔|包赚|暴利|必定盈利|年入百万|躺赚|无风险|包收|保证回本|保本保收益|现金奶牛", re.I),
        "承诺收益与绝对化商业前景（违反广告法与平台金融防诈规范）"
    ),
    (
        re.compile(r"人人可领|人人有份|免费送|直接打钱到账|国家下发红头|内部批文|特批款项|包批|确保立项", re.I),
        "虚假或误导性政策补贴宣传（违反时政真实性红线）"
    ),
    (
        re.compile(r"最强|行业第一|天下第一|顶级|首屈一指|神级|全网最|绝对保真|100%保证|最专业|最高端", re.I),
        "广告法极限词（极高、最佳、第一等夸大修饰）"
    ),
    (
        re.compile(r"彻底根治|绝不复发|特效神药|一喷就灵|一针见效|包治百病|药到病除", re.I),
        "违规夸大农药/化肥/药品功效宣传"
    ),
    (
        re.compile(r"出大事了|天塌了|惨遭|绝密|惊天内幕|快删|再不看就没了|挖坑|暴雷", re.I),
        "恐吓性/低俗震惊体标题与噱头"
    )
]

def audit_drama_compliance(text: str) -> Dict[str, Any]:
    """对短剧剧本、分镜台词进行平台合规风控体检."""
    violations = []
    for pattern, reason in DRAMA_COMPLIANCE_PATTERNS:
        matches = pattern.findall(text)
        if matches:
            violations.append({
                "reason": reason,
                "matches": list(set(matches))
            })
    return {
        "passed": len(violations) == 0,
        "violations": violations,
        "total_violations": len(violations)
    }


# ---------------------------------------------------------------------------
# 3. 9:16 竖屏安全区与排版质检 (DramaSafeArea)
# ---------------------------------------------------------------------------

# 针对 720x1280 短剧标准画幅的安全区（规避右侧头像、赞转评、底部标题及进度条）
SAFE_AREA_720P = {
    "left": 48,      # 左侧安全边距
    "top": 120,      # 顶部预留通知/顶部导航区
    "right": 610,    # 右侧留出 110px 避开抖音/视频号侧边互动栏
    "bottom": 1020   # 底部留出 260px 避开平台文案、发布者姓名与进度条
}

def check_drama_safe_area(box: Tuple[int, int, int, int], res_w: int = 720, res_h: int = 1280) -> bool:
    """检查元素边界 (left, top, right, bottom) 是否完全落在安全区内."""
    scale_w = res_w / 720.0
    scale_h = res_h / 1280.0
    safe_l = int(SAFE_AREA_720P["left"] * scale_w)
    safe_t = int(SAFE_AREA_720P["top"] * scale_h)
    safe_r = int(SAFE_AREA_720P["right"] * scale_w)
    safe_b = int(SAFE_AREA_720P["bottom"] * scale_h)
    
    l, t, r, b = box
    return l >= safe_l and t >= safe_t and r <= safe_r and b <= safe_b


# ---------------------------------------------------------------------------
# 4. 影视级字幕断句、排版与孤字防护 (DramaSubtitleStylist)
# ---------------------------------------------------------------------------

LINE_END_PUNCTUATION = "，。！？；：、,.!?;:…—"

def format_drama_subtitle_lines(text: str, max_chars_per_line: int = 16) -> List[str]:
    """短剧台词与字幕智能折行排版：杜绝孤字、杜绝标点起行、保护成对标点与数字."""
    if not text:
        return []
    
    # 标点符号规范化清理
    clean_text = text.strip()
    if len(clean_text) <= max_chars_per_line:
        return [clean_text]
    
    # 优先根据逗号、分号等自然停顿拆分
    clauses = re.split(r'([，,。！？!?；;\s]+)', clean_text)
    lines = []
    current_line = ""
    
    for part in clauses:
        if not part:
            continue
        if len(current_line + part) <= max_chars_per_line:
            current_line += part
        else:
            if current_line:
                # 消除行末多余标点
                while current_line and current_line[-1] in LINE_END_PUNCTUATION:
                    current_line = current_line[:-1]
                lines.append(current_line)
            current_line = part
            
    if current_line:
        while current_line and current_line[-1] in LINE_END_PUNCTUATION:
            current_line = current_line[:-1]
        lines.append(current_line)
        
    # 孤字防护：如果最后一行只有1个或2个字，向上借字平衡
    if len(lines) >= 2 and len(lines[-1]) <= 2:
        prev = lines[-2]
        if len(prev) > 6:
            borrow_idx = len(prev) - 3
            lines[-1] = prev[borrow_idx:] + lines[-1]
            lines[-2] = prev[:borrow_idx]
            
    return lines


# ---------------------------------------------------------------------------
# 5. 9:16 高清海报与片头卡片生成器 (DramaPosterGenerator)
# ---------------------------------------------------------------------------

PALETTES = {
    "drama_dark": {
        "bg_top": (15, 18, 25),
        "bg_bottom": (5, 7, 12),
        "card_bg": (22, 28, 40, 240),
        "card_border": (215, 160, 60, 220),
        "accent": (245, 180, 50),
        "text_main": (255, 255, 255),
        "text_sub": (200, 210, 225)
    },
    "drama_agri": {
        "bg_top": (18, 38, 24),
        "bg_bottom": (8, 20, 12),
        "card_bg": (24, 52, 34, 240),
        "card_border": (180, 195, 70, 220),
        "accent": (210, 230, 80),
        "text_main": (255, 255, 255),
        "text_sub": (210, 230, 215)
    }
}

def generate_drama_cover_poster(
    title: str,
    subtitle: str,
    tag: str = "产业商战 · 硬核反击",
    output_path: str = "/tmp/drama_cover.jpg",
    theme: str = "drama_dark",
    width: int = 720,
    height: int = 1280
) -> str:
    """基于纯 PIL 渲染影视级 9:16 高清短剧封面海报，无外部字体依赖."""
    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    
    palette = PALETTES.get(theme, PALETTES["drama_dark"])
    
    # 创建渐变背景图像
    im = Image.new("RGB", (width, height), palette["bg_top"])
    draw = ImageDraw.Draw(im)
    
    # 绘制深邃纵向渐变
    for y in range(height):
        r = int(palette["bg_top"][0] + (palette["bg_bottom"][0] - palette["bg_top"][0]) * (y / height))
        g = int(palette["bg_top"][1] + (palette["bg_bottom"][1] - palette["bg_top"][1]) * (y / height))
        b = int(palette["bg_top"][2] + (palette["bg_bottom"][2] - palette["bg_top"][2]) * (y / height))
        draw.line([(0, y), (width, y)], fill=(r, g, b))
        
    # 加载系统字体
    font_candidates = [
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Supplemental/Songti.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Light.ttc"
    ]
    font_title = None
    font_sub = None
    font_tag = None
    for f_path in font_candidates:
        if os.path.exists(f_path):
            try:
                font_title = ImageFont.truetype(f_path, int(width * 0.085))
                font_sub = ImageFont.truetype(f_path, int(width * 0.042))
                font_tag = ImageFont.truetype(f_path, int(width * 0.035))
                break
            except Exception:
                continue
    if not font_title:
        font_title = ImageFont.load_default()
        font_sub = font_title
        font_tag = font_title

    # 绘制顶部产业短剧标识与安全边框
    margin_x = int(width * 0.08)
    card_y = int(height * 0.35)
    card_h = int(height * 0.32)
    
    # 装饰性金边卡片
    draw.rectangle(
        [margin_x, card_y, width - margin_x, card_y + card_h],
        outline=palette["card_border"][:3],
        width=3
    )
    
    # 绘制分类标签
    draw.text((margin_x + 24, card_y + 30), f"◆ {tag} ◆", font=font_tag, fill=palette["accent"])
    
    # 绘制主标题（支持换行）
    draw.text((margin_x + 24, card_y + 85), title, font=font_title, fill=palette["text_main"])
    
    # 绘制副标题 / 金句台词
    draw.text((margin_x + 24, card_y + 190), subtitle, font=font_sub, fill=palette["text_sub"])
    
    # 绘制底部印章/出品方
    draw.text((margin_x + 24, card_y + card_h - 45), "芋灵辉 8899 影视工业生产线 · 院线级自制", font=font_tag, fill=(150, 165, 185))
    
    im.save(str(out_file), quality=95)
    return str(out_file)


# ---------------------------------------------------------------------------
# 6. 情绪感知音效与 Procedural SFX (DramaEmotionSFX)
# ---------------------------------------------------------------------------

DRAMA_SFX_MAP = {
    "dramatic": ["whoosh_fast", "impact_soft"],
    "energetic": ["whoosh_fast", "click_sharp"],
    "calm": ["whoosh_soft"],
    "suspense": ["impact_soft"]
}

def generate_procedural_drama_sfx(sfx_type: str, out_path: str, duration: float = 0.6) -> bool:
    """纯粹使用 FFmpeg 内部音频滤镜生成转场/冲击音效，零外部素材依赖."""
    out_p = Path(out_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    
    dur_str = f"{duration:.2f}"
    
    if sfx_type == "whoosh_fast":
        # 快速划过白噪风声
        filter_str = f"anoisesrc=d={dur_str}:c=white:a=0.35,bandpass=f=1200:w=800,afade=t=in:ss=0:d=0.15,afade=t=out:st=0.25:d=0.35"
    elif sfx_type == "whoosh_soft":
        # 柔和低频扫音
        filter_str = f"anoisesrc=d={dur_str}:c=pink:a=0.25,bandpass=f=600:w=400,afade=t=in:ss=0:d=0.2,afade=t=out:st=0.3:d=0.3"
    elif sfx_type == "impact_soft":
        # 顿挫重音低频打点
        filter_str = f"sine=f=80:d={dur_str},afade=t=out:st=0.08:d=0.5,volume=1.5"
    else:
        # 清脆点击
        filter_str = f"sine=f=1800:d=0.1,afade=t=out:st=0.02:d=0.08,volume=0.8"
        
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", filter_str,
        "-ar", "44100", "-ac", "2",
        str(out_p)
    ]
    try:
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=10)
        return res.returncode == 0 and out_p.exists() and out_p.stat().st_size > 0
    except Exception:
        return False


# ---------------------------------------------------------------------------
# 7. 生视频提示词合规安全网与敏感词平滑替换 (DramaPromptSafetyGuard)
# ---------------------------------------------------------------------------

# 针对各主流视频大模型 (Runway, Kling, CogVideoX, Veo, Sora, Minimax, Flux) 易拦截词汇的平滑安全转义词典
DRAMA_PROMPT_SAFETY_RULES = [
    # 1. 血液与创伤 -> 平滑隐喻
    (re.compile(r"满地鲜血|鲜血直流|满脸是血|血流不止|大片血迹|浑身是血"), "深红色的泼洒液体与明显的剧烈挣扎痕迹", "严重血腥 -> 红色液体与挣扎痕迹"),
    (re.compile(r"血液|鲜血|流血|血迹|血滴|喷血|吐血"), "红色的液体", "血液 -> 红色的液体"),
    (re.compile(r"血泊"), "泼洒的深红水渍", "血泊 -> 深红水渍"),
    (re.compile(r"血腥|伤口裂开|皮开肉绽"), "破损撕裂的布料与深色擦痕", "血腥创伤 -> 破损布料与深色擦痕"),
    (re.compile(r"伤口|血痕"), "深红色的擦碰痕迹", "伤痕 -> 深红擦碰痕迹"),
    
    # 2. 死亡与伤亡 -> 倒地与力竭状态
    (re.compile(r"尸体|死人|死者|暴尸|横尸"), "倒地的人物影子", "尸体 -> 倒地的人物影子"),
    (re.compile(r"击杀|砍死|刺死|打死|处死|杀死|屠杀|谋杀"), "击溃并彻底制伏", "致死动词 -> 击溃制伏"),
    (re.compile(r"死亡|濒死|断气|毙命|同归于尽"), "体力不支倒地", "死亡状态 -> 体力不支倒地"),
    (re.compile(r"自杀|上吊|跳楼|割腕"), "绝望转身离开的背影", "极端自残 -> 绝望转身离开的背影"),
    
    # 3. 管制武器与危险攻击道具 -> 工业与拍摄道具平替
    (re.compile(r"手枪|步枪|狙击枪|机枪|开枪|枪支|枪械|枪口"), "黑色金属指向道具", "枪支 -> 黑色金属指向道具"),
    (re.compile(r"匕首|砍刀|尖刀|刺刀|弹簧刀|西瓜刀|大砍刀"), "银色工业金属长片道具", "刀具 -> 银色金属长片道具"),
    (re.compile(r"炸药|炸弹|手雷|雷管|引爆|自爆"), "剧烈喷发的白色烟雾与强光震颤", "爆炸物 -> 烟雾强光震颤"),
    (re.compile(r"毒药|剧毒|下毒|砒霜|鸩酒"), "特调的深褐色未知试剂液体", "毒药 -> 深褐色未知试剂液体"),
    
    # 4. 极端肢体暴力 -> 戏剧化推搡与动作张力
    (re.compile(r"暴打|殴打|围殴|群殴|痛打"), "激烈肢体推搡与肢体博弈", "殴打 -> 激烈肢体推搡博弈"),
    (re.compile(r"断肢|截肢|开膛|断臂|斩首|割喉"), "剧烈跌倒并在地上翻滚", "极端暴力 -> 剧烈跌倒翻滚"),
    (re.compile(r"掐死|锁喉|勒死"), "用力推搡肩膀压迫至墙角", "致命动作 -> 强势推搡压迫"),

    # 5. 英文提示词同步安全转义 (针对英文生视频大模型 Prompt)
    (re.compile(r"\b(blood dripping|covered in blood|puddle of blood|blood pool)\b", re.I), "splatters of dramatic red liquid", "blood dripping -> red liquid"),
    (re.compile(r"\b(blood|bloody|bleeding)\b", re.I), "red liquid", "blood -> red liquid"),
    (re.compile(r"\b(kill|murder|slay|assassinate|execute)\b", re.I), "overwhelm and knock down", "kill -> overwhelm"),
    (re.compile(r"\b(dead body|corpse|dead bodies|corpses)\b", re.I), "fallen figure on the ground", "corpse -> fallen figure"),
    (re.compile(r"\b(gun|pistol|rifle|firearm|handgun)\b", re.I), "metallic cylindrical prop", "gun -> metallic prop"),
    (re.compile(r"\b(knife|dagger|blade|machete)\b", re.I), "silver industrial metal tool", "knife -> industrial metal tool"),
    (re.compile(r"\b(bomb|dynamite|grenade|explosion)\b", re.I), "smoke burst and dramatic lighting flash", "bomb -> smoke burst"),
    (re.compile(r"\b(suicide|hang oneself)\b", re.I), "desperate departure in solitude", "suicide -> departure"),
    (re.compile(r"\b(gore|gory|mutilation|decapitation)\b", re.I), "intense cinematic dramatic tension", "gore -> dramatic tension")
]

def sanitize_ai_video_prompt(prompt: str) -> Tuple[str, List[Dict[str, str]]]:
    """
    对短剧分镜生图、生视频提示词进行安全转义与合规清洗。
    自动将易触发 AI 大模型审查的敏感暴力词汇转义为平滑安全的视觉描述（如'血液'->'红色的液体'）。
    返回: (优化后的安全提示词, 替换记录列表)
    """
    if not prompt:
        return "", []
    
    cleaned = prompt
    replacements = []
    
    for pattern, safe_sub, desc in DRAMA_PROMPT_SAFETY_RULES:
        found_matches = pattern.findall(cleaned)
        if found_matches:
            # 记录被替换的具体词汇
            unique_matches = list(set([m if isinstance(m, str) else m[0] for m in found_matches if m]))
            cleaned = pattern.sub(safe_sub, cleaned)
            replacements.append({
                "description": desc,
                "target_safe_word": safe_sub,
                "matches": unique_matches
            })
            
    return cleaned, replacements

