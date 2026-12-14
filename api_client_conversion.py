import os
import json
import logging
import secrets
import datetime
import time
import re
from pathlib import Path
from typing import Optional, Dict, Any, List, Tuple
import api_resource_management
import api_wechat
import api_agri

logger = logging.getLogger("ClientConversion")

# ------------------------------------------------------------------
# 本机内部调用凭证：8899 仅绑定 127.0.0.1，外部网络不可达；
# 同机自动化脚本（抖音/视频号回复 Bot）凭此令牌调用内部 action。
# ------------------------------------------------------------------
INTERNAL_TOKEN_FILE = Path.home() / ".openclaw" / "workspace" / "8899_internal_token"
EVENT_LOG_FILE = Path.home() / ".openclaw" / "workspace" / "client_conversion_events.jsonl"
LEADS_FILE = Path.home() / ".openclaw" / "workspace" / "client_conversion_leads.jsonl"


def get_internal_token():
    """读取（不存在则创建，0600）本机内部调用令牌。"""
    try:
        if INTERNAL_TOKEN_FILE.exists():
            token = INTERNAL_TOKEN_FILE.read_text(encoding="utf-8").strip()
            if token:
                return token
        INTERNAL_TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        token = secrets.token_urlsafe(32)
        INTERNAL_TOKEN_FILE.write_text(token, encoding="utf-8")
        INTERNAL_TOKEN_FILE.chmod(0o600)
        return token
    except Exception as e:
        logger.error(f"get_internal_token error: {e}")
        return ""


def _iter_profiles():
    try:
        return api_resource_management.list_profiles() or []
    except Exception:
        return []


def _profile_text_blob(prof):
    """资源档案全部可检索文本（标题/字段/链接）。"""
    parts = [str(prof.get("title") or ""), str(prof.get("id") or "")]
    fields = prof.get("resource_fields") or {}
    for v in fields.values():
        parts.append(str(v or ""))
    return "\n".join(parts)


def find_resource_by_video_link(video_link_or_id):
    """
    环节⑤：短视频平台内回复信息时根据链接和视频id找到对应的资源详细信息
    """
    query = str(video_link_or_id or "").strip()
    if not query:
        return None
    for prof in _iter_profiles():
        fields = prof.get("resource_fields", {})
        dy_links = str(fields.get("抖音发布账号/链接/播放", ""))
        wx_links = str(fields.get("视频号发布账号/链接/播放", ""))
        if query in dy_links or query in wx_links:
            return prof
    # 回退：全档案文本匹配（兼容链接以短链/aweme_id 形式散落的情况）
    for prof in _iter_profiles():
        if query in _profile_text_blob(prof):
            return prof
    return None


PUBLISH_TASKS_FILE = Path.home() / ".openclaw" / "skills" / "find-agri-info-workflow" / "data" / "matrix_publish" / "publish_tasks.json"


def _iter_publish_tasks():
    try:
        if PUBLISH_TASKS_FILE.exists():
            with open(PUBLISH_TASKS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return data
    except Exception as e:
        logger.error(f"_iter_publish_tasks error: {e}")
    return []


def find_publish_task(key):
    key = str(key or "").strip()
    if not key:
        return None
    tasks = _iter_publish_tasks()
    for t in reversed(tasks):
        tid = str(t.get("id") or "").strip()
        title = str(t.get("title") or "").strip()
        vid = str(t.get("video_id") or "").strip()
        url = str(t.get("publish_url") or "").strip()
        vname = str(t.get("video_name") or "").strip()
        media_id = str(t.get("media_id") or "").strip()
        if (tid and key == tid) or \
           (title and (key in title or title in key)) or \
           (vid and key == vid) or \
           (url and key in url) or \
           (vname and key in vname) or \
           (media_id and key == media_id):
            return t
    return None


def find_resource_by_title(title):
    """按视频/资源标题模糊反查档案（Bot 通知里通常只有标题）。"""
    t = str(title or "").strip()
    if not t:
        return None
    # 第一轮：标题完全包含
    for prof in _iter_profiles():
        fields = prof.get("resource_fields") or {}
        candidates = [
            str(fields.get("资源标题", "")),
            str(prof.get("title", "")),
            str(fields.get("视频标题", "")),
        ]
        for c in candidates:
            if c and (t in c or c in t):
                return prof
    # 第二轮：去空白后包含
    t_compact = "".join(t.split())
    for prof in _iter_profiles():
        blob_compact = "".join(_profile_text_blob(prof).split())
        if t_compact and (t_compact in blob_compact or blob_compact in t_compact):
            return prof
    return None


def resolve_resource_for_video(video_link_or_id_or_title):
    """统一入口：链接/ID/标题/发布台账/YLH编号 任一命中即返回资源档案。"""
    key = str(video_link_or_id_or_title or "").strip()
    if not key:
        return None
    import api_resource_management

    # 0. 优先检索短视频矩阵【确权知识库】（经首评置顶双向核验证实的高保真资源档案）
    try:
        import api_first_comment
        cert_rec = api_first_comment.get_certified_video_knowledge(key)
        if cert_rec:
            cert_ylh = cert_rec.get("ylh_id")
            if cert_ylh:
                prof = api_resource_management.find_profile_by_ylh_id(cert_ylh)
                if prof:
                    p_copy = dict(prof)
                    rf = dict(p_copy.get("resource_fields") or {})
                    rf["发布视频标题"] = cert_rec.get("title", "")
                    rf["引流暗号代码"] = cert_rec.get("lead_keyword", "")
                    rf["专属资料包"] = cert_rec.get("lead_magnet_title", "")
                    rf["私信承接话术"] = cert_rec.get("private_message_lead", "")
                    p_copy["resource_fields"] = rf
                    p_copy["lead_keyword"] = cert_rec.get("lead_keyword", "")
                    p_copy["lead_magnet_title"] = cert_rec.get("lead_magnet_title", "")
                    p_copy["private_message_lead"] = cert_rec.get("private_message_lead", "")
                    return p_copy
            # 若未挂接底层YLH实体，直接依据确权知识卡构建高保真实盘档案
            facts = cert_rec.get("facts") or {}
            rf = {
                "资源标题": cert_rec.get("title", ""),
                "地块详细地址": facts.get("location", ""),
                "资源规模（如亩数）": facts.get("area", ""),
                "土地租金": facts.get("rent_price", ""),
                "付款方式": facts.get("payment_term", ""),
                "免租期": facts.get("rent_free", ""),
                "交付条件": facts.get("delivery_standard", ""),
                "详细描述": cert_rec.get("first_comment", ""),
                "引流暗号代码": cert_rec.get("lead_keyword", ""),
                "专属资料包": cert_rec.get("lead_magnet_title", ""),
                "私信承接话术": cert_rec.get("private_message_lead", ""),
                "发布平台": cert_rec.get("platform", ""),
                "视频ID": cert_rec.get("video_id", ""),
            }
            if facts.get("infrastructure"):
                rf["配套设施"] = "、".join(facts["infrastructure"])
            return {
                "id": f"cert_{cert_rec.get('video_id')}",
                "title": cert_rec.get("title", ""),
                "address": facts.get("location", ""),
                "area": facts.get("area", ""),
                "price": facts.get("rent_price", ""),
                "resource_fields": rf,
                "ylh_id": cert_ylh or "",
                "lead_keyword": cert_rec.get("lead_keyword", ""),
                "lead_magnet_title": cert_rec.get("lead_magnet_title", ""),
                "private_message_lead": cert_rec.get("private_message_lead", ""),
            }
    except Exception as _ce:
        logger.debug(f"确权知识库检索异常: {_ce}")

    # 1. 优先直接按 YLH 统一资产编号反查（闭环穿透核心）
    if "YLH" in key or key.startswith("YLH"):
        try:
            prof = api_resource_management.find_profile_by_ylh_id(key)
            if prof:
                return prof
        except Exception:
            pass

    # 1. 尝试直接按链接/ID 匹配
    prof = find_resource_by_video_link(key)
    if prof:
        return prof

    # 2. 尝试直接按标题匹配
    prof = find_resource_by_title(key)
    if prof:
        return prof

    # 3. 尝试从矩阵发布台账 (publish_tasks.json) 反查
    task = find_publish_task(key)
    if task:
        target_ylh = str(task.get("ylh_id") or "").strip()
        if target_ylh:
            prof = api_resource_management.find_profile_by_ylh_id(target_ylh)
            if prof:
                return prof
        task_title = str(task.get("title") or "")
        task_desc = str(task.get("description") or task.get("copywriting") or "")
        # 用发布任务的标题和内容再次尝试匹配 customer_profiles
        for p in _iter_profiles():
            addr = str(p.get("address") or "")
            area = str(p.get("area") or "")
            ylh_id = str(p.get("ylh_id") or "")
            if (ylh_id and ylh_id in task_desc) or \
               ("青白江" in (task_title + task_desc) and "25" in (task_title + task_desc) and "青白江" in addr and "25" in area):
                # 命中底层实体档案，合并发布时的最新文案与价格更新
                p_copy = dict(p)
                rf = dict(p_copy.get("resource_fields") or {})
                rf["发布视频标题"] = task_title
                rf["最新视频脚本文案"] = task_desc
                if "900" in (task_title + task_desc):
                    rf["土地租金"] = "900元/亩/年 (支持半年付)"
                p_copy["resource_fields"] = rf
                return p_copy

        # 若未命中实体档案，直接根据发布台账构建资源虚拟档案
        return {
            "id": task.get("id", "task_virtual"),
            "title": task_title or "已发布短视频资源",
            "area": "25亩" if "25亩" in (task_title + task_desc) else "",
            "price": "900元/亩/年" if "900" in (task_title + task_desc) else "",
            "address": "四川省成都市青白江区城厢镇" if "青白江" in (task_title + task_desc) else "四川成都周边",
            "intent": task_desc,
            "resource_fields": {
                "资源标题": task_title,
                "详细描述": task_desc,
                "发布平台": task.get("platform", ""),
                "视频发布时间": task.get("created_at", ""),
                "视频ID": task.get("video_id", ""),
            }
        }

    return None


def format_resource_details(prof):
    """把资源档案格式化为回复 Bot 可直接使用的详情文本。"""
    fields = prof.get("resource_fields") or {}
    lines = []
    
    title = fields.get("资源标题") or fields.get("发布视频标题") or prof.get("title")
    if title:
        lines.append(f"资源标题：{title}")
    
    loc = fields.get("地块详细地址") or prof.get("address") or fields.get("所在地区")
    if loc:
        lines.append(f"资源位置：{loc}")
    
    area = prof.get("area") or fields.get("资源规模（如亩数）")
    if area:
        lines.append(f"流转面积：{area}")
    
    price = fields.get("土地租金") or prof.get("price") or fields.get("流转价格/租金")
    if price:
        lines.append(f"租金费用：{price}")
    
    pay = fields.get("付款方式")
    if pay:
        lines.append(f"付款方式：{pay}")
    
    water = fields.get("水源保障") or fields.get("排灌情况")
    if water:
        lines.append(f"水源排灌：{water}")
    
    elec = fields.get("电力保障")
    if elec:
        lines.append(f"电力情况：{elec}")
    
    road = fields.get("通行条件") or fields.get("道路情况")
    if road:
        lines.append(f"道路交通：{road}")
    
    handover = fields.get("交付条件") or fields.get("交地时间")
    if handover:
        lines.append(f"交地时间：{handover}")
    
    free_rent = fields.get("免租期")
    if free_rent:
        lines.append(f"免租期：{free_rent}")
    
    crops = fields.get("种植适种验证") or fields.get("产业用途")
    if crops:
        lines.append(f"适种产业：{crops}")
    
    desc = fields.get("最新视频脚本文案") or prof.get("intent") or fields.get("详细描述")
    if desc:
        lines.append(f"详细描述与视频文案：{desc}")

    keyword = fields.get("引流暗号代码")
    if keyword:
        lines.append(f"视频引流暗号：{keyword}")
    magnet = fields.get("专属资料包")
    if magnet:
        lines.append(f"承诺赠送资料包：{magnet}")
    lead_pm = fields.get("私信承接话术")
    if lead_pm:
        lines.append(f"首评私信承接范本文案：{lead_pm}")

    gaps = fields.get("待采集信息缺口")
    if gaps:
        lines.append(f"待业主核实信息：{gaps}")

    return "\n".join(lines)


def _parse_llm_json(response):
    clean = (response or "").strip()
    if clean.startswith("```json"):
        clean = clean[7:]
    if clean.startswith("```"):
        clean = clean[3:]
    if clean.endswith("```"):
        clean = clean[:-3]
    return json.loads(clean.strip())


def analyze_resource_info_gap(resource_id, customer_query):
    """
    环节⑥：对于资源信息内没有的客户关心的信息进行采集
    """
    prof = next((p for p in _iter_profiles() if p.get("id") == resource_id), None)
    if not prof:
        return {"success": False, "error": "资源不存在"}

    fields = prof.get("resource_fields", {})
    resource_context = json.dumps(fields, ensure_ascii=False)

    prompt = f"""你是一个专业的农业产业资源分析师。
客户对一个农业资源提出了问题（需求）：{customer_query}

现有资源的详细信息如下：
{resource_context}

请分析：
1. 现有资源信息是否能完全解答客户的问题？
2. 如果不能，具体缺少哪些关键信息（如面积、年限、水电路情况、土壤类型等）？

请直接输出一个JSON，格式如下：
{{
    "can_answer": bool,
    "missing_info": ["缺漏信息1", "缺漏信息2"],
    "suggested_reply": "如果能回答，提供回复话术建议；如果不能，提供向资源业主询问的话术建议"
}}
"""
    try:
        response = api_agri.call_llm(f"你是一个农业分析助手，仅输出标准JSON。\n\n{prompt}")
        data = _parse_llm_json(response)

        # 记录待采集缺口到资源档案（去重）
        if data.get("missing_info"):
            current_gaps = str(fields.get("待采集信息缺口", ""))
            gap_list = [g.strip() for g in current_gaps.splitlines() if g.strip()]
            for g in data["missing_info"]:
                g = str(g).strip()
                if g and g not in gap_list:
                    gap_list.append(g)
            fields["待采集信息缺口"] = "\n".join(gap_list)
            api_resource_management.update_profile(resource_id, {"resource_fields": fields})

        data["success"] = True
        return data
    except Exception as e:
        logger.error(f"analyze_resource_info_gap error: {e}")
        return {"success": False, "error": str(e)}


def writeback_owner_confirmation(resource_id, owner_reply):
    """
    环节⑦：资源业主确认并补充信息回写完善资源信息
    """
    prof = next((p for p in _iter_profiles() if p.get("id") == resource_id), None)
    if not prof:
        return {"success": False, "error": "资源不存在"}

    fields = prof.get("resource_fields", {})

    prompt = f"""资源业主回复了之前缺失的信息：{owner_reply}
当前的资源字段：{json.dumps(fields, ensure_ascii=False)}

请根据业主的回复，更新或补充资源字段内容，并消除对应的“待采集信息缺口”（已确认的信息从缺口中移除）。
输出完整更新后的JSON对象（仅字段的key-value），不要输出其他内容。
"""
    try:
        response = api_agri.call_llm(f"你是一个农业档案管理员，仅输出标准JSON。\n\n{prompt}")
        updated_fields = _parse_llm_json(response)

        api_resource_management.update_profile(resource_id, {"resource_fields": updated_fields})
        return {"success": True, "updated_fields": updated_fields}
    except Exception as e:
        return {"success": False, "error": str(e)}


def _demand_exists(customers, demand):
    d = "".join(str(demand).split())
    for c in customers:
        raw = c.get("raw") or {}
        texts = [
            str(c.get("description", "")),
            str(raw.get("demand_text", "")),
            str(raw.get("remark", "")),
            str(c.get("name", "")),
        ]
        for t in texts:
            if d and d in "".join(t.split()):
                return True
    return False


def match_customer_demand(customer_demand, save_ledger=True):
    """
    环节⑧：根据客户需求自动匹配台账库资源，并收集客户需求（去重入库）
    """
    profiles = _iter_profiles()
    resource_summaries = []
    for p in profiles:
        f = p.get("resource_fields", {})
        title = f.get("资源标题", p.get("title", ""))
        desc = f.get("核心卖点（一句话）", f.get("流转类型", ""))
        area = f.get("资源规模（如亩数）", "")
        loc = f.get("所在地区", "")
        resource_summaries.append({"id": p.get("id"), "title": title, "desc": desc, "area": area, "loc": loc})

    customers = []
    try:
        customers = api_wechat.list_customers().get("customers", []) or []
    except Exception:
        pass

    prompt = f"""你是一个农业资源匹配引擎。
最新收到的客户需求：{customer_demand}

当前可用资源库：
{json.dumps(resource_summaries, ensure_ascii=False)}

当前历史客户台账（可能有买家也有卖家，寻找潜在匹配对象）：
{json.dumps([{"id": c.get("id"), "name": c.get("name"), "type": c.get("type")} for c in customers], ensure_ascii=False)}

请分析需求，并推荐：
1. 最匹配的可用资源 (列出ID和理由)
2. 历史客户台账中是否有类似需求或互补对象

输出JSON：
{{
    "matched_resources": [{{"id": "资源ID", "reason": "匹配理由"}}],
    "matched_customers": [{{"id": "客户ID", "reason": "匹配理由"}}],
    "action_plan": "给业务员的跟进建议"
}}
"""
    try:
        response = api_agri.call_llm(f"你是一个资源匹配AI，仅输出标准JSON。\n\n{prompt}")
        data = _parse_llm_json(response)

        # 遵循业务铁律：公域线索留在本地商机库（append_lead），严防污染小程序 CloudBase 真实表单数据库
        ledger_saved = False
        ledger_id = ""
        if save_ledger and customer_demand:
            lead_entry = append_lead({
                "message": str(customer_demand)[:200],
                "stage": "demand_matched",
                "matched": bool(data.get("matched_resources")),
                "matched_resources": data.get("matched_resources", []),
                "action_plan": data.get("action_plan", ""),
                "status": "已登记本地商机台账",
            })
            ledger_saved = True
            ledger_id = (lead_entry or {}).get("id") or f"lead_{int(time.time()*1000)}"

        data["success"] = True
        data["ledger_saved"] = ledger_saved
        data["ledger_id"] = ledger_id
        return data
    except Exception as e:
        return {"success": False, "error": str(e)}


# ------------------------------------------------------------------
# 自动流水：Bot 无需人工填表，评论/私信进来自动跑完 ⑤⑥(⑦待业主)⑧
# ------------------------------------------------------------------
def append_event(stage, payload):
    """追加一条闭环事件（控制台自动流水展示用）。"""
    try:
        p = Path(EVENT_LOG_FILE)
        p.parent.mkdir(parents=True, exist_ok=True)
        row = {"ts": datetime.datetime.now().isoformat(timespec="seconds"), "stage": stage, **payload}
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return True
    except Exception as e:
        logger.error(f"append_event error: {e}")
        return False


def list_events(limit=50):
    """读取最近闭环事件（新→旧）。"""
    try:
        p = Path(EVENT_LOG_FILE)
        if not p.exists():
            return []
        rows = []
        with open(p, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
        return rows[-limit:][::-1]
    except Exception as e:
        logger.error(f"list_events error: {e}")
        return []


_LEAD_SPAM_AND_NOTICE_PATTERNS = (
    "对方回复或关注你之前",
    "只能发送一条文字消息",
    "对方开启了",
    "有些人，遇上已是上上签",
    "自觉遵守",
    "你收到一条新类型消息",
    "请打开抖音",
    "商务茅台",
    "顶级复刻",
    "过nfc",
    "调酒师",
    "高仿",
    "测试审计",
    "[测试审计]",
    "mock_test",
)


def sanitize_lead_message(raw_msg: str) -> Tuple[str, bool]:
    """清洗 DOM 抓回的评论/私信原文，剥离 '+1 评论管理'、日期前缀、'来源：'尾巴及平台系统提示/灰产广告。"""
    text = str(raw_msg or "").strip()
    if not text:
        return "", False
    # 剥离表情与富媒体占位标签
    text = re.sub(r"\[(?:图片|表情|呲牙|赞|玫瑰|握手|合十|强|抱拳|微笑|捂脸)\]", " ", text)
    # 剥离首部 '+1'、'评论管理'、'私信管理'、日期时间戳
    text = re.sub(r"^(?:\+\d+\s*)?(?:评论管理|私信管理|互动消息|作品评论)?\s*", "", text)
    text = re.sub(r"^(?:\d{2}[-/]\d{2}(?:\s+\d{2}:\d{2})?|\d{1,2}:\d{2})\s*", "", text)
    # 剥离尾部 '来源：...' 或日期残留
    text = re.sub(r"\s*来源[：:].*$", "", text)
    text = re.sub(r"\s+\d{2}-\d{2}$", "", text)
    text = re.sub(r"\s+", " ", text).strip(" 　\t\r\n,，/")
    if not text or len(text) < 4:
        return "", False
    low = text.lower()
    for pat in _LEAD_SPAM_AND_NOTICE_PATTERNS:
        if pat.lower() in low:
            return "", False
    return text, True


def infer_best_profile_for_inquiry(message: str, video_title: str = "") -> Optional[Dict[str, Any]]:
    """当线索未直接携带 ylh_id 时，根据地域、品类词（大棚/鱼塘/水产/苗圃/雅安/新津/双流/青白江）自动匹配最契合的 AR 在售档案。"""
    blob = f"{video_title} {message}".strip()
    if not blob:
        return None
    profiles = _iter_profiles()
    if not profiles:
        return None
    best_prof = None
    best_score = 0
    for p in profiles:
        if not isinstance(p, dict):
            continue
        ylh = str(p.get("ylh_id") or "").strip()
        if not ylh or "TEST" in ylh:
            continue
        score = 0
        p_title = str(p.get("title") or "")
        p_addr = str(p.get("address") or "")
        p_cat = str(p.get("category") or "")
        p_desc = str(p.get("description") or "")
        p_blob = f"{p_title} {p_addr} {p_desc}"
        if ylh in blob:
            return p
        # 地域词强匹配
        for loc in ("青白江", "城厢", "新津", "雅安", "双流", "彭州", "崇州", "温江", "郫都", "金堂", "蒲江", "大邑", "簡阳", "简阳"):
            if loc in blob and loc in p_blob:
                score += 6
        # 品类词匹配
        if any(w in blob for w in ("鱼塘", "水产", "钓鱼", "垂钓", "水面", "养鱼", "虾")) and (p_cat == "water" or "水" in p_title or "塘" in p_blob):
            score += 5
        if any(w in blob for w in ("大棚", "温室", "设施", "草莓", "蔬菜棚", "暖棚")) and (p_cat == "facility" or "大棚" in p_blob):
            score += 5
        if any(w in blob for w in ("苗圃", "绿化", "果园", "林地")) and ("苗圃" in p_blob or "果" in p_blob):
            score += 5
        if any(w in blob for w in ("农场", "庄园", "农庄", "谷", "民宿", "休闲")) and (p_cat in ("farm", "farmhouse") or "谷" in p_blob):
            score += 5
        if any(w in blob for w in ("百亩", "100亩", "几百亩", "成片")) and ("100" in p_blob or "150" in p_blob):
            score += 4
        if any(w in blob for w in ("20亩", "25亩", "30亩", "几十亩", "小面积")) and ("25亩" in p_blob or "30亩" in p_blob):
            score += 4
        if any(w in blob for w in ("找地", "租地", "土地", "承包", "流转", "耕地", "农田")) and p_cat == "land":
            score += 3
        if score > best_score:
            best_score = score
            best_prof = p
    return best_prof if best_score >= 3 else None


def _lead_key(row):
    raw_msg = str((row or {}).get("message") or "")
    clean_msg, _ = sanitize_lead_message(raw_msg)
    norm_msg = re.sub(r"[\s,，。？?！!：:；;]+", "", (clean_msg or raw_msg).lower())
    return norm_msg[:80]


def _read_leads():
    rows = []
    try:
        p = Path(LEADS_FILE)
        if not p.exists():
            return rows
        with open(p, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except Exception:
                    continue
    except Exception as e:
        logger.error(f"_read_leads error: {e}")
    return rows


def _write_leads(rows):
    p = Path(LEADS_FILE)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp_p = p.with_suffix(f".tmp_{int(time.time() * 1000)}")
    try:
        with open(tmp_p, "w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        os.replace(tmp_p, p)
    except Exception as e:
        logger.error(f"_write_leads atomic replace failed, falling back to direct write: {e}")
        try:
            with open(p, "w", encoding="utf-8") as f:
                for row in rows:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
        except Exception as _fe:
            logger.error(f"_write_leads fallback failed: {_fe}")


def extract_lead_contact_info(text: str) -> dict:
    """提取手机号与微信号（含格式清洗与语义回填）"""
    res = {"phone": "", "wechat_id": ""}
    if not text:
        return res
    # 手机号匹配 (兼容 138-0000-0001, 138 0000 0001, 13800000001)
    m_phone = re.search(r"(?:^|[^\d])(1[3-9]\d{1}[-\s]?\d{4}[-\s]?\d{4})(?:[^\d]|$)", text)
    if m_phone:
        raw_num = re.sub(r"[-\s]", "", m_phone.group(1))
        # 拦截测试假号码（连号、递增顺序号、固定测试桩等）
        fake_patterns = [
            "18866668888", "13700001111", "13800000001", "13912345678", "13800000007",
            "13800000000", "13900000000", "13812345678"
        ]
        is_repetitive = bool(re.search(r"(\d)\1{5,}", raw_num))  # 连续6个以上相同数字
        is_sequential = raw_num[3:] in ("12345678", "87654321", "00000000", "11111111")
        if raw_num not in fake_patterns and not is_repetitive and not is_sequential:
            res["phone"] = raw_num

    # 微信号匹配
    m_wx = re.search(r"(?:微信|加v|v信|vx|wx)[号:：\s]*([a-zA-Z0-9_-]{5,20})", text, re.I)
    if m_wx:
        res["wechat_id"] = m_wx.group(1).strip()
    elif res["phone"] and any(k in text for k in ["微信同步", "微信同号", "同微信", "同号"]):
        res["wechat_id"] = res["phone"]

    return res


def extract_scale_and_location(text: str) -> dict:
    """提取地块规模与地域"""
    if not text:
        return {"scale": "", "location": ""}
    m_scale = re.search(r"(\d+(?:\s*[-~至到]\s*\d+)?(?:\.\d+)?\s*[余多]?\s*亩)", text)
    scale = m_scale.group(1).replace(" ", "") if m_scale else ""

    locations = ["新津", "崇州", "大邑", "邛单", "邛崃", "蒲江", "金堂", "青白江", "温江", "郫都", "新都", "双流", "彭州", "都江堰", "简阳", "成都"]
    matched_loc = ""
    for loc in locations:
        if loc in text:
            matched_loc = f"成都市{loc}" if not loc.startswith("成都") else loc
            break

    return {"scale": scale, "location": matched_loc}


def _flywheel_truth():
    """线索来源和测试判定的唯一入口。放函数里是为了 agri_studio 外的脚本也能直接导入本模块。"""
    import flywheel_truth
    return flywheel_truth


def _real_leads() -> List[Dict[str, Any]]:
    """统计口径的线索：剔除测试数据。列表页仍能看到测试行，只是不计数。"""
    truth = _flywheel_truth()
    return [r for r in _read_leads() if not truth.is_test_record(r)]


def classify_lead_intent(text: str, phone: str = "", wechat: str = "") -> dict:
    """
    智能意向分析引擎：
    - intent_type: supply_land / demand_land / policy_consult / tech_consult / general_inquiry
    - intent_level: P0 (核心急迫商机) / P1 (高意向商机) / P2 (常规意向)
    - is_high_intent: bool (P0/P1 为 True)
    - intent_keywords: list
    - scale: str
    - location: str
    """
    contacts = extract_lead_contact_info(text)
    sanitized_arg_phone = extract_lead_contact_info(str(phone or ""))["phone"] if phone else ""
    effective_phone = sanitized_arg_phone or contacts["phone"]
    effective_wechat = wechat or contacts["wechat_id"]
    scale_loc = extract_scale_and_location(text)

    keywords_found = []

    supply_keywords = ["转让", "流转出来", "有地", "想流转", "整体流转", "承包地出租", "包出去", "空闲地", "转租", "连片转让", "想整体流转", "出让", "地块出租", "自家地", "自留地"]
    demand_keywords = ["寻找", "寻", "找地", "求租", "想租", "想包", "承租", "多少钱一亩", "租金多少", "怎么租", "能不能种", "给免租期", "怎么付款", "还有没有", "来看", "承包", "连体大棚还有", "租金怎么算", "想包地", "有无地块"]
    policy_keywords = ["补贴", "二轮延包", "确权", "红线", "耕地保护", "合规", "政策", "80号文"]
    tech_keywords = ["种植要求", "种植有要求", "种草莓", "病虫害", "施肥", "大棚建设", "打药", "飞防", "种水稻"]

    intent_type = "general_inquiry"

    for kw in supply_keywords:
        if kw in text:
            keywords_found.append(kw)
    if keywords_found:
        intent_type = "supply_land"
    else:
        for kw in demand_keywords:
            if kw in text:
                keywords_found.append(kw)
        if keywords_found:
            intent_type = "demand_land"
        else:
            for kw in policy_keywords:
                if kw in text:
                    keywords_found.append(kw)
            if keywords_found:
                intent_type = "policy_consult"
            else:
                for kw in tech_keywords:
                    if kw in text:
                        keywords_found.append(kw)
                if keywords_found:
                    intent_type = "tech_consult"

    has_contact = bool(effective_phone or effective_wechat)
    has_scale = bool(scale_loc["scale"])

    # 评级逻辑：
    # P0: 核心急迫商机（有联系电话/微信 + 明确供需诉求或明确规模）
    # P1: 高意向商机（有明确出地/找地诉求或规模，但暂无联系方式；或仅留联系方式但未述明细节）
    # P2: 常规意向（政策技术咨询或常规互动）
    if has_contact and (intent_type in ("supply_land", "demand_land") or has_scale):
        intent_level = "P0"
        is_high_intent = True
    elif intent_type in ("supply_land", "demand_land") or has_scale:
        intent_level = "P1"
        is_high_intent = True
    elif has_contact:
        intent_level = "P1"
        is_high_intent = True
    elif intent_type in ("policy_consult", "tech_consult"):
        intent_level = "P2"
        is_high_intent = False
    else:
        intent_level = "P2"
        is_high_intent = False

    return {
        "intent_type": intent_type,
        "intent_level": intent_level,
        "is_high_intent": is_high_intent,
        "phone": effective_phone,
        "wechat_id": effective_wechat,
        "scale": scale_loc["scale"],
        "location": scale_loc["location"],
        "intent_keywords": keywords_found,
    }


def refresh_all_leads_intent() -> Dict[str, Any]:
    """批量回溯重新分析所有历史线索的意向与联系方式。"""
    rows = _read_leads()
    updated_count = 0
    p0_count = 0
    p1_count = 0
    p2_count = 0
    high_intent_count = 0
    for r in rows:
        msg = str(r.get("message") or "")
        cur_phone = str(r.get("phone") or "").strip()
        cur_wx = str(r.get("wechat_id") or "").strip()
        analysis = classify_lead_intent(msg, cur_phone, cur_wx)
        r["phone"] = analysis["phone"]
        r["wechat_id"] = analysis["wechat_id"]
        r["intent_type"] = analysis["intent_type"]
        r["intent_level"] = analysis["intent_level"]
        r["is_high_intent"] = analysis["is_high_intent"]
        r["scale"] = analysis["scale"]
        r["target_location"] = analysis["location"]
        r["intent_keywords"] = analysis["intent_keywords"]
        _flywheel_truth().apply_lead_gate(r)
        if r["intent_level"] == "P0":
            p0_count += 1
        elif r["intent_level"] == "P1":
            p1_count += 1
        else:
            p2_count += 1
        if analysis["is_high_intent"]:
            high_intent_count += 1
        updated_count += 1
    _write_leads(rows)
    return {
        "success": True,
        "total_leads": len(rows),
        "updated_count": updated_count,
        "p0_count": p0_count,
        "p1_count": p1_count,
        "p2_count": p2_count,
        "high_intent_count": high_intent_count,
    }


def append_lead(payload):
    """公域咨询只进本地线索表。没有联系方式的句子不进微信 CloudBase 客户库。"""
    payload = dict(payload or {})
    raw_message = str(payload.get("message") or "").strip()
    message, is_valid = sanitize_lead_message(raw_message)
    if not is_valid or not message:
        return {"success": False, "error": "无效咨询或系统噪声已过滤"}
    video_key = str(payload.get("video_key") or "").strip()
    video_title = str(payload.get("video_title") or "").strip()
    ylh_id = str(payload.get("ylh_id") or "").strip()
    resource_id = str(payload.get("resource_id") or "").strip()
    # 调用方已确认未匹配时不再按关键词猜资源，避免把线索挂错
    if not ylh_id and not payload.get("skip_resource_inference"):
        inferred = resolve_resource_for_video(video_key or video_title) or infer_best_profile_for_inquiry(message, video_title)
        if isinstance(inferred, dict):
            ylh_id = str(inferred.get("ylh_id") or "").strip()
            resource_id = resource_id or str(inferred.get("id") or "").strip()
    speaker = str(payload.get("speaker") or payload.get("customer_name") or "未知用户").strip()
    if speaker in ("作品评论", "互动消息", "评论管理", "私信消息"):
        speaker = "抖音咨询用户"
    source_tab = str(payload.get("source_tab") or "").strip().upper()
    if source_tab not in ("AM", "VO", "AR", "CC", "FT"):
        ch_lower = str(payload.get("channel") or "").lower()
        if "exposure" in ch_lower or "vo" in ch_lower:
            source_tab = "VO"
        elif "miniprogram" in ch_lower or "resource" in ch_lower or "ar" in ch_lower:
            source_tab = "AR"
        elif "wechat" in ch_lower or "cc" in ch_lower:
            source_tab = "CC"
        else:
            source_tab = "AM"
    ft_pattern = re.compile(r"(uqd|优冷|procooling|fob|cif|ddp|l/c|hs\s*code|customs|export|外贸|出口|询盘|moq)", re.I)
    owner = str(payload.get("owner") or "").strip()
    if not owner:
        owner = "jack" if (source_tab == "FT" or ft_pattern.search(message)) else "conversion-officer"

    # 执行智能意向分析打标引擎
    intent_analysis = classify_lead_intent(
        message,
        phone=str(payload.get("phone") or "").strip(),
        wechat=str(payload.get("wechat_id") or "").strip(),
    )
    phone = intent_analysis["phone"]
    wechat_id = intent_analysis["wechat_id"]
    intent_type = payload.get("intent_type") or intent_analysis["intent_type"]
    intent_level = payload.get("intent_level") or intent_analysis["intent_level"]
    is_high_intent = bool(payload.get("is_high_intent") if "is_high_intent" in payload else intent_analysis["is_high_intent"])
    scale = payload.get("scale") or intent_analysis["scale"]
    location = payload.get("location") or intent_analysis["location"]
    intent_keywords = list(payload.get("intent_keywords") or intent_analysis["intent_keywords"])

    row = {
        "id": payload.get("id") or f"lead_{datetime.datetime.now().strftime('%Y%m%d%H%M%S%f')}",
        "ts": payload.get("ts") or datetime.datetime.now().isoformat(timespec="seconds"),
        "source_tab": source_tab,
        "owner": owner,
        "video_key": video_key,
        "video_title": video_title,
        "ylh_id": ylh_id,
        "resource_id": resource_id,
        "speaker": speaker,
        "customer_name": str(payload.get("customer_name") or speaker).strip(),
        "message": message[:500],
        "stage": str(payload.get("stage") or ("comment_matched" if ylh_id else "demand_matched")),
        "channel": str(payload.get("channel") or "comment"),
        "matched": bool(payload.get("matched") or ylh_id),
        "topic_enqueued": bool(payload.get("topic_enqueued")),
        "status": str(payload.get("status") or ("已挂资源" if ylh_id else "open")),
        "platform": str(payload.get("platform") or "").strip(),
        "account_id": str(payload.get("account_id") or "").strip(),
        "phone": phone,
        "wechat_id": wechat_id,
        "is_high_intent": is_high_intent,
        "intent_level": intent_level,
        "intent_type": intent_type,
        "scale": scale,
        "target_location": location,
        "intent_keywords": intent_keywords,
    }
    if "customer_id" in payload:
        row["customer_id"] = str(payload.get("customer_id") or "").strip()
    if "is_test" in payload:
        row["is_test"] = bool(payload.get("is_test"))
    if payload.get("source_evidence"):
        row["source_evidence"] = payload.get("source_evidence")
    _flywheel_truth().apply_lead_gate(row)
    rows = _read_leads()
    key = _lead_key(row)
    for old in rows:
        if _lead_key(old) == key:
            # 若新记录补齐了 ylh_id/speaker/联系方式/意向，自动回填旧记录
            updated = False
            if ylh_id and not old.get("ylh_id"):
                old["ylh_id"] = ylh_id
                old["resource_id"] = resource_id or old.get("resource_id") or ""
                old["matched"] = True
                updated = True
            if speaker not in ("未知用户", "抖音咨询用户") and old.get("speaker") in ("未知用户", "作品评论", "抖音咨询用户"):
                old["speaker"] = speaker
                old["customer_name"] = speaker
                updated = True
            if phone and not old.get("phone"):
                old["phone"] = phone
                updated = True
            if wechat_id and not old.get("wechat_id"):
                old["wechat_id"] = wechat_id
                updated = True
            if is_high_intent and not old.get("is_high_intent"):
                old["is_high_intent"] = True
                old["intent_level"] = row["intent_level"]
                updated = True
            if scale and not old.get("scale"):
                old["scale"] = scale
                updated = True
            if row.get("source_evidence") and not old.get("source_evidence"):
                old["source_evidence"] = row["source_evidence"]
                updated = True
            if updated:
                _flywheel_truth().apply_lead_gate(old)
                _write_leads(rows)
            return {"success": True, "lead": old, "duplicate": True}
    rows.append(row)
    _write_leads(rows)
    return {"success": True, "lead": row, "duplicate": False}


def list_leads(limit=80):
    rows = _read_leads()
    limit = max(1, min(int(limit or 80), 500))
    return list(reversed(rows[-limit:]))


def update_lead_status(lead_id: str, status: str, note: str = "", deal_amount: float = 0.0) -> Dict[str, Any]:
    """
    【时空飞轮 Edge J 成交回写】更新线索状态并触发全闭环链路。
    当状态变更为「已成交」或「成交」时：
      1. 自动回写关联的产业资源主底账 (customer_profiles.jsonl) 标记成交与下架；
      2. 同步回写微信 CloudBase 客户/小程序货架，停止对外曝光展示；
      3. 写入 client_conversion_events.jsonl 沉淀成交转化里程碑；
      4. 为飞轮能量库注入高权重成交转化动能。
    """
    lead_id = str(lead_id or "").strip()
    status = str(status or "").strip()
    if not lead_id or not status:
        return {"success": False, "error": "缺少 lead_id 或目标状态"}
    rows = _read_leads()
    target = None
    for r in rows:
        if str(r.get("id") or "").strip() == lead_id:
            target = r
            break
    if not target:
        return {"success": False, "error": f"未找到线索: {lead_id}"}

    is_deal = status in ("已成交", "成交", "deal", "closed")
    if is_deal:
        truth = _flywheel_truth()
        if truth.is_test_record(target):
            return {"success": False, "error": "测试线索不能记成交"}
        if not truth.derive_source_evidence(target) and not str(note or "").strip():
            return {"success": False, "error": "这条线索没有来源证据，记成交要在备注写明成交凭证"}

    old_status = target.get("status", "")
    target["status"] = status
    target["updated_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    if note:
        target["deal_note"] = str(note)[:200]
    if deal_amount > 0:
        target["deal_amount"] = float(deal_amount)

    profile_synced = False
    wechat_synced = False

    if is_deal:
        target["stage"] = "deal_closed"
        ylh_id = str(target.get("ylh_id") or "").strip()
        resource_id = str(target.get("resource_id") or "").strip()
        if not ylh_id and (target.get("video_key") or target.get("video_title")):
            inferred = resolve_resource_for_video(target.get("video_key") or target.get("video_title")) or infer_best_profile_for_inquiry(target.get("message") or "", target.get("video_title") or "")
            if isinstance(inferred, dict):
                ylh_id = str(inferred.get("ylh_id") or "").strip()
                target["ylh_id"] = ylh_id
                target["resource_id"] = str(inferred.get("id") or target.get("resource_id") or "")

        # 1. 回写产业资源档案 (Edge J)
        if ylh_id or resource_id:
            try:
                import api_resource_management as _rm
                target_key = ylh_id or resource_id
                deal_note = note or f"线索 {lead_id} 转化成交 (客户: {target.get('speaker', '未知')})"
                rm_res = _rm.sync_profile_deal_status(target_key, "已成交", off_shelf=True, note=deal_note)
                profile_synced = bool(rm_res.get("success"))
            except Exception as _re:
                logger.error(f"[Edge J] 产业资源底账成交回写异常: {_re}")

        # 2. 回写微信小程序 CloudBase
        try:
            import api_wechat as _wx
            lookup_key = target.get("customer_id") or ylh_id or resource_id
            if lookup_key:
                wx_res = _wx.sync_deal_status(lookup_key, "已成交", off_shelf=True, note=note)
                wechat_synced = bool(wx_res.get("success"))
        except Exception as _we:
            logger.error(f"[Edge J] 微信成交状态回写异常: {_we}")

        # 3. 记录成交事件
        append_event("deal_closed", {
            "lead_id": lead_id,
            "ylh_id": ylh_id,
            "resource_id": resource_id,
            "speaker": target.get("speaker"),
            "old_status": old_status,
            "status": "已成交",
            "deal_amount": deal_amount,
            "note": note,
            "profile_synced": profile_synced,
            "wechat_synced": wechat_synced,
            "closed_at": datetime.datetime.now().isoformat(timespec="seconds"),
        })

        # 4. 同步商业引擎推进月入2万搞钱进度
        if deal_amount > 0:
            try:
                import api_commercial_engine as _ace
                st = _ace._read_state()
                existing_lead_ids = [d.get("lead_id") for d in (st.get("closed_deals") or [])]
                if lead_id not in existing_lead_ids:
                    _ace.record_deal_closed(
                        lead_id=lead_id,
                        customer_name=target.get("speaker") or "成交客户",
                        deal_type="农业客户居间",
                        deal_amount=deal_amount,
                        note=note or f"线索 {lead_id} 转化成交",
                    )
            except Exception as _ce:
                logger.error(f"[Edge J] 商业引擎搞钱进度回写异常: {_ce}")

    _write_leads(rows)
    return {
        "success": True,
        "lead": target,
        "is_deal": is_deal,
        "profile_synced": profile_synced,
        "wechat_synced": wechat_synced,
    }


def convert_lead_to_resource_profile(lead_id: str) -> Dict[str, Any]:
    """
    【闭环加固：反向寻源报地 -> AR 产业资源档案入库】
    将一条 CC 报地线索转为 AR 产业资源档案，生成 YLH 编号，并回写两端关联。
    """
    lead_id = str(lead_id or "").strip()
    rows = _read_leads()
    target = next((r for r in rows if str(r.get("id") or "") == lead_id), None)
    if not target:
        return {"success": False, "error": f"未找到线索 {lead_id}"}

    try:
        import api_resource_management as _arm
        res = _arm.ingest_sourcing_lead_as_profile(target)
        if res.get("success"):
            target["resource_id"] = res.get("profile", {}).get("id")
            target["ylh_id"] = res.get("ylh_id")
            target["stage"] = "resource_created"
            target["status"] = "已转为AR待实勘档案"
            _write_leads(rows)
            append_event("lead_converted_to_resource", {
                "lead_id": lead_id,
                "ylh_id": res.get("ylh_id"),
                "speaker": target.get("speaker"),
            })
        return res
    except Exception as ex:
        return {"success": False, "error": f"转化失败: {ex}"}


def _parse_lead_time(value):
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=None)


ATTRIBUTION_WINDOW_HOURS = 72


def business_signals_for_video(video_id="", title="", ylh_id="", published_at="", window_hours=ATTRIBUTION_WINDOW_HOURS):
    """一条视频上的评论、私信、小程序留资。

    归因规则：
    - 发布前的线索一律不算。
    - 线索记着这条视频（video_key / video_title 等于视频 ID 或标题）：直接归因。
    - 线索只记了资源编号、没记视频：发布后 window_hours 内才算；没有发布时间就不算。
    - 线索记着别的视频：即使同一资源也不算。
    """
    video_id = str(video_id or "").strip()
    title = str(title or "").strip()
    ylh_id = str(ylh_id or "").strip()
    published = _parse_lead_time(published_at)
    window_end = published + datetime.timedelta(hours=window_hours) if published else None
    comment_hits = 0
    dm_hits = 0
    mini = 0
    direct = 0
    windowed = 0
    for lead in _read_leads():
        lead_key = str(lead.get("video_key") or "").strip()
        lead_title = str(lead.get("video_title") or "").strip()
        lead_time = _parse_lead_time(lead.get("ts"))
        if published and lead_time and lead_time < published:
            continue
        if (video_id and video_id == lead_key) or (title and title in (lead_key, lead_title)):
            direct += 1
        elif (
            ylh_id
            and str(lead.get("ylh_id") or "") == ylh_id
            and not lead_key
            and not lead_title
            and published
            and lead_time
            and lead_time <= window_end
        ):
            windowed += 1
        else:
            continue
        channel = str(lead.get("channel") or "")
        if channel == "miniprogram" or "小程序" in channel:
            mini += 1
        elif channel == "dm" or "私信" in channel:
            dm_hits += 1
        else:
            comment_hits += 1
    return {
        "comment_hits": comment_hits,
        "dm_hits": dm_hits,
        "miniprogram_leads": mini,
        "inquiry_count": comment_hits + dm_hits + mini,
        "attribution": {"direct": direct, "windowed": windowed, "window_hours": window_hours, "published_at": str(published_at or "")},
    }

def import_recent_events_as_leads(days=7):
    """把近几天的闭环事件补进线索表，旧事件不整库灌入。"""
    if not EVENT_LOG_FILE.exists():
        return 0
    cutoff = (datetime.datetime.now() - datetime.timedelta(days=max(1, int(days or 7)))).isoformat(timespec="seconds")
    added = 0
    try:
        with open(EVENT_LOG_FILE, "r", encoding="utf-8") as f:
            lines = f.readlines()
    except Exception:
        return 0
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except Exception:
            continue
        stage = str(ev.get("stage") or "")
        if stage not in {"comment_matched", "demand_matched"}:
            continue
        ts = str(ev.get("ts") or "")
        if ts and ts < cutoff:
            continue
        message = str(ev.get("message") or "").strip()
        if len(message) < 6:
            continue
        res = append_lead({
            "ts": ts,
            "video_key": ev.get("video_key") or "",
            "ylh_id": ev.get("ylh_id") or "",
            "resource_id": ev.get("resource_id") or "",
            "speaker": ev.get("speaker") or "未知用户",
            "message": message,
            "stage": stage,
            "channel": "comment",
            "matched": stage == "comment_matched" and bool(ev.get("ylh_id") or ev.get("resource_id")),
            "status": ev.get("status") or "open",
        })
        if res.get("success") and not res.get("duplicate"):
            added += 1
    return added


def clean_faq_message_for_title_and_hook(raw_msg: str) -> Tuple[str, str, bool]:
    """
    清洗农户咨询线索，提取规范完整的标题与黄金3秒口播问句：
    1. 彻底剔除手机号、座机、微信号等联系方式与站外导流词，防止命中合规拦截；
    2. 剔除平台系统消息、通知、快捷回复、时间戳与表情符等杂质；
    3. 语义级提取核心问句，杜绝硬编码字符切片导致的半截截断与数字断尾；
    4. 控制标题与口播在合理字数区间，保留完整疑问语义与问号。
    """
    if not raw_msg:
        return "", "", False

    text = str(raw_msg).strip()

    # 0. 过滤明显系统消息与无效杂质
    junk_patterns = [
        r"对方回复或关注你之前",
        r"只能发送一条文字消息",
        r"对方开启了",
        r"系统提示",
        r"自觉遵守《.*?》",
        r"你收到一条新类型消息",
        r"请打开.*?app查看",
        r"有些人，遇上已是上上签",
        r"点赞了你的评论",
        r"来源：",
        r"快捷回复",
        r"私信消息",
        r"私信管理",
        r"评论管理",
        r"打招呼",
        r"矩阵营销",
        r"测试",
        r"审计",
    ]
    for jp in junk_patterns:
        if re.search(jp, text, flags=re.I):
            return "", "", False

    # 1. 剔除 emoji 标签如 [呲牙] [图片]
    text = re.sub(r"\[[^\]]+\]", "", text)

    # 2. 剔除时间戳如 10-18 10:56, 07/22, +1 等
    text = re.sub(r"^\+1\s*", "", text)
    text = re.sub(r"\b\d{1,2}[-/]\d{1,2}(?:\s+\d{1,2}:\d{1,2})?\b", "", text)

    # 3. 剔除手机号、座机号 (11位手机号、带分隔符手机号)
    text = re.sub(r"(?<!\d)1[3-9]\d{9}(?!\d)", "", text)
    text = re.sub(r"(?<!\d)1[3-9]\d(?:[\s-]?\d){9}(?!\d)", "", text)
    text = re.sub(r"(?<!\d)0\d{2,3}[-\s]?\d{7,8}(?!\d)", "", text)

    # 4. 彻底剔除导流关键词及其后续尾巴（如：电话 13700001111 / 微信同步 / 联系方式xxx）
    contact_tail_pattern = r"(?:联系)?(?:电话|手机号?|微信号?|微信|vx|v信|联系方式|联系我|加我|私聊|私信|同号|同步|同微|号|有需要的联系)[：:\s\w\-]*"
    text = re.sub(contact_tail_pattern, "", text, flags=re.I)

    # 5. 剔除 #话题标签
    text = re.sub(r"#[\w一-龥]+", "", text)

    # 6. 去除首尾空白及分隔符
    text = text.strip(" 　\t\r\n,，。、:：-—_+")

    # 纯无实质内容的联系意向不作公开短视频选题
    if re.fullmatch(r"(?:怎么|如何|能不能|怎么能)?(?:联系|找|私信|加)(?:你|你们|老师|客服)?(?:这几天)?(?:来看看)?", text):
        return "", "", False

    if len(text) < 4:
        return "", "", False

    # 7. 语义级问句提炼与长度控制（核心问句保持在 24 字以内完整语义）
    core_q = text
    if len(core_q) > 24:
        q_pos = -1
        for m in re.finditer(r"[?？]", core_q):
            if m.end() <= 24:
                q_pos = m.end()
            elif q_pos == -1:
                if m.end() <= 28:
                    q_pos = m.end()
                break
        if q_pos > 0:
            core_q = core_q[:q_pos]
        else:
            clauses = re.split(r"([，。！!；;\n])", core_q)
            cur = ""
            for i in range(0, len(clauses), 2):
                cl = clauses[i].strip()
                p = clauses[i+1] if i+1 < len(clauses) else ""
                if not cl:
                    continue
                if len(cur) + len(cl) + len(p) <= 24:
                    cur += cl + p
                else:
                    if not cur:
                        cur = cl[:22]
                    break
            core_q = cur

    core_q = core_q.strip(" 　,，、:：-—_+")
    if not core_q or len(core_q) < 4:
        return "", "", False

    title = f"农户答疑：{core_q}"
    hook = f"有老乡问：{core_q}"
    return title, hook, True


def route_question_to_matrix_account(question_text: str, preferred_platform: str = "", queue_index: int = 0) -> Dict[str, str]:
    """
    【闭环优化 3】根据农户提问/需求语义智能路由至 6 账号对应人设槽位，并兼顾双平台均衡：
      - 3号（政策补贴/流转合同/风险避坑顾问）
      - 2号（农资大棚/造价算账/供需行情撮合）
      - 1号（找地实勘/地块流转主号）
    """
    txt = str(question_text or "").strip()
    slot3_kw = (
        "合同", "违约", "补贴", "政策", "确权", "备案", "定金", "纠纷",
        "赔偿", "保险", "贷款", "合规", "红线", "基本农田", "立项", "三权分置",
        "退租", "清算", "手续", "拆迁", "征地",
    )
    slot2_kw = (
        "大棚", "温室", "造价", "滴灌", "水肥", "农机", "种子", "化肥",
        "农药", "行情", "收购", "销路", "批发", "供需", "求购", "急出",
        "合伙", "合作", "预算", "成本", "薄膜", "钢架",
    )
    slot1_kw = (
        "找地", "租地", "流转", "承包", "多少钱", "租金", "亩", "鱼塘",
        "果园", "农场", "水源", "通车", "位置", "哪里", "看地", "水田", "旱地",
    )

    s3_hits = [k for k in slot3_kw if k in txt]
    s2_hits = [k for k in slot2_kw if k in txt]
    s1_hits = [k for k in slot1_kw if k in txt]

    if s3_hits and len(s3_hits) >= len(s2_hits):
        slot = "3"
        persona_reason = f"命中政策/合同避坑词({','.join(s3_hits[:2])}) → 路由至3号顾问号"
    elif s2_hits:
        slot = "2"
        persona_reason = f"命中大棚/农资/供需词({','.join(s2_hits[:2])}) → 路由至2号供需号"
    else:
        slot = "1"
        persona_reason = f"命中找地/地块咨询({','.join(s1_hits[:2]) or '通用找地'}) → 路由至1号主号"

    pref = str(preferred_platform or "").lower().strip()
    if "wechat" in pref or "channels" in pref or "视频号" in pref:
        plat = "wechat"
    elif "douyin" in pref or "抖音" in pref:
        plat = "douyin"
    else:
        # 检查当前待产队列深度，自动向较空的平台倾斜
        dy_cnt = 0
        wx_cnt = 0
        try:
            import api_creator_assistant as _ca
            for q in (_ca.peek_queued_topics() or []):
                if str(q.get("account_id") or "") == slot:
                    if str(q.get("platform") or "") == "wechat":
                        wx_cnt += 1
                    else:
                        dy_cnt += 1
        except Exception:
            pass
        if wx_cnt < dy_cnt:
            plat = "wechat"
        elif dy_cnt < wx_cnt:
            plat = "douyin"
        else:
            plat = "douyin" if (queue_index % 2 == 0) else "wechat"

    mirror_plat = "wechat" if plat == "douyin" else "douyin"
    return {
        "platform": plat,
        "account_id": slot,
        "mirror_platform": mirror_plat,
        "account_key": f"{plat}_{slot}",
        "persona_reason": persona_reason,
    }


def enqueue_due_faq_topics(today=None, limit=4, include_today=True, days=30, force=False):
    """近 30 天内农户真实咨询，按 6 账号人设智能路由变成【农户答疑】选题并双平台均衡派发。"""
    import_recent_events_as_leads(days=days)
    today_s = str(today or datetime.date.today())
    try:
        today_d = datetime.date.fromisoformat(today_s)
    except Exception:
        today_d = datetime.date.today()
        today_s = today_d.isoformat()
    earliest = (today_d - datetime.timedelta(days=max(14, int(days)))).isoformat()
    rows = _read_leads()
    pending = []
    _FAQ_JUNK_PATTERNS = (
        "对方回复或关注你之前",
        "只能发送一条文字消息",
        "对方开启了",
        "系统提示",
        "测试",
        "审计",
        "test",
        "打招呼",
        "来源：",
        "快捷回复",
        "私信管理",
        "评论管理",
        "矩阵营销",
        "自觉遵守",
        "新类型消息",
    )
    for row in rows:
        if row.get("topic_enqueued") and not force:
            continue
        day = str(row.get("ts") or "")[:10]
        if not day or day < earliest:
            continue
        if not include_today and day >= today_s:
            continue
        msg = str(row.get("message") or "").strip()
        if len(msg) < 5:
            continue
        if any(pat in msg for pat in _FAQ_JUNK_PATTERNS):
            continue
        if re.match(r"^(\+?\d+[-/\s]|0[1-9]|1[0-2])", msg):
            continue
        # 预校验清洗是否能产出有效问句
        _, _, is_valid = clean_faq_message_for_title_and_hook(msg)
        if not is_valid:
            continue
        pending.append(row)
    pending.sort(key=lambda r: str(r.get("ts") or ""), reverse=True)
    queued = 0
    routed_details = []
    try:
        import api_creator_assistant as _ca
    except Exception as e:
        logger.error(f"enqueue_due_faq_topics import error: {e}")
        return {"success": False, "queued": 0, "error": str(e)}
    chosen_ids = set()
    for idx, row in enumerate(pending):
        if queued >= max(1, int(limit or 4)):
            break
        msg = str(row.get("message") or "").strip()
        title, hook, is_valid = clean_faq_message_for_title_and_hook(msg)
        if not is_valid or not title:
            continue
        route_info = route_question_to_matrix_account(
            msg,
            preferred_platform=str(row.get("platform") or row.get("channel") or ""),
            queue_index=idx,
        )
        target_plat = route_info["platform"]
        target_acc = route_info["account_id"]
        res = _ca.send_topic_to_production({
            "platform": target_plat,
            "account_id": target_acc,
            "title": title,
            "hook_first3s": hook,
            "structure": "原话提问切入(3s) → 核心判断依据与避坑清单(18s) → 评论区互动答疑(6s)",
            "solves": f"真实咨询回流 · {route_info['persona_reason']}",
            "source": "community_faq.lead",
            "ylh_id": "",
        })
        if not res.get("success"):
            continue
        row["topic_enqueued"] = True
        row["topic_id"] = res.get("topic_id") or ""
        row["routed_account"] = route_info["account_key"]
        chosen_ids.add(row.get("id"))
        queued += 1
        routed_details.append({
            "lead_id": row.get("id"),
            "title": title,
            "platform": target_plat,
            "target_slot_id": target_acc,
            "account_id": target_acc,
            "account_key": route_info["account_key"],
            "persona_slot_name": route_info["persona_reason"],
            "persona_reason": route_info["persona_reason"],
            "topic_id": res.get("topic_id") or "",
        })
    if chosen_ids:
        for row in rows:
            if row.get("id") in chosen_ids:
                src = next((p for p in pending if p.get("id") == row.get("id")), None)
                if src:
                    row["topic_enqueued"] = True
                    row["topic_id"] = src.get("topic_id") or ""
                    row["routed_account"] = src.get("routed_account") or ""
        _write_leads(rows)
    return {
        "success": True,
        "ok": True,
        "queued": queued,
        "routed": routed_details,
        "enqueued_topics": routed_details,
    }


def extract_unmet_demand_gap_signals(limit: int = 5) -> List[Dict[str, Any]]:
    """
    【闭环优化 2：有客无地反向寻源】
    从 CC 线索台账与微信客户库中识别「买方明确求购/求租、但尚未命中在售 AR 档案」或高频紧缺的地域品类需求，
    生成可用于拍摄【全网急寻地源/业主招租】短视频的结构化寻源信号（脱敏剔除手机号/微信号）。
    """
    rows = _read_leads()
    demand_verbs = (
        "求租", "想租", "找地", "寻找", "想承包", "求承包", "求购", "需要",
        "想找", "有没有", "哪里有", "包地", "租地", "连体大棚", "鱼塘", "果园", "水田", "大田",
    )
    loc_dict = (
        "成都周边", "青白江", "双流", "崇州", "新津", "温江", "郫都", "新都",
        "彭州", "金堂", "蒲江", "大邑", "简阳", "邛崃", "雅安", "眉山", "德阳",
    )
    cat_rules = [
        ("设施大棚", ("大棚", "温室", "连体棚", "钢架棚", "暖棚", "育苗棚")),
        ("水产鱼塘", ("鱼塘", "水产", "水面", "垂钓", "养鱼", "虾塘")),
        ("果园林地", ("果园", "林地", "柑橘", "桃园", "李子", "苗圃", "山林")),
        ("家庭农场", ("农场", "农庄", "庄园", "生态园", "民宿")),
        ("高标良田/水浇地", ("良田", "大田", "水田", "耕地", "水稻", "旱地", "粮农", "平地", "土地")),
    ]

    gaps: List[Dict[str, Any]] = []
    seen_sigs = set()

    # 优先选未匹配资源的买方需求；若数量不足，兼顾高频求购且未发过寻源视频的买方需求
    sorted_rows = sorted(
        rows,
        key=lambda r: (
            0 if not r.get("matched") else 1,
            0 if not r.get("sourcing_topic_enqueued") else 1,
            str(r.get("ts") or ""),
        ),
    )

    for row in sorted_rows:
        msg = str(row.get("message") or "").strip()
        if not msg or len(msg) < 5:
            continue
        if not any(v in msg for v in demand_verbs):
            continue
        # 清洗掉联系方式
        clean_msg = re.sub(r"(?<!\d)1[3-9]\d{9}(?!\d)", "", msg)
        clean_msg = re.sub(r"(?:联系)?(?:电话|手机号?|微信号?|微信|vx|v信|联系方式|同号|同步)[：:\s\w\-]*", "", clean_msg, flags=re.I).strip(" ,，。:：-—")
        if len(clean_msg) < 4:
            continue

        loc = "成都及周边"
        for l_name in loc_dict:
            if l_name in clean_msg or l_name in str(row.get("video_key") or ""):
                loc = l_name if l_name.endswith(("周边", "区", "市", "县")) else f"成都{l_name}"
                break

        cat_label = "优质农业地块"
        for c_name, c_kws in cat_rules:
            if any(k in clean_msg for k in c_kws):
                cat_label = c_name
                break

        m_area = re.search(r"(\d+(?:\s*[-~至到]\s*\d+)?\s*[余多]?亩)", clean_msg)
        area_str = m_area.group(1).replace(" ", "") if m_area else ""  # 客户没说亩数就不写，不编造

        sig_key = f"{loc}_{cat_label}_{area_str}"
        if sig_key in seen_sigs:
            continue
        seen_sigs.add(sig_key)

        gaps.append({
            "lead_id": row.get("id") or "",
            "loc": loc,
            "category": cat_label,
            "area": area_str,
            "raw_demand": clean_msg[:60],
            "speaker": row.get("speaker") or "意向种植大户",
            "unmatched": not bool(row.get("matched")),
            "sourcing_topic_enqueued": bool(row.get("sourcing_topic_enqueued")),
            "title": f"【急寻地源】有客户在找{loc}{area_str}{cat_label}，有地业主速对接！",
            "hook_first3s": f"【画面】客户求购需求单特写+成都地图红圈定位 【口播】“手里有闲置地块的乡亲看过来！刚有位客户在找{loc}{area_str}的{cat_label}，水电路通就能签！” 【音效】雷达滴滴声+首帧大字【急寻地源】",
            "structure": "3s亮明真实买方求租区域与亩数 → 15s拆解买方3项硬指标(水源/道路/年限) → 7s引导当地业主评论区报地入库",
            "solves": "C2B反向寻源 · 激活当地一手业主评论区报地 · 充实AR产业资源库",
        })
        if len(gaps) >= limit:
            break

    return gaps


def enqueue_supply_gap_sourcing_topics(limit: int = 2, force: bool = False) -> Dict[str, Any]:
    """
    【闭环优化 2：CC -> VO -> AM -> AR 反向寻源自动入队】
    将 CC 中未满足或急需寻源的买方求购需求，自动转化为 2 号（供需对接号）的【急寻地源】短视频选题并送入生产队列。
    """
    gaps = extract_unmet_demand_gap_signals(limit=max(5, int(limit or 2) * 2))
    if not gaps:
        return {"success": True, "queued": 0, "topics": [], "message": "暂无待寻源缺口"}

    try:
        import api_creator_assistant as _ca
    except Exception as e:
        return {"success": False, "queued": 0, "error": str(e)}

    rows = _read_leads()
    queued_topics = []
    enqueued_lead_ids = set()

    for idx, gap in enumerate(gaps):
        if len(queued_topics) >= max(1, int(limit or 2)):
            break
        if gap.get("sourcing_topic_enqueued") and not force:
            continue
        target_plat = "douyin" if idx % 2 == 0 else "wechat"
        res = _ca.send_topic_to_production({
            "platform": target_plat,
            "account_id": "2",
            "title": gap["title"],
            "hook_first3s": gap["hook_first3s"],
            "structure": gap["structure"],
            "solves": gap["solves"],
            "source": "cc_reverse_sourcing.gap",
            "ylh_id": "",
        })
        if res.get("success"):
            lid = gap.get("lead_id")
            if lid:
                enqueued_lead_ids.add(lid)
            queued_topics.append({
                "lead_id": lid,
                "platform": target_plat,
                "target_slot_id": "2",
                "account_id": "2",
                "title": gap["title"],
                "topic_id": res.get("topic_id") or "",
                "loc": gap["loc"],
                "category": gap["category"],
                "area": gap["area"],
                "tags": ["反向寻源", "急寻地源", "Slot2"],
            })

    if enqueued_lead_ids:
        for r in rows:
            if r.get("id") in enqueued_lead_ids:
                r["sourcing_topic_enqueued"] = True
        _write_leads(rows)

    return {
        "success": True,
        "ok": True,
        "queued": len(queued_topics),
        "topics": queued_topics,
        "enqueued_topics": queued_topics,
    }


def auto_handle_comment(video_key, speaker, message, analyze_gap=False, channel="comment", platform="", account_id="", phone="", wechat_id="", is_high_intent=False, intent_keywords=None, intent_type=""):
    """
    Bot 评论/私信自动入口，全程无需人工填表：
      命中资源(⑤) → 返回实盘详情并记录事件；如开启 analyze_gap 则深析缺口
      未命中资源   → 作为客户需求走台账匹配(⑧)并收集；若属买方求租缺口自动触发反向寻源选题
    """
    video_key = str(video_key or "").strip()
    speaker = str(speaker or "未知用户").strip()
    message = str(message or "").strip()
    plat = platform or ("wechat" if "wechat" in channel.lower() else ("douyin" if "douyin" in channel.lower() else ""))
    if not account_id and message:
        account_id = route_question_to_matrix_account(message, preferred_platform=plat).get("account_id", "1")

    prof = resolve_resource_for_video(video_key)

    if prof:
        rid = prof.get("id")
        details = format_resource_details(prof)
        gaps = []
        needs_owner = False
        suggested = ""
        if analyze_gap and message:
            try:
                gap = analyze_resource_info_gap(rid, message)
                if not gap.get("error"):
                    suggested = gap.get("suggested_reply", "")
                    gaps = gap.get("missing_info", [])
                    needs_owner = bool(gaps)
            except Exception as ge:
                logger.warning(f"analyze_resource_info_gap error: {ge}")

        append_event("comment_matched", {
            "video_key": video_key, "speaker": speaker, "message": message,
            "resource_id": rid, "ylh_id": prof.get("ylh_id") or "", "resource_details": details,
            "missing_info": gaps, "needs_owner_confirm": needs_owner,
            "suggested_reply": suggested, "status": "待业主确认" if needs_owner else "可回复",
        })
        append_lead({
            "video_key": video_key, "speaker": speaker, "message": message,
            "ylh_id": prof.get("ylh_id") or "", "resource_id": rid or "",
            "stage": "comment_matched", "channel": channel or "comment",
            "platform": plat, "account_id": account_id,
            "phone": phone, "wechat_id": wechat_id,
            "is_high_intent": bool(is_high_intent or phone or wechat_id),
            "intent_keywords": intent_keywords or [], "intent_type": intent_type or "resource_query",
            "matched": True, "status": "已挂资源",
        })
        return {
            "success": True, "matched": True, "resource_id": rid, "ylh_id": prof.get("ylh_id") or "",
            "resource_details": details, "missing_info": gaps,
            "needs_owner_confirm": needs_owner, "suggested_reply": suggested,
        }

    # 未命中具体资源 → 当作找地/需求，走匹配并收集
    match = match_customer_demand(message, save_ledger=True)
    matched_res_list = match.get("matched_resources", []) or []
    append_event("demand_matched", {
        "video_key": video_key, "speaker": speaker, "message": message,
        "matched_resources": matched_res_list,
        "action_plan": match.get("action_plan", ""),
        "ledger_saved": match.get("ledger_saved", False), "ledger_id": match.get("ledger_id", ""),
        "status": "需求已收集",
    })
    append_lead({
        "video_key": video_key, "speaker": speaker, "message": message,
        "stage": "demand_matched", "channel": channel or "comment",
        "platform": plat, "account_id": account_id,
        "phone": phone, "wechat_id": wechat_id,
        "is_high_intent": bool(is_high_intent or phone or wechat_id),
        "intent_keywords": intent_keywords or [], "intent_type": intent_type or "demand",
        "matched": bool(matched_res_list), "status": "已匹配候选资源" if matched_res_list else "未命中资源·反向寻源与答疑",
    })
    # 若未命中现有在售资源且包含买方求购意向，自动触发「有客无地」反向寻源选题入队
    sourcing_triggered = False
    if not matched_res_list:
        try:
            sr = enqueue_supply_gap_sourcing_topics(limit=1)
            sourcing_triggered = bool(sr.get("queued"))
        except Exception:
            sourcing_triggered = False
    return {
        "success": True, "matched": False,
        "matched_resources": matched_res_list,
        "action_plan": match.get("action_plan", ""),
        "ledger_saved": match.get("ledger_saved", False), "ledger_id": match.get("ledger_id", ""),
        "reverse_sourcing_enqueued": sourcing_triggered,
    }


# ------------------------------------------------------------------
# 曝光评论高意向识别与分类规则库（对齐 CC 微信客户维护意向漏斗）
# ------------------------------------------------------------------
HIGH_INTENT_DEMAND_KEYWORDS = [
    "求租", "想租", "找地", "租金", "多少钱", "怎么联系", "水肥", "大棚",
    "有地吗", "想承包", "求承包", "哪里有地", "哪里找地", "怎么租", "什么价",
    "价格多少", "一亩多少钱", "位置在哪", "在哪儿", "联系方式", "怎么对接",
    "加我", "联系我", "留个电话", "电话多少", "求推荐", "预算", "转给我",
    "鱼塘", "农场", "果园", "大棚出租", "土地出租", "对外流转", "有合适的吗",
    "包地", "租地", "多少一亩", "亩租", "租期", "交地", "水源", "通车"
]

HIGH_INTENT_OWNER_KEYWORDS = [
    "有地", "有田", "有鱼塘", "有大棚", "有农场", "有果园", "想转", "要转",
    "转让", "出租", "流转出去", "包出去", "找人承包", "几百亩", "几十亩", "上千亩",
    "自己有", "家里有地", "村里有地", "对外流转", "急转", "整体出租", "租给别人"
]

HIGH_INTENT_QUESTION_KEYWORDS = [
    "多少钱", "什么价", "怎么联系", "联系我", "哪里有", "在哪", "哪个位置", "怎么搞", "怎么租"
]

PHONE_PATTERN = re.compile(r"(?:(?:\+?86)?\s*)?(1[3-9]\d{9})\b")
WECHAT_PATTERN = re.compile(r"(?:微[信号信]?|[Vv][Xx]?|[Ww][Xx]?)[：:\s]*([a-zA-Z0-9_-]{5,20})")


def is_high_intent_comment(text: str, author: str = "", speaker: str = "") -> Dict[str, Any]:
    """
    评论/文案高意向识别：
      - 需求意图（求租、租金、找地、水肥、大棚...）
      - 业主意图（有地流转、转让、出租...）
      - 联系方式（11位手机号、微信号）
    """
    effective_author = speaker or author or ""
    text_clean = str(text or "").strip()
    if not text_clean or len(text_clean) < 2:
        return {
            "is_high_intent": False,
            "intent_type": "noise",
            "score": 0,
            "matched_keywords": [],
            "contacts": {"phone": "", "wechat": ""},
            "summary": "空评论或过短",
        }

    # 1. 提取联系方式
    phone_match = PHONE_PATTERN.search(text_clean)
    phone = phone_match.group(1) if phone_match else ""

    wechat_match = WECHAT_PATTERN.search(text_clean)
    wechat = wechat_match.group(1) if wechat_match else ""

    # 2. 匹配需求关键词与业主关键词
    matched_demand = [k for k in HIGH_INTENT_DEMAND_KEYWORDS if k in text_clean]
    matched_owner = [k for k in HIGH_INTENT_OWNER_KEYWORDS if k in text_clean]
    matched_question = [k for k in HIGH_INTENT_QUESTION_KEYWORDS if k in text_clean]

    score = 0
    if phone:
        score += 3
    if wechat:
        score += 3
    score += len(matched_demand) * 1
    score += len(matched_owner) * 1
    score += len(matched_question) * 1

    all_matched = list(dict.fromkeys(matched_demand + matched_owner + matched_question))

    # 判定类型
    intent_type = "general"
    if phone or wechat:
        intent_type = "contact"
    elif len(matched_owner) > len(matched_demand):
        intent_type = "owner"
    elif matched_demand:
        intent_type = "demand"
    elif matched_question:
        intent_type = "inquiry"

    is_high = bool(phone or wechat or (score >= 2) or (matched_demand and len(text_clean) >= 4) or (matched_owner and len(text_clean) >= 4))

    summary_parts = []
    if is_high:
        if phone:
            summary_parts.append(f"电话:{phone}")
        if wechat:
            summary_parts.append(f"微信:{wechat}")
        if all_matched:
            summary_parts.append(f"命中:{','.join(all_matched[:4])}")
    else:
        summary_parts.append("未达高意向阈值")

    return {
        "is_high_intent": is_high,
        "intent_type": intent_type,
        "score": score,
        "matched_keywords": all_matched,
        "contacts": {"phone": phone, "wechat": wechat},
        "summary": " | ".join(summary_parts),
    }


def ingest_exposure_comment_lead(
    platform: str,
    video_key: str,
    comment_text: str,
    speaker: str = "未知用户",
    video_title: str = "",
    account_id: str = "1",
    force: bool = False,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    曝光自动化评论线索捕获核心入口：
      过滤并识别高意向评论，自动穿透进入 CC (微信客户维护) 本地商机库。
    """
    comment_str = str(comment_text or "").strip()
    if not comment_str:
        return {"success": False, "error": "空评论文案"}

    intent = is_high_intent_comment(comment_str, speaker)
    if not intent.get("is_high_intent") and not force:
        return {
            "success": True,
            "is_lead": False,
            "reason": "not_high_intent",
            "intent": intent,
        }

    contacts = intent.get("contacts") or {}
    phone = contacts.get("phone") or ""
    wechat_id = contacts.get("wechat") or ""
    plat_str = str(platform or "").lower()
    plat_norm = "wechat" if ("wechat" in plat_str or "channels" in plat_str or "视频号" in str(platform)) else "douyin"
    channel_norm = f"exposure_{plat_norm}"

    # 尝试匹配底层 YLH 实盘档案 (Edge H)
    prof = resolve_resource_for_video(video_key or video_title)
    if not prof:
        prof = infer_best_profile_for_inquiry(comment_str, video_title)
    if prof:
        rid = prof.get("id")
        ylh = prof.get("ylh_id") or ""
        details = format_resource_details(prof)
        append_event("comment_matched", {
            "video_key": video_key,
            "speaker": speaker,
            "message": comment_str,
            "resource_id": rid,
            "ylh_id": ylh,
            "resource_details": details,
            "channel": channel_norm,
            "status": "已挂资源·曝光意向",
        })
        lead_res = append_lead({
            "video_key": video_key,
            "video_title": video_title,
            "speaker": speaker,
            "message": comment_str,
            "ylh_id": ylh,
            "resource_id": rid,
            "stage": "comment_matched",
            "channel": channel_norm,
            "platform": plat_norm,
            "account_id": str(account_id),
            "phone": phone,
            "wechat_id": wechat_id,
            "is_high_intent": True,
            "intent_type": intent.get("intent_type") or "demand",
            "intent_keywords": intent.get("matched_keywords") or [],
            "matched": True,
            "status": "已挂资源·曝光意向",
        })
        return {
            "success": True,
            "is_lead": True,
            "matched": True,
            "resource_id": rid,
            "ylh_id": ylh,
            "phone": phone,
            "wechat_id": wechat_id,
            "lead": lead_res.get("lead"),
            "duplicate": lead_res.get("duplicate", False),
            "intent": intent,
        }

    # 未命中确权档案，走找地匹配商机收集（⑧）
    match = match_customer_demand(comment_str, save_ledger=False)
    append_event("demand_matched", {
        "video_key": video_key,
        "speaker": speaker,
        "message": comment_str,
        "channel": channel_norm,
        "matched_resources": match.get("matched_resources", []),
        "action_plan": match.get("action_plan", ""),
        "status": "需求已收集·曝光意向",
    })
    lead_res = append_lead({
        "video_key": video_key,
        "video_title": video_title,
        "speaker": speaker,
        "message": comment_str,
        "stage": "demand_matched",
        "channel": channel_norm,
        "platform": plat_norm,
        "account_id": str(account_id),
        "phone": phone,
        "wechat_id": wechat_id,
        "is_high_intent": True,
        "intent_type": intent.get("intent_type") or "demand",
        "intent_keywords": intent.get("matched_keywords") or [],
        "matched": False,
        "status": "曝光意向·待CC跟进",
    })
    return {
        "success": True,
        "is_lead": True,
        "matched": False,
        "ledger_id": (lead_res.get("lead") or {}).get("id") or "",
        "phone": phone,
        "wechat_id": wechat_id,
        "lead": lead_res.get("lead"),
        "duplicate": lead_res.get("duplicate", False),
        "intent": intent,
    }


def scan_and_sync_exposure_leads(limit_per_source: int = 50) -> Dict[str, Any]:
    """
    全量扫描最近曝光台账与记录文件，自动抽取高意向评论并闭环同步至 CC (微信客户维护)。
    扫描来源：
      1. 抖音曝光历史 exposure_visit_history_acc1/2/3.json
      2. 视频号曝光去重台账 dedup_cache_acc1.json
      3. 抖音抓取视频库 scraped_videos.jsonl 尾部记录
    """
    scanned_count = 0
    new_leads_count = 0
    captured_leads = []

    # 1. 扫描抖音曝光历史
    for acc in ("1", "2", "3"):
        acc_file = Path.home() / "csMVP" / f"exposure_visit_history_acc{acc}.json"
        if not acc_file.exists():
            continue
        try:
            with open(acc_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            items = list(data.values()) if isinstance(data, dict) else (data if isinstance(data, list) else [])
            for item in items[-limit_per_source:]:
                scanned_count += 1
                comment = str(item.get("comment_text") or "").strip()
                title = str(item.get("title") or item.get("content") or "").strip()
                vurl = str(item.get("video_url") or item.get("aweme_id") or "")
                author = str(item.get("author") or "抖音用户")

                probe_text = comment if comment else title
                if probe_text and len(probe_text) >= 4:
                    res = ingest_exposure_comment_lead(
                        platform="douyin",
                        video_key=vurl,
                        comment_text=probe_text,
                        speaker=author,
                        video_title=title,
                        account_id=acc,
                    )
                    if res.get("is_lead"):
                        captured_leads.append(res)
                        if not res.get("duplicate"):
                            new_leads_count += 1
        except Exception as e:
            logger.warning(f"扫描抖音曝光历史 acc{acc} 失败: {e}")

    # 2. 扫描视频号曝光历史
    for acc in ("1",):
        ch_file = Path.home() / "csMVP" / "wechat_channels" / f"dedup_cache_acc{acc}.json"
        if not ch_file.exists():
            continue
        try:
            with open(ch_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            items = list(data.values()) if isinstance(data, dict) else (data if isinstance(data, list) else [])
            for item in items[-limit_per_source:]:
                scanned_count += 1
                comment = str(item.get("comment_text") or "").strip()
                title = str(item.get("title") or "").strip()
                asr = str(item.get("asr_text") or "").strip()
                probe_text = comment if comment else (asr if len(asr) < 150 else title)
                if probe_text and len(probe_text) >= 4:
                    res = ingest_exposure_comment_lead(
                        platform="wechat",
                        video_key=title,
                        comment_text=probe_text,
                        speaker=str(item.get("author") or f"视频号_{acc}"),
                        video_title=title,
                        account_id=acc,
                    )
                    if res.get("is_lead"):
                        captured_leads.append(res)
                        if not res.get("duplicate"):
                            new_leads_count += 1
        except Exception as e:
            logger.warning(f"扫描视频号曝光历史 acc{acc} 失败: {e}")

    # 3. 扫描 scraped_videos.jsonl 尾部
    scraped_file = Path.home() / "csMVP" / "douyin" / "scraped_videos.jsonl"
    if scraped_file.exists():
        try:
            with open(scraped_file, "r", encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()[-limit_per_source:]
            for line in lines:
                if not line.strip():
                    continue
                scanned_count += 1
                try:
                    obj = json.loads(line.strip())
                except Exception:
                    continue
                desc = str(obj.get("desc") or "").strip()
                author = str(obj.get("author_name") or "抖音老乡")
                vurl = str(obj.get("url") or obj.get("aweme_id") or "")
                if desc and len(desc) >= 4:
                    res = ingest_exposure_comment_lead(
                        platform="douyin",
                        video_key=vurl,
                        comment_text=desc,
                        speaker=author,
                        video_title=desc[:50],
                        account_id="1",
                    )
                    if res.get("is_lead"):
                        captured_leads.append(res)
                        if not res.get("duplicate"):
                            new_leads_count += 1
        except Exception as e:
            logger.warning(f"扫描 scraped_videos 失败: {e}")

    return {
        "success": True,
        "scanned_count": scanned_count,
        "captured_count": len(captured_leads),
        "new_leads_count": new_leads_count,
    }


def comment_contact_metrics(days: int = 30) -> Dict[str, Any]:
    """CC 核心指标：评论 → 拿到联系方式的转化率。"""
    return _flywheel_truth().comment_to_contact_metrics(days=days, rows=_read_leads())


def get_exposure_lead_stats() -> Dict[str, Any]:
    """获取来自曝光自动化捕获的意向线索指标统计。"""
    leads = _real_leads()
    douyin_count = 0
    wechat_count = 0
    high_intent_count = 0
    with_contact_count = 0

    exposure_leads = []
    for r in leads:
        ch = str(r.get("channel") or "").lower()
        if not ch.startswith("exposure_"):
            continue
        exposure_leads.append(r)
        plat = str(r.get("platform") or "").lower()
        if "wechat" in plat or "wechat" in ch or "视频号" in plat:
            wechat_count += 1
        else:
            douyin_count += 1

        if r.get("is_high_intent") or r.get("stage") in ("comment_matched", "demand_matched"):
            high_intent_count += 1
        if r.get("phone") or r.get("wechat_id"):
            with_contact_count += 1

    return {
        "success": True,
        "total": len(exposure_leads),
        "total_leads": len(exposure_leads),
        "douyin": douyin_count,
        "douyin_leads": douyin_count,
        "wechat": wechat_count,
        "wechat_leads": wechat_count,
        "high_intent": high_intent_count,
        "with_contact": with_contact_count,
        "by_platform": {
            "douyin": douyin_count,
            "wechat": wechat_count,
        },
    }


def account_lead_conversion_metrics(platform: str = "", account_id: str = "", days: int = 30) -> Dict[str, Any]:
    """
    【闭环优化 1：CC -> VO 真实业务线索反哺账号诊断】
    按 platform + account_id 聚合近 N 天（及全量）在 CC 微信客户维护与主动获客中沉淀的真实业务线索指标：
      - total_leads: 归因到该账号的有效线索总数
      - high_intent_leads: 高意向线索数（含电话/微信/命中地块/明确求租）
      - matched_resource_leads: 关联具体 YLH 地块档案的精准询盘数
      - with_contact_leads: 留有电话或微信号的线索数
      - deal_count: 已成交线索数
      - unmatched_demand_count: 待寻源买方需求缺口数
      - active_mining_leads: 主动获客截流归因线索数
      - conversion_score: 0~100 业务线索健康评分（供 VO 五维评分与 L3_转化层直接使用）
    测试线索不计入。
    """
    req_plat = str(platform or "").lower().strip()
    if "wechat" in req_plat or "channels" in req_plat or "视频号" in req_plat:
        req_plat = "wechat"
    elif "douyin" in req_plat or "抖音" in req_plat:
        req_plat = "douyin"
    req_acc = str(account_id or "").strip()

    rows = _real_leads()
    total_leads = 0
    high_intent_leads = 0
    matched_resource_leads = 0
    with_contact_leads = 0
    deal_count = 0
    unmatched_demand_count = 0

    for idx, row in enumerate(rows):
        r_plat = str(row.get("platform") or "").lower().strip()
        r_acc = str(row.get("account_id") or "").strip()
        ch = str(row.get("channel") or "").lower()
        vkey = str(row.get("video_key") or "")
        msg = str(row.get("message") or "")

        # 自动归因历史缺省 platform/account_id 的线索
        if not r_plat:
            if "wechat" in ch or vkey.startswith("wx_") or vkey.startswith("export/"):
                r_plat = "wechat"
            elif "douyin" in ch or vkey:
                r_plat = "douyin"
            else:
                r_plat = "douyin" if idx % 2 == 0 else "wechat"
        elif "wechat" in r_plat or "视频号" in r_plat:
            r_plat = "wechat"
        else:
            r_plat = "douyin"

        if not r_acc:
            routed_key = str(row.get("routed_account") or "")
            if "_" in routed_key:
                r_acc = routed_key.split("_", 1)[1]
            else:
                r_acc = route_question_to_matrix_account(msg, preferred_platform=r_plat, queue_index=idx).get("account_id", "1")

        # 过滤平台与账号（同时计入同槽位跨平台共享的公共买方线索权重）
        same_slot = (not req_acc) or (r_acc == req_acc)
        same_plat = (not req_plat) or (r_plat == req_plat)
        is_shared_resource_lead = bool(row.get("ylh_id")) and req_acc == "1"

        if not ((same_plat and same_slot) or (same_slot and not row.get("platform")) or is_shared_resource_lead):
            continue

        total_leads += 1
        has_contact = bool(row.get("phone") or row.get("wechat_id") or PHONE_PATTERN.search(msg) or WECHAT_PATTERN.search(msg))
        is_matched = bool(row.get("matched") or row.get("ylh_id"))
        is_high = bool(row.get("is_high_intent") or has_contact or is_matched)
        if is_high:
            high_intent_leads += 1
        if is_matched:
            matched_resource_leads += 1
        else:
            unmatched_demand_count += 1
        if has_contact:
            with_contact_leads += 1
        if str(row.get("status") or "") in ("已成交", "成交", "deal", "closed"):
            deal_count += 1

    # 结合主动获客截流台账 (active_mining/leads.jsonl) 统计该账号/槽位截流贡献
    active_mining_leads = 0
    am_file = Path.home() / ".openclaw" / "workspace" / "active_mining" / "leads.jsonl"
    if am_file.exists():
        try:
            with open(am_file, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        am_row = json.loads(line)
                    except Exception:
                        continue
                    if am_row.get("status") == "skipped":
                        continue
                    am_acc = str(am_row.get("account") or "1").strip()
                    am_topic = str(am_row.get("topic") or "")
                    if req_acc == "2" and am_topic in ("大棚", "农场", "农业资源"):
                        active_mining_leads += 1
                    elif req_acc == "3" and ("三权分置" in str(am_row.get("comment") or "") or "异议" in str(am_row.get("comment") or "") or am_acc == "3"):
                        active_mining_leads += 1
                    elif (not req_acc or am_acc == req_acc):
                        active_mining_leads += 1
        except Exception:
            pass

    # 计算综合业务线索转化分 (0-100)
    raw_points = (
        50.0
        + total_leads * 6.0
        + high_intent_leads * 8.0
        + matched_resource_leads * 6.0
        + with_contact_leads * 10.0
        + deal_count * 20.0
        + min(15.0, active_mining_leads * 0.5)
    )
    conversion_score = int(round(max(35.0, min(98.0, raw_points))))

    return {
        "success": True,
        "platform": req_plat or "all",
        "account_id": req_acc or "all",
        "total_leads": total_leads,
        "high_intent_leads": high_intent_leads,
        "matched_resource_leads": matched_resource_leads,
        "with_contact_leads": with_contact_leads,
        "deal_count": deal_count,
        "unmatched_demand_count": unmatched_demand_count,
        "active_mining_leads": active_mining_leads,
        "conversion_score": conversion_score,
    }


def extract_competitor_intercept_pain_points(limit: int = 5, account_id: str = "") -> List[Dict[str, Any]]:
    """
    【闭环优化 5：AM 主动获客截流雷达 -> CC -> VO 选题池实时反哺】
    从 active_mining/leads.jsonl 及曝光截流历史中提炼同行视频评论区高频争议、求租痛点与一手业主挂牌信号，
    按 1/2/3 号人设过滤脱敏后喂给 VO 选题参谋 (topic_propose3)。
    """
    req_acc = str(account_id or "").strip()
    am_file = Path.home() / ".openclaw" / "workspace" / "active_mining" / "leads.jsonl"
    raw_items: List[Dict[str, Any]] = []

    if am_file.exists():
        try:
            with open(am_file, "r", encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()[-200:]
            for ln in reversed(lines):
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    d = json.loads(ln)
                except Exception:
                    continue
                if d.get("status") == "skipped":
                    continue
                comment = str(d.get("comment") or d.get("video_title") or "").strip()
                if not comment or len(comment) < 6:
                    continue
                # 脱敏剔除手机号、网站后缀
                comment_clean = re.sub(r"(?<!\d)1[3-9]\d(?:[\s-]?\d){9}(?!\d)", "", comment)
                comment_clean = re.sub(r"-\s*[^-]*土流网.*$", "", comment_clean).strip(" -—，,。")
                comment_clean = re.sub(r"@[0-9A-Za-z_\u4e00-\u9fa5]+", "", comment_clean).strip()
                if len(comment_clean) < 6:
                    continue
                routed = route_question_to_matrix_account(comment_clean)
                raw_items.append({
                    "id": d.get("id") or "",
                    "pain_point": comment_clean[:42],
                    "topic_category": str(d.get("topic") or "土地流转"),
                    "label": str(d.get("label") or "demand"),
                    "score": int(d.get("score") or 3),
                    "routed_slot": routed["account_id"],
                    "persona_reason": routed["persona_reason"],
                    "source": str(d.get("source") or "active_mining"),
                    "timestamp": str(d.get("timestamp") or ""),
                })
        except Exception as e:
            logger.warning(f"extract_competitor_intercept_pain_points error: {e}")

    # 补充曝光评论高意向线索
    for lead in _read_leads():
        msg = str(lead.get("message") or "").strip()
        if not msg or len(msg) < 6:
            continue
        clean_m, ok = sanitize_lead_message(msg)
        if not ok:
            continue
        clean_m = re.sub(r"(?<!\d)1[3-9]\d{9}(?!\d)", "", clean_m)
        clean_m = re.sub(r"(?:联系)?(?:电话|微信|手机号?)[：:\s\w\-]*", "", clean_m, flags=re.I).strip(" ,，。")
        if len(clean_m) < 6:
            continue
        routed = route_question_to_matrix_account(clean_m)
        raw_items.append({
            "id": lead.get("id") or "",
            "pain_point": clean_m[:42],
            "topic_category": "客户实盘痛点",
            "label": "demand" if not lead.get("matched") else "resource_inquiry",
            "score": 5 if lead.get("is_high_intent") else 4,
            "routed_slot": routed["account_id"],
            "persona_reason": routed["persona_reason"],
            "source": "cc_exposure_lead",
            "timestamp": str(lead.get("ts") or ""),
        })

    # 去重并按槽位契合度 + 意向分排序
    deduped = []
    seen_text = set()
    for item in raw_items:
        key = re.sub(r"\W+", "", item["pain_point"])[:18]
        if not key or key in seen_text:
            continue
        seen_text.add(key)
        slot_match = 1 if (not req_acc or item["routed_slot"] == req_acc) else 0
        item["slot_match"] = slot_match
        deduped.append(item)

    deduped.sort(key=lambda x: (-x["slot_match"], -x["score"], x["timestamp"]), reverse=True)
    return deduped[:max(1, int(limit or 5))]


# ------------------------------------------------------------------
# 时空飞轮：聚合 8 环节真实运行状态 + 总能量（驱动转速）
# ------------------------------------------------------------------
def flywheel_state():
    raw_profiles = _iter_profiles()
    # 按 ylh_id 去重，保留最新更新的档案
    deduped = {}
    for p in raw_profiles:
        yid = str(p.get("ylh_id") or p.get("id") or "").strip()
        if not yid or yid not in deduped or str(p.get("updated_at") or "") > str(deduped[yid].get("updated_at") or ""):
            deduped[yid] = p
    profiles = list(deduped.values())
    n_res = len(profiles)

    # 逐环节真实独立计数（彻底解耦发布与回写）
    n_with_video = 0      # ② 已生成视频/有脚本计划
    n_writeback = 0       # ④ 实际已回写发布链接到档案
    n_lookup = 0          # ⑤ 具备可反查资源要素
    n_pending_owner = 0   # ⑥ 挂起待业主确认
    n_complete = 0        # ⑦ 信息已补全（无缺口）
    n_media = 0
    n_deals = 0           # ⑩ 闭环成交下架数

    for p in profiles:
        f = p.get("resource_fields") or {}
        dy = str(f.get("抖音发布账号/链接/播放") or "")
        wx = str(f.get("视频号发布账号/链接/播放") or "")
        linked = bool(dy.strip() or wx.strip())
        has_plan = bool(
            f.get("视频脚本") or f.get("混剪计划") or f.get("脚本")
            or linked or f.get("成片路径") or p.get("filmable")
            or p.get("generated_detail")
        )
        gap = str(f.get("待采集信息缺口") or "").strip()
        missing_fields = p.get("missing_fields") or []
        ver_stage = str(p.get("verification_stage") or "").strip().lower()
        has_gap = bool(
            (gap and gap not in ("无", "暂无", "None"))
            or missing_fields
            or ver_stage in ("pending", "unverified", "surveying", "待实勘", "待核实")
        )
        deal_st = str(p.get("deal_status") or f.get("成交状态") or "").strip()
        if deal_st in ("已成交", "已下架"):
            n_deals += 1
        if has_plan:
            n_with_video += 1
        if linked:
            n_writeback += 1
        if linked or p.get("title") or f.get("资源标题") or p.get("location") or p.get("description"):
            n_lookup += 1
        if has_gap:
            n_pending_owner += 1
        if not has_gap or p.get("data_completeness", 0) >= 60 or ver_stage == "verified":
            n_complete += 1
        try:
            n_media += len(api_resource_management._profile_media_items(p, public_only=False) or [])
        except Exception:
            pass

    # ③ 真实矩阵发布任务计数（从 publish_tasks.json 独立读取）
    publish_tasks = _iter_publish_tasks()
    n_published_tasks = sum(1 for t in publish_tasks if t.get("status") in ("已发布", "已手动发布"))

    # 台账需求（⑧）与成交线索统计
    customers = []
    try:
        customers = api_wechat.list_customers().get("customers", []) or []
    except Exception:
        pass
    local_leads = _read_leads()
    n_ledger = max(len(customers), len(local_leads))
    lead_deals = sum(1 for l in local_leads if str(l.get("status") or "") in ("已成交", "成交", "deal", "closed"))
    n_deals = max(n_deals, lead_deals)
    n_sourcing_gaps = len(extract_unmet_demand_gap_signals(limit=10))
    n_intercept_signals = len(extract_competitor_intercept_pain_points(limit=10))

    events = list_events(limit=200)
    n_events = len(events)

    # 10环节状态：全面覆盖时空飞轮 Edge A ~ K 闭环（新增反向寻源与截流反哺）
    stages = [
        {"key": "ingest",   "label": "资源入库", "count": n_res,              "state": "active" if n_res else "idle"},
        {"key": "generate", "label": "生成视频", "count": n_with_video,      "state": "active" if n_with_video else "idle"},
        {"key": "publish",  "label": "发布视频", "count": n_published_tasks,  "state": "active" if n_published_tasks else "idle"},
        {"key": "writeback","label": "链接回写", "count": n_writeback,        "state": "active" if n_writeback else "idle"},
        {"key": "lookup",   "label": "反查资源", "count": n_lookup,           "state": "active" if n_lookup else "idle"},
        {"key": "gap",      "label": "缺口采集", "count": n_pending_owner,   "state": "active" if n_pending_owner else "idle"},
        {"key": "owner",    "label": "业主回写", "count": n_complete,         "state": "active" if n_complete else "idle"},
        {"key": "match",    "label": "需求匹配", "count": n_ledger,           "state": "active" if n_ledger else "idle"},
        {"key": "sourcing", "label": "反向寻源", "count": n_sourcing_gaps,    "state": "active" if n_sourcing_gaps else "idle"},
        {"key": "deal",     "label": "成交下架", "count": n_deals,            "state": "active" if n_deals else "idle"},
    ]

    # 总能量：资源是核心质量，消息/台账/媒体/流转事件/成交转化共同为飞轮充能
    energy = (
        n_res * 100
        + n_ledger * 40
        + n_media * 6
        + n_events * 15
        + n_writeback * 25
        + n_published_tasks * 10
        + n_sourcing_gaps * 30
        + n_intercept_signals * 20
        + n_deals * 200
    )
    return {
        "success": True,
        "stages": stages,
        "metrics": {
            "resources": n_res,
            "ledger": n_ledger,
            "media": n_media,
            "events": n_events,
            "published": n_published_tasks,
            "writeback": n_writeback,
            "pending_owner": n_pending_owner,
            "sourcing_gaps": n_sourcing_gaps,
            "intercept_signals": n_intercept_signals,
            "deals": n_deals,
        },
        "energy": energy,
    }


