#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
四川话方言语音合成与韵律配置系统 (Sichuan Dialect Voice Engine)

本模块定义了西南官话（川黔片/成渝小片）纯正四川话口播的核心资产：
1. 四川话声调调值特征（阴平44/55，阳平21低降，上声53高降，去声13低升，入声归阳平低降）
2. 四大专属文化人格音色（老农把式、带货辣妹、龙门阵掌柜、邻家姐姐）
3. 地道川味词库、叠词拓展、语法倒装与句尾语气助词（得嘛/咯嘛/嗦/哇/哈）
4. 双引擎路由：火山引擎豆包 Seed-TTS 2.0 原生川味音色 + GPT-SoVITS 本地克隆
"""

from typing import Dict, Any, Optional

# ==============================================================================
# 1. 四川话专属人格音色定义
# ==============================================================================
SICHUAN_PERSONAS: Dict[str, Dict[str, Any]] = {
    "real_master": {
        "id": "sichuan_real_master",
        "name": "🌶️ 四川真人原声·勘验老把式",
        "gender": "male",
        "age_range": "45-55岁",
        "character": "真实用户微信录音复刻，正宗川渝调值，底气厚实、纯正自然接地气",
        "scenarios": "土地流转勘验、三农实操、水电路核查、农田合规、真实走拍",
        "doubao_speaker": "zh_male_m191_uranus_bigtts",
        "sovits_ref": "四川地道原声_老把式",
        "acoustic_tuning": {
            "pitch_semitones": -1.2,
            "speed_factor": 0.98,
            "eq_filters": "equalizer=f=220:t=q:w=1:g=2.0,equalizer=f=4000:t=q:w=1:g=1.0",
        },
        "colloquial_prefix": "看地莫光看土好不好：",
        "modal_particles": ["嘛", "哈", "哟", "得嘛"],
        "sample_script": "看地莫光看土好不好，路不通，啥子好货都拉不出去嘛！我们实地测过，进出大路六米宽，高压线水电路样样齐全。租金相因得很，直接找地主谈，没得中介费，扎实得很哈！",
    },
    "real_policy": {
        "id": "sichuan_real_policy",
        "name": "🌶️ 四川真人原声·政策明白人",
        "gender": "male",
        "age_range": "40-50岁",
        "character": "真实用户微信录音复刻，从容沉稳、盖碗茶龙门阵腔调，政策与红线如数家珍",
        "scenarios": "农业政策解读、补贴申领、基本农田红线合规、避坑指南",
        "doubao_speaker": "zh_male_m191_uranus_bigtts",
        "sovits_ref": "四川地道原声_政策明白人",
        "acoustic_tuning": {
            "pitch_semitones": -0.8,
            "speed_factor": 0.98,
            "eq_filters": "equalizer=f=250:t=q:w=1:g=1.8,equalizer=f=3500:t=q:w=1:g=1.0",
        },
        "colloquial_prefix": "来嘛，坐到喝口盖碗茶：",
        "modal_particles": ["嘛", "哈", "得嘛", "咯嘛"],
        "sample_script": "来嘛，坐到喝口盖碗茶，听我跟你摆哈里头的道道。好多人看地只图相因，结果连基本农田红线都搞不伸抖。政策补贴啷个领？听我慢慢给你摆！",
    },
    "real_spicy": {
        "id": "sichuan_real_spicy",
        "name": "🌶️ 四川真人原声·带货把式",
        "gender": "male",
        "age_range": "35-45岁",
        "character": "真实用户微信录音复刻，热情爽快、感染力强、果实感官极度生动",
        "scenarios": "果园产地现摘、生鲜助农带货、时令好物推介、火爆直销",
        "doubao_speaker": "zh_male_m191_uranus_bigtts",
        "sovits_ref": "四川地道原声_带货把式",
        "acoustic_tuning": {
            "pitch_semitones": 0.5,
            "speed_factor": 1.05,
            "eq_filters": "equalizer=f=3000:t=q:w=1:g=2.2,equalizer=f=180:t=q:w=1:g=-1.0",
        },
        "colloquial_prefix": "姑姑姐姐些快来看嘛：",
        "modal_particles": ["嘛", "哈", "得嘛", "哇"],
        "sample_script": "姑姑姐姐些，快来看嘛！这会儿刚从树上掐下来的果子，甜咪咪，咬一口脆生生的，水汽好足嘛！价格相因得很，手慢一步就莫得咯哈！",
    },
    "real_platform": {
        "id": "sichuan_real_platform",
        "name": "🌶️ 四川真人原声·平台直联",
        "gender": "male",
        "age_range": "40-50岁",
        "character": "真实用户微信录音复刻，底气充沛、诚信真实、掷地有声，平台求真",
        "scenarios": "芋灵辉V2R土地直联平台、无中介费流转、地块确权真实求真",
        "doubao_speaker": "zh_male_m191_uranus_bigtts",
        "sovits_ref": "四川地道原声_平台直联",
        "acoustic_tuning": {
            "pitch_semitones": -0.5,
            "speed_factor": 1.0,
            "eq_filters": "equalizer=f=200:t=q:w=1:g=2.0,equalizer=f=2500:t=q:w=1:g=1.5",
        },
        "colloquial_prefix": "流转土地莫走弯路：",
        "modal_particles": ["哈", "嘛", "得嘛", "扎实"],
        "sample_script": "流转土地莫走弯路！芋灵辉V2R平台，一亩地也不收你的中介费！每一块地都是实地丈量、权属清晰、合同扎实。直接找地主谈，稳稳当当发家致富哈！",
    },
    "real_agri": {
        "id": "sichuan_real_agri",
        "name": "🌶️ 四川真人原声·农技专家",
        "gender": "male",
        "age_range": "45-55岁",
        "character": "真实用户微信录音复刻，朴实亲切、温和叮嘱、经验丰富，大棚农技老手",
        "scenarios": "农技指导、大棚温湿度管护、节气水肥、病虫害预警",
        "doubao_speaker": "zh_male_m191_uranus_bigtts",
        "sovits_ref": "四川地道原声_农技专家",
        "acoustic_tuning": {
            "pitch_semitones": -1.0,
            "speed_factor": 0.96,
            "eq_filters": "equalizer=f=220:t=q:w=1:g=2.5,equalizer=f=3200:t=q:w=1:g=-1.0",
        },
        "colloquial_prefix": "乡亲些莫慌哈：",
        "modal_particles": ["哈", "嘛", "哟", "得嘛"],
        "sample_script": "乡亲些莫慌哈，这几天气温回升快，大棚通风一定要提早拉开。水肥莫搞得太猛，随苗子长势慢慢来，根系扎得深，后头果子结出来才巴适得板！",
    },
}

# ==============================================================================
# 2. 地道四川方言词典（普通话 -> 四川话 精细化双向映射）
# 按多词长词优先匹配，避免子串截断
# ==============================================================================
SICHUAN_LEXICON_PHRASES = [
    # 常用短语与连词（高优先级）
    ("不知道", "晓不得"),
    ("不知道", "不晓得"),
    ("为什么", "为啥子"),
    ("怎么回事", "啷个回事"),
    ("怎么办", "啷个整"),
    ("怎么做", "啷个整"),
    ("聊天说话", "摆龙门阵"),
    ("聊一聊", "摆一摆"),
    ("聊聊天", "摆哈龙门阵"),
    ("谈话", "摆龙门阵"),
    ("聊天", "摆龙门阵"),
    ("特别好", "巴适得板"),
    ("非常好", "巴适得很"),
    ("相当好", "安逸得狠"),
    ("太好了", "巴适惨咯"),
    ("非常舒服", "安逸得板"),
    ("特别舒服", "安逸得很"),
    ("很划算", "相因得很"),
    ("很便宜", "相因得板"),
    ("便宜实惠", "又相因又巴适"),
    ("便宜", "相因"),
    ("划算", "相因"),
    ("不要紧", "没得事"),
    ("没关系", "没得啥子"),
    ("没有事情", "没得事"),
    ("一定可以", "肯定得行"),
    ("可以", "要得"),
    ("行不行", "得行不"),
    ("不行", "不得行"),
    ("不可以", "要不得"),
    ("差劲", "掉底子"),
    ("很糟糕", "恼火得很"),
    ("麻烦了", "扯皮咯"),
    ("棘手", "恼火"),
    ("倒霉", "背时"),

    # 疑问代词与指示代词
    ("什么", "啥子"),
    ("怎么", "啷个"),
    ("哪里", "哪坨"),
    ("哪儿", "哪坨"),
    ("这里", "这坨"),
    ("这儿", "这坨"),
    ("那里", "那坨"),
    ("那儿", "那坨"),
    ("这个人", "这个老兄"),
    ("这些人", "这帮人"),
    ("大家伙", "各位乡亲"),
    ("大家", "大家伙些"),
    ("兄弟姐妹们", "哥哥姐姐些"),

    # 时间与情态副词
    ("刚才", "才刚"),
    ("现在", "这阵子"),
    ("这时候", "这阵"),
    ("今天", "今儿个"),
    ("明天", "明儿个"),
    ("昨天", "昨儿个"),
    ("马上", "立刻马哈"),
    ("一会儿", "一哈儿"),
    ("突然", "猛然间"),
    ("常常", "经常性"),
    ("不要", "莫"),
    ("别急", "莫慌"),
    ("别慌", "莫心慌"),
    ("别听", "莫听"),
    ("别看", "莫光看"),
    ("不要看", "莫看"),
    ("没有", "没得"),
    ("不会", "多半不得"),
    ("厉害", "凶"),
    ("非常厉害", "凶得板"),
    ("可靠", "扎实"),
    ("结实", "扎实得很"),

    # 动词与三农常用行为
    ("赶紧", "麻溜点"),
    ("打理", "操持"),
    ("折腾", "捣腾"),
    ("做事情", "整活路"),
    ("做事", "做活路"),
    ("做工", "做活路"),
    ("搞一下", "整一哈"),
    ("弄一下", "整一哈"),
    ("处理", "整一下"),
    ("挖掘", "搲"),
    ("舀水", "搲水"),
    ("丢掉", "甩脱"),
    ("摔倒", "扑趴"),
    ("挑选", "掐选"),
    ("张望", "瞄倒"),
]

# 经典叠词（增强三农果蔬与物产的生动川味）
SICHUAN_REDUPLICATIONS = {
    "甜": "甜咪咪",
    "脆": "脆生生",
    "香": "香喷喷",
    "红": "红彤彤",
    "绿": "绿莹莹",
    "嫩": "水灵灵",
    "新鲜": "新鲜水灵",
    "圆": "圆滚滚",
    "饱满": "圆滚滚饱满",
    "肥": "肥嘟嘟",
    "软": "软绵绵",
}

# ==============================================================================
# 3. GPT-SoVITS 合成参数模板
# ==============================================================================
SICHUAN_VOICE_CONFIG = {
    "text_lang": "zh",            # GPT-SoVITS 语言代码（标准为 zh/en/ja/yue/ko）
    "prompt_lang": "zh",          # 参考音频语言
    "text_split_method": "cut2",  # 按标点合理断句
    "top_k": 20,
    "top_p": 0.65,
    "temperature": 0.65,
    "batch_size": 1,
    "media_type": "wav",
    "streaming_mode": False,
    "repetition_penalty": 1.35,
    "default_speed_factor": 1.0,

    "real_master": SICHUAN_PERSONAS["real_master"]["acoustic_tuning"],
    "real_policy": SICHUAN_PERSONAS["real_policy"]["acoustic_tuning"],
    "real_spicy": SICHUAN_PERSONAS["real_spicy"]["acoustic_tuning"],
    "real_platform": SICHUAN_PERSONAS["real_platform"]["acoustic_tuning"],
    "real_agri": SICHUAN_PERSONAS["real_agri"]["acoustic_tuning"],
}


# ==============================================================================
# 4. 方言转写与口语化引擎核心函数
# ==============================================================================
def apply_sichuan_transform(text: str, persona: str = "real_master", level: str = "heavy") -> str:
    """
    将标准普通话文本转化为地道纯正的四川话口播文案。

    Args:
        text: 输入文本
        persona: 目标人格 ('real_master', 'real_policy', 'real_spicy', 'real_platform', 'real_agri')
        level: 方言化深度 ('light' 轻度川普, 'medium' 中度川味, 'heavy' 地道纯正四川话)

    Returns:
        str: 转化后的四川话文本
    """
    if not text or level == "none":
        return text

    res = text.strip()

    # 1. 词组级地道替换（按长词优先规则替换）
    for std_phrase, sc_phrase in SICHUAN_LEXICON_PHRASES:
        if level == "light":
            # 轻度仅替换高频口癖词，保留大部分标准词
            if std_phrase in ["什么", "没有", "不要", "怎么"]:
                continue
        res = res.replace(std_phrase, sc_phrase)

    # 2. 叠词强化（增强农副产品、果实与土地感官）
    if level in ["medium", "heavy"]:
        for orig, redup in SICHUAN_REDUPLICATIONS.items():
            # 避免重复叠词（例如已经存在“甜咪咪”就不再替换）
            if redup not in res:
                res = res.replace(f"很{orig}", redup).replace(f"非常{orig}", redup)

    # 3. 句末语气词优化（按照四川话陈述、反问与叮嘱语气修饰）
    p_info = SICHUAN_PERSONAS.get(persona, SICHUAN_PERSONAS.get("real_master", {}))
    modal = p_info.get("modal_particles", ["得嘛", "哈", "哟"])

    # 替换句末常见标点为地道方言语气
    if level == "heavy":
        # 如果句子没有语气词结尾，在句号前合理赋予川味语气
        if res.endswith("。") and not any(res[:-1].endswith(m) for m in ["嘛", "哈", "哟", "嗦", "哇", "得嘛", "板"]):
            choice_m = modal[0].rstrip("。！")
            res = res[:-1] + choice_m + "。"
        elif res.endswith("！") and not any(res[:-1].endswith(m) for m in ["哇", "哈", "得板", "惨咯", "得嘛"]):
            res = res[:-1] + "巴适得板！"
        elif res.endswith("？") and not any(res[:-1].endswith(m) for m in ["不", "嗦", "哇"]):
            res = res[:-1] + "嗦？"

    return res


# 保持向后兼容旧函数名
def apply_dialect_transform(text: str, level: str = "heavy", persona: str = "real_master") -> str:
    return apply_sichuan_transform(text, persona=persona, level=level)


def format_sichuan_text_for_tts(text: str) -> str:
    """对四川方言文本做基础 TTS 预处理，去除异常换行并保持标点"""
    if not text:
        return ""
    import re
    return re.sub(r"[\t\r\n]+", " ", str(text)).strip()


def get_sichuan_persona(persona_key_or_id: str) -> Optional[Dict[str, Any]]:
    """根据 key ('real_master') 或完整 ID ('sichuan_real_master') 查找人格配置。"""
    if persona_key_or_id in SICHUAN_PERSONAS:
        return SICHUAN_PERSONAS[persona_key_or_id]
    for p in SICHUAN_PERSONAS.values():
        if p.get("id") == persona_key_or_id:
            return p
    return None


def get_sichuan_params(role: Optional[Dict[str, Any]] = None, gender: Optional[str] = None) -> Dict[str, Any]:
    """获取 GPT-SoVITS 专属方言推理参数。"""
    params = SICHUAN_VOICE_CONFIG.copy()

    # 识别特定人格
    role_id = (role or {}).get("id", "")
    persona = None
    for p_key, p_val in SICHUAN_PERSONAS.items():
        if p_val["id"] == role_id:
            persona = p_val
            break

    if persona and "acoustic_tuning" in persona:
        params.update(persona["acoustic_tuning"])
    elif gender == "male" or (role and role.get("gender") == "male"):
        params["speed_factor"] = 0.95
        params["temperature"] = 0.6
    else:
        params["speed_factor"] = 1.05
        params["temperature"] = 0.7

    return params


if __name__ == "__main__":
    print("=== 四川话方言语音引擎测试 ===")
    test_cases = [
        ("这块土地非常好，价格也便宜，看地不要只看土质，还要看门口的路通不通。", "real_master"),
        ("大家快来看，今天刚从树上摘下的苹果，非常甜，非常脆，现在买非常划算！", "real_spicy"),
        ("很多人不知道里头的门道，为什么这个地块补贴拿不到？听我跟你聊一聊。", "real_policy"),
        ("大家不要急，大棚里温度上来了，一定要记得通风，多浇水不要慌。", "real_agri"),
    ]
    for orig, persona in test_cases:
        trans = apply_sichuan_transform(orig, persona=persona, level="heavy")
        p_name = SICHUAN_PERSONAS[persona]["name"]
        print(f"\n【{p_name}】")
        print(f"原普通话: {orig}")
        print(f"地道川话: {trans}")
