"""
增长事业部 · 数据模型
Lead, Campaign, CRM, Member, Conversion
"""
from dataclasses import dataclass, field
from typing import List, Optional
from enum import Enum


class LeadSource(Enum):
    DOUYIN = "douyin"
    WECHAT_CHANNELS = "wechat_channels"
    WECHAT = "wechat"
    MINIPROGRAM = "miniprogram"
    MANUAL = "manual"


class LeadStatus(Enum):
    NEW = "new"
    CONTACTED = "contacted"
    REPLIED = "replied"
    QUALIFIED = "qualified"
    CONVERTED = "converted"
    LOST = "lost"


class MemberTier(Enum):
    FREE = "free"
    SINGLE_PAY = "single_pay"
    MONTHLY = "monthly"
    YEARLY = "yearly"


@dataclass
class Lead:
    """线索"""
    lead_id: str = ""
    source: LeadSource = LeadSource.DOUYIN
    platform_user_id: str = ""
    platform_username: str = ""
    phone: str = ""
    wechat: str = ""
    content: str = ""           # 私信/评论内容
    intent: str = ""            # 意向（找地/卖地/咨询/其他）
    region: str = ""
    status: LeadStatus = LeadStatus.NEW
    assigned_to: str = ""       # 分配给哪个客服
    notes: str = ""
    created_at: str = ""
    updated_at: str = ""


@dataclass
class ReplyTask:
    """回复任务"""
    task_id: str = ""
    lead_id: str = ""
    platform: str = ""          # douyin / wechat_channels / wechat
    message_type: str = ""      # comment / dm
    original_text: str = ""
    reply_text: str = ""
    status: str = "pending"     # pending / sent / failed / reviewed
    feedback: str = ""
    created_at: str = ""


@dataclass
class Customer:
    """客户"""
    customer_id: str = ""
    name: str = ""
    phone: str = ""
    wechat: str = ""
    source: str = ""
    tier: MemberTier = MemberTier.FREE
    tags: List[str] = field(default_factory=list)
    total_spent: float = 0.0
    view_count: int = 0
    last_active: str = ""
    notes: str = ""
    created_at: str = ""
    updated_at: str = ""


@dataclass
class Conversion:
    """转化记录"""
    conversion_id: str = ""
    lead_id: str = ""
    customer_id: str = ""
    conversion_type: str = ""   # single_pay / monthly / yearly / deal
    amount: float = 0.0
    status: str = "pending"     # pending / success / refunded
    created_at: str = ""
