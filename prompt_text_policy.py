#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""视觉提示词的文字载体治理：禁可读内容，不禁真实载体。"""

from __future__ import annotations

import re


TEXT_CARRIER_POLICY = (
    "允许文字载体真实存在，合同、文件、证件、书本、清单、牌匾、公示栏、包装和屏幕可以真实出现，"
    "必须保留纸张行列、标题层级、印记、标签块或界面色块等自然排版纹理；"
    "禁止的是清晰可读的具体汉字、数字、标语、手机号和身份编号，使用远景、小比例、斜侧拍、"
    "局部遮挡、浅景深虚焦、运动模糊、反光或背向镜头使其不可辨识；"
    "背景中任何纸张、文件、证件、书本上的文字必须强虚焦到完全不可辨识，"
    "严禁出现英文、拉丁字母、外文单词或乱码字符块（AI 伪造文本痕迹）；"
    "不得生成空白白纸、无字证件、无字封面、空白牌匾或空白屏幕来代替真实载体。"
)

READABLE_TEXT_NEGATIVE_ZH = (
    "清晰可辨识或乱码文字，清晰数字，不能出现可见或模糊英文，伪造文字，外星文，模糊汉字，拉伸字符，"
    "背景纸张上的英文或外文字符块，AI伪造乱码文本，扭曲机械，反重力漂浮，物体穿模，肢体变形"
)
READABLE_TEXT_NEGATIVE_EN = (
    "readable or garbled text, readable numbers, no visible or blurry English, blurred English letters, visible English words, fake AI pseudo words, alien gibberish, distorted fonts, "
    "unnatural physics, melting objects, floating items, mechanical clipping, anatomical deformation"
)

# ── 物理真实性与力学规律铁律 ──
PHYSICAL_REALISM_POLICY = (
    "严格遵循现实物理学规律与真实力学结构：机械设备部件刚性严谨、无穿模融化；"
    "符合自然重力与地面接触，禁止非受力漂浮与反重力失真；"
    "单光源或自然日光投射，光影阴影方向统一；真实光学镜头景深与透视比例，严禁AI超现实怪异形变。"
)

# ── 中国农业人物形象铁律：Grok/豆包/ComfyUI 共用，禁止默认漂成欧美脸 ──
CHINESE_PERSON_POLICY = (
    "如画面出现人物，所有人物必须是生活在中国本地的当代中国人，呈现真实自然的东亚面孔，"
    "黑色或深棕色头发，五官、肤色、年龄、发型与中国农业从业者、农户、基层干部或经营者身份一致；"
    "禁止欧美白人、西方面孔、混血网红脸、金发碧眼、高鼻深目和欧美时尚模特气质。"
)
CHINESE_PERSON_NEGATIVE_ZH = "欧美白人，西方面孔，混血网红脸，金发碧眼，高鼻深目，欧美时尚模特脸"
_PERSON_REQUEST_RE = re.compile(
    r"人物|农户|农民|种植户|养殖户|工作人员|农技人员|农技|人员|经营者|主播|专家|干部|村民|工人|师傅|"
    r"手部|双手|上手|指着|拿着|操作人员"
)
_NO_PERSON_RE = re.compile(r"本镜不需要人物|禁止出现人物|无人镜头|无人物场景")

# ── 辉哥铁律（2026-07-24）：乡村道路一律硬化水泥路 / 柏油路，严禁泥土路 ──
# 单次扫描：匹配「[修饰/路面词] + [地理前缀] + 路尾词」整体，统一改写成硬化水泥路。
# 已是硬化水泥/柏油/沥青的保留；「公路」等不在地理前缀内的不误伤。
_ROAD_SURFACE = "硬化水泥|水泥|柏油|沥青|砂石|沙石|碎石|石子|泥泞|泥巴|泥土|黄泥|烂泥|泥|土"
_ROAD_QUALIFIER = "泥泞|坑坑洼洼|坑洼|坑洼不平"
_ROAD_GEO = "机耕|田间|乡村|乡间|通村|通组|入户|生产|村"
# 路尾：双字复合词(道路/小路/大道)可独立成词；单字(路/道)必须带地理前缀或路面词，避免误伤「公路」
_CEMENT_ROAD_RE = re.compile(
    r"(?:(?:" + _ROAD_QUALIFIER + r")的?)?"          # 可选修饰词
    r"(?P<surface>(?:" + _ROAD_SURFACE + r"))?"       # 可选路面材质
    r"(?P<geo>(?:" + _ROAD_GEO + r"))?"               # 可选地理前缀
    r"(?P<tail>道路|小路|大道|路|道)"
)


def _cement_road_sub(m: "re.Match") -> str:
    surface = m.group("surface") or ""
    geo = m.group("geo") or ""
    tail = m.group("tail")
    # 已是硬化路面，保留原样（不改，避免破坏「柏油路/水泥路」）
    if surface in ("硬化水泥", "水泥", "柏油", "沥青"):
        return m.group(0)
    # 单字路尾（路/道）且既无地理前缀又无泥土路面词 → 是「公路/道」等，不动
    if tail in ("路", "道") and not geo and not surface:
        return m.group(0)
    return f"硬化水泥{geo}{tail}"


def enforce_cement_road(prompt: str) -> str:
    """把提示词里的乡村道路统一成硬化水泥路（辉哥铁律：禁泥土路）。单次扫描，不重复叠加。"""
    text = str(prompt or "")
    if not text:
        return text
    return _CEMENT_ROAD_RE.sub(_cement_road_sub, text)


_TITLE_RE = re.compile(r"《[^》\n]{2,60}》")
_EMPHASIZED_TEXT_RE = re.compile(
    r"(?:加粗(?:并)?放大|加粗|放大|突出|清晰展示|正面展示)(?:并)?(?:第[一二三四五六七八九十\d]+条)?(?:的)?文字"
)
_CARRIER_READABLE_RE = re.compile(
    r"(?P<carrier>合同|文件|证件|证书|书本|清单|牌匾|公示栏|门牌|包装|手机屏幕|电子屏|屏幕)"
    r"[^，。；\n]{0,18}(?:写着|写有|显示着?|印着|印有|标注着?)[^，。；\n]*"
)


def normalize_negative_prompt(prompt: str) -> str:
    """把“禁全部文字”收窄为“禁可读/乱码内容”，保留排版纹理。"""
    text = str(prompt or "").strip()
    if not text:
        return text

    text = re.sub(r"(?<![\w-])text(?![\w-])", READABLE_TEXT_NEGATIVE_EN, text, flags=re.I)
    text = re.sub(
        r"(?:(?<=^)|(?<=[，,、；;\s]))文字(?=(?:[，,、；;\s]|$))",
        READABLE_TEXT_NEGATIVE_ZH,
        text,
    )
    if "欧美白人" not in text:
        text = f"{text.rstrip('，,、；; ')}，{CHINESE_PERSON_NEGATIVE_ZH}"
    return text


def enforce_chinese_people(prompt: str) -> str:
    """为所有视觉模型补齐中国东亚人物约束；无人物场景不会凭空加人。"""
    text = str(prompt or "").strip()
    if not text:
        return text
    if _NO_PERSON_RE.search(text) or not _PERSON_REQUEST_RE.search(text):
        return text
    if CHINESE_PERSON_POLICY not in text:
        text = f"{text.rstrip('。； ')}。{CHINESE_PERSON_POLICY}"
    return text


def normalize_visual_prompt(prompt: str, *, append_policy: bool = True) -> str:
    """兼容新旧任务：消除文字指令冲突，同时保留载体及其视觉语义。"""
    text = str(prompt or "").strip()
    if not text:
        return text

    text = enforce_cement_road(text)  # 辉哥铁律：乡村道路一律硬化水泥路

    text = _TITLE_RE.sub("带有模糊标题区的", text)
    text = _EMPHASIZED_TEXT_RE.sub("保留较醒目的标题排版层级但具体内容虚焦不可辨识", text)
    text = _CARRIER_READABLE_RE.sub(
        lambda match: (
            f"{match.group('carrier')}保留真实排版纹理，具体内容采用斜侧拍或浅景深虚焦到不可辨识"
        ),
        text,
    )

    broad_patterns = (
        r"无\s*文字\s*[,，、]?\s*无\s*字幕",
        r"无\s*文字\s*[,，、]?\s*字幕",
        r"画面中?绝对不能出现任何文字(?:或字幕)?",
        r"画面中?禁止出现任何文字(?:或字幕)?",
        r"禁止所有文字(?:和字幕)?",
        r"严格(?:禁止|无)文字(?:和字幕)?",
    )
    for pattern in broad_patterns:
        text = re.sub(pattern, "无清晰可辨识或乱码文字、数字和字幕，", text)
    text = re.sub(r"(?<!清晰可辨识或乱码)无文字", "无清晰可辨识或乱码文字", text)

    text = enforce_chinese_people(text)
    if append_policy:
        if "不得生成空白白纸" not in text and "不得生成空白" not in text:
            text = f"{text.rstrip('。； ')}。{TEXT_CARRIER_POLICY}"
        if "遵循现实物理学规律" not in text:
            text = f"{text.rstrip('。； ')}。{PHYSICAL_REALISM_POLICY}"
    return text


# ── 短剧节奏与体感动态铁律：自然、符合常识、幅度适中，拒绝PPT微动与剧烈抽搐 ──
DRAMA_MOTION_POLICY = (
    "短剧视听节奏与体感动态准则：严禁死板PPT式微动，严禁失控剧烈变形抽搐。"
    "动作自然连贯、符合生活常识与视觉体感：人物呼吸自然、眼神灵动、手势舒展；"
    "运镜平稳推进、有叙事引导力（电影级缓慢推拉摇移、侧向跟拍或低角度仰拍）；"
    "环境动态真实细腻（微风轻拂叶片、水光自然波动、光影渐变位移），动作幅度适中、沉稳有力、符合物理惯性。"
)


def build_drama_i2v_motion_prompt(prompt: str) -> str:
    """结合短剧视听节奏为 I2V (图生视频) 构建黄金适度动态 Prompt。"""
    raw = str(prompt or "").strip()
    
    # 针对航拍/全景/大田宏观视角
    if re.search(r"航拍|俯瞰|全景|全貌|远景|高空|俯视", raw):
        motion_core = "电影级大画幅慢速推镜，平稳俯瞰巡航，微风吹拂作物自然连绵起伏，阳光自然漫射，大气沉稳有空间透视感"
    # 针对人物/动作交互场景
    elif _PERSON_REQUEST_RE.search(raw):
        motion_core = "电影级中景缓慢平稳推进，人物眼神聚焦、神态生动自然、呼吸起伏真实，手部动作沉稳舒展"
    # 针对地面农机/车辆/设备作业场景
    elif re.search(r"农机|拖拉机|收割机|播种机|货车|三轮车|喷雾机|机械|设备|行驶|翻地|收割", raw):
        motion_core = "机械匀速平稳向前作业行进，车轮贴地转动，符合物理惯性与重力接触，摄影机平稳跟拍"
    # 针对特写/微距/作物单体
    else:
        motion_core = "浅景深光学镜头缓慢微推移焦，主体细节锐利真实，光影细腻流动，层次分明"

    cleaned_prompt = raw.rstrip("。； ")
    return f"{cleaned_prompt}。{motion_core}。{DRAMA_MOTION_POLICY}。纯净画面无文字无字幕。"
