"""产业资源事实的唯一入口与发布前事实校验。

资源档案 customer_profiles.jsonl 是地块事实的唯一来源：
- 档案没有的字段就是没有，这里不提供任何默认值（地点、面积、租金、水电路都不兜底）；
- check_text 只比对文字和档案，发现冲突就报告，由调用方决定拦截。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

PROFILE_FILE = Path.home() / ".openclaw" / "workspace" / "resource_management" / "customer_profiles.jsonl"
YLH_RE = re.compile(r"YLH[A-Z]{2}\d{6,}")
# 档案里未必出现、但模板曾写死过的地名；其余地名从全部档案地址动态提取
EXTRA_PLACES = ("成都", "青白江", "城厢镇", "绣川河", "秀川河", "双石桥", "崇州", "金堂", "新都", "彭州", "大邑", "邛崃", "双流", "新津")
NEG = r"(?:不在|不是|并非|非|没有|没通|未通|不通|无|不含|不属于|不能|禁止|严禁)"


def _load_profiles() -> List[Dict[str, Any]]:
    if not PROFILE_FILE.exists():
        return []
    rows = []
    with open(PROFILE_FILE, "r", encoding="utf-8") as f:
        for line in f:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get("ylh_id"):
                rows.append(row)
    return rows


def find_profile(ylh_id: str) -> Optional[Dict[str, Any]]:
    ylh_id = str(ylh_id or "").strip()
    return next((r for r in _load_profiles() if r.get("ylh_id") == ylh_id), None) if ylh_id else None


def resolve_ylh_id(ylh_id: str = "", video_path: str = "") -> str:
    """显式编号优先，其次从成片路径反查。查不到返回空串，绝不回退到某块默认地。"""
    explicit = str(ylh_id or "").strip()
    if explicit:
        return explicit
    found = YLH_RE.findall(str(video_path or ""))
    return found[-1] if found else ""


def public_location(address: str) -> str:
    """对外地点只到县区：四川省南充市仪陇县铜鼓乡… → 四川南充仪陇。"""
    addr = str(address or "").strip()
    if not addr:
        return ""
    m = re.match(r"^(?:(四川)省?)?([^省市]{2,6}?)市([^市区县]{1,6}?(?:区|县|市))", addr)
    if m:
        county = m.group(3)
        county = county[:-1] if len(county) > 2 else county
        return f"{m.group(1) or ''}{m.group(2)}{county}"
    m = re.match(r"^(?:(四川)省?)?([^省市]{2,6}?)(?:市|地区)", addr)
    if m:
        return f"{m.group(1) or ''}{m.group(2)}"
    return ""


def _first_number(text: Any) -> Optional[float]:
    m = re.search(r"\d+(?:\.\d+)?", str(text or ""))
    return float(m.group()) if m else None


def get_land_facts(ylh_id: str) -> Optional[Dict[str, Any]]:
    """把档案整理成生成和校验共用的结构。缺失字段一律为空串。"""
    prof = find_profile(ylh_id)
    if not prof:
        return None
    rf = prof.get("resource_fields") or {}
    get = lambda *keys: next((str(rf[k]).strip() for k in keys if str(rf.get(k) or "").strip()), "")
    address = str(prof.get("address") or get("地块详细地址", "address"))
    area = str(prof.get("area") or get("area")).strip()
    return {
        "ylh_id": prof["ylh_id"],
        "address": address,
        "location": public_location(address),
        "area": area,
        "rent": get("土地租金", "租金（元/年/亩）") or str(prof.get("price") or "").strip(),
        "transfer_fee": get("转让费（万元）"),
        "payment": get("付款方式"),
        "water": get("水源保障", "排灌情况"),
        "power": get("电力保障"),
        "road": get("通行条件", "道路情况", "交通路网"),
        "crop_now": get("地上作物现状"),
        "restriction": get("重大产业限制"),
        "owner": str(prof.get("customer_name") or "").strip(),
        "title": str(prof.get("title") or "").strip(),
        "profile_text": json.dumps(rf, ensure_ascii=False) + str(prof.get("detail_text") or "") + str(prof.get("intent") or ""),
    }


def _places_of_other_lands(facts: Optional[Dict[str, Any]]) -> List[str]:
    own = (facts or {}).get("address", "")
    names = set(EXTRA_PLACES)
    for row in _load_profiles():
        # 只取地址开头的市、县区两级，避免把“核心区”这类词当成地名
        addr = re.sub(r"^四川省?", "", str(row.get("address") or ""))
        m = re.match(r"^([一-龥]{2,4}?)(?:市|地区)(?:([一-龥]{2,4}?)(?:市|区|县))?", addr)
        if m:
            names.update(n for n in m.groups() if n)
    return sorted((n for n in names if n not in own), key=len, reverse=True)


def _positive(text: str, pattern: str) -> List[str]:
    """命中且前面没有否定词的片段。“不在成都周边”“未通三相电”“也不是净地”都不算主张。"""
    hits = []
    for m in re.finditer(pattern, text):
        before = text[max(0, m.start() - 8):m.start()]
        before = re.split(r"[，。；！？,;!?\n]", before)[-1]
        if not re.search(NEG, before):
            hits.append(m.group())
    return hits


def check_text(text: str, ylh_id: str = "", content_kind: str = "") -> List[str]:
    """返回文字与档案的冲突清单，空列表表示通过。"""
    text = re.sub(r"#\S+", "", str(text or ""))  # 话题标签不算事实主张
    if not text.strip():
        return []
    ylh_id = str(ylh_id or "").strip()
    facts = get_land_facts(ylh_id) if ylh_id else None
    out: List[str] = []

    if ylh_id and not facts:
        return [f"资源编号 {ylh_id} 在档案中不存在"]
    if not facts:
        if str(content_kind or "") == "knowledge":
            return []
        hits = _positive(text, r"\d+(?:\.\d+)?\s*亩(?![/／])|净地(?!租)|配套全齐|水电路全通")
        return [f"没有资源编号，不能写具体地块事实：{'、'.join(dict.fromkeys(hits))}"] if hits else []

    for other in YLH_RE.findall(text):
        if other != facts["ylh_id"]:
            out.append(f"出现其他资源编号：{other}")
    for name in _places_of_other_lands(facts):
        if _positive(text, re.escape(name)):
            out.append(f"地点“{name}”不属于本地块（档案：{facts['location'] or facts['address']}）")

    if re.search(r"(?<!\d)1[3-9]\d{9}(?!\d)", text):
        out.append("公开文字里出现手机号")

    # 档案任一字段写到的亩数都算有据（如新津 27.16 亩整盘、11.9 亩分割）
    known_text = " ".join((facts["area"], facts["rent"], facts["title"], facts["address"], facts["profile_text"]))
    known_areas = {float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*亩", known_text)}
    if known_areas:
        for raw in re.findall(r"(?<![每\d.])(\d+(?:\.\d+)?)\s*亩(?![/／])", text):
            if float(raw) > 1 and float(raw) not in known_areas:
                out.append(f"面积“{raw}亩”档案里没有（档案：{facts['area']}）")

    known_rents = {float(x) for x in re.findall(r"\d+(?:\.\d+)?", facts["rent"] + " " + " ".join(re.findall(r"\d+(?:\.\d+)?\s*元", facts["profile_text"])))}
    if known_rents:
        for raw in re.findall(r"(\d{3,4})\s*元/亩/年", text):
            if float(raw) not in known_rents:
                out.append(f"租金“{raw}元/亩/年”档案里没有（档案：{facts['rent']}）")

    own_surname = facts["owner"][:1]
    others = {str(r.get("customer_name") or "")[:1] for r in _load_profiles()} - {own_surname, ""}
    for surname in others:
        for hit in re.findall(rf"{surname}(?:哥|总|姐|叔|老板)", text):
            out.append(f"称呼“{hit}”不是本地块业主")

    crop = facts["crop_now"]
    if crop and not re.search(r"净地|已收割|无作物|空地", crop):
        for hit in _positive(text, r"净地(?!租)|打谷|打完谷子|收割完|免清表"):
            out.append(f"“{hit}”与地上现状冲突（档案：{crop}）")

    power = facts["power"]
    if re.search(r"未通三相|无三相|没有三相|未通动力", power) or re.search(r"未通三相|无三相电", facts["profile_text"]):
        for hit in _positive(text, r"三相(?:动力)?电?|动力电|水电路配套全齐|水电路全通|水电路配套"):
            out.append(f"“{hit}”与电力现状冲突（档案：{power}）")

    if re.search(r"架泵|提灌", facts["water"] + facts["profile_text"]) and not re.search(r"自流", facts["water"]):
        for hit in _positive(text, r"自流"):
            out.append(f"“{hit}”与水源现状冲突（档案：{facts['water']}）")

    if "挂车" in facts["road"] and "无法" in facts["road"]:
        for hit in _positive(text, r"挂车[^，。；！？]{0,6}(?:直达|可进|通达|进出)"):
            out.append(f"“{hit}”与通行条件冲突（档案：{facts['road']}）")

    if re.search(r"限定|严禁|禁止", facts["restriction"]):
        for hit in _positive(text, r"粮油轮作|高附加值设施农业|草莓|大棚蔬菜|特色果蔬"):
            out.append(f"“{hit}”与用途限制冲突（档案：{facts['restriction']}）")

    # 求租需求不是可出租的地块
    if "XQ" in facts["ylh_id"]:
        for hit in _positive(text, r"挂牌|招租|出租|转让|业主|直签"):
            out.append(f"“{hit}”：这是求租需求，不是出租地块")

    # 模板惯用的笼统断言：档案没写依据就不能说
    known = facts["road"] + facts["profile_text"]
    if not re.search(r"大货车|大车|货车|挂车", known):
        for hit in _positive(text, r"大货车|大车直|货车直"):
            out.append(f"“{hit}”档案没有通行依据")
    if not (facts["water"] and facts["power"] and facts["road"]):
        for hit in _positive(text, r"配套齐全|配套完善|水电路全|配套全齐"):
            out.append(f"“{hit}”档案的水电路信息不全")
    for hit in _positive(text, r"无隐性障碍|无隐形高额|进场就能开工|接手(?:就能|即可|即)(?:立即)?(?:开工|投产|运营)|立即投产"):
        out.append(f"“{hit}”没有依据")

    # 档案没有实地核验记录时，不得宣称系统方做过实测
    if not re.search(r"实勘完成|实地核验完成|已实勘", facts["profile_text"]):
        for hit in _positive(text, r"我们实地核验|我们已实地|实地核验了"):
            out.append(f"“{hit}”无实地核验记录")

    return list(dict.fromkeys(out))


SPEC_TEXT_FIELDS = ("title", "copywriting", "description", "first_comment", "top_pill", "hook_line1", "hook_line2",
                    "card_title", "card_rows", "cta_badge_line1", "cta_badge_line2", "clauses", "shot2_badges")


def check_specs(specs: List[Dict[str, Any]], ylh_id: str) -> List[str]:
    """成片规格逐条校验，返回“第N条·字段：冲突”。"""
    out: List[str] = []
    for idx, spec in enumerate(specs or [], start=1):
        for field in SPEC_TEXT_FIELDS:
            value = spec.get(field)
            if not value:
                continue
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
            for v in check_text(text, ylh_id):
                out.append(f"第{idx}条·{field}：{v}")
    return list(dict.fromkeys(out))


def clip_fact(text: str, limit: int = 40) -> str:
    """档案字段压成一句可公开的话：去括号备注（里面常有业主原话），超长在标点处截断。"""
    s = re.sub(r"[（(][^）)]*[）)]", "", str(text or "")).strip(" ，,。；;")
    if len(s) <= limit:
        return s
    head = s[:limit]
    cut = max(head.rfind(c) for c in "，,；;。")
    return head[:cut] if cut >= 8 else head
