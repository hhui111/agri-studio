#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""立即跑一轮的季节、节气选题，以及最新政策文件的拉取与解读。

政策解读只使用列表页和正文页上连续出现的文字。拉不到正文时不编条款。
节气日期表只覆盖 2026 与 2027，表外年份不猜交节日。
"""
from __future__ import annotations

import json
import re
import ssl
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

CACHE_FILE = Path(__file__).resolve().parent / "data" / "content_loop" / "policy_feed_cache.json"
ROTATION_FILE = Path(__file__).resolve().parent / "data" / "content_loop" / "topic_rotation.json"
CACHE_TTL = timedelta(hours=6)
MAX_AGE_DAYS = 21

# 🛡️ 辉哥终局架构：3 梯队专业农业资产全生命周期顾问矩阵专属车道
# 第 1 梯队（抖音 #1 & 视频号 #1）：【客观实勘档案】—— 节约搜寻成本
# 第 2 梯队（抖音 #2 & 视频号 #2）：【产业规划与经营算盘】—— 论证项目可行性（坚决禁绝特产叫卖与吃播）
# 第 3 梯队（抖音 #3 & 视频号 #3）：【政策解读与合同避坑】—— 筑牢法律合规护栏（坚决禁绝买卖合同）
ACCOUNT_LANE_ORDER = {
    "douyin_1": ("inspection", "policy"),
    "wechat_1": ("inspection", "policy"),
    "douyin_2": ("feasibility", "inspection"),
    "wechat_2": ("feasibility", "inspection"),
    "douyin_3": ("compliance", "policy"),
    "wechat_3": ("compliance", "policy"),
}

LIST_PAGES = (
    ("中国政府网", "https://www.gov.cn/zhengce/zuixin.htm"),
    ("农业农村部", "https://www.moa.gov.cn/gk/zcfg/"),
    ("四川省农业农村厅", "http://nynct.sc.gov.cn/"),
)

AGRI_TERMS = (
    "农业", "农村", "耕地", "农田", "农机", "农资", "粮食", "土地", "乡村",
    "补贴", "种植", "养殖", "合作社", "高标准",
)
SKIP_LINK_TEXT = ("首页", "更多", "登录", "注册", "English", "繁体", "返回", "网站地图")

# 交节日与两份公开节气表一致，只取日期，不取时分。
SOLAR_TERMS = {
    2026: (
        (1, 5, "小寒"), (1, 20, "大寒"), (2, 4, "立春"), (2, 18, "雨水"),
        (3, 5, "惊蛰"), (3, 20, "春分"), (4, 5, "清明"), (4, 20, "谷雨"),
        (5, 5, "立夏"), (5, 21, "小满"), (6, 5, "芒种"), (6, 21, "夏至"),
        (7, 7, "小暑"), (7, 23, "大暑"), (8, 7, "立秋"), (8, 23, "处暑"),
        (9, 7, "白露"), (9, 23, "秋分"), (10, 8, "寒露"), (10, 23, "霜降"),
        (11, 7, "立冬"), (11, 22, "小雪"), (12, 7, "大雪"), (12, 22, "冬至"),
    ),
    2027: (
        (1, 5, "小寒"), (1, 20, "大寒"), (2, 4, "立春"), (2, 19, "雨水"),
        (3, 6, "惊蛰"), (3, 21, "春分"), (4, 5, "清明"), (4, 20, "谷雨"),
        (5, 6, "立夏"), (5, 21, "小满"), (6, 6, "芒种"), (6, 21, "夏至"),
        (7, 7, "小暑"), (7, 23, "大暑"), (8, 7, "立秋"), (8, 23, "处暑"),
        (9, 8, "白露"), (9, 23, "秋分"), (10, 8, "寒露"), (10, 23, "霜降"),
        (11, 7, "立冬"), (11, 22, "小雪"), (12, 7, "大雪"), (12, 22, "冬至"),
    ),
}

# 三大梯队专业资产全生命周期顾问选题库（实勘/规划算账/政策合规）
SEASON_ANGLES = {
    "spring": {
        "inspection": [
            ("春耕实勘档案：山地丘陵先测落差坡度和通行宽度", "进地先用测距仪量落差坡度、看机耕道能不能过5吨货车，再谈流转接手。", "落差坡度 → 道路宽度 → 现场实勘档案"),
            ("春耕实勘档案：平原连片地先验沙壤黏土与三相电容量", "进场先打土钻辨土壤质地、核变压器三相电余量，再谈连片承租。", "土质黏度 → 电力容量 → 现场实勘档案"),
            ("春耕实勘档案：排灌管网与水权自曝，现场瑕疵先行核实", "进地先看水源扬程和枯水期水压，地下管网走线与排涝走向先行核对。", "水源扬程 → 排灌走向 → 瑕疵说明书"),
        ],
        "feasibility": [
            ("春季产业规划：地块适种模型先算积温光照与排灌配套", "选品种前先对当地有效积温和土层厚度，千万别盲目跟风高价种养项目。", "积温光照 → 适种品种 → 产业规划模型"),
            ("春季经营算盘：连栋钢架大棚每平米造价与水肥折旧", "建棚前先拉钢材和薄膜明细账，每平米折旧分摊算透，再看现金流回正。", "大棚造价 → 折旧摊销 → 投资账本"),
            ("春季经营算盘：大宗粮经全周期投入产出与盈亏平衡点", "接地前先列农资人工与机耕亩均综合成本，算出保本单产和销售底价。", "亩均投入 → 盈亏平衡 → 投资收益测算"),
        ],
        "compliance": [
            ("春耕法律合规：坚守耕地红线，一般耕地非粮化排雷", "签合同前先核三区三线国土图斑，严禁在永久基本农田挖塘栽树建房。", "图斑核验 → 红线界定 → 政策排雷"),
            ("春耕法律合规：设施农用地看护房与硬化面积备案指引", "动工前必须走完村乡两级设施农用地备案，严把硬化比例不踩违建红线。", "设施备案 → 占地比例 → 合规指引"),
            ("春耕法律合规：土地流转合同违约责任与退租清算条款", "合同里先写明违约金计算标准与附着物退租清算机制，绝不留法务死角。", "违约罚则 → 资产清算 → 合同排雷"),
        ],
    },
    "summer": {
        "inspection": [
            ("雨季实勘档案：雨后进地先核积水排涝与道路承重", "雨后进场先看积水退不退、路基沉不沉，车进不进得去，再谈接手。", "排涝能力 → 路基承重 → 实勘档案"),
            ("汛期实勘档案：田间排灌渠系与周边过水断面核验", "汛期实勘先核田间排灌沟渠畅通度与下游过水断面，自曝防汛风险。", "排涝走向 → 过水断面 → 瑕疵说明书"),
            ("夏日实勘档案：高温高湿下大棚遮阳通风与电力负载", "进棚先测通风降温效率与排风扇电力负载，看变压器会不会带跳闸。", "通风散热 → 电力负荷 → 设施档案"),
        ],
        "feasibility": [
            ("夏播产业规划：多季轮作换茬适种模型与收益周期", "夏秋换茬先算土壤肥力消耗与轮作周期，别让地块闲置拉低年化收益。", "轮作模型 → 肥力折旧 → 规划测算"),
            ("夏日经营算盘：喷滴灌水肥一体化亩均造价与省工账", "铺管前先算水泵、主副管道与智能施肥机亩均摊销，算清节水省工回报期。", "水肥造价 → 节本省工 → 投资账本"),
            ("夏收经营算盘：冷链初加工与地头冷库投资回报测算", "建冷库前先测错峰上市溢价空间与冷库电费折旧，算出静态投资回收期。", "冷库造价 → 错峰溢价 → 投资收益测算"),
        ],
        "compliance": [
            ("夏季法律合规：防汛排涝责任界定与邻地排水纠纷排雷", "合同内必须明确自然水系导流与邻地排水纠纷处置权责，避免扯皮阻工。", "排水权属 → 纠纷排雷 → 合同约定"),
            ("夏日法律合规：农业设施用电合规申请与农业电价认定", "接电前务必持流转合同与备案表申请农业生产电价，严防违规用电处罚。", "电价属性 → 报装备案 → 合规指引"),
            ("夏收法律合规：农产品地头收购违约与定金罚则防坑指南", "签大宗订购单前核实定金罚则与免责事由，绝不签权责不对等的霸王条款。", "定金条款 → 违约责任 → 合同排雷"),
        ],
    },
    "autumn": {
        "inspection": [
            ("秋收实勘档案：机收进场路面宽度与桥涵承重核查", "收割前先测机耕道转弯半径与桥涵限重，确保大型收割机和拖车安全进出。", "道路宽度 → 桥涵承重 → 实勘档案"),
            ("秋季实勘档案：地块平整度与土壤墒情现场打样", "秋整地前现场测量田块落差与土层厚度，核实深松深翻作业条件。", "落差坡度 → 土壤墒情 → 实勘档案"),
            ("秋收实勘档案：烘干仓储配套与电网变压器容量现场核实", "粮入库前先查周边烘干塔运距和三相电负荷，自曝运力瓶颈。", "烘干配套 → 电力负荷 → 瑕疵说明书"),
        ],
        "feasibility": [
            ("秋整产业规划：秋冬越冬作物适种模型与效益论证", "种越冬茬前先论证耐寒极限与地膜投入，严防冻害导致全年亏损。", "抗寒模型 → 地膜成本 → 产业规划"),
            ("秋收经营算盘：烘干设备与原粮仓储自建代加工账本", "投烘干线前对账自建折旧与外包代加工费，算出规模临界点保本吨数。", "设备折旧 → 吨粮成本 → 投资账本"),
            ("秋后经营算盘：千亩连片规模化机耕农机折旧与燃油成本", "规模流转先核算自有农机利用率与燃油人工消耗，压降亩均作业成本。", "农机折旧 → 亩均单耗 → 盈亏平衡"),
        ],
        "compliance": [
            ("秋季法律合规：秋收秸秆禁烧责任与环保综合利用合规", "流转合同中切记约定秸秆还田清运责任，防范环保连带处罚风险。", "环保责任 → 权责划分 → 合规指引"),
            ("秋后法律合规：土地流转租金递增机制与长周期调价排雷", "长期合同务必写明租金分段调整公式或固定递增幅，严防地租暴涨违约。", "租金递增 → 调价机制 → 合同排雷"),
            ("秋整法律合规：农田水利骨干工程占用与补偿红线核验", "动工前核实高标准农田水利红线，严禁破坏或擅自改动集体渠系管网。", "水利红线 → 破坏赔偿 → 政策排雷"),
        ],
    },
    "winter": {
        "inspection": [
            ("冬闲实勘档案：越冬大棚保温骨架抗雪压与除雪通道", "下雪前现场核查钢架管径厚度与防雪滑移间距，排查大棚坍塌隐患。", "骨架抗压 → 除雪通道 → 实勘档案"),
            ("冬闲实勘档案：枯水期水源井深水压与地热地下水质", "冬季现场测试打井出水量与水质盐碱度，核实来年春灌水质保障。", "水源井深 → 水质测定 → 瑕疵说明书"),
            ("冬闲实勘档案：地下冻土层厚度与机械深松作业面测量", "封冻前实测地温和冻土层深度，记录地块越冬真实物理基础参数。", "冻土厚度 → 地温监测 → 实勘档案"),
        ],
        "feasibility": [
            ("越冬产业规划：日光温室反季节高附加值作物种植模型", "上反季节前测算增温能耗与上市期产地价差，拒绝高能耗低回报项目。", "增温能耗 → 季节差价 → 产业规划"),
            ("冬闲经营算盘：温室双层保温被与热风炉改造成本测算", "改造保暖前拉齐保温被平方价与电热炉能耗折旧，算出单棚增产回本期。", "改造投入 → 产出增量 → 投资账本"),
            ("冬春经营算盘：整地改良有机肥与微生物菌剂投入回报率", "土壤培肥前核算有机肥吨价与连续三年增产斜率，合理规划中长期ROI。", "土壤改良 → 增产回报 → 投资收益测算"),
        ],
        "compliance": [
            ("冬闲法律合规：设施农业冬季用火用电消防安全责任界定", "看护房与温室加热必须明确消防主体责任，配齐灭火设备并完成备案。", "消防备案 → 安全责任 → 合规指引"),
            ("冬闲法律合规：农村集体土地流转履约保证金设立与退还", "签约务必设立第三方监管的履约保证金，明确违约扣除与期满退还条件。", "履约担保 → 保证金退还 → 合同排雷"),
            ("冬闲法律合规：耕地“进出平衡”与林地湿地用途管制政策解读", "开发地块前严核林业或自然资源红线，禁止未批先占或违规变更地类用途。", "地类红线 → 进出平衡 → 政策排雷"),
        ],
    },
}

SOLAR_CHECKS = {
    "霜降": ("霜降前，粮食归仓先核烘干和仓容", "霜降是{date}。归仓前先核烘干能力和仓容，别只看收了多少。"),
    "寒露": ("寒露后，粮食收获先核天气和运力", "寒露是{date}。抢收前先看天气窗口和车能不能进地。"),
    "秋分": ("秋分后，粮食收获先核进度和烘干", "秋分是{date}。先看收到哪一步、粮往哪烘干。"),
    "立冬": ("立冬前，大棚种植先核保温和用电", "立冬是{date}。封棚前先核保温和电够不够。"),
    "小雪": ("小雪前，大棚种植先核雪压和排水", "小雪是{date}。降温前先看棚架和棚外排水。"),
    "大雪": ("大雪前，大棚种植先核除雪和用电", "大雪是{date}。先定谁除雪、电热会不会把闸带跳。"),
    "冬至": ("冬至前后，大棚种植先核夜间保温", "冬至是{date}。夜温下去之前先核棚是否关严。"),
    "立春": ("立春后，土地春耕先核水和路", "立春是{date}。进场前先看水和路通不通。"),
    "雨水": ("雨水前后，土地春耕先核积水和种子", "雨水是{date}。先看田里积水退了没有，再对种子。"),
    "惊蛰": ("惊蛰后，种植备耕先核农资到货", "惊蛰是{date}。先问种子肥料什么时候到场。"),
    "清明": ("清明前后，种植播种先核墒情", "清明是{date}。下种前先看土湿不湿、能不能进机械。"),
    "谷雨": ("谷雨前后，种植播种先核天气窗口", "谷雨是{date}。连阴之前先把该播的窗口对清。"),
    "立夏": ("立夏后，种植管理先核排灌", "立夏是{date}。升温前先看水进得来、排得出去。"),
    "芒种": ("芒种前后，粮食抢种先核机械和天气", "芒种是{date}。先对机械和天气，再决定哪一天进地。"),
    "夏至": ("夏至后，种植管理先核高温和浇水", "夏至是{date}。最热之前先看浇水从哪来。"),
    "大暑": ("大暑前后，种植管理先核通风和排涝", "大暑是{date}。先看棚能不能通风、田能不能排水。"),
    "立秋": ("立秋后，粮食管理先核病虫和收获期", "立秋是{date}。先看长势，再对收获大概落在哪一段。"),
    "处暑": ("处暑后，粮食收获先核晾晒和运力", "处暑是{date}。先问晾得下、运得出，再开收。"),
    "白露": ("白露后，粮食收获先核夜温和烘干", "白露是{date}。昼夜温差拉开后先核烘干。"),
}


def season_of(day: date) -> str:
    month = day.month
    if month in (2, 3, 4):
        return "spring"
    if month in (5, 6, 7):
        return "summer"
    if month in (8, 9, 10):
        return "autumn"
    return "winter"


def active_solar_term(day: date) -> Optional[Dict[str, Any]]:
    """交节前 2 天到交节后 5 天算本条节气窗。没有表的年份返回空。"""
    table = SOLAR_TERMS.get(day.year)
    if not table:
        return None
    chosen = None
    for month, dom, name in table:
        term_day = date(day.year, month, dom)
        delta = (day - term_day).days
        if -2 <= delta <= 5 and (chosen is None or abs(delta) < abs(chosen["delta_days"])):
            chosen = {"name": name, "date": term_day.isoformat(), "delta_days": delta}
    return chosen


def _audience_of(account_key: str, lane: Optional[str] = None) -> str:
    if lane in ("inspection", "feasibility", "compliance"):
        return lane
    if account_key in ("douyin_2", "wechat_2"):
        return "feasibility"
    if account_key in ("douyin_3", "wechat_3"):
        return "compliance"
    return "inspection"


def _season_bank(day: date, audience: str) -> List[Any]:
    return list((SEASON_ANGLES.get(season_of(day)) or {}).get(audience) or [])


def _season_used_index(round_state: Dict[str, Any], audience: str) -> int:
    used_map = round_state.get("season_used") or {}
    if not isinstance(used_map, dict):
        return 0
    try:
        return int(used_map.get(audience) or 0)
    except (TypeError, ValueError):
        return 0


def _season_open(account_key: str, day: date, round_state: Dict[str, Any], lane: Optional[str] = None) -> bool:
    """按账号或车道核查是否仍有未使用的专业资产选题。"""
    audience = _audience_of(account_key, lane=lane)
    if _season_used_index(round_state, audience) < len(_season_bank(day, audience)):
        return True
    all_audiences = ("inspection", "feasibility", "compliance")
    return any(_season_used_index(round_state, aud) < len(_season_bank(day, aud)) for aud in all_audiences)


def lanes_for_account(account_key: str, round_state: Dict[str, Any], day: date) -> List[str]:
    """按这个号自己的游标排车道。政策一轮一条；三大梯队车道按各自题库轮换。"""
    order = ACCOUNT_LANE_ORDER.get(account_key) or ("inspection", "policy")
    rotation = round_state.get("rotation") if isinstance(round_state.get("rotation"), dict) else {}
    try:
        cursor = int((rotation or {}).get(account_key) or 0) % len(order)
    except (TypeError, ValueError):
        cursor = 0
    taken = set(round_state.get("lanes") or [])
    available: List[str] = []
    for lane in order[cursor:] + order[:cursor]:
        if lane in ("policy", "solar_term") and lane in taken:
            continue
        if lane in ("inspection", "feasibility", "compliance") and not _season_open(account_key, day, round_state, lane=lane):
            continue
        if lane == "season" and not _season_open(account_key, day, round_state):
            continue
        available.append(lane)
    return available


def advance_rotation(account_key: str, lane: str, round_state: Dict[str, Any]) -> None:
    """真实资源当天不调用这里，所以不消耗这个号的游标。"""
    order = ACCOUNT_LANE_ORDER.get(account_key)
    if not order or lane not in order:
        return
    rotation = round_state.get("rotation")
    if not isinstance(rotation, dict):
        rotation = {}
        round_state["rotation"] = rotation
    rotation[account_key] = (order.index(lane) + 1) % len(order)
    round_state["rotation_dirty"] = True


def load_topic_rotation(path: Optional[Path] = None) -> Dict[str, int]:
    target = Path(path) if path else ROTATION_FILE
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(raw, dict):
        return {}
    loaded: Dict[str, int] = {}
    for key, order in ACCOUNT_LANE_ORDER.items():
        if key not in raw:
            continue
        try:
            loaded[key] = int(raw[key]) % len(order)
        except (TypeError, ValueError):
            continue
    return loaded


def save_topic_rotation(rotation: Dict[str, Any], path: Optional[Path] = None) -> None:
    target = Path(path) if path else ROTATION_FILE
    payload: Dict[str, int] = {}
    for key, order in ACCOUNT_LANE_ORDER.items():
        if key not in (rotation or {}):
            continue
        try:
            payload[key] = int(rotation[key]) % len(order)
        except (TypeError, ValueError):
            continue
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def season_candidate(
    account_key: str,
    day: date,
    round_state: Dict[str, Any],
    offset: int = 0,
    audience: Optional[str] = None,
    lane: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """只读本轮已用角度。支持三大梯队专业资产车道（实勘/规划算账/政策合规）。"""
    valid_audiences = ("inspection", "feasibility", "compliance")
    if audience not in valid_audiences:
        audience = _audience_of(account_key, lane=lane)
    bank = _season_bank(day, audience)
    if not bank:
        return None
    index = _season_used_index(round_state, audience) + int(offset or 0)
    if index < 0 or index >= len(bank):
        return None
    title, hook, structure = bank[index]
    candidate = _candidate(
        lane=audience if audience in valid_audiences else "season",
        title=title,
        hook=hook,
        structure=structure,
        reason=f"{audience}车道专业顾问选题",
        source_signal="专业农业资产全生命周期顾问",
        level="tier_matrix",
        generation_mode="professional_consulting",
        source={
            "type": audience,
            "title": title,
            "excerpt": hook,
            "published_at": day.isoformat(),
        },
    )
    candidate["season_audience"] = audience
    candidate["season_next_index"] = index + 1
    return candidate


def solar_candidate(day: date) -> Optional[Dict[str, Any]]:
    term = active_solar_term(day)
    if not term:
        return None
    template = SOLAR_CHECKS.get(term["name"])
    if not template:
        title = f"{term['name']}前后，农业农时先核这一项"
        hook = f"{term['name']}是{term['date']}。先核当地这一季要做的那一件事，再决定进不进地。"
    else:
        title, hook = template
        hook = hook.format(date=term["date"])
    return _candidate(
        lane="solar_term",
        title=title,
        hook=hook,
        structure="节气日期 → 一个核对动作 → 评论区留作物和地区",
        reason="节气窗口",
        source_signal="节气窗口",
        level="solar_term",
        generation_mode="checklist",
        source={
            "type": "solar_term",
            "title": term["name"],
            "published_at": term["date"],
            "excerpt": hook,
        },
    )


def _candidate(lane, title, hook, structure, reason, source_signal, level, generation_mode, source) -> Dict[str, Any]:
    return {
        "rank": 0,
        "title": title,
        "hook_first3s": hook,
        "structure": structure,
        "solves": "选题多样性",
        "reason": reason,
        "source_signal": source_signal,
        "content_kind": "knowledge",
        "ylh_id": "",
        "lane": lane,
        "selection_score": 72,
        "selection_reasons": [reason],
        "evidence_manifest": {
            "level": level,
            "generation_mode": generation_mode,
            "interpretation": {
                "boundary": "只讲核对动作或页面原句，不补条款号、金额和亩数",
            },
            "sources": [source],
        },
    }


class _LinkParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links: List[Dict[str, str]] = []
        self._href = ""
        self._buf: List[str] = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "a":
            return
        href = ""
        for key, value in attrs:
            if key.lower() == "href" and value:
                href = value.strip()
        self._href = href
        self._buf = []

    def handle_data(self, data):
        if self._href:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if tag.lower() != "a" or not self._href:
            return
        text = re.sub(r"\s+", "", "".join(self._buf))
        if text:
            self.links.append({"href": self._href, "text": text})
        self._href = ""
        self._buf = []


def _host_allowed(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return bool(host) and (host == "gov.cn" or host.endswith(".gov.cn"))


def _parse_date(text: str) -> str:
    match = re.search(r"(20\d{2})[-年/](\d{1,2})[-月/](\d{1,2})", text or "")
    if not match:
        match = re.search(r"t(20\d{2})(\d{2})(\d{2})", text or "")
    if not match:
        return ""
    year, month, day = int(match.group(1)), int(match.group(2)), int(match.group(3))
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return ""


def _strip_html(html: str) -> str:
    cleaned = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", html or "")
    cleaned = re.sub(r"(?is)<[^>]+>", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _excerpt_from_html(html: str) -> str:
    text = _strip_html(html)
    parts = re.split(r"[。！？]", text)
    for part in parts:
        sentence = part.strip()
        if 16 <= len(sentence) <= 120 and any(term in sentence for term in AGRI_TERMS):
            return sentence
    return ""


def pull_latest_policies(
    fetcher: Callable[[str], str],
    today: Optional[date] = None,
    max_age_days: int = MAX_AGE_DAYS,
    list_pages: Sequence[Sequence[str]] = LIST_PAGES,
) -> List[Dict[str, Any]]:
    """从白名单列表页拉农业政策，并打开正文页摘一句原句。"""
    today = today or date.today()
    found: List[Dict[str, Any]] = []
    seen = set()
    article_fetches = 0
    for org, list_url in list_pages:
        if article_fetches >= 6 or len([row for row in found if row.get("excerpt")]) >= 3:
            break
        try:
            html = fetcher(list_url) or ""
        except Exception:
            continue
        parser = _LinkParser()
        try:
            parser.feed(html)
        except Exception:
            continue
        for link in parser.links:
            if article_fetches >= 6 or len([row for row in found if row.get("excerpt")]) >= 3:
                break
            text = link["text"]
            if len(text) < 8 or any(skip in text for skip in SKIP_LINK_TEXT):
                continue
            if not any(term in text for term in AGRI_TERMS):
                continue
            url = urljoin(list_url, link["href"])
            if not url.startswith(("http://", "https://")) or not _host_allowed(url):
                continue
            if url in seen:
                continue
            seen.add(url)
            published = _parse_date(text) or _parse_date(url)
            fresh_list = any(token in list_url for token in ("zuixin", "zcfg", "tzgg"))
            if published:
                age = (today - date.fromisoformat(published)).days
                if age < 0 or age > max_age_days:
                    continue
            elif not fresh_list:
                continue
            try:
                article = fetcher(url) or ""
            except Exception:
                article = ""
            article_fetches += 1
            excerpt = _excerpt_from_html(article)
            body_date = _parse_date(_strip_html(article)[:400])
            if body_date:
                published = body_date
                age = (today - date.fromisoformat(published)).days
                if age < 0 or age > max_age_days:
                    continue
            found.append({
                "org": org,
                "title": text[:80],
                "url": url,
                "list_url": list_url,
                "published_at": published,
                "excerpt": excerpt,
                "fetched_at": datetime.now().isoformat(timespec="seconds"),
            })
    found.sort(key=lambda row: (1 if row.get("excerpt") else 0, str(row.get("published_at") or "")), reverse=True)
    return found[:3]


def interpret_policy(doc: Dict[str, Any]) -> Dict[str, Any]:
    """解读只复述摘到的原句。没有原句就只报标题，并标明不能当条款用。"""
    excerpt = str(doc.get("excerpt") or "").strip()
    title = str(doc.get("title") or "").strip()
    org = str(doc.get("org") or "发布机关")
    published = str(doc.get("published_at") or "")
    when = published or "发布日期以页面为准"
    if excerpt and excerpt in _strip_html(excerpt):
        quoted = excerpt
        status = "excerpt"
        level = "official_source"
        hook = f"{org}{when}这份文件，页面原句是：{quoted}"
        boundary = "只转述页面原句，不补条款号、金额、亩数和适用主体"
    else:
        quoted = ""
        status = "title_only"
        level = "policy_title_only"
        hook = f"{org}{when}只读到标题《{title[:24]}》。正文没取到，本条不讲条款。"
        boundary = "只有标题，不能当成已解读的政策条款"
    candidate = _candidate(
        lane="policy",
        title=f"农业政策核对：{title[:22]}",
        hook=hook[:180],
        structure="文件名称和日期 → 页面原句 → 对不上就不套用",
        reason="最新政策文件拉取解读",
        source_signal="最新政策文件",
        level=level,
        generation_mode="excerpt_bound" if status == "excerpt" else "title_only",
        source={
            "type": "official_policy",
            "title": title,
            "author": org,
            "source_url": doc.get("url") or "",
            "list_url": doc.get("list_url") or "",
            "published_at": published,
            "excerpt": quoted,
            "fetched_at": doc.get("fetched_at") or "",
        },
    )
    candidate["interpretation_status"] = status
    candidate["evidence_manifest"]["interpretation"]["boundary"] = boundary
    return candidate


def latest_policy_candidate(
    used_titles: set,
    title_taken: Callable[[str], bool],
    today: Optional[date] = None,
    fetcher: Optional[Callable[[str], str]] = None,
    cache_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    docs = _load_cached_policies(cache_path or CACHE_FILE, today or date.today())
    if docs is None:
        pulled = pull_latest_policies(fetcher or _http_get, today=today or date.today())
        docs = [row for row in pulled if str(row.get("excerpt") or "").strip()]
        if docs:
            _write_cache(cache_path or CACHE_FILE, docs)
    for doc in docs:
        candidate = interpret_policy(doc)
        title = str(candidate.get("title") or "")
        if not title or title in used_titles or title_taken(title):
            continue
        if candidate.get("interpretation_status") != "excerpt":
            continue
        return candidate
    return None


def _load_cached_policies(path: Path, today: date) -> Optional[List[Dict[str, Any]]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        fetched = datetime.fromisoformat(str(payload.get("fetched_at") or ""))
    except Exception:
        return None
    if datetime.now() - fetched > CACHE_TTL:
        return None
    docs = payload.get("documents")
    if not isinstance(docs, list) or not docs:
        return None
    fresh = []
    for doc in docs:
        if not isinstance(doc, dict):
            continue
        published = str(doc.get("published_at") or "")
        if published:
            try:
                age = (today - date.fromisoformat(published)).days
            except ValueError:
                continue
            if age < 0 or age > MAX_AGE_DAYS:
                continue
        fresh.append(doc)
    return fresh


def _write_cache(path: Path, docs: List[Dict[str, Any]]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "fetched_at": datetime.now().isoformat(timespec="seconds"),
            "documents": docs,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        return


def _http_get(url: str, timeout: int = 6, max_bytes: int = 400_000) -> str:
    request = Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; YulinghuiPolicyFeed/1.0; +https://www.gov.cn)",
        "Accept": "text/html,application/xhtml+xml",
    })
    context = ssl.create_default_context()
    with urlopen(request, timeout=timeout, context=context) as response:
        final_url = response.geturl()
        if not _host_allowed(final_url):
            raise ValueError("policy fetch left gov.cn")
        raw = response.read(max_bytes)
        declared = response.headers.get_content_charset() or ""
    for encoding in (declared, "utf-8", "gb18030"):
        if not encoding:
            continue
        try:
            return raw.decode(encoding)
        except Exception:
            continue
    return raw.decode("utf-8", errors="ignore")
