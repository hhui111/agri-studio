"""
土地事业部 · 数据模型
Resource, Order, Listing, CustomerProfile
"""
from dataclasses import dataclass, field, asdict
from typing import Optional, List
from enum import Enum


class ResourceType(Enum):
    LAND = "land"           # 土地
    WATER = "water"         # 水域
    FARMHOUSE = "farmhouse" # 农房
    FARM = "farm"           # 田园农场
    FACILITY = "facility"   # 农业设施
    DEMAND = "demand"       # 需求

class ResourceStatus(Enum):
    RAW = "raw"                     # 待采集
    CLEANING = "cleaning"           # 待清洗
    VERIFYING = "verifying"         # 待核验
    READY = "ready"                 # 待上架
    LISTED = "listed"               # 已上架
    PAY_PER_VIEW = "pay_per_view"   # 可单次付费
    MEMBER_ONLY = "member_only"     # 会员可见
    RECOMMENDED = "recommended"     # 高价值推荐
    IN_DEAL = "in_deal"             # 中介服务中
    EXPIRED = "expired"             # 已过期
    DELISTED = "delisted"           # 已下架

class OrderType(Enum):
    SINGLE_PAY = "single_pay"       # 单次付费
    MONTHLY = "monthly"             # 月度会员
    YEARLY = "yearly"               # 年度会员

class MemberTier(Enum):
    FREE = "free"
    MONTHLY = "monthly"
    YEARLY = "yearly"


@dataclass
class Resource:
    """农业资源信息商品"""
    ylh_id: str = ""
    resource_type: ResourceType = ResourceType.LAND
    status: ResourceStatus = ResourceStatus.RAW
    # 基础字段
    title: str = ""
    region: str = ""          # 所在地区
    address: str = ""         # 详细地址
    lat: float = 0.0
    lng: float = 0.0
    area: str = ""            # 面积
    price: str = ""           # 价格
    contact_name: str = ""
    phone: str = ""
    wechat: str = ""
    # 设施
    facilities: List[str] = field(default_factory=list)
    water_source: str = ""
    power: str = ""
    road: str = ""
    # 媒体
    images: List[str] = field(default_factory=list)
    videos: List[str] = field(default_factory=list)
    sensitive_images: List[str] = field(default_factory=list)
    # 来源
    source_platform: str = ""  # 抖音/视频号/微信
    source_link: str = ""
    # 运营
    completeness: float = 0.0   # 信息完整度 0-1
    trust_score: float = 0.0    # 可信度 0-1
    risk_level: str = "low"     # low/medium/high
    commodity_score: float = 0.0 # 信息商品评分
    view_count: int = 0
    pay_count: int = 0
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self):
        d = asdict(self)
        d["resource_type"] = self.resource_type.value
        d["status"] = self.status.value
        return d


@dataclass
class Order:
    """付费订单"""
    order_id: str = ""
    resource_id: str = ""
    customer_id: str = ""
    order_type: OrderType = OrderType.SINGLE_PAY
    amount: float = 0.0
    paid: bool = False
    paid_at: str = ""
    created_at: str = ""


@dataclass
class Member:
    """会员"""
    customer_id: str = ""
    tier: MemberTier = MemberTier.FREE
    view_quota: int = 0          # 剩余查看次数
    view_used: int = 0
    subscribed_resources: List[str] = field(default_factory=list)
    subscribed_regions: List[str] = field(default_factory=list)
    subscribed_types: List[str] = field(default_factory=list)
    start_at: str = ""
    expire_at: str = ""
    auto_renew: bool = False


@dataclass
class CustomerProfile:
    """客户档案"""
    customer_id: str = ""
    name: str = ""
    phone: str = ""
    wechat: str = ""
    id_card: str = ""
    identity: str = ""           # 资源方/需求方
    location: str = ""
    intent: str = ""             # 意向
    area_need: str = ""
    land_type: str = ""
    description: str = ""
    source: str = ""             # 来源平台
    status: str = "lead"         # lead/contacted/high_intent/deal/lost
    created_at: str = ""
    updated_at: str = ""


# 类型常量
TYPE_PREFIX = {"land": "TD", "water": "SY", "farmhouse": "NF", "farm": "TN", "facility": "SS", "demand": "XQ"}
TYPE_LABEL = {"land": "土地信息", "water": "水域信息", "farmhouse": "农房信息", "farm": "田园农场", "facility": "农业设施", "demand": "需求信息"}
