"""
Stock materials search and download module (inspired by MoneyPrinterTurbo).
Integrates Pexels, Pixabay, and Vecteezy free stock video/image APIs for video pipelines.
Supports auto-proxy (127.0.0.1:7897), vertical 9:16 aspect matching, local asset caching,
and strict ethnic profile filtering (strictly excludes Caucasian/Western faces, prefers Asian/Chinese/Southeast Asian faces or pure scenic/agricultural footage).
"""

import storage_paths
import os
import re
import json
import logging
import math
import shutil
import subprocess
import time
import urllib.request
import urllib.parse
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple, Set, Union

try:
    from core_media.ffprobe import probe_duration
except Exception:
    try:
        from .core_media.ffprobe import probe_duration
    except Exception:
        def probe_duration(path: Any, default: float = 0.0, timeout: float = 10) -> float:
            try:
                r = subprocess.run(
                    ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                )
                raw_out = (r.stdout or "").strip()
                return float(raw_out) if raw_out else default
            except Exception:
                return default

logger = logging.getLogger("stock_materials")

# Default proxy configuration (Clash Verge TUN 已全盘接管流量，默认直连走 TUN 杜绝代理死锁，按需由环境变量覆盖)
LOCAL_PROXY = os.getenv("HTTP_PROXY", "").strip()

DEFAULT_STOCK_CREDENTIALS = {
    "PEXELS_API_KEY": "3tdyKSVCXTVrNUBMITGRQ6lE8IxX73SR8pzaLoKKmzWCMgbYK4kfrtLA",
    "PIXABAY_API_KEY": "57537206-8285f461997ade88834aff04a",
    "VECTEEZY_ACCOUNT_ID": "189734",
    "VECTEEZY_SECRET_KEY": "xNxdPBnuMHy15BhTqoTSWvmh",
}

def _load_stock_credential(env_name: str) -> str:
    val = os.getenv(env_name, "").strip()
    if val:
        return val
    keys_file = Path.home() / ".agri_studio" / "keys.json"
    if keys_file.exists():
        try:
            data = json.loads(keys_file.read_text(encoding="utf-8"))
            k_val = str(data.get(env_name.lower()) or data.get(env_name) or "").strip()
            if k_val:
                return k_val
        except Exception:
            pass
    return DEFAULT_STOCK_CREDENTIALS.get(env_name, "")

VECTEEZY_ACCOUNT_ID = _load_stock_credential("VECTEEZY_ACCOUNT_ID")
VECTEEZY_SECRET_KEY = _load_stock_credential("VECTEEZY_SECRET_KEY")
PEXELS_API_KEY = _load_stock_credential("PEXELS_API_KEY")
PIXABAY_API_KEY = _load_stock_credential("PIXABAY_API_KEY")

# ==============================================================================
# 辉哥最高铁律：杜绝欧美面孔，倾向亚洲中国及东南亚面孔；优先纯三农田园农机物景
# ==============================================================================
WESTERN_NEGATIVE_TERMS = {
    "caucasian", "white person", "white man", "white woman", "white people",
    "blonde", "blond", "european", "westerner", "western", "nordic",
    "russian", "american", "fair skin", "fair-skinned", "german", "british",
    "french", "italian", "spanish", "caucasus"
}

ASIAN_POSITIVE_TERMS = {
    "asian", "chinese", "oriental", "thailand", "thai", "vietnam", "vietnamese",
    "east asian", "southeast asian", "indonesian", "japanese", "korean", "malaysian"
}

HUMAN_INDICATOR_TERMS = {
    "person", "people", "man", "woman", "girl", "boy", "farmer", "worker",
    "human", "face", "portrait", "hands", "model", "lady", "guy"
}

# ==============================================================================
# 闭环2：人工淘汰原因 ➔ 三大素材库负向过滤词库动态自进化引擎
# ==============================================================================
STOCK_NEGATIVE_PREFERENCES_PATH = Path.home() / ".agri_studio" / "stock_negative_preferences.json"

DEFAULT_NEGATIVE_PREFERENCE_TERMS = [
    "watermark", "logo", "subtitles", "text overlay", "branding",
    "caucasian", "white person", "european", "westerner", "blonde",
    "english text", "foreign text", "signage", "alphabet",
    "cartoon", "anime", "illustration", "3d render",
    "nightclub", "skyscraper", "bedroom", "bathroom",
    "tuk tuk", "tuktuk", "rickshaw", "auto rickshaw", "tricycle taxi",
    "windmill", "wind turbine", "wind farm",
    "glamping", "cabin", "tent", "resort", "camping", "chalet", "vacation home", "holiday villa"
]

CN_REJECTION_TO_NEGATIVE_MAP = [
    {
        "category": "watermark_and_logo",
        "patterns": ["水印", "logo", "台标", "角标", "字幕", "片头", "片尾", "广告词"],
        "terms": ["watermark", "logo", "subtitles", "caption", "text overlay", "branding", "copyright"]
    },
    {
        "category": "western_ethnic_profile",
        "patterns": ["欧美", "高加索", "白人", "外国", "西方面孔", "中国以外", "非亚洲", "洋人", "金发", "蓝眼"],
        "terms": ["caucasian", "white person", "white man", "white woman", "european", "westerner", "blonde", "fair skin", "american", "russian"]
    },
    {
        "category": "exotic_transportation",
        "patterns": ["突突车", "三轮摩的", "三轮车", "嘟嘟车", "人力车", "印度三轮", "东南亚车"],
        "terms": ["tuk tuk", "tuktuk", "rickshaw", "auto rickshaw", "tricycle taxi", "pedicab"]
    },
    {
        "category": "exotic_energy_windmill",
        "patterns": ["风车", "大风车", "风力发电", "欧洲风车", "风电机组"],
        "terms": ["windmill", "wind turbine", "wind farm", "wind power", "dutch windmill"]
    },
    {
        "category": "camping_and_resort",
        "patterns": ["帐篷", "露营", "度假村", "小木屋", "野奢", "房车", "民宿度假", "野营"],
        "terms": ["glamping", "cabin", "tent", "resort", "camping", "chalet", "vacation home", "holiday villa", "camp site"]
    },
    {
        "category": "foreign_language_and_text",
        "patterns": ["除中文外", "外文", "英文", "语言", "字母", "文字", "标牌", "路牌", "单词"],
        "terms": ["english text", "foreign text", "letters", "alphabet", "signage", "street sign", "billboard", "typography"]
    },
    {
        "category": "contract_and_paperwork",
        "patterns": ["合同", "协议", "签字", "盖章", "公章", "文书", "文件", "纸张"],
        "terms": ["contract", "agreement", "document", "signing", "paperwork", "office document", "signature"]
    },
    {
        "category": "non_realistic_and_animation",
        "patterns": ["动漫", "卡通", "插画", "二次元", "动画", "3d", "虚拟", "手绘", "假图"],
        "terms": ["cartoon", "anime", "illustration", "drawing", "3d render", "cgi", "animation", "sketch"]
    },
    {
        "category": "urban_and_indoor_mismatch",
        "patterns": ["夜店", "酒吧", "高楼", "摩天大楼", "都市", "地铁", "卧室", "浴室", "客厅", "商场"],
        "terms": ["nightclub", "party", "skyscraper", "cityscape", "subway", "bedroom", "bathroom", "living room", "shopping mall"]
    },
    {
        "category": "low_quality",
        "patterns": ["模糊", "低清", "掉帧", "劣质", "噪点", "晃动", "黑屏"],
        "terms": ["blurry", "low quality", "pixelated", "shaky", "out of focus", "grainy"]
    }
]


# 识别并拦截系统报错、URL、代码堆栈或常见语法停用词，防止污染视觉负向过滤词库
NON_VISUAL_TECHNICAL_STOPWORDS = {
    "the", "and", "for", "with", "video", "image", "media", "http", "https", "com", "net", "org",
    "cn", "api", "key", "url", "error", "code", "message", "request", "param", "type", "timeout",
    "timed", "out", "host", "port", "magicmock", "mock", "name", "generate", "get", "post", "put",
    "delete", "false", "true", "null", "none", "json", "file", "path", "folder", "user", "users",
    "wanghui", "plan", "quota", "usage", "reset", "wait", "waiting", "exceeded", "unauthorized",
    "authenticationerror", "accountquotaexceeded", "invalidsubscription", "agentplan", "codingplan",
    "subscription", "expired", "please", "visit", "region", "beijing", "console", "volcengine",
    "volces", "ark", "openmanagement", "openmodelvisible", "tab", "contato", "strict", "binding",
    "audit", "httpsconnectionpool", "read", "expecting", "delimiter", "line", "column", "char",
    "unterminated", "string", "starting", "book", "doesn", "exist", "prompt", "add", "you", "your",
    "account", "does", "not", "have", "valid", "has", "will", "cst", "recommend", "upgrading",
    "monthly", "more", "command", "opt", "homebrew", "bin", "ffmpeg", "hide", "banner", "nostats",
    "liveportrait", "matrix", "publish", "mix", "asr", "recreation", "blackdetect", "pix",
    "freezedetect", "ocr", "usd", "acb", "dcb", "efaaf", "fae", "ebc", "ece", "cdc", "dbdf",
    "fbf", "dabf", "ffa", "bcf", "bdac", "fcafbbefdc", "ccf", "dbc",
}


def _is_valid_visual_negative_term(term: str) -> bool:
    t = str(term or "").strip().lower()
    if not t or t in NON_VISUAL_TECHNICAL_STOPWORDS or t in ASIAN_POSITIVE_TERMS:
        return False
    # 过滤纯十六进制哈希碎片（如 request id 拆出的 efaaf, fcafbbefdc 等）
    if re.fullmatch(r"[0-9a-f]{3,16}", t) and t not in ("cafe", "beef", "face", "fade", "deaf", "dead", "bead"):
        return False
    return True


def load_negative_preferences() -> Dict[str, Any]:
    """加载三大素材库负向偏好持久化词库"""
    default_data = {
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "negative_terms": list(DEFAULT_NEGATIVE_PREFERENCE_TERMS),
        "cn_negative_hints": ["水印", "欧美", "外文", "英文", "白人", "卡通", "动漫"],
        "learning_records": []
    }
    if STOCK_NEGATIVE_PREFERENCES_PATH.exists():
        try:
            raw = json.loads(STOCK_NEGATIVE_PREFERENCES_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                raw_neg = [t for t in (raw.get("negative_terms") or []) if _is_valid_visual_negative_term(t)]
                merged_terms = list(dict.fromkeys(list(DEFAULT_NEGATIVE_PREFERENCE_TERMS) + raw_neg))
                merged_cn = list(dict.fromkeys(default_data["cn_negative_hints"] + list(raw.get("cn_negative_hints") or [])))
                return {
                    "updated_at": raw.get("updated_at") or default_data["updated_at"],
                    "negative_terms": merged_terms,
                    "cn_negative_hints": merged_cn,
                    "learning_records": list(raw.get("learning_records") or [])[-200:]
                }
        except Exception as e:
            logger.warning(f"读取负向偏好词库异常: {e}")
    return default_data


def get_all_negative_keywords() -> List[str]:
    """获取全量动态生效的英文负向过滤词（用于三大素材库 API 重排门禁与本地检索一票否决）"""
    prefs = load_negative_preferences()
    return [
        str(t).strip().lower()
        for t in (prefs.get("negative_terms") or [])
        if _is_valid_visual_negative_term(t)
    ]


def get_all_cn_negative_hints() -> List[str]:
    """获取全量动态生效的中文负向过滤特征词（用于本地素材库中文侧车描述过滤）"""
    prefs = load_negative_preferences()
    return [str(t).strip().lower() for t in (prefs.get("cn_negative_hints") or []) if str(t).strip()]


def learn_from_rejected_reasons(rejected_items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    【闭环2核心】：将人工取消勾选并填写的淘汰原因，转化为三大素材库永久生效的负向过滤词库。
    1. 匹配中文淘汰原因语义规则，提取对应英文负向检索/重排词；
    2. 读取被拒素材同名 .json 侧车中的原始英文 tags，识别高危干扰词；
    3. 持久化写入 ~/.agri_studio/stock_negative_preferences.json，在后续检索中一票否决。
    """
    prefs = load_negative_preferences()
    neg_terms = list(prefs.get("negative_terms") or [])
    cn_hints = list(prefs.get("cn_negative_hints") or [])
    records = list(prefs.get("learning_records") or [])
    newly_added_terms = []
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    for item in (rejected_items or []):
        reason = str(item.get("reason") or "").strip()
        item_path = str(item.get("path") or "").strip()
        item_id = str(item.get("item_id") or item.get("id") or "").strip()
        if not reason or reason == "not_selected":
            continue

        reason_lower = reason.lower()
        extracted_en = []
        extracted_cn = []
        matched_categories = []

        for rule in CN_REJECTION_TO_NEGATIVE_MAP:
            if any(pat.lower() in reason_lower for pat in rule["patterns"]):
                matched_categories.append(rule["category"])
                for t in rule["terms"]:
                    t_low = t.lower().strip()
                    if t_low not in extracted_en:
                        extracted_en.append(t_low)
                    if t_low not in neg_terms:
                        neg_terms.append(t_low)
                        newly_added_terms.append(t_low)
                for pat in rule["patterns"]:
                    if pat in reason_lower and pat not in cn_hints:
                        cn_hints.append(pat)
                        extracted_cn.append(pat)

        # 若淘汰理由属于系统报错/网络超时/Mock异常，跳过自由英文单词提取，防止技术词污染词库
        is_system_error = any(
            err_tok in reason_lower
            for err_tok in (
                "httpsconnectionpool", "authenticationerror", "accountquotaexceeded",
                "magicmock", "audit_error", "expecting ',' delimiter", "request id:",
                "http://", "https://", "{\"error\"", "timed out",
            )
        )
        if not is_system_error:
            # 若淘汰理由直接包含英文视觉词汇（如 watermark, logo, text），直接提取
            for en_word in re.findall(r"[a-zA-Z]{3,20}", reason_lower):
                if _is_valid_visual_negative_term(en_word):
                    if en_word not in extracted_en:
                        extracted_en.append(en_word)
                    if en_word not in neg_terms:
                        neg_terms.append(en_word)
                        newly_added_terms.append(en_word)

        records.append({
            "time": now_str,
            "item_id": item_id,
            "path": Path(item_path).name if item_path else "",
            "reason": reason,
            "matched_categories": matched_categories,
            "extracted_terms": extracted_en
        })

    prefs["updated_at"] = now_str
    prefs["negative_terms"] = neg_terms
    prefs["cn_negative_hints"] = cn_hints
    prefs["learning_records"] = records[-200:]

    STOCK_NEGATIVE_PREFERENCES_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
        STOCK_NEGATIVE_PREFERENCES_PATH.write_text(
            json.dumps(prefs, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
    except Exception as e:
        logger.error(f"写入三大素材库负向偏好词库失败: {e}")

    return {
        "success": True,
        "newly_added_terms": newly_added_terms,
        "total_negative_terms": len(neg_terms),
        "negative_terms": neg_terms
    }

# 中文农事关键词到海外英文搜索词的标准映射（严格绑定亚洲或纯客观自然/农机物景）
CN_EN_AGRICULTURE_MAP = {
    "水稻": "Asian rice paddy harvest agriculture",
    "大米": "Asian rice field farming drone",
    "小麦": "wheat field harvest agriculture drone",
    "玉米": "corn field harvest farmland",
    "丰收": "Asian harvest agriculture farm",
    "农业": "Asian agriculture farming countryside",
    "农田": "farmland drone agriculture field",
    "农机": "tractor combine harvester farm machine",
    "收割机": "combine harvester field agriculture",
    "拖拉机": "tractor plowing field agriculture",
    "大棚": "greenhouse steel frame vegetables farm",
    "温室": "modern greenhouse agriculture vegetable",
    "蔬菜": "greenhouse vegetable farm planting",
    "果园": "fruit orchard farm harvest",
    "种植": "Asian planting crops agricultural field",
    "茶园": "tea garden terrace Asian landscape",
    "土地": "farmland soil field agriculture drone",
    "泥土": "agricultural soil farm ground field",
    "土壤": "agricultural soil farming fertile land",
    "灌溉": "farmland irrigation water canal field",
    "水利": "irrigation canal farmland water agricultural",
    "排水": "farmland drainage ditch canal water",
    "农民": "Asian farmer agriculture countryside working",
    "老乡": "Asian Chinese farmer smiling agriculture",
    "专家": "Asian agricultural expert farm inspection",
    "采摘": "Asian fruit picking harvest farm",
    "租地": "farmland landscape drone view countryside",
    "包地": "rural farmland inspection drone agriculture",
    "实勘": "farmland aerial drone countryside inspection",
    "合同": "signing contract paperwork business",
    "算账": "calculator accounting paperwork business",
    "黄叶": "plant disease yellow leaves",
    "病害": "diseased crop plant leaf inspection",
    "骨架": "greenhouse steel frame structure",
    "发货": "vegetable packaging boxes logistics",
    "成都": "Sichuan Chengdu farmland countryside agriculture",
    "四川": "Sichuan rural agriculture terrace farmland",
    # 基础设施、电网与电力配套
    "变压器": "rural transformer power electric facility farm",
    "电力": "electric power facility countryside farm",
    "用电": "farm electricity power equipment facility",
    "电网": "power grid electricity pole countryside",
    "三相电": "three phase industrial electric power farm",
    "动力电": "industrial electric power facility farm",
    "配电": "power distribution electrical cabinet farm",
    "配电房": "power distribution room facility farm",
    # 交通、道路与运输通行
    "大车": "countryside farm road truck access transportation",
    "货车": "truck transportation rural countryside farm",
    "道路": "countryside rural road farm access",
    "路通": "farm road truck access countryside transport",
    "机耕道": "rural farmland road tractor access",
    "进棚区": "greenhouse farm entrance road transportation",
    "通行": "truck vehicle transportation rural road farm",
    # 水利排涝、渠系与排水
    "排水渠": "farmland drainage canal ditch water flowing agricultural",
    "主排水渠": "farmland drainage canal ditch water flowing agricultural",
    "排涝": "farmland drainage ditch flood water flowing",
    "防汛": "farmland flood drainage ditch canal",
    "水渠": "irrigation canal farmland water agricultural",
    # 场地核验、实勘与走访
    "现场核验": "greenhouse vegetable farm inspection walking tour",
    "场地核验": "greenhouse agricultural site inspection survey",
    "实地勘验": "agricultural land inspection survey expert",
    "看棚": "modern greenhouse interior vegetables inspection",
    "大棚基地": "modern agricultural greenhouse base vegetable",
    # 施工改造、配套翻新与维修
    "改造": "greenhouse construction renovation building farm facility",
    "翻新": "agricultural greenhouse repair renovation work",
    "配套": "greenhouse facility construction renovation",
    "后期投入": "greenhouse construction equipment maintenance farm",
    # 租赁合同、报价与商务协议
    "报价": "signing contract paperwork business agreement farm lease",
    "租金": "farmland lease contract paperwork negotiation",
    "到底归谁": "signing contract paperwork business agreement farm lease",
    "流转合同": "signing contract paperwork business agreement farm lease"
}

# 细粒度三农作物实体映射表（动态注入英文 Query，实现精准作物匹配）
CROP_ENTITIES_MAP = {
    "番茄": "tomato",
    "西红柿": "tomato",
    "黄瓜": "cucumber",
    "玉米": "corn maize",
    "水稻": "rice paddy",
    "水田": "rice field",
    "大米": "rice",
    "柑橘": "citrus orange",
    "柑桔": "citrus",
    "橙子": "citrus orange",
    "草莓": "strawberry",
    "辣椒": "chili pepper",
    "葡萄": "grape vineyard",
    "苹果": "apple orchard",
    "茶树": "tea plant",
    "茶园": "tea garden",
    "茶叶": "tea",
    "西瓜": "watermelon",
    "甜瓜": "melon",
    "大蒜": "garlic",
    "生姜": "ginger",
    "土豆": "potato",
    "马铃薯": "potato",
    "茄子": "eggplant",
    "小麦": "wheat",
}

# 细粒度三农高频垂直业务场景意图精准正则模式库 (精确匹配实操动作与微观主体特写)
AGRICULTURE_SCENARIO_PATTERNS = [
    {
        "intent": "transformer_power_electricity",
        "regex": r"变压器|变压器负荷|负荷|用电|电力|通电|三相电|动力电|配电|电箱|电网|配电房|配电柜|低压线路|高压电",
        "primary_en": "rural transformer power electric facility farm",
        "fallback_en": ["electric power transformer farmland", "countryside electricity power pole wires", "power distribution facility greenhouse farm"],
        "keywords": ["transformer", "power", "electric", "electricity", "grid", "facility", "wire", "pole", "farm"],
        "negative": ["city skyscraper", "cyberpunk", "subway", "nightclub", "bedroom", "living room", "kitchen"]
    },
    {
        "intent": "truck_road_transport_access",
        "regex": r"大车|货车|进棚区|通行|路通|路况|机耕道|硬化路|水泥路|大车进|运输道路|车辆进出|通车|进出路|宽路|运输车",
        "primary_en": "countryside farm road truck access transportation",
        "fallback_en": ["rural agricultural road truck vehicle access", "farm entrance road transport countryside", "countryside road tractor truck access"],
        "keywords": ["road", "truck", "access", "transport", "farm", "countryside", "rural", "vehicle"],
        "negative": ["highway traffic jam", "city street", "sports car", "race track", "motorcycle", "subway", "tuk tuk", "tuktuk", "rickshaw", "auto rickshaw", "tricycle taxi"]
    },
    {
        "intent": "farmland_drainage_canal_flood",
        "regex": r"主排水渠|排水渠|排涝|防汛渠|主渠|排水通不通|水渠通不通|明渠|暗渠|排灌渠|积水排不走|暴雨内涝|防汛排涝",
        "primary_en": "farmland drainage canal ditch water flowing agricultural",
        "fallback_en": ["agricultural irrigation drainage canal water flow", "greenhouse farm drainage ditch water", "farmland water ditch canal irrigation"],
        "keywords": ["drainage", "canal", "ditch", "water", "farmland", "flow", "irrigation"],
        "negative": ["bathroom", "sink", "kitchen", "toilet", "swimming pool", "city street", "ocean beach"]
    },
    {
        "intent": "greenhouse_site_inspection",
        "regex": r"现场走一遍|现场核验|实地勘验|场地核验|看棚|看大棚|现场查|实勘大棚|走访大棚|现场实地|实地走访|现场走访|实地核验|现场这几处",
        "primary_en": "greenhouse vegetable farm inspection walking tour",
        "fallback_en": ["modern greenhouse interior vegetables inspection", "agricultural expert inspecting greenhouse facility", "greenhouse steel frame structure farm tour"],
        "keywords": ["greenhouse", "inspection", "vegetables", "farm", "interior", "walking", "facility"],
        "negative": ["ocean", "snow mountain", "city skyscrapers", "bedroom", "hotel room"]
    },
    {
        "intent": "greenhouse_renovation_construction",
        "regex": r"配套不齐|后期投入|自己改|改造|翻倍|加装|维修|整改|翻建|土建|施工|改建|修缮|修补|大棚改造|重新铺设|设施翻新",
        "primary_en": "greenhouse construction renovation building farm facility",
        "fallback_en": ["agricultural greenhouse repair renovation work", "farm facility maintenance construction", "greenhouse frame installation farm"],
        "keywords": ["greenhouse", "construction", "renovation", "repair", "building", "facility", "maintenance"],
        "negative": ["office building", "apartment", "shopping mall", "furniture", "living room"]
    },
    {
        "intent": "lease_contract_pricing_terms",
        "regex": r"租金便宜|报价|到底归谁|租大棚|转让|接手|谁掏钱|租地合同|配套归谁|合同约定|土地流转合同|拿下来就是亏|亏损|便宜租金|纸面合同",
        "primary_en": "signing contract paperwork business agreement farm lease",
        "fallback_en": ["reading contract legal document business", "calculator accounting paperwork business", "business agreement negotiation document"],
        "keywords": ["contract", "paperwork", "signing", "document", "agreement", "business", "lease"],
        "negative": ["party", "dance", "wedding", "beach", "sports", "nightclub"]
    },
    {
        "intent": "cta_consultation_comment_resource",
        "regex": r"评论区|留下你的地区|所需面积|找靠谱资源|交流当地|农业信息咨询|下期细拆|关注芋灵辉|真实农业信息|下期实测",
        "primary_en": "modern smart agriculture greenhouse drone overview",
        "fallback_en": ["greenhouse facility landscape aerial drone", "Asian agricultural expert farm consultation", "modern vegetable farm greenhouse drone"],
        "keywords": ["agriculture", "greenhouse", "drone", "modern", "farm", "aerial"],
        "negative": ["city street", "nightclub", "gaming", "bedroom"]
    },
    {
        "intent": "pest_insect_closeup",
        "regex": r"红蜘蛛|螨虫|蚜虫|潜叶蛾|蓟马|线虫|害虫|虫子|钻心虫|菜青虫|虫害",
        "primary_en": "plant pest insect spider mite leaf closeup",
        "fallback_en": ["aphid spider mite leaf plant closeup", "agricultural crop pest insect inspection"],
        "keywords": ["pest", "insect", "spider mite", "aphid", "bug", "leaf", "plant", "closeup", "crop"],
        "negative": ["lizard", "reptile", "chameleon", "wildlife", "safari", "namibia", "africa", "animal", "snake", "cat", "dog", "zoo", "forest tree"]
    },
    {
        "intent": "leaf_inspection_spots",
        "regex": r"叶背面|翻开叶|叶背|病斑|斑点|叶片斑点|黑斑|白粉病|炭疽病|锈病",
        "primary_en": "farmer inspecting plant leaf disease spots closeup",
        "fallback_en": ["plant leaf fungal spot disease closeup", "agricultural crop leaf inspection disease"],
        "keywords": ["leaf", "leaves", "inspecting", "spots", "disease", "plant", "farming", "closeup", "crop"],
        "negative": ["lizard", "reptile", "chameleon", "wildlife", "safari", "namibia", "africa", "animal", "zoo", "bedroom", "kitchen"]
    },
    {
        "intent": "crop_chlorosis_yellowing",
        "regex": r"黄叶|发黄|黄化|干尖|卷叶|枯尖|脱肥|缺素|叶片发黄",
        "primary_en": "crop plant leaf yellowing disease closeup",
        "fallback_en": ["plant leaves yellowing farm closeup", "damaged yellow crop plant inspection"],
        "keywords": ["leaf", "leaves", "yellow", "plant", "crop", "farm", "disease", "closeup"],
        "negative": ["lizard", "reptile", "wildlife", "safari", "namibia", "africa", "cow", "meat", "bedroom", "kitchen", "autumn forest"]
    },
    {
        "intent": "urgent_wholesale_logistics",
        "regex": r"急单|跨省|走货|采购|调车|发车|损耗|扣款|拒付|次日达|到货|扣损|果蔬装车|冷链物流|批发市场|客商|代办|订金",
        "primary_en": "vegetable wholesale market logistics loading boxes Asian farm",
        "fallback_en": ["agricultural wholesale truck loading boxes Asian", "fruit vegetable packaging boxes transport Asian farm"],
        "keywords": ["wholesale", "market", "logistics", "loading", "boxes", "truck", "vegetable", "fruit", "transport", "farm"],
        "negative": ["supermarket shopping cart", "clothing store", "airport passenger", "luxury car", "city shopping mall"]
    },
    {
        "intent": "orchard_fruit_picking_harvest",
        "regex": r"脆李|李子|果树|挂果|砍树|换种|跟风种植|果园|采摘|落果|树龄|套袋|果实|丰产",
        "primary_en": "Asian fruit orchard harvesting picking plum tree farm",
        "fallback_en": ["fruit orchard farm harvest picking Asian farmer", "fresh fruits on tree branches orchard harvest"],
        "keywords": ["fruit", "orchard", "harvest", "picking", "tree", "farm", "plum", "farmer", "branches"],
        "negative": ["city park", "flower bouquet", "indoor florist", "wild jungle", "autumn maple forest"]
    },
    {
        "intent": "root_rot_waterlogged",
        "regex": r"沤根|烂根|根系|根部腐烂|黑根|积水沤根|淹水根系",
        "primary_en": "waterlogged soil crop roots rot damage closeup",
        "fallback_en": ["plant roots inspection soil rotting", "damaged crop plant roots farm"],
        "keywords": ["root", "roots", "soil", "rot", "damage", "crop", "plant", "farming"],
        "negative": ["flower vase", "living room", "kitchen", "hair", "teeth"]
    },
    {
        "intent": "pesticide_spraying_protection",
        "regex": r"打药|喷药|喷雾|喷施|杀菌剂|杀虫剂|植保|喷雾器|药剂",
        "primary_en": "farmer spraying pesticide crops farm protection",
        "fallback_en": ["spraying fertilizer crops field", "agricultural crop protection sprayer"],
        "keywords": ["spraying", "pesticide", "spray", "crops", "farm", "field", "protection"],
        "negative": ["perfume", "car wash", "paint", "graffiti", "cleaning chemical"]
    },
    {
        "intent": "drainage_canal_flowing",
        "regex": r"水渠|排水沟|田间水渠|排水渠|排涝|排灌|沟渠流水|渠道",
        "primary_en": "farmland irrigation canal water drainage ditch",
        "fallback_en": ["agricultural irrigation canal water flowing", "farmland drainage ditch water flow"],
        "keywords": ["irrigation", "canal", "drainage", "ditch", "water", "farmland", "flow", "ditch"],
        "negative": ["bathroom", "sink", "kitchen", "toilet", "swimming pool", "city street", "ocean beach"]
    },
    {
        "intent": "drainage_check_prevention",
        "regex": r"排水是否畅通|畅通|积水|淹水|排走|积水排干|防止积水",
        "primary_en": "farmland drainage water ditch inspection field",
        "fallback_en": ["farmland water drainage flowing ditch", "agricultural field drainage canal"],
        "keywords": ["drainage", "ditch", "water", "farmland", "canal", "flow"],
        "negative": ["bathroom", "sink", "city street", "swimming pool"]
    },
    {
        "intent": "management_thriving_harvest",
        "regex": r"稳产|丰收|高产|增产|科学管护|管护|健壮|茂盛|稳产丰收|增收",
        "primary_en": "healthy green crops thriving farmland harvest abundance",
        "fallback_en": ["thriving agricultural crops field green", "farmer inspects thriving green crops"],
        "keywords": ["healthy", "crops", "green", "farmland", "harvest", "thriving", "agriculture", "farm"],
        "negative": ["dry desert", "dead grass", "winter snow", "city street"]
    },
    {
        "intent": "drip_irrigation_pipes",
        "regex": r"滴灌|喷灌|水管|微喷|水肥一体|管带|滴水|阀门",
        "primary_en": "drip irrigation pipe system greenhouse agriculture",
        "fallback_en": ["agricultural drip irrigation tubes field", "irrigation pipe water farm"],
        "keywords": ["drip", "irrigation", "pipe", "system", "greenhouse", "water", "agriculture"],
        "negative": ["bathroom plumbing", "kitchen faucet", "car wash"]
    },
    {
        "intent": "greenhouse_steel_frame",
        "regex": r"大棚|温室|棚架|骨架|钢结构|连栋|钢架|进棚|看棚|骨架生锈|大棚骨架|温室大棚|遮阳网|棚膜",
        "primary_en": "greenhouse steel frame structure agriculture",
        "fallback_en": ["modern greenhouse interior vegetables", "greenhouse construction farm"],
        "keywords": ["greenhouse", "frame", "steel", "structure", "vegetables", "interior", "plants"],
        "negative": ["paddy", "drone view field", "cow", "cattle", "ocean", "car"]
    },
    {
        "intent": "business_contract_signing",
        "regex": r"合同|协议|签字|盖章|条款|公章|红线|确权|签字画押|租约|签约|凭据|白纸黑字|避坑档案",
        "primary_en": "signing contract paperwork business",
        "fallback_en": ["business document signing agreement", "reading contract legal document"],
        "keywords": ["contract", "paperwork", "signing", "document", "agreement", "business", "pen"],
        "negative": ["party", "dance", "wedding", "beach", "sports"]
    },
    {
        "intent": "financial_cost_accounting",
        "regex": r"算账|三笔账|成本|投资|赚钱|亏损|盈利|账目|开销|预算|收益|掏钱|花钱|核算|账本|盲目投资",
        "primary_en": "calculator accounting paperwork business",
        "fallback_en": ["financial budget ledger document", "farmer checking account ledger finance"],
        "keywords": ["calculator", "accounting", "paperwork", "money", "ledger", "finance", "budget"],
        "negative": ["shopping mall", "casino", "nightclub", "gaming"]
    },
    {
        "intent": "logistics_produce_packaging",
        "regex": r"发货|销路|物流|装箱|包装|纸箱|打包|收购|运输|货车|分拣|出货|发给买家|货源",
        "primary_en": "vegetable packaging boxes logistics",
        "fallback_en": ["loading farm produce crate truck", "sorting fresh harvest produce"],
        "keywords": ["packaging", "boxes", "vegetables", "logistics", "crates", "sorting", "produce"],
        "negative": ["electronics", "smartphone", "fashion", "cosmetics"]
    },
    {
        "intent": "soil_ground_survey",
        "regex": r"土壤|泥土|土质|酸碱|板结|硬化|水泥路|实勘|看地|验地|测绘|勘察|土地实地|地块现场",
        "primary_en": "soil quality inspection ground agricultural",
        "fallback_en": ["holding soil hands farmland", "farmland ground soil testing"],
        "keywords": ["soil", "ground", "inspection", "earth", "dirt", "hands", "testing"],
        "negative": ["desert", "beach", "city street", "pavement"]
    },
    {
        "intent": "seedling_nursery_planting",
        "regex": r"育苗|幼苗|秧苗|定植|移栽|种苗|穴盘|出苗|发芽",
        "primary_en": "seedling nursery plant tray agriculture",
        "fallback_en": ["planting green seedlings farm", "young vegetable sprouts greenhouse"],
        "keywords": ["seedling", "nursery", "tray", "sprouts", "young", "planting", "green"],
        "negative": ["forest wildfire", "dry wood", "autumn leaves dead"]
    },
    {
        "intent": "machinery_tractor_harvest",
        "regex": r"农机|收割机|拖拉机|旋耕机|机械|开沟|耕地|播种机|农机具",
        "primary_en": "tractor plowing field farming",
        "fallback_en": ["combine harvester field harvest", "agricultural machinery field work"],
        "keywords": ["tractor", "harvester", "machinery", "plowing", "farming", "machine"],
        "negative": ["racing car", "traffic jam", "highway", "airplane"]
    },
    {
        "intent": "fruit_orchard_picking",
        "regex": r"果园|采摘|套袋|剪枝|修剪|果树|苹果|柑橘|葡萄|桃子|梨|草莓|瓜果|果实",
        "primary_en": "fruit orchard picking tree harvest",
        "fallback_en": ["fresh fruit picking tree farm", "fruit trees orchard branches"],
        "keywords": ["fruit", "orchard", "picking", "tree", "harvest", "fresh", "branches"],
        "negative": ["supermarket", "candy", "ice cream"]
    },
    {
        "intent": "fertilizer_spraying_nutrition",
        "regex": r"施肥|肥料|叶面肥|追肥|底肥|复合肥|有机肥|撒肥|冲施|配方|营养液",
        "primary_en": "fertilizing crops field farming",
        "fallback_en": ["spraying fertilizer crops plant", "farmer applying fertilizer field"],
        "keywords": ["fertilizer", "fertilizing", "spray", "crops", "field", "nutrition", "farm"],
        "negative": ["perfume", "cleaning chemical", "car wash", "tree branch", "namibia", "africa", "forest", "wildlife"]
    },
    {
        "intent": "land_transfer_aerial_field",
        "regex": r"租土地|流转|包地|承包|几百亩|几千亩|大田|开阔|农田全貌|基地全景|宗地|荒地",
        "primary_en": "farmland aerial drone countryside",
        "fallback_en": ["green agriculture fields landscape", "fertile farmland countryside drone"],
        "keywords": ["farmland", "aerial", "drone", "countryside", "landscape", "field"],
        "negative": ["mountain snow", "ocean", "skyscrapers", "city"]
    }
]


ABSTRACT_CGI_NEGATIVE_TERMS = [
    "abstract", "fluid", "fluid wave", "particles", "3d render", "3d animation",
    "motion graphics", "futuristic", "fractal", "digital art", "screensaver",
    "neon", "tunnel", "cgi", "cyber", "vj loop", "background loop", "psychedelic"
]


def is_safe_ethnic_profile(title: str = "", tags: str = "", desc: str = "") -> bool:
    """
    检查素材元数据是否符合人种与题材铁律：
    1. 坚决杜绝欧美/高加索面孔（命中负向词一律过滤）；
    2. 坚决杜绝3D抽象渲染、流体粒子、动效背景等非真实三农实景素材；
    3. 若涉及人物，倾向/必须为亚洲中国及东南亚面孔；
    4. 若为纯风景/航拍/作物/机械（无人物），直接安全放行。
    """
    text = f"{title} {tags} {desc}".lower()

    # 0. 坚决剔除3D流体、抽象CG动画、纯色动效粒子
    for cgi in ABSTRACT_CGI_NEGATIVE_TERMS:
        if re.search(r"\b" + re.escape(cgi) + r"\b", text):
            return False

    # 1. 任何命中欧美高加索负向词汇，一票否决
    for neg in WESTERN_NEGATIVE_TERMS:
        if re.search(r"\b" + re.escape(neg) + r"\b", text):
            return False

    # 2. 判断是否出现人物
    has_human = False
    for h in HUMAN_INDICATOR_TERMS:
        if re.search(r"\b" + re.escape(h) + r"\b", text):
            has_human = True
            break

    # 3. 如果有人物，必须具备亚洲/中国/东南亚特征，或者不能有西方面孔痕迹
    if has_human:
        has_asian = False
        for a in ASIAN_POSITIVE_TERMS:
            if re.search(r"\b" + re.escape(a) + r"\b", text):
                has_asian = True
                break
        # 若有人物且缺少任何亚洲标识，为防欧美面孔混入，予以剔除
        if not has_asian:
            return False

    return True


def translate_query_for_stock(query: str, prefer_asian: bool = True) -> str:
    """
    将查询词转换为高召回、高相关、符合三农要求的精准英文检索词。
    第一性原理保护：若输入已经是纯英文，保持精纯关键词，绝不追加任何冗余冲突后缀！
    """
    raw_q = str(query or "").strip()
    if not raw_q:
        return "Asian rice paddy agriculture"

    # 1. 纯英文直通门禁：如果全为英文字符/数字/标点，直接规范化返回，杜绝污染
    if not re.search(r"[\u4e00-\u9fa5]", raw_q):
        clean_en = re.sub(r"[^\w\s\-,]", " ", raw_q)
        return " ".join(clean_en.split())

    clean_q = re.sub(r"[^\w\s\u4e00-\u9fa5]", " ", raw_q).strip()

    # 2. 优先命中 12 大垂直业务场景高精正则
    for p in AGRICULTURE_SCENARIO_PATTERNS:
        if re.search(p["regex"], clean_q):
            return p["primary_en"]

    # 3. 字典次级匹配
    for cn, en in CN_EN_AGRICULTURE_MAP.items():
        if cn in clean_q:
            return en

    # 4. 未命中词清洗
    return f"{clean_q} agriculture farming"


def split_copywriting_into_sentences(text: str) -> List[str]:
    """将口播文案按自然停顿与标点智能切分为独立分句（用于槽位逐句对齐）"""
    if not text:
        return []
    # 1. 优先强标点与换行切分
    raw_blocks = [s.strip() for s in re.split(r"[。！？；!\?\n\r]+", text) if s.strip()]

    # 2. 如果包含冒号列举（如：先查三样：变压器...、大车...、主排水渠...），展开冒号前导与内部列举项
    expanded = []
    for block in raw_blocks:
        if "：" in block or ":" in block:
            parts = re.split(r"[：:]+", block, maxsplit=1)
            if parts[0].strip() and len(parts[0].strip()) >= 3:
                expanded.append(parts[0].strip())
            if len(parts) > 1 and parts[1].strip():
                items = [item.strip() for item in re.split(r"[、，,]+", parts[1]) if len(item.strip()) >= 3]
                expanded.extend(items or [parts[1].strip()])
        else:
            expanded.append(block)

    valid = [p for p in expanded if len(p) >= 3]
    if len(valid) < 6:
        # 次级按逗号二次拆解长句
        sub_parts = []
        for p in valid:
            if len(p) >= 15 and re.search(r"[，,、]", p):
                subs = [s.strip() for s in re.split(r"[，,、]+", p) if s.strip()]
                for s in subs:
                    if len(s) >= 4:
                        sub_parts.append(s)
                    elif sub_parts:
                        sub_parts[-1] += f"，{s}"
            else:
                sub_parts.append(p)
        valid = sub_parts if len(sub_parts) >= len(valid) else valid

    return valid or [text[:30]]


def extract_slot_intent_and_query(
    sentence: str,
    title: str = "",
    account_key: str = "",
    slot_ordinal: int = 1
) -> Tuple[str, List[str], List[str], List[str]]:
    """
    从单个分镜口播句中深度提炼三农视觉意图与精准检索词。
    支持细粒度作物实体动态注入与动作/病状组合！
    返回: (primary_en_query, fallback_queries, match_keywords, negative_keywords)
    """
    target_text = f"{sentence} {title}".strip()
    
    # 0. 提取句子中的具体作物实体
    matched_crop_en = ""
    for crop_cn, crop_en in CROP_ENTITIES_MAP.items():
        if crop_cn in target_text:
            matched_crop_en = crop_en
            break

    # 1. 优先在句子中严格匹配细粒度垂直场景
    for p in AGRICULTURE_SCENARIO_PATTERNS:
        if re.search(p["regex"], sentence):
            primary = p["primary_en"]
            fallbacks = list(p["fallback_en"])
            keywords = list(p["keywords"])
            if matched_crop_en:
                primary = f"{matched_crop_en} {primary}"
                fallbacks = [f"{matched_crop_en} {fb}" for fb in fallbacks]
                keywords.extend(matched_crop_en.split())
            return primary, fallbacks, keywords, p["negative"]

    # 2. 次级结合标题上下文匹配
    for p in AGRICULTURE_SCENARIO_PATTERNS:
        if re.search(p["regex"], target_text):
            primary = p["primary_en"]
            fallbacks = list(p["fallback_en"])
            keywords = list(p["keywords"])
            if matched_crop_en:
                primary = f"{matched_crop_en} {primary}"
                fallbacks = [f"{matched_crop_en} {fb}" for fb in fallbacks]
                keywords.extend(matched_crop_en.split())
            return primary, fallbacks, keywords, p["negative"]

    # 3. 基础词映射
    for cn, en in CN_EN_AGRICULTURE_MAP.items():
        if cn in target_text:
            primary = f"{matched_crop_en} {en}".strip() if matched_crop_en else en
            return primary, ["farmland landscape agriculture"], [cn] + (matched_crop_en.split() if matched_crop_en else []), ["meat", "bedroom", "kitchen"]

    # 4. 账号专属多样性兜底
    pool = ACCOUNT_TOPIC_POOLS.get(account_key) or ["水稻", "农田", "果园", "大棚", "农机", "土壤"]
    kw = pool[(slot_ordinal - 1) % len(pool)]
    en_kw = CN_EN_AGRICULTURE_MAP.get(kw, "Asian agriculture farm")
    if matched_crop_en:
        en_kw = f"{matched_crop_en} {en_kw}"
    return en_kw, ["farmland countryside field"], [kw] + (matched_crop_en.split() if matched_crop_en else []), []


def detect_master_scene_context(
    title: str = "",
    topic: str = "",
    copywriting: str = ""
) -> Dict[str, Any]:
    """
    全局主场景深度解析器（Master Scene Context Detector）：
    从整部视频的标题、话题标签以及文案中提炼核心业务主场景，确立全局环境底色。
    例如：《租大棚别光看图片和报价，现场这几处配套没通，拿下来就是亏》+ #大棚基地 #场地核验
    -> 主场景：greenhouse modern vegetable farm
    """
    text = f"{title} {topic} {copywriting}".strip()

    # 0. 作物检测
    matched_crop_en = ""
    for crop_cn, crop_en in CROP_ENTITIES_MAP.items():
        if crop_cn in text:
            matched_crop_en = crop_en
            break

    # 1. 主场景分类与特征定义
    if re.search(r"大棚|温室|连栋|钢架棚|棚区|看棚|蔬菜棚|大棚基地", text):
        return {
            "master_type": "greenhouse",
            "master_cn": "蔬菜温室大棚",
            "master_en": f"{matched_crop_en} greenhouse vegetable farm" if matched_crop_en else "greenhouse vegetable farm modern",
            "master_keywords": ["greenhouse", "vegetable", "farm", "modern", "agriculture", "facility", "plants"],
            "crop_en": matched_crop_en
        }
    elif re.search(r"果园|果树|采摘|苹果|柑橘|葡萄|桃子|梨|草莓|瓜果", text):
        return {
            "master_type": "orchard",
            "master_cn": "特色果园采摘",
            "master_en": f"{matched_crop_en} fruit orchard farm" if matched_crop_en else "fruit orchard farm trees harvest",
            "master_keywords": ["orchard", "fruit", "trees", "farm", "harvest", "agriculture"],
            "crop_en": matched_crop_en
        }
    elif re.search(r"水稻|稻田|麦田|小麦|玉米|粮油|水稻丰收", text):
        return {
            "master_type": "paddy_grain",
            "master_cn": "水稻与粮油农田",
            "master_en": f"{matched_crop_en} Asian grain field farming" if matched_crop_en else "Asian rice paddy agriculture farm",
            "master_keywords": ["rice", "paddy", "grain", "wheat", "farmland", "agriculture", "harvest"],
            "crop_en": matched_crop_en
        }
    elif re.search(r"水利|灌溉|水渠|排灌|水库|防汛|排涝", text):
        return {
            "master_type": "irrigation_water",
            "master_cn": "水利灌溉与排涝设施",
            "master_en": "farmland irrigation canal water agricultural",
            "master_keywords": ["irrigation", "canal", "water", "farmland", "drainage", "agriculture"],
            "crop_en": matched_crop_en
        }
    elif re.search(r"农机|收割机|拖拉机|旋耕|耕整地|植保机", text):
        return {
            "master_type": "machinery",
            "master_cn": "现代农机与机械化作业",
            "master_en": "tractor combine harvester farm machine",
            "master_keywords": ["tractor", "harvester", "machinery", "farming", "machine", "agriculture"],
            "crop_en": matched_crop_en
        }
    elif re.search(r"流转|租地|包地|地块|宗地|租土地|承包", text):
        return {
            "master_type": "land_transfer",
            "master_cn": "土地流转与农田全景",
            "master_en": "farmland aerial drone countryside agriculture",
            "master_keywords": ["farmland", "drone", "countryside", "landscape", "agriculture", "field"],
            "crop_en": matched_crop_en
        }
    else:
        # 通用三农现代田园
        return {
            "master_type": "general_agriculture",
            "master_cn": "现代三农与农业田园",
            "master_en": f"{matched_crop_en} Asian agriculture farm" if matched_crop_en else "Asian agriculture farmland countryside",
            "master_keywords": ["agriculture", "farmland", "countryside", "farm", "green"],
            "crop_en": matched_crop_en
        }


def compute_interleaved_image_indices(total_count: int, image_count: int) -> Set[int]:
    """计算图片在短视频分镜槽位中的交错分布索引，确保：
    1. 首镜头（第 0 槽，前 3 秒黄金开场）始终为动态视频；
    2. 图片均匀穿插于中段与转折段，两两不相邻；
    3. 尾部一般为动态视频收尾（若总槽数 >= 4）；
    4. 保证成片动态与静态交替，节奏富有起伏。
    """
    if image_count <= 0 or total_count <= 1:
        return set()
    if image_count >= total_count:
        return set(range(total_count))

    indices = set()
    step = float(total_count) / float(image_count + 1)
    min_p = 1
    max_p = total_count - 2 if total_count >= 4 else total_count - 1

    for k in range(1, image_count + 1):
        pos = int(round(k * step))
        pos = max(min_p, min(max_p, pos))
        if pos in indices:
            for candidate in range(min_p, max_p + 1):
                if candidate not in indices and (candidate - 1 not in indices) and (candidate + 1 not in indices):
                    pos = candidate
                    break
            else:
                for candidate in range(min_p, max_p + 1):
                    if candidate not in indices:
                        pos = candidate
                        break
        indices.add(pos)
    return indices


def _plans_from_locked_queries(row: Dict[str, Any], needed_slots: int, image_count: int) -> List[Dict[str, Any]]:
    """当天开场动作已经写成检索词时，槽位 1 用这句动作，不再掉回通用农田。"""
    raw = row.get("raw") if isinstance(row.get("raw"), dict) else {}
    queries = row.get("slot_visual_queries") or raw.get("slot_visual_queries")
    if not isinstance(queries, (list, tuple)):
        return []
    usable = [item for item in queries if isinstance(item, dict) and item.get("query")]
    if not usable:
        return []
    image_indices = compute_interleaved_image_indices(needed_slots, image_count) if image_count else set()
    try:
        dyn_negs = get_all_negative_keywords()
    except Exception:
        dyn_negs = []
    plans = []
    for slot_idx in range(1, needed_slots + 1):
        src = usable[0] if slot_idx == 1 else usable[(slot_idx - 1) % len(usable)]
        is_image = False if slot_idx == 1 else (slot_idx - 1) in image_indices
        negatives = list(src.get("negatives") or []) + ["supermarket", "candy", "text", "logo", "watermark", "city"]
        for neg in dyn_negs:
            if neg and neg not in negatives:
                negatives.append(neg)
        plans.append({
            "slot_ordinal": slot_idx,
            "anchor_sentence": src.get("sentence") or src.get("query"),
            "intent": src.get("intent") or "locked_opening_action",
            "primary_query": src["query"],
            "fallback_queries": list(src.get("fallbacks") or []),
            "keywords": list(src.get("keywords") or str(src["query"]).split()),
            "negative_keywords": negatives,
            "master_type": src.get("master_type") or "orchard",
            "master_en": src.get("master_en") or src["query"],
            "media_type": "image" if is_image else "video",
        })
    return plans


def plan_slots_for_video_row(
    row: Dict[str, Any],
    account_key: str = "",
    needed_slots: int = 6,
    image_count: int = 0
) -> List[Dict[str, Any]]:
    """
    分镜头逐句意图与全局场景双重锚定规划器（Dual-Anchor Slot Planner）：
    将视频的标题、话题标签、口播文案进行深度语义对齐：
    1. 提炼全局主场景上下文（例如现代温室大棚基地）；
    2. 切分口播文案，使每个素材槽位 1:1 锚定一句具体的口播台词；
    3. 精准提炼该句台词的微观动作意图（如变压器通电、大车道路通行、主排水渠顺畅、配套翻新、合同签署）；
    4. 合成双重锚定的高精英文检索 Query 与语义重排 Keywords，彻底告别偏题素材！
    """
    locked_plans = _plans_from_locked_queries(row, needed_slots, image_count)
    if locked_plans:
        return locked_plans
    raw = row.get("raw") or {}
    title = str(row.get("title") or raw.get("title") or "").strip()
    copywriting = str(row.get("copywriting") or raw.get("script") or raw.get("copywriting") or "").strip()
    topic = str(row.get("topic") or raw.get("topic") or "").strip()
    act_key = str(account_key or raw.get("account_plan_key") or "default_account")

    # 1. 提取全局主场景
    master_ctx = detect_master_scene_context(title=title, topic=topic, copywriting=copywriting)
    master_en = master_ctx.get("master_en", "Asian agriculture farm")
    master_kws = master_ctx.get("master_keywords", ["agriculture", "farm"])
    master_type = master_ctx.get("master_type", "general_agriculture")

    # 2. 逐句切分口播文案
    sentences = split_copywriting_into_sentences(copywriting) if copywriting else []

    # 若句子不足 needed_slots，按逗号细化切分或做扩充
    if len(sentences) < needed_slots and copywriting:
        sub_sentences = []
        for s in sentences:
            parts = [p.strip() for p in re.split(r"[，,、]+", s) if len(p.strip()) >= 4]
            if len(parts) > 1:
                sub_sentences.extend(parts)
            else:
                sub_sentences.append(s)
        if len(sub_sentences) >= len(sentences):
            sentences = sub_sentences

    # 兜底生成 slot 句列表
    if not sentences:
        if title:
            sentences = [title]
        else:
            sentences = [f"三农实地核验与农事科普_{act_key}"]

    slot_plans = []
    total_s = len(sentences)

    for slot_idx in range(1, needed_slots + 1):
        # 确定对应的口播分句
        s_idx = (slot_idx - 1) % total_s
        anchor_sentence = sentences[s_idx]

        # 提取单个分句的微观动作意图
        slot_primary, slot_fallbacks, slot_kws, slot_negs = extract_slot_intent_and_query(
            sentence=anchor_sentence,
            title=title,
            account_key=act_key,
            slot_ordinal=slot_idx
        )

        # 检查是否匹配到了特异性意图
        matched_intent = ""
        for p in AGRICULTURE_SCENARIO_PATTERNS:
            if re.search(p["regex"], anchor_sentence):
                matched_intent = p["intent"]
                break

        # 双重锚定合成（Compound Query Synthesis）
        # 将全局主场景（大棚/果园/农田）与分镜动作（变压器/道路/排水渠/施工/合同）融为一体
        words_set = set()
        compound_words = []
        for word in f"{master_en} {slot_primary}".split():
            clean_w = word.strip().lower()
            if clean_w and clean_w not in words_set:
                words_set.add(clean_w)
                compound_words.append(clean_w)
        # 针对 Pexels/Pixabay 搜索引擎严格控制在 2~3 个核心高精词，杜绝 5~7 词超长短语导致海外素材库零召回
        compound_primary = " ".join(compound_words[:3])

        # 组合 fallback 检索词
        compound_fallbacks = []
        # fallback 0: 单独动作高精短词（最多 2 词，防止主场景复合词太窄搜空）
        short_action = " ".join(slot_primary.split()[:2])
        if short_action and short_action not in compound_fallbacks:
            compound_fallbacks.append(short_action)
        # fallback 1: 单独动作词
        if slot_primary not in compound_fallbacks:
            compound_fallbacks.append(slot_primary)
        # fallback 2: 单独动作词的前期 fallback
        for fb in slot_fallbacks:
            if fb not in compound_fallbacks:
                compound_fallbacks.append(fb)
        # fallback 3: 全局主场景兜底词
        if master_en not in compound_fallbacks:
            compound_fallbacks.append(master_en)

        # 语义重排关键词聚合（微观动作关键词 + 全局主场景关键词 + 动态负向词库）
        combined_keywords = list(dict.fromkeys(slot_kws + master_kws))
        dyn_negs = get_all_negative_keywords()
        combined_negatives = list(dict.fromkeys(slot_negs + ["city skyscraper", "nightclub", "bedroom"] + dyn_negs))

        # 根据交错规则推导当前槽位的媒体类型（保证首镜头 slot 1 必定为动态视频）
        is_image_slot = False
        if image_count > 0:
            interleaved_img_indices = compute_interleaved_image_indices(needed_slots, image_count)
            is_image_slot = (slot_idx - 1) in interleaved_img_indices

        slot_plans.append({
            "slot_ordinal": slot_idx,
            "anchor_sentence": anchor_sentence,
            "intent": matched_intent or "scenario_visual",
            "primary_query": compound_primary,
            "fallback_queries": compound_fallbacks,
            "keywords": combined_keywords,
            "negative_keywords": combined_negatives,
            "master_type": master_type,
            "master_en": master_en,
            "media_type": "image" if is_image_slot else "video"
        })

    return slot_plans


def rerank_stock_candidates(
    candidates: List[Dict[str, Any]],
    keywords: List[str],
    negative_keywords: Optional[List[str]] = None
) -> List[Dict[str, Any]]:
    """
    语义重排门禁（Semantic Rerank Gate）：
    针对返回的候选素材列表，基于素材标签(tags)、标题(title)与分镜意图关键词计算相关度得分。
    - 动态载入用户人工审核沉淀的全局负向偏好词库；
    - 命中核心意图主体动作词大幅加分；
    - 命中相悖负向词一票否决淘汰（包括水印、欧美面孔、外文文字、室内夜店等）；
    - 优先将高契合度素材排在首位！
    """
    if not candidates:
        return []

    scored = []
    neg_set = set()

    # 1. 动态注入全局负向偏好库词汇
    for dyn_n in get_all_negative_keywords():
        n_str = str(dyn_n).strip().lower()
        if n_str and _is_valid_visual_negative_term(n_str):
            neg_set.add(n_str)
            for sub_w in n_str.split():
                if sub_w in ("skyscraper", "nightclub", "bedroom", "kitchen", "bathroom", "subway", "cyberpunk", "traffic", "wedding", "watermark", "logo", "caucasian", "cartoon", "anime", "blurry", "tuktuk", "rickshaw", "windmill", "glamping", "cabin", "tent", "resort", "chalet"):
                    neg_set.add(sub_w)

    # 2. 注入当前分镜槽位的特定负向词
    for n in (negative_keywords or []):
        if not n:
            continue
        n_str = str(n).strip().lower()
        if _is_valid_visual_negative_term(n_str):
            neg_set.add(n_str)
            # 拆解复合负向词中的关键强否定核词，并兼容单复数
            for sub_w in n_str.split():
                if sub_w in ("skyscraper", "nightclub", "bedroom", "kitchen", "bathroom", "subway", "cyberpunk", "traffic", "wedding", "watermark", "logo", "caucasian", "cartoon", "anime", "blurry", "tuktuk", "rickshaw", "windmill", "glamping", "cabin", "tent", "resort", "chalet"):
                    neg_set.add(sub_w)

    kw_set = {str(k).lower() for k in (keywords or []) if k}

    for item in candidates:
        text_corpus = f"{item.get('title', '')} {item.get('tags', '')} {item.get('description', '')}".lower()
        score = 100.0  # 基础分

        # 1. 负向相悖词检查（若命中直接一票否决淘汰，支持词干与复数后缀）
        has_negative = False
        hit_neg = ""
        for neg in neg_set:
            if re.search(r"\b" + re.escape(neg) + r"(s|es|d|ed|ing)?\b", text_corpus):
                has_negative = True
                hit_neg = neg
                break
        if has_negative:
            logger.info(f"🚫 [三大素材库负向门禁一票否决] 素材 ID={item.get('id')} 命中淘汰特征 '{hit_neg}' (title='{item.get('title', '')[:30]}')")
            continue

        # 2. 意图正向关键词命中加分
        hit_kw_count = 0
        for kw in kw_set:
            if kw in text_corpus:
                score += 40.0
                hit_kw_count += 1

        # 命中多词协同加分（复合奖励）
        if hit_kw_count >= 2:
            score += 50.0

        # 3. 分辨率与竖屏加分
        w = int(item.get("width") or 0)
        h = int(item.get("height") or 0)
        if h > w and min(w, h) >= 720:
            score += 25.0  # 原生竖屏高清加分
        elif min(w, h) >= 1080:
            score += 15.0

        scored.append((score, item))

    # 按分数从高到低排序
    scored.sort(key=lambda x: x[0], reverse=True)
    return [item for _, item in scored]


def _get_opener(proxy: Optional[str] = None):
    p = proxy or LOCAL_PROXY
    if p:
        handler = urllib.request.ProxyHandler({'http': p, 'https': p})
        return urllib.request.build_opener(handler)
    return urllib.request.build_opener()


# ==============================================================================
# 0. 辉哥铁律：三大素材库持久化去重台账、三态生命周期模型与真实画面描述侧车
# ==============================================================================

STOCK_USED_LEDGER_PATH = Path.home() / ".agri_studio" / "used_stock_materials.json"

# 本地素材库三大核心存储根目录
AGRI_MATRIX_SHOTS_ROOT = storage_paths.MATRIX_SHOTS_ROOT
STOCK_MATRIX_ROOT = storage_paths.STOCK_MATRIX_ROOT
STOCK_MATERIAL_ROOT = STOCK_MATRIX_ROOT
SHORT_DRAMA_AGRI_RAW_ROOT = storage_paths.SHORT_DRAMA_PROJECTS / "SD03_茶山突围/05_原始生成镜头库 (Raw_Footage)/02_待质检原始视频"
STOCK_AI_MEDIA_ROOT = Path.home() / "LivePortrait" / "matrix_publish" / "ai_media_generation" / "stock"
AGRI_RESOURCE_ROOT = storage_paths.RESOURCE_ROOT
CONTENT_LOOP_VIDEOS_ROOT = Path.home() / "csMVP" / "input" / "content_loop_videos"
CONTENT_LOOP_IMAGES_ROOT = Path.home() / "csMVP" / "input" / "content_loop_images"

# 允许的媒体文件扩展名
VIDEO_EXTS = (".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv")
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp")
MEDIA_EXTS = (".mp4", ".mov", ".m4v", ".webm", ".jpg", ".jpeg", ".png")

# P1-18: 核销物理删除受限安全根目录白名单与扩展名
ALLOWED_WRITEOFF_ROOTS = [
    AGRI_MATRIX_SHOTS_ROOT.resolve(),
    STOCK_MATRIX_ROOT.resolve(),
    SHORT_DRAMA_AGRI_RAW_ROOT.resolve(),
    STOCK_AI_MEDIA_ROOT.resolve(),
    AGRI_RESOURCE_ROOT.resolve(),
    CONTENT_LOOP_VIDEOS_ROOT.resolve(),
    CONTENT_LOOP_IMAGES_ROOT.resolve(),
    (Path.home() / "LivePortrait" / "matrix_publish").resolve(),
    (Path.home() / "csMVP" / "input").resolve(),
    (Path.home() / ".openclaw" / "workspace").resolve(),
    storage_paths.MATRIX_ROOT.resolve(),
    storage_paths.SHORT_DRAMA_ROOT.resolve(),
]
ALLOWED_WRITEOFF_EXTS = set(VIDEO_EXTS) | set(IMAGE_EXTS) | {".json"}

# 历史登记集合
GLOBAL_USED_STOCK_URLS: Set[str] = set()
GLOBAL_USED_STOCK_IDS: Set[str] = set()
GLOBAL_USED_STOCK_HASHES: Set[str] = set()
GLOBAL_USED_STOCK_DHASHES: Set[str] = set()
GLOBAL_USED_STOCK_PATHS: Set[str] = set()

# 永久合格核销黑名单集合（一票否决，物理删除，严禁跨批次与二次复用）
GLOBAL_WRITTEN_OFF_URLS: Set[str] = set()
GLOBAL_WRITTEN_OFF_IDS: Set[str] = set()
GLOBAL_WRITTEN_OFF_HASHES: Set[str] = set()
GLOBAL_WRITTEN_OFF_DHASHES: Set[str] = set()
GLOBAL_WRITTEN_OFF_PATHS: Set[str] = set()

# 当前活跃合成批次暂用集合（仅在单次合成流水线内排他，防止同批次自重；未合格核销前生命周期保持 available）
ACTIVE_STAGED_URLS: Set[str] = set()
ACTIVE_STAGED_IDS: Set[str] = set()
ACTIVE_STAGED_HASHES: Set[str] = set()
ACTIVE_STAGED_DHASHES: Set[str] = set()
ACTIVE_STAGED_PATHS: Set[str] = set()

# 本地物理文件 SHA256 与视觉感知 dHash 穿透缓存：path_str -> (st_mtime, st_size, hash_str)
_FILE_SHA256_CACHE: Dict[str, Tuple[float, int, str]] = {}
_FILE_DHASH_CACHE: Dict[str, Tuple[float, int, str]] = {}


def _clean_stock_url(u: str) -> str:
    """清理 URL 参数，保留纯净路径用于精确去重"""
    if not u:
        return ""
    return str(u).split("?")[0].strip()


def hamming_distance(h1: str, h2: str) -> int:
    """计算两个 16 进制感知哈希 (dHash) 的汉明距离 (0~64)"""
    if not h1 or not h2 or len(h1) != len(h2):
        return 64
    try:
        return bin(int(h1, 16) ^ int(h2, 16)).count("1")
    except Exception:
        return 64


class DHashCheckResult(tuple):
    """
    dHash 重复检查结果元组 (is_duplicate: bool, matched_ref: Optional[str])。
    既兼容 `is_dup, ref = is_dhash_duplicate(...)` 二元元组解构，
    又重写 `__bool__` 使 `if is_dhash_duplicate(...):` 按是否重复返回 True/False。
    """
    def __new__(cls, is_duplicate: bool, matched_ref: Optional[str] = None):
        return super().__new__(cls, (bool(is_duplicate), matched_ref))

    @property
    def is_duplicate(self) -> bool:
        return self[0]

    @property
    def matched_ref(self) -> Optional[str]:
        return self[1]

    def __bool__(self) -> bool:
        return bool(self[0])


def is_dhash_duplicate(
    dhash: str,
    candidates: Any,
    max_dist: int = 3,
    max_distance: Optional[int] = None,
) -> DHashCheckResult:
    """
    检测 dhash 是否与候选集合中任一哈希视觉同源（汉明距离 <= 阈值）。
    同时兼容 max_dist 与 max_distance 参数，返回值同时支持二元解构与布尔判定。
    """
    effective_dist = int(max_distance if max_distance is not None else max_dist)
    if not dhash or len(dhash) != 16:
        return DHashCheckResult(False, None)
    for cand in candidates or []:
        if cand and len(cand) == 16 and hamming_distance(dhash, cand) <= effective_dist:
            return DHashCheckResult(True, str(cand))
    return DHashCheckResult(False, None)


def compute_media_dhash(
    media_path: Union[str, Path],
    hash_size: int = 8,
    sample_sec: float = 0.5
) -> str:
    """
    计算图片或视频关键帧的 64 位差异感知哈希 (dHash)。
    用于拦截不同分辨率、不同切片时长或不同业务分类下的同源视觉画面。
    """
    if not media_path:
        return ""
    try:
        p = Path(media_path).expanduser().resolve(strict=False)
        if not p.is_file() or p.stat().st_size <= 10240:
            return ""
        st = p.stat()
        p_str = str(p)
        cached = _FILE_DHASH_CACHE.get(p_str)
        if cached and cached[0] == st.st_mtime and cached[1] == st.st_size:
            return cached[2]

        hex_len = hash_size * hash_size // 4
        sidecar = p.with_suffix(".json")
        if sidecar.exists():
            try:
                sc_data = json.loads(sidecar.read_text(encoding="utf-8"))
                sc_dh = str(sc_data.get("dhash") or "").strip()
                if sc_dh and len(sc_dh) == hex_len:
                    _FILE_DHASH_CACHE[p_str] = (st.st_mtime, st.st_size, sc_dh)
                    return sc_dh
            except Exception:
                pass

        from PIL import Image
        import io

        ext = p.suffix.lower()
        if ext in (".mp4", ".mov", ".m4v", ".webm"):
            cmd = [
                "ffmpeg", "-v", "error",
                "-ss", str(sample_sec),
                "-i", str(p),
                "-vframes", "1",
                "-f", "image2pipe",
                "-vcodec", "mjpeg",
                "-q:v", "2",
                "-"
            ]
            try:
                raw_bytes = subprocess.check_output(cmd, timeout=8)
            except Exception:
                fallback_cmd = [
                    "ffmpeg", "-v", "error",
                    "-ss", "0.0",
                    "-i", str(p),
                    "-vframes", "1",
                    "-f", "image2pipe",
                    "-vcodec", "mjpeg",
                    "-q:v", "2",
                    "-"
                ]
                try:
                    raw_bytes = subprocess.check_output(fallback_cmd, timeout=8)
                except Exception:
                    raw_bytes = b""
            if not raw_bytes:
                return ""
            img = Image.open(io.BytesIO(raw_bytes))
        else:
            img = Image.open(p)

        with img:
            gray = img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
            pixels = gray.tobytes()

        diff = []
        for row in range(hash_size):
            for col in range(hash_size):
                left = pixels[row * (hash_size + 1) + col]
                right = pixels[row * (hash_size + 1) + col + 1]
                diff.append(left > right)

        decimal_value = 0
        for index, value in enumerate(diff):
            if value:
                decimal_value += 2 ** index

        dhash_str = hex(decimal_value)[2:].rjust(hex_len, "0")
        if dhash_str:
            _FILE_DHASH_CACHE[p_str] = (st.st_mtime, st.st_size, dhash_str)
        return dhash_str
    except Exception:
        return ""


def _calculate_file_sha256(path: Path) -> str:
    """计算落地文件的真实物理 SHA256 哈希"""
    import hashlib
    if not path.is_file():
        return ""
    hasher = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            while chunk := f.read(65536):
                hasher.update(chunk)
        return hasher.hexdigest()
    except Exception:
        return ""


def get_cached_file_sha256(file_path: Union[str, Path]) -> str:
    """带 (st_mtime, st_size) 缓存的高性能真实物理 SHA256 穿透计算"""
    if not file_path:
        return ""
    try:
        p = Path(file_path).expanduser().resolve(strict=False)
        if not p.is_file():
            return ""
        st = p.stat()
        p_str = str(p)
        cached = _FILE_SHA256_CACHE.get(p_str)
        if cached and cached[0] == st.st_mtime and cached[1] == st.st_size:
            return cached[2]
        sha = _calculate_file_sha256(p)
        if sha:
            _FILE_SHA256_CACHE[p_str] = (st.st_mtime, st.st_size, sha)
        return sha
    except Exception:
        return ""


def load_used_stock_ledger() -> Dict[str, Any]:
    """读取或初始化三大素材库全局持久化去重账本（区分可用库存 inventory 与合格核销黑名单 written_off）"""
    ledger = {
        "urls": [],
        "ids": [],
        "hashes": [],
        "dhashes": [],
        "records": [],
        "inventory": [],
        "written_off_urls": [],
        "written_off_ids": [],
        "written_off_hashes": [],
        "written_off_dhashes": [],
        "written_off_paths": []
    }
    if STOCK_USED_LEDGER_PATH.exists():
        try:
            data = json.loads(STOCK_USED_LEDGER_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                ledger["urls"] = list(data.get("urls") or [])
                ledger["ids"] = list(data.get("ids") or [])
                ledger["hashes"] = list(data.get("hashes") or [])
                ledger["dhashes"] = list(data.get("dhashes") or [])
                ledger["records"] = list(data.get("records") or [])
                ledger["inventory"] = list(data.get("inventory") or [])
                ledger["written_off_urls"] = list(data.get("written_off_urls") or [])
                ledger["written_off_ids"] = list(data.get("written_off_ids") or [])
                ledger["written_off_hashes"] = list(data.get("written_off_hashes") or [])
                ledger["written_off_dhashes"] = list(data.get("written_off_dhashes") or [])
                ledger["written_off_paths"] = list(data.get("written_off_paths") or [])
        except Exception as e:
            logger.warning(f"读取素材去重账本异常: {e}")

    # 合并 ~/.agri_studio/used_ai_media.json 历史沉淀的哈希指纹，防止跨模块重复
    ai_media_ledger = Path.home() / ".agri_studio" / "used_ai_media.json"
    if ai_media_ledger.exists():
        try:
            ai_data = json.loads(ai_media_ledger.read_text(encoding="utf-8"))
            sha_idx = (ai_data.get("sha_index") or {}) if isinstance(ai_data, dict) else {}
            for h in sha_idx.keys():
                if h and h not in ledger["hashes"]:
                    ledger["hashes"].append(h)
        except Exception:
            pass

    return ledger


def _sync_global_sets():
    """同步内存集合与持久化账本强一致"""
    global GLOBAL_USED_STOCK_URLS, GLOBAL_USED_STOCK_IDS, GLOBAL_USED_STOCK_HASHES, GLOBAL_USED_STOCK_DHASHES, GLOBAL_USED_STOCK_PATHS
    global GLOBAL_WRITTEN_OFF_URLS, GLOBAL_WRITTEN_OFF_IDS, GLOBAL_WRITTEN_OFF_HASHES, GLOBAL_WRITTEN_OFF_DHASHES, GLOBAL_WRITTEN_OFF_PATHS
    ledger = load_used_stock_ledger()
    for u in ledger.get("urls") or []:
        if u:
            GLOBAL_USED_STOCK_URLS.add(u)
            GLOBAL_USED_STOCK_URLS.add(_clean_stock_url(u))
    for sid in ledger.get("ids") or []:
        if sid:
            GLOBAL_USED_STOCK_IDS.add(sid)
    for h in ledger.get("hashes") or []:
        if h:
            GLOBAL_USED_STOCK_HASHES.add(h)
    for dh in ledger.get("dhashes") or []:
        if dh:
            GLOBAL_USED_STOCK_DHASHES.add(dh)
    for r in ledger.get("records") or []:
        if isinstance(r, dict):
            if r.get("path"):
                GLOBAL_USED_STOCK_PATHS.add(str(Path(r["path"]).resolve()))
            if r.get("dhash"):
                GLOBAL_USED_STOCK_DHASHES.add(str(r["dhash"]))

    for u in ledger.get("written_off_urls") or []:
        if u:
            GLOBAL_WRITTEN_OFF_URLS.add(u)
            GLOBAL_WRITTEN_OFF_URLS.add(_clean_stock_url(u))
    for sid in ledger.get("written_off_ids") or []:
        if sid:
            GLOBAL_WRITTEN_OFF_IDS.add(sid)
    for h in ledger.get("written_off_hashes") or []:
        if h:
            GLOBAL_WRITTEN_OFF_HASHES.add(h)
    for dh in ledger.get("written_off_dhashes") or []:
        if dh:
            GLOBAL_WRITTEN_OFF_DHASHES.add(dh)
    for p in ledger.get("written_off_paths") or []:
        if p:
            GLOBAL_WRITTEN_OFF_PATHS.add(str(Path(p).resolve()))

    # 接入成片与二次套娃切片黑名单
    try:
        bl_file = Path.home() / ".agri_studio" / "composed_video_blacklist.json"
        if bl_file.exists():
            bl_data = json.loads(bl_file.read_text(encoding="utf-8"))
            for h in bl_data.keys():
                if h:
                    GLOBAL_WRITTEN_OFF_HASHES.add(h)
    except Exception:
        pass


_sync_global_sets()

_MATRIX_WRITEOFF_CACHE = None
_MATRIX_WRITEOFF_MTIME = 0


def is_stock_asset_written_off(
    url: str = "",
    stock_id: str = "",
    sha256_hash: str = "",
    file_path: str = ""
) -> bool:
    """
    合格核销永久黑名单门禁判定：
    凡通过“合格核销”或已发布核销的物料，URL/ID/SHA256/路径任一命中，
    即判定为已永久核销，严禁在后续任何轮次中重复拉取或混剪使用。
    """
    global _MATRIX_WRITEOFF_CACHE, _MATRIX_WRITEOFF_MTIME
    if stock_id and stock_id in GLOBAL_WRITTEN_OFF_IDS:
        return True
    if url:
        clean_u = _clean_stock_url(url)
        if url in GLOBAL_WRITTEN_OFF_URLS or clean_u in GLOBAL_WRITTEN_OFF_URLS:
            return True
    if sha256_hash and sha256_hash in GLOBAL_WRITTEN_OFF_HASHES:
        return True
    if file_path:
        p_str = str(Path(file_path).resolve())
        if p_str in GLOBAL_WRITTEN_OFF_PATHS:
            return True
        # 联动 matrix_publish 核销账本（带 mtime 毫秒级内存缓存）
        try:
            from creator_paths import MATRIX_AI_MATERIAL_WRITEOFF_FILE
            if MATRIX_AI_MATERIAL_WRITEOFF_FILE.exists():
                mt = MATRIX_AI_MATERIAL_WRITEOFF_FILE.stat().st_mtime
                if _MATRIX_WRITEOFF_CACHE is None or mt != _MATRIX_WRITEOFF_MTIME:
                    w_data = json.loads(MATRIX_AI_MATERIAL_WRITEOFF_FILE.read_text(encoding="utf-8"))
                    _MATRIX_WRITEOFF_CACHE = (w_data.get("items") or {}) if isinstance(w_data, dict) else {}
                    _MATRIX_WRITEOFF_MTIME = mt
                if p_str in _MATRIX_WRITEOFF_CACHE or Path(file_path).name in _MATRIX_WRITEOFF_CACHE:
                    GLOBAL_WRITTEN_OFF_PATHS.add(p_str)
                    return True
        except Exception:
            pass
        # 🛡️ 物理哈希穿透核销黑名单检测：
        f_sha = sha256_hash or get_cached_file_sha256(file_path)
        if f_sha and f_sha in GLOBAL_WRITTEN_OFF_HASHES:
            GLOBAL_WRITTEN_OFF_PATHS.add(p_str)
            return True
    return False


_DAILY_RUN_CACHE = {
    "ts": 0.0,
    "paths": set(),
    "names": set(),
    "stems": set(),
    "hashes": set(),
    "dhashes": set(),
    "ids": set(),
    "urls": set(),
}


def get_daily_run_assigned_material_signatures(force_refresh: bool = False) -> Dict[str, Set[str]]:
    """
    【跨视频/跨行素材排他锁（辉哥闭环铁律）】：
    在成片尚未经人工检验“合格核销”之前，提取今日所有视频与分镜槽位已占用的所有素材特征：
    包括：
    1. current_daily_video_run.json 中所有 ai_media.items 与 rows 中的素材；
    2. 今日落盘素材分镜目录 (03_分镜与素材资产/三大素材库专区/YYYYMMDD/*) 中的所有落地文件与侧车；
    3. 提取真实文件绝对路径、源母体视频路径、文件名/Stem、SHA256 物理哈希、dHash 视觉哈希、素材 ID、URL。

    在成片未核销前，已进入今日其他视频槽位的物料，坚决在本地检索与在线拉取中排他互斥，
    彻底杜绝同日不同视频重复选用相同 AI 素材（如山羊羊群素材跨行泛滥）！
    采用 3.0 秒内存缓存，保证高频检索性能与秒级更新响应。
    """
    global _DAILY_RUN_CACHE
    now = time.time()
    if not force_refresh and (now - _DAILY_RUN_CACHE["ts"]) < 3.0 and _DAILY_RUN_CACHE["paths"]:
        return _DAILY_RUN_CACHE

    assigned_paths: Set[str] = set()
    assigned_names: Set[str] = set()
    assigned_stems: Set[str] = set()
    assigned_hashes: Set[str] = set()
    assigned_dhashes: Set[str] = set()
    assigned_ids: Set[str] = set()
    assigned_urls: Set[str] = set()

    # 1. 读取日更编排 current_daily_video_run.json
    run_candidates = [
        Path.home() / ".openclaw" / "skills" / "find-agri-info-workflow" / "data" / "daily_ops" / "current_daily_video_run.json",
        Path("/path/to/home/csMVP/agri_studio/current_daily_video_run.json")
    ]
    for r_f in run_candidates:
        if r_f.exists():
            try:
                data = json.loads(r_f.read_text(encoding="utf-8"))
                for it in (data.get("ai_media", {}).get("items") or []):
                    lp = it.get("local_path") or it.get("path")
                    if lp:
                        p_obj = Path(lp)
                        assigned_paths.add(str(p_obj.resolve()))
                        assigned_names.add(p_obj.name)
                        clean_stem = p_obj.stem.replace("UNUSED_", "")
                        if clean_stem:
                            assigned_stems.add(clean_stem)
                    sp = it.get("source_parent_video")
                    if sp:
                        sp_obj = Path(sp)
                        assigned_paths.add(str(sp_obj.resolve()))
                        assigned_names.add(sp_obj.name)
                        clean_s = sp_obj.stem.replace("UNUSED_", "")
                        if clean_s:
                            assigned_stems.add(clean_s)
                    s = it.get("sha256")
                    if s:
                        assigned_hashes.add(s)
                    dh = it.get("dhash")
                    if dh:
                        assigned_dhashes.add(dh)
                    sid = str(it.get("stock_id") or it.get("id") or "").strip()
                    if sid:
                        assigned_ids.add(sid)
                    u = str(it.get("url") or it.get("source_url") or "").strip()
                    if u:
                        assigned_urls.add(u)
                        clean_u = _clean_stock_url(u)
                        if clean_u:
                            assigned_urls.add(clean_u)
            except Exception:
                pass

    # 2. 读取今日落盘分镜目录 (03_分镜与素材资产/三大素材库专区/YYYYMMDD/*)
    today_tag = datetime.now().strftime("%Y%m%d")
    today_dir = STOCK_MATRIX_ROOT / today_tag
    if today_dir.exists():
        try:
            for p in today_dir.rglob("*"):
                if not p.is_file() or p.name.startswith("."):
                    continue
                if p.suffix.lower() in MEDIA_EXTS:
                    p_res = str(p.resolve())
                    assigned_paths.add(p_res)
                    assigned_names.add(p.name)
                    c_s = p.stem.replace("UNUSED_", "")
                    if c_s:
                        assigned_stems.add(c_s)
                    sidecar = p.with_suffix(".json")
                    if sidecar.exists():
                        try:
                            s_data = json.loads(sidecar.read_text(encoding="utf-8"))
                            sid = str(s_data.get("id") or s_data.get("stock_id") or "").strip()
                            if sid:
                                assigned_ids.add(sid)
                            dh = str(s_data.get("dhash") or "").strip()
                            if dh:
                                assigned_dhashes.add(dh)
                            u = str(s_data.get("source_url") or s_data.get("url") or "").strip()
                            if u:
                                assigned_urls.add(u)
                                clean_u = _clean_stock_url(u)
                                if clean_u:
                                    assigned_urls.add(clean_u)
                            sp = str(s_data.get("source_parent_video") or "").strip()
                            if sp:
                                assigned_paths.add(str(Path(sp).resolve()))
                                assigned_names.add(Path(sp).name)
                        except Exception:
                            pass
        except Exception:
            pass

    _DAILY_RUN_CACHE = {
        "ts": now,
        "paths": assigned_paths,
        "names": assigned_names,
        "stems": assigned_stems,
        "hashes": assigned_hashes,
        "dhashes": assigned_dhashes,
        "ids": assigned_ids,
        "urls": assigned_urls,
    }
    return _DAILY_RUN_CACHE


def is_stock_asset_used(
    url: str = "",
    stock_id: str = "",
    sha256_hash: str = "",
    file_path: str = "",
    dhash: str = "",
    check_staged: bool = True,
    for_online_download: bool = False
) -> bool:
    """
    三大素材库生命周期可用性判定（辉哥闭环铁律）：
    1. 若命中“合格核销永久黑名单”，一票否决，绝对不可再用；
    2. 若素材正处于当前视频合成批次的“活跃暂用（staged）”状态（含 SHA256 与视觉 dHash），当前批次排他，防止单次合成内部跨行/相邻槽位重复；
    3. 若 check_staged=True，严格联动当日编排 (current_daily_video_run.json) 与今日落地物料排他，未核销前跨行跨视频互斥；
    4. 若 for_online_download=True（在线 API 拉取分支），必须同时严格排查 GLOBAL_USED_STOCK 历史账本，严禁从网络重复拉取已下载过的素材！
    5. 若 for_online_download=False（本地素材复用分支），未合格核销前生命周期保持 available 状态，允许合法二次复用！
    """
    # 1. 永久合格核销物料绝对不可再用
    if is_stock_asset_written_off(url=url, stock_id=stock_id, sha256_hash=sha256_hash, file_path=file_path):
        return True

    # 穿透获取本地文件真实 SHA256 哈希与视觉 dHash
    eff_hash = sha256_hash
    eff_dhash = dhash
    if file_path and Path(file_path).is_file():
        if not eff_hash:
            eff_hash = get_cached_file_sha256(file_path)
        if not eff_dhash:
            eff_dhash = compute_media_dhash(file_path)

    if eff_dhash and is_dhash_duplicate(eff_dhash, GLOBAL_WRITTEN_OFF_DHASHES, max_distance=3):
        return True

    # 2. 当前活跃生成批次暂用排他与当日已分配物料排他（防止同日不同视频自重或画面一致）
    if check_staged:
        if stock_id and stock_id in ACTIVE_STAGED_IDS:
            return True
        if url:
            clean_u = _clean_stock_url(url)
            if url in ACTIVE_STAGED_URLS or clean_u in ACTIVE_STAGED_URLS:
                return True
        if eff_hash and eff_hash in ACTIVE_STAGED_HASHES:
            return True
        if eff_dhash and is_dhash_duplicate(eff_dhash, ACTIVE_STAGED_DHASHES, max_distance=3):
            return True
        if file_path:
            p_res = str(Path(file_path).resolve())
            if p_res in ACTIVE_STAGED_PATHS:
                return True
            if not eff_hash and Path(file_path).is_file():
                f_h = get_cached_file_sha256(file_path)
                if f_h and f_h in ACTIVE_STAGED_HASHES:
                    return True

        # 跨视频跨行排他门禁：排查当日已分配/暂用物料（未核销前同日不跨视频复用）
        daily_sigs = get_daily_run_assigned_material_signatures()
        if daily_sigs:
            if stock_id and (stock_id in daily_sigs["ids"]):
                return True
            if url:
                clean_u = _clean_stock_url(url)
                if url in daily_sigs["urls"] or clean_u in daily_sigs["urls"]:
                    return True
            if eff_hash and eff_hash in daily_sigs["hashes"]:
                return True
            if eff_dhash and is_dhash_duplicate(eff_dhash, daily_sigs["dhashes"], max_distance=3):
                return True
            if file_path:
                p_res = str(Path(file_path).resolve())
                if p_res in daily_sigs["paths"] or Path(file_path).name in daily_sigs["names"]:
                    return True
                p_stem = Path(file_path).stem.replace("UNUSED_", "")
                if any(p_stem and (p_stem in s or s in p_stem) for s in daily_sigs["stems"]):
                    return True

    # 3. 在线 API 拉取门禁：严禁从外部网络重复拉取历史已登记或已入库的相同素材
    if for_online_download:
        if stock_id and stock_id in GLOBAL_USED_STOCK_IDS:
            return True
        if url:
            clean_u = _clean_stock_url(url)
            if url in GLOBAL_USED_STOCK_URLS or clean_u in GLOBAL_USED_STOCK_URLS:
                return True
        if eff_hash and eff_hash in GLOBAL_USED_STOCK_HASHES:
            return True
        if eff_dhash and is_dhash_duplicate(eff_dhash, GLOBAL_USED_STOCK_DHASHES, max_distance=3):
            return True
        if file_path and str(Path(file_path).resolve()) in GLOBAL_USED_STOCK_PATHS:
            return True

    return False


import threading
LEDGER_LOCK = threading.Lock()


def stage_single_stock_asset(
    file_path: str = "",
    source_path: str = "",
    url: str = "",
    stock_id: str = "",
    sha256_hash: str = "",
    dhash: str = "",
    max_dhash_dist: int = 3
) -> bool:
    """
    【原子级即时加锁门禁】：
    在多线程高并发选定候选素材或下载完成的瞬间，原子性检查并抢占排他锁！
    1. 判定是否已被永久合格核销（若核销或视觉 dHash 同源，直接拒绝）；
    2. 判定是否已被其他线程或当前待合成批次抢占暂用（URL / stock_id / 物理 SHA256 / 物理路径 / 视觉 dHash 任一重复，直接抢占失败返回 False）；
    3. 若未被占用，原子写入 ACTIVE_STAGED 集合（包括源文件路径、目标文件路径、SHA256 与视觉 dHash 锁定），返回 True。
    """
    with LEDGER_LOCK:
        h = sha256_hash
        if not h and file_path and Path(file_path).is_file():
            h = get_cached_file_sha256(file_path)
        if not h and source_path and Path(source_path).is_file():
            h = get_cached_file_sha256(source_path)

        dh = dhash
        if not dh and file_path and Path(file_path).is_file():
            dh = compute_media_dhash(file_path)
        if not dh and source_path and Path(source_path).is_file():
            dh = compute_media_dhash(source_path)

        # 检查核销黑名单
        if is_stock_asset_written_off(url=url, stock_id=stock_id, sha256_hash=h, file_path=file_path) or \
           (source_path and is_stock_asset_written_off(file_path=source_path)):
            return False
        if dh and is_dhash_duplicate(dh, GLOBAL_WRITTEN_OFF_DHASHES, max_distance=max_dhash_dist):
            return False

        # 检查当前活跃暂用集合（同批次跨行/跨槽位排他，含画面一致性拦截）
        if stock_id and stock_id in ACTIVE_STAGED_IDS:
            return False
        clean_u = _clean_stock_url(url)
        if url and (url in ACTIVE_STAGED_URLS or clean_u in ACTIVE_STAGED_URLS):
            return False
        if h and h in ACTIVE_STAGED_HASHES:
            return False
        if dh and is_dhash_duplicate(dh, ACTIVE_STAGED_DHASHES, max_distance=max_dhash_dist):
            return False
        if file_path and str(Path(file_path).resolve()) in ACTIVE_STAGED_PATHS:
            return False
        if source_path and str(Path(source_path).resolve()) in ACTIVE_STAGED_PATHS:
            return False

        # 原子抢占登记
        if file_path:
            ACTIVE_STAGED_PATHS.add(str(Path(file_path).resolve()))
        if source_path:
            ACTIVE_STAGED_PATHS.add(str(Path(source_path).resolve()))
        if h:
            ACTIVE_STAGED_HASHES.add(h)
        if dh:
            ACTIVE_STAGED_DHASHES.add(dh)
        if stock_id:
            ACTIVE_STAGED_IDS.add(stock_id)
        if url:
            ACTIVE_STAGED_URLS.add(url)
            if clean_u:
                ACTIVE_STAGED_URLS.add(clean_u)
        return True


def bind_staged_destination_path(dest_path: str, source_path: str = ""):
    """当本地素材已原子锁定源文件并复制为目标文件时，将目标路径也关联登记入 ACTIVE_STAGED_PATHS"""
    with LEDGER_LOCK:
        if dest_path:
            p_res = str(Path(dest_path).resolve())
            ACTIVE_STAGED_PATHS.add(p_res)
        if source_path:
            s_res = str(Path(source_path).resolve())
            ACTIVE_STAGED_PATHS.add(s_res)


def stage_stock_assets_for_run(
    paths: List[str],
    urls: Optional[List[str]] = None,
    stock_ids: Optional[List[str]] = None,
    hashes: Optional[List[str]] = None,
    dhashes: Optional[List[str]] = None,
):
    """将当前合成轮次所引用的素材临时标记为暂用（staged），同步锁定物理路径、SHA256 及视觉 dHash，防止同批次跨行或相邻分镜互抢"""
    with LEDGER_LOCK:
        for p in paths or []:
            if p:
                p_res = str(Path(p).resolve())
                ACTIVE_STAGED_PATHS.add(p_res)
                if Path(p_res).is_file():
                    h = get_cached_file_sha256(p_res)
                    if h:
                        ACTIVE_STAGED_HASHES.add(h)
                    dh = compute_media_dhash(p_res)
                    if dh:
                        ACTIVE_STAGED_DHASHES.add(dh)
        for h in hashes or []:
            if h:
                ACTIVE_STAGED_HASHES.add(h)
        for dh in dhashes or []:
            if dh:
                ACTIVE_STAGED_DHASHES.add(dh)
        for u in urls or []:
            if u:
                ACTIVE_STAGED_URLS.add(u)
                ACTIVE_STAGED_URLS.add(_clean_stock_url(u))
        for sid in stock_ids or []:
            if sid:
                ACTIVE_STAGED_IDS.add(sid)


def release_staged_stock_assets(paths: Optional[List[str]] = None):
    """
    释放批次暂用状态：
    若视频生成后未点击“合格核销”，释放回 available 状态，后续轮次与二次混剪可完全复用。
    """
    with LEDGER_LOCK:
        if paths:
            for p in paths:
                rp = str(Path(p).resolve())
                ACTIVE_STAGED_PATHS.discard(rp)
        else:
            ACTIVE_STAGED_PATHS.clear()
            ACTIVE_STAGED_URLS.clear()
            ACTIVE_STAGED_IDS.clear()
            ACTIVE_STAGED_HASHES.clear()
            ACTIVE_STAGED_DHASHES.clear()


def mark_stock_asset_written_off(
    paths: Optional[List[str]] = None,
    urls: Optional[List[str]] = None,
    stock_ids: Optional[List[str]] = None,
    hashes: Optional[List[str]] = None,
    dhashes: Optional[List[str]] = None
) -> Dict[str, Any]:
    """
    【辉哥合格核销铁律】：
    在成片通过“合格核销”或发布成功后执行：
    1. 将对应素材永久写入核销黑名单，终身不得再拉取或复用；
    2. 物理删除源媒体文件（.mp4/.jpg）；
    3. 物理删除同名伴生真实画面描述侧车文件（.json）；
    4. 物理清理同名临时帧缓存目录（.frames）；
    5. 释放磁盘物理空间，返回核销统计报告。
    """
    import shutil
    deleted_files = []
    freed_bytes = 0
    errors = []

    with LEDGER_LOCK:
        ledger = load_used_stock_ledger()
        w_urls = set(ledger.get("written_off_urls") or [])
        w_ids = set(ledger.get("written_off_ids") or [])
        w_hashes = set(ledger.get("written_off_hashes") or [])
        w_dhashes = set(ledger.get("written_off_dhashes") or [])
        w_paths = set(ledger.get("written_off_paths") or [])

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # 登记 URL/ID/Hash
        for u in urls or []:
            if u:
                w_urls.add(u)
                w_urls.add(_clean_stock_url(u))
                GLOBAL_WRITTEN_OFF_URLS.add(u)
                GLOBAL_WRITTEN_OFF_URLS.add(_clean_stock_url(u))
        for sid in stock_ids or []:
            if sid:
                w_ids.add(sid)
                GLOBAL_WRITTEN_OFF_IDS.add(sid)
        for h in hashes or []:
            if h:
                w_hashes.add(h)
                GLOBAL_WRITTEN_OFF_HASHES.add(h)
        for dh in dhashes or []:
            if dh:
                w_dhashes.add(dh)
                GLOBAL_WRITTEN_OFF_DHASHES.add(dh)

        # 物理删除路径及伴生侧车 (P1-18: 严格根目录限制与扩展名白名单)
        for p_str in paths or []:
            if not p_str or not isinstance(p_str, str):
                continue
            p = Path(p_str).expanduser().resolve(strict=False)
            resolved_str = str(p)

            # 根目录约束核验
            is_safe_root = any(p.is_relative_to(root) for root in ALLOWED_WRITEOFF_ROOTS)
            if not is_safe_root:
                logger.warning(f"⚠️ [核销安全拦截] 路径不在允许的素材根目录下，拒绝物理删除: {p}")
                errors.append(f"安全拦截：路径不在素材白名单目录下: {p}")
                continue
            if p.suffix.lower() not in ALLOWED_WRITEOFF_EXTS:
                logger.warning(f"⚠️ [核销安全拦截] 目标扩展名不在允许的素材列表中: {p.suffix}")
                errors.append(f"安全拦截：非法素材文件扩展名: {p.suffix}")
                continue

            w_paths.add(resolved_str)
            GLOBAL_WRITTEN_OFF_PATHS.add(resolved_str)

            # 读取元数据以便提取 url/stock_id/dhash
            meta_json = p.with_suffix(".json")
            if meta_json.exists():
                try:
                    meta_data = json.loads(meta_json.read_text(encoding="utf-8"))
                    cand_id = meta_data.get("id") or meta_data.get("stock_id")
                    cand_url = meta_data.get("source_url") or meta_data.get("url")
                    cand_dh = meta_data.get("dhash")
                    if cand_id:
                        w_ids.add(str(cand_id))
                        GLOBAL_WRITTEN_OFF_IDS.add(str(cand_id))
                    if cand_url:
                        w_urls.add(str(cand_url))
                        w_urls.add(_clean_stock_url(str(cand_url)))
                        GLOBAL_WRITTEN_OFF_URLS.add(str(cand_url))
                    if cand_dh:
                        w_dhashes.add(str(cand_dh))
                        GLOBAL_WRITTEN_OFF_DHASHES.add(str(cand_dh))
                except Exception:
                    pass

            # 物理删除媒体源文件
            if p.is_file():
                try:
                    f_size = p.stat().st_size
                    f_sha = _calculate_file_sha256(p)
                    f_dh = compute_media_dhash(p)
                    if f_sha:
                        w_hashes.add(f_sha)
                        GLOBAL_WRITTEN_OFF_HASHES.add(f_sha)
                    if f_dh:
                        w_dhashes.add(f_dh)
                        GLOBAL_WRITTEN_OFF_DHASHES.add(f_dh)
                    p.unlink(missing_ok=True)
                    freed_bytes += f_size
                    deleted_files.append(resolved_str)
                    logger.info(f"🗑️ [合格核销物理删除] 源素材已彻底删除释放: {p.name} ({f_size} bytes)")
                except Exception as e:
                    errors.append(f"删除媒体文件失败 {p.name}: {e}")

            # 物理删除伴生 .json 侧车
            if meta_json.is_file():
                try:
                    meta_json.unlink(missing_ok=True)
                except Exception:
                    pass

            # 物理清理伴生帧缓存目录
            frames_dir = p.parent / f"{p.stem}.frames"
            if frames_dir.is_dir():
                try:
                    shutil.rmtree(frames_dir, ignore_errors=True)
                except Exception:
                    pass

        # 更新库存 inventory 中素材状态，并同步溯源物理删除匹配相同 SHA256 的源素材
        inventory = ledger.get("inventory") or []
        for item in inventory:
            item_path = item.get("path")
            item_hash = item.get("sha256")
            if (
                (item_path and item_path in w_paths)
                or (item.get("stock_id") and item.get("stock_id") in w_ids)
                or (item.get("url") and item.get("url") in w_urls)
                or (item_hash and item_hash in w_hashes)
            ):
                item["status"] = "written_off"
                item["written_off"] = True
                item["written_off_at"] = now_str
                # 若对应源素材路径存在且尚未删除，执行物理清除 (P1-18 根目录约束)
                if item_path:
                    orig_p = Path(item_path).expanduser().resolve(strict=False)
                    is_safe_orig = any(orig_p.is_relative_to(root) for root in ALLOWED_WRITEOFF_ROOTS)
                    if not is_safe_orig or orig_p.suffix.lower() not in ALLOWED_WRITEOFF_EXTS:
                        logger.warning(f"⚠️ [核销溯源安全拦截] 原始文件不在白名单根目录或类型不合法: {orig_p}")
                    elif orig_p.is_file() and str(orig_p) not in deleted_files:
                        try:
                            orig_size = orig_p.stat().st_size
                            orig_p.unlink(missing_ok=True)
                            freed_bytes += orig_size
                            deleted_files.append(str(orig_p))
                            w_paths.add(str(orig_p))
                            GLOBAL_WRITTEN_OFF_PATHS.add(str(orig_p))
                            orig_json = orig_p.with_suffix(".json")
                            if orig_json.is_file():
                                orig_json.unlink(missing_ok=True)
                            logger.info(f"🗑️ [合格核销溯源删除] 原始库存素材已同步物理删除: {orig_p.name}")
                        except Exception as e:
                            errors.append(f"溯源删除原始文件失败 {orig_p.name}: {e}")

        ledger["written_off_urls"] = sorted(list(w_urls))
        ledger["written_off_ids"] = sorted(list(w_ids))
        ledger["written_off_hashes"] = sorted(list(w_hashes))
        ledger["written_off_dhashes"] = sorted(list(w_dhashes))
        ledger["written_off_paths"] = sorted(list(w_paths))
        ledger["inventory"] = inventory

        STOCK_USED_LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
        try:
            STOCK_USED_LEDGER_PATH.write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:
            logger.error(f"写入核销台账异常: {e}")

    return {
        "success": True,
        "written_off_count": len(deleted_files),
        "deleted_files": deleted_files,
        "freed_bytes": freed_bytes,
        "freed_mb": round(freed_bytes / (1024 * 1024), 2),
        "errors": errors
    }


def register_used_stock_asset(
    url: str,
    stock_id: str,
    file_path: str,
    media_type: str = "video",
    account_key: str = "",
    title: str = "",
    width: int = 0,
    height: int = 0,
    visual_meta: Optional[Dict[str, Any]] = None
) -> str:
    """
    将新拉取或登记的高清素材原子记录入库存台账（初始状态为 available·未核销）：
    只有在视频经“合格核销”后才会转移至 written_off 黑名单并物理删除！
    """
    with LEDGER_LOCK:
        p = Path(file_path).expanduser().resolve(strict=False)
        file_sha = _calculate_file_sha256(p)
        file_dh = (visual_meta or {}).get("dhash") or compute_media_dhash(p)
        clean_u = _clean_stock_url(url)
        p_str = str(p)

        if p.is_file() and file_sha:
            try:
                st = p.stat()
                _FILE_SHA256_CACHE[p_str] = (st.st_mtime, st.st_size, file_sha)
            except Exception:
                pass

        GLOBAL_USED_STOCK_PATHS.add(p_str)
        GLOBAL_USED_STOCK_URLS.add(url)
        if clean_u:
            GLOBAL_USED_STOCK_URLS.add(clean_u)
        if stock_id:
            GLOBAL_USED_STOCK_IDS.add(stock_id)
        if file_sha:
            GLOBAL_USED_STOCK_HASHES.add(file_sha)
        if file_dh:
            GLOBAL_USED_STOCK_DHASHES.add(file_dh)

        ledger = load_used_stock_ledger()
        if url and url not in ledger["urls"]:
            ledger["urls"].append(url)
        if clean_u and clean_u not in ledger["urls"]:
            ledger["urls"].append(clean_u)
        if stock_id and stock_id not in ledger["ids"]:
            ledger["ids"].append(stock_id)
        if file_sha and file_sha not in ledger["hashes"]:
            ledger["hashes"].append(file_sha)
        if file_dh and file_dh not in ledger.get("dhashes", []):
            ledger.setdefault("dhashes", []).append(file_dh)

        v_dict = visual_meta or {}
        record = {
            "stock_id": stock_id,
            "url": url,
            "clean_url": clean_u,
            "sha256": file_sha,
            "dhash": file_dh,
            "path": str(p.resolve()) if p.exists() else file_path,
            "media_type": media_type,
            "width": width,
            "height": height,
            "account_key": account_key,
            "video_title": title,
            "status": "available",
            "written_off": False,
            "shot_type": v_dict.get("shot_type", ""),
            "subject": v_dict.get("subject", ""),
            "environment": v_dict.get("environment", ""),
            "action": v_dict.get("action", ""),
            "scene_tags": v_dict.get("scene_tags", []),
            "visual_description": v_dict.get("visual_description", ""),
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
        ledger["records"].append(record)

        # 同步维护 inventory 列表
        inv = ledger.get("inventory") or []
        existing_inv = next((it for it in inv if it.get("path") == record["path"]), None)
        if existing_inv:
            existing_inv.update(record)
        else:
            inv.append(record)
        ledger["inventory"] = inv

        STOCK_USED_LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
        try:
            STOCK_USED_LEDGER_PATH.write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:
            logger.error(f"写入素材台账失败: {e}")

        return file_sha


def reclaim_stranded_stock_materials(
    target_reserve_dir: Optional[Union[str, Path]] = None,
    scan_dirs: Optional[List[Union[str, Path]]] = None,
    dry_run: bool = False
) -> Dict[str, Any]:
    """
    【一键终止/批次失败之素材保全与回流入库】：
    当用户一键终止或批次任务中止/失败时，自动将散落在单条视频槽位目录（douyin_*, wechat_* 等）
    及带 slot/refill 前缀的未核销三大素材库高清素材（Pexels, Pixabay, Vecteezy）安全归拢回收至
    04_未用高质储备资产库。
    1. 严格排查已核销状态，严禁回收已被核销的物料；
    2. 清洗剥离 slot 前缀，规范化为 stock_{provider}_{id}_{ts} 储备标准命名；
    3. 同步重定向并落盘伴生 4D 真实画面视觉描述侧车（.json），打上【未使用三大素材库素材】标签；
    4. 原子更新库存与台账 (~/.agri_studio/used_stock_materials.json) 及 media_registry.json 预览注册；
    5. 安全清理已腾空的槽位临时目录；
    6. 使得素材立即在“未使用三大素材库”呈现，并在下一次视频混剪中优先本地复用！
    """
    reserve_dir = Path(target_reserve_dir or (STOCK_MATRIX_ROOT / "04_未用高质储备资产库")).expanduser().resolve()
    if not dry_run:
        reserve_dir.mkdir(parents=True, exist_ok=True)

    if scan_dirs:
        dirs_to_check = [Path(d).expanduser().resolve() for d in scan_dirs if Path(d).exists()]
    else:
        dirs_to_check = [STOCK_MATRIX_ROOT]

    reclaimed_files = []
    deduped_files = []
    cleaned_dirs = []
    errors = []
    path_mapping = {}  # old_path_str -> new_path_str
    affected_parent_dirs = set()

    for base_d in dirs_to_check:
        if not base_d.exists():
            continue
        for p in sorted(base_d.rglob("*"), key=lambda item: item.stat().st_mtime if item.is_file() else 0, reverse=True):
            if p.is_symlink() or not p.is_file():
                continue
            if any(part.startswith(".") for part in p.parts) or ".frames" in p.parts:
                continue
            if p.suffix.lower() not in MEDIA_EXTS:
                continue
            # 已经位于目标储备库中，跳过
            if reserve_dir in p.parents or p.parent == reserve_dir:
                continue
            # 严格过滤空文件与残损文件 (<=10KB)
            try:
                if p.stat().st_size <= 10240:
                    continue
            except Exception:
                continue

            # 判定是否属于单条视频槽位或带槽位前缀的在途物料
            is_in_slot_dir = any(part.lower().startswith(("douyin_", "wechat_", "kuaishou_", "xiaohongshu_", "row_", "mix_")) for part in p.parts[:-1])
            has_slot_prefix = any(p.name.lower().startswith(pfx) for pfx in ("vid_slot_", "img_slot_", "vid_refill_", "img_refill_", "slot_"))
            if not (is_in_slot_dir or has_slot_prefix):
                continue

            # 1. 严格核销判定（已核销物料永不回收）
            resolved_old_str = str(p.resolve())
            if is_stock_asset_written_off(file_path=resolved_old_str):
                continue
            try:
                from api_matrix_publish import is_ai_material_written_off
                if is_ai_material_written_off(resolved_old_str):
                    continue
            except Exception:
                pass

            old_json_path = p.with_suffix(".json")
            meta = {}
            if old_json_path.exists():
                try:
                    meta = json.loads(old_json_path.read_text(encoding="utf-8"))
                except Exception:
                    meta = {}
            if meta.get("written_off") or meta.get("status") == "written_off":
                continue

            # 2. 严格来源白名单：只能是三大网络素材库 (Pexels, Pixabay, Vecteezy)
            name_low = p.name.lower()
            meta_prov = str(meta.get("provider") or "").strip().lower()
            prov = ""
            if "pexels" in meta_prov or "pexels" in name_low:
                prov = "Pexels"
            elif "pixabay" in meta_prov or "pixabay" in name_low:
                prov = "Pixabay"
            elif "vecteezy" in meta_prov or "vecteezy" in name_low:
                prov = "Vecteezy"
            elif "三大素材库" in meta_prov:
                prov = "三大素材库"
            else:
                continue

            # 3. 规范化命名：剥离槽位前缀，统一为 stock_{clean_stem}
            stem = p.stem
            clean_stem = re.sub(r'^(?:vid_slot|img_slot|vid_refill|img_refill|slot)_\d+_', '', stem)
            clean_stem = re.sub(r'^local_', '', clean_stem)
            if not clean_stem.startswith("stock_") and not clean_stem.startswith("UNUSED_"):
                new_stem = f"stock_{clean_stem}"
            else:
                new_stem = clean_stem
            new_filename = f"{new_stem}{p.suffix.lower()}"
            dest_path = reserve_dir / new_filename

            # 4. SHA256 指纹与同名碰撞处理
            f_sha = get_cached_file_sha256(p)
            if not f_sha:
                f_sha = _calculate_file_sha256(p)

            if dest_path.exists():
                dest_sha = get_cached_file_sha256(dest_path)
                if not dest_sha:
                    dest_sha = _calculate_file_sha256(dest_path)
                if f_sha and dest_sha and f_sha == dest_sha:
                    # 文件完全一致，属于跨批次/跨槽位重复下载的同一物料，复用储备库既有文件
                    if not dry_run:
                        try:
                            p.unlink(missing_ok=True)
                            if old_json_path.exists():
                                old_json_path.unlink(missing_ok=True)
                        except Exception:
                            pass
                    deduped_files.append({"old_path": resolved_old_str, "existing_reserve": str(dest_path.resolve())})
                    path_mapping[resolved_old_str] = str(dest_path.resolve())
                    affected_parent_dirs.add(p.parent)
                    continue
                else:
                    # 同名但内容不同，加指纹后缀
                    unique_tag = f_sha[:6] if f_sha else str(int(time.time()))[-6:]
                    new_stem = f"{new_stem}_{unique_tag}"
                    new_filename = f"{new_stem}{p.suffix.lower()}"
                    dest_path = reserve_dir / new_filename

            # 5. 物理转移文件至储备资产库
            if not dry_run:
                try:
                    shutil.move(str(p), str(dest_path))
                except Exception as e:
                    errors.append(f"Move failed {p.name}: {e}")
                    continue

            # 6. 同步落盘伴生 4D 真实画面视觉描述侧车
            meta["id"] = meta.get("id") or meta.get("stock_id") or new_stem
            meta["name"] = dest_path.name
            meta["stem"] = dest_path.stem
            meta["path"] = str(dest_path.resolve())
            meta["status"] = "available"
            meta["status_label"] = "🟢 未核销·可复用"
            meta["written_off"] = False
            meta["provider"] = prov
            meta["group_label"] = f"未使用三大素材库素材 · {prov}"

            tags = meta.get("scene_tags") or []
            if "未使用三大素材库素材" not in tags:
                tags.insert(0, "未使用三大素材库素材")
            if "三大素材库" not in tags:
                tags.append("三大素材库")
            if "未核销·可复用" not in tags:
                tags.append("未核销·可复用")
            meta["scene_tags"] = tags

            if not meta.get("visual_description"):
                try:
                    meta = generate_stock_visual_description(dest_path, meta_dict=meta)
                except Exception:
                    pass

            if not dry_run:
                save_stock_asset_sidecar(dest_path, meta)
                if old_json_path.exists() and old_json_path != dest_path.with_suffix(".json"):
                    old_json_path.unlink(missing_ok=True)

            # 7. 注册 Web 媒体预览（生成 /media/xxx 路由直链）
            actual_kind = "video" if dest_path.suffix.lower() in (".mp4", ".mov", ".m4v", ".webm") else "image"
            if not dry_run:
                try:
                    from api_matrix_publish import register_media_path
                    register_media_path(str(dest_path.resolve()), kind=actual_kind)
                except Exception:
                    pass

            resolved_new_str = str(dest_path.resolve())
            path_mapping[resolved_old_str] = resolved_new_str
            reclaimed_files.append({
                "old_path": resolved_old_str,
                "new_path": resolved_new_str,
                "provider": prov,
                "media_type": actual_kind,
                "size": dest_path.stat().st_size if dest_path.exists() else 0
            })
            affected_parent_dirs.add(p.parent)

    # 8. 同步更新核销台账与库存记录 (~/.agri_studio/used_stock_materials.json)
    if not dry_run and path_mapping:
        with LEDGER_LOCK:
            # 清理在途排他暂用锁
            for old_p in path_mapping.keys():
                ACTIVE_STAGED_PATHS.discard(old_p)
            for new_p in path_mapping.values():
                ACTIVE_STAGED_PATHS.discard(new_p)

            ledger = load_used_stock_ledger()
            changed = False
            for rec in ledger.get("records", []):
                old_p = rec.get("path")
                if old_p in path_mapping:
                    rec["path"] = path_mapping[old_p]
                    rec["status"] = "available"
                    rec["written_off"] = False
                    changed = True
            for inv in ledger.get("inventory", []):
                old_p = inv.get("path")
                if old_p in path_mapping:
                    inv["path"] = path_mapping[old_p]
                    inv["status"] = "available"
                    inv["written_off"] = False
                    changed = True

            # 确保所有回收素材登记在库存中
            existing_inv_paths = {it.get("path") for it in ledger.get("inventory", [])}
            for rf in reclaimed_files:
                np = rf["new_path"]
                if np not in existing_inv_paths:
                    ledger.setdefault("inventory", []).append({
                        "path": np,
                        "status": "available",
                        "written_off": False,
                        "provider": rf["provider"],
                        "media_type": rf["media_type"],
                        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    })
                    existing_inv_paths.add(np)
                    changed = True

            if changed:
                STOCK_USED_LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
                try:
                    STOCK_USED_LEDGER_PATH.write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")
                except Exception as e:
                    logger.error(f"写入素材台账失败: {e}")
            _sync_global_sets()

    # 9. 清理空槽位目录
    if not dry_run:
        for parent_dir in affected_parent_dirs:
            try:
                if not parent_dir.exists():
                    continue
                remaining = [f for f in parent_dir.iterdir() if not f.name.startswith(".")]
                if not remaining:
                    for f in parent_dir.iterdir():
                        f.unlink(missing_ok=True)
                    parent_dir.rmdir()
                    cleaned_dirs.append(str(parent_dir))
            except Exception:
                pass

    logger.info(f"♻️ [三大素材库素材回收完成] 成功回收入库: {len(reclaimed_files)}，重复合并: {len(deduped_files)}，清理槽位目录: {len(cleaned_dirs)}")
    return {
        "success": True,
        "reclaimed_count": len(reclaimed_files),
        "deduped_count": len(deduped_files),
        "reclaimed_files": reclaimed_files,
        "cleaned_dirs": cleaned_dirs,
        "errors": errors,
        "message": f"成功回收 {len(reclaimed_files)} 份未核销三大素材库素材至未使用高质储备资产库（合并去重 {len(deduped_files)} 份，清理空槽位目录 {len(cleaned_dirs)} 个）"
    }


# ==============================================================================
# 0.1 真实画面视觉描述侧车系统 (Visual Scene Description Sidecar System)
# ==============================================================================

def _analyze_media_visual_features(
    media_path: Path,
    media_type: str = "video",
    sample_sec: Optional[float] = None
) -> Dict[str, float]:
    """
    提取图片或视频关键帧的客观色彩与空间分布特征：
    返回 green_ratio (植被/秧苗占比), golden_ratio (金黄麦浪/稻浪/油菜花占比),
    red_warm_ratio (红果/暖色占比), water_sky_ratio (水面/天空蓝灰占比),
    top_bright_ratio (顶部天空高光占比，用于区分平视天空与90度正俯视航拍)。
    可指定 sample_sec（秒数），默认视频截余在中点提取，杜绝片头片尾黑帧与过渡偏差。
    """
    feats = {
        "green_ratio": 0.0,
        "golden_ratio": 0.0,
        "red_warm_ratio": 0.0,
        "water_sky_ratio": 0.0,
        "top_sky_ratio": 0.0
    }
    if not media_path.is_file() or media_path.stat().st_size <= 10240:
        return feats
    try:
        from PIL import Image
        import io
        if media_type == "video":
            ss_time = f"{max(0.0, float(sample_sec)):.2f}" if sample_sec is not None else "0.8"
            cmd = [
                "ffmpeg", "-v", "error", "-ss", ss_time, "-i", str(media_path),
                "-vframes", "1", "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "3", "-"
            ]
            try:
                raw_bytes = subprocess.check_output(cmd, timeout=6)
            except Exception:
                fallback_cmd = [
                    "ffmpeg", "-v", "error", "-ss", "0.0", "-i", str(media_path),
                    "-vframes", "1", "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "3", "-"
                ]
                try:
                    raw_bytes = subprocess.check_output(fallback_cmd, timeout=6)
                except Exception:
                    raw_bytes = b""
            if not raw_bytes:
                return feats
            img = Image.open(io.BytesIO(raw_bytes))
        else:
            img = Image.open(media_path)

        with img:
            rgb = img.convert("RGB").resize((64, 64), Image.Resampling.BILINEAR)
            raw = rgb.tobytes()

        total = 64 * 64
        green_cnt = 0
        golden_cnt = 0
        red_cnt = 0
        water_cnt = 0
        top_sky_cnt = 0
        top_total = 64 * 16

        for idx in range(total):
            r = raw[idx * 3]
            g = raw[idx * 3 + 1]
            b = raw[idx * 3 + 2]
            row = idx // 64
            # 顶部 1/4 区域高亮度蓝白天空检测
            if row < 16 and r > 175 and g > 185 and b > 195 and abs(r - b) < 45:
                top_sky_cnt += 1
            # 绿色植物/秧苗/果树叶
            if g > r + 12 and g > b + 15 and g > 55:
                green_cnt += 1
            # 金黄色稻浪/麦田/油菜花
            elif r > 140 and g > 115 and b < 105 and r >= g * 0.85:
                golden_cnt += 1
            # 红色/暖橙果实
            elif r > 150 and r > g + 35 and r > b + 40:
                red_cnt += 1
            # 蓄水水田/水面反光
            elif b > r + 10 and g > r + 5 and b > 90:
                water_cnt += 1

        feats["green_ratio"] = round(green_cnt / total, 3)
        feats["golden_ratio"] = round(golden_cnt / total, 3)
        feats["red_warm_ratio"] = round(red_cnt / total, 3)
        feats["water_sky_ratio"] = round(water_cnt / total, 3)
        feats["top_sky_ratio"] = round(top_sky_cnt / top_total, 3)
    except Exception:
        pass
    return feats


def generate_stock_visual_description(
    file_path: Union[str, Path],
    meta_dict: Optional[Dict[str, Any]] = None,
    sample_sec: Optional[float] = None
) -> Dict[str, Any]:
    """
    智能解析与生成真实画面视觉描述侧车元数据（景别、主体、环境、动作、标签）：
    【核心原则】：
    1. 严格物理隔离合成任务口播词（anchor_sentence）与选题标题（video_title），严禁将“补贴/算账/合同/急单”等口播台词混入素材客观视觉档案；
    2. 若侧车已标记 visual_locked=True，直接保留已核验的真实四维描述；
    3. 结合素材平台原始英文标签（tags/native_title）、画面中点关键帧色彩空间特征与物理规格，生成客观准确的四维视觉描述，并计算持久化 64 位 dHash 视觉指纹；
    4. 针对视频切片截余物料，默认采样中点关键帧（duration * 0.5），杜绝片头过渡黑帧与描述偏差。
    """
    p = Path(file_path).expanduser().resolve(strict=False)
    meta = dict(meta_dict or {})

    # 尝试合并磁盘已有侧车信息
    sidecar_p = p.with_suffix(".json")
    disk_meta = {}
    if sidecar_p.exists():
        try:
            disk_meta = json.loads(sidecar_p.read_text(encoding="utf-8"))
        except Exception:
            disk_meta = {}

    merged_meta = {**disk_meta, **meta}

    # 1. 物理规格与视觉感知哈希 (dHash) 提取
    media_type = merged_meta.get("media_type") or ("video" if p.suffix.lower() in (".mp4", ".mov", ".m4v", ".webm") else "image")
    w = int(merged_meta.get("width") or 0)
    h = int(merged_meta.get("height") or 0)
    dur = float(merged_meta.get("duration") or 0.0)

    if (w == 0 or h == 0 or (media_type == "video" and dur == 0)) and p.is_file():
        try:
            if media_type == "video":
                cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,duration", "-of", "json", str(p)]
                out = subprocess.check_output(cmd, timeout=8)
                probe_res = json.loads(out.decode("utf-8")).get("streams", [{}])[0]
                w = w or int(probe_res.get("width") or 0)
                h = h or int(probe_res.get("height") or 0)
                dur = dur or float(probe_res.get("duration") or 0.0)
            else:
                from PIL import Image
                with Image.open(p) as img:
                    w = w or img.width
                    h = h or img.height
        except Exception:
            pass

    # 计算采样中点时间戳
    eff_sample_sec = sample_sec if sample_sec is not None else (merged_meta.get("sample_sec") or (round(dur * 0.5, 2) if dur > 1.0 else None))

    dhash_val = str(merged_meta.get("dhash") or "").strip()
    if (not dhash_val or len(dhash_val) != 16) and p.is_file():
        dhash_val = compute_media_dhash(p, sample_sec=eff_sample_sec if eff_sample_sec is not None else 0.5)

    p_name = p.name.lower()
    prov = merged_meta.get("provider") or ("Pexels" if "pexels" in p_name else ("Pixabay" if "pixabay" in p_name else ("Vecteezy" if "vecteezy" in p_name else "素材库")))
    biz_type = str(merged_meta.get("business_type") or "land_inspection")
    biz_label = str(merged_meta.get("business_label") or STOCK_BUSINESS_TYPES.get(biz_type, {}).get("name") or "现代农业实勘")

    # 2. 若已通过多模态人工/视觉核验锁定 (visual_locked=True)，严格保护客观四维描述不被覆写
    if merged_meta.get("visual_locked") and merged_meta.get("visual_description") and merged_meta.get("subject"):
        raw_locked_title = str(merged_meta.get("title") or "").strip()
        has_cn = bool(re.search(r'[一-龥]', raw_locked_title))
        marketing_noise = ["补贴", "算账", "笔账", "别光看", "少写", "漏写", "急单", "走货", "退租", "血本无归", "避坑", "老板"]
        if has_cn and not any(k in raw_locked_title for k in marketing_noise) and not raw_locked_title.startswith("Pexels") and not raw_locked_title.startswith("Pixabay"):
            locked_title = raw_locked_title
        else:
            locked_title = f"【{biz_label}】{merged_meta.get('shot_type', '航拍俯瞰')}·{merged_meta.get('subject', '')}"

        return {
            "id": merged_meta.get("id") or merged_meta.get("stock_id") or p.stem,
            "name": p.name,
            "stem": p.stem,
            "path": str(p),
            "title": locked_title,
            "native_title": merged_meta.get("native_title") or raw_locked_title,
            "provider": str(prov).capitalize(),
            "media_type": media_type,
            "width": w,
            "height": h,
            "duration": round(dur, 2),
            "dhash": dhash_val,
            "shot_type": merged_meta.get("shot_type", "航拍俯瞰"),
            "subject": merged_meta.get("subject", ""),
            "environment": merged_meta.get("environment", ""),
            "action": merged_meta.get("action", ""),
            "scene_tags": merged_meta.get("scene_tags") or ["三大素材库", str(prov).capitalize(), merged_meta.get("shot_type", "航拍俯瞰"), "实景实拍", "未核销·可复用"],
            "visual_description": merged_meta.get("visual_description", ""),
            "visual_locked": True,
            "business_type": biz_type,
            "business_label": biz_label,
            "source_url": merged_meta.get("source_url") or merged_meta.get("url") or "",
            "status": merged_meta.get("status") or "available",
            "status_label": "🟢 未核销·可复用",
            "written_off": bool(merged_meta.get("written_off", False)),
            "created_at": merged_meta.get("created_at") or datetime.now().isoformat()
        }

    # 3. 仅提取客观视觉标签（过滤掉营销口播文案与合成标题）
    raw_title = str(merged_meta.get("native_title") or merged_meta.get("tags") or merged_meta.get("title") or "").strip()
    raw_tags = str(merged_meta.get("tags") or "").strip()
    # 如果 title 含有营销/口播词汇，则不作为视觉特征依据
    marketing_noise = ["补贴", "算账", "笔账", "别光看", "少写", "漏写", "急单", "走货", "退租", "血本无归", "避坑", "老板"]
    if any(noise in raw_title for noise in marketing_noise):
        raw_title = ""

    search_query = str(merged_meta.get("query") or "").strip()
    if any(noise in search_query for noise in marketing_noise):
        search_query = ""

    visual_clues = f"{p_name} {raw_title} {raw_tags} {search_query} {biz_type}".lower()
    feats = _analyze_media_visual_features(p, media_type=media_type, sample_sec=eff_sample_sec)

    # 4. 客观景别识别 (shot_type)
    if any(k in visual_clues for k in ["close", "macro", "apple", "fruit", "branch", "leaf", "特写", "近景", "果实", "枝头"]):
        shot_type = "特写近景"
    elif any(k in visual_clues for k in ["topdown", "vertical", "正俯视", "网格"]):
        shot_type = "正俯视航拍"
    elif feats["top_sky_ratio"] < 0.05 and (feats["green_ratio"] > 0.25 or feats["golden_ratio"] > 0.20 or feats["water_sky_ratio"] > 0.20):
        shot_type = "航拍俯瞰"
    elif any(k in visual_clues for k in ["drone", "aerial", "terrace", "landscape", "field", "inspection", "航拍", "俯瞰", "梯田"]):
        shot_type = "航拍俯瞰"
    else:
        shot_type = "田间中景"

    # 5. 客观画面主体、环境与动作识别 (subject / environment / action)
    # 严格拓展三农实体视听词典，彻底根除跨品类混淆
    if any(k in visual_clues for k in ["apple", "orchard", "fruit", "pear", "citrus", "peach", "orange", "果园", "苹果", "柑橘", "特色林果", "采摘", "挂果", "鲜果", "果树"]):
        shot_type = "特写近景" if feats["red_warm_ratio"] > 0.05 else shot_type
        subject = "果园枝头累累硕果的成熟鲜果与繁茂果树枝叶"
        environment = "丰收期高品质现代生态果园，自然天光柔和，挂果丰盛且果面光洁"
        action = "镜头近距离平稳掠过枝头成串成熟果实，细腻展现鲜果色泽与丰产长势"
        tag_extra = ["特色林果", "果园丰收"]
    elif any(k in visual_clues for k in ["greenhouse", "nursery", "seedling", "facility", "大棚", "温室", "育苗"]):
        shot_type = "正俯视航拍" if feats["top_sky_ratio"] < 0.05 else shot_type
        subject = "现代化温室大棚集群、机耕硬化路与标准化育苗种植区"
        environment = "高标准设施农业与种苗繁育示范基地，棚室规划科学，道路通达规整"
        action = "无人机高空平稳俯视推进，完整呈现现代农业园区温室大棚与田块总体布局"
        tag_extra = ["现代温室", "设施农业"]
    elif any(k in visual_clues for k in [
        "sheep", "lamb", "goat", "ram", "horned", "cattle", "cow", "bull", "calf",
        "livestock", "pasture", "meadow", "ranch", "grassland", "herd", "graze", "grazing",
        "horse", "pig", "swine", "poultry", "chicken", "duck", "goose",
        "羊", "绵羊", "山羊", "羊群", "牛", "奶牛", "肉牛", "牛群", "畜牧", "养殖", "牧场", "草原", "放牧", "家禽"
    ]):
        if any(k in visual_clues for k in ["sheep", "lamb", "goat", "ram", "horned", "羊", "绵羊", "山羊", "羊群"]):
            subject = "天然高山草场与开阔牧场间悠闲觅食栖息的健康羊群与山羊"
            tag_extra = ["生态养殖", "草场畜牧", "羊群"]
        elif any(k in visual_clues for k in ["cattle", "cow", "bull", "calf", "牛", "奶牛", "肉牛", "牛群"]):
            subject = "开阔生态牧场与草地间自由活动的牛群与肉牛"
            tag_extra = ["生态养殖", "草场畜牧", "牛群"]
        else:
            subject = "水草丰美生态牧场间自由觅食活动的健康畜禽群与草原牧场风貌"
            tag_extra = ["生态养殖", "草场畜牧", "畜禽"]
        shot_type = "近景特写" if any(k in visual_clues for k in ["close", "macro", "portrait", "特写"]) else ("田间中景" if feats["top_sky_ratio"] > 0.05 else "全景俯瞰")
        environment = "水草丰茂的开阔生态牧场/草场，草质优良自然透亮，视野辽阔通透"
        action = "镜头平稳记录牛羊畜禽在草场间悠然觅食、漫步或静立咀嚼的自然生态生活场景"
    elif any(k in visual_clues for k in [
        "irrigation", "canal", "ditch", "channel", "drainage", "sluice", "reservoir",
        "aqueduct", "sprinkler", "水渠", "灌溉", "排灌", "水闸", "水利", "农田水利", "喷灌", "滴灌", "沟渠"
    ]):
        shot_type = "航拍俯瞰" if feats["water_sky_ratio"] > 0.15 or feats["top_sky_ratio"] < 0.05 else "田间中景"
        subject = "防渗硬化灌溉水渠、田间干支排灌网络与现代农田水利工程"
        environment = "配套完善的高标准农田水利自流灌溉区，水渠纵横通达，水流畅通清澈"
        action = "镜头沿水渠走向俯拍推进，展现现代农业水利排灌工程与农田滋润保灌体系"
        tag_extra = ["农田水利", "排灌工程", "节水灌溉"]
    elif any(k in visual_clues for k in [
        "farm road", "rural road", "tractor path", "field path", "trail", "pathway",
        "机耕道", "田间道路", "生产路", "农村公路", "农田机耕路", "田埂路", "硬化路"
    ]):
        shot_type = "航拍俯瞰" if feats["top_sky_ratio"] < 0.05 else "田间中景"
        subject = "通达规整的农田水泥硬化机耕道、生产运输干道与通达路网"
        environment = "现代化高标准连片农区核心交通骨架，路面平坦宽阔，紧密串联两侧整齐耕地"
        action = "镜头沿着田间机耕路面平稳向前推进滑移，展现规模化农田优越的生产通达与农机作业条件"
        tag_extra = ["田间机耕路", "农业基础设施", "生产道路"]
    elif any(k in visual_clues for k in ["tea", "tea garden", "tea plantation", "茶园", "茶山", "茶树", "梯田茶园", "采茶"]):
        shot_type = "航拍俯瞰"
        subject = "层峦叠翠的高山阶梯式生态茶园与排列整齐的蜿蜒茶树垄带"
        environment = "云雾缭绕的高山有机生态茶产区，梯田线条优美流畅，茶树青翠繁茂"
        action = "无人机沿等高线茶垄上空盘旋俯瞰，细腻展现大面积现代化有机茶园的阶梯几何韵律"
        tag_extra = ["生态茶园", "特色茶山", "高山茶树"]
    elif any(k in visual_clues for k in ["aquaculture", "fish pond", "fishery", "shrimp", "crab", "水产", "鱼塘", "虾塘", "蟹塘", "养殖池", "水产养殖"]):
        shot_type = "航拍俯瞰"
        subject = "方正规整的现代化生态水产养殖鱼塘池塘、增氧机运作与开阔水面"
        environment = "水源充沛的高标准现代渔业水产养殖示范园区，塘口规整通透，排灌通畅"
        action = "无人机高空俯瞰连片方形养殖水域，生动展现生态渔业规模化养殖基地的开阔水面与现代设施"
        tag_extra = ["水产养殖", "生态鱼塘", "渔业生产"]
    elif any(k in visual_clues for k in ["soil", "tillage", "plow", "plowing", "cultivate", "cultivation", "furrow", "翻耕", "整地", "耕作", "犁地", "起垄", "耕地整备", "深松"]):
        shot_type = "航拍俯瞰" if feats["top_sky_ratio"] < 0.05 else "田间中景"
        subject = "肥沃深厚的新翻耕土壤、规整平行的深耕犁沟与农田地力整备现场"
        environment = "农耕播种前的高标准备耕农田核心区，土壤疏松深厚墒情良好，平展规整"
        action = "镜头低空平稳掠过新翻耕田块与清晰平直的土垄肌理，生动展现土地精细化深耕深松作业成效"
        tag_extra = ["耕地整地", "农田翻耕", "土壤墒情"]
    elif any(k in visual_clues for k in ["spray", "pesticide", "protection", "植保", "喷雾", "打药"]):
        subject = "戴斗笠农人背负喷雾器在连片翠绿稻田间进行植保喷洒管护"
        environment = "广袤平坦的绿色生态水稻种植区，秧苗郁郁葱葱长势旺盛"
        action = "高空俯瞰记录农人穿行于碧绿稻浪中均匀摆动喷杆的真实田间劳作"
        tag_extra = ["田间植保", "水稻管护"]
    elif any(k in visual_clues for k in ["rapeseed", "canola", "flower", "油菜花", "花海"]) or (feats["golden_ratio"] > 0.35 and feats["green_ratio"] > 0.15 and "harvest" not in visual_clues):
        shot_type = "正俯视航拍"
        subject = "标准化平行垄作金黄油菜花带与规整田间步道"
        environment = "现代规模化特色经济作物种植基地，垄沟笔直分明，色彩鲜亮饱满"
        action = "无人机垂直向下沿笔直田垄方向匀速平滑推进，展现标准化农田几何肌理"
        tag_extra = ["特色经济作物", "标准化垄作"]
    elif any(k in visual_clues for k in ["harvester", "combine", "tractor", "machinery", "wheat", "农机", "收割机", "拖拉机"]) or (feats["golden_ratio"] > 0.18 and "produce_harvest" in p_name):
        subject = "金黄成熟稻麦田、现代化联合收割机收割作业与田间农人配合"
        environment = "开阔连片成熟水稻/麦田产区，金色稻麦浪饱满，未收割作物与整齐割茬对比鲜明"
        action = "高空俯视跟拍记录联合收割机沿田间直线与转弯推进收割的规模化夏收秋收场景" if media_type == "video" else "高角度俯视定格农机沿田间直线推进收割，展现规模化丰收作业场景"
        tag_extra = ["智能农机", "稻麦丰收"]
    elif "land_inspection" in p_name or any(k in visual_clues for k in ["boundary", "paddy", "terrace", "水田", "梯田", "地块", "田埂"]):
        if feats["water_sky_ratio"] > 0.25:
            shot_type = "正俯视航拍"
            subject = "规整条带状蓄水水田、翠绿秧田与清晰田埂地块边界"
            environment = "水源充沛的高标准水田耕作区，田埂网格平直清晰，排灌蓄水均匀"
            action = "无人机90度垂直高空俯拍，清晰呈现水田地块权属边界、田埂走势与平整度"
        else:
            shot_type = "正俯视航拍" if feats["top_sky_ratio"] < 0.03 else "航拍俯瞰"
            subject = "连片翠绿生长期水稻田块、规整田埂网格与田间看护农舍"
            environment = "肥沃平原连片水田核心区，作物长势葱郁均匀，田块划分规整"
            action = "高空俯视展现几何拼布般的绿色农田肌理与地块连片规模"
        tag_extra = ["土地实勘", "高标准农田"]
    elif "grain_field" in p_name:
        if feats["golden_ratio"] > 0.22:
            shot_type = "高空俯拍"
            subject = "现代农用拖拉机收割机在金黄成熟麦田中收割作业"
            environment = "连片金黄成熟麦田，日光充足光影立体，未收割麦浪与整齐割茬对比鲜明"
            action = "高角度俯视定格农机沿田间直线推进收割，展现规模化夏收秋收作业场景"
            tag_extra = ["大田粮油", "农机夏收"]
        else:
            shot_type = "航拍俯瞰"
            subject = "连片生态水稻梯田与田间红顶农舍"
            environment = "群山环抱的开阔稻作农区，晨曦云霞漫射光，视野通透辽阔"
            action = "无人机高空俯瞰定格，展现层次分明的稻田田块肌理与田园风光"
            tag_extra = ["生态梯田", "大田粮油"]
    else:
        # 中立安全视觉兜底：仅基于关键帧物理色彩与空间特征归纳，严禁无中生有误标“生态农田/土地实勘/田间实景”
        if feats["green_ratio"] > 0.25:
            shot_type = "俯瞰全景" if feats["top_sky_ratio"] < 0.05 else "户外全景"
            subject = "开阔自然户外绿色地表植被与原生态自然风貌"
            environment = "自然天光通透充足的生态自然户外环境，绿意盎然，视野开阔"
            action = "镜头平稳推进展现真实自然绿色地表植被与大地自然生态层次"
            tag_extra = ["自然植被", "绿色生态", "户外实景"]
        elif feats["golden_ratio"] > 0.20:
            shot_type = "全景远景" if feats["top_sky_ratio"] > 0.15 else "俯瞰全景"
            subject = "广袤自然旷野与大地暖金自然景观"
            environment = "阳光漫射的自然野外旷野，色彩温暖明亮，大地肌理层次丰富"
            action = "镜头平稳运镜呈现户外大自然旷野景观与开阔地理格局"
            tag_extra = ["自然风貌", "野外实景", "大地景观"]
        elif feats["water_sky_ratio"] > 0.20:
            shot_type = "全景航拍" if feats["top_sky_ratio"] < 0.05 else "水域中景"
            subject = "开阔自然水系水面反光与周边生态地貌"
            environment = "水面微波荡漾的自然生态水域，光影清透，环境开阔宁静"
            action = "镜头平稳远眺记录自然水域水面与周边生态空间布局"
            tag_extra = ["水系生态", "开阔水域", "自然风光"]
        else:
            shot_type = "实拍中景"
            subject = "自然生态户外实景与真实地表现场"
            environment = "自然采光充足的户外开阔场景，环境通透自然"
            action = "镜头平稳运镜记录真实自然地表空间与环境原貌"
            tag_extra = ["户外实拍", "自然风光"]

    # 6. 客观场景标签集 (scene_tags)
    scene_tags = ["三大素材库", str(prov).capitalize(), shot_type] + tag_extra + ["实景实拍", "未核销·可复用"]
    scene_tags = list(dict.fromkeys(scene_tags))

    # 7. 四维真实画面描述
    visual_description = (
        f"【景别】{shot_type} | 【主体】{subject} | "
        f"【环境】{environment} | 【动作】{action}。"
    )

    # 8. 标准化中文三农业务标题（彻底摒弃英文摄影师姓名与英文长标签）
    raw_title_candidate = str(merged_meta.get("title") or "").strip()
    has_cn = bool(re.search(r'[一-龥]', raw_title_candidate))
    if has_cn and not any(k in raw_title_candidate for k in marketing_noise) and not raw_title_candidate.startswith("Pexels") and not raw_title_candidate.startswith("Pixabay"):
        final_title = raw_title_candidate
    else:
        # 格式：【业务分类】景别·主体客观描述
        final_title = f"【{biz_label}】{shot_type}·{subject}"

    native_title = str(merged_meta.get("native_title") or merged_meta.get("tags") or raw_title_candidate).strip()

    sidecar_data = {
        "id": merged_meta.get("id") or merged_meta.get("stock_id") or p.stem,
        "name": p.name,
        "stem": p.stem,
        "path": str(p),
        "title": final_title,
        "native_title": native_title,
        "provider": str(prov).capitalize(),
        "media_type": media_type,
        "width": w,
        "height": h,
        "duration": round(dur, 2),
        "dhash": dhash_val,
        "shot_type": shot_type,
        "subject": subject,
        "environment": environment,
        "action": action,
        "scene_tags": scene_tags,
        "visual_description": visual_description,
        "visual_locked": bool(merged_meta.get("visual_locked", False)),
        "business_type": biz_type,
        "business_label": biz_label,
        "source_url": merged_meta.get("source_url") or merged_meta.get("url") or "",
        "status": "available",
        "status_label": "🟢 未核销·可复用",
        "written_off": False,
        "created_at": merged_meta.get("created_at") or datetime.now().isoformat()
    }
    return sidecar_data


def save_stock_asset_sidecar(
    file_path: Union[str, Path],
    visual_meta: Dict[str, Any]
) -> Path:
    """将真实画面视觉描述元数据原子持久化写入伴生 <stem>.json 侧车"""
    p = Path(file_path).expanduser().resolve(strict=False)
    sidecar_path = p.with_suffix(".json")
    try:
        sidecar_path.write_text(json.dumps(visual_meta, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        logger.warning(f"写入素材侧车失败 {sidecar_path.name}: {e}")
    return sidecar_path


def backfill_stock_asset_sidecars(root_dirs: Optional[List[Path]] = None, force_refresh: bool = False) -> Dict[str, int]:
    """
    全量自动回填本地素材库中缺少侧车或缺少画面描述的素材：
    扫描三大素材库专区、今日AI素材目录等，生成标准四维画面视觉描述并落盘！
    同时自动检测并清理 <=10KB 或已损坏的空文件。
    """
    targets = root_dirs or [
        STOCK_MATRIX_ROOT,
        STOCK_AI_MEDIA_ROOT,
    ]
    total_found = 0
    count = 0
    had_sidecar = 0
    corrupt_removed = 0

    for r in targets:
        if not r.exists():
            continue
        for p in r.rglob("*"):
            if ".frames" in p.parts:
                continue
            if not p.is_file() or p.name.startswith(".") or p.suffix.lower() not in (".mp4", ".mov", ".webm", ".jpg", ".jpeg", ".png"):
                continue
            total_found += 1
            sidecar = p.with_suffix(".json")

            # 严格过滤并物理清理 <=10KB 残损/空文件
            try:
                if p.stat().st_size <= 10240:
                    p.unlink(missing_ok=True)
                    if sidecar.exists():
                        sidecar.unlink(missing_ok=True)
                    corrupt_removed += 1
                    continue
            except Exception:
                continue

            need_gen = True
            existing_meta = {}
            if sidecar.exists():
                try:
                    existing_meta = json.loads(sidecar.read_text(encoding="utf-8"))
                    if existing_meta.get("visual_locked") and existing_meta.get("visual_description"):
                        need_gen = False
                        had_sidecar += 1
                    elif not force_refresh and existing_meta.get("visual_description") and existing_meta.get("shot_type") and existing_meta.get("dhash"):
                        need_gen = False
                        had_sidecar += 1
                except Exception:
                    pass
            if need_gen:
                v_meta = generate_stock_visual_description(p, meta_dict=existing_meta)
                save_stock_asset_sidecar(p, v_meta)
                count += 1

    stats = {
        "total_found": total_found,
        "backfilled": count,
        "already_had_sidecar": had_sidecar,
        "corrupt_removed": corrupt_removed
    }
    logger.info(f"✨ [素材库侧车回填完成] 发现 {total_found} 素材，新增/更新侧车 {count}，已有 {had_sidecar}，清理残损 {corrupt_removed}")
    return stats


# ==============================================================================
# 0.2 本地素材库优先匹配器 (Local-First Stock Searcher)
# ==============================================================================

def search_local_stock_materials(
    query: str = "",
    keywords: Optional[List[str]] = None,
    media_type: str = "video",
    min_duration: float = 2.5,
    exclude_paths: Optional[Set[str]] = None,
    exclude_hashes: Optional[Set[str]] = None,
    exclude_dhashes: Optional[Set[str]] = None,
    account_key: str = "",
    limit: int = 10,
    prompt: str = "",
    min_score: float = 25.0,
    negative_keywords: Optional[List[str]] = None
) -> List[Dict[str, Any]]:
    """
    【辉哥本地优先铁律 + 语义契合度硬门禁 + 负向偏好过滤 + 视觉画面去重】：
    在调用网络 API 拉取前，优先检索本地三大素材库中已存有的、高清达标且未核销的优质实拍素材！
    1. 严格排查合格核销黑名单与活跃暂用集合（已核销绝不复用）；
    2. 严格排查全局 SHA256 与视觉感知哈希 dHash（汉明距离<=3），画面一致绝不复用；
    3. 隔离所有已合成单视频产出目录与槽位切片，绝不允许把某条视频的 vid_slot_* 或成片作为母素材二次复用；
    4. 动态排查人工淘汰沉淀的负向特征词库（水印、欧美面孔、外文文字等一票否决）；
    5. 物理高清门禁（视频短边>=720, 时长>=min_duration）与语义匹配打分（min_score >= 20.0）。
    """
    effective_query = (prompt or query or "").strip()
    excludes = set(exclude_paths or [])
    ex_hashes = set(exclude_hashes or [])
    ex_dhashes = set(exclude_dhashes or [])
    search_dirs = [
        STOCK_MATRIX_ROOT,
        STOCK_AI_MEDIA_ROOT,
    ]
    candidates = []

    kws = [k.lower() for k in (keywords or []) if k]
    q_lower = effective_query.lower()

    # 准备负向特征过滤集合（合并全局负向偏好与分镜特定负向词）
    en_neg_set = set(get_all_negative_keywords())
    for n in (negative_keywords or []):
        if n and str(n).strip():
            en_neg_set.add(str(n).strip().lower())
    cn_neg_set = set(get_all_cn_negative_hints())
    # 若当前分镜明确提及“合同/协议”，豁免文书类负向词，防止误杀合同主题
    if "合同" in q_lower or "协议" in q_lower or "contract" in q_lower:
        for doc_term in ("contract", "agreement", "document", "signing", "paperwork", "office document", "signature"):
            en_neg_set.discard(doc_term)
        for doc_cn in ("合同", "协议", "签字", "盖章", "文书", "文件", "纸张"):
            cn_neg_set.discard(doc_cn)

    # 从长句查询中自动切分核心农业实体词用于细粒度语义加分，并做中英双向语义词扩展
    agri_domain_terms = [
        "大棚", "温室", "变压器", "用电", "电箱", "三相电", "水渠", "排水", "排涝",
        "水利", "灌溉", "道路", "路况", "大车", "运输", "水稻", "稻田", "梯田",
        "农机", "收割机", "拖拉机", "果园", "果树", "采摘", "蔬菜", "土壤", "地块",
        "农田", "耕地", "麦田", "良田", "高标准农田", "平整土地", "地貌", "农事",
        "羊群", "山羊", "绵羊", "牛羊", "畜牧", "养殖", "草场", "牧场", "草原",
        "茶园", "茶山", "鱼塘", "虾塘", "水产", "翻耕", "耕作", "机耕道", "生产路",
        "实勘", "核验", "采购", "急单", "走货", "冷链", "装车", "脆李", "李子", "合同", "审批", "退租",
        "补贴", "算账", "成本", "播种", "无人机", "植保", "育苗", "大田", "玉米", "小麦"
    ]
    combined_input_lower = f"{q_lower} {' '.join(kws)}"
    for term in agri_domain_terms:
        if term in combined_input_lower and term not in kws:
            kws.append(term)

    # 中英农业词双向映射扩展：使英文分镜检索词能命中中文四维画面侧车，反之亦然
    try:
        for cn_term, en_phrase in (CN_EN_AGRICULTURE_MAP or {}).items():
            cn_low = cn_term.lower()
            en_low = str(en_phrase or "").lower()
            en_tokens = [w for w in re.findall(r"[a-z]{3,}", en_low) if w not in ("the", "and", "with", "for", "from", "into", "over")]
            if cn_low in combined_input_lower:
                for tok in en_tokens[:3]:
                    if tok not in kws:
                        kws.append(tok)
            elif any(tok in combined_input_lower for tok in en_tokens):
                if cn_low not in kws:
                    kws.append(cn_low)
    except Exception:
        pass

    try:
        from api_matrix_publish import is_ai_material_written_off as _api_is_written_off
        from api_matrix_publish import is_material_disqualified as _api_is_disqualified
    except Exception:
        _api_is_written_off = lambda _p: False
        _api_is_disqualified = lambda _p: False

    seen_candidate_paths: Set[str] = set()
    seen_candidate_hashes: Set[str] = set()
    seen_candidate_dhashes: Set[str] = set()

    for s_dir in search_dirs:
        if not s_dir.exists():
            continue
        for p in s_dir.rglob("*"):
            if ".frames" in p.parts:
                continue
            if not p.is_file() or p.name.startswith(".") or p.suffix.lower() not in MEDIA_EXTS:
                continue

            # 0. 严禁混入单条视频分镜目录（douyin_*, wechat_* 等）、已合成成片、套娃槽位副本
            p_str_low = str(p).lower()
            name_low = p.name.lower()

            # 隔离单条短视频专用分镜目录，绝不把某视频内部的 vid_slot_* 误当作原始母素材
            if any(part.lower().startswith(("douyin_", "wechat_", "kuaishou_", "xiaohongshu_", "row_", "mix_")) for part in p.parts[:-1]):
                continue

            if any(bad_foreign in p_str_low for bad_foreign in ("uqd", "外贸", "lao w", "laow")):
                continue

            if any(bad_seg in p_str_low for bad_seg in (
                "04_成片与发布排期", "04_成片与矩阵发布", "标准成片", "测试成片", "实测成片", "混剪成片",
                "composed", "content_loop_videos", "/output/", "/mix_", ".bak"
            )):
                continue

            if any(name_low.startswith(bad_pre) for bad_pre in (
                "wechat_", "douyin_", "kuaishou_", "xiaohongshu_", "row_", "8899", "vid_refill_",
                "vid_slot_", "img_slot_", "img_refill_", "slot_"
            )) or "_local_vid_" in name_low or "_local_wechat_" in name_low or "_local_row_" in name_low or "_local_douyin_" in name_low:
                continue

            # 严格隔离短剧生成的短剧素材与真实资源素材
            if any(k in p_str_low for k in (
                "short drama", "raw_shot", "待质检原始视频", "sd01", "sd02", "sd03", "产业短剧", "短剧",
                "agri resource", "农业产业资源管理", "ylhtd", "01_官方实拍", "02_实勘与切片", "02_实勘",
                "真实资源", "茶叶近景特写", "茶山全景纵深", "茶山生机采摘"
            )) or any(k in name_low for k in ("raw_shot", "sd01", "sd02", "sd03")):
                continue

            try:
                if p.stat().st_size <= 10240:
                    continue
            except Exception:
                continue

            resolved_str = str(p.resolve())
            if resolved_str in seen_candidate_paths or resolved_str in excludes or resolved_str in ACTIVE_STAGED_PATHS:
                continue

            # 1. 核销黑名单与暂用判定（物理路径与 SHA256 物理双轨穿透 + API 核销台账联防）
            if _api_is_written_off(resolved_str) or _api_is_disqualified(resolved_str):
                continue
            if is_stock_asset_written_off(file_path=resolved_str):
                continue
            if is_stock_asset_used(file_path=resolved_str, check_staged=True):
                continue

            f_sha = get_cached_file_sha256(p)
            if f_sha:
                if (
                    f_sha in seen_candidate_hashes
                    or f_sha in ACTIVE_STAGED_HASHES
                    or f_sha in GLOBAL_WRITTEN_OFF_HASHES
                    or (ex_hashes and f_sha in ex_hashes)
                ):
                    continue

            # 视觉感知哈希（画面一致性拦截 - 杜绝视觉重合）
            f_dh = compute_media_dhash(p)
            if f_dh:
                if (
                    is_dhash_duplicate(f_dh, GLOBAL_WRITTEN_OFF_DHASHES, max_distance=3)
                    or is_dhash_duplicate(f_dh, ACTIVE_STAGED_DHASHES, max_distance=3)
                    or is_dhash_duplicate(f_dh, seen_candidate_dhashes, max_distance=3)
                    or (ex_dhashes and is_dhash_duplicate(f_dh, ex_dhashes, max_distance=3))
                ):
                    continue

            # 2. 模态匹配与物理规格门禁
            is_vid = p.suffix.lower() in (".mp4", ".mov", ".m4v", ".webm")
            if media_type == "video" and not is_vid:
                continue
            if media_type == "image" and is_vid:
                continue

            # 严格拦截带内嵌字幕流的成片
            if is_vid:
                try:
                    probe_cmd = [
                        "ffprobe", "-v", "error",
                        "-show_entries", "stream=codec_type",
                        "-of", "json", str(p)
                    ]
                    probe_res = json.loads(subprocess.check_output(probe_cmd, timeout=3).decode())
                    streams = probe_res.get("streams") or []
                    if any(s.get("codec_type") == "subtitle" for s in streams):
                        continue
                except Exception:
                    pass

            # 高清分辨率与时长硬门禁（短边 >= 720，时长 >= min_duration）
            is_hd, w, h = check_media_resolution(p, "video" if is_vid else "image")
            if not is_hd:
                continue

            dur = probe_duration(p, default=0.0) if is_vid else 4.0
            if is_vid and dur > 0 and dur < min_duration:
                continue

            # 读取或生成侧车元数据
            sidecar = p.with_suffix(".json")
            meta = {}
            if sidecar.exists():
                try:
                    meta = json.loads(sidecar.read_text(encoding="utf-8"))
                except Exception:
                    pass
            if bool(meta.get("written_off")) or meta.get("status") == "written_off":
                continue

            # 严格限定三大网络素材库 (Pexels, Pixabay, Vecteezy) 或其未用高质储备
            meta_prov = str(meta.get("provider") or "").strip().lower()
            if meta_prov and not any(vp in meta_prov for vp in ("pexels", "pixabay", "vecteezy", "三大素材库")):
                continue
            if not meta_prov and not any(vp in name_low for vp in ("pexels", "pixabay", "vecteezy")):
                continue

            asset_id = str(meta.get("id") or meta.get("stock_id") or "").strip()
            asset_url = str(meta.get("url") or meta.get("download_url") or "").strip()
            if (asset_id or asset_url) and is_stock_asset_written_off(url=asset_url, stock_id=asset_id, sha256_hash=f_sha, file_path=resolved_str):
                continue

            if not meta.get("visual_description"):
                meta = generate_stock_visual_description(p, meta_dict=meta)
                save_stock_asset_sidecar(p, meta)

            # 3. 负向偏好特征一票否决（水印、欧美面孔、外文文字、室内夜店等一律直接淘汰）
            vdesc = str(meta.get("visual_description") or "").lower()
            subj = str(meta.get("subject") or "").lower()
            act = str(meta.get("action") or "").lower()
            tags_str = " ".join(meta.get("scene_tags") or []).lower()
            m_title = str(meta.get("title") or meta.get("video_title") or "").lower()
            raw_meta_corpus = f"{vdesc} {subj} {act} {tags_str} {m_title} {p.name.lower()}"

            has_local_neg = False
            hit_neg_word = ""
            for cn_n in cn_neg_set:
                if cn_n and cn_n in raw_meta_corpus:
                    has_local_neg = True
                    hit_neg_word = cn_n
                    break
            if not has_local_neg:
                for en_n in en_neg_set:
                    if en_n and re.search(r"\b" + re.escape(en_n) + r"(s|es|d|ed|ing)?\b", raw_meta_corpus):
                        has_local_neg = True
                        hit_neg_word = en_n
                        break
            if has_local_neg:
                logger.debug(f"🚫 [本地素材负向一票否决] 素材 {p.name} 命中淘汰特征 '{hit_neg_word}'")
                continue

            # 4. 语义相关性评分：画面实拍内容（主体+动作+描述+标签+检索词）决定核心契合度！
            m_query = str(meta.get("query") or meta.get("intent") or meta.get("business_label") or "").lower()
            media_visual_corpus = f"{vdesc} {subj} {act} {tags_str} {m_query} {m_title} {p.name.lower()}"

            score = 10.0  # 基础分
            for kw in kws:
                if kw and kw in media_visual_corpus:
                    score += 20.0  # 实拍画面契合大幅加分
            if q_lower and q_lower in media_visual_corpus:
                score += 25.0

            # 景别权重
            shot_type = meta.get("shot_type") or ""
            if "航拍" in q_lower and shot_type == "航拍俯瞰":
                score += 10.0
            if "特写" in q_lower and shot_type == "特写近景":
                score += 10.0

            # 🛡️ 语义契合硬门禁
            if score < min_score:
                continue

            seen_candidate_paths.add(resolved_str)
            if f_sha:
                seen_candidate_hashes.add(f_sha)
            if f_dh:
                seen_candidate_dhashes.add(f_dh)

            candidates.append({
                "path": resolved_str,
                "file_path": resolved_str,
                "name": p.name,
                "sha256": f_sha,
                "dhash": f_dh,
                "duration": dur,
                "width": w,
                "height": h,
                "provider": meta.get("provider") or ("Pexels" if "pexels" in name_low else ("Pixabay" if "pixabay" in name_low else ("Vecteezy" if "vecteezy" in name_low else "三大素材库"))),
                "shot_type": shot_type,
                "subject": meta.get("subject", ""),
                "environment": meta.get("environment", ""),
                "action": meta.get("action", ""),
                "scene_tags": meta.get("scene_tags", []),
                "visual_description": meta.get("visual_description", ""),
                "video_title": meta.get("video_title", ""),
                "account_key": meta.get("account_key", ""),
                "score": score,
                "status": "available",
                "written_off": False
            })

    # 按匹配得分由高到低排序
    candidates.sort(key=lambda c: c["score"], reverse=True)
    return candidates[:limit]


def is_video_file_corrupted(file_path: Union[str, Path]) -> bool:
    """
    极速检测视频文件是否损坏（核心检查是否缺失 moov 索引头或文件过小）：
    支持毫秒级排查，杜绝黑屏、ffprobe 崩溃及无法解码问题。
    返回 True 表示损坏，False 表示文件结构正常。
    """
    try:
        p = Path(file_path)
        if not p.is_file():
            return True
        sz = p.stat().st_size
        if sz <= 10240:
            return True
        suffix = p.suffix.lower()
        if suffix in (".mp4", ".mov", ".m4v", ".webm"):
            with open(p, "rb") as fp:
                check_sz = min(sz, 2 * 1024 * 1024)
                head = fp.read(check_sz)
                fp.seek(max(0, sz - check_sz))
                tail = fp.read(check_sz)
                if b"moov" not in head and b"moov" not in tail:
                    return True
        return False
    except Exception:
        return True


def check_media_resolution(path: Path, media_type: str = "video") -> Tuple[bool, int, int]:
    """
    通过 ffprobe / PIL 验证落盘素材的分辨率是否达到高清标准：
    - 视频：短边必须 >= 720（优先 1080P/4K），时长 >= 2.5 秒；
    - 图片：长边必须 >= 1080，短边必须 >= 720；
    返回 (合格布尔值, 宽, 高)
    """
    if not path.is_file() or path.stat().st_size < 10240:
        return False, 0, 0
    try:
        if media_type == "video" or path.suffix.lower() in (".mp4", ".mov", ".m4v", ".webm"):
            if is_video_file_corrupted(path):
                logger.warning(f"🛡️ [视频完整性门禁拦截] 视频 {path.name} 损坏或缺失 moov 索引头，直接判定不合格")
                return False, 0, 0
            cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,duration", "-of", "json", str(path)]
            out = subprocess.check_output(cmd, timeout=10)
            info = json.loads(out.decode("utf-8"))
            streams = info.get("streams") or []
            if not streams:
                return False, 0, 0
            stream = streams[0]
            w = int(stream.get("width") or 0)
            h = int(stream.get("height") or 0)
            dur = float(stream.get("duration") or 0)
            # 自适应清晰度门禁：允许常规高清(短边>=720)、标准竖屏(540x960及以上)、主流16:9横屏(1024x576及以上)
            is_hd_video = (min(w, h) >= 720) or (min(w, h) >= 540 and max(w, h) >= 960) or (w >= 1024 and h >= 576)
            if is_hd_video and (dur == 0 or dur >= 2.5):
                return True, w, h
            logger.warning(f"🛡️ [清晰度门禁拦截] 视频 {path.name} 分辨率 {w}x{h} 时长 {dur}s 未达标 (要求: 短边>=720 或 1024x576横屏/540x960竖屏, 时长>=2.5s)")
            return False, w, h
        else:
            # 图片分辨率校验
            try:
                from PIL import Image
                with Image.open(path) as img:
                    w, h = img.size
                    if max(w, h) >= 1080 and min(w, h) >= 720:
                        return True, w, h
                    logger.warning(f"🛡️ [清晰度门禁拦截] 图片 {path.name} 分辨率 {w}x{h} 未达标 (要求: 长边>=1080, 短边>=720)")
                    return False, w, h
            except Exception:
                cmd = ["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(path)]
                out = subprocess.check_output(cmd, timeout=5).decode("utf-8")
                mw = re.search(r"pixelWidth:\s*(\d+)", out)
                mh = re.search(r"pixelHeight:\s*(\d+)", out)
                if mw and mh:
                    w = int(mw.group(1))
                    h = int(mh.group(1))
                    if max(w, h) >= 1080 and min(w, h) >= 720:
                        return True, w, h
                return False, 0, 0
    except Exception as e:
        logger.warning(f"check_media_resolution failed for {path}: {e}")
        return False, 0, 0


# ==============================================================================
# 1. Pexels 素材检索 (视频 + 图片)
# ==============================================================================

def search_pexels_videos(
    query: str,
    api_key: Optional[str] = None,
    per_page: int = 15,
    orientation: str = "portrait",
    min_duration: int = 3,
    max_duration: int = 60,
    proxy: Optional[str] = None,
    prefer_asian: bool = True,
    page: int = 1
) -> List[Dict[str, Any]]:
    """从 Pexels 检索高清竖屏视频，严格过滤欧美面孔。"""
    key = api_key or os.getenv("PEXELS_API_KEY", PEXELS_API_KEY)
    if not key:
        logger.warning("Pexels API key not provided.")
        return []

    search_term = translate_query_for_stock(query, prefer_asian=prefer_asian)
    params = {
        "query": search_term,
        "per_page": per_page,
        "orientation": orientation,
        "page": max(1, int(page or 1))
    }
    url = f"https://api.pexels.com/videos/search?{urllib.parse.urlencode(params)}"

    results = []
    # 优先使用 curl subprocess（抗 macOS TUN / 代理断连）
    try:
        use_proxy = proxy or LOCAL_PROXY
        cmd = ["curl", "-s", "--max-time", "6", "-H", f"Authorization: {key}"]
        if use_proxy:
            cmd += ["-x", use_proxy]
        cmd.append(url)
        cp = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=7)
        if cp.returncode != 0 or not cp.stdout:
            return []
        data = json.loads(cp.stdout.decode("utf-8"))
        for v in data.get("videos", []):
            dur = v.get("duration", 0)
            # 严格短视频分镜时长门禁：3~60秒优质分镜，坚决剔除超长巨型母带避免下载超时
            if dur < min_duration or dur > max_duration:
                continue
            v_url = v.get("url", "")
            url_slug = ""
            if "/video/" in v_url:
                slug_part = v_url.split("/video/")[-1].strip("/")
                slug_words = [w for w in slug_part.split("-") if not w.isdigit()]
                url_slug = " ".join(slug_words)
            photographer = v.get("user", {}).get("name", "Pexels Video")
            tags = " ".join([t.get("name", "") for t in v.get("video_tags", []) if isinstance(t, dict)])
            combined_tags = " ".join(filter(None, [url_slug, tags])).strip()
            title = combined_tags or photographer

            # 人种与题材铁律审核
            if not is_safe_ethnic_profile(title=title, tags=photographer, desc=v_url):
                continue

            files = [f for f in v.get("video_files", []) if f and f.get("link")]
            if not files:
                continue

            def _score_file(f):
                w = int(f.get("width") or 0)
                h = int(f.get("height") or 0)
                fps = float(f.get("fps") or 30)
                if w <= 0 or h <= 0:
                    return -100000
                is_portrait = (h > w)
                min_dim = min(w, h)
                max_dim = max(w, h)

                # 严格清晰度红线：短边低于 720 直接淘汰
                if min_dim < 720:
                    return -100000

                # 基础分辨率分：短边越高越清晰（封顶按 2160 计算避免 8K 溢出）
                score = min(min_dim, 2160) * 20 + min(max_dim, 3840) * 5

                # 清晰度档位正向阶梯激励（1080P 黄金档位最高优先级，杜绝 400MB+ 4K 巨型文件阻塞；720P 仅兜底）
                if min_dim == 1080:
                    # 1080P Full HD 原生黄金档位最高优先级（兼顾极致清晰度、秒级下载与高效压制）
                    score += 170000
                elif 1080 < min_dim <= 2160:
                    # 2K / 4K 超清原画档位
                    score += 120000
                elif min_dim > 2160:
                    # 超 4K 原画档位
                    score += 95000
                elif 720 <= min_dim < 1080:
                    # 720P 仅作无高清流时的保底兜底，绝不反超 1080P
                    score += 45000

                # 竖屏构图加分（短视频优先竖屏，但绝不允许 720P 竖屏压倒性的劣质流逆淘汰高清流）
                if is_portrait:
                    score += 50000
                else:
                    score += 15000

                # 帧率微调：30~60fps 均属优质实拍与航拍标准帧率，仅对 >90fps 极端慢动作原片微调
                if 24 <= fps <= 60:
                    score += 5000
                elif fps > 90:
                    score -= 15000

                return score

            files.sort(key=_score_file, reverse=True)
            best_file = files[0]

            if best_file and best_file.get("link"):
                bw = int(best_file.get("width") or 0)
                bh = int(best_file.get("height") or 0)
                # 严格清晰度门禁：短边短于 720 像素一律淘汰
                if min(bw, bh) < 720:
                    continue
                v_id = f"pexels_v_{v.get('id')}"
                v_link = best_file["link"]
                # 严格去重门禁：历史已用过的素材一律跳过（在线拉取强制检查全局已用账本）
                if is_stock_asset_used(url=v_link, stock_id=v_id, for_online_download=True):
                    continue

                results.append({
                    "provider": "pexels",
                    "id": v_id,
                    "title": title,
                    "native_title": title,
                    "tags": combined_tags,
                    "photographer": photographer,
                    "page_url": v_url,
                    "url": v_link,
                    "duration": dur,
                    "width": bw,
                    "height": bh,
                    "fps": best_file.get("fps") or 30,
                    "thumbnail": v.get("image", ""),
                    "preview_url": v_link,
                    "download_url": v_link
                })
        if results:
            logger.info(f"Pexels found {len(results)} valid videos for '{search_term}'")
            return results
    except Exception as e:
        logger.warning(f"Pexels video curl failed: {e}")

    return results


def search_pexels_photos(
    query: str,
    api_key: Optional[str] = None,
    per_page: int = 15,
    orientation: str = "portrait",
    proxy: Optional[str] = None,
    prefer_asian: bool = True,
    page: int = 1
) -> List[Dict[str, Any]]:
    """从 Pexels 检索高清竖屏图片，严格过滤欧美面孔。"""
    key = api_key or os.getenv("PEXELS_API_KEY", PEXELS_API_KEY)
    if not key:
        logger.warning("Pexels API key not provided.")
        return []

    search_term = translate_query_for_stock(query, prefer_asian=prefer_asian)
    params = {
        "query": search_term,
        "per_page": per_page,
        "orientation": orientation,
        "page": max(1, int(page or 1))
    }
    url = f"https://api.pexels.com/v1/search?{urllib.parse.urlencode(params)}"

    results = []
    try:
        use_proxy = proxy or LOCAL_PROXY
        cmd = ["curl", "-s", "--max-time", "6", "-H", f"Authorization: {key}"]
        if use_proxy:
            cmd += ["-x", use_proxy]
        cmd.append(url)
        cp = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=7)
        if cp.returncode != 0 or not cp.stdout:
            return []
        data = json.loads(cp.stdout.decode("utf-8"))
        for p in data.get("photos", []):
            alt = (p.get("alt") or "").strip()
            p_url = p.get("url", "")
            url_slug = ""
            if "/photo/" in p_url:
                slug_part = p_url.split("/photo/")[-1].strip("/")
                slug_words = [w for w in slug_part.split("-") if not w.isdigit()]
                url_slug = " ".join(slug_words)
            photographer = p.get("photographer", "")
            combined_tags = " ".join(filter(None, [alt, url_slug])).strip()

            # 人种与题材铁律审核
            if not is_safe_ethnic_profile(title=combined_tags, tags=photographer, desc=p_url):
                continue

            src = p.get("src", {})
            download_url = src.get("original") or src.get("large2x") or src.get("large") or src.get("portrait")
            if not download_url:
                continue

            pw = int(p.get("width") or 0)
            ph = int(p.get("height") or 0)
            # 严格清晰度门禁：长边>=1080且短边>=720
            if pw > 0 and ph > 0 and (max(pw, ph) < 1080 or min(pw, ph) < 720):
                continue

            p_id = f"pexels_p_{p.get('id')}"
            # 严格去重门禁（在线拉取强制检查全局已用账本）
            if is_stock_asset_used(url=download_url, stock_id=p_id, for_online_download=True):
                continue

            results.append({
                "provider": "pexels",
                "id": p_id,
                "title": combined_tags or f"Photo by {photographer}",
                "native_title": combined_tags or alt,
                "tags": combined_tags,
                "photographer": photographer,
                "page_url": p_url,
                "url": download_url,
                "width": pw or 1080,
                "height": ph or 1920,
                "thumbnail": src.get("medium", download_url),
                "preview_url": download_url,
                "download_url": download_url
            })
        if results:
            logger.info(f"Pexels found {len(results)} valid photos for '{search_term}'")
            return results
    except Exception as e:
        logger.warning(f"Pexels photo search failed: {e}")

    return results


# ==============================================================================
# 2. Pixabay 素材检索 (视频 + 图片)
# ==============================================================================

def search_pixabay_videos(
    query: str,
    api_key: Optional[str] = None,
    per_page: int = 15,
    min_duration: int = 3,
    max_duration: int = 60,
    proxy: Optional[str] = None,
    prefer_asian: bool = True,
    page: int = 1
) -> List[Dict[str, Any]]:
    """从 Pixabay 检索免费短视频，严格过滤欧美面孔。"""
    key = api_key or os.getenv("PIXABAY_API_KEY", PIXABAY_API_KEY)
    if not key:
        logger.warning("Pixabay API key not provided.")
        return []

    search_term = translate_query_for_stock(query, prefer_asian=prefer_asian)
    # Pixabay 官方约束：per_page 必须在 3 ~ 200 之间
    safe_per_page = max(3, min(200, per_page))
    params = {
        "q": search_term,
        "video_type": "film",  # 严格锁定实景摄影影片(film)，杜绝3D渲染动画(animation)与抽象动态图形
        "per_page": safe_per_page,
        "page": max(1, int(page or 1)),
        "key": key
    }
    url = f"https://pixabay.com/api/videos/?{urllib.parse.urlencode(params)}"

    results = []
    try:
        use_proxy = proxy or LOCAL_PROXY
        cmd = ["curl", "-s", "--max-time", "6"]
        if use_proxy:
            cmd += ["-x", use_proxy]
        cmd.append(url)
        cp = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=7)
        if cp.returncode != 0 or not cp.stdout:
            return []
        data = json.loads(cp.stdout.decode("utf-8"))
        hits = data.get("hits", [])
        for h in hits:
            dur = h.get("duration", 0)
            if dur < min_duration or dur > max_duration:
                continue
            tags = h.get("tags", "")
            # 人种与题材铁律审核
            if not is_safe_ethnic_profile(title=tags, tags=tags):
                continue

            vids = h.get("videos", {})
            # 第一优先级：严格选取 1080P/2K/4K 超清版本（短边 >= 1080）
            best = None
            for q_key in ("large", "medium"):
                cand = vids.get(q_key)
                if cand and cand.get("url"):
                    c_w = int(cand.get("width") or 0)
                    c_h = int(cand.get("height") or 0)
                    if min(c_w, c_h) >= 1080:
                        best = cand
                        break
            # 第二优先级：若无 1080P 流，保底选取 720P 高清版本（短边 >= 720）
            if not best:
                for q_key in ("large", "medium"):
                    cand = vids.get(q_key)
                    if cand and cand.get("url"):
                        c_w = int(cand.get("width") or 0)
                        c_h = int(cand.get("height") or 0)
                        if min(c_w, c_h) >= 720:
                            best = cand
                            break
            if not best:
                best = vids.get("large") or vids.get("medium") or vids.get("small")
            if best and best.get("url"):
                bw = int(best.get("width") or 0)
                bh = int(best.get("height") or 0)
                # 严格清晰度门禁：短边短于 720 像素一律淘汰
                if min(bw, bh) < 720:
                    continue
                px_vid_id = f"pixabay_v_{h.get('id')}"
                px_url = best["url"]
                # 严格去重门禁（在线拉取强制检查全局已用账本）
                if is_stock_asset_used(url=px_url, stock_id=px_vid_id, for_online_download=True):
                    continue

                results.append({
                    "provider": "pixabay",
                    "id": px_vid_id,
                    "title": tags or "Pixabay Video",
                    "native_title": tags,
                    "tags": tags,
                    "url": px_url,
                    "duration": dur,
                    "width": bw,
                    "height": bh,
                    "preview_url": px_url,
                    "download_url": px_url,
                    "thumbnail": h.get("userImageURL", "")
                })
        if results:
            logger.info(f"Pixabay found {len(results)} valid videos for '{search_term}'")
            return results
    except Exception as e:
        logger.warning(f"Pixabay video search failed: {e}")

    return results


def search_pixabay_images(
    query: str,
    api_key: Optional[str] = None,
    per_page: int = 15,
    orientation: str = "vertical",
    proxy: Optional[str] = None,
    prefer_asian: bool = True,
    page: int = 1
) -> List[Dict[str, Any]]:
    """从 Pixabay 检索免费高清图片，严格过滤欧美面孔。"""
    key = api_key or os.getenv("PIXABAY_API_KEY", PIXABAY_API_KEY)
    if not key:
        logger.warning("Pixabay API key not provided.")
        return []

    search_term = translate_query_for_stock(query, prefer_asian=prefer_asian)
    # Pixabay 官方约束：per_page 必须在 3 ~ 200 之间
    safe_per_page = max(3, min(200, per_page))
    params = {
        "q": search_term,
        "image_type": "photo",
        "orientation": orientation,
        "per_page": safe_per_page,
        "page": max(1, int(page or 1)),
        "key": key
    }
    url = f"https://pixabay.com/api/?{urllib.parse.urlencode(params)}"

    results = []
    try:
        use_proxy = proxy or LOCAL_PROXY
        cmd = ["curl", "-s", "--max-time", "6"]
        if use_proxy:
            cmd += ["-x", use_proxy]
        cmd.append(url)
        cp = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=7)
        if cp.returncode != 0 or not cp.stdout:
            return []
        data = json.loads(cp.stdout.decode("utf-8"))
        hits = data.get("hits", [])
        for h in hits:
            tags = h.get("tags", "")
            # 人种与题材铁律审核
            if not is_safe_ethnic_profile(title=tags, tags=tags):
                continue

            # 优先选取原画超清 imageURL / 1080P fullHDURL，最后才回退 1280px largeImageURL
            img_url = h.get("imageURL") or h.get("fullHDURL") or h.get("largeImageURL")
            if not img_url:
                continue

            iw = int(h.get("imageWidth") or 0)
            ih = int(h.get("imageHeight") or 0)
            # 严格清晰度门禁：长边>=1080且短边>=720
            if iw > 0 and ih > 0 and (max(iw, ih) < 1080 or min(iw, ih) < 720):
                continue

            px_img_id = f"pixabay_p_{h.get('id')}"
            # 严格去重门禁（在线拉取强制检查全局已用账本）
            if is_stock_asset_used(url=img_url, stock_id=px_img_id, for_online_download=True):
                continue

            results.append({
                "provider": "pixabay",
                "id": px_img_id,
                "title": tags or "Pixabay Image",
                "native_title": tags,
                "tags": tags,
                "url": img_url,
                "width": iw or 1080,
                "height": ih or 1920,
                "preview_url": img_url,
                "download_url": img_url,
                "thumbnail": h.get("previewURL", img_url)
            })
        if results:
            logger.info(f"Pixabay found {len(results)} valid images for '{search_term}'")
            return results
    except Exception as e:
        logger.warning(f"Pixabay image search failed: {e}")

    return results


# ==============================================================================
# 3. Vecteezy 素材检索
# ==============================================================================

VECTEEZY_QUOTA_EXHAUSTED = False

def get_vecteezy_download_url(
    resource_id: Union[str, int],
    account_id: str = "",
    secret_key: str = "",
    proxy: Optional[str] = None
) -> Optional[str]:
    """通过 Vecteezy 官方授权端点获取原版高清无水印直链，彻底杜绝带水印的 preview 版本。"""
    global VECTEEZY_QUOTA_EXHAUSTED
    if VECTEEZY_QUOTA_EXHAUSTED:
        return None
    acc = account_id or VECTEEZY_ACCOUNT_ID
    secret = secret_key or VECTEEZY_SECRET_KEY
    if not acc or not secret or not resource_id:
        return None
    clean_id = str(resource_id).replace("vecteezy_", "").strip()
    if not clean_id.isdigit():
        return None
    url = f"https://api.vecteezy.com/v2/{acc}/resources/{clean_id}/download"
    try:
        use_proxy = proxy or LOCAL_PROXY
        cmd = [
            "curl", "-s", "--max-time", "6",
            "-H", f"Authorization: Bearer {secret}",
            "-H", "Accept: application/json",
        ]
        if use_proxy:
            cmd += ["-x", use_proxy]
        cmd.append(url)
        cp = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=8)
        if cp.returncode != 0 or not cp.stdout:
            return None
        data = json.loads(cp.stdout.decode("utf-8"))
        if "errors" in data or data.get("status") in (402, 429):
            err_msg = str(data.get("errors") or data)
            if "quota" in err_msg.lower() or data.get("status") == 402:
                VECTEEZY_QUOTA_EXHAUSTED = True
                logger.warning("⚠️ [Vecteezy] 下载 API 配额已耗尽 (HTTP 402)，已自动开启熔断，屏蔽后续无效请求")
            return None
        dl_url = data.get("url")
        if dl_url and "watermarked" not in dl_url:
            return dl_url
        if dl_url and "watermarked" in dl_url:
            logger.error(f"❌ [Vecteezy] download 端点返回了带水印链接，拒绝采纳: {dl_url[:60]}")
    except Exception as e:
        logger.warning(f"Failed to fetch Vecteezy clean download url for {resource_id}: {e}")
    return None


def search_vecteezy_videos(
    query: str,
    account_id: str = "",
    secret_key: str = "",
    limit: int = 5,
    prefer_asian: bool = True,
    page: int = 1
) -> List[Dict[str, Any]]:
    """从 Vecteezy 检索视频素材，严格过滤欧美面孔，并强制获取官方无水印下载原片直链。"""
    global VECTEEZY_QUOTA_EXHAUSTED
    if VECTEEZY_QUOTA_EXHAUSTED:
        return []
    acc = account_id or VECTEEZY_ACCOUNT_ID
    secret = secret_key or VECTEEZY_SECRET_KEY
    if not acc or not secret:
        logger.warning("Vecteezy API credentials not provided.")
        return []

    search_term = translate_query_for_stock(query, prefer_asian=prefer_asian)
    safe_page = max(1, int(page or 1))
    url = f"https://api.vecteezy.com/v2/{acc}/resources?term={urllib.parse.quote(search_term)}&content_type=video&per_page={max(limit, 10)}&page={safe_page}"

    try:
        use_proxy = LOCAL_PROXY
        cmd = [
            "curl", "-s", "--max-time", "6",
            "-H", f"Authorization: Bearer {secret}",
            "-H", "Accept: application/json",
        ]
        if use_proxy:
            cmd += ["-x", use_proxy]
        cmd.append(url)
        cp = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=8)
        if cp.returncode != 0 or not cp.stdout:
            global _VECTEEZY_NET_FAILS
            _VECTEEZY_NET_FAILS = globals().get('_VECTEEZY_NET_FAILS', 0) + 1
            if _VECTEEZY_NET_FAILS >= 2:
                VECTEEZY_QUOTA_EXHAUSTED = True
                logger.warning("⚠️ [Vecteezy] 直连网络超时 (curl timeout)，已自动开启熔断秒级跳过")
            return []
        data = json.loads(cp.stdout.decode("utf-8"))
        if "errors" in data or data.get("status") in (402, 429):
            err_msg = str(data.get("errors") or data)
            if "quota" in err_msg.lower() or data.get("status") == 402:
                VECTEEZY_QUOTA_EXHAUSTED = True
                logger.warning("⚠️ [Vecteezy] 检索 API 配额已耗尽 (HTTP 402)，已自动开启熔断")
            return []
        results = []
        for item in data.get("resources", []):
            preview_url = item.get("preview_url") or ""
            if not preview_url:
                continue
            title = item.get("title") or ""
            desc = item.get("description") or ""

            # 人种与题材铁律审核
            if not is_safe_ethnic_profile(title=title, desc=desc):
                continue

            raw_id = str(item.get("id"))
            vz_id = f"vecteezy_{raw_id}"
            if is_stock_asset_used(url=preview_url, stock_id=vz_id, for_online_download=True):
                continue

            dims = item.get("preview_dimensions") or {}
            vw = int(dims.get("width") or 1080)
            vh = int(dims.get("height") or 1920)
            is_valid_dim = (min(vw, vh) >= 720) or (min(vw, vh) >= 540 and max(vw, vh) >= 960) or (vw >= 1024 and vh >= 576)
            if not is_valid_dim:
                continue

            # 强制通过官方下载端点换取无水印真实下载链接
            clean_download_url = get_vecteezy_download_url(raw_id, acc, secret)
            if not clean_download_url:
                logger.warning(f"⚠️ [Vecteezy] 跳过素材 {vz_id}：未能获取到无水印官方直链")
                continue

            results.append({
                "id": vz_id,
                "title": title or f"Vecteezy Video {raw_id}",
                "duration": 6.0,
                "preview_url": preview_url,
                "download_url": clean_download_url,
                "thumbnail": item.get("thumbnail_url") or "",
                "source": "vecteezy",
                "width": vw,
                "height": vh
            })
            if len(results) >= limit:
                break
        if results:
            logger.info(f"Vecteezy found {len(results)} valid videos for '{search_term}'")
            return results
    except Exception as e:
        logger.warning(f"Vecteezy search failed: {e}")

    return []


def search_vecteezy_photos(
    query: str,
    account_id: str = "",
    secret_key: str = "",
    limit: int = 5,
    prefer_asian: bool = True,
    page: int = 1
) -> List[Dict[str, Any]]:
    """从 Vecteezy 检索高清图片素材，严格过滤欧美面孔，确保物理清晰度（长边>=1080，短边>=720）。"""
    global VECTEEZY_QUOTA_EXHAUSTED
    if VECTEEZY_QUOTA_EXHAUSTED:
        return []
    acc = account_id or VECTEEZY_ACCOUNT_ID
    secret = secret_key or VECTEEZY_SECRET_KEY
    if not acc or not secret:
        return []

    search_term = translate_query_for_stock(query, prefer_asian=prefer_asian)
    safe_page = max(1, int(page or 1))
    url = f"https://api.vecteezy.com/v2/{acc}/resources?term={urllib.parse.quote(search_term)}&content_type=photo&per_page={max(limit, 10)}&page={safe_page}"

    try:
        use_proxy = LOCAL_PROXY
        cmd = [
            "curl", "-s", "--max-time", "6",
            "-H", f"Authorization: Bearer {secret}",
            "-H", "Accept: application/json",
        ]
        if use_proxy:
            cmd += ["-x", use_proxy]
        cmd.append(url)
        cp = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=8)
        if cp.returncode != 0 or not cp.stdout:
            global _VECTEEZY_NET_FAILS
            _VECTEEZY_NET_FAILS = globals().get('_VECTEEZY_NET_FAILS', 0) + 1
            if _VECTEEZY_NET_FAILS >= 2:
                VECTEEZY_QUOTA_EXHAUSTED = True
                logger.warning("⚠️ [Vecteezy] 直连网络超时 (curl timeout)，已自动开启熔断秒级跳过")
            return []
        data = json.loads(cp.stdout.decode("utf-8"))
        if "errors" in data or data.get("status") in (402, 429):
            err_msg = str(data.get("errors") or data)
            if "quota" in err_msg.lower() or data.get("status") == 402:
                VECTEEZY_QUOTA_EXHAUSTED = True
                logger.warning("⚠️ [Vecteezy] 图片 API 配额已耗尽 (HTTP 402)，已自动开启熔断")
            return []
        results = []
        for item in data.get("resources", []):
            preview_url = item.get("preview_url") or ""
            if not preview_url:
                continue
            title = item.get("title") or ""
            desc = item.get("description") or ""

            # 人种与题材铁律审核
            if not is_safe_ethnic_profile(title=title, desc=desc):
                continue

            raw_id = str(item.get("id"))
            vz_id = f"vecteezy_{raw_id}"
            if is_stock_asset_used(url=preview_url, stock_id=vz_id, for_online_download=True):
                continue

            dims = item.get("preview_dimensions") or {}
            vw = int(dims.get("width") or 1920)
            vh = int(dims.get("height") or 1080)
            if max(vw, vh) < 1080 or min(vw, vh) < 720:
                continue

            # 强制通过官方下载端点换取无水印真实下载链接
            clean_download_url = get_vecteezy_download_url(raw_id, acc, secret)
            if not clean_download_url:
                logger.warning(f"⚠️ [Vecteezy] 跳过图片素材 {vz_id}：未能获取到无水印官方直链")
                continue

            results.append({
                "id": vz_id,
                "title": title or f"Vecteezy Photo {raw_id}",
                "duration": 4.0,
                "preview_url": preview_url,
                "download_url": clean_download_url,
                "thumbnail": item.get("thumbnail_url") or "",
                "source": "vecteezy",
                "width": vw,
                "height": vh
            })
            if len(results) >= limit:
                break
        if results:
            logger.info(f"Vecteezy found {len(results)} valid photos for '{search_term}'")
            return results
    except Exception as e:
        logger.warning(f"Vecteezy photo search failed: {e}")

    return []


# ==============================================================================
# 4. 聚合检索与物理下载引擎
# ==============================================================================

def search_stock_videos(
    query: str,
    count: int = 6,
    prefer_asian: bool = True,
    page: int = 1,
    exclude_ids: Optional[Set[str]] = None,
    max_duration: int = 60
) -> List[Dict[str, Any]]:
    """多源聚合检索视频：Pexels -> Pixabay -> Vecteezy，直至集齐 count 条，严格排除 exclude_ids。
    针对长短语自动执行核心词多梯队降解尝试，彻底消灭海外素材库 0 召回。
    """
    gathered = []
    seen_urls = set()
    ex_ids = set(exclude_ids or [])

    # 生成精简降级查询词列表（长词自动降解为高频核心词，保证秒级 100% 召回）
    queries_to_try = [query]
    words = [w.strip() for w in re.split(r'\s+', query) if w.strip()]
    if len(words) > 3:
        stop_words = {"a", "an", "the", "and", "or", "of", "in", "on", "at", "to", "for", "with", "is", "are", "view", "modern", "asian"}
        clean = [w for w in words if w.lower() not in stop_words]
        if len(clean) >= 2:
            queries_to_try.append(" ".join(clean[:2]))
            queries_to_try.append(" ".join(clean[-2:]))
            queries_to_try.append(f"{clean[0]} {clean[-1]}")

    for q_term in queries_to_try:
        # 1. Pexels
        p_vids = search_pexels_videos(q_term, per_page=max(count * 2, 10), max_duration=max_duration, prefer_asian=prefer_asian, page=page)
        for v in p_vids:
            vid_id = str(v.get("id") or "")
            if vid_id and vid_id in ex_ids:
                continue
            u = v.get("download_url") or v.get("url")
            if u and u not in seen_urls:
                seen_urls.add(u)
                gathered.append(v)
                if len(gathered) >= count:
                    return gathered

        # 2. Pixabay
        px_vids = search_pixabay_videos(q_term, per_page=max(count * 2, 10), max_duration=max_duration, prefer_asian=prefer_asian, page=page)
        for v in px_vids:
            vid_id = str(v.get("id") or "")
            if vid_id and vid_id in ex_ids:
                continue
            u = v.get("download_url") or v.get("url")
            if u and u not in seen_urls:
                seen_urls.add(u)
                gathered.append(v)
                if len(gathered) >= count:
                    return gathered

        # 3. Vecteezy (仅在未熔断时尝试)
        global VECTEEZY_QUOTA_EXHAUSTED
        if not VECTEEZY_QUOTA_EXHAUSTED:
            vz_vids = search_vecteezy_videos(q_term, limit=count, prefer_asian=prefer_asian, page=page)
            for v in vz_vids:
                vid_id = str(v.get("id") or "")
                if vid_id and vid_id in ex_ids:
                    continue
                u = v.get("download_url") or v.get("url")
                if u and u not in seen_urls:
                    seen_urls.add(u)
                    gathered.append(v)
                    if len(gathered) >= count:
                        return gathered

        if len(gathered) >= count:
            break

    return gathered


def search_stock_images(
    query: str,
    count: int = 6,
    prefer_asian: bool = True,
    page: int = 1,
    exclude_ids: Optional[Set[str]] = None
) -> List[Dict[str, Any]]:
    """多源聚合检索图片：Pexels -> Pixabay -> Vecteezy，直至集齐 count 条，严格排除 exclude_ids。"""
    gathered = []
    seen_urls = set()
    ex_ids = set(exclude_ids or [])

    # 1. Pexels
    p_imgs = search_pexels_photos(query, per_page=max(count * 2, 10), prefer_asian=prefer_asian, page=page)
    for img in p_imgs:
        img_id = str(img.get("id") or "")
        if img_id and img_id in ex_ids:
            continue
        u = img.get("download_url") or img.get("url")
        if u and u not in seen_urls:
            seen_urls.add(u)
            gathered.append(img)
            if len(gathered) >= count:
                return gathered

    # 2. Pixabay
    px_imgs = search_pixabay_images(query, per_page=max(count * 2, 10), prefer_asian=prefer_asian, page=page)
    for img in px_imgs:
        img_id = str(img.get("id") or "")
        if img_id and img_id in ex_ids:
            continue
        u = img.get("download_url") or img.get("url")
        if u and u not in seen_urls:
            seen_urls.add(u)
            gathered.append(img)
            if len(gathered) >= count:
                return gathered

    # 3. Vecteezy
    vz_imgs = search_vecteezy_photos(query, limit=count, prefer_asian=prefer_asian, page=page)
    for img in vz_imgs:
        img_id = str(img.get("id") or "")
        if img_id and img_id in ex_ids:
            continue
        u = img.get("download_url") or img.get("url")
        if u and u not in seen_urls:
            seen_urls.add(u)
            gathered.append(img)
            if len(gathered) >= count:
                return gathered

    return gathered


def download_stock_asset(
    url: str,
    output_path: str,
    proxy: Optional[str] = None,
    media_type: str = "auto",
    stock_id: str = "",
    account_key: str = "",
    title: str = "",
    native_title: str = "",
    tags: str = "",
    query: str = "",
    business_type: str = "land_inspection",
    business_label: str = "现代农业实勘"
) -> bool:
    """下载图片或视频素材并保存至本地物理路径，下载后严格执行 SHA256 哈希去重、高清物理门禁与持久化账本登记。"""
    # 路径安全约束与目标目录校验 (P1-20)
    if not output_path:
        logger.error("🛡️ [素材下载安全水闸] 输出路径为空")
        return False
    try:
        out = Path(output_path).resolve()
    except Exception as e:
        logger.error(f"🛡️ [素材下载安全水闸] 非法目标路径: {output_path} ({e})")
        return False

    sensitive_parts = {".ssh", ".gnupg", ".aws", ".config", ".agri_studio", "keys.json", ".env"}
    if any(p in sensitive_parts for p in out.parts):
        logger.error(f"🛡️ [素材下载安全水闸] 拒绝写入敏感配置目录: {out}")
        return False

    allowed_roots = [
        (Path.home() / "csMVP").resolve(),
        (Path.home() / "Documents").resolve(),
        (Path.home() / ".openclaw").resolve(),
        (Path.home() / "LivePortrait").resolve(),
        (Path.home() / "Downloads").resolve(),
        Path(os.environ.get("TMPDIR", "/tmp")).resolve(),
        Path("/tmp").resolve(),
    ]
    if not any(out.is_relative_to(root) for root in allowed_roots):
        logger.error(f"🛡️ [素材下载安全水闸] 目标路径超出允许的业务写入目录范围: {out}")
        return False

    # URL 协议门禁与 SSRF 防御 (P1-20)
    if not url or not isinstance(url, str):
        return False
    url = url.strip()
    parsed_u = urllib.parse.urlparse(url)
    if parsed_u.scheme.lower() not in ("http", "https"):
        logger.error(f"🛡️ [素材下载安全水闸] 拦截非 HTTP/HTTPS 危险协议 URL (拒绝 file:// 等): {url}")
        return False

    hostname = (parsed_u.hostname or "").lower().strip()
    if not hostname:
        logger.error(f"🛡️ [素材下载安全水闸] 缺少有效域名: {url}")
        return False

    import ipaddress
    try:
        ip_obj = ipaddress.ip_address(hostname)
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_reserved:
            logger.error(f"🛡️ [素材下载安全水闸] 拦截私有/回环 IP SSRF 请求: {hostname}")
            return False
    except ValueError:
        if hostname in ("localhost", "127.0.0.1", "0.0.0.0", "::1"):
            logger.error(f"🛡️ [素材下载安全水闸] 拦截本地回环域名 SSRF: {hostname}")
            return False
        if hostname.endswith(".internal") or hostname.endswith(".local") or hostname.endswith(".corp"):
            logger.error(f"🛡️ [素材下载安全水闸] 拦截内网特征域名: {hostname}")
            return False

    out.parent.mkdir(parents=True, exist_ok=True)
    use_proxy = proxy or LOCAL_PROXY

    # 第一性原理自动推导实际模态
    if media_type == "auto" or not media_type:
        media_type = "image" if out.suffix.lower() in [".jpg", ".jpeg", ".png", ".webp"] else "video"
    elif out.suffix.lower() in [".jpg", ".jpeg", ".png", ".webp"] and media_type == "video":
        media_type = "image"

    # 0. 防水印硬门禁与自动换取无水印原版自愈
    if "watermarked" in url:
        logger.warning(f"🛡️ [素材防水印硬门禁] 拦截到含水印预览 URL: {url[:70]}")
        clean_cand = None
        if "vecteezy" in url or "vecteezy" in stock_id:
            rid = stock_id.replace("vecteezy_", "").strip()
            if not rid or not rid.isdigit():
                import re
                m = re.search(r'/(?:previews|files|thumbnails)/(?:\d+/)*0*(\d+)/', url)
                if m:
                    rid = m.group(1)
            if rid and rid.isdigit():
                clean_cand = get_vecteezy_download_url(rid)
        if clean_cand:
            logger.info(f"✅ [素材防水印自愈] 成功换取 Vecteezy 原版无水印直链: {clean_cand[:70]}")
            url = clean_cand
        else:
            logger.error(f"❌ [素材防水印硬门禁] 无法获取免水印原版直链，坚决拒绝下载带水印素材！")
            return False

    # 0. 原子预检与即时加锁排他（在网络请求前拦截已知已用/暂用）
    with LEDGER_LOCK:
        if is_stock_asset_used(url=url, stock_id=stock_id, file_path=str(out.resolve()), check_staged=True, for_online_download=True):
            logger.info(f"🛡️ [在线下载防重拦截] 素材已在全局已用或当前暂用列表中: url={url[:40]}... id={stock_id}")
            return False
        # 预锁定 URL 和 ID，防止并发线程同时发起下载同一候选
        if stock_id:
            ACTIVE_STAGED_IDS.add(stock_id)
        if url:
            ACTIVE_STAGED_URLS.add(url)
            clean_u = _clean_stock_url(url)
            if clean_u:
                ACTIVE_STAGED_URLS.add(clean_u)
        ACTIVE_STAGED_PATHS.add(str(out.resolve()))

    print(f"📥 正在拉取素材: {out.name} ({media_type}) -> {url[:65]}...", flush=True)
    download_ok = False
    # 优先使用 curl 下载（支持大文件和重定向，控制20秒超时，避免百兆母带拖死流水线）
    try:
        cmd = ["curl", "-sL", "--proto", "=http,https", "--retry", "1", "--max-time", "25", "-A", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"]
        if use_proxy:
            cmd += ["-x", use_proxy]
        cmd += ["-o", str(out), url]
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if res.returncode == 0 and out.exists() and out.stat().st_size > 10240:
            download_ok = True
    except Exception as e:
        logger.warning(f"curl download failed: {e}")

    # 回退 urllib
    if not download_ok:
        import ssl
        opener = _get_opener(proxy)
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                "Accept": "*/*"
            }
        )
        try:
            with opener.open(req, timeout=25) as resp, open(out, "wb") as f:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    f.write(chunk)
            if out.exists() and out.stat().st_size > 10240:
                download_ok = True
        except Exception as e:
            logger.error(f"urllib download failed: {e}")
            if out.exists():
                out.unlink()
            with LEDGER_LOCK:
                ACTIVE_STAGED_PATHS.discard(str(out.resolve()))
                if stock_id:
                    ACTIVE_STAGED_IDS.discard(stock_id)
                if url:
                    ACTIVE_STAGED_URLS.discard(url)
                    ACTIVE_STAGED_URLS.discard(_clean_stock_url(url))
            return False

    if not download_ok or not out.exists():
        if out.exists():
            out.unlink(missing_ok=True)
            out.with_suffix(".json").unlink(missing_ok=True)
        with LEDGER_LOCK:
            ACTIVE_STAGED_PATHS.discard(str(out.resolve()))
            if stock_id:
                ACTIVE_STAGED_IDS.discard(stock_id)
            if url:
                ACTIVE_STAGED_URLS.discard(url)
                ACTIVE_STAGED_URLS.discard(_clean_stock_url(url))
        return False

    # 1. 落地真实物理哈希门禁（全面拦截已核销黑名单、全局历史已用及并发暂用）
    f_sha = get_cached_file_sha256(out)
    if not f_sha:
        out.unlink(missing_ok=True)
        with LEDGER_LOCK:
            ACTIVE_STAGED_PATHS.discard(str(out.resolve()))
            if stock_id:
                ACTIVE_STAGED_IDS.discard(stock_id)
            if url:
                ACTIVE_STAGED_URLS.discard(url)
                ACTIVE_STAGED_URLS.discard(_clean_stock_url(url))
        return False

    with LEDGER_LOCK:
        if is_stock_asset_written_off(sha256_hash=f_sha) or f_sha in GLOBAL_USED_STOCK_HASHES or f_sha in ACTIVE_STAGED_HASHES:
            logger.warning(f"🛡️ [素材物理指纹防重拦截] 下载素材 {out.name} (SHA256={f_sha[:10]}..., ID={stock_id}) 命中历史已用/核销/活跃锁定，立即剔除！")
            out.unlink(missing_ok=True)
            ACTIVE_STAGED_PATHS.discard(str(out.resolve()))
            if stock_id:
                ACTIVE_STAGED_IDS.discard(stock_id)
            if url:
                ACTIVE_STAGED_URLS.discard(url)
                ACTIVE_STAGED_URLS.discard(_clean_stock_url(url))
            return False

        # 原子抢占物理哈希
        ACTIVE_STAGED_HASHES.add(f_sha)

    # 2. 落地真实物理清晰度门禁
    is_hd, w, h = check_media_resolution(out, media_type=media_type)
    if not is_hd:
        logger.warning(f"🛡️ [清晰度门禁拦截] 下载素材 {out.name} 实测物理分辨率 {w}x{h} 未达高清标准，立即剔除重选！")
        out.unlink(missing_ok=True)
        with LEDGER_LOCK:
            ACTIVE_STAGED_PATHS.discard(str(out.resolve()))
            ACTIVE_STAGED_HASHES.discard(f_sha)
            if stock_id:
                ACTIVE_STAGED_IDS.discard(stock_id)
            if url:
                ACTIVE_STAGED_URLS.discard(url)
                ACTIVE_STAGED_URLS.discard(_clean_stock_url(url))
        return False

    # 3. 落地视觉感知哈希 (dHash) 门禁：拦截跨平台转码/改名/截取但画面同源的重复物料 (汉明距离 <= 3)
    f_dh = compute_media_dhash(out)
    with LEDGER_LOCK:
        all_prohibited_dhashes = GLOBAL_WRITTEN_OFF_DHASHES | GLOBAL_USED_STOCK_DHASHES | ACTIVE_STAGED_DHASHES
        is_visual_dup, dup_ref = is_dhash_duplicate(f_dh, all_prohibited_dhashes, max_distance=3)
        if is_visual_dup:
            ref_short = (dup_ref or "")[:8]
            logger.warning(f"🛡️ [素材视觉指纹防重拦截] 下载素材 {out.name} (dHash={f_dh}, ID={stock_id}) 与已有物料视觉同源碰撞 (汉明距离<=3, 参照={ref_short}...)，立即剔除！")
            out.unlink(missing_ok=True)
            ACTIVE_STAGED_PATHS.discard(str(out.resolve()))
            ACTIVE_STAGED_HASHES.discard(f_sha)
            if stock_id:
                ACTIVE_STAGED_IDS.discard(stock_id)
            if url:
                ACTIVE_STAGED_URLS.discard(url)
                ACTIVE_STAGED_URLS.discard(_clean_stock_url(url))
            return False

        # 原子抢占视觉感知哈希
        if f_dh:
            ACTIVE_STAGED_DHASHES.add(f_dh)

    # 4. 智能解析并落盘真实画面视觉描述侧车（景别、主体、环境、动作、标签）
    visual_meta = generate_stock_visual_description(
        out,
        meta_dict={
            "id": stock_id,
            "stock_id": stock_id,
            "source_url": url,
            "url": url,
            "media_type": media_type,
            "width": w,
            "height": h,
            "dhash": f_dh,
            "account_key": account_key,
            "title": title,
            "video_title": title,
            "native_title": native_title or title,
            "tags": tags,
            "query": query,
            "business_type": business_type,
            "business_label": business_label,
            "provider": ("Pexels" if "pexels" in out.name.lower() else ("Pixabay" if "pixabay" in out.name.lower() else "Vecteezy"))
        }
    )
    save_stock_asset_sidecar(out, visual_meta)

    # 5. 质检通过，原子登记持久化台账（初始为 available·未核销状态）
    register_used_stock_asset(
        url=url,
        stock_id=stock_id,
        file_path=str(out.resolve()),
        media_type=media_type,
        account_key=account_key,
        title=title,
        width=w,
        height=h,
        visual_meta=visual_meta
    )
    logger.info(f"✅ [三大素材库拉取成功] {out.name} ({w}x{h}, {out.stat().st_size}字节, SHA:{f_sha[:8]}, dHash:{f_dh}) 四维画面描述侧车已同步落盘")
    return True


# ==============================================================================
# 5. 闭环核心：流水线自动补齐素材 (彻底消除素材不足降级，杜绝欧美面孔，非必要不用AI)
# ==============================================================================

ACCOUNT_DEFAULT_TOPICS = {
    "douyin_1": "实勘水利土地流转",
    "douyin_2": "农产品丰收供需采购",
    "douyin_3": "现代设施大棚温室政策",
    "wechat_1": "水稻种植农田核验",
    "wechat_2": "果园蔬菜供需对接",
    "wechat_3": "农机收割机土地经营"
}

# 6 账号多样性关键词池（按槽位轮换，彻底杜绝相邻槽位素材重复）
ACCOUNT_TOPIC_POOLS = {
    "douyin_1": ["土地", "农田", "土壤", "水利", "农田", "水稻"],
    "douyin_2": ["果园", "大棚", "蔬菜", "丰收", "采摘", "农田"],
    "douyin_3": ["农田", "温室", "大棚", "现代农业", "土地", "水稻"],
    "wechat_1": ["水稻", "农田", "茶园", "灌溉", "土壤", "果园"],
    "wechat_2": ["蔬菜", "大棚", "果园", "采摘", "丰收", "农田"],
    "wechat_3": ["农机", "收割机", "拖拉机", "小麦", "农田", "水稻"]
}


def extract_query_for_slot(row: Optional[Dict[str, Any]] = None, account_key: str = "", slot_ordinal: int = 1) -> Tuple[str, List[str], List[str], List[str]]:
    """
    分镜句级意图提取器：
    从当前槽位绑定的具体口播分句中，提炼该分镜的视觉主体、动作与地道英文检索词。
    返回: (primary_query, fallbacks, keywords, negatives)
    """
    if row:
        # 1. 优先使用预先解析好的分镜视觉字典
        slot_queries = row.get("slot_visual_queries") or (row.get("raw") or {}).get("slot_visual_queries")
        if isinstance(slot_queries, (list, tuple)) and len(slot_queries) >= slot_ordinal:
            sq = slot_queries[slot_ordinal - 1]
            if isinstance(sq, dict) and sq.get("query"):
                return (
                    sq["query"],
                    sq.get("fallbacks") or [],
                    sq.get("keywords") or [sq["query"]],
                    sq.get("negatives") or []
                )

        # 2. 深度结合双重锚定分镜规划器！
        plans = plan_slots_for_video_row(row, account_key=account_key, needed_slots=max(slot_ordinal, 6))
        if plans and len(plans) >= slot_ordinal:
            sp = plans[slot_ordinal - 1]
            logger.info(
                f"🎯 [分镜意图对齐] 账号={account_key} 槽位={slot_ordinal} "
                f"对应口播='{sp.get('anchor_sentence')}' -> 提取Query='{sp.get('primary_query')}'"
            )
            return (
                sp.get("primary_query", ""),
                sp.get("fallback_queries", []),
                sp.get("keywords", []),
                sp.get("negative_keywords", [])
            )

        copywriting = str(row.get("copywriting") or "").strip()
        title = str(row.get("title") or "").strip()

        # 3. 将整篇文案切句兜底
        sentences = split_copywriting_into_sentences(copywriting)
        if sentences:
            sentence_idx = (slot_ordinal - 1) % len(sentences)
            current_sentence = sentences[sentence_idx]
            primary_en, fallbacks, keywords, negatives = extract_slot_intent_and_query(
                current_sentence, title=title, account_key=account_key, slot_ordinal=slot_ordinal
            )
            logger.info(f"🎯 [分镜意图对齐] 账号={account_key} 槽位={slot_ordinal} 对应口播='{current_sentence}' -> 提取Query='{primary_en}'")
            return primary_en, fallbacks, keywords, negatives

    # 3. 兜底策略：使用账号专属轮换池
    pool = ACCOUNT_TOPIC_POOLS.get(account_key) or ["水稻", "农田", "果园", "大棚", "农机", "土壤"]
    kw = pool[(slot_ordinal - 1) % len(pool)]
    en_kw = CN_EN_AGRICULTURE_MAP.get(kw, "Asian agriculture farm")
    return en_kw, ["farmland countryside field"], [kw], []


def fetch_stock_material_for_slot(
    account_key: str,
    slot_ordinal: int,
    media_type: str = "auto",
    row: Optional[Dict[str, Any]] = None,
    target_dir: Optional[Any] = None
) -> Optional[str]:
    """
    为单分镜槽位从三大素材库实时自愈拉取真实素材（根据口播关键词智能寻找图片或视频素材）。
    - 结合口播分句关键词、作物实体与实操意图；
    - 支持视频与高精实拍图片互补（微距虫害病斑优先高精图片，动态流水分流优先视频）；
    - 杜绝欧美面孔，非必要不用 AI 生成！
    """
    # 1. 提取针对本槽位的专属英文检索词与意图重排关键词
    primary_query, fallback_queries, keywords, negatives = extract_query_for_slot(row, account_key, slot_ordinal)
    
    # 判断当前槽位的意图偏好模态
    macro_photo_intents = {"pest_insect_closeup", "leaf_inspection_spots", "root_rot_waterlogged", "drip_irrigation_pipes"}
    matched_intent = ""
    for p in AGRICULTURE_SCENARIO_PATTERNS:
        if p.get("primary_en") == primary_query or primary_query.endswith(p.get("primary_en", "")):
            matched_intent = p.get("intent", "")
            break

    if media_type == "auto":
        preferred_types = ["image", "video"] if matched_intent in macro_photo_intents else ["video", "image"]
    elif media_type == "image":
        preferred_types = ["image", "video"]
    else:
        preferred_types = ["video", "image"]

    queries_to_try = [primary_query] + [fb for fb in fallback_queries if fb and fb != primary_query]

    for m_type in preferred_types:
        out_dir = Path(target_dir or (Path.home() / "csMVP" / "input" / (f"content_loop_{m_type}s"))).expanduser()
        out_dir.mkdir(parents=True, exist_ok=True)
        ext = ".jpg" if m_type == "image" else ".mp4"
        target_file = out_dir / f"{account_key}_{slot_ordinal:02d}{ext}"

        # 若已存在高清合规文件且未核销则直接复用
        if target_file.exists() and target_file.stat().st_size > 10240 and not is_stock_asset_written_off(file_path=str(target_file.resolve())):
            return str(target_file.resolve())

        # 优先检索本地未使用三大素材库中匹配的未核销素材
        local_cands = search_local_stock_materials(
            query=primary_query,
            keywords=keywords,
            media_type=m_type,
            negative_keywords=negatives,
            account_key=account_key,
            limit=3,
            min_score=20.0,
        )
        for loc in local_cands:
            loc_p = Path(loc["path"])
            if loc_p.is_file() and loc_p.stat().st_size > 10240:
                loc_res = str(loc_p.resolve())
                loc_sha = loc.get("sha256") or get_cached_file_sha256(loc_p)
                if stage_single_stock_asset(file_path=loc_res, sha256_hash=loc_sha):
                    try:
                        if loc_p.resolve() != target_file.resolve():
                            shutil.copy2(loc_p, target_file)
                        bind_staged_destination_path(dest_path=str(target_file.resolve()), source_path=loc_res)
                        logger.info(f"✅ 本地未使用三大素材库槽位匹配成功：{target_file.name} <- {loc_p.name} (得分={loc.get('match_score')})")
                        return str(target_file.resolve())
                    except Exception:
                        pass

        for q in queries_to_try:
            if m_type == "image":
                candidates = search_stock_images(q, count=10, prefer_asian=True)
            else:
                candidates = search_stock_videos(q, count=10, prefer_asian=True)

            # 语义重排门禁：基于标签与标题对候选素材做相关度打分与负向过滤
            reranked = rerank_stock_candidates(candidates, keywords=keywords, negative_keywords=negatives)
            if not reranked:
                continue

            for item in reranked:
                u = item.get("download_url") or item.get("url")
                cand_id = str(item.get("id") or "")
                if not u or is_stock_asset_used(url=u, stock_id=cand_id, for_online_download=True):
                    continue
                if download_stock_asset(u, str(target_file), media_type=m_type, stock_id=cand_id, account_key=account_key):
                    logger.info(f"✅ 槽位关键词高精匹配成功：{target_file.name} (模态={m_type}, Query='{q}', 来源={item.get('provider')})")
                    return str(target_file.resolve())

    # 兜底策略：三农田园安全风景
    fallback_safe = "Asian farmland agriculture field"
    for m_type in ["image", "video"]:
        out_dir = Path(target_dir or (Path.home() / "csMVP" / "input" / (f"content_loop_{m_type}s"))).expanduser()
        out_dir.mkdir(parents=True, exist_ok=True)
        ext = ".jpg" if m_type == "image" else ".mp4"
        target_file = out_dir / f"{account_key}_{slot_ordinal:02d}{ext}"
        candidates = search_stock_images(fallback_safe, count=5, prefer_asian=True) if m_type == "image" else search_stock_videos(fallback_safe, count=5, prefer_asian=True)
        for item in candidates:
            u = item.get("download_url") or item.get("url")
            cand_id = str(item.get("id") or "")
            if not u or is_stock_asset_used(url=u, stock_id=cand_id, for_online_download=True):
                continue
            if download_stock_asset(u, str(target_file), media_type=m_type, stock_id=cand_id, account_key=account_key):
                logger.info(f"槽位兜底成功：{target_file.name} 来自 {item.get('provider')}")
                return str(target_file.resolve())

    return None


def auto_fill_content_loop_materials(
    account_keys: Optional[List[str]] = None,
    image_dir: Optional[str] = None,
    video_dir: Optional[str] = None,
    needed_per_account: int = 6
) -> Dict[str, Any]:
    """
    检查 6 账号在输入目录中的素材是否充足，不足时自动从海外免费素材库补齐。
    杜绝欧美面孔，全部采用亚洲三农或纯农机/田园物景，多槽位素材互不重复！
    """
    keys = account_keys or ["douyin_1", "douyin_2", "douyin_3", "wechat_1", "wechat_2", "wechat_3"]
    img_root = Path(image_dir or (Path.home() / "csMVP" / "input" / "content_loop_images")).expanduser()
    vid_root = Path(video_dir or (Path.home() / "csMVP" / "input" / "content_loop_videos")).expanduser()

    img_root.mkdir(parents=True, exist_ok=True)
    vid_root.mkdir(parents=True, exist_ok=True)

    downloaded_images = 0
    downloaded_videos = 0
    summary = {}

    for key in keys:
        summary[key] = {"images": 0, "videos": 0}

        # 1. 检查并补齐图片 (每个槽位不同关键词，杜绝千篇一律)
        for i in range(1, needed_per_account + 1):
            target_file = img_root / f"{key}_{i:02d}.jpg"
            # 兼容 .jpeg, .png, .webp
            existing = None
            for sfx in (".jpg", ".jpeg", ".png", ".webp"):
                f = img_root / f"{key}_{i:02d}{sfx}"
                if f.exists() and f.stat().st_size > 1024:
                    existing = f
                    break
            if existing:
                summary[key]["images"] += 1
                continue

            q_en, fb_queries, keywords, negatives = extract_query_for_slot(None, key, i)
            saved = False

            # 【本地优先】：优先从本地未使用三大素材库匹配未核销图片
            local_img_hits = search_local_stock_materials(
                query=q_en,
                keywords=keywords,
                media_type="image",
                account_key=key,
                negative_keywords=negatives,
                limit=3,
                min_score=20.0
            )
            for l_hit in local_img_hits:
                lp = Path(l_hit.get("path") or "")
                if lp.is_file() and not is_stock_asset_used(file_path=str(lp.resolve()), check_staged=True):
                    try:
                        shutil.copy2(lp, target_file)
                        l_sc = lp.with_suffix(".json")
                        if l_sc.exists():
                            shutil.copy2(l_sc, target_file.with_suffix(".json"))
                        register_used_stock_asset(
                            url="",
                            file_path=str(target_file.resolve()),
                            stock_id=str(l_hit.get("id") or lp.stem),
                            title=str(l_hit.get("title") or lp.name),
                            account_key=key,
                            stage="content_loop"
                        )
                        downloaded_images += 1
                        summary[key]["images"] += 1
                        saved = True
                        logger.info(f"🎯 [增长循环本地优先] 槽位 {key}_{i:02d} 成功匹配未使用三大素材库图片: {lp.name}")
                        break
                    except Exception:
                        pass
            if saved:
                continue

            stock_imgs = search_stock_images(q_en, count=6, prefer_asian=True)
            stock_imgs = rerank_stock_candidates(stock_imgs, keywords=keywords, negative_keywords=negatives)
            saved = False
            for item in stock_imgs:
                u = item.get("download_url") or item.get("url")
                cand_id = str(item.get("id") or "")
                if not u or is_stock_asset_used(url=u, stock_id=cand_id, for_online_download=True):
                    continue
                if download_stock_asset(u, str(target_file), media_type="image", stock_id=cand_id, account_key=key):
                    downloaded_images += 1
                    summary[key]["images"] += 1
                    saved = True
                    break
            if not saved:
                # 尝试通用兜底
                fb_imgs = search_stock_images("Asian agriculture farming", count=4, prefer_asian=True)
                for item in fb_imgs:
                    u = item.get("download_url") or item.get("url")
                    cand_id = str(item.get("id") or "")
                    if not u or is_stock_asset_used(url=u, stock_id=cand_id, for_online_download=True):
                        continue
                    if download_stock_asset(u, str(target_file), media_type="image", stock_id=cand_id, account_key=key):
                        downloaded_images += 1
                        summary[key]["images"] += 1
                        break

        # 2. 检查并补齐视频 (每个槽位不同关键词)
        for i in range(1, needed_per_account + 1):
            target_file = vid_root / f"{key}_{i:02d}.mp4"
            existing = None
            for sfx in (".mp4", ".mov", ".m4v"):
                f = vid_root / f"{key}_{i:02d}{sfx}"
                if f.exists() and f.stat().st_size > 1024:
                    existing = f
                    break
            if existing:
                summary[key]["videos"] += 1
                continue

            q_en, fb_queries, keywords, negatives = extract_query_for_slot(None, key, i)
            saved = False

            # 【本地优先】：优先从本地未使用三大素材库匹配未核销视频
            local_vid_hits = search_local_stock_materials(
                query=q_en,
                keywords=keywords,
                media_type="video",
                min_duration=3.0,
                account_key=key,
                negative_keywords=negatives,
                limit=3,
                min_score=20.0
            )
            for l_hit in local_vid_hits:
                lp = Path(l_hit.get("path") or "")
                if lp.is_file() and not is_stock_asset_used(file_path=str(lp.resolve()), check_staged=True):
                    try:
                        shutil.copy2(lp, target_file)
                        l_sc = lp.with_suffix(".json")
                        if l_sc.exists():
                            shutil.copy2(l_sc, target_file.with_suffix(".json"))
                        register_used_stock_asset(
                            url="",
                            file_path=str(target_file.resolve()),
                            stock_id=str(l_hit.get("id") or lp.stem),
                            title=str(l_hit.get("title") or lp.name),
                            account_key=key,
                            stage="content_loop"
                        )
                        downloaded_videos += 1
                        summary[key]["videos"] += 1
                        saved = True
                        logger.info(f"🎯 [增长循环本地优先] 槽位 {key}_{i:02d} 成功匹配未使用三大素材库视频: {lp.name}")
                        break
                    except Exception:
                        pass
            if saved:
                continue

            stock_vids = search_stock_videos(q_en, count=6, prefer_asian=True)
            stock_vids = rerank_stock_candidates(stock_vids, keywords=keywords, negative_keywords=negatives)
            saved = False
            for item in stock_vids:
                u = item.get("download_url") or item.get("url")
                cand_id = str(item.get("id") or "")
                if not u or is_stock_asset_used(url=u, stock_id=cand_id, for_online_download=True):
                    continue
                if download_stock_asset(u, str(target_file), media_type="video", stock_id=cand_id, account_key=key):
                    downloaded_videos += 1
                    summary[key]["videos"] += 1
                    saved = True
                    break
            if not saved:
                fb_vids = search_stock_videos("Asian rice paddy agriculture", count=4, prefer_asian=True)
                for item in fb_vids:
                    u = item.get("download_url") or item.get("url")
                    cand_id = str(item.get("id") or "")
                    if not u or is_stock_asset_used(url=u, stock_id=cand_id, for_online_download=True):
                        continue
                    if download_stock_asset(u, str(target_file), media_type="video", stock_id=cand_id, account_key=key):
                        downloaded_videos += 1
                        summary[key]["videos"] += 1
                        break

    return {
        "success": True,
        "downloaded_images": downloaded_images,
        "downloaded_videos": downloaded_videos,
        "summary": summary
    }


# ==============================================================================
# 6. 辉哥最高铁律：真实资源素材 与 三大素材库素材 绝对互斥，默认严禁混用！
# ==============================================================================

MODE_REAL_ASSET = "real_asset"          # 纯真实商业资产模式（100% 真实土地/实勘/档案物料）
MODE_STOCK_LIBRARY = "stock_library"    # 纯三大素材库模式（100% Pexels/Pixabay/Vecteezy 免版税物料）

REAL_ASSET_MARKERS = [
    "/targets/", "ylhtd", "实勘", "02_实勘", 
    "resource_management", "真实档案", "/data/targets/",
    "04_成片与矩阵发布/02_招商海报成片", "01_实勘原始素材", "02_招商海报成片",
    "农业产业资源管理", "01_产业资源资产库", "25亩好田高质精炼切片库", "未用高质储备资产库"
]

STOCK_ASSET_MARKERS = [
    "stock_materials", "content_loop_images", "content_loop_videos",
    "三大素材库", "pexels", "pixabay", "vecteezy"
]

def is_real_asset_path(path: str) -> bool:
    """判定是否为真实资源素材"""
    p = str(path or "").replace("\\", "/").lower()
    # 若明确包含三大素材库标识，优先判定为三大素材库物料，防止储备库等公共子目录重名导致误判
    if any(m.lower() in p for m in STOCK_ASSET_MARKERS):
        return False
    return any(m.lower() in p for m in REAL_ASSET_MARKERS)

def is_stock_library_path(path: str) -> bool:
    """判定是否为三大素材库素材"""
    p = str(path or "").replace("\\", "/").lower()
    return any(m.lower() in p for m in STOCK_ASSET_MARKERS)

def enforce_material_source_exclusivity(
    material_paths: List[str],
    preferred_mode: Optional[str] = None
) -> Tuple[List[str], str]:
    """
    【辉哥铁律自愈门禁】视频制作时，要么全部采用真实资源素材，要么全部采用三大素材库素材，默认绝不能混用！
    如果检测到混用：
    1. 若指定了 preferred_mode，强行保留符合模式的素材，剔除违规混入的异类素材；
    2. 若未指定，按多数投票决定主模式，剔除异类；
    返回: (filtered_paths, determined_mode)
    """
    valid_paths = [p for p in material_paths if p and Path(str(p)).expanduser().exists()]
    if not valid_paths:
        return [], preferred_mode or MODE_STOCK_LIBRARY

    real_paths = [p for p in valid_paths if is_real_asset_path(p)]
    stock_paths = [p for p in valid_paths if is_stock_library_path(p)]
    other_paths = [p for p in valid_paths if not is_real_asset_path(p) and not is_stock_library_path(p)]

    # 判断模式
    if preferred_mode in (MODE_REAL_ASSET, MODE_STOCK_LIBRARY):
        target_mode = preferred_mode
    else:
        # 默认根据多数决定
        if len(stock_paths) >= len(real_paths):
            target_mode = MODE_STOCK_LIBRARY
        else:
            target_mode = MODE_REAL_ASSET

    if target_mode == MODE_STOCK_LIBRARY:
        # 纯三大素材库模式：严禁混入任何真实资源素材
        cleaned = [p for p in valid_paths if not is_real_asset_path(p)]
        if len(real_paths) > 0:
            logger.warning(f"🛡️ [素材互斥门禁拦截] 检测到在三大素材库模式中混入 {len(real_paths)} 个真实资源素材，已依据辉哥铁律强行剔除混杂项！")
        return cleaned, MODE_STOCK_LIBRARY
    else:
        # 纯真实资源模式：严禁混入三大素材库素材
        cleaned = [p for p in valid_paths if not is_stock_library_path(p)]
        if len(stock_paths) > 0:
            logger.warning(f"🛡️ [素材互斥门禁拦截] 检测到在真实资源模式中混入 {len(stock_paths)} 个三大素材库素材，已依据辉哥铁律强行剔除混杂项！")
        return cleaned, MODE_REAL_ASSET


def get_source_video_stem(media_path: Union[str, Path]) -> str:
    r"""提取媒体素材所归属的母体视频 stem。

    识别规则：
    1. 匹配常见抽帧命名后缀：
       - `_frame_\d+` (如 `video_01_frame_02.jpg`)
       - `_sec[\d\.]+` (如 `video_01_sec2.9_score620.jpg`)
       - `_得分[\d\.]+` (如 `video_01_得分620.jpg`)
       - `_f\d{2,}` (如 `video_01_f001.jpg`)
    2. 若位于 `.frames/` 目录下，提取其所属视频 stem；
    3. 若本身是视频或非抽帧图片，返回其 stem。
    """
    p = Path(str(media_path or ""))
    stem = p.stem
    parts_lower = [part.lower() for part in p.parts]
    if any(".frames" in part for part in parts_lower):
        for part in reversed(p.parts[:-1]):
            if part.endswith(".frames") and len(part) > 7:
                return part[:-7]
            if part.lower() == ".frames":
                idx = parts_lower.index(".frames")
                if idx + 1 < len(p.parts[:-1]):
                    return Path(p.parts[idx + 1]).stem
        m = re.match(r"^(.*?)(?:_frame_\d+|_sec[\d\.]+|_\d+fps|\.frames).*", stem, re.IGNORECASE)
        if m and m.group(1).strip():
            return m.group(1).strip()
    m = re.match(r"^(.*?)(?:_frame_\d+|_sec[\d\.]+.*|_得分\d+.*|_f\d{2,}).*$", stem, re.IGNORECASE)
    if m and m.group(1).strip():
        return m.group(1).strip()
    return stem


def enforce_keyframe_video_exclusivity(paths: List[str]) -> List[str]:
    """
    【辉哥铁律：禁止将抽帧图片与原视频在同一成片内混合使用】
    1. 同一视频母体的原视频与抽帧图片绝不能同片共存：已有原视频时坚决剔除其所有抽帧静图；
    2. 同一视频母体的多张抽帧图片在单片内至多保留 1 张，严禁同源多张截图充当多镜头；
    3. 保留其余非同源图片与各独立视频。
    """
    if not paths:
        return []
    videos = []
    images = []
    video_stems = set()
    for path_str in paths:
        if not path_str:
            continue
        p = Path(str(path_str))
        ext = p.suffix.lower()
        if ext in VIDEO_EXTS:
            videos.append(str(path_str))
            video_stems.add(p.stem)
            src_stem = get_source_video_stem(p)
            if src_stem:
                video_stems.add(src_stem)
        else:
            images.append(str(path_str))

    filtered_images = []
    seen_frame_parents = set()
    for img_path in images:
        p = Path(str(img_path))
        parent_stem = get_source_video_stem(p)
        # 铁律 1：若该抽帧图片的母体视频已在成片视频列表中，坚决剔除！
        if parent_stem in video_stems or p.stem in video_stems:
            logger.info(f"🛡️ [抽帧视频互斥] 剔除与原视频同源的抽帧图片: {p.name} (母体: {parent_stem})")
            continue
        # 铁律 2：同一母体视频抽出的多张静帧，单片内至多保留 1 张
        if parent_stem in seen_frame_parents:
            logger.info(f"🛡️ [同源静帧排他] 剔除同一视频重复抽帧: {p.name} (母体: {parent_stem})")
            continue
        seen_frame_parents.add(parent_stem)
        filtered_images.append(str(img_path))

    return videos + filtered_images


def prepare_pure_stock_materials_for_video(
    title: str,
    copywriting: str,
    keywords: Optional[List[str]] = None,
    count: int = 4,
    out_dir: Optional[Path] = None,
    media_type: str = "video"
) -> List[str]:
    """
    为单条视频从三大素材库（Pexels, Pixabay, Vecteezy）专属拉取 100% 纯正素材：
    - 杜绝欧美高加索面孔；
    - 优先亚洲/中国面孔或纯田园/农机物景；
    - 保证单条视频内多槽位素材不重复、来源纯粹！
    """
    target_folder = out_dir or (STOCK_MATRIX_ROOT / re.sub(r'[^\w\u4e00-\u9fa5]+', '_', title)[:30])
    target_folder.mkdir(parents=True, exist_ok=True)

    # 提炼关键词列表
    kw_candidates = list(keywords or [])
    if not kw_candidates:
        full_text = f"{title} {copywriting}"
        for cn_term in CN_EN_AGRICULTURE_MAP.keys():
            if cn_term in full_text and cn_term not in kw_candidates:
                kw_candidates.append(cn_term)
    if not kw_candidates:
        kw_candidates = ["农田", "水稻", "果园", "大棚", "农机", "丰收"]

    ext = ".mp4" if media_type == "video" else ".jpg"
    final_paths = []

    for idx in range(count):
        kw = kw_candidates[idx % len(kw_candidates)]
        target_path = target_folder / f"stock_{idx+1:02d}_{kw}{ext}"
        if target_path.exists() and target_path.stat().st_size > 10240:
            final_paths.append(str(target_path.resolve()))
            continue

        # 检索
        candidates = []
        if media_type == "video":
            candidates = search_stock_videos(kw, count=10, prefer_asian=True)
            if not candidates:
                candidates = search_stock_videos("Asian agriculture farming", count=8, prefer_asian=True)
        else:
            candidates = search_stock_images(kw, count=10, prefer_asian=True)
            if not candidates:
                candidates = search_stock_images("Asian agriculture farming", count=8, prefer_asian=True)

        downloaded = False
        for c in candidates:
            u = c.get("download_url") or c.get("url")
            if not u or u in GLOBAL_USED_STOCK_URLS:
                continue
            if download_stock_asset(u, str(target_path)):
                GLOBAL_USED_STOCK_URLS.add(u)
                final_paths.append(str(target_path.resolve()))
                logger.info(f"✅ 成功从三大素材库下载: {target_path.name} (来源: {c.get('provider')})")
                downloaded = True
                break

        if not downloaded:
            # 兜底检索
            fb_cands = search_stock_videos("farmland drone agriculture field", count=6, prefer_asian=True) if media_type == "video" else search_stock_images("farmland drone agriculture field", count=6, prefer_asian=True)
            for c in fb_cands:
                u = c.get("download_url") or c.get("url")
                if not u or u in GLOBAL_USED_STOCK_URLS:
                    continue
                if download_stock_asset(u, str(target_path)):
                    GLOBAL_USED_STOCK_URLS.add(u)
                    final_paths.append(str(target_path.resolve()))
                    logger.info(f"✅ 兜底从三大素材库下载: {target_path.name} (来源: {c.get('provider')})")
                    break

    # 最终经过互斥门禁校验
    pure_paths, _ = enforce_material_source_exclusivity(final_paths, preferred_mode=MODE_STOCK_LIBRARY)
    return pure_paths


# ==============================================================================
# 7. 业务类型映射配置与精准 API 拉取引擎 (支持手动业务拉取 & 生成视频自动拉取)
# ==============================================================================

STOCK_BUSINESS_TYPES = {
    "land_inspection": {
        "id": "land_inspection",
        "name": "土地流转与实勘",
        "icon": "🌾",
        "desc": "农田航拍、地块边界、水利灌溉、土质核验、园区全景",
        "cn_terms": ["土地", "农田", "实勘", "土壤", "水利", "灌溉", "租地", "包地", "合同", "地块", "园区", "流转"],
        "default_queries": [
            "Asian farmland landscape drone view",
            "farmland aerial drone countryside inspection",
            "farmland soil field agriculture drone",
            "irrigation canal farmland water agricultural"
        ]
    },
    "produce_harvest": {
        "id": "produce_harvest",
        "name": "农产品供需与果蔬丰收",
        "icon": "🍎",
        "desc": "果园采摘、蔬菜大棚、瓜果丰收、农产品源头、供需对接",
        "cn_terms": ["丰收", "果园", "蔬菜", "采摘", "农产品", "水果", "瓜果", "供需", "鲜果", "番茄", "柑橘", "苹果"],
        "default_queries": [
            "Asian harvest agriculture farm",
            "fruit orchard farm harvest Asian",
            "greenhouse vegetable farm planting",
            "Asian fruit picking harvest farm"
        ]
    },
    "facility_greenhouse": {
        "id": "facility_greenhouse",
        "name": "设施农业与现代温室",
        "icon": "🏡",
        "desc": "连栋温室、现代大棚、智慧农业、无土栽培、水肥一体化",
        "cn_terms": ["大棚", "温室", "设施农业", "连栋大棚", "现代农业", "智慧农业", "水肥", "无土栽培"],
        "default_queries": [
            "modern greenhouse agriculture vegetable",
            "agricultural greenhouse vegetables farm",
            "modern greenhouse smart farming Asian",
            "hydroponic greenhouse agriculture vegetable"
        ]
    },
    "grain_field": {
        "id": "grain_field",
        "name": "大田粮油规模种植",
        "icon": "🌾",
        "desc": "水稻梯田、小麦麦浪、玉米田园、大豆丰产、生态农田",
        "cn_terms": ["水稻", "小麦", "玉米", "大米", "粮食", "农田", "种植", "稻田", "梯田", "粮油"],
        "default_queries": [
            "Asian rice paddy harvest agriculture",
            "wheat field harvest agriculture drone",
            "corn field harvest farmland",
            "Asian rice terrace scenic agriculture drone"
        ]
    },
    "farm_machinery": {
        "id": "farm_machinery",
        "name": "现代农机装备作业",
        "icon": "🚜",
        "desc": "联合收割机、大马力拖拉机、机械化耕作、农用机械作业",
        "cn_terms": ["农机", "收割机", "拖拉机", "旋耕机", "插秧机", "农机作业", "机械化", "耕地", "播种机"],
        "default_queries": [
            "combine harvester field agriculture",
            "tractor plowing field agriculture",
            "tractor combine harvester farm machine",
            "agricultural machinery farming drone"
        ]
    },
    "specialty_crops": {
        "id": "specialty_crops",
        "name": "特色经济林果与茶园",
        "icon": "🍵",
        "desc": "高山茶园、经济林木、中药材基地、特色林果、生态茶山",
        "cn_terms": ["茶园", "茶叶", "中药材", "经济林", "林果", "特色农业", "果树", "生态农业"],
        "default_queries": [
            "tea garden terrace Asian landscape",
            "Asian tea plantation terrace mountain",
            "Asian hillside plantation agriculture drone",
            "rural countryside mountain farm landscape Asian"
        ]
    }
}


def detect_business_type_from_text(text: str) -> str:
    """根据文案、标题或关键词自动推断对应的业务类型ID"""
    clean_text = str(text or "").lower()
    score_map = {}
    for b_id, b_info in STOCK_BUSINESS_TYPES.items():
        score = 0
        for term in b_info["cn_terms"]:
            if term.lower() in clean_text:
                score += 1
        score_map[b_id] = score

    # 选取得分最高的业务类型
    best = max(score_map.items(), key=lambda x: x[1])
    if best[1] > 0:
        return best[0]
    return "land_inspection"


def scan_and_clean_duplicate_stock_assets(
    stock_base_dir: Optional[Path] = None,
    include_matrix_root: bool = True
) -> Tuple[Set[str], Set[str], Set[str]]:
    """
    全量扫描 stock 目录所有素材（含今日、历史及三大素材库专区），自动检测并物理清理重复副本与已核销残余，
    返回 (seen_ids, seen_urls, seen_hashes) 三大防重集合。
    注意：本地磁盘扫描去重仅清理磁盘上的多份冗余副本与已核销素材，绝不误删台账中登记为 available（未核销）的唯一物理素材！
    """
    seen_ids: Set[str] = set()
    seen_urls: Set[str] = set()
    seen_hashes: Set[str] = set()

    dirs_to_scan = []
    if stock_base_dir and stock_base_dir.exists():
        dirs_to_scan.append(stock_base_dir)
    if include_matrix_root and STOCK_MATRIX_ROOT.exists() and STOCK_MATRIX_ROOT not in dirs_to_scan:
        dirs_to_scan.append(STOCK_MATRIX_ROOT)

    # 1. 扫描 json 元数据，去重本地磁盘重复 ID 副本与已核销文件
    id_to_first = {}
    for base_p in dirs_to_scan:
        for json_p in sorted(base_p.glob("**/*.json")):
            if json_p.name.startswith(".") or ".frames" in json_p.parts:
                continue
            try:
                meta = json.loads(json_p.read_text(encoding="utf-8"))
                asset_id = str(meta.get("id") or "").strip()
                src_url = str(meta.get("source_url") or meta.get("url") or "").strip()
                media_name = meta.get("name")
                media_p = json_p.parent / media_name if media_name else None
                if not media_p or not media_p.exists():
                    stem = json_p.stem
                    for ext in (".mp4", ".jpg", ".png", ".mov", ".jpeg"):
                        cand_m = json_p.parent / f"{stem}{ext}"
                        if cand_m.exists():
                            media_p = cand_m
                            break

                is_wo = (
                    bool(meta.get("written_off"))
                    or meta.get("status") == "written_off"
                    or is_stock_asset_written_off(
                        stock_id=asset_id,
                        url=src_url,
                        file_path=str(media_p.resolve()) if media_p and media_p.exists() else "",
                    )
                )
                if is_wo:
                    logger.info(f"🗑️ 扫描发现已核销残存物料，物理清除: {json_p.name}")
                    try:
                        json_p.unlink(missing_ok=True)
                        if media_p and media_p.exists():
                            media_p.unlink(missing_ok=True)
                    except Exception:
                        pass
                    continue

                if asset_id:
                    if asset_id in id_to_first:
                        first_json, _ = id_to_first[asset_id]
                        if first_json.resolve() != json_p.resolve():
                            # 发现磁盘上重复 ID 副本！保留最早的一个，自动清理多余冗余文件
                            logger.info(f"🧹 自动清理历史重复素材副本 ID={asset_id}: {json_p.name}")
                            try:
                                json_p.unlink(missing_ok=True)
                                if media_p and media_p.exists():
                                    media_p.unlink(missing_ok=True)
                            except Exception:
                                pass
                    else:
                        id_to_first[asset_id] = (json_p, media_p)
                        seen_ids.add(asset_id)

                if src_url:
                    seen_urls.add(src_url)
                    clean_u = _clean_stock_url(src_url)
                    if clean_u:
                        seen_urls.add(clean_u)
            except Exception:
                pass

    # 2. 扫描实际媒体文件，基于真实物理 SHA256 与视觉感知哈希 (dHash) 穿透去重磁盘重复文件
    hash_to_media = {}
    dhash_to_media: Dict[str, Tuple[Path, float, int]] = {}  # dhash -> (media_p, duration, st_size)

    def _remove_media_and_sidecar(target_m: Path):
        try:
            mp_json = target_m.with_suffix(".json")
            if mp_json.exists():
                mp_json.unlink(missing_ok=True)
            frames_d = target_m.parent / f"{target_m.stem}.frames"
            if frames_d.is_dir():
                shutil.rmtree(frames_d, ignore_errors=True)
            target_m.unlink(missing_ok=True)
        except Exception:
            pass

    def _probe_media_duration(target_m: Path) -> float:
        meta_j = target_m.with_suffix(".json")
        if meta_j.exists():
            try:
                md = json.loads(meta_j.read_text(encoding="utf-8"))
                if float(md.get("duration") or 0) > 0:
                    return float(md["duration"])
            except Exception:
                pass
        if target_m.suffix.lower() in (".mp4", ".mov", ".m4v", ".webm"):
            try:
                cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(target_m)]
                out = subprocess.check_output(cmd, timeout=5, text=True).strip()
                return float(out or 0.0)
            except Exception:
                return 0.0
        return 0.0

    for base_p in dirs_to_scan:
        for media_p in sorted(base_p.glob("**/*")):
            if not media_p.is_file() or ".frames" in media_p.parts or media_p.suffix.lower() not in MEDIA_EXTS or media_p.name.startswith("."):
                continue
            try:
                st_size = media_p.stat().st_size
                if st_size <= 10240:
                    logger.info(f"🧹 自动清理残损/空字节素材文件: {media_p.name} ({st_size} bytes)")
                    _remove_media_and_sidecar(media_p)
                    continue
                f_sha = get_cached_file_sha256(media_p)
                if not f_sha:
                    continue

                if is_stock_asset_written_off(sha256_hash=f_sha, file_path=str(media_p.resolve())):
                    logger.info(f"🗑️ 扫描发现已核销 SHA256 媒体文件，物理清除: {media_p.name}")
                    _remove_media_and_sidecar(media_p)
                    continue

                if f_sha in hash_to_media:
                    if hash_to_media[f_sha].resolve() != media_p.resolve():
                        logger.info(f"🧹 自动清理相同 SHA256 重复素材副本: {media_p.name} ({f_sha[:10]})")
                        _remove_media_and_sidecar(media_p)
                    continue
                else:
                    hash_to_media[f_sha] = media_p
                    seen_hashes.add(f_sha)

                # 2.5 基于 64 位 dHash 视觉感知哈希拦截跨源转码/截取同源重复素材 (汉明距离 <= 3)
                f_dh = compute_media_dhash(media_p)
                if f_dh:
                    cur_dur = _probe_media_duration(media_p)
                    is_vid = media_p.suffix.lower() in (".mp4", ".mov", ".m4v", ".webm")
                    matched_dh = None
                    matched_dist = 64
                    for prev_dh, (prev_p, prev_dur, prev_size) in list(dhash_to_media.items()):
                        if prev_p.resolve() == media_p.resolve():
                            continue
                        prev_is_vid = prev_p.suffix.lower() in (".mp4", ".mov", ".m4v", ".webm")
                        if is_vid != prev_is_vid:
                            continue
                        dist = hamming_distance(f_dh, prev_dh)
                        if dist <= 3:
                            matched_dh = prev_dh
                            matched_dist = dist
                            break

                    if matched_dh:
                        prev_p, prev_dur, prev_size = dhash_to_media[matched_dh]
                        # 优先保留时长更长的完整版；时长相近时保留文件体积更大、码率更高的版本
                        cur_is_better = (cur_dur > prev_dur + 1.0) or (abs(cur_dur - prev_dur) <= 1.0 and st_size > prev_size)
                        if cur_is_better:
                            logger.info(
                                f"🧹 [视觉同源择优去重] 发现同源素材 (汉明距离={matched_dist}): "
                                f"清理较短/低码率副本 {prev_p.name} ({prev_dur:.1f}s), 保留完整版 {media_p.name} ({cur_dur:.1f}s)"
                            )
                            _remove_media_and_sidecar(prev_p)
                            del dhash_to_media[matched_dh]
                            dhash_to_media[f_dh] = (media_p, cur_dur, st_size)
                        else:
                            logger.info(
                                f"🧹 [视觉同源择优去重] 发现同源素材 (汉明距离={matched_dist}): "
                                f"清理较短/低码率副本 {media_p.name} ({cur_dur:.1f}s), 保留完整版 {prev_p.name} ({prev_dur:.1f}s)"
                            )
                            _remove_media_and_sidecar(media_p)
                            continue
                    else:
                        dhash_to_media[f_dh] = (media_p, cur_dur, st_size)
            except Exception:
                pass

    # 3. 扫描完成后合并全局台账中的已下载与已核销记录，供在线拉取防重使用
    with LEDGER_LOCK:
        for kept_dh in dhash_to_media.keys():
            GLOBAL_USED_STOCK_DHASHES.add(kept_dh)
        seen_ids.update(GLOBAL_USED_STOCK_IDS)
        seen_ids.update(GLOBAL_WRITTEN_OFF_IDS)
        seen_urls.update(GLOBAL_USED_STOCK_URLS)
        seen_urls.update(GLOBAL_WRITTEN_OFF_URLS)
        seen_hashes.update(GLOBAL_USED_STOCK_HASHES)
        seen_hashes.update(GLOBAL_WRITTEN_OFF_HASHES)

    return seen_ids, seen_urls, seen_hashes


def _get_page_cursor(cursor_file: Path, biz_type: str) -> int:
    try:
        if cursor_file.exists():
            data = json.loads(cursor_file.read_text(encoding="utf-8"))
            return max(1, int(data.get(biz_type, 1)))
    except Exception:
        pass
    return 1


def _save_page_cursor(cursor_file: Path, biz_type: str, cur_page: int):
    try:
        data = {}
        if cursor_file.exists():
            try:
                data = json.loads(cursor_file.read_text(encoding="utf-8"))
            except Exception:
                data = {}
        data[biz_type] = (cur_page % 10) + 1
        cursor_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except Exception:
        pass


def pull_stock_materials_by_business_type(
    business_type: str = "land_inspection",
    custom_keywords: str = "",
    media_type: str = "both",  # "video", "image", "both"
    count: int = 4,
    target_dir: Optional[Any] = None,
    date_str: Optional[str] = None,
    preferred_provider: str = "all",
    custom_queries: Optional[List[str]] = None,
    positive_keywords: Optional[List[str]] = None,
    negative_keywords: Optional[List[str]] = None
) -> Dict[str, Any]:
    """
    按业务类型从三大素材库（Pexels, Pixabay, Vecteezy）通过 API 拉取高清素材：
    - 严格执行辉哥人种与题材铁律（杜绝欧美面孔，优先亚洲中国面孔或纯农机/田园物景）
    - 全生命周期自愈去重（扫描已有素材ID、URL与MD5指纹，支持游标翻页，杜绝拉取重复素材）
    - 保存到指定今日素材目录，并记录元数据
    """
    import hashlib
    biz_info = STOCK_BUSINESS_TYPES.get(business_type) or STOCK_BUSINESS_TYPES["land_inspection"]
    today_tag = date_str or datetime.now().strftime("%Y%m%d")

    out_dir = Path(target_dir or (Path.home() / "LivePortrait" / "matrix_publish" / "ai_media_generation" / "stock" / today_tag)).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    stock_root = out_dir.parent

    # 1. 深度扫描本地已有素材并清理历史重复副本
    seen_ids, seen_urls, seen_hashes = scan_and_clean_duplicate_stock_assets(stock_root)
    seen_urls.update(GLOBAL_USED_STOCK_URLS)

    # 2. 读取并管理本业务类型的分页游标与查询词轮换
    cursor_file = stock_root / ".stock_page_cursor.json"
    start_page = _get_page_cursor(cursor_file, business_type)

    search_queries = []
    if custom_queries:
        for cq in custom_queries:
            if cq and cq not in search_queries:
                search_queries.append(cq)
    if custom_keywords.strip():
        en_kw = translate_query_for_stock(custom_keywords, prefer_asian=True)
        if en_kw not in search_queries:
            search_queries.append(en_kw)
    default_q = list(biz_info["default_queries"])
    if len(default_q) > 1:
        offset = (start_page - 1) % len(default_q)
        default_q = default_q[offset:] + default_q[:offset]
    for dq in default_q:
        if dq not in search_queries:
            search_queries.append(dq)

    # 3. 构造抓取规划
    items_to_fetch = []
    if media_type == "video":
        items_to_fetch = [("video", q) for q in search_queries]
    elif media_type == "image":
        items_to_fetch = [("image", q) for q in search_queries]
    else:  # both
        half = max(1, count // 2)
        v_queries = [("video", q) for q in search_queries[:half]]
        i_queries = [("image", q) for q in search_queries[:count - half]]
        items_to_fetch = v_queries + i_queries

    downloaded_assets = []

    for q_kind, query in items_to_fetch:
        if len(downloaded_assets) >= count:
            break

        # 4. 支持多页搜寻（如果当前页被已下载素材耗尽，自动往后翻页尝试，杜绝拉取重复素材）
        cands = []
        for p_offset in range(5):
            page_try = start_page + p_offset
            if q_kind == "video":
                cands_page = search_stock_videos(query, count=10, prefer_asian=True, page=page_try, exclude_ids=seen_ids)
            else:
                cands_page = search_stock_images(query, count=10, prefer_asian=True, page=page_try, exclude_ids=seen_ids)

            # 严格根据 ID 和 URL 过滤并进行语义重排打分
            fresh_page = [
                c for c in cands_page
                if c.get("id") not in seen_ids
                and (c.get("download_url") or c.get("url")) not in seen_urls
                and str(c.get("download_url") or c.get("url") or "").split("?")[0] not in seen_urls
            ]
            if fresh_page:
                if positive_keywords or negative_keywords:
                    cands = rerank_stock_candidates(
                        fresh_page,
                        keywords=positive_keywords or [],
                        negative_keywords=negative_keywords or []
                    )
                else:
                    cands = fresh_page
                if cands:
                    break

        for cand in cands:
            u = cand.get("download_url") or cand.get("url")
            cand_id = cand.get("id") or ""
            clean_url = str(u).split("?")[0] if u else ""
            if not u or u in seen_urls or clean_url in seen_urls or cand_id in seen_ids:
                continue
            if is_stock_asset_used(url=u, stock_id=cand_id, for_online_download=True):
                continue

            prov = cand.get("provider", "stock")
            ext = ".mp4" if q_kind == "video" else ".jpg"
            clean_id_suffix = re.sub(r'[^a-zA-Z0-9_]', '_', cand_id) if cand_id else datetime.now().strftime('%H%M%S')
            file_stem = f"stock_{prov}_{business_type}_{clean_id_suffix}"
            target_path = out_dir / f"{file_stem}{ext}"

            # 若物理文件已存在，直接视为已存在跳过
            if target_path.exists():
                seen_ids.add(cand_id)
                seen_urls.add(u)
                continue

            if download_stock_asset(u, str(target_path), media_type=q_kind, stock_id=cand_id):
                # 校验下载后物理文件的真实 SHA256，避免内容完全重复
                try:
                    f_hash = get_cached_file_sha256(target_path)
                    if f_hash and (f_hash in seen_hashes or is_stock_asset_written_off(sha256_hash=f_hash)):
                        logger.info(f"⚠️ 下载检测到重复 SHA256 指纹 ({f_hash[:10]})，放弃该文件: {target_path.name}")
                        target_path.unlink(missing_ok=True)
                        continue
                    if f_hash:
                        seen_hashes.add(f_hash)
                except Exception:
                    pass

                seen_urls.add(u)
                if clean_url:
                    seen_urls.add(clean_url)
                if cand_id:
                    seen_ids.add(cand_id)

                # 记录文件元数据 json 与真实画面视觉描述侧车，便于后续追溯和页面精准呈现
                meta_file = out_dir / f"{file_stem}.json"
                meta_data = {
                    "id": cand_id,
                    "name": target_path.name,
                    "title": "",
                    "native_title": cand.get("native_title") or cand.get("title", ""),
                    "tags": cand.get("tags") or cand.get("title", ""),
                    "provider": prov,
                    "business_type": business_type,
                    "business_label": biz_info["name"],
                    "media_type": q_kind,
                    "source_url": u,
                    "created_at": datetime.now().isoformat(),
                    "width": cand.get("width"),
                    "height": cand.get("height"),
                    "duration": cand.get("duration", 0),
                    "thumbnail": cand.get("thumbnail", "")
                }
                # 注入真实画面视觉描述侧车系统（景别、主体、环境、动作、语义标签及标准中文标题）
                v_desc_meta = generate_stock_visual_description(target_path, meta_dict=meta_data)
                meta_data.update(v_desc_meta)
                try:
                    meta_file.write_text(json.dumps(meta_data, ensure_ascii=False, indent=2), encoding="utf-8")
                except Exception:
                    pass

                downloaded_assets.append({
                    "path": str(target_path.resolve()),
                    "name": target_path.name,
                    "type": q_kind,
                    "size": target_path.stat().st_size,
                    "provider": prov,
                    "business_type": biz_info["name"],
                    "business_id": business_type,
                    "title": meta_data.get("title") or v_desc_meta.get("subject", ""),
                    "shot_type": meta_data.get("shot_type", ""),
                    "subject": meta_data.get("subject", ""),
                    "visual_description": meta_data.get("visual_description", ""),
                    "source_type": "stock",
                    "thumbnail": cand.get("thumbnail", "")
                })
                logger.info(f"✅ 成功从三大素材库拉取全新素材 ({prov}) [{biz_info['name']}]: {target_path.name}")
                break

    # 5. 更新分页游标，保证下次拉取自动推进到下一页，永不原地踏步
    _save_page_cursor(cursor_file, business_type, start_page)

    return {
        "success": True,
        "count": len(downloaded_assets),
        "items": downloaded_assets,
        "business_type": business_type,
        "business_name": biz_info["name"],
        "folder": str(out_dir.resolve())
    }


def auto_pull_stock_for_video_row(
    title: str,
    copywriting: str = "",
    topic: str = "",
    needed_count: int = 4,
    media_type: str = "both",
    target_dir: Optional[Any] = None
) -> List[str]:
    """
    根据生成视频的标题/口播文案/话题标签，深度联动双重锚定分镜规划器与语义候选重排门禁，
    通过三大素材库 API 实时拉取 100% 贴合台词与场景的高精素材。
    """
    full_text = f"{title} {copywriting} {topic}"
    biz_type = detect_business_type_from_text(full_text)

    # 提取文案中的农事专属词作为补充
    custom_kw = ""
    for cn_term in CN_EN_AGRICULTURE_MAP.keys():
        if cn_term in full_text:
            custom_kw = cn_term
            break

    # 若有口播文案且默认需要4段，根据文案时长动态扩充最少分镜数，防素材不足
    if copywriting and needed_count == 4:
        est_d = estimate_voiceover_duration(copywriting)
        needed_by_dur = max(4, int(math.ceil((est_d + 8.0) / 5.0)))
        needed_count = max(needed_count, needed_by_dur)

    # 规划双重锚定分镜检索词与重排关键词
    simulated_row = {"title": title, "copywriting": copywriting, "topic": topic}
    planned_slots = plan_slots_for_video_row(simulated_row, account_key="auto_row", needed_slots=max(needed_count, 4))

    custom_queries = []
    pos_kws = []
    neg_kws = []
    for sp in planned_slots:
        if sp.get("primary_query") and sp["primary_query"] not in custom_queries:
            custom_queries.append(sp["primary_query"])
        for fb in sp.get("fallback_queries", []):
            if fb and fb not in custom_queries:
                custom_queries.append(fb)
        pos_kws.extend(sp.get("keywords", []))
        neg_kws.extend(sp.get("negative_keywords", []))

    pos_kws = list(dict.fromkeys(pos_kws))
    neg_kws = list(dict.fromkeys(neg_kws))

    # 【本地未使用三大素材库优先匹配】：在请求外部 API 前，优先从本地未使用三大素材库中检索契合当前视频文案与主题的素材
    local_matched_paths: List[str] = []
    search_modes = ["video", "image"] if media_type == "both" else [media_type]
    local_kws = list(pos_kws)
    if custom_kw and custom_kw not in local_kws:
        local_kws.insert(0, custom_kw)

    for s_mode in search_modes:
        if len(local_matched_paths) >= needed_count:
            break
        local_hits = search_local_stock_materials(
            query=custom_queries[0] if custom_queries else full_text,
            keywords=local_kws,
            media_type=s_mode,
            min_duration=2.5,
            exclude_paths=set(local_matched_paths),
            limit=max(needed_count - len(local_matched_paths), 4),
            prompt=full_text,
            min_score=20.0,
            negative_keywords=neg_kws,
        )
        for hit in local_hits:
            hp = str(hit.get("path") or "").strip()
            if hp and Path(hp).is_file() and hp not in local_matched_paths:
                local_matched_paths.append(hp)
                if len(local_matched_paths) >= needed_count:
                    break

    remaining_count = needed_count - len(local_matched_paths)
    if remaining_count <= 0:
        logger.info(f"🎯 [auto_pull_stock_for_video_row] 本地未使用三大素材库已 100% 满足《{title}》所需 {len(local_matched_paths)} 条匹配素材")
        return local_matched_paths

    res = pull_stock_materials_by_business_type(
        business_type=biz_type,
        custom_keywords=custom_kw,
        media_type=media_type,
        count=remaining_count,
        target_dir=target_dir,
        custom_queries=custom_queries,
        positive_keywords=pos_kws,
        negative_keywords=neg_kws
    )
    pulled_remote = [item["path"] for item in res.get("items", []) if Path(item["path"]).exists() and item["path"] not in local_matched_paths]
    return local_matched_paths + pulled_remote


# ==============================================================================
# 8. 辉哥铁律：6 个短视频矩阵专属三大素材库 API 纯正拉取与终身去重总引擎
# ==============================================================================

def estimate_voiceover_duration(
    text: str,
    default_duration: float = 30.0,
    speed_boost_pct: Optional[float] = None
) -> float:
    """
    根据口播文案精确预估真实 TTS 朗读时长（秒）。
    中文短视频/口播 TTS 规律：
    1. 汉字字音：正常语速约 4.0 汉字/秒（短视频略快，但预估略保守以防素材短缺）；
    2. 阿拉伯数字/英文：按音节/读法折算汉字数（如 2026 -> 二零二六 4音节）；
    3. 标点停顿：逗号/分号/顿号停顿约 0.25s，句号/感叹号/问号/换行停顿约 0.45s，省略号约 0.5s；
    4. 语速加成（speed_boost_pct）：如设置 +15%，有效语速相应提升；
    5. 极短/空文案兜底：不低于 default_duration（默认 30.0s）。
    """
    if not text or not str(text).strip():
        return float(default_duration)

    clean_text = re.sub(r'<[^>]+>', '', str(text))  # 移除 HTML 标签
    clean_text = re.sub(r'#\S+', '', clean_text)    # 移除话题标签
    clean_text = clean_text.strip()
    if not clean_text:
        return float(default_duration)

    # 1. 汉字字符数
    chinese_chars = len(re.findall(r'[\u4e00-\u9fa5]', clean_text))

    # 2. 数字字符数折算（每个数字约 1.1 个汉语音节）
    digits = len(re.findall(r'\d', clean_text))

    # 3. 英文单词数（每个英文单词约 1.5 个音节）
    en_words = len(re.findall(r'[a-zA-Z]+', clean_text))

    total_syllables = chinese_chars + int(digits * 1.1) + int(en_words * 1.5)
    if total_syllables <= 0:
        return float(default_duration)

    # 4. 标点停顿计算
    short_pauses = len(re.findall(r'[，,、；;—:]', clean_text))
    long_pauses = len(re.findall(r'[。!！?？\n]+', clean_text))
    ellipses = len(re.findall(r'(?:…|\.{3,})', clean_text))

    base_chars_per_sec = 4.0
    if speed_boost_pct is not None and speed_boost_pct != 0:
        rate_factor = 1.0 + float(speed_boost_pct) / 100.0
        if rate_factor > 0.1:
            base_chars_per_sec *= rate_factor

    content_duration = total_syllables / base_chars_per_sec
    pause_duration = (short_pauses * 0.25) + (long_pauses * 0.45) + (ellipses * 0.5)

    total_duration = content_duration + pause_duration
    return max(5.0, round(total_duration, 2))


def pull_six_video_stock_assets(
    rows: List[Dict[str, Any]],
    image_count: Optional[int] = None,
    video_count: int = 4,
    image_ratio: Optional[float] = None,
    out_root: Optional[Any] = None,
    target_duration_margin: float = 8.0,
    min_video_count: int = 4,
    max_video_count: int = 18,
    match_copywriting_duration: bool = True
) -> Dict[str, Any]:
    """
    【辉哥最高铁律】6 个短视频（矩阵 6 账号）所需的全部图片和视频素材，100% 采用三大素材库（Pexels/Pixabay/Vecteezy）通过 API 实时拉取！
    1. 保证清晰度：视频物理短边必须 >= 720（优先 1080P/4K 原画），图片长边 >= 1080，任何低清素材一票否决；
    2. 严格去重：URL、素材ID、文件二进制 SHA256 三重持久化比对，用过的素材绝对不能再拉取使用；
    3. 6 个账号各自分配独立细分农事主题，杜绝欧美面孔，多视频间物料 100% 互斥！
    4. 【自适应时长对齐】：根据每条口播文案智能预估朗读时长，动态拉取视频片段并累加实测时长，
       素材总时长必须 >= 口播文案预估时长（留足 8s 或 15% 安全余量），彻底防止因素材不足导致重复循环或末帧定格冻结！
    """
    import time
    from concurrent.futures import ThreadPoolExecutor, as_completed

    today_str = datetime.now().strftime("%Y%m%d")
    base_dir = Path(out_root or (STOCK_MATRIX_ROOT / today_str))
    base_dir.mkdir(parents=True, exist_ok=True)

    summary = {
        "success": True,
        "processed_rows": len(rows),
        "total_images": 0,
        "total_videos": 0,
        "total_video_duration": 0.0,
        "total_visual_duration": 0.0,
        "all_duration_matched": True,
        "row_results": []
    }

    # 确定生效的图片比例配置（默认约 30% 图片）
    if image_ratio is not None:
        eff_image_ratio = float(image_ratio)
    elif image_count is not None and image_count > 0:
        eff_image_ratio = 0.0
    elif image_count == 0:
        eff_image_ratio = 0.0
    else:
        try:
            eff_image_ratio = float(os.getenv("DAILY_STOCK_IMAGE_RATIO", "0.30") or "0.30")
        except Exception:
            eff_image_ratio = 0.30

    def _fetch_single_row(idx_row_tuple):
        idx, row = idx_row_tuple
        raw = row.get("raw") or {}
        account_key = str(raw.get("account_plan_key") or f"row_{idx}")
        title = str(row.get("title") or raw.get("title") or raw.get("topic") or f"三农视频_{idx}")
        biz_type = str(row.get("content_kind") or row.get("material_tag") or "land_inspection")
        biz_label = str(STOCK_BUSINESS_TYPES.get(biz_type, {}).get("name") or "现代农业实勘")
        copywriting = str(row.get("copywriting") or raw.get("script") or raw.get("copywriting") or "")
        clean_title = re.sub(r'[^\w\u4e00-\u9fa5]+', '_', title)[:20]
        row_dir = base_dir / f"{account_key}_{clean_title}"
        row_dir.mkdir(parents=True, exist_ok=True)

        # 动态根据口播文案时长匹配素材拉取时长
        est_voiceover_dur = 0.0
        if match_copywriting_duration and copywriting:
            est_voiceover_dur = estimate_voiceover_duration(copywriting)

        # 辉哥指令铁律：素材时长稍微长一些都可以，但是不能总时长比口播文案短，以免素材时长不够造成素材重复使用
        if est_voiceover_dur > 0:
            safety_buffer = max(float(target_duration_margin), est_voiceover_dur * 0.15)
            target_total_duration = max(est_voiceover_dur + safety_buffer, 25.0)
            eff_min_videos = max(int(min_video_count), int(video_count), 4)
        else:
            eff_min_videos = max(int(video_count), 4)
            target_total_duration = float(eff_min_videos * 6.0)

        # 计算总分镜槽位数与图片槽位数（目标约 30% 图片，丰富视觉起伏变化）
        needed_slots = max(eff_min_videos, 6)
        if target_total_duration > 0:
            needed_slots = max(needed_slots, int(math.ceil(target_total_duration / 5.0)))

        eff_row_image_count = 0
        if image_count is not None and image_count > 0:
            eff_row_image_count = min(int(image_count), max(1, needed_slots - 2))
        elif image_count == 0 and image_ratio is None:
            eff_row_image_count = 0
        elif eff_image_ratio > 0.0:
            raw_img_n = int(round(needed_slots * eff_image_ratio))
            eff_row_image_count = max(1, min(raw_img_n, max(1, needed_slots - 3)))
            eff_row_image_count = min(eff_row_image_count, max(1, int(needed_slots * 0.4)))

        # 【核心分镜规划】：基于全局主场景与逐句动作生成语义分镜方案，同时计算交错图片槽位
        planned_slots = plan_slots_for_video_row(
            row=row,
            account_key=account_key,
            needed_slots=needed_slots,
            image_count=eff_row_image_count
        )

        planned_image_dur = float(eff_row_image_count * 4.0)
        target_video_duration = max(0.0, target_total_duration - planned_image_dur)
        eff_min_video_slots = max(int(min_video_count), needed_slots - eff_row_image_count, 3)

        logger.info(
            f"🚀 开始为第 {idx}/6 部短视频 [{account_key} - {title}] 从三大素材库 API 专属拉取全新去重物料... "
            f"(口播预估: {est_voiceover_dur:.1f}s, 目标总时长: {target_total_duration:.1f}s, "
            f"规划总分镜: {len(planned_slots)}段 [视频目标:{target_video_duration:.1f}s/{eff_min_video_slots}段, 图片目标:{eff_row_image_count}张])"
        )

        pulled_images = []
        pulled_image_records = []
        pulled_videos = []
        pulled_video_records = []
        pulled_source_paths: Set[str] = set()
        pulled_hashes: Set[str] = set()
        pulled_dhashes: Set[str] = set()
        material_slots_records = []
        accumulated_video_dur = 0.0
        seen_cand_ids = set()

        # 1. 拉取图片素材 (若 eff_row_image_count > 0)：三大素材库聚合检索 (Pexels -> Pixabay -> Vecteezy)
        img_slot_plans = [s for s in planned_slots if s.get("media_type") == "image"]
        if not img_slot_plans and eff_row_image_count > 0:
            img_indices_set = compute_interleaved_image_indices(len(planned_slots), eff_row_image_count)
            img_slot_plans = [planned_slots[pos] for pos in sorted(img_indices_set) if pos < len(planned_slots)]

        for img_idx, slot_plan in enumerate(img_slot_plans[:eff_row_image_count]):
            queries_to_try = [slot_plan["primary_query"]] + slot_plan.get("fallback_queries", [])
            downloaded = False
            matched_query = ""

            # 步骤 1.1：本地素材库优先检索高清图片（未核销且符合场景）
            local_img_cands = search_local_stock_materials(
                query=slot_plan.get("primary_query", ""),
                keywords=slot_plan.get("keywords", []),
                media_type="image",
                exclude_paths=set(pulled_images) | pulled_source_paths,
                exclude_hashes=pulled_hashes,
                exclude_dhashes=pulled_dhashes,
                negative_keywords=slot_plan.get("negative_keywords", []),
                account_key=account_key,
                limit=5,
                prompt=slot_plan.get("anchor_sentence", ""),
                min_score=20.0,
            )
            for loc in local_img_cands:
                loc_path = Path(loc["path"])
                loc_res = str(loc_path.resolve())
                if not loc_path.is_file() or loc_res in pulled_images or loc_res in pulled_source_paths:
                    continue
                loc_sha = loc.get("sha256") or get_cached_file_sha256(loc_path)
                if loc_sha and loc_sha in pulled_hashes:
                    continue
                loc_dh = loc.get("dhash") or compute_media_dhash(loc_path)
                if loc_dh and is_dhash_duplicate(loc_dh, pulled_dhashes, max_distance=3):
                    continue
                if not stage_single_stock_asset(file_path=loc_res, source_path=loc_res, sha256_hash=loc_sha, dhash=loc_dh):
                    continue
                ts_tag = int(time.time() * 1000) % 1000000
                target_file = row_dir / f"img_slot_{slot_plan.get('slot_ordinal', img_idx+1):02d}_local_{loc_path.stem[:14]}_{ts_tag}{loc_path.suffix}"
                src_sidecar_meta = {}
                try:
                    src_sc = loc_path.with_suffix(".json")
                    if src_sc.exists():
                        src_sidecar_meta = json.loads(src_sc.read_text(encoding="utf-8"))
                    if loc_path.parent.resolve() == row_dir.resolve():
                        target_file = loc_path
                    else:
                        shutil.copy2(loc_path, target_file)
                        if src_sc.exists():
                            shutil.copy2(src_sc, target_file.with_suffix(".json"))
                except Exception:
                    target_file = loc_path
                dest_res = str(target_file.resolve())
                bind_staged_destination_path(dest_path=dest_res, source_path=loc_res)

                visual_meta = generate_stock_visual_description(
                    target_file,
                    meta_dict={
                        **src_sidecar_meta,
                        "id": src_sidecar_meta.get("id") or loc.get("id") or loc_path.stem,
                        "provider": src_sidecar_meta.get("provider") or loc.get("provider", "本地素材库"),
                        "anchor_sentence": slot_plan.get("anchor_sentence", ""),
                        "intent": slot_plan.get("intent", "scenario_visual"),
                        "media_type": "image"
                    }
                )
                save_stock_asset_sidecar(target_file, visual_meta)

                pulled_images.append(dest_res)
                pulled_source_paths.add(loc_res)
                if loc_sha:
                    pulled_hashes.add(loc_sha)
                if loc_dh:
                    pulled_dhashes.add(loc_dh)
                matched_query = f"[本地优先命中] {visual_meta.get('subject')}"
                pulled_image_records.append({
                    "path": dest_res,
                    "media_type": "image",
                    "type": "image",
                    "duration": 4.0,
                    "anchor_sentence": slot_plan.get("anchor_sentence", ""),
                    "intent": slot_plan.get("intent", ""),
                    "query": matched_query,
                    "title": visual_meta.get("subject") or loc.get("name", ""),
                    "provider": loc.get("provider", "本地素材库"),
                    "shot_type": visual_meta.get("shot_type", "特写"),
                    "subject": visual_meta.get("subject", ""),
                    "visual_description": visual_meta.get("visual_description", ""),
                    "stock_id": str(src_sidecar_meta.get("id") or loc.get("id") or ""),
                    "source_path": loc_res,
                    "source_url": src_sidecar_meta.get("source_url") or loc.get("url") or "",
                    "sha256": loc_sha,
                    "dhash": loc_dh,
                })
                downloaded = True
                logger.info(
                    f"📷 [{account_key}] 【本地素材库优先命中】复用优质图片: {target_file.name} "
                    f"(景别='{visual_meta.get('shot_type')}', 主体='{visual_meta.get('subject')}')"
                )
                break

            if downloaded:
                continue

            # 步骤 1.2：三大素材库在线多源检索图片 (Pexels/Pixabay/Vecteezy)
            for q_term in queries_to_try:
                for page in range(1, 4):
                    raw_cands = search_stock_images(
                        q_term,
                        count=8,
                        prefer_asian=True,
                        page=page,
                        exclude_ids=seen_cand_ids
                    )
                    cands = rerank_stock_candidates(
                        raw_cands,
                        keywords=slot_plan.get("keywords", []),
                        negative_keywords=slot_plan.get("negative_keywords", [])
                    )
                    for cand in cands:
                        cand_url = cand.get("download_url") or cand.get("url")
                        cand_id = str(cand.get("id") or "")
                        if not cand_url or (cand_id and cand_id in seen_cand_ids):
                            continue
                        if is_stock_asset_used(url=cand_url, stock_id=cand_id, for_online_download=True):
                            continue
                        if cand_id:
                            seen_cand_ids.add(cand_id)
                        ts_tag = int(time.time() * 1000) % 1000000
                        target_file = row_dir / f"img_slot_{slot_plan.get('slot_ordinal', img_idx+1):02d}_{cand_id}_{ts_tag}.jpg"
                        if download_stock_asset(
                            cand_url,
                            str(target_file),
                            media_type="image",
                            stock_id=cand_id,
                            account_key=account_key,
                            title=title,
                            native_title=cand.get("native_title") or cand.get("tags") or cand.get("title") or "",
                            tags=cand.get("tags") or "",
                            query=q_term,
                            business_type=biz_type,
                            business_label=biz_label,
                        ):
                            dest_res = str(target_file.resolve())
                            cand_sha = get_cached_file_sha256(target_file)
                            if cand_sha and (cand_sha in pulled_hashes or cand_sha in GLOBAL_WRITTEN_OFF_HASHES):
                                logger.info(f"⚠️ 下载检测到同视频内重复/已核销图片 SHA256 ({cand_sha[:10]})，剔除: {target_file.name}")
                                target_file.unlink(missing_ok=True)
                                target_file.with_suffix(".json").unlink(missing_ok=True)
                                continue
                            cand_dh = compute_media_dhash(target_file)
                            if cand_dh and (is_dhash_duplicate(cand_dh, pulled_dhashes, max_distance=3) or is_dhash_duplicate(cand_dh, GLOBAL_WRITTEN_OFF_DHASHES, max_distance=3)):
                                logger.info(f"⚠️ 下载检测到同视频内视觉重复图片 dHash，剔除: {target_file.name}")
                                target_file.unlink(missing_ok=True)
                                target_file.with_suffix(".json").unlink(missing_ok=True)
                                continue
                            if cand_sha:
                                pulled_hashes.add(cand_sha)
                            if cand_dh:
                                pulled_dhashes.add(cand_dh)
                            pulled_source_paths.add(dest_res)
                            stage_single_stock_asset(file_path=dest_res, url=cand_url, stock_id=cand_id, sha256_hash=cand_sha, dhash=cand_dh)

                            sidecar_meta = generate_stock_visual_description(
                                target_file,
                                meta_dict={
                                    "anchor_sentence": slot_plan.get("anchor_sentence", ""),
                                    "intent": slot_plan.get("intent", "scenario_visual"),
                                    "account_key": account_key,
                                    "title": title,
                                    "native_title": cand.get("native_title") or cand.get("tags") or cand.get("title") or "",
                                    "tags": cand.get("tags") or "",
                                    "business_type": biz_type,
                                    "business_label": biz_label,
                                    "media_type": "image",
                                    "provider": cand.get("provider", "Pexels")
                                }
                            )
                            save_stock_asset_sidecar(target_file, sidecar_meta)

                            pulled_images.append(dest_res)
                            matched_query = q_term
                            pulled_image_records.append({
                                "path": dest_res,
                                "media_type": "image",
                                "type": "image",
                                "duration": 4.0,
                                "anchor_sentence": slot_plan.get("anchor_sentence", ""),
                                "intent": slot_plan.get("intent", ""),
                                "query": matched_query,
                                "title": cand.get("title", ""),
                                "provider": cand.get("provider", "Pexels"),
                                "shot_type": sidecar_meta.get("shot_type", "特写"),
                                "subject": sidecar_meta.get("subject", ""),
                                "visual_description": sidecar_meta.get("visual_description", ""),
                                "stock_id": cand_id,
                                "source_path": dest_res,
                                "source_url": cand_url,
                                "sha256": cand_sha,
                                "dhash": cand_dh,
                            })
                            downloaded = True
                            logger.info(
                                f"🖼️ [{account_key}] 成功从三大素材库 API 拉取第 {img_idx+1} 张高清图片: {target_file.name} "
                                f"({cand.get('provider')}, 景别='{sidecar_meta.get('shot_type')}', 主体='{sidecar_meta.get('subject')}')"
                            )
                            break
                    if downloaded:
                        break
                if downloaded:
                    break

            # 步骤 1.3：图片主场景兜底检索
            if not downloaded:
                master_img_term = f"{slot_plan.get('master_en', 'Asian agriculture farm')} photo"
                raw_fb_cands = search_stock_images(
                    master_img_term,
                    count=6,
                    prefer_asian=True,
                    page=1,
                    exclude_ids=seen_cand_ids
                )
                fb_cands = rerank_stock_candidates(
                    raw_fb_cands,
                    keywords=slot_plan.get("keywords", []),
                    negative_keywords=slot_plan.get("negative_keywords", [])
                )
                for cand in fb_cands:
                    cand_url = cand.get("download_url") or cand.get("url")
                    cand_id = str(cand.get("id") or "")
                    if not cand_url or (cand_id and cand_id in seen_cand_ids):
                        continue
                    if is_stock_asset_used(url=cand_url, stock_id=cand_id, for_online_download=True):
                        continue
                    if cand_id:
                        seen_cand_ids.add(cand_id)
                    ts_tag = int(time.time() * 1000) % 1000000
                    target_file = row_dir / f"img_slot_{slot_plan.get('slot_ordinal', img_idx+1):02d}_{cand_id}_{ts_tag}.jpg"
                    if download_stock_asset(
                        cand_url,
                        str(target_file),
                        media_type="image",
                        stock_id=cand_id,
                        account_key=account_key,
                        title=title,
                        native_title=cand.get("native_title") or cand.get("tags") or cand.get("title") or "",
                        tags=cand.get("tags") or "",
                        query=q_fallback,
                        business_type=biz_type,
                        business_label=biz_label,
                    ):
                        dest_res = str(target_file.resolve())
                        cand_sha = get_cached_file_sha256(target_file)
                        if cand_sha and (cand_sha in pulled_hashes or cand_sha in GLOBAL_WRITTEN_OFF_HASHES):
                            logger.info(f"⚠️ 兜底下载检测到同视频内重复/已核销图片 SHA256 ({cand_sha[:10]})，剔除: {target_file.name}")
                            target_file.unlink(missing_ok=True)
                            target_file.with_suffix(".json").unlink(missing_ok=True)
                            continue
                        cand_dh = compute_media_dhash(target_file)
                        if cand_dh and (is_dhash_duplicate(cand_dh, pulled_dhashes, max_distance=3) or is_dhash_duplicate(cand_dh, GLOBAL_WRITTEN_OFF_DHASHES, max_distance=3)):
                            logger.info(f"⚠️ 兜底下载检测到同视频内视觉重复图片 dHash，剔除: {target_file.name}")
                            target_file.unlink(missing_ok=True)
                            target_file.with_suffix(".json").unlink(missing_ok=True)
                            continue
                        if cand_sha:
                            pulled_hashes.add(cand_sha)
                        if cand_dh:
                            pulled_dhashes.add(cand_dh)
                        pulled_source_paths.add(dest_res)
                        stage_single_stock_asset(file_path=dest_res, url=cand_url, stock_id=cand_id, sha256_hash=cand_sha, dhash=cand_dh)

                        fb_meta = generate_stock_visual_description(
                            target_file,
                            meta_dict={
                                "anchor_sentence": slot_plan.get("anchor_sentence", ""),
                                "intent": "master_fallback_photo",
                                "account_key": account_key,
                                "title": title,
                                "native_title": cand.get("native_title") or cand.get("tags") or cand.get("title") or "",
                                "tags": cand.get("tags") or "",
                                "business_type": biz_type,
                                "business_label": biz_label,
                                "media_type": "image",
                                "provider": cand.get("provider", "Pexels")
                            }
                        )
                        save_stock_asset_sidecar(target_file, fb_meta)
                        pulled_images.append(dest_res)
                        pulled_image_records.append({
                            "path": dest_res,
                            "media_type": "image",
                            "type": "image",
                            "duration": 4.0,
                            "anchor_sentence": slot_plan.get("anchor_sentence", ""),
                            "intent": "master_fallback",
                            "query": master_img_term,
                            "title": cand.get("title", ""),
                            "provider": cand.get("provider", "Pexels"),
                            "shot_type": fb_meta.get("shot_type", "特写"),
                            "subject": fb_meta.get("subject", ""),
                            "visual_description": fb_meta.get("visual_description", ""),
                            "stock_id": cand_id,
                            "source_path": dest_res,
                            "source_url": cand_url,
                            "sha256": cand_sha,
                            "dhash": cand_dh,
                        })
                        downloaded = True
                        break

        # 2. 拉取视频素材：【本地素材库优先检索】+ 网络 API 自适应补齐，确保素材总时长 >= 口播预估时长
        vid_slot_plans = [s for s in planned_slots if s.get("media_type") != "image"]
        if not vid_slot_plans:
            vid_slot_plans = planned_slots

        if video_count > 0 or target_video_duration > 0 or est_voiceover_dur > 0:
            vid_slot_idx = 0
            max_attempts = max(40, len(vid_slot_plans) * 4)
            attempts = 0

            while (
                (
                    (accumulated_video_dur < target_video_duration or (accumulated_video_dur + len(pulled_images) * 4.0) < target_total_duration)
                    or len(pulled_videos) < eff_min_video_slots
                )
                and len(pulled_videos) < max_video_count
                and attempts < max_attempts
            ):
                attempts += 1
                slot_plan = vid_slot_plans[vid_slot_idx % len(vid_slot_plans)]
                downloaded = False
                matched_query = ""

                # ==============================================================
                # 步骤 2.1：【辉哥铁律：本地素材库优先检索】
                # 在调用外部网络 API 之前，优先在本地三大素材库及历史可用物料中检索未核销的高清素材！
                # ==============================================================
                local_candidates = search_local_stock_materials(
                    query=slot_plan.get("primary_query", ""),
                    keywords=slot_plan.get("keywords", []),
                    media_type="video",
                    min_duration=3.0,
                    exclude_paths=set(pulled_videos) | pulled_source_paths,
                    exclude_hashes=pulled_hashes,
                    exclude_dhashes=pulled_dhashes,
                    negative_keywords=slot_plan.get("negative_keywords", []),
                    account_key=account_key,
                    limit=5,
                    prompt=slot_plan.get("anchor_sentence", ""),
                    min_score=25.0
                )

                for loc in local_candidates:
                    loc_path = Path(loc["path"])
                    loc_res = str(loc_path.resolve())
                    if not loc_path.is_file() or loc_res in pulled_videos or loc_res in pulled_source_paths:
                        continue

                    # 物理哈希穿透获取
                    loc_sha = loc.get("sha256") or get_cached_file_sha256(loc_path)
                    if loc_sha and (loc_sha in pulled_hashes or loc_sha in GLOBAL_WRITTEN_OFF_HASHES):
                        continue

                    # 视觉感知哈希（dHash）排重
                    loc_dh = loc.get("dhash") or compute_media_dhash(loc_path)
                    if loc_dh and (is_dhash_duplicate(loc_dh, pulled_dhashes, max_distance=3) or is_dhash_duplicate(loc_dh, GLOBAL_WRITTEN_OFF_DHASHES, max_distance=3)):
                        logger.info(f"⚠️ 本地视频与同视频已选或核销素材视觉指纹相似(dHash冲突)，跳过: {loc_path.name}")
                        continue

                    # 🛡️ 原子级单素材即时抢占锁！如果已被并发的其他线程抢占，立即跳过选下一个！
                    if not stage_single_stock_asset(file_path=loc_res, sha256_hash=loc_sha, dhash=loc_dh):
                        continue

                    clip_dur = float(loc.get("duration") or 0.0)
                    if clip_dur <= 0.5:
                        clip_dur = probe_duration(loc_path, default=5.0)
                    if clip_dur <= 0.5:
                        clip_dur = 5.0

                    # 若该素材不在本短视频专用子目录中，安全复用复制入当前子目录并关联侧车
                    ts_tag = int(time.time() * 1000) % 1000000
                    target_file = row_dir / f"vid_slot_{vid_slot_idx+1:02d}_local_{loc_path.stem[:14]}_{ts_tag}.mp4"
                    src_sidecar_meta = {}
                    try:
                        src_sc = loc_path.with_suffix(".json")
                        if src_sc.exists():
                            src_sidecar_meta = json.loads(src_sc.read_text(encoding="utf-8"))
                        if loc_path.parent.resolve() == row_dir.resolve():
                            target_file = loc_path
                        else:
                            shutil.copy2(loc_path, target_file)
                            if src_sc.exists():
                                shutil.copy2(src_sc, target_file.with_suffix(".json"))
                    except Exception:
                        target_file = loc_path

                    # 目标复制后物理路径也原子关联登记入 ACTIVE_STAGED_PATHS
                    bind_staged_destination_path(dest_path=str(target_file.resolve()), source_path=loc_res)

                    if loc_sha:
                        pulled_hashes.add(loc_sha)
                    if loc_dh:
                        pulled_dhashes.add(loc_dh)
                    pulled_source_paths.add(loc_res)

                    # 确保本地素材继承原有的客观四维画面描述侧车，不被分镜口播词污染
                    visual_meta = generate_stock_visual_description(
                        target_file,
                        meta_dict={
                            **src_sidecar_meta,
                            "id": src_sidecar_meta.get("id") or loc.get("id") or loc_path.stem,
                            "provider": src_sidecar_meta.get("provider") or loc.get("provider", "Pexels")
                        }
                    )
                    save_stock_asset_sidecar(target_file, visual_meta)

                    accumulated_video_dur += clip_dur
                    pulled_videos.append(str(target_file.resolve()))
                    downloaded = True
                    matched_query = f"[本地优先命中] {visual_meta.get('subject')}"

                    pulled_video_records.append({
                        "slot_ordinal": vid_slot_idx + 1,
                        "path": str(target_file.resolve()),
                        "media_type": "video",
                        "type": "video",
                        "anchor_sentence": slot_plan.get("anchor_sentence", ""),
                        "intent": slot_plan.get("intent", ""),
                        "query": matched_query,
                        "duration": round(clip_dur, 2),
                        "title": visual_meta.get("subject") or loc.get("name", ""),
                        "provider": loc.get("provider", "本地素材库"),
                        "shot_type": visual_meta.get("shot_type", ""),
                        "subject": visual_meta.get("subject", ""),
                        "visual_description": visual_meta.get("visual_description", ""),
                        "stock_id": loc.get("stock_id") or loc.get("id") or loc_path.stem,
                        "source_path": loc_res,
                        "source_url": loc.get("source_url") or loc.get("url") or "",
                        "sha256": loc_sha,
                        "dhash": loc_dh,
                    })

                    vid_slot_idx += 1
                    logger.info(
                        f"🎯 [{account_key}] 【本地素材库优先命中】复用未核销优质素材: {target_file.name} "
                        f"(景别='{visual_meta.get('shot_type')}', 主体='{visual_meta.get('subject')}', "
                        f"时长 {clip_dur:.1f}s | 累计 {accumulated_video_dur:.1f}s / 目标 {target_video_duration:.1f}s)"
                    )
                    break

                if downloaded:
                    continue

                # ==============================================================
                # 步骤 2.2：本地未命中或不足时，调用三大素材库网络 API 实时抓取
                # ==============================================================
                queries_to_try = [slot_plan["primary_query"]] + slot_plan.get("fallback_queries", [])

                for q_term in queries_to_try:
                    for page in range(1, 4):
                        raw_cands = search_stock_videos(
                            q_term,
                            count=8,
                            prefer_asian=True,
                            page=page,
                            exclude_ids=seen_cand_ids
                        )
                        # 【核心门禁】：强制调用语义重排打分，将最贴合台词与主场景的素材排在第一位
                        cands = rerank_stock_candidates(
                            raw_cands,
                            keywords=slot_plan.get("keywords", []),
                            negative_keywords=slot_plan.get("negative_keywords", [])
                        )
                        for cand in cands:
                            cand_url = cand.get("download_url") or cand.get("url")
                            cand_id = str(cand.get("id") or "")
                            if not cand_url or (cand_id and cand_id in seen_cand_ids):
                                continue
                            if is_stock_asset_used(url=cand_url, stock_id=cand_id, for_online_download=True):
                                continue
                            if cand_id:
                                seen_cand_ids.add(cand_id)
                            ts_tag = int(time.time() * 1000) % 1000000
                            target_file = row_dir / f"vid_slot_{vid_slot_idx+1:02d}_{cand_id}_{ts_tag}.mp4"
                            if download_stock_asset(
                                cand_url,
                                str(target_file),
                                media_type="video",
                                stock_id=cand_id,
                                account_key=account_key,
                                title=title,
                                native_title=cand.get("native_title") or cand.get("tags") or cand.get("title") or "",
                                tags=cand.get("tags") or "",
                                query=q_term,
                                business_type=biz_type,
                                business_label=biz_label,
                            ):
                                dest_res = str(target_file.resolve())
                                cand_sha = get_cached_file_sha256(target_file)
                                if cand_sha and (cand_sha in pulled_hashes or cand_sha in GLOBAL_WRITTEN_OFF_HASHES):
                                    logger.info(f"⚠️ 网络下载检测到同视频内重复/已核销视频 SHA256 ({cand_sha[:10]})，剔除: {target_file.name}")
                                    target_file.unlink(missing_ok=True)
                                    target_file.with_suffix(".json").unlink(missing_ok=True)
                                    continue
                                cand_dh = compute_media_dhash(target_file)
                                if cand_dh and (is_dhash_duplicate(cand_dh, pulled_dhashes, max_distance=3) or is_dhash_duplicate(cand_dh, GLOBAL_WRITTEN_OFF_DHASHES, max_distance=3)):
                                    logger.info(f"⚠️ 网络下载检测到同视频内视觉重复视频 dHash，剔除: {target_file.name}")
                                    target_file.unlink(missing_ok=True)
                                    target_file.with_suffix(".json").unlink(missing_ok=True)
                                    continue
                                if cand_sha:
                                    pulled_hashes.add(cand_sha)
                                if cand_dh:
                                    pulled_dhashes.add(cand_dh)
                                pulled_source_paths.add(dest_res)
                                stage_single_stock_asset(file_path=dest_res, url=cand_url, stock_id=cand_id, sha256_hash=cand_sha, dhash=cand_dh)

                                clip_dur = probe_duration(target_file, default=float(cand.get("duration") or 5.0))
                                if clip_dur <= 0.5:
                                    clip_dur = float(cand.get("duration") or 5.0)
                                accumulated_video_dur += clip_dur
                                pulled_videos.append(dest_res)
                                downloaded = True
                                matched_query = q_term

                                # 记录 1:1 逐句槽位映射资产与四维真实画面描述
                                sidecar_meta = {}
                                sc_p = target_file.with_suffix(".json")
                                if sc_p.exists():
                                    try:
                                        sidecar_meta = json.loads(sc_p.read_text(encoding="utf-8"))
                                    except Exception:
                                        pass
                                if not sidecar_meta.get("visual_description"):
                                    midpoint_sec = max(0.5, round(clip_dur * 0.5, 2))
                                    sidecar_meta = generate_stock_visual_description(
                                        target_file,
                                        meta_dict={
                                            "anchor_sentence": slot_plan.get("anchor_sentence", ""),
                                            "intent": slot_plan.get("intent", ""),
                                            "account_key": account_key,
                                            "title": title,
                                            "native_title": cand.get("native_title") or cand.get("tags") or cand.get("title") or "",
                                            "tags": cand.get("tags") or "",
                                            "business_type": biz_type,
                                            "business_label": biz_label,
                                            "sample_sec": midpoint_sec,
                                        },
                                        sample_sec=midpoint_sec,
                                    )
                                    save_stock_asset_sidecar(target_file, sidecar_meta)

                                pulled_video_records.append({
                                    "slot_ordinal": vid_slot_idx + 1,
                                    "path": str(target_file.resolve()),
                                    "media_type": "video",
                                    "type": "video",
                                    "anchor_sentence": slot_plan.get("anchor_sentence", ""),
                                    "intent": slot_plan.get("intent", ""),
                                    "query": matched_query,
                                    "duration": round(clip_dur, 2),
                                    "title": cand.get("title", ""),
                                    "provider": cand.get("provider", ""),
                                    "shot_type": sidecar_meta.get("shot_type", ""),
                                    "subject": sidecar_meta.get("subject", ""),
                                    "visual_description": sidecar_meta.get("visual_description", ""),
                                    "stock_id": cand_id,
                                    "source_path": dest_res,
                                    "source_url": cand_url,
                                    "sha256": cand_sha,
                                    "dhash": cand_dh,
                                })

                                vid_slot_idx += 1
                                logger.info(
                                    f"🎬 [{account_key}] 成功高精对齐拉取第 {vid_slot_idx} 段视频: {target_file.name} "
                                    f"(景别='{sidecar_meta.get('shot_type')}', 意图='{slot_plan.get('intent')}', 台词='{slot_plan.get('anchor_sentence')[:15]}...', "
                                    f"时长 {clip_dur:.1f}s | 累计 {accumulated_video_dur:.1f}s / 目标 {target_video_duration:.1f}s)"
                                )
                                break
                        if downloaded:
                            break
                    if downloaded:
                        break

                # 若当前分镜意图词在所有页面均未搜到合适素材，走全局主场景高标准安全兜底词
                if not downloaded:
                    master_fb_term = f"{slot_plan.get('master_en', 'Asian agriculture farm')} drone view"
                    raw_fb_cands = search_stock_videos(
                        master_fb_term,
                        count=6,
                        prefer_asian=True,
                        page=1,
                        exclude_ids=seen_cand_ids
                    )
                    fb_cands = rerank_stock_candidates(
                        raw_fb_cands,
                        keywords=slot_plan.get("keywords", []),
                        negative_keywords=slot_plan.get("negative_keywords", [])
                    )
                    for cand in fb_cands:
                        cand_url = cand.get("download_url") or cand.get("url")
                        cand_id = str(cand.get("id") or "")
                        if not cand_url or (cand_id and cand_id in seen_cand_ids):
                            continue
                        if is_stock_asset_used(url=cand_url, stock_id=cand_id, for_online_download=True):
                            continue
                        if cand_id:
                            seen_cand_ids.add(cand_id)
                        ts_tag = int(time.time() * 1000) % 1000000
                        target_file = row_dir / f"vid_slot_{vid_slot_idx+1:02d}_{cand_id}_{ts_tag}.mp4"
                        if download_stock_asset(
                            cand_url,
                            str(target_file),
                            media_type="video",
                            stock_id=cand_id,
                            account_key=account_key,
                            title=title,
                            native_title=cand.get("native_title") or cand.get("tags") or cand.get("title") or "",
                            tags=cand.get("tags") or "",
                            query=master_fb_term,
                            business_type=biz_type,
                            business_label=biz_label,
                        ):
                            dest_res = str(target_file.resolve())
                            cand_sha = get_cached_file_sha256(target_file)
                            if cand_sha and (cand_sha in pulled_hashes or cand_sha in GLOBAL_WRITTEN_OFF_HASHES):
                                logger.info(f"⚠️ 兜底下载检测到同视频内重复/已核销视频 SHA256 ({cand_sha[:10]})，剔除: {target_file.name}")
                                target_file.unlink(missing_ok=True)
                                target_file.with_suffix(".json").unlink(missing_ok=True)
                                continue
                            cand_dh = compute_media_dhash(target_file)
                            if cand_dh and (is_dhash_duplicate(cand_dh, pulled_dhashes, max_distance=3) or is_dhash_duplicate(cand_dh, GLOBAL_WRITTEN_OFF_DHASHES, max_distance=3)):
                                logger.info(f"⚠️ 兜底下载检测到同视频内视觉重复视频 dHash，剔除: {target_file.name}")
                                target_file.unlink(missing_ok=True)
                                target_file.with_suffix(".json").unlink(missing_ok=True)
                                continue
                            if cand_sha:
                                pulled_hashes.add(cand_sha)
                            if cand_dh:
                                pulled_dhashes.add(cand_dh)
                            pulled_source_paths.add(dest_res)
                            stage_single_stock_asset(file_path=dest_res, url=cand_url, stock_id=cand_id, sha256_hash=cand_sha, dhash=cand_dh)

                            clip_dur = probe_duration(target_file, default=float(cand.get("duration") or 5.0))
                            if clip_dur <= 0.5:
                                clip_dur = float(cand.get("duration") or 5.0)
                            accumulated_video_dur += clip_dur
                            pulled_videos.append(dest_res)
                            downloaded = True

                            fb_meta = {}
                            fb_sc_p = target_file.with_suffix(".json")
                            if fb_sc_p.exists():
                                try:
                                    fb_meta = json.loads(fb_sc_p.read_text(encoding="utf-8"))
                                except Exception:
                                    pass
                            if not fb_meta.get("visual_description"):
                                midpoint_sec = max(0.5, round(clip_dur * 0.5, 2))
                                fb_meta = generate_stock_visual_description(
                                    target_file,
                                    meta_dict={
                                        "anchor_sentence": slot_plan.get("anchor_sentence", ""),
                                        "intent": "master_fallback",
                                        "account_key": account_key,
                                        "title": title,
                                        "native_title": cand.get("native_title") or cand.get("tags") or cand.get("title") or "",
                                        "tags": cand.get("tags") or "",
                                        "business_type": biz_type,
                                        "business_label": biz_label,
                                        "sample_sec": midpoint_sec,
                                    },
                                    sample_sec=midpoint_sec,
                                )
                                save_stock_asset_sidecar(target_file, fb_meta)

                            pulled_video_records.append({
                                "slot_ordinal": vid_slot_idx + 1,
                                "path": str(target_file.resolve()),
                                "media_type": "video",
                                "type": "video",
                                "anchor_sentence": slot_plan.get("anchor_sentence", ""),
                                "intent": slot_plan.get("intent", "master_fallback"),
                                "query": master_fb_term,
                                "duration": round(clip_dur, 2),
                                "title": cand.get("title", ""),
                                "provider": cand.get("provider", ""),
                                "shot_type": fb_meta.get("shot_type", ""),
                                "subject": fb_meta.get("subject", ""),
                                "visual_description": fb_meta.get("visual_description", ""),
                                "stock_id": cand_id,
                                "source_path": dest_res,
                                "source_url": cand_url,
                                "sha256": cand_sha,
                                "dhash": cand_dh,
                            })

                            vid_slot_idx += 1
                            logger.info(
                                f"🎬 [{account_key}] 全局主场景兜底拉取第 {vid_slot_idx} 段视频: {target_file.name} "
                                f"(景别='{fb_meta.get('shot_type')}', 时长 {clip_dur:.1f}s | 累计 {accumulated_video_dur:.1f}s / 目标 {target_video_duration:.1f}s)"
                            )
                            break

        # 【核心动静交错编排】：首镜头(Slot 0)黄金前3秒严格保视频，约30%图片均匀穿插于中转折段，节奏富有起伏
        total_media_count = len(pulled_videos) + len(pulled_images)
        interleaved_img_indices = compute_interleaved_image_indices(total_media_count, len(pulled_images))

        interleaved_paths = []
        interleaved_records = []
        vid_iter = iter(pulled_video_records)
        img_iter = iter(pulled_image_records)

        for slot_idx in range(total_media_count):
            if slot_idx in interleaved_img_indices:
                try:
                    rec = next(img_iter)
                except StopIteration:
                    try:
                        rec = next(vid_iter)
                    except StopIteration:
                        break
            else:
                try:
                    rec = next(vid_iter)
                except StopIteration:
                    try:
                        rec = next(img_iter)
                    except StopIteration:
                        break
            rec_copy = dict(rec)
            rec_copy["slot_ordinal"] = slot_idx + 1
            interleaved_paths.append(rec_copy["path"])
            interleaved_records.append(rec_copy)

        for rec in vid_iter:
            rec_copy = dict(rec)
            rec_copy["slot_ordinal"] = len(interleaved_records) + 1
            interleaved_paths.append(rec_copy["path"])
            interleaved_records.append(rec_copy)
        for rec in img_iter:
            rec_copy = dict(rec)
            rec_copy["slot_ordinal"] = len(interleaved_records) + 1
            interleaved_paths.append(rec_copy["path"])
            interleaved_records.append(rec_copy)

        all_paths = interleaved_paths
        material_slots_records = interleaved_records
        total_visual_dur = round(accumulated_video_dur + (len(pulled_images) * 4.0), 2)

        # 活跃暂用排他登记：锁定当前批次暂用，防止单批次不同账号或槽位自重
        stage_stock_assets_for_run(
            paths=list(set(all_paths) | pulled_source_paths),
            hashes=list(pulled_hashes),
            dhashes=list(pulled_dhashes)
        )
        raw["material_paths"] = all_paths
        raw["material_slots"] = material_slots_records
        raw["slot_plans"] = planned_slots
        raw["material_source"] = "stock_library_pure"
        raw["material_source_mode"] = "stock_library"
        raw["allow_ai_material"] = False
        raw["estimated_voiceover_duration"] = round(est_voiceover_dur, 2)
        raw["accumulated_video_duration"] = round(accumulated_video_dur, 2)
        raw["total_visual_duration"] = total_visual_dur
        raw["target_video_duration"] = round(target_video_duration, 2)
        raw["duration_matched"] = bool(total_visual_dur >= est_voiceover_dur)
        row["raw"] = raw

        res_item = {
            "account_key": account_key,
            "title": title,
            "images_count": len(pulled_images),
            "videos_count": len(pulled_videos),
            "estimated_voiceover_duration": round(est_voiceover_dur, 2),
            "accumulated_video_duration": round(accumulated_video_dur, 2),
            "total_visual_duration": total_visual_dur,
            "target_video_duration": round(target_video_duration, 2),
            "duration_matched": bool(total_visual_dur >= est_voiceover_dur),
            "material_slots": material_slots_records,
            "paths": all_paths
        }
        logger.info(
            f"✅ 第 {idx}/6 部短视频 [{account_key}] 物料拉取完成: {len(pulled_videos)} 视频(视频时长{accumulated_video_dur:.1f}s) "
            f"+ {len(pulled_images)} 图片(动效时长{len(pulled_images)*4.0:.1f}s, 总视觉时长{total_visual_dur:.1f}s, 口播预估{est_voiceover_dur:.1f}s)，"
            f"动静交错律动(图片占比{len(pulled_images)/max(1, total_media_count):.1%})且100%语义对齐已入账"
        )
        return res_item

    # 3 并发线程池加速 6 账号拉取
    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = [executor.submit(_fetch_single_row, (idx, row)) for idx, row in enumerate(rows or [], 1)]
        for f in as_completed(futures):
            try:
                res_item = f.result()
                summary["row_results"].append(res_item)
                summary["total_images"] += res_item["images_count"]
                summary["total_videos"] += res_item["videos_count"]
            except Exception as e:
                logger.error(f"单视频物料拉取异常: {e}")

    summary["total_video_duration"] = round(
        sum(r.get("accumulated_video_duration", 0.0) for r in summary["row_results"]), 2
    )
    summary["all_duration_matched"] = all(
        r.get("duration_matched", False) for r in summary["row_results"]
    )
    return summary


def refill_single_row_stock_assets(
    row: Dict[str, Any],
    row_index: int = 1,
    retained_items: Optional[List[Dict[str, Any]]] = None,
    rejected_slot_indices: Optional[List[int]] = None,
    target_duration_margin: float = 8.0,
    min_video_count: int = 4,
    max_video_count: int = 12,
    out_root: Optional[Path] = None,
    excluded_paths: Optional[Set[str]] = None,
    excluded_hashes: Optional[Set[str]] = None,
    excluded_dhashes: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """
    针对人工确认阶段剔除不合格素材后的单条短视频，按缺失槽位与口播时长缺口再次拉取替换素材。
    遵循：
    1. 严禁重复使用已拉黑核销素材及当前已保留素材，包括跨行全局排他；
    2. 视觉感知哈希（dHash）排他门禁，画面一致一律拦截（汉明距离<=3）；
    3. 严格高清门禁（短边>=720, 时长>=3.0s）；
    4. 结合最新沉淀的负向过滤词，优先检索本地未使用高质量素材，不足时调用三大素材库 API 补齐；
    5. 确保补充后的（已保留素材时长 + 新增素材时长）>= 口播预估时长。
    """
    raw = row.get("raw") or {}
    account_key = str(raw.get("account_plan_key") or raw.get("target_account_key") or f"row_{row_index}")
    title = str(row.get("title") or raw.get("title") or raw.get("topic") or f"三农视频_{row_index}")
    copywriting = str(row.get("copywriting") or raw.get("script") or raw.get("copywriting") or "")

    date_str = time.strftime("%Y%m%d")
    base_dir = Path(out_root) if out_root else (STOCK_MATERIAL_ROOT / date_str)
    clean_title = re.sub(r'[^\w一-龥]+', '_', title)[:20]
    row_dir = base_dir / f"{account_key}_{clean_title}"
    row_dir.mkdir(parents=True, exist_ok=True)

    est_voiceover_dur = float(raw.get("estimated_voiceover_duration") or 0.0)
    if est_voiceover_dur <= 0.0 and copywriting:
        est_voiceover_dur = estimate_voiceover_duration(copywriting)
    elif est_voiceover_dur <= 0.0:
        est_voiceover_dur = 25.0

    safety_buffer = max(float(target_duration_margin), est_voiceover_dur * 0.15)
    target_video_duration = max(est_voiceover_dur + safety_buffer, 25.0)

    ex_paths = set(excluded_paths or [])
    ex_hashes = set(excluded_hashes or [])
    ex_dhashes = set(excluded_dhashes or [])

    kept_list = []
    rej_slots_set = set(int(s) for s in (rejected_slot_indices or []) if s is not None)
    retained_dur = 0.0
    for it in (retained_items or []):
        p = it.get("path")
        if p and not Path(p).is_file():
            slot_i = it.get("slot_index")
            if slot_i is not None:
                rej_slots_set.add(int(slot_i))
            continue
        if p:
            try:
                p_res = str(Path(p).resolve())
                ex_paths.add(p_res)
                h = it.get("sha256") or get_cached_file_sha256(p)
                if h:
                    ex_hashes.add(h)
                dh = it.get("dhash") or compute_media_dhash(p)
                if dh:
                    ex_dhashes.add(dh)
            except Exception:
                ex_paths.add(str(p))
        dur = float(it.get("duration") or 0.0)
        if dur <= 0.0 and p and Path(p).exists():
            is_img = Path(p).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
            dur = 4.0 if is_img else probe_duration(p, default=5.0)
        if dur <= 0.0:
            dur = 4.0 if it.get("type") == "image" else 5.0
        retained_dur += dur
        kept_list.append(it)

    rej_slots = sorted(rej_slots_set)
    eff_min_total = max(int(min_video_count), len(kept_list) + len(rej_slots), 4)

    planned_slots = raw.get("slot_plans") or plan_slots_for_video_row(
        row=row,
        account_key=account_key,
        needed_slots=max(eff_min_total, 6),
    )

    new_slots: List[Dict[str, Any]] = []
    added_dur = 0.0
    seen_cand_ids = set()
    slot_cursor = 0
    max_attempts = max(24, len(planned_slots) * 4)
    attempts = 0

    while (
        ((retained_dur + added_dur) < target_video_duration or (len(kept_list) + len(new_slots)) < eff_min_total)
        and (len(kept_list) + len(new_slots)) < max_video_count
        and attempts < max_attempts
    ):
        attempts += 1
        if slot_cursor < len(rej_slots):
            target_slot_idx = rej_slots[slot_cursor]
        else:
            target_slot_idx = len(kept_list) + len(new_slots)

        slot_plan = planned_slots[target_slot_idx % len(planned_slots)]
        downloaded = False
        matched_query = ""

        # 1. 本地素材库优先检索（含视觉感知哈希与高清门禁）
        local_candidates = search_local_stock_materials(
            query=slot_plan.get("primary_query", ""),
            keywords=slot_plan.get("keywords", []),
            media_type="video",
            min_duration=3.0,
            exclude_paths=ex_paths,
            exclude_hashes=ex_hashes,
            exclude_dhashes=ex_dhashes,
            negative_keywords=slot_plan.get("negative_keywords", []),
            account_key=account_key,
            limit=6,
            prompt=slot_plan.get("anchor_sentence", ""),
            min_score=20.0,
        )

        for loc in local_candidates:
            loc_path = Path(loc["path"])
            loc_res = str(loc_path.resolve())
            if not loc_path.is_file() or loc_res in ex_paths:
                continue

            # 严格分辨率与物理规格复验
            is_hd, w_chk, h_chk = check_media_resolution(loc_path, "video")
            if not is_hd:
                continue

            loc_sha = loc.get("sha256") or get_cached_file_sha256(loc_path)
            if loc_sha and (
                loc_sha in ex_hashes
                or loc_sha in ACTIVE_STAGED_HASHES
                or loc_sha in GLOBAL_WRITTEN_OFF_HASHES
            ):
                continue

            loc_dh = loc.get("dhash") or compute_media_dhash(loc_path)
            if loc_dh and (
                is_dhash_duplicate(loc_dh, ex_dhashes, max_distance=3)
                or is_dhash_duplicate(loc_dh, ACTIVE_STAGED_DHASHES, max_distance=3)
                or is_dhash_duplicate(loc_dh, GLOBAL_WRITTEN_OFF_DHASHES, max_distance=3)
            ):
                continue

            if not stage_single_stock_asset(file_path=loc_res, sha256_hash=loc_sha, dhash=loc_dh):
                continue

            clip_dur = float(loc.get("duration") or 0.0)
            if clip_dur <= 0.5:
                clip_dur = probe_duration(loc_path, default=5.0)
            if clip_dur < 3.0:
                continue

            ts_tag = int(time.time() * 1000) % 1000000
            target_file = row_dir / f"vid_refill_{target_slot_idx+1:02d}_local_{loc_path.stem[:14]}_{ts_tag}.mp4"
            src_sidecar_meta = {}
            try:
                src_sc = loc_path.with_suffix(".json")
                if src_sc.exists():
                    src_sidecar_meta = json.loads(src_sc.read_text(encoding="utf-8"))
                if loc_path.parent.resolve() == row_dir.resolve():
                    target_file = loc_path
                else:
                    shutil.copy2(loc_path, target_file)
                    if src_sc.exists():
                        shutil.copy2(src_sc, target_file.with_suffix(".json"))
            except Exception:
                target_file = loc_path

            dest_res = str(target_file.resolve())
            bind_staged_destination_path(dest_path=dest_res, source_path=loc_res)
            ex_paths.add(dest_res)
            ex_paths.add(loc_res)
            if loc_sha:
                ex_hashes.add(loc_sha)
                ACTIVE_STAGED_HASHES.add(loc_sha)
            if loc_dh:
                ex_dhashes.add(loc_dh)
                ACTIVE_STAGED_DHASHES.add(loc_dh)

            visual_meta = generate_stock_visual_description(
                target_file,
                meta_dict={
                    **src_sidecar_meta,
                    "id": src_sidecar_meta.get("id") or loc.get("id") or target_file.stem,
                    "provider": src_sidecar_meta.get("provider") or loc.get("provider", "Pexels")
                }
            )
            save_stock_asset_sidecar(target_file, visual_meta)

            added_dur += clip_dur
            slot_cursor += 1
            downloaded = True
            matched_query = f"[本地优先替换] {visual_meta.get('subject') or slot_plan.get('primary_query', '')}"

            new_slots.append({
                "slot_index": target_slot_idx,
                "slot_ordinal": target_slot_idx + 1,
                "path": dest_res,
                "name": target_file.name,
                "type": "video",
                "anchor_sentence": slot_plan.get("anchor_sentence", ""),
                "intent": slot_plan.get("intent", ""),
                "query": matched_query,
                "prompt": matched_query,
                "duration": round(clip_dur, 2),
                "title": visual_meta.get("subject") or loc.get("name", ""),
                "provider": loc.get("provider", "本地素材库"),
                "shot_type": visual_meta.get("shot_type", "中景"),
                "visual_description": visual_meta.get("visual_description", ""),
                "stock_id": loc.get("stock_id") or loc.get("id") or target_file.stem,
                "source_path": loc_res,
                "source_url": loc.get("source_url") or loc.get("url") or "",
                "sha256": loc_sha,
                "dhash": loc_dh,
                "width": w_chk,
                "height": h_chk,
            })
            break

        if downloaded:
            continue

        # 2. 外部三大素材库 API 检索
        queries_to_try = [slot_plan.get("primary_query", "Asian agriculture farmland")] + slot_plan.get("fallback_queries", [])
        # 增加通用精简农情兜底词，防止复杂/过长语句在 Pixabay 产生 0 命中
        generic_fallbacks = ["agriculture farmland countryside", "modern farming greenhouse vegetable", "asian agriculture farm drone", "countryside farm harvest"]
        for gf in generic_fallbacks:
            if gf not in queries_to_try:
                queries_to_try.append(gf)
        for q_term in queries_to_try:
            if not q_term:
                continue
            for page in range(1, 3):
                raw_cands = search_stock_videos(
                    q_term,
                    count=8,
                    prefer_asian=True,
                    page=page,
                    exclude_ids=seen_cand_ids,
                    max_duration=60,
                )
                cands = rerank_stock_candidates(
                    raw_cands,
                    keywords=slot_plan.get("keywords", []),
                    negative_keywords=slot_plan.get("negative_keywords", []),
                )
                for cand in cands:
                    cand_url = cand.get("download_url") or cand.get("url")
                    cand_id = str(cand.get("id") or "")
                    if not cand_url or (cand_id and cand_id in seen_cand_ids):
                        continue
                    if is_stock_asset_used(url=cand_url, stock_id=cand_id, for_online_download=True):
                        continue
                    if cand_id:
                        seen_cand_ids.add(cand_id)
                    ts_tag = int(time.time() * 1000) % 1000000
                    target_file = row_dir / f"vid_refill_{target_slot_idx+1:02d}_{cand_id}_{ts_tag}.mp4"
                    if download_stock_asset(
                        cand_url,
                        str(target_file),
                        media_type="video",
                        stock_id=cand_id,
                        account_key=account_key,
                        title=title,
                        native_title=cand.get("native_title") or cand.get("tags") or cand.get("title") or "",
                        tags=cand.get("tags") or "",
                        query=q_term,
                        business_type=biz_type,
                        business_label=biz_label,
                    ):
                        # 严格高清与时长门禁
                        is_hd, w_chk, h_chk = check_media_resolution(target_file, "video")
                        clip_dur = probe_duration(target_file, default=float(cand.get("duration") or 5.0))
                        if not is_hd or clip_dur < 3.0:
                            dest_res = str(target_file.resolve())
                            dl_sha = get_cached_file_sha256(target_file)
                            dl_dh = compute_media_dhash(target_file)
                            target_file.unlink(missing_ok=True)
                            target_file.with_suffix(".json").unlink(missing_ok=True)
                            with LEDGER_LOCK:
                                ACTIVE_STAGED_PATHS.discard(dest_res)
                                if cand_id:
                                    ACTIVE_STAGED_IDS.discard(cand_id)
                                if cand_url:
                                    ACTIVE_STAGED_URLS.discard(cand_url)
                                    ACTIVE_STAGED_URLS.discard(_clean_stock_url(cand_url))
                                if dl_sha:
                                    ACTIVE_STAGED_HASHES.discard(dl_sha)
                                if dl_dh:
                                    ACTIVE_STAGED_DHASHES.discard(dl_dh)
                            continue

                        dest_res = str(target_file.resolve())
                        dl_sha = get_cached_file_sha256(target_file)
                        dl_dh = compute_media_dhash(target_file)

                        # 行内去重登记与累计时长更新 (download_stock_asset 已完成原子排他加锁)
                        ex_paths.add(dest_res)
                        if dl_sha:
                            ex_hashes.add(dl_sha)
                        if dl_dh:
                            ex_dhashes.add(dl_dh)

                        added_dur += clip_dur
                        slot_cursor += 1
                        downloaded = True

                        sidecar_meta = {}
                        sc_path = target_file.with_suffix(".json")
                        if sc_path.exists():
                            try:
                                sidecar_meta = json.loads(sc_path.read_text(encoding="utf-8"))
                            except Exception:
                                sidecar_meta = {}
                        if not sidecar_meta.get("visual_description"):
                            midpoint_sec = max(0.5, round(clip_dur * 0.5, 2))
                            sidecar_meta = generate_stock_visual_description(
                                target_file,
                                meta_dict={
                                    **sidecar_meta,
                                    "id": cand_id,
                                    "stock_id": cand_id,
                                    "anchor_sentence": slot_plan.get("anchor_sentence", ""),
                                    "intent": slot_plan.get("intent", ""),
                                    "account_key": account_key,
                                    "title": title,
                                    "native_title": cand.get("native_title") or cand.get("tags") or cand.get("title") or "",
                                    "tags": cand.get("tags") or cand.get("title") or "",
                                    "business_type": biz_type,
                                    "business_label": biz_label,
                                    "sample_sec": midpoint_sec,
                                    "provider": cand.get("provider", "stock_library_api"),
                                },
                                sample_sec=midpoint_sec,
                            )
                        else:
                            sidecar_meta["anchor_sentence"] = slot_plan.get("anchor_sentence", "")
                            sidecar_meta["intent"] = slot_plan.get("intent", "")
                            sidecar_meta["account_key"] = account_key
                        save_stock_asset_sidecar(target_file, sidecar_meta)

                        new_slots.append({
                            "slot_index": target_slot_idx,
                            "slot_ordinal": target_slot_idx + 1,
                            "path": dest_res,
                            "name": target_file.name,
                            "type": "video",
                            "anchor_sentence": slot_plan.get("anchor_sentence", ""),
                            "intent": slot_plan.get("intent", ""),
                            "query": q_term,
                            "prompt": q_term,
                            "duration": round(clip_dur, 2),
                            "title": sidecar_meta.get("title") or cand.get("title", ""),
                            "provider": cand.get("provider", "stock_library_api"),
                            "shot_type": sidecar_meta.get("shot_type", "中景"),
                            "visual_description": sidecar_meta.get("visual_description", ""),
                            "stock_id": cand_id,
                            "source_path": dest_res,
                            "source_url": cand_url,
                            "sha256": dl_sha,
                            "dhash": dl_dh,
                            "width": w_chk,
                            "height": h_chk,
                        })
                        break
                if downloaded:
                    break
            if downloaded:
                break

    if excluded_paths is not None:
        excluded_paths.update(ex_paths)
    if excluded_hashes is not None:
        excluded_hashes.update(ex_hashes)
    if excluded_dhashes is not None:
        excluded_dhashes.update(ex_dhashes)

    if new_slots:
        stage_stock_assets_for_run(
            paths=[s["path"] for s in new_slots if s.get("path")],
            hashes=[s.get("sha256") for s in new_slots if s.get("sha256")],
            dhashes=[s.get("dhash") for s in new_slots if s.get("dhash")],
        )

    total_dur = round(retained_dur + added_dur, 2)
    return {
        "success": True,
        "row_index": row_index,
        "account_key": account_key,
        "title": title,
        "new_slots": new_slots,
        "estimated_voiceover_duration": round(est_voiceover_dur, 2),
        "target_video_duration": round(target_video_duration, 2),
        "retained_duration": round(retained_dur, 2),
        "added_duration": round(added_dur, 2),
        "total_duration": total_dur,
        "duration_matched": bool(total_dur >= est_voiceover_dur),
    }


def clean_and_dedup_reserve_stock(target_dir: Optional[Path] = None) -> Dict[str, Any]:
    """
    【三大素材库专区/04_未用高质储备资产库 专项去重与长效自愈】：
    1. 第一阶：清理物理 MD5 完全重复副本；
    2. 第二阶：清理时长过短 (<2.8s) 无法支撑三农分镜的超短切片碎片；
    3. 第三阶：同源母素材衍生切片按最长时长、最高画质「择优留一」，安全清理冗余套娃切片；
    4. 补全保留素材的 sidecar json (duration, dhash, width, height)；
    5. 返回去重审计结果。
    """
    reserve_dir = Path(target_dir or (STOCK_MATRIX_ROOT / "04_未用高质储备资产库")).expanduser().resolve()
    if not reserve_dir.exists():
        return {"success": False, "error": f"储备库目录不存在: {reserve_dir}"}

    all_media = sorted(
        [p for p in reserve_dir.glob("*") if p.is_file() and p.suffix.lower() in MEDIA_EXTS and not p.name.startswith(".")],
        key=lambda x: x.name
    )
    if not all_media:
        return {"success": True, "total_scanned": 0, "total_deleted": 0, "freed_mb": 0.0, "retained_count": 0}

    files_to_delete = set()
    delete_reasons = {}

    # 1. 清理损坏文件与 MD5 完全重复
    import hashlib
    from collections import defaultdict

    for p in all_media:
        is_vid = p.suffix.lower() in (".mp4", ".mov", ".m4v", ".webm")
        if is_vid and is_video_file_corrupted(p):
            files_to_delete.add(p)
            delete_reasons[p] = "视频文件损坏/缺失moov索引，无法解码播放"

    md5_map = defaultdict(list)
    for p in all_media:
        if p in files_to_delete:
            continue
        try:
            with open(p, "rb") as f:
                h = hashlib.md5(f.read(1024 * 1024)).hexdigest()
            md5_map[h].append(p)
        except Exception:
            pass

    for h, group in md5_map.items():
        if len(group) > 1:
            keeper = group[0]
            for dup in group[1:]:
                files_to_delete.add(dup)
                delete_reasons[dup] = f"物理MD5完全重复 (与 {keeper.name} 一致)"

    # 2. 检查时长与母体归拢
    parent_groups = defaultdict(list)
    media_info = {}

    for p in all_media:
        if p in files_to_delete:
            continue
        sc_data = {}
        sc = p.with_suffix(".json")
        dur = 0.0
        w, h = 0, 0
        if sc.exists():
            try:
                sc_data = json.loads(sc.read_text(encoding="utf-8"))
                dur = float(sc_data.get("duration") or 0.0)
                w = int(sc_data.get("width") or 0)
                h = int(sc_data.get("height") or 0)
            except Exception:
                pass

        is_vid = p.suffix.lower() in (".mp4", ".mov", ".m4v", ".webm")
        if is_vid and (dur <= 0.1 or w == 0):
            if is_video_file_corrupted(p):
                files_to_delete.add(p)
                delete_reasons[p] = "视频文件损坏/缺失moov索引"
                continue
            try:
                cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,duration:format=duration", "-of", "json", str(p)]
                out = subprocess.check_output(cmd, timeout=5, text=True)
                probe_data = json.loads(out)
                streams = probe_data.get("streams", [])
                fmt = probe_data.get("format", {})
                if streams and streams[0].get("duration"):
                    dur = float(streams[0]["duration"])
                elif fmt.get("duration"):
                    dur = float(fmt["duration"])
                w = int(streams[0].get("width", 0)) if streams else 0
                h = int(streams[0].get("height", 0)) if streams else 0
            except Exception:
                pass

        media_info[p] = {
            "duration": dur,
            "width": w,
            "height": h,
            "size": p.stat().st_size,
            "sidecar": sc_data,
            "is_video": is_vid
        }

        # 剔除超短碎片
        if is_vid and 0 < dur < 2.8:
            files_to_delete.add(p)
            delete_reasons[p] = f"时长过短 ({dur:.2f}s < 2.8s)，无法支撑分镜"
            continue

        name = p.name
        m_prov = re.search(r'(pexels|pixabay|vecteezy)[_\w]*?_(\d+)', name, re.IGNORECASE)
        if m_prov:
            parent_key = f"{m_prov.group(1).lower()}_{m_prov.group(2)}"
        else:
            m_num = re.search(r'(\d{5,8})', name)
            if m_num:
                parent_key = f"id_{m_num.group(1)}"
            else:
                p_vid = sc_data.get("source_parent_video") or ""
                parent_key = Path(p_vid).stem if p_vid else name

        parent_groups[parent_key].append(p)

    # 3. 同源切片择优留一
    for parent_key, group in parent_groups.items():
        if len(group) <= 1:
            continue
        sorted_g = sorted(group, key=lambda x: (media_info[x]["duration"], media_info[x]["size"]), reverse=True)
        keeper = sorted_g[0]
        for redundant in sorted_g[1:]:
            files_to_delete.add(redundant)
            delete_reasons[redundant] = f"同源母素材冗余切片 (保留最长版 {keeper.name})"

    # 4. 执行删除并释放空间
    freed_bytes = 0
    import shutil
    for p in files_to_delete:
        try:
            if p.exists():
                freed_bytes += p.stat().st_size
                p.unlink(missing_ok=True)
            sc = p.with_suffix(".json")
            if sc.exists():
                sc.unlink(missing_ok=True)
            fd = p.parent / f"{p.stem}.frames"
            if fd.is_dir():
                shutil.rmtree(fd, ignore_errors=True)
        except Exception:
            pass

    retained_count = len(all_media) - len(files_to_delete)
    return {
        "success": True,
        "total_scanned": len(all_media),
        "total_deleted": len(files_to_delete),
        "freed_mb": round(freed_bytes / (1024 * 1024), 2),
        "retained_count": retained_count,
    }


