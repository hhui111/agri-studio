"""
审计中心 · 数据模型
AuditLog, Alert, CostRecord, EvolutionRule, IntelligenceAsset
"""
from dataclasses import dataclass, field
from typing import List, Optional
from enum import Enum


class AlertLevel(Enum):
    INFO = "info"
    WARN = "warn"
    CRITICAL = "critical"


class AuditEventType(Enum):
    CONTENT_REVIEW = "content_review"
    SECURITY_CHECK = "security_check"
    PAYMENT_CHECK = "payment_check"
    AUTOMATION_ANOMALY = "automation_anomaly"
    SYSTEM_ERROR = "system_error"


@dataclass
class AuditLog:
    """审计日志"""
    log_id: str = ""
    event_type: AuditEventType = AuditEventType.SECURITY_CHECK
    level: AlertLevel = AlertLevel.INFO
    source: str = ""           # 来源模块
    title: str = ""
    detail: str = ""
    resolved: bool = False
    created_at: str = ""


@dataclass
class Alert:
    """告警"""
    alert_id: str = ""
    level: AlertLevel = AlertLevel.WARN
    title: str = ""
    detail: str = ""
    source: str = ""
    ack: bool = False
    created_at: str = ""


@dataclass
class CostRecord:
    """成本记录"""
    record_id: str = ""
    category: str = ""         # api_call / model_inference / storage / compute
    service: str = ""          # doubao / seedream / seedance / edge_tts
    tokens_in: int = 0
    tokens_out: int = 0
    cost_estimate: float = 0.0
    created_at: str = ""


@dataclass
class EvolutionRule:
    """自进化规则"""
    rule_id: str = ""
    name: str = ""
    trigger_condition: str = ""
    action: str = ""
    priority: int = 0
    enabled: bool = True
    success_count: int = 0
    fail_count: int = 0
    created_at: str = ""


@dataclass
class IntelligenceAsset:
    """情报资产"""
    asset_id: str = ""
    source: str = ""           # exposure / research / manual
    title: str = ""
    content: str = ""
    value_score: float = 0.0   # 价值评分 0-100
    tags: List[str] = field(default_factory=list)
    reviewed: bool = False
    published_to_feishu: bool = False
    created_at: str = ""
