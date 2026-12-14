#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""微信小程序 ⇄ 产业资源档案 双向同步模块。

作用：
- 把小程序 CloudBase 里客户填写并审核通过的商机记录（lands / demand_info）
  转换成本地 `customer_profiles.jsonl` 的 profile 结构，写入 / 合并到产业资源档案；
- 把本地档案在"资源收集程度"里补录的字段反向刷回小程序 CloudBase，
  实现"客户前台填报 → 中台补全 → 小程序展示更新"闭环。

两个方向共用同一张字段映射表 `FIELD_MAP`。本文件不直接触碰 CloudBase，
读写全部委托给 `api_wechat`（`api_wechat` 又通过 `tcb_db_bridge.js` 调用 SDK）。

对外只暴露少量函数：
- `pull_from_miniprogram(customer_id)`
- `pull_pending_from_miniprogram()`
- `push_to_miniprogram(profile_id)`
- `link_profile_to_miniprogram(profile_id, customer_id)`
- `map_miniprogram_to_profile_data(raw_customer)`
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

import api_resource_management as arm


# --------- 字段映射与类型判别 ----------

# 小程序 landType/category 是自由文本，本地 profile.category 是六选一枚举。
# 关键词表沿用 `api_resource_management._fallback_parse` 的语义，保持一致。
CATEGORY_KEYWORDS = {
    "facility": ["农业设施", "大棚", "温室", "冷库", "圈舍", "设施", "苗圃"],
    "farm": ["田园农场", "农场", "田园", "庄园", "农旅", "采摘", "农家乐"],
    "farmhouse": ["农房", "宅基地", "院子", "民宿"],
    "water": ["水域", "鱼塘", "水库", "养殖塘", "虾塘", "池塘"],
    "land": ["场地", "土地", "地块", "耕地", "流转", "承包", "出租地"],
}


def _infer_category(land_type: str, description: str = "", requirement: bool = False) -> str:
    """把小程序自由文本 landType 判成 land/water/farmhouse/farm/facility/demand。

    如果调用方明确告诉这是需求侧（is_requirement=True，即 demand_info 集合的记录），
    直接返回 demand —— 否则会因为需求描述里出现"土地/水域/大棚"等词而被误分到资源侧。
    """
    if requirement:
        return "demand"
    lt = str(land_type or "")
    for key in ("facility", "farm", "farmhouse", "water", "land"):
        if any(kw in lt for kw in CATEGORY_KEYWORDS[key]):
            return key
    text = f"{lt} {description or ''}"
    for key, kws in CATEGORY_KEYWORDS.items():
        if any(kw in text for kw in kws):
            return key
    return "land"


# 常用的面积单位（把 landArea 数字回填成带单位的字符串时用）
_AREA_UNIT_KEYWORDS = ["亩", "公顷", "平方米", "㎡", "平米"]


def _area_number_to_text(value) -> str:
    """把小程序里的数值面积（float）转成本地 `area` 字段的字符串形式（带单位）。"""
    try:
        num = float(value)
    except (TypeError, ValueError):
        return ""
    if num <= 0:
        return ""
    # 整数就不带小数点，浮点保留 2 位
    if abs(num - round(num)) < 1e-6:
        return f"{int(round(num))}亩"
    return f"{num:.2f}亩"


def _area_text_to_number(value) -> float:
    """从本地 `area` 字符串中抠出数字，用于回写小程序的 landArea 数值字段。"""
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return 0.0
    match = re.search(r"(\d+(?:\.\d+)?)", text)
    if not match:
        return 0.0
    try:
        num = float(match.group(1))
    except ValueError:
        return 0.0
    # 单位换算：公顷 -> 亩（1 公顷 = 15 亩），平方米 -> 亩（1 亩 ≈ 666.67 m²）
    if "公顷" in text:
        num *= 15.0
    elif any(kw in text for kw in ["平方米", "㎡", "平米"]):
        num = round(num / 666.67, 2)
    return round(num, 2)


# 字段映射表：从小程序 raw customer 到本地 profile。
# key = 本地 profile 字段名；value = 小程序原文里的候选来源字段列表（优先取第一个非空）。
# 这里的 raw 名称必须对齐 tcb_db_bridge.js `mapToFrontend` 之后的**前端字段名**，
# 因为 `api_wechat.list_customers_raw / get_customer_raw` 已经走过一次 mapToFrontend，
# 输出的是 `{id, name, phone, wechat, landLocation, landArea, landType, description, ...}`。
# =====================================================================
# 六大类字段映射表：小程序 CloudBase 原始字段 ⇄ 本地 profile.resource_fields
# ---------------------------------------------------------------------
# 数据来源：ylhnyxx-develop01161356/cloudfunctions/submitInfo/index.js
#          与 submitDemand/index.js 实际写入 lands / demand_info 的字段。
# 每条映射的形式：
#   "小程序字段名(英文)": ("中文字段名", "value_type")
#   value_type 取值：
#     - "single"  : 单选或纯文本
#     - "multi"   : 多选（CloudBase 里是数组，本地统一用 "、" 拼字符串）
#     - "number"  : 数字（本地存字符串带单位或纯数字）
#     - "text"    : 自由文本
# 本地字段名严格对齐 web/static/js/tabs/resource_management.js 里
# `RESOURCE_CATEGORY_OPTION_HINTS` 提供的字段名，这样"资源收集程度"卡片会
# 自动识别、渲染、并折算完整度百分比。
# =====================================================================

MP_FIELD_MAP_COMMON = {
    "industryType": ("产业类型", "multi"),
    "industryUsage": ("产业用途", "multi"),
    "transferEntity": ("流转主体", "single"),
    "transactionType": ("流转方式", "single"),
    "transferType": ("流转方式", "single"),  # 冗余字段兜底
    # 价格三档：对齐 submitInfo 云函数字段（PUBLISH-FORM-FIELDS-GUIDE L256-259）
    # price 走独立的 _build_price_text_from_raw / push 拆单位逻辑，不进这个映射表
    "minTransferFee": ("转让费（最低）", "number"),
    "maxTransferFee": ("转让费（最高）", "number"),
    "landRent": ("土地租金", "number"),
    "startYear": ("权证起始年月", "single"),
    "endYear": ("权证终止年月", "single"),
    "validUntil": ("信息有效期限", "single"),
}

MP_FIELD_MAP_LAND = {
    **MP_FIELD_MAP_COMMON,
    "soilType": ("土质类型", "single"),
    "landShape": ("地块形状", "single"),
    "landLevel": ("平整度", "single"),
    "soilFertility": ("土质肥力", "single"),
    "ownershipStatus": ("权属情况", "single"),
    "roadCondition": ("道路情况", "single"),
    "mainRoadDistance": ("主干道距离", "single"),
    "accessCondition": ("通行条件", "single"),
    "waterSupply": ("水源保障", "multi"),
    "powerSupply": ("电力保障", "multi"),
    "supportingFacilities": ("配套设施", "multi"),
    "irrigation": ("排灌情况", "multi"),
    "managementFacility": ("管理设施", "multi"),
    "environmentCondition": ("环境条件", "text"),
    "currentUsageStatus": ("当前使用状态", "single"),
    "marketAdvantage": ("市场优势", "multi"),
    "transportAdvantage": ("交通优势", "multi"),
    "landDistribution": ("地块分布", "multi"),
    "terrainFeature": ("地形特点", "multi"),
    "policySupport": ("政策支持", "multi"),
}

MP_FIELD_MAP_WATER = {
    **MP_FIELD_MAP_COMMON,
    "waterType": ("水域类型", "single"),
    "waterSource": ("水源来源", "multi"),
    "pondCount": ("鱼塘/池塘个数", "number"),
    "averagePondArea": ("平均每个鱼塘面积", "number"),
    "waterDepth": ("平均水深", "number"),
    "waterInfrastructure": ("基础设施", "multi"),
    "waterFacilities": ("配套设施", "multi"),
    "waterSuitableUse": ("适合用途", "multi"),
    "waterOperationStatus": ("当前经营状况", "single"),
    "waterCurrentUse": ("当前用途", "single"),
    "waterLandArea": ("周边可利用土地面积", "single"),
    "waterFeedAllowed": ("是否允许投喂饲料", "single"),
    "waterLicense": ("是否有养殖许可证", "single"),
}

MP_FIELD_MAP_FARMHOUSE = {
    **MP_FIELD_MAP_COMMON,
    # 中文名对齐前端 RESOURCE_CATEGORY_FIELDS.farmhouse（web/static/js/tabs/resource_management.js L282-303）
    "farmhouseOwnership": ("权属情况", "single"),
    "farmhouseStructure": ("房屋结构", "single"),
    "farmhouseFloors": ("房屋层数", "single"),
    "farmhouseBuildYear": ("建造年代", "single"),
    "farmhouseRooms": ("房间数量", "single"),
    "farmhouseOrientation": ("房屋朝向", "single"),
    "farmhouseDecoration": ("装修情况", "single"),
    "farmhouseRenovation": ("是否可改建", "single"),
    "farmhouseLayout": ("户型布局", "text"),
    "farmhouseBuildingArea": ("建筑面积", "number"),
    "farmhouseYardArea": ("院落面积", "number"),
    "cultivableLandArea": ("可种土地面积", "number"),
    "fishPondArea": ("可用鱼塘面积", "number"),
    "farmhouseTypes": ("房屋类型", "multi"),
    "farmhouseFurniture": ("家具家电", "multi"),
    "farmhouseFacilities": ("配套设施", "multi"),
    "farmhouseUsage": ("用途限制", "multi"),
    "farmhouseStatus": ("房屋现状", "multi"),
    "farmhouseEnvironment": ("环境特点", "multi"),
    "farmhouseSurrounding": ("周边设施", "multi"),
}

MP_FIELD_MAP_FARM = {
    **MP_FIELD_MAP_COMMON,
    # 中文名对齐前端 RESOURCE_CATEGORY_FIELDS.farm（L304-321）
    "farmOwnership": ("权属情况", "single"),
    "farmPlan": ("整体规划", "single"),
    "farmAccessCondition": ("通行条件", "single"),
    "farmPlantingArea": ("种植区面积", "number"),
    "farmEntertainmentArea": ("娱乐区面积", "number"),
    "farmBuildingArea": ("建筑区面积", "number"),
    "farmBusiness": ("现有业态", "multi"),
    "farmLandType": ("土地类型", "multi"),
    "farmWaterSupply": ("水源保障", "multi"),
    "farmPowerSupply": ("电力保障", "multi"),
    "farmFacilities": ("设施设备", "multi"),
    "farmSupport": ("农场配套", "multi"),
    "farmCustomers": ("客户群体", "multi"),
    "farmPurpose": ("目标用途", "multi"),
    "farmOperationStatus": ("目前经营状况", "multi"),
    "farmTransferContent": ("转让内容", "multi"),
}

MP_FIELD_MAP_FACILITY = {
    **MP_FIELD_MAP_COMMON,
    # 中文名对齐前端 RESOURCE_CATEGORY_FIELDS.facility（L322-350）
    "facilitySubType": ("设施类型", "single"),
    "actualArea": ("设施面积", "number"),
    "actualAreaUnit": ("设施面积单位", "single"),
    "accessCondition": ("通行条件", "single"),
    "currentUsageStatus": ("当前使用状态", "single"),
    "renovationStatus": ("可改造性", "single"),
    "environmentCondition": ("环境条件", "text"),
    "waterSupply": ("水源保障", "multi"),
    "powerSupply": ("电力保障", "multi"),
    "supportingFacilities": ("配套设施", "multi"),
    "suitableIndustryTypes": ("适合产业类型", "multi"),
    # 温室专项
    "greenhouseType": ("温室/大棚类型", "single"),
    "greenhouseFrameMaterial": ("温室/大棚骨架材料", "single"),
    "greenhouseCoverMaterial": ("温室/大棚覆盖材料", "single"),
    "greenhouseTopHeight": ("温室/大棚顶高", "number"),
    "greenhouseShoulderHeight": ("温室/大棚肩高", "number"),
    "greenhouseSpan": ("温室/大棚跨度", "number"),
    "greenhouseCount": ("温室/大棚个数", "number"),
    "greenhouseUsedYears": ("温室/大棚已使用年限", "number"),
    "greenhousePastCrops": ("温室/大棚既往种植作物", "text"),
    "greenhouseConfigurations": ("温室/大棚配置", "multi"),
    "greenhouseSuitableCrops": ("温室/大棚适合种植类型", "multi"),
    # 冷库专项
    "coldStorageType": ("冷库类型", "single"),
    "coldStorageCapacity": ("冷库容量", "number"),
    "coldStorageCapacityUnit": ("冷库容量单位", "single"),
    "coldStorageMinTemp": ("冷库最低温度", "number"),
    "coldStorageMaxTemp": ("冷库最高温度", "number"),
    "coldStorageCoolingMethod": ("冷库制冷方式", "multi"),
    # 养殖场专项
    "farmStandardSheds": ("标准化圈舍数量", "number"),
    "farmCapacity": ("可一次养殖数量", "number"),
    "farmCapacityUnit": ("可一次养殖数量单位", "single"),
    "farmAutomationLevel": ("自动化水平", "multi"),
    "equipmentList": ("设备清单", "text"),
}

MP_FIELD_MAP_DEMAND = {
    # 中文名对齐前端 RESOURCE_CATEGORY_FIELDS.demand（L351-366）
    "demandTitle": ("需求主题", "single"),
    "demandType": ("需求资源类型", "single"),
    "region": ("期望区域", "text"),
    "area": ("需求面积", "number"),
    "areaUnit": ("需求面积单位", "single"),
    "useYears": ("需使用年限", "number"),
    "landType": ("需土地类型", "multi"),
    "planUse": ("计划用途", "multi"),
    "facilityReq": ("设施要求", "multi"),
    "facilityReqOther": ("设施要求其他", "text"),
    "envReq": ("环境条件要求", "text"),
    "policyReq": ("政策/环保要求", "multi"),
    "coopMode": ("合作模式", "multi"),
    "urgency": ("紧急程度", "single"),
    # 预算范围小程序端可能存 budget 或直接空；这里同时挂两个 key，便于兼容
    "budget": ("预算范围", "text"),
}

MP_FIELD_MAP_BY_CATEGORY = {
    "land": MP_FIELD_MAP_LAND,
    "water": MP_FIELD_MAP_WATER,
    "farmhouse": MP_FIELD_MAP_FARMHOUSE,
    "farm": MP_FIELD_MAP_FARM,
    "facility": MP_FIELD_MAP_FACILITY,
    "demand": MP_FIELD_MAP_DEMAND,
}


def _flatten_multi(value) -> str:
    """把小程序里的多选数组统一转成本地字符串（用中文顿号连接）。"""
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        parts = [str(v).strip() for v in value if str(v or "").strip()]
        return "、".join(parts)
    return str(value).strip()


def _stringify_number(value, unit: str = "") -> str:
    """把小程序里存的数字（可能是字符串）标准化，并可选附加单位。"""
    if value in (None, ""):
        return ""
    try:
        num = float(value)
    except (TypeError, ValueError):
        return str(value).strip()
    if num <= 0:
        return ""
    if abs(num - round(num)) < 1e-6:
        text = str(int(round(num)))
    else:
        text = f"{num:.2f}".rstrip("0").rstrip(".")
    return f"{text}{unit}" if unit else text


def _resource_fields_from_raw(raw: dict, category: str) -> dict:
    """按当前 category 的字段映射表，把小程序 raw 里的字段转换到本地 resource_fields。"""
    field_map = MP_FIELD_MAP_BY_CATEGORY.get(category, {})
    out = {}
    for mp_key, (cn_name, value_type) in field_map.items():
        value = raw.get(mp_key)
        if value in (None, "", [], {}):
            continue
        if value_type == "multi":
            text = _flatten_multi(value)
        elif value_type == "number":
            text = _stringify_number(value)
        else:
            text = _flatten_multi(value) if isinstance(value, (list, tuple)) else str(value).strip()
        if not text:
            continue
        # 同一本地字段名可能被多个 mp_key 命中（比如 water 里的 accessCondition 与 farmAccessCondition
        # 都映射到"通行条件"），后来者不覆盖已有值
        if not out.get(cn_name):
            out[cn_name] = text
    return out


def _build_address_from_raw(raw: dict) -> str:
    """拼装完整地址：优先用 fullAddress / address / location，否则四级地址拼接。"""
    for key in ("fullAddress", "address", "location"):
        if raw.get(key):
            return str(raw[key]).strip()
    parts = []
    for key in ("province", "city", "district", "town", "street", "detailAddress"):
        v = raw.get(key)
        if v:
            parts.append(str(v).strip())
    return "".join(parts)


def _build_area_text_from_raw(raw: dict) -> str:
    """把 industryArea + industryUnit（或 area）拼成本地 profile.area 的字符串形式。"""
    unit = str(raw.get("industryUnit") or raw.get("areaUnit") or "亩").strip() or "亩"
    for key in ("industryArea", "areaValue", "area"):
        v = raw.get(key)
        if v in (None, ""):
            continue
        try:
            num = float(v)
            if num <= 0:
                continue
            if abs(num - round(num)) < 1e-6:
                return f"{int(round(num))}{unit}"
            return f"{num:.2f}{unit}"
        except (TypeError, ValueError):
            text = str(v).strip()
            if text:
                return text
    return ""


def _build_price_text_from_raw(raw: dict) -> str:
    unit = str(raw.get("priceUnit") or "").strip()
    price = raw.get("price")
    if price in (None, ""):
        # 兜底用 landRent
        price = raw.get("landRent")
    if price in (None, ""):
        return ""
    try:
        num = float(price)
        if num <= 0:
            return ""
        text = str(int(round(num))) if abs(num - round(num)) < 1e-6 else f"{num:.2f}".rstrip("0").rstrip(".")
    except (TypeError, ValueError):
        text = str(price).strip()
    return f"{text}{unit}" if unit else text


# ---- 老映射表保留：用作单条字段兜底 & 单元测试 ----
FIELD_MAP_MP_TO_PROFILE = {
    "customer_name": ["ownerName", "name", "userName"],
    "phone": ["ownerPhone", "phone", "userPhone"],
    "wechat_id": ["wechat", "ownerWechat", "userWechat"],
    "id_card": ["idCard"],
    "address": ["fullAddress", "address", "location", "landLocation"],
    "intent": ["description", "supplementDescription", "richText", "remark"],
}
FIELD_MAP_PROFILE_TO_MP = {
    "ownerName": "customer_name",
    "phone": "phone",
    "wechat": "wechat_id",
    "idCard": "id_card",
    "fullAddress": "address",
    "description": "intent",
}


def _pick_first(source: dict, keys):
    for key in keys:
        value = source.get(key)
        if value not in (None, "", [], {}):
            return value
    return ""


def _build_title(raw: dict, category: str) -> str:
    """给本地 profile 组一个 title。"""
    # 优先取小程序端用户手填的标题
    for key in ("title", "industryTitle", "demandTitle"):
        text = str(raw.get(key) or "").strip()
        if text:
            return text
    if category == "demand":
        return f"{raw.get('name') or raw.get('userName') or '未命名'}的寻地需求"
    location = _build_address_from_raw(raw)
    area = _build_area_text_from_raw(raw)
    land_type = str(raw.get("useCategory") or raw.get("type") or raw.get("landType") or "").strip()
    parts = []
    if location:
        parts.append(location)
    if area:
        parts.append(area)
    if land_type:
        parts.append(land_type)
    return " · ".join(parts) if parts else "小程序提交的资源"


def map_miniprogram_to_profile_data(raw_customer: dict) -> dict:
    """把小程序客户记录（经过 tcb_db_bridge 映射后）转换成 profile 数据结构。

    输入 raw_customer 是 api_wechat.list_customers_raw / get_customer_raw 返回的元素，
    形如 {id, name, phone, wechat, landLocation, landArea, landType, description,
         business_id, industry_title, status, raw:{...CloudBase 全字段...}, ...}

    - 兼容层字段（name/phone/…）用于向后兼容旧调用方
    - `raw` 字段承载 CloudBase 原始文档，六类字段映射从这里读取
    """
    if not isinstance(raw_customer, dict):
        return {}
    raw = raw_customer.get("raw") if isinstance(raw_customer.get("raw"), dict) else raw_customer

    is_requirement = raw_customer.get("type") == "requirement"
    # 优先用 raw 里存的 useCategory 作为分类线索（比 landType 精准）
    use_cat = str(raw.get("useCategory") or "").strip()
    if not is_requirement:
        if use_cat in ("农业设施信息", "农业设施") or raw.get("facilitySubType") or raw.get("greenhouseType"):
            category = "facility"
        elif use_cat in ("田园农场信息", "田园农场") or raw.get("farmBusiness") or raw.get("farmOwnership"):
            category = "farm"
        elif use_cat in ("农房信息", "农房") or raw.get("farmhouseOwnership") or raw.get("farmhouseStructure"):
            category = "farmhouse"
        elif use_cat in ("水域信息", "水域") or raw.get("waterType") or raw.get("waterSource"):
            category = "water"
        else:
            category_hint_text = " ".join([
                use_cat,
                str(raw.get("type") or ""),
                str(raw_customer.get("landType") or ""),
                str(raw.get("facilitySubType") or ""),
                str(raw.get("demandType") or ""),
            ])
            category = _infer_category(
                category_hint_text,
                str(raw.get("description") or ""),
                requirement=is_requirement,
            )
    else:
        category = "demand"

    resource_fields = _resource_fields_from_raw(raw, category)

    raw_intent = _pick_first(raw, FIELD_MAP_MP_TO_PROFILE["intent"]) or str(raw_customer.get("description") or "")
    data = {
        "customer_name": _pick_first(raw, FIELD_MAP_MP_TO_PROFILE["customer_name"]) or raw_customer.get("name") or "",
        "phone": _pick_first(raw, FIELD_MAP_MP_TO_PROFILE["phone"]) or raw_customer.get("phone") or "",
        "wechat_id": _pick_first(raw, FIELD_MAP_MP_TO_PROFILE["wechat_id"]) or raw_customer.get("wechat") or "",
        "id_card": str(raw.get("idCard") or "").strip(),
        "category": category,
        "title": _build_title(raw, category),
        "area": _build_area_text_from_raw(raw) or _area_number_to_text(raw_customer.get("landArea")),
        "price": _build_price_text_from_raw(raw),
        "address": _build_address_from_raw(raw) or str(raw_customer.get("landLocation") or ""),
        "transaction_method": str(raw.get("transactionType") or raw.get("transferType") or "").strip(),
        "intent": arm._safe_text(raw_intent),
        "raw_chat_text": "",
        "resource_fields": resource_fields,
        "missing_fields": [],
        "confidence": 0.9,  # 小程序表单来源，可信度显著高于 OCR
    }
    return data


# 反向：从本地 resource_fields 中文名反查小程序 CloudBase 里的英文 key。
# 因为同一个中文字段名可能对应多个英文字段（比如"配套设施"在 water/farmhouse/facility 都有），
# 我们按 category 拆分反向表，避免误写到其它类型的字段。
def _build_reverse_field_map():
    """把 MP_FIELD_MAP_BY_CATEGORY 反过来：category -> { 中文字段名: (英文key, value_type) }"""
    out = {}
    for cat, forward in MP_FIELD_MAP_BY_CATEGORY.items():
        reverse = {}
        for mp_key, (cn_name, value_type) in forward.items():
            # 相同中文字段的多个 mp_key，保留第一个（映射表定义时的顺序）
            if cn_name not in reverse:
                reverse[cn_name] = (mp_key, value_type)
        out[cat] = reverse
    return out


REVERSE_FIELD_MAP_BY_CATEGORY = _build_reverse_field_map()


def _multi_from_local(text):
    """本地 resource_fields 的多选是用"、/,;/ /|"分隔的字符串，反解回数组。
    注意：严禁直接按 "/" 切分（会切碎 "200元/亩"、"温室/大棚"、"鱼塘/池塘" 等），
    且对于含逗号的完整长句（如政策补贴说明），保持整句不拆碎。
    """
    if isinstance(text, list):
        return [str(x).strip() for x in text if str(x or "").strip()]
    if text in (None, ""):
        return []
    s = str(text).strip()
    if not s:
        return []
    if any(sep in s for sep in ("、", ";", "；", "|")):
        parts = re.split(r"[、;；|]+", s)
        return [p.strip() for p in parts if p.strip()]
    if "," in s or "，" in s:
        if "（" in s or "(" in s:
            return [s]
        parts = [p.strip() for p in re.split(r"[,，]+", s) if p.strip()]
        if len(parts) > 1 and all(len(p) <= 10 for p in parts):
            return parts
        return [s]
    if " " in s:
        parts = [p.strip() for p in re.split(r"\s+", s) if p.strip()]
        if len(parts) > 1 and all(len(p) <= 8 for p in parts):
            return parts
    return [s]


_PRICE_RE = re.compile(
    r"^\s*(?:约|大概|折合|均价|大约|低至)?\s*(\d+(?:\.\d+)?(?:\s*[-~～至到]\s*\d+(?:\.\d+)?)?)"   # 数字或区间：240 / 120-150
    r"\s*((?:万元|万|元)(?:\s*/\s*(?:亩|年|月|平方米|平米|㎡|公顷|套|间|栋|整栋))*)?"  # 单位
    r"(.*)$", re.S)
_UNIT_FIX = {"万": "万元", "元/年/亩": "元/亩/年", "元/年·亩": "元/亩/年", "元/亩·年": "元/亩/年",
             "元/平米/年": "元/平方米/年", "元/㎡/年": "元/平方米/年", "万/亩": "万元/亩",
             "万/年": "万元/年", "万/公顷": "万元/公顷"}


def split_price(profile: dict):
    """把档案价格拆成小程序的 price + priceUnit。

    返回 (price, unit, note)：price 是数字或区间（如 "120-150"），unit 是干净单位，
    note 是没放进价格栏的补充说明（如括号里的总价、第二种报价），没有就是空串。
    """
    text = str(profile.get("price") or "").strip()
    if not text:
        return "", "", ""
    m = _PRICE_RE.match(text)
    if not m:
        return "", "", text
    price = re.sub(r"\s*[-~～至到]\s*", "-", m.group(1))
    unit = re.sub(r"\s+", "", m.group(2) or "")
    note = (m.group(3) or "").strip()
    if not unit:
        # 只写了数字：从档案里数值相同、字段名带单位的字段取单位，如“租金（元/年/亩）”
        for k, v in (profile.get("resource_fields") or {}).items():
            km = re.search(r"[（(]\s*([^（()）]*元[^（()）]*)\s*[)）]", str(k))
            if km and str(v).strip() == price:
                unit = km.group(1).replace(" ", "")
                break
    unit = _UNIT_FIX.get(unit, unit)
    return price, unit, note


def map_profile_to_miniprogram_updates(profile: dict) -> dict:
    """把本地 profile 转成 `tcb_db_bridge.js` 支持的 updates dict。

    输出的 key 全部是小程序 CloudBase 里的英文 key（bridge 已做白名单校验）。
    对敏感字段 phone/wechat 只保留原文，是否覆盖交给 push_to_miniprogram 判断。
    """
    if not isinstance(profile, dict):
        return {}

    updates = {}
    # === 基础联系人字段 ===
    customer_name = arm._safe_text(profile.get("customer_name"))
    if customer_name and customer_name != "待核验客户":
        updates["ownerName"] = customer_name
        updates["name"] = customer_name
    if arm._safe_text(profile.get("phone")):
        updates["phone"] = arm._safe_text(profile.get("phone"))
        updates["ownerPhone"] = arm._safe_text(profile.get("phone"))
    if arm._safe_text(profile.get("wechat_id")):
        updates["wechat"] = arm._safe_text(profile.get("wechat_id"))

    # === 标题 / 描述 ===
    title = arm._safe_text(profile.get("title"))
    if title and title not in ("微信截图客户需求", "小程序提交的资源"):
        updates["title"] = title
    intent = arm._safe_text(profile.get("intent"))
    if intent:
        updates["description"] = intent

    # === 地址 ===
    address = arm._truncate_address_to_town(profile.get("address"))
    if address:
        updates["fullAddress"] = address
        updates["address"] = address
        updates["location"] = address
        updates["street"] = address

    # === 面积拆成 industryArea + industryUnit ===
    # 保持原始单位（亩/公顷/平方米）不换算，避免公顷记录被强制转成亩后单位又变，导致数值和单位对不上。
    area_text = str(profile.get("area") or "").strip()
    if area_text:
        num_match = re.search(r"(\d+(?:\.\d+)?)", area_text)
        if num_match:
            area_num = float(num_match.group(1))
            unit = "亩"
            for candidate in ("公顷", "平方米", "㎡", "平米", "亩"):
                if candidate in area_text:
                    unit = candidate
                    break
            if area_num > 0:
                updates["industryArea"] = str(area_num) if area_num != int(area_num) else str(int(area_num))
                updates["areaValue"] = area_num
                updates["area"] = updates["industryArea"]
                updates["industryUnit"] = unit
                updates["areaUnit"] = unit
                # demand 侧字段名不同：小程序 submitDemand 用 area + areaUnit
                if profile.get("category") == "demand":
                    updates["area"] = area_num
                    updates["areaUnit"] = unit

    # === 价格拆成 price + priceUnit ===
    price, unit, _note = split_price(profile)
    if price:
        updates["price"] = price
        if unit:
            updates["priceUnit"] = unit

    # === 流转方式 ===
    transaction = arm._safe_text(profile.get("transaction_method"))
    if transaction:
        updates["transactionType"] = transaction
        updates["transferType"] = transaction

    # === resource_fields 按 category 反向映射到英文 key ===
    category = profile.get("category") or "land"
    if category != "demand":
        updates["useCategory"] = _MP_USE_CATEGORY.get(category, "场地信息")

    reverse_map = dict(REVERSE_FIELD_MAP_BY_CATEGORY.get(category, {}))
    # 兼容本地 resource_fields 常见同义中文字段名
    _CN_SYNONYMS = {
        "farm": {
            "建筑区占地面积": ("farmBuildingArea", "number"),
            "当前经营状态": ("farmOperationStatus", "multi"),
            "场地类型": ("farmLandType", "multi"),
        },
        "land": {
            "土壤肥力": ("soilFertility", "single"),
            "土壤肥力等级": ("soilFertility", "single"),
            "场地形状": ("landShape", "single"),
            "场地分布": ("landDistribution", "multi"),
        },
        "water": {
            "周边可利用场地面积": ("waterLandArea", "single"),
            "平均每个鱼塘/池塘面积": ("averagePondArea", "number"),
        },
        "farmhouse": {
            "可种场地面积": ("cultivableLandArea", "number"),
        },
        "facility": {
            "设施面积": ("actualArea", "number"),
            "设施面积（实际可用面积）": ("actualArea", "number"),
            "实际可用面积": ("actualArea", "number"),
        },
    }
    for syn_cn, syn_target in _CN_SYNONYMS.get(category, {}).items():
        reverse_map.setdefault(syn_cn, syn_target)

    resource_fields = profile.get("resource_fields") if isinstance(profile.get("resource_fields"), dict) else {}
    for cn_name, value in resource_fields.items():
        if cn_name not in reverse_map:
            continue
        mp_key, value_type = reverse_map[cn_name]
        text = str(value or "").strip()
        if not text:
            continue
        if value_type == "multi":
            updates[mp_key] = _multi_from_local(text)
        elif value_type == "number":
            try:
                # 抽第一个数字，忽略单位（后端字段名本身通常含单位）
                m = re.search(r"(-?\d+(?:\.\d+)?)", text)
                num_val = float(m.group(1)) if m else None
                if num_val is not None:
                    updates[mp_key] = int(num_val) if num_val == int(num_val) else num_val
                else:
                    updates[mp_key] = text
            except Exception:
                updates[mp_key] = text
        else:
            updates[mp_key] = text

    # 农业设施面积兜底：若未单独填写 actualArea，沿用 industryArea / industryUnit
    if category == "facility" and updates.get("industryArea"):
        updates.setdefault("actualArea", str(updates["industryArea"]))
        updates.setdefault("actualAreaUnit", updates.get("industryUnit") or "亩")

    # 同步通用多选别名字段（对齐小程序 publish-form / getLandList / land-detail）
    if updates.get("industryUsage"):
        updates["use"] = updates["industryUsage"]
        updates["landUse"] = updates["industryUsage"]
    if updates.get("industryType"):
        updates["type"] = updates["industryType"]

    # 小程序详情页（landTypeConfig.js）读的字段名和上面写的不一样，同一个值再抄一份
    for src, dst_list in _DETAIL_PAGE_ALIASES.get(category, {}).items():
        if updates.get(src) not in (None, "", [], {}):
            for dst in dst_list:
                updates[dst] = updates[src]

    # 冷库温度范围：工作台一个字段，小程序拆成最低、最高两个
    if category == "facility":
        temp_text = str(resource_fields.get("冷库温度范围") or "").strip()
        nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", temp_text)]
        if len(nums) >= 2 and "coldStorageMinTemp" not in updates:
            lo, hi = min(nums[:2]), max(nums[:2])
            updates["coldStorageMinTemp"] = int(lo) if lo == int(lo) else lo
            updates["coldStorageMaxTemp"] = int(hi) if hi == int(hi) else hi

    # 权证起止年月：详情页的“剩余年限”按 endYear（年.月）现算
    for mp_key, names in (("startYear", ("startYear", "权证起始年月")),
                          ("endYear", ("endYear", "权证终止年月"))):
        raw_text = arm._safe_text(profile.get(mp_key))
        if not raw_text:
            raw_text = next((str(resource_fields.get(n) or "").strip() for n in names
                             if str(resource_fields.get(n) or "").strip()), "")
        norm = normalize_year_month(raw_text)
        if norm:
            updates[mp_key] = norm

    return {k: v for k, v in updates.items() if v not in (None, "", [], {})}


# 写入字段 -> 详情页额外读取的字段名（按分类）
_DETAIL_PAGE_ALIASES = {
    "land": {
        "accessCondition": ["landAccessCondition"],
        "waterSupply": ["landWaterSupply"],
        "powerSupply": ["landPowerSupply"],
        "landLevel": ["flatness"],
    },
    "facility": {
        "waterSupply": ["facilityWaterSupply"],
        "powerSupply": ["facilityPowerSupply"],
        "supportingFacilities": ["facilitySupportingFacilities"],
        "greenhouseTopHeight": ["roofHeight"],
        "greenhouseShoulderHeight": ["shoulderHeight"],
    },
    "farmhouse": {
        "farmhouseStructure": ["houseStructure"],
        "farmhouseDecoration": ["houseDecoration"],
    },
    "water": {
        "waterLandArea": ["surroundingLandArea"],
    },
}


def normalize_year_month(text) -> str:
    """'2021-02' / '2021年2月' / '2021.2' -> '2021.02'；只有年份 -> '2021'；认不出 -> ''。"""
    s = str(text or "").strip()
    m = re.search(r"((?:19|20)\d{2})\s*(?:[年.\-/]\s*(\d{1,2})(?!\d))?", s)
    if not m:
        return ""
    year, month = m.group(1), m.group(2)
    if month and 1 <= int(month) <= 12:
        return f"{year}.{int(month):02d}"
    return year


def fill_detail_content(updates: dict, current: dict = None) -> dict:
    """详情页“详细信息”读 detailContent。描述有更新时一起带上；
    但小程序里 detailContent 已被单独改过（和原描述不同）就不覆盖。"""
    desc = updates.get("description")
    if not desc:
        return updates
    cur = current or {}
    old_detail = str(cur.get("detailContent") or "").strip()
    old_desc = str(cur.get("description") or "").strip()
    if not old_detail or old_detail == old_desc:
        updates["detailContent"] = desc
    return updates


# --------- 同步日志 ----------

SYNC_LOG_FILE = arm.DATA_DIR / "miniprogram_sync_logs.jsonl"


def _log_sync(event: str, **payload):
    SYNC_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    entry = {"time": arm._now(), "event": event, **payload}
    with SYNC_LOG_FILE.open("a", encoding="utf-8") as fp:
        fp.write(json.dumps(entry, ensure_ascii=False) + "\n")


# --------- 关联查找 ----------

def _find_profile_by_customer_id(customer_id: str):
    """通过 miniprogram_ref.customer_id / doc_id 反查本地 profile。"""
    if not customer_id:
        return None, None
    rows = arm._read_jsonl(arm.PROFILE_FILE)
    for idx, row in enumerate(rows):
        ref = row.get("miniprogram_ref") or {}
        if ref.get("customer_id") == customer_id or ref.get("doc_id") == customer_id:
            return row, idx
    return None, None


def _find_profile_by_ylh_id(ylh_id: str):
    if not ylh_id:
        return None, None
    rows = arm._read_jsonl(arm.PROFILE_FILE)
    for idx, row in enumerate(rows):
        if row.get("ylh_id") == ylh_id:
            return row, idx
    return None, None


def _extract_ylh_from_raw(raw: dict) -> str:
    """从 raw customer 里挖 YLH 业务号。

    tcb_db_bridge.js `mapToFrontend` 已经把小程序 lands.id（YLHTDxxxx）
    透传成 `business_id` 字段，同时 raw.raw.id 也保留了原始文档的 id 字段。
    """
    if not isinstance(raw, dict):
        return ""
    candidates = [
        raw.get("business_id"),
        raw.get("ylh_id"),
    ]
    inner_raw = raw.get("raw") if isinstance(raw.get("raw"), dict) else {}
    candidates.append(inner_raw.get("id"))
    for cand in candidates:
        if cand and isinstance(cand, str) and cand.startswith("YLH"):
            return cand
    return ""


# --------- 方向 A：小程序 -> 本地档案 ----------

def pull_from_miniprogram(customer_id: str):
    """把单条小程序商机记录拉取到本地档案。

    - 已存在同 customer_id 或同 YLH 业务号的本地档案：走 merge_profile_updates 空位补齐；
    - 不存在：normalize_profile 建档，尽量沿用小程序端的 YLH 业务号做主键。
    """
    from api_wechat import get_customer_raw  # 延迟导入，避免循环依赖

    raw = get_customer_raw(customer_id)
    if not raw:
        return {"success": False, "error": "小程序记录不存在或读取失败", "customer_id": customer_id}

    if raw.get("deleted") is True:
        return {"success": False, "error": "该商机已删除，禁止建档", "customer_id": customer_id}

    # 铁律门禁：严防无联系方式的公域单句评论假冒小程序商机进入客户档案与产业资源台账
    raw_phone = str(raw.get("phone") or raw.get("userPhone") or raw.get("ownerPhone") or "").strip()
    raw_wechat = str(raw.get("wechat") or raw.get("ownerWechat") or raw.get("userWechat") or "").strip()
    if not raw_phone and not raw_wechat and (raw.get("submitSource") == "agri_studio_push" or str(raw.get("name") or "").startswith("需求客户-")):
        return {"success": False, "error": "该记录为无有效联系方式的公域单句评论，禁止作为真实小程序商机建档", "customer_id": customer_id}

    parsed = map_miniprogram_to_profile_data(raw)
    if not parsed.get("customer_name"):
        parsed["customer_name"] = "待核验客户"

    ylh_from_raw = _extract_ylh_from_raw(raw)

    # 1) 先按 miniprogram_ref.customer_id 找
    profile, _ = _find_profile_by_customer_id(customer_id)
    # 2) 再按 YLH 找
    if not profile and ylh_from_raw:
        profile, _ = _find_profile_by_ylh_id(ylh_from_raw)
    # 3) 再按客户身份（手机号 / 微信号 / 身份证 + 同 category）兜底
    #    覆盖场景：同一客户既在小程序提交、又被本地截图批处理建过档，两边 YLH 完全不同
    if not profile:
        matched, _ = arm.find_existing_profile_by_identity(
            phone=arm._safe_text(parsed.get("phone")),
            wechat_id=arm._safe_text(parsed.get("wechat_id")),
            id_card=arm._safe_text(parsed.get("id_card")),
            category=arm._safe_text(parsed.get("category")),
        )
        if matched:
            profile = matched
            _log_sync("pull_identity_matched",
                      customer_id=customer_id,
                      profile_id=matched.get("id"),
                      matched_ylh=matched.get("ylh_id"),
                      mp_ylh=ylh_from_raw)

    if profile:
        # 如果本地档案已经是明确的细分分类（farm/facility/water/farmhouse），且小程序端误标为默认 land，
        # 保留本地档案的细分分类并用该分类重新提取 resource_fields
        existing_cat = profile.get("category")
        if existing_cat in ("farm", "facility", "water", "farmhouse") and parsed.get("category") == "land":
            inner_raw = raw.get("raw") if isinstance(raw.get("raw"), dict) else raw
            parsed["category"] = existing_cat
            parsed["resource_fields"] = _resource_fields_from_raw(inner_raw, existing_cat)
        # 合并已有档案
        merge_res = arm.merge_profile_updates(profile["id"], parsed, notes="")
        if not merge_res.get("success"):
            return {"success": False, "error": merge_res.get("error", "本地合并失败"), "profile": profile}
        profile = merge_res["profile"]
        raw_status = raw.get("status") or (raw.get("raw") if isinstance(raw.get("raw"), dict) else {}).get("status") or ""
        # 补 miniprogram_ref
        profile["miniprogram_ref"] = {
            "customer_id": customer_id,
            "doc_id": customer_id,
            "ylh_id": ylh_from_raw or profile.get("ylh_id"),
            "status": raw_status or (profile.get("miniprogram_ref") or {}).get("status", ""),
            "last_pulled_at": arm._now(),
            "last_pushed_at": (profile.get("miniprogram_ref") or {}).get("last_pushed_at", ""),
        }
        profile["source_channel"] = "wechat_miniprogram"
        profile["feishu_status"] = "待同步：小程序已补充"
        # 拉媒体：把小程序客户上传的图片/视频/证件/合同下载到本地档案
        media_res = {}
        try:
            media_res = _download_media_for_profile(profile, raw)
        except Exception as exc:
            media_res = {"downloaded": 0, "errors": [{"error": str(exc)}]}
        _rewrite_profile(profile)
        _log_sync("pull_merged", customer_id=customer_id, profile_id=profile["id"],
                  ylh_id=profile.get("ylh_id"),
                  media_downloaded=media_res.get("downloaded", 0),
                  media_errors=len(media_res.get("errors") or []))
        # 建档 / 合并 / 媒体下载完之后自动同步到飞书多维表
        feishu_res = arm._auto_sync_to_feishu(profile["id"])
        if feishu_res.get("profile"):
            profile = feishu_res["profile"]
        return {"success": True, "profile": profile, "created": False, "merged": True,
                "media": media_res, "feishu_sync": feishu_res}

    # 未命中 → 建档
    new_profile = arm.normalize_profile(
        parsed,
        image_path="",
        source="wechat_miniprogram",
        override_ylh_id=ylh_from_raw,
    )
    raw_status = raw.get("status") or (raw.get("raw") if isinstance(raw.get("raw"), dict) else {}).get("status") or ""
    new_profile["miniprogram_ref"] = {
        "customer_id": customer_id,
        "doc_id": customer_id,
        "ylh_id": ylh_from_raw or new_profile.get("ylh_id"),
        "status": raw_status,
        "last_pulled_at": arm._now(),
        "last_pushed_at": "",
    }
    new_profile["source_channel"] = "wechat_miniprogram"
    new_profile["operator_notes"] = "由微信小程序审核通过的商机自动拉取建档"
    # 拉媒体（新建档案，一次性把客户在小程序上传的图片/视频/证件/合同都下载下来）
    media_res = {}
    try:
        media_res = _download_media_for_profile(new_profile, raw)
    except Exception as exc:
        media_res = {"downloaded": 0, "errors": [{"error": str(exc)}]}
    arm._insert_profile(new_profile)
    _log_sync("pull_created", customer_id=customer_id, profile_id=new_profile["id"],
              ylh_id=new_profile.get("ylh_id"),
              media_downloaded=media_res.get("downloaded", 0),
              media_errors=len(media_res.get("errors") or []))
    feishu_res = arm._auto_sync_to_feishu(new_profile["id"])
    if feishu_res.get("profile"):
        new_profile = feishu_res["profile"]
    return {"success": True, "profile": new_profile, "created": True, "merged": False,
            "media": media_res, "feishu_sync": feishu_res}


def pull_pending_from_miniprogram():
    """批量把小程序里"本地还没有档案"的商机拉过来。

    判定规则：CloudBase 里 status 属于已审核（approved / 未指定），
    并且 customer_id 尚未在任何本地 profile 的 miniprogram_ref 中出现。
    """
    from api_wechat import list_customers_raw

    listed = list_customers_raw()
    if not listed.get("success"):
        return {"success": False, "error": listed.get("error", "小程序列表读取失败"), "pulled": []}

    known_customer_ids = set()
    known_ylh_ids = set()
    for row in arm._read_jsonl(arm.PROFILE_FILE):
        ref = row.get("miniprogram_ref") or {}
        cid = ref.get("customer_id")
        if cid:
            known_customer_ids.add(cid)
        if row.get("ylh_id"):
            known_ylh_ids.add(row.get("ylh_id"))

    pulled = []
    skipped = 0
    errors = []
    for customer in listed.get("customers", []):
        cid = customer.get("id")
        if not cid:
            continue
        # 铁律门禁：严格过滤无有效联系方式的公域单句伪造评论
        c_phone = str(customer.get("phone") or customer.get("userPhone") or customer.get("ownerPhone") or "").strip()
        c_wechat = str(customer.get("wechat") or customer.get("ownerWechat") or customer.get("userWechat") or "").strip()
        if not c_phone and not c_wechat and (customer.get("submitSource") == "agri_studio_push" or str(customer.get("name") or "").startswith("需求客户-")):
            skipped += 1
            continue
        ylh = _extract_ylh_from_raw(customer)
        if cid in known_customer_ids or (ylh and ylh in known_ylh_ids):
            skipped += 1
            continue
        # 已成交/已下架的资源不再拉取
        if customer.get("deal_status") in ("已成交", "已下架"):
            skipped += 1
            continue
        res = pull_from_miniprogram(cid)
        if res.get("success"):
            media = res.get("media") or {}
            pulled.append({
                "customer_id": cid,
                "profile_id": res["profile"]["id"],
                "ylh_id": res["profile"].get("ylh_id"),
                "created": res.get("created"),
                "media_downloaded": media.get("downloaded", 0),
                "media_errors": len(media.get("errors") or []),
            })
        else:
            errors.append({"customer_id": cid, "error": res.get("error", "")})

    total_media = sum(p.get("media_downloaded", 0) for p in pulled)
    total_media_errors = sum(p.get("media_errors", 0) for p in pulled)
    return {
        "success": True,
        "pulled": pulled,
        "skipped": skipped,
        "errors": errors,
        "media_downloaded": total_media,
        "media_errors": total_media_errors,
        "message": (
            f"已拉取 {len(pulled)} 条，跳过 {skipped} 条，失败 {len(errors)} 条；"
            f"同步下载客户媒体 {total_media} 个（失败 {total_media_errors}）。"
        ),
    }


# --------- 方向 B：本地档案 -> 小程序 ----------

def push_to_miniprogram(profile_id: str, force_create: bool = False):
    """把本地补录的字段推回小程序对应记录。

    - 已绑定 miniprogram_ref.customer_id：走 update
    - 未绑定且 force_create=True：走 add，把本地 profile 作为新记录写入小程序
    - 未绑定且 force_create=False：直接返回，不做任何操作
    """
    from api_wechat import update_customer, add_customer, get_customer_raw

    rows = arm._read_jsonl(arm.PROFILE_FILE)
    profile = None
    idx = -1
    for i, row in enumerate(rows):
        if row.get("id") == profile_id:
            profile = row
            idx = i
            break
    if not profile:
        return {"success": False, "error": "未找到本地档案", "profile_id": profile_id}

    ref = profile.get("miniprogram_ref") or {}
    customer_id = ref.get("customer_id") or ref.get("doc_id")

    updates = map_profile_to_miniprogram_updates(profile)
    if not updates:
        return {"success": False, "error": "本地档案没有可推送字段", "profile_id": profile_id}

    if customer_id:
        # 敏感字段仅在小程序端为空时写入
        raw = get_customer_raw(customer_id) or {}
        if arm._safe_text(raw.get("phone")):
            updates.pop("phone", None)
        if arm._safe_text(raw.get("wechat")):
            updates.pop("wechat", None)
        fill_detail_content(updates, raw.get("raw") if isinstance(raw.get("raw"), dict) else raw)

        res = update_customer(customer_id, updates)
        if res.get("success"):
            raw_status = raw.get("status") or (raw.get("raw") if isinstance(raw.get("raw"), dict) else {}).get("status") or ""
            ref["last_pushed_at"] = arm._now()
            ref["customer_id"] = customer_id
            ref["doc_id"] = customer_id
            if raw_status:
                ref["status"] = raw_status
            profile["miniprogram_ref"] = ref
            rows[idx] = profile
            arm._write_jsonl(arm.PROFILE_FILE, rows)
            _log_sync("push_updated", profile_id=profile_id, customer_id=customer_id,
                      changed_fields=list(updates.keys()))
            return {"success": True, "profile": profile, "updated": True, "customer_id": customer_id}
        _log_sync("push_failed", profile_id=profile_id, customer_id=customer_id,
                  error=res.get("error", ""))
        return {"success": False, "error": res.get("error", "小程序更新失败"), "profile_id": profile_id}

    if not force_create:
        return {"success": False, "error": "本地档案尚未绑定小程序记录，请先关联或点确认新建。",
                "profile_id": profile_id, "need_confirm_create": True}

    # 首次推送 → 在小程序侧新建一条
    # 送全量字段过去：updates 已经是英文 key 字段（title / industryType / industryArea /
    # industryUnit / price / priceUnit / transactionType / soilType / waterSupply …），
    # tcb_db_bridge.js addCustomer 里会走 UPDATE 白名单过滤后一次性写入 CloudBase，
    # 让新记录在小程序管理后台以"待审核"状态、完整字段呈现。
    customer_type = "requirement" if profile.get("category") == "demand" else "resource"
    customer_data = dict(updates)
    customer_data["type"] = customer_type
    # 兼容层字段保留：小程序旧代码可能还引用 name / phone / landLocation 等前端字段名
    if updates.get("ownerName") and not customer_data.get("name"):
        customer_data["name"] = updates["ownerName"]
    if updates.get("fullAddress") and not customer_data.get("landLocation"):
        customer_data["landLocation"] = updates["fullAddress"]
    if updates.get("industryArea") and not customer_data.get("landArea"):
        try:
            customer_data["landArea"] = float(updates["industryArea"])
        except (TypeError, ValueError):
            pass
    # landType 用 resource_fields 里的"产业类型"文本作为兜底
    if not customer_data.get("landType"):
        rf = profile.get("resource_fields") if isinstance(profile.get("resource_fields"), dict) else {}
        if rf.get("产业类型"):
            customer_data["landType"] = str(rf["产业类型"]).split("、")[0]
        else:
            customer_data["landType"] = arm._safe_text(profile.get("category_label"))
    # description 兜底：本地 intent → title
    if not customer_data.get("description"):
        customer_data["description"] = arm._safe_text(profile.get("intent") or profile.get("title"))
    fill_detail_content(customer_data, {})

    res = add_customer(customer_data)
    if res.get("success"):
        new_customer = res.get("customer") or {}
        new_customer_id = new_customer.get("id", "")
        profile["miniprogram_ref"] = {
            "customer_id": new_customer_id,
            "doc_id": new_customer_id,
            "ylh_id": profile.get("ylh_id"),
            "last_pulled_at": arm._now(),
            "last_pushed_at": arm._now(),
        }
        profile["source_channel"] = profile.get("source_channel") or "wechat_miniprogram"
        rows[idx] = profile
        arm._write_jsonl(arm.PROFILE_FILE, rows)
        _log_sync("push_created", profile_id=profile_id, customer_id=new_customer_id,
                  ylh_id=profile.get("ylh_id"))
        return {"success": True, "profile": profile, "created": True, "customer_id": new_customer_id}
    _log_sync("push_create_failed", profile_id=profile_id, error=res.get("error", ""))
    return {"success": False, "error": res.get("error", "小程序新建失败"), "profile_id": profile_id}


def link_profile_to_miniprogram(profile_id: str, customer_id: str):
    """人工绑定：把一个本地 profile 与一条小程序记录关联，用于历史数据补链。"""
    from api_wechat import get_customer_raw

    raw = get_customer_raw(customer_id)
    if not raw:
        return {"success": False, "error": "小程序记录不存在", "customer_id": customer_id}
    raw_status = raw.get("status") or (raw.get("raw") if isinstance(raw.get("raw"), dict) else {}).get("status") or ""
    rows = arm._read_jsonl(arm.PROFILE_FILE)
    for idx, row in enumerate(rows):
        if row.get("id") == profile_id:
            row["miniprogram_ref"] = {
                "customer_id": customer_id,
                "doc_id": customer_id,
                "ylh_id": _extract_ylh_from_raw(raw) or row.get("ylh_id"),
                "status": raw_status or (row.get("miniprogram_ref") or {}).get("status", ""),
                "last_pulled_at": arm._now(),
                "last_pushed_at": (row.get("miniprogram_ref") or {}).get("last_pushed_at", ""),
            }
            row["source_channel"] = row.get("source_channel") or "wechat_miniprogram_linked"
            rows[idx] = row
            arm._write_jsonl(arm.PROFILE_FILE, rows)
            _log_sync("linked", profile_id=profile_id, customer_id=customer_id)
            return {"success": True, "profile": row}
    return {"success": False, "error": "未找到本地档案", "profile_id": profile_id}


def _rewrite_profile(profile: dict):
    """把内存里更新过的单条 profile 写回 jsonl（找 id 匹配的那一行）。"""
    rows = arm._read_jsonl(arm.PROFILE_FILE)
    for i, row in enumerate(rows):
        if row.get("id") == profile.get("id"):
            rows[i] = profile
            arm._write_jsonl(arm.PROFILE_FILE, rows)
            return True
    return False


# =====================================================================
# 媒体自动下载：把小程序 lands/demand_info 里的 cloud:// 文件拉到本地
# customer_profiles 的 media_files，并按上传目录打好敏感分类标签。
# ---------------------------------------------------------------------
# CloudBase 小程序端上传目录约定（cloudfunctions/submitInfo/index.js）：
#   images / videos / idCards / businessLicenses / contracts
# 分类映射：
#   images / videos           -> business        (可发布展示图)
#   idCards / businessLicenses -> sensitive_id   (身份证/证件)
#   contracts                 -> sensitive_contract (合同/权证)
# =====================================================================

MP_MEDIA_FIELD_CLASSIFICATION = [
    ("images", "business"),
    ("videos", "business"),
    ("idCards", "sensitive_id"),
    ("businessLicenses", "sensitive_id"),
    ("contracts", "sensitive_contract"),
]


def _iter_media_fileids(raw: dict):
    """遍历 raw 里的媒体字段，产出 (fileID, classification) 元组。

    容错：调用方可能传进"经过 tcb_db_bridge.mapToFrontend 展平后的对象"（顶层有
    id/name/phone 等扁平字段，真正的 CloudBase 原文在 `.raw` 子字段），也可能直接
    传 CloudBase 原文。这里两种情况都能识别。
    """
    if not isinstance(raw, dict):
        return
    # 如果这是经过 mapToFrontend 的外层结构，把内层的 raw 拿出来一起遍历
    inner = raw.get("raw") if isinstance(raw.get("raw"), dict) else None
    sources = [raw]
    if inner:
        sources.append(inner)
    seen = set()
    for src in sources:
        for key, classification in MP_MEDIA_FIELD_CLASSIFICATION:
            value = src.get(key)
            if not value:
                continue
            items = value if isinstance(value, list) else [value]
            for entry in items:
                file_id = ""
                if isinstance(entry, str):
                    file_id = entry.strip()
                elif isinstance(entry, dict):
                    file_id = str(entry.get("fileID") or entry.get("url") or "").strip()
                if not file_id or file_id in seen:
                    continue
                if file_id.startswith("cloud://") or file_id.startswith("http"):
                    seen.add(file_id)
                    yield file_id, classification


def _guess_media_suffix(file_id: str) -> str:
    """从 cloud:// 尾部或 URL 里猜文件后缀，找不到就默认 .bin"""
    from pathlib import Path as _P
    from urllib.parse import urlparse
    try:
        if file_id.startswith("http"):
            path = urlparse(file_id).path
        else:
            path = file_id
        suf = _P(path).suffix.lower()
        if suf and len(suf) <= 6:
            return suf
    except Exception:
        pass
    return ".bin"


def _download_media_for_profile(profile: dict, raw: dict):
    """把 raw 里所有 fileID 下载到本地 UPLOAD_DIR，追加到 profile.media_files。

    幂等：已下载过（media 里 source_fileid 命中）跳过。
    """
    from api_wechat import download_miniprogram_files

    arm._ensure_dirs()
    existing_files = profile.get("media_files") if isinstance(profile.get("media_files"), list) else []
    existing_fileids = {m.get("source_fileid") for m in existing_files if isinstance(m, dict)}

    todo = []
    plan = []  # 与 todo 一一对应，记录 classification 与 target path
    for file_id, classification in _iter_media_fileids(raw):
        if file_id in existing_fileids:
            continue
        suffix = _guess_media_suffix(file_id)
        # 用 profile.id 组织目录，避免不同客户素材混在一起
        target_name = f"mp_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{len(plan):02d}{suffix}"
        target_path = arm.UPLOAD_DIR / target_name
        todo.append({"fileID": file_id, "savePath": str(target_path)})
        plan.append({
            "file_id": file_id,
            "classification": classification,
            "path": str(target_path),
            "suffix": suffix,
        })

    if not todo:
        return {"downloaded": 0, "skipped": len(existing_fileids), "errors": []}

    dl_res = download_miniprogram_files(todo)
    results = dl_res.get("results") or []
    # 用 fileID 建索引，方便回查
    by_id = {r.get("fileID"): r for r in results if isinstance(r, dict)}

    new_media = []
    errors = []
    for item in plan:
        r = by_id.get(item["file_id"], {})
        if not r.get("ok"):
            errors.append({"fileID": item["file_id"], "error": r.get("error", "unknown")})
            continue
        media_type = "video" if item["suffix"] in (".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v") else "image"
        media_info = {
            "path": item["path"],
            "original_filename": Path(item["file_id"]).name or Path(item["path"]).name,
            "media_type": media_type,
            "suffix": item["suffix"],
            "source_fileid": item["file_id"],
            "source_channel": "wechat_miniprogram",
        }
        arm._apply_media_classification(media_info, item["classification"])
        new_media.append(media_info)

    if new_media:
        profile.setdefault("media_files", [])
        profile["media_files"].extend(new_media)
        profile.setdefault("media_paths", [])
        profile["media_paths"].extend(m["path"] for m in new_media)
        arm._refresh_profile_media_security_counts(profile)

    return {
        "downloaded": len(new_media),
        "skipped": len(existing_fileids),
        "errors": errors,
    }


# ====================================================================
# 一键发布到小程序：预览 → 确认发布（文字脱敏 + 上传实拍素材）→ 下架
# 发布后的记录一律进“待审核”，审核通过在小程序后台人工操作。
# ====================================================================

MP_MAX_IMAGES = 9
MP_MAX_VIDEOS = 3
MP_VIDEO_MAX_MB = 50
MP_IMAGE_LONG_EDGE = 1600
_VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}
_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".heic"}
_MP_UPLOAD_TMP = arm.DATA_DIR / "mp_upload_tmp"
# 本地分类 → 小程序 lands.useCategory（小程序前台按它分类显示）
_MP_USE_CATEGORY = {"land": "场地信息", "water": "水域信息", "farmhouse": "农房信息",
                    "farm": "田园农场信息", "facility": "农业设施信息"}
# 这些字段不做地名清理：联系人原样，地址已截到镇
_NO_SCRUB_KEYS = {"ownerName", "name", "phone", "ownerPhone", "wechat", "fullAddress", "address", "location", "street"}


def _load_profile(profile_id):
    for row in arm._read_jsonl(arm.PROFILE_FILE):
        if row.get("id") == profile_id:
            return row
    return None


def _patch_profile(profile_id, fn):
    """重新读一遍档案再改，避免上传期间别处保存的内容被覆盖。"""
    rows = arm._read_jsonl(arm.PROFILE_FILE)
    for i, row in enumerate(rows):
        if row.get("id") == profile_id:
            fn(row)
            rows[i] = row
            arm._write_jsonl(arm.PROFILE_FILE, rows)
            return row
    return None


def _mask(text, keep_head=3, keep_tail=2):
    t = str(text or "")
    if len(t) <= keep_head + keep_tail:
        return t[:1] + "*" * max(len(t) - 1, 0)
    return t[:keep_head] + "*" * (len(t) - keep_head - keep_tail) + t[-keep_tail:]


def _media_kind(m):
    t = str(m.get("media_type") or m.get("type") or "").lower()
    suffix = (m.get("suffix") or Path(str(m.get("path") or "")).suffix).lower()
    if t == "video" or suffix in _VIDEO_SUFFIXES:
        return "video"
    if t == "image" or suffix in _IMAGE_SUFFIXES:
        return "image"
    return ""


def _image_size(m):
    w, h = m.get("width"), m.get("height")
    if w and h:
        return int(w), int(h)
    try:
        from PIL import Image
        with Image.open(m["path"]) as im:
            return im.size
    except Exception:
        return 0, 0


def _media_candidates(profile, raw):
    """挑可公开的素材。已在小程序云存储里的保留，本地的按规则挑出候选。"""
    raw = raw or {}
    inner = raw.get("raw") if isinstance(raw.get("raw"), dict) else raw

    def _ids(value):
        out = []
        for v in value if isinstance(value, list) else ([value] if value else []):
            fid = v.get("url") or v.get("fileID") if isinstance(v, dict) else v
            if isinstance(fid, str) and fid.startswith("cloud://") and fid not in out:
                out.append(fid)
        return out

    existing_images, existing_videos = _ids(inner.get("images")), _ids(inner.get("videos"))
    raw_images = inner.get("images") if isinstance(inner.get("images"), list) else []
    raw_videos = inner.get("videos") if isinstance(inner.get("videos"), list) else []
    in_cloud = set(existing_images) | set(existing_videos)

    images, videos, skipped, seen = [], [], [], set()
    for m in profile.get("media_files") or []:
        if not isinstance(m, dict):
            continue
        path = str(m.get("path") or "")
        name = m.get("clean_filename") or m.get("original_filename") or Path(path).name
        kind = _media_kind(m)
        if not kind:
            continue
        if m.get("is_sensitive") or m.get("classification") != "business" or m.get("public_visible") is False:
            continue  # 敏感素材（证件、聊天截图等）不出现在候选里
        key = m.get("sha256") or path
        if key in seen:
            continue
        seen.add(key)
        if m.get("source_fileid") in in_cloud or m.get("mp_fileid") in in_cloud:
            continue  # 已经在小程序上
        if not path or not Path(path).exists():
            skipped.append({"name": name, "reason": "本地文件不存在"})
            continue
        size_mb = Path(path).stat().st_size / 1024 / 1024
        item = {"path": path, "name": name, "kind": kind, "size_mb": round(size_mb, 1)}
        if kind == "video":
            if size_mb > MP_VIDEO_MAX_MB:
                skipped.append({"name": name, "reason": f"视频 {size_mb:.0f}MB，超过 {MP_VIDEO_MAX_MB}MB"})
                continue
            videos.append(item)
        else:
            w, h = _image_size(m)
            item.update(width=w, height=h)
            images.append(item)

    # 横图在前，像素大的在前；同等条件保持档案里的顺序
    images.sort(key=lambda x: (0 if x["width"] >= x["height"] else 1, -(x["width"] * x["height"])))
    img_room = max(MP_MAX_IMAGES - len(existing_images), 0)
    vid_room = max(MP_MAX_VIDEOS - len(existing_videos), 0)
    for i, it in enumerate(images):
        it["selected"] = i < img_room
    for i, it in enumerate(videos):
        it["selected"] = i < vid_room
    return {
        "existing_images": existing_images, "existing_videos": existing_videos,
        "raw_images": raw_images, "raw_videos": raw_videos,
        "images": images, "videos": videos, "skipped": skipped,
        "image_room": img_room, "video_room": vid_room,
    }


def _public_text_updates(profile):
    """推送的文字字段：先用现有映射，再把镇以下地名去掉；描述只用档案原文。"""
    import moments_facts as mf
    town = arm._truncate_address_to_town(profile.get("address"))
    facts = mf.build_facts(profile, town)
    place_re = facts.get("_place_re")
    updates = map_profile_to_miniprogram_updates(profile)

    title = facts["core"].get("标题") or ""
    if title:
        updates["title"] = title
    desc = facts["core"].get("业主描述") or ""
    if not desc and facts.get("detail"):
        desc = facts["detail"][:300]
    if desc:
        updates["description"] = desc
    else:
        updates.pop("description", None)

    for k, v in list(updates.items()):
        if k in _NO_SCRUB_KEYS:
            continue
        if isinstance(v, str):
            cleaned = mf.strip_places(v, place_re).strip()
            if cleaned:
                updates[k] = cleaned
            else:
                updates.pop(k)
        elif isinstance(v, list):
            cleaned_list = []
            for item in v:
                if isinstance(item, str):
                    c_item = mf.strip_places(item, place_re).strip()
                    if c_item:
                        cleaned_list.append(c_item)
                elif item:
                    cleaned_list.append(item)
            if cleaned_list:
                updates[k] = cleaned_list
            else:
                updates.pop(k)

    leaks = []
    if place_re is not None:
        for k, v in updates.items():
            if k in _NO_SCRUB_KEYS or not isinstance(v, str):
                continue
            hit = place_re.search(v)
            if hit:
                leaks.append(f"{k} 里还有“{hit.group(0)}”")
    return updates, town, leaks, facts.get("hidden_places") or []


def preview_miniprogram_publish(profile_id):
    """只读：列出这次发布会写进小程序的内容，不做任何写入。"""
    from api_wechat import get_customer_raw, find_land_by_business_id

    profile = _load_profile(profile_id)
    if not profile:
        return {"success": False, "error": "未找到本地档案"}
    errors, warnings = [], []
    if profile.get("category") == "demand":
        return {"success": False, "error": "需求类档案不走资源发布"}

    ylh = profile.get("ylh_id") or ""
    if not re.fullmatch(r"YLH[A-Z]{2}\d{10}", ylh):
        errors.append(f"档案编号“{ylh}”格式不对，无法和小程序对上")

    ref = profile.get("miniprogram_ref") or {}
    customer_id = ref.get("customer_id") or ref.get("doc_id") or ""
    mode, raw = "create", {}
    if customer_id:
        raw = get_customer_raw(customer_id) or {}
        if not raw:
            errors.append("读不到小程序里已关联的记录（可能网络不通或记录已删除）")
        mode = "update"
    elif ylh:
        found = find_land_by_business_id(ylh)
        if found is None:
            errors.append("查询小程序失败，请检查网络后重试")
        elif found:
            customer_id, mode = found, "link_update"
            raw = get_customer_raw(found) or {}
            warnings.append(f"小程序里已有编号 {ylh} 的记录，这次会关联并更新它，不会新建")

    status_now = (raw.get("raw") or raw).get("status") if raw else ""
    updates, town, leaks, hidden = _public_text_updates(profile)
    errors += [f"去地名后仍有残留：{x}" for x in leaks]
    if not updates.get("title"):
        errors.append("档案没有标题")

    media = _media_candidates(profile, raw)
    n_img = len(media["existing_images"]) + sum(1 for x in media["images"] if x["selected"])
    if n_img == 0:
        warnings.append("没有可公开的照片，小程序会显示默认图")
    if not (updates.get("phone") or updates.get("wechat")):
        warnings.append("档案里没有电话和微信，客户解锁后看不到联系方式")
    _p, _u, price_note = split_price(profile)
    if price_note and not _p:
        warnings.append(f"价格“{price_note}”里没有数字，小程序的价格栏会空着")
    elif price_note:
        warnings.append(f"价格栏只写“{_p}{_u}”，补充说明“{price_note}”没有放进价格栏，需要的话请写进描述")
    elif profile.get("price") and not _u:
        warnings.append("价格没有单位，小程序会默认显示成“元/年”，请在档案里补上单位")
    if mode != "create" and status_now in ("已审核", "已发布"):
        warnings.append("这条记录已经上架，本次修改会直接在小程序上生效")
    if mode != "create" and status_now in ("已归档", "审核不通过"):
        warnings.append(f"当前状态是“{status_now}”，发布后会重新进入待审核")

    show = {
        "标题": updates.get("title", ""),
        "区位": town,
        "面积": f"{updates.get('industryArea', '')}{updates.get('industryUnit', '')}",
        "价格": f"{updates.get('price', '')}{updates.get('priceUnit', '')}",
        "流转方式": updates.get("transactionType", ""),
        "描述": updates.get("description", ""),
        "联系人": updates.get("ownerName", ""),
        "电话": _mask(updates.get("phone", "")),
        "微信": _mask(updates.get("wechat", "")),
    }
    other_fields = sorted(k for k in updates if k not in {
        "title", "description", "ownerName", "name", "phone", "ownerPhone", "wechat",
        "fullAddress", "address", "industryArea", "areaValue", "area", "industryUnit",
        "price", "priceUnit", "transactionType", "transferType"})
    return {
        "success": True, "profile_id": profile_id, "ylh_id": ylh, "mode": mode,
        "customer_id": customer_id, "status_now": status_now or "",
        "status_after": "待审核" if mode == "create" or status_now in ("已归档", "审核不通过", "待审核", "") else status_now,
        "fields": show, "other_field_count": len(other_fields), "hidden_places": hidden,
        "media": media, "errors": errors, "warnings": warnings,
        "can_publish": not errors,
    }


_TEMP_MEDIA_PREFIXES = ("wxfile://", "http://tmp/", "https://tmp/")


def _clean_media_list(items):
    """小程序素材列表清洗：丢掉手机本地临时路径，统一写成 {"url": ...}，去重。"""
    out, seen = [], set()
    for v in items if isinstance(items, list) else []:
        url = (v.get("url") or v.get("fileID")) if isinstance(v, dict) else v
        if not isinstance(url, str) or not url.strip():
            continue
        url = url.strip()
        if url.startswith(_TEMP_MEDIA_PREFIXES) or url in seen:
            continue
        seen.add(url)
        out.append({"url": url})
    return out


def _video_codec(path):
    """用 ffprobe 读视频编码，读不到返回空串。"""
    import subprocess
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True, timeout=60)
        return (r.stdout or "").strip().splitlines()[0].strip().lower() if r.stdout.strip() else ""
    except Exception:
        return ""


def _ensure_h264(src, ylh):
    """小程序播放器不支持 H.265/VP9/AV1：不是 H.264 的一律转成 H.264 mp4。"""
    import hashlib
    import subprocess
    src = Path(src)
    codec = _video_codec(src)
    if codec == "h264" and src.suffix.lower() in (".mp4", ".m4v"):
        return src, ".mp4"
    _MP_UPLOAD_TMP.mkdir(parents=True, exist_ok=True)
    out = _MP_UPLOAD_TMP / f"{ylh}_{hashlib.md5(str(src).encode()).hexdigest()[:10]}_h264.mp4"
    if out.exists() and out.stat().st_mtime >= src.stat().st_mtime and _video_codec(out) == "h264":
        return out, ".mp4"
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(src)]
    if codec == "h264":
        cmd += ["-c:v", "copy"]
    else:
        cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "medium", "-crf", "23"]
    cmd += ["-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if r.returncode != 0 or not out.exists() or _video_codec(out) != "h264":
        raise RuntimeError(f"视频转 H.264 失败：{(r.stderr or '').strip()[-200:]}")
    return out, ".mp4"


def _prepare_upload_file(item, ylh):
    """图片长边超过 1600 或不是 jpg 时转成 jpg；视频不是 H.264 时转码。返回本地待上传路径和后缀。"""
    src = Path(item["path"])
    if item["kind"] == "video":
        return _ensure_h264(src, ylh)
    w, h = item.get("width") or 0, item.get("height") or 0
    if src.suffix.lower() in (".jpg", ".jpeg") and max(w, h) <= MP_IMAGE_LONG_EDGE:
        return src, ".jpg"
    from PIL import Image, ImageOps
    _MP_UPLOAD_TMP.mkdir(parents=True, exist_ok=True)
    import hashlib
    out = _MP_UPLOAD_TMP / f"{ylh}_{hashlib.md5(str(src).encode()).hexdigest()[:10]}.jpg"
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((MP_IMAGE_LONG_EDGE, MP_IMAGE_LONG_EDGE))
        im.save(out, "JPEG", quality=85)
    return out, ".jpg"


def publish_to_miniprogram(profile_id, selected_paths=None):
    """正式发布：文字脱敏、上传勾选的素材、新建或更新小程序记录。新建一律进待审核。"""
    from api_wechat import (add_customer, update_customer, set_land_status,
                            upload_miniprogram_file, get_customer_raw)

    pv = preview_miniprogram_publish(profile_id)
    if not pv.get("success"):
        return pv
    if not pv["can_publish"]:
        return {"success": False, "error": "；".join(pv["errors"]), "preview": pv}
    profile = _load_profile(profile_id)
    ylh, mode, customer_id = pv["ylh_id"], pv["mode"], pv["customer_id"]
    media = pv["media"]

    # 勾选结果：没传就用预览默认勾选；传了只认候选里的路径
    cand = {x["path"]: x for x in media["images"] + media["videos"]}
    if selected_paths is None:
        chosen = [x for x in cand.values() if x["selected"]]
    else:
        chosen = [cand[p] for p in selected_paths if p in cand]
    chosen_imgs = [x for x in chosen if x["kind"] == "image"][:media["image_room"]]
    chosen_vids = [x for x in chosen if x["kind"] == "video"][:media["video_room"]]

    use_category_folder = _MP_USE_CATEGORY.get(profile.get("category") or "land", "场地信息")
    town = re.sub(r"[\\/:*?\"<>|\s]", "", pv["fields"].get("区位") or "")[:30]
    folder = f"发布及需求产业信息/{use_category_folder}/{ylh}_{town}"
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    uploaded, upload_errors = {}, []
    for idx, item in enumerate(chosen_imgs + chosen_vids, 1):
        try:
            local, suffix = _prepare_upload_file(item, ylh)
        except Exception as exc:
            what = "视频转码失败" if item["kind"] == "video" else "图片处理失败"
            upload_errors.append({"name": item["name"], "error": f"{what}：{exc}"})
            continue
        sub = "videos" if item["kind"] == "video" else "images"
        res = upload_miniprogram_file(local, f"{folder}/{sub}/{ylh}_{stamp}_{idx:02d}{suffix}",
                                      timeout=300 if item["kind"] == "video" else 120)
        if res.get("ok") and res.get("fileID"):
            uploaded[item["path"]] = res["fileID"]
        else:
            upload_errors.append({"name": item["name"], "error": res.get("error", "上传失败")})

    # 上传成功的先记到档案上，后面就算写记录失败，下次也不会重复上传
    now = arm._now()

    def _mark_uploaded(row):
        for m in row.get("media_files") or []:
            if isinstance(m, dict) and m.get("path") in uploaded:
                m["mp_fileid"] = uploaded[m["path"]]
                m["mp_uploaded_at"] = now
    if uploaded:
        _patch_profile(profile_id, _mark_uploaded)

    # 原有素材去掉手机临时路径（wxfile://、http://tmp/），和新上传的一起统一写成 {url: ...}
    new_imgs = [uploaded[x["path"]] for x in chosen_imgs if x["path"] in uploaded]
    new_vids = [uploaded[x["path"]] for x in chosen_vids if x["path"] in uploaded]
    images = _clean_media_list(list(media["raw_images"]) + new_imgs)
    videos = _clean_media_list(list(media["raw_videos"]) + new_vids)
    updates, _town, _leaks, _hidden = _public_text_updates(profile)
    if new_imgs or images != list(media["raw_images"]):
        updates["images"] = images
        if new_imgs and not media["existing_images"]:
            updates["image"] = new_imgs[0]
    if new_vids or videos != list(media["raw_videos"]):
        updates["videos"] = videos

    if mode == "create":
        data = dict(updates)
        use_category = _MP_USE_CATEGORY.get(profile.get("category") or "land", "场地信息")
        data.update(recordKind="resource", businessId=ylh, mediaCount=str(len(images) + len(videos)),
                    useCategory=use_category, landType=use_category)
        data.setdefault("type", updates.get("industryType") or use_category)
        data.setdefault("landLocation", updates.get("fullAddress", ""))
        fill_detail_content(data, {})
        res = add_customer(data)
        if not res.get("success"):
            _log_sync("publish_failed", profile_id=profile_id, error=res.get("error", ""),
                      uploaded=len(uploaded))
            return {"success": False, "error": res.get("error", "小程序新建失败"),
                    "uploaded": len(uploaded), "upload_errors": upload_errors}
        customer_id = (res.get("customer") or {}).get("id", "")
        status_after = "待审核"
    else:
        raw = get_customer_raw(customer_id) or {}
        inner = raw.get("raw") or raw
        if arm._safe_text(inner.get("phone") or inner.get("ownerPhone")):
            updates.pop("phone", None)
            updates.pop("ownerPhone", None)
        if arm._safe_text(inner.get("wechat")):
            updates.pop("wechat", None)
        others = sum(len(inner.get(k) or []) for k in ("idCards", "contracts", "businessLicenses")
                     if isinstance(inner.get(k), list))
        updates["mediaCount"] = str(others + len(images) + len(videos))
        fill_detail_content(updates, inner)
        res = update_customer(customer_id, updates)
        if not res.get("success"):
            _log_sync("publish_failed", profile_id=profile_id, customer_id=customer_id,
                      error=res.get("error", ""), uploaded=len(uploaded))
            return {"success": False, "error": res.get("error", "小程序更新失败"),
                    "uploaded": len(uploaded), "upload_errors": upload_errors}
        status_after = inner.get("status") or ""
        if status_after in ("已归档", "审核不通过", ""):
            st = set_land_status(customer_id, "待审核")
            if st.get("success"):
                status_after = "待审核"

    def _mark_published(row):
        ref = row.get("miniprogram_ref") or {}
        ref.update(customer_id=customer_id, doc_id=customer_id, ylh_id=ylh,
                   last_pushed_at=now, last_published_at=now, status=status_after)
        row["miniprogram_ref"] = ref
        row["source_channel"] = row.get("source_channel") or "agri_studio"
    _patch_profile(profile_id, _mark_published)
    _log_sync("publish_" + ("created" if mode == "create" else "updated"), profile_id=profile_id,
              customer_id=customer_id, ylh_id=ylh, status=status_after, images=len(images),
              videos=len(videos), uploaded=len(uploaded), upload_errors=len(upload_errors))
    return {"success": True, "created": mode == "create", "customer_id": customer_id,
            "status": status_after, "images": len(images), "videos": len(videos),
            "uploaded": len(uploaded), "upload_errors": upload_errors}


def delist_from_miniprogram(profile_id):
    """下架：把小程序记录改成“已归档”，以后可在小程序后台重新上架。"""
    from api_wechat import set_land_status

    profile = _load_profile(profile_id)
    if not profile:
        return {"success": False, "error": "未找到本地档案"}
    ref = profile.get("miniprogram_ref") or {}
    customer_id = ref.get("customer_id") or ref.get("doc_id") or ""
    if not customer_id.startswith("lands:"):
        return {"success": False, "error": "这份档案还没有发布到小程序"}
    res = set_land_status(customer_id, "已归档")
    if not res.get("success"):
        return {"success": False, "error": res.get("error", "下架失败")}

    def _mark(row):
        r = row.get("miniprogram_ref") or {}
        r.update(status="已归档", delisted_at=arm._now())
        row["miniprogram_ref"] = r
    _patch_profile(profile_id, _mark)
    _log_sync("delisted", profile_id=profile_id, customer_id=customer_id)
    return {"success": True, "customer_id": customer_id, "status": "已归档"}
