# -*- coding: utf-8 -*-
"""
短视频矩阵首评生成器与双向核验知识库引擎 (api_first_comment.py)
核心职能：
1. 【强相关首评生成】：严格基于口播台本事实、真实资源编号与三农痛点生成三段式置顶首评（干货事实排雷 + 同行利益互动 + 暗号索取钩子），杜绝空谈口号。
2. 【双向实体核验】：比对线上视频标题/描述与本地成片记录，防止ID漂移和张冠李戴。
3. 【确权知识库沉淀】：首评置顶成功后将 video_id 与底层资产档案绑定为 Certified Knowledge，为后续私信/评论获客自动化提供100%准确应答。

Author: Claude & 辉哥
Date: 2026-10-19
"""

import os
import re
import json
import time
import logging
from pathlib import Path
from datetime import datetime

import land_facts

logger = logging.getLogger("api_first_comment")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("[%(asctime)s][%(levelname)s] %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

# 存储路径
DATA_DIR = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/data/matrix_publish")
TASKS_FILE = DATA_DIR / "publish_tasks.json"
MIX_JOBS_FILE = DATA_DIR / "mix_jobs.json"
CERTIFIED_KB_FILE = DATA_DIR / "matrix_video_knowledge_base.json"
BOT_KB_FILE = Path("/path/to/home/.openclaw/skills/douyin-social-bot/scripts/matrix_video_knowledge_base.json")


def _now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _normalize_text(text: str) -> str:
    """去标点符号与空白字符的标准文本归一化"""
    if not text:
        return ""
    t = re.sub(r"[^\w一-龥]", "", str(text).lower())
    return t


# =====================================================================
# 1. 农业事实与实体提取引擎 (Fact & Entity Extractor)
# =====================================================================

def extract_agri_facts(title: str, copywriting: str, ylh_id: str = "") -> dict:
    """地块事实只来自资源档案（land_facts），没有档案就全部留空。

    标题和文案只用来判断风险话题，不再从中猜面积、地点、租金和水电路。
    """
    combined = f"{title or ''}\n{copywriting or ''}"
    land = land_facts.get_land_facts(ylh_id) or {}
    infrastructure = [land_facts.clip_fact(land[k]) for k in ("water", "power", "road") if land.get(k)]
    risk_points = []
    if any(k in combined for k in ("非农", "看护", "耕地", "红线", "硬化")):
        risk_points.append("耕地严禁擅自硬化或搭盖永久性建筑，建看护棚须合规向村社及农业部门备案")
    if any(k in combined for k in ("代持", "流转履约险", "权属", "合同")):
        risk_points.append("签约前务必核对村集体备案权属证明与合同代持防坑条款")
    if any(k in combined for k in ("验货标准", "芯部温度", "农残")):
        risk_points.append("果蔬采收需盯紧预冷时间、芯部温度及农残批次快检")
    if not risk_points:
        risk_points.append("严格遵守耕地保护与非农化底线，承租须走正规村集体网签流转合同")
    return {
        "area": land.get("area", ""),
        "location": land.get("location", ""),
        "soil_type": "",
        "rent_price": land.get("rent", ""),
        "transfer_fee": land.get("transfer_fee", ""),
        "payment_term": land_facts.clip_fact(land.get("payment", "")),
        "rent_free": "",
        "delivery_standard": "",
        "crop_now": land_facts.clip_fact(land.get("crop_now", "")),
        "restriction": land_facts.clip_fact(land.get("restriction", "")),
        "infrastructure": infrastructure,
        "risk_points": risk_points,
        "crop_suggestions": [],
        "ylh_id": str(ylh_id or "").strip(),
    }


def _land_intro(facts: dict) -> str:
    """“四川南充仪陇这块246亩（台账编号：…）”。缺什么就不写什么。"""
    if "XQ" in str(facts.get("ylh_id") or ""):  # 求租需求不是地块，不能说成“这块地”
        return ""
    place = f"{facts['location']}这块{facts['area']}" if facts.get("location") else (f"这块{facts['area']}" if facts.get("area") else "")
    tag = f"（台账编号：{facts['ylh_id']}）" if facts.get("ylh_id") and place else ""
    return place + tag


def _rent_sentence(facts: dict) -> str:
    rent = str(facts.get("rent_price") or "")
    if not rent:
        return ""
    return f"档案租金{rent}元/亩/年" if re.fullmatch(r"\d+(?:\.\d+)?", rent) else f"档案报价{rent}"


def _join_facts(*items) -> str:
    return "；".join(str(x) for x in items if x)


# =====================================================================
# 2. 强相关三段式首评生成器 (Strong Correlation Comment Generator)
# =====================================================================

DEMAND_LEAD_KEYWORD = "【有地】"
DEMAND_LEAD_MAGNET = "《找地需求对接登记》"


def _is_demand_target(ylh_id: str, content_kind: str) -> bool:
    return "XQ" in str(ylh_id or "").upper() or "demand" in str(content_kind or "").lower()


def _demand_cover_fields_for(ylh_id: str, account_key: str) -> dict:
    """从找地需求档案取公开字段（求租/面积/用途/地区/条件），取不到就返回空。"""
    try:
        import api_daily_ops
        import api_resource_management
        prof = api_resource_management.find_profile_by_ylh_id(ylh_id) if ylh_id else None
        if not prof:
            return {}
        brief = api_daily_ops._demand_brief_public(prof)
        return api_daily_ops.build_demand_cover_fields(brief, account_key) or {}
    except Exception as e:
        logger.warning(f"[first_comment] 读取找地需求档案失败 {ylh_id}: {e}")
        return {}


def build_demand_comment(ylh_id: str = "", account_key: str = "", fields: dict | None = None) -> dict:
    """路径 C 找地需求视频的首评与私信引导：只用档案公开字段，不写客户姓名和电话。
    抖音引导评论区回复【有地】+地区面积；视频号引导私信或转给有地的朋友。"""
    account_key = str(account_key or "").strip().lower()
    d = fields if fields is not None else _demand_cover_fields_for(ylh_id, account_key)
    need = "".join(str(d.get(k) or "").strip() for k in ("method", "area", "usage")) or "找地"
    region = str(d.get("region") or "").strip()
    condition = str(d.get("condition") or "").strip()
    desc = f"客户{need}" + (f"，意向区域{region}" if region else "") + (f"，{condition}" if condition else "") + "。"
    kw = DEMAND_LEAD_KEYWORD
    if account_key.startswith("wechat"):
        part2 = f"手上有合适地块的朋友，可以直接私信，或在评论区回复{kw}留下地区和面积；也可以转给身边有地的业主。"
    else:
        part2 = f"手上有合适地块的业主，评论区回复{kw}并留下地区和面积，我们核对条件后私信对接。"
    part3 = "只对接真实地块；闲置地块也可以在【芋灵辉农业信息】免费登记。"
    first_comment = f"🌾【找地需求】：{desc}\n\n👉【有地对接】：{part2}\n\n📌【说明】：{part3}"
    if len(first_comment) > 250:
        first_comment = f"🌾{desc}\n\n👉{part2}"
    if len(first_comment) > 250:
        first_comment = first_comment[:250]
    tag = f"（需求编号：{ylh_id}）" if ylh_id else ""
    private_message_lead = (
        f"您好！看到您在找地需求视频下的留言。这位客户{need}" + (f"，意向区域{region}" if region else "")
        + (f"，{condition}" if condition else "") + f"。{tag}\n"
        "麻烦发一下您地块的具体位置、面积、水电路情况和几张现场照片，我们核对条件后尽快和您对接。"
    )
    trigger_words = ["有地", "我有地", "有地块", "出租", "转让", "流转", "多少亩", "面积", "在哪", "位置",
                     "租金", "联系", "微信", "电话", "对接"]
    for v in (d.get("area"), region):
        if v:
            trigger_words.append(str(v))
    return {
        "first_comment": first_comment,
        "lead_keyword": kw,
        "lead_magnet_title": DEMAND_LEAD_MAGNET,
        "private_message_lead": private_message_lead,
        "facts": {"ylh_id": ylh_id, "demand": dict(d)},
        "trigger_words": list(dict.fromkeys(trigger_words)),
        "summary": desc[:60],
    }


def generate_strong_correlation_comment(
    title: str,
    copywriting: str = "",
    topic: str = "",
    ylh_id: str = "",
    content_kind: str = "",
    account_key: str = ""
) -> dict:
    """
    生成三段式强相关首评与自动化获客元数据（黄金30分钟点火机制）：
    三大梯队固定诱饵定向匹配：
    - 梯队 1 (douyin_1 & wechat_1): 【实勘】 - 《全要素客观实勘测绘档案与水电路排查表》
    - 梯队 2 (douyin_2 & wechat_2): 【算账】 - 《地块产业适种推荐模型与全周期经营测算Excel》
    - 梯队 3 (douyin_3 & wechat_3): 【合同】 - 《坚守耕地红线自查表与流转合同避坑条款》
    三段式结构：
    1. 【实盘干货/事实定性】：结合文案中的具体数字、设施、违规红线。
    2. 【同行利益互动】：抛出直击行业成本/收益的真实提问。
    3. 【暗号留资钩子】：专属暗号代码，引导索取对口工具表单或实地档案。
    """
    title = str(title or "").strip()
    copywriting = str(copywriting or "").strip()
    topic = str(topic or "").strip()
    account_key = str(account_key or "").strip().lower()

    # 路径 C 找地需求：不发实勘/算账资料，改成"有地对接"
    if _is_demand_target(ylh_id, content_kind):
        return build_demand_comment(str(ylh_id or "").strip(), account_key)

    # 如果文案为空，从成片库或混合任务反查文案
    if not copywriting:
        try:
            import api_matrix_publish
            copywriting = api_matrix_publish._resolve_video_copywriting("", title, "")
        except Exception:
            pass

    facts = extract_agri_facts(title, copywriting, ylh_id)
    combined = f"{title} {copywriting} {topic}"

    # 确定场景类型与定制话术
    part1_fact = ""
    part2_interact = ""
    part3_magnet = ""
    lead_keyword = ""
    lead_magnet_title = ""
    private_message_lead = ""
    intro = _land_intro(facts)
    ylh_tag = f"（台账编号：{facts['ylh_id']}）" if facts.get("ylh_id") else ""
    site_facts = _join_facts(*facts["infrastructure"], facts["crop_now"], facts["restriction"])
    money_facts = _join_facts(
        _rent_sentence(facts),
        f"转让费{facts['transfer_fee']}万元" if facts.get("transfer_fee") else "",
        f"付款方式：{facts['payment_term']}" if facts.get("payment_term") else "",
        facts["restriction"],
    )

    # --- 1. 梯队与账号优先匹配 (黄金30分钟点火诱饵 + 免费查/免费发闭环) ---
    if account_key in ["douyin_1", "wechat_1"] or any(k in combined for k in ["实勘", "坡度", "落差", "四至", "机耕道", "水利", "水源", "排灌", "动力电", "水电路", "黑沙土", "土壤"]):
        lead_keyword = "【实勘】"
        lead_magnet_title = "《全要素客观实勘测绘档案与水电路排查表》"
        part1_fact = f"看地别只看航拍。{intro}，档案写明：{site_facts}。以上为业主提供的信息，接手前请到现场核实。" if intro and site_facts else "看地别只看航拍，高低落差、进出水渠、电容和机耕道通行都要到现场逐项核对。"
        part2_interact = "同行老铁们，你们去实地看地最怕踩什么坑？是隐蔽排水压力、机耕道卡车进不去还是电容不足？欢迎在评论区交流实勘经验！"
        part3_magnet = f"视频同款《全要素客观实勘测绘档案与水电路排查表》可在评论区留言{lead_keyword}查阅；有闲置场地或找地需求也可在【芋灵辉农业信息】登记。"
        private_message_lead = (
            f"老铁好！看到你在客观实勘视频下的留言。为您送上《全要素客观实勘测绘档案与水电路排查表》！\n"
            f"📌 【免费查地/发地通道】：全川土地、大棚、鱼塘流转信息，现已在微信小程序【芋灵辉农业信息】全部免费开放查询{ylh_tag}；您手里若有闲置地块/大棚要转或有求租需求，也可在小程序内免费发布挂牌！\n"
            f"👉 顺便问下：老铁目前主要看哪个区域的多少亩地？打算做什么品种？我帮您在内部未公开台账里优先留意匹配！"
        )

    elif account_key in ["douyin_2", "wechat_2"] or any(k in combined for k in ["算盘", "算账", "成本", "大棚造价", "适种", "收益", "盈亏", "资金", "降租", "900", "800", "付租", "轻资产"]):
        lead_keyword = "【算账】"
        lead_magnet_title = "《地块产业适种模型与大棚基建测算Excel》"
        part1_fact = f"拿到一块地，先把账算清。{intro}，{money_facts}。租金之外，基建、水电和保本产量都要提前测算。" if intro and money_facts else "拿到一块地，先把账算清：租金之外，基建、水电和保本产量都要提前测算。"
        part2_interact = "各位种植同行，你们目前大棚一平米搭建成本控制在多少？一般几年能收回基建成本？评论区切磋一下投资算盘！"
        part3_magnet = f"视频同款《地块产业适种推荐模型与全周期经营测算Excel表》可在评论区留言{lead_keyword}领取；有场地流转或找地需求也可在【芋灵辉农业信息】登记。"
        private_message_lead = (
            f"老铁好！看到你在产业规划与算账视频下的留言。已为您备好《地块适种模型与全周期经营测算Excel表》！\n"
            f"📌 【免费查地/算账工具】：各地块实时租金、测亩仪器与供需台账，现已在微信小程序【芋灵辉农业信息】全部免费开放查询{ylh_tag}，也支持您0元免费发布转地或求租信息！\n"
            f"👉 老铁目前计划投资多少亩规模？主要考虑大棚果蔬还是粮油种养？需要的话我帮您把关一下基建与水肥定额预算！"
        )

    elif account_key in ["douyin_3", "wechat_3"] or any(k in combined for k in ["合同", "条款", "免租期", "交地", "抢农时", "看护棚", "非农化", "非粮化", "大棚报备", "耕地保护", "违规建筑", "红线"]):
        lead_keyword = "【合同】"
        lead_magnet_title = "《坚守耕地红线自查表与流转合同避坑条款》"
        limit_note = f"{intro}的用途限制：{facts['restriction']}。" if intro and facts.get("restriction") else ""
        part1_fact = f"合规是底线。{limit_note}流转农村土地要核对权属和用途管制，生产看护房按规定办理设施农用地备案；交地现状、交接时间和付款节点都要写进合同。"
        part2_interact = "同行老铁们，你们当地查非粮化和看护棚严格吗？签流转合同时村集体有没有做统筹确权衔接？评论区聊聊你们关注的法务焦点！"
        part3_magnet = f"我们整理了《坚守耕地红线自查表与流转合同避坑条款指南》，可在评论区留言{lead_keyword}调阅；查地块或登记流转信息可到【芋灵辉农业信息】。"
        private_message_lead = (
            f"老铁好！看到你在政策与合同避坑视频下的留言。为您送上《坚守耕地红线自查清单与土地流转合同排雷范本》！\n"
            f"📌 【免费合同模板与地块查询】：标准流转合同模板、农业政策解读及全川合规地块台账，现已在微信小程序【芋灵辉农业信息】全部免费开放！您也可以在里面免费发布场地或找地需求。\n"
            f"👉 老铁近期是在准备签哪里的流转合同，还是正在找合规地块？有拿不准的条款随时发我帮您把关！"
        )

    # --- 场景 D: 通用三农干货排雷与资源匹配 ---
    else:
        lead_keyword = "【自检】"
        lead_magnet_title = "《三农规模种植接手土地10项必查清单》"
        part1_fact = f"接手流转土地别只看表面。{intro}，档案写明：{site_facts}。接地前请核验权属、排灌走向和交接工期。" if intro and site_facts else "接手流转土地别只看表面，接地前要核验权属、排灌走向和交接工期。"
        part2_interact = "同行老铁们，你们接手土地最看重哪一项？是免租期长短、排灌便利还是租金付款方式？欢迎在评论区说说你的看法。"
        part3_magnet = f"我们梳理了《农村规模流转土地10项必查清单》，可在评论区留言{lead_keyword}获取；有闲置农地大棚或求租需求可在【芋灵辉农业信息】登记。"
        private_message_lead = (
            f"老铁好！感谢在视频下留言。送您一份《农村规模流转土地10项必查自检清单》！\n"
            f"📌 【免费查地/发地】：四川及周边真实土地、大棚、鱼塘流转信息已在微信小程序【芋灵辉农业信息】全部免费开放查询与免费发布挂牌{ylh_tag}！\n"
            f"👉 老铁目前是在找哪个区域的多少亩地？我帮您在内部台账里优先筛选匹配！"
        )

    # 控制在平台能稳定提交的长度内，超长时先去掉互动问句（2026-11-05 视频号 329 字提交失败，约 250 字成功）
    first_comment = (
        f"🌾【实盘干货】：{part1_fact}\n\n"
        f"👉【同行探讨】：{part2_interact}\n\n"
        f"📌【资料索取】：{part3_magnet}"
    )
    if len(first_comment) > 250:
        first_comment = f"🌾{part1_fact}\n\n📌{part3_magnet}"
    if len(first_comment) > 250:
        first_comment = f"🌾{part1_fact}\n\n📌评论区留言{lead_keyword}获取资料。"
    if len(first_comment) > 250:
        first_comment = first_comment[:250]

    # 提取针对该视频问答的匹配触发词
    trigger_words = [
        lead_keyword.replace("【", "").replace("】", ""),
        "实勘", "算账", "合同", "档案", "测算", "模型", "红线",
        "资料", "自检", "清单", "多少钱", "租金", "在哪", "位置", "电话", "微信", "联系",
        "合规", "报备", "免租期", "水电路", "动力电", "黑沙土", "大棚"
    ]
    if facts["area"]:
        trigger_words.append(facts["area"])
    if facts["location"]:
        trigger_words.append(facts["location"])

    return {
        "first_comment": first_comment,
        "lead_keyword": lead_keyword,
        "lead_magnet_title": lead_magnet_title,
        "private_message_lead": private_message_lead,
        "facts": facts,
        "trigger_words": list(dict.fromkeys(trigger_words)),
        "summary": f"{part1_fact[:60]}...",
    }


# =====================================================================
# 3. 双向核验算法 (Two-Way Entity Matcher)
# =====================================================================

def verify_remote_video_receipt(
    local_title: str,
    remote_title: str,
    local_desc: str = "",
    remote_desc: str = ""
) -> tuple[bool, float, str]:
    """
    双向强匹配核验：
    - 比对线上实际抓取/打开的视频标题与本地记录标题。
    - 结合数字实体（如25亩、900元、两个条款）与核心农情词进行交叉检验。
    - 返回 (is_match, score, reason)
    """
    norm_local = _normalize_text(local_title)
    norm_remote = _normalize_text(remote_title)

    if not norm_local or not norm_remote:
        return False, 0.0, "本地标题或远程标题为空"

    # 1. 包含匹配（最常见：抖音视频页面 document.title 通常为 "视频标题 - 抖音" 或类似）
    if norm_local in norm_remote or norm_remote in norm_local:
        return True, 1.0, "标题字符串双向完全包含"

    # 2. 核心农情实体提取核验
    def get_entities(text):
        ents = set()
        for num_m in re.findall(r"\d+亩|\d+元|\d+天|\d+个|\d+项", text):
            ents.add(num_m)
        for loc in ["青白江", "城厢", "成都", "崇州", "金堂"]:
            if loc in text:
                ents.add(loc)
            for kw in ["看护棚", "非农化", "免租期", "交地", "合同", "黑沙土", "良田", "资金", "降租", "排灌", "水电路", "急采", "验货"]:
                if kw in text:
                    ents.add(kw)
        return ents

    local_ents = get_entities(f"{local_title} {local_desc}")
    remote_ents = get_entities(f"{remote_title} {remote_desc}")

    # 3. 字符级重叠率（Jaccard / Overlap）
    chars_local = set(norm_local)
    chars_remote = set(norm_remote)
    intersection = chars_local & chars_remote
    union = chars_local | chars_remote
    char_jaccard = len(intersection) / max(len(union), 1)

    # 如果有实体匹配
    ent_overlap = local_ents & remote_ents
    if local_ents and ent_overlap:
        ent_score = len(ent_overlap) / len(local_ents)
    else:
        ent_score = 0.0

    final_score = (char_jaccard * 0.5) + (ent_score * 0.5)

    if ent_overlap and (char_jaccard >= 0.45 or final_score >= 0.55):
        return True, round(final_score, 3), f"实体强匹配命中: {list(ent_overlap)} (综合分 {final_score:.2f})"

    if char_jaccard >= 0.70:
        return True, round(char_jaccard, 3), f"文本重合度高达 {char_jaccard:.2f}"

    return False, round(final_score, 3), f"匹配度不足: 字符重叠={char_jaccard:.2f}, 实体匹配={list(ent_overlap)}"


# =====================================================================
# 4. 确权知识库沉淀与持久化 (Certified Knowledge Base)
# =====================================================================

def load_certified_knowledge_base() -> dict:
    """读取已确权的视频动态知识库"""
    if CERTIFIED_KB_FILE.exists():
        try:
            with open(CERTIFIED_KB_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"读取确权知识库失败: {e}")
    return {"videos": {}, "updated_at": _now_str()}


def save_certified_knowledge(
    video_id: str,
    platform: str,
    task_id: str,
    title: str,
    ylh_id: str,
    comment_data: dict,
    publish_url: str = "",
    account_id: str = "",
    account_name: str = ""
) -> bool:
    """
    当视频首评验证置顶通过后，正式登记入确权知识库。
    同时同步写入主存储和 douyin-social-bot 脚本目录，确保回复机器人能秒级命中。
    """
    if not video_id:
        return False

    kb = load_certified_knowledge_base()
    video_record = {
        "video_id": str(video_id),
        "platform": platform,
        "task_id": task_id,
        "title": title,
        "ylh_id": ylh_id or "",
        "publish_url": publish_url,
        "account_id": str(account_id or ""),
        "account_name": str(account_name or ""),
        "lead_keyword": comment_data.get("lead_keyword", ""),
        "lead_magnet_title": comment_data.get("lead_magnet_title", ""),
        "first_comment": comment_data.get("first_comment", ""),
        "private_message_lead": comment_data.get("private_message_lead", ""),
        "facts": comment_data.get("facts", {}),
        "trigger_words": comment_data.get("trigger_words", []),
        "status": comment_data.get("status", "verified_and_pinned"),
        "certified_at": _now_str(),
    }

    kb["videos"][str(video_id)] = video_record
    # 建立以平台+标题、纯标题和 YLH 编号为键的辅助索引（防止抖音/视频号同名视频互相覆盖）
    if "index_by_title" not in kb:
        kb["index_by_title"] = {}
    if "index_by_platform_title" not in kb:
        kb["index_by_platform_title"] = {}
    norm_t = _normalize_text(title)
    plat_key = str(platform or "douyin").strip().lower()
    if "wechat" in plat_key:
        plat_key = "wechat"
    elif "douyin" in plat_key:
        plat_key = "douyin"
    if norm_t:
        kb["index_by_title"][norm_t] = str(video_id)
        kb["index_by_platform_title"][f"{plat_key}:{norm_t}"] = str(video_id)

    kb["updated_at"] = _now_str()

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    try:
        with open(CERTIFIED_KB_FILE, "w", encoding="utf-8") as f:
            json.dump(kb, f, ensure_ascii=False, indent=2)
        # 同步拷贝到 bot 目录备用
        BOT_KB_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(BOT_KB_FILE, "w", encoding="utf-8") as f:
            json.dump(kb, f, ensure_ascii=False, indent=2)
        logger.info(f"✅ 视频知识已成功确权入库: [{platform}] VID={video_id} 标题=《{title}》 YLH={ylh_id}")
        return True
    except Exception as e:
        logger.error(f"写入确权知识库失败: {e}")
        return False


def get_certified_video_knowledge(video_link_or_id_or_title: str, platform: str = "") -> dict | None:
    """统一查询入口：按 video_id、publish_url、平台+标题检索已确权的视频专属知识"""
    key = str(video_link_or_id_or_title or "").strip()
    if not key:
        return None

    kb = load_certified_knowledge_base()
    videos = kb.get("videos", {})

    # 1. 直接按 video_id 查
    if key in videos:
        return videos[key]

    # 2. 从 URL 中提取 video_id 查
    for vid, rec in videos.items():
        if rec.get("publish_url") and (key in rec["publish_url"] or rec["publish_url"] in key):
            return rec
        if vid in key:
            return rec

    # 3. 按平台+标题索引及纯标题索引查
    norm_key = _normalize_text(key)
    plat_norm = str(platform or "").strip().lower()
    if "wechat" in plat_norm:
        plat_norm = "wechat"
    elif "douyin" in plat_norm:
        plat_norm = "douyin"
    index_by_plat_title = kb.get("index_by_platform_title", {})
    if plat_norm and f"{plat_norm}:{norm_key}" in index_by_plat_title:
        vid = index_by_plat_title[f"{plat_norm}:{norm_key}"]
        if vid in videos:
            return videos[vid]
    index_by_title = kb.get("index_by_title", {})
    if norm_key in index_by_title:
        vid = index_by_title[norm_key]
        if vid in videos:
            return videos[vid]

    # 4. 模糊重合比对
    for vid, rec in videos.items():
        t = rec.get("title", "")
        norm_t = _normalize_text(t)
        if norm_t and (norm_t in norm_key or norm_key in norm_t):
            return rec

    return None


# =====================================================================
# 5. 存量与增量发布任务首评自动化补全 (Task Backfiller)
# =====================================================================

def enrich_publish_task_first_comment(task: dict) -> dict:
    """为一条发布任务自动丰富强相关首评与专属线索钩子字段"""
    title = task.get("title") or ""
    cp = task.get("copywriting") or task.get("description") or ""
    topic = task.get("topic") or ""
    ylh_id = land_facts.resolve_ylh_id(task.get("ylh_id"), task.get("video_path"))
    if ylh_id:
        task["ylh_id"] = ylh_id
    kind = task.get("content_kind") or ""

    comment_res = generate_strong_correlation_comment(
        title=title,
        copywriting=cp,
        topic=topic,
        ylh_id=ylh_id,
        content_kind=kind,
        account_key=task.get("account_key") or "",
    )

    # 已有首评（含人工改过的）合格就保留；和档案冲突的换掉，旧文字和原因留在任务上
    existing = str(task.get("first_comment") or "").strip()
    violations = land_facts.check_text(existing, ylh_id, kind) if existing else []
    if existing and violations:
        task["first_comment_replaced"] = {"text": existing, "reasons": violations, "at": _now_str()}
        logger.warning(f"首评与档案冲突，已重新生成：{task.get('id')} {violations}")
    task["first_comment"] = comment_res["first_comment"] if (violations or not existing) else existing
    task["lead_keyword"] = comment_res["lead_keyword"]
    task["lead_magnet_title"] = comment_res["lead_magnet_title"]
    task["private_message_lead"] = comment_res["private_message_lead"]
    task["resource_meta"] = comment_res["facts"]
    task["trigger_words"] = comment_res["trigger_words"]

    if "first_comment_status" not in task:
        task["first_comment_status"] = "pending"

    return task


def backfill_all_tasks(save: bool = True) -> int:
    """批量为 publish_tasks.json 中的所有任务补全首评与线索元数据"""
    if not TASKS_FILE.exists():
        return 0

    with open(TASKS_FILE, "r", encoding="utf-8") as f:
        tasks = json.load(f)

    count = 0
    for t in tasks:
        # 如果尚未生成首评或首评为空
        if not t.get("first_comment"):
            enrich_publish_task_first_comment(t)
            count += 1

    if save and count > 0:
        with open(TASKS_FILE, "w", encoding="utf-8") as f:
            json.dump(tasks, f, ensure_ascii=False, indent=2)
        logger.info(f"✨ 已成功为 {count} 条发布任务补齐强相关首评与线索钩子数据")

    return count


if __name__ == "__main__":
    import sys
    print("=== 测试首评生成与实体提取 ===")
    test_title = "租耕地想搭看护棚？千万别踩非农化红线！"
    test_cp = "耕地保护红线碰不得。像青白江城厢镇这25亩农田，严禁建永久房；但依规向村社报备，能合规搭生产大棚与看护棚，具体以当地农业农村部门或合同原文为准。整块地平整连片，收割完打谷即交付，享翻耕免租期，水电路全通。地块支持对外出租，价格私信详谈。"
    res = generate_strong_correlation_comment(test_title, test_cp, ylh_id="YLHTD2026091501")
    print("\n【首评内容预览】:")
    print(res["first_comment"])
    print("\n【引流暗号】:", res["lead_keyword"])
    print("【专属资料包】:", res["lead_magnet_title"])
    print("【事实要素】:", res["facts"])
    print("【私信承接话术】:", res["private_message_lead"])

    print("\n=== 测试双向核验算法 ===")
    ok, score, reason = verify_remote_video_receipt(
        local_title=test_title,
        remote_title="租耕地想搭看护棚？千万别踩非农化红线！- 抖音",
        local_desc=test_cp,
        remote_desc="青白江25亩农田看护棚报备合规"
    )
    print(f"核验结果: ok={ok}, score={score}, reason={reason}")

    print("\n=== 执行现有发布任务批量回填补齐 ===")
    updated = backfill_all_tasks(save=True)
    print(f"回填完成，共处理 {updated} 条任务")
