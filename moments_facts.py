#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""朋友圈九宫格的事实依据。

规则：九宫格卡片和配套文案里的每一句具体说法，都必须能在档案里找到出处。
- build_facts(profile)：从档案整理出可以对外说的事实（去掉电话、身份证、详细地址、
  带看风控、内部复盘、平台发布记录等内部信息）。
- pick(facts, keys)：按主题取事实，没有就返回空，由调用方写“请私聊核实”，绝不补编。
- check_copy(text, facts)：核对文案——出现的数字必须在档案里有；“合规、补贴、回本、
  高速、实勘”等敏感说法，档案里没有就不准出现。
"""
import json
import re

# 不能对外的字段（按关键词匹配字段名）
PRIVATE_KEY_WORDS = (
    "电话", "联系", "微信", "身份证", "手机", "详细地址", "精准地标", "带看", "风控",
    "复盘", "矩阵", "抖音", "视频号", "待采集", "签约合同凭证", "佣金", "居间", "挂牌",
)
PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
ID_RE = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")

# 档案里没有就不准写的说法
GUARDED_TERMS = (
    "基本农田", "非粮", "非农", "合规", "红线", "图斑", "村民代表", "签字", "盖章", "备案",
    "补贴", "回本", "产值", "利润", "收益", "高速", "地铁", "国道", "变压器", "5G",
    "实勘", "勘测", "测距", "水质", "航拍", "律师", "法律顾问", "纠纷", "抵押", "债务",
    "稀缺", "唯一", "保底", "收购", "景区", "4A", "红本", "产权证", "不动产", "老支书", "村委",
    "两委", "履约", "三相", "380", "动力电", "水井", "冷库", "大棚", "温室", "鱼塘",
)

INTERNAL_CLAUSE_WORDS = ("对外统称", "对外要说", "对外口径", "跳单", "居间", "佣金", "保护期", "内部", "前台")
# “张总负责”“明总自购”这类人名称呼 → 业主（不碰“总价、总部、总规划”）
NAME_TITLE_RE = re.compile(r"[\u4e00-\u9fa5]总(?=[负自原亲说确电带接的，,。、（(\s]|$)")

# ---- 位置只公开到镇（乡、街道）一级 ----
# 从档案的完整地址、“地块详细地址”“精准地标”里取出镇以下的地名（村、组、社区、湾、路、桥、
# 庙、山、溪、景区名、农庄名等），在标题、描述、字段、档案说明里统一去掉。
_PLACE_SOURCE_KEYS = ("详细地址", "精准地标", "地标", "门牌")
_PLACE_TOKEN_RE = re.compile(
    r"[\u4e00-\u9fa5A-Za-z\d]+?(?:社区|村|组|社|湾|路|街|巷|桥|庙|寺|山|溪|沟|坝|堰|塘|景区|旅游区|农庄|庄园|山庄|香都|小区|苑)")
_GENERIC_SUFFIX = ("文化旅游区", "旅游区", "景区", "农庄", "庄园", "山庄")
_GENERIC_WORDS = {"文化", "必经之路", "必经之", "之路", "核心", "核心区", "道路", "马路", "公路", "水泥路", "机耕路",
                  "田间机耕路", "景区", "旅游区", "文化旅游区", "农庄", "庄园", "山庄", "沿河", "河湾", "鱼塘", "水塘", "山", "路", "村", "社区", "原", "旁", "级"}
_ADMIN_RE = re.compile(r"^.*?(?:镇|乡|街道)")
_VILLAGE_GROUP_RE = re.compile(r"[\u4e00-\u9fa5]{2}村[\d一二三四五六七八九十]+组|[\d一二三四五六七八九十]+组[\u4e00-\u9fa5]{0,3}(?:号|院)")
_HOUSE_NO_RE = re.compile(r"\d+号(?:院|楼)?")


def _below_town(addr):
    """完整地址里镇（乡、街道）后面的部分；没有镇级就去掉省市县前缀。"""
    s = str(addr or "").strip()
    if not s:
        return ""
    m = _ADMIN_RE.match(s)
    if m:
        return s[m.end():]
    return re.sub(r"^.*?(?:省|自治区)?.*?(?:市|州|盟)?.*?(?:县|区|市)", "", s, count=1) or s


def sub_town_places(profile):
    """返回这份档案里镇以下的地名，长的在前。"""
    p = profile or {}
    sources = [_below_town(p.get("address"))]
    for k, v in (p.get("resource_fields") or {}).items():
        if any(w in str(k) for w in _PLACE_SOURCE_KEYS):
            sources.append(_below_town(v))
    names = set()
    for src in sources:
        for piece in re.split(r"[（）()，,、·\s;；/]+", src):
            piece = re.sub(r"^(?:原|\d+A级?|[A-Z]\d*级?)", "", piece)
            for tok in _PLACE_TOKEN_RE.findall(piece):
                tok = re.sub(r"^(?:\d+A级?|级|原|旁|侧)", "", tok)
                for suf in _GENERIC_SUFFIX:
                    if tok.endswith(suf) and len(tok) > len(suf):
                        tok = tok[: -len(suf)]
                        break
                if len(tok) < 2 or tok in _GENERIC_WORDS:
                    continue
                if re.fullmatch(r"[\d一二三四五六七八九十]+[组社]", tok):
                    continue  # 光“8组”不单独去，免得误伤“6组大棚”；“岷江村6组”整体会被去掉
                names.add(tok)
            # “岷江村6组”“秀川河社区8组”这类组合整体也去掉
            for tok in re.findall(r"[\u4e00-\u9fa5]{2,6}(?:村|社区)[\d一二三四五六七八九十]+组", piece):
                names.add(tok)
    return sorted(names, key=len, reverse=True)


def _place_patterns(names):
    pats = []
    for n in names:
        if len(n) >= 4:  # 四字以上允许首字不同（档案里“五彩香都/武彩香都”混写）
            pats.append("[\u4e00-\u9fa5]?" + re.escape(n[1:]) if not n[0].isdigit() else re.escape(n))
        else:
            pats.append(re.escape(n))
    return re.compile("|".join(pats)) if pats else None


def strip_places(text, place_re):
    """去掉镇以下地名，并收拾去掉后留下的空括号、悬空的“旁/侧”。"""
    s = str(text or "")
    if not s:
        return s
    if place_re is not None:
        s = place_re.sub("", s)
    s = _VILLAGE_GROUP_RE.sub("", s)
    s = re.sub(r"(?<=[（(·、，,\s])(?:旁|侧|边)(?=[）)·、，,\s]|$)", "", s)
    s = re.sub(r"^(?:旁|侧)(?=[·、，,])", "", s)
    s = re.sub(r"[（(][\s·、，,]*[）)]", "", s)
    s = re.sub(r"([（(])[·、，,\s]+", r"\1", s)
    s = re.sub(r"[·、，,\s]+([）)])", r"\1", s)
    s = re.sub(r"·{2,}", "·", s)
    s = re.sub(r"[“\"][”\"]", "", s)
    return s.strip(" ·，,、")


TRANSFER_FEE_UNIT = "万元"  # 小程序“转让费（最低/最高）”字段单位


def _clean(v):
    if v is None:
        return ""
    s = str(v).strip()
    if s.lower() in ("none", "null", "undefined", ""):
        return ""
    s = PHONE_RE.sub("", s)
    s = ID_RE.sub("", s)
    s = re.sub(r"[（(][^（()）]*原话[^（()）]*[）)]", "", s)  # 去掉“某总原话确认”这类内部备注
    # 带内部口径的分句整句去掉
    parts = re.split(r"(?<=[。；;！!\n])", s)
    s = "".join(x for x in parts if not any(w in x for w in INTERNAL_CLAUSE_WORDS))
    s = NAME_TITLE_RE.sub("业主", s)
    return s.strip(" ，,；;")


def _is_private(key):
    return any(w in key for w in PRIVATE_KEY_WORDS)


def build_facts(profile, town_address=""):
    """返回 {"core": {...}, "fields": {...}, "detail": str, "text": 全部事实拼成的文本}。"""
    p = profile or {}
    core = {}
    places = sub_town_places(p)
    place_re = _place_patterns(places)

    def scrub(value):
        return strip_places(_clean(value), place_re)

    def put(name, value):
        v = _clean(value) if name == "区位" else scrub(value)
        if v:
            core[name] = v

    put("标题", p.get("title"))
    put("编号", p.get("ylh_id"))
    put("面积", p.get("area"))
    put("报价", p.get("price"))
    put("区位", town_address)
    put("资源类别", p.get("category_label"))
    put("交易方式", p.get("transaction_method"))
    put("租期至", p.get("validUntil") or p.get("endYear"))
    put("业主描述", p.get("intent"))

    fields = {}
    for k, v in (p.get("resource_fields") or {}).items():
        k = NAME_TITLE_RE.sub("业主", str(k).strip())
        if not k or _is_private(k) or k in ("startYear", "endYear", "validUntil"):
            continue
        val = scrub(v)
        if not val:
            continue
        fields[k] = val

    # 转让费、土地租金带上单位（小程序字段只存数字）
    lo, hi = fields.pop("转让费（最低）", ""), fields.pop("转让费（最高）", "")
    wan = fields.pop("转让费（万元）", "")
    if wan:
        fields["转让费"] = wan if not re.fullmatch(r"[\d.]+", wan) else f"{wan}万元"
        lo = hi = ""
    if lo or hi:
        fee = lo if (lo == hi or not hi) else (hi if not lo else f"{lo}~{hi}")
        fields["转让费"] = f"{fee}{TRANSFER_FEE_UNIT}"
    if "土地租金" in fields and re.fullmatch(r"[\d.]+", fields["土地租金"]):
        fields["土地租金"] = f"{fields['土地租金']}元/亩/年"

    detail = scrub(p.get("generated_detail"))
    detail = PHONE_RE.sub("", detail)

    parts = [f"{k}：{v}" for k, v in core.items()] + [f"{k}：{v}" for k, v in fields.items()]
    if detail:
        parts.append(f"档案说明：{detail}")
    return {"core": core, "fields": fields, "detail": detail, "text": "\n".join(parts),
            "hidden_places": places, "_place_re": place_re}


def pick(facts, keys, limit=2):
    """按关键词顺序找字段（字段名包含关键词即可），返回 [(字段名, 值)]，不重复。"""
    out, seen = [], set()
    pools = list(facts["core"].items()) + list(facts["fields"].items())
    for kw in keys:
        for k, v in pools:
            if k in seen or v in seen:
                continue
            if kw in k:
                seen.add(k)
                seen.add(v)
                out.append((k, v))
                if len(out) >= limit:
                    return out
    return out


def clip(text, n):
    """截到 n 字以内，不把数字截成半截。"""
    if len(text) <= n:
        return text
    cut = text[:n]
    if text[n:n + 1].isdigit() or text[n:n + 1] == ".":
        cut = re.sub(r"[\d.]+$", "", cut)
    return cut.rstrip("，,、；;（(") + "…"


def numbers_in(text):
    return set(re.findall(r"\d+(?:\.\d+)?", text or ""))


def check_copy(text, facts):
    """返回违规清单；空列表表示通过。"""
    problems = []
    src = facts["text"]
    src_nums = numbers_in(src) | {"9"}  # “9张图”是九宫格本身
    for n in sorted(numbers_in(text)):
        if n not in src_nums:
            problems.append(f"数字“{n}”档案里没有")
    for term in GUARDED_TERMS:
        if term in text and term not in src:
            problems.append(f"“{term}”档案里没有依据")
    if PHONE_RE.search(text):
        problems.append("出现了手机号")
    place_re = facts.get("_place_re")
    hits = set(place_re.findall(text)) if place_re is not None else set()
    hits |= set(_VILLAGE_GROUP_RE.findall(text))
    for h in sorted(hits):
        problems.append(f"写了镇以下的地名“{h}”，位置只能写到“{facts['core'].get('区位', '镇')}”")
    return problems


def facts_json(facts):
    data = dict(facts["core"])
    data.update(facts["fields"])
    if facts["detail"]:
        data["档案说明"] = facts["detail"]
    return json.dumps(data, ensure_ascii=False, indent=1)
