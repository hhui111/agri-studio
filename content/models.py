"""
内容事业部 · 数据模型
Script, VideoTask, PublishTask, ContentAsset, PlantingRecord
"""
from dataclasses import dataclass, field
from typing import List, Optional
from enum import Enum


class ScriptType(Enum):
    AGRI_TECH = "agri_tech"       # 农技知识
    POLICY = "policy"              # 政策解读
    PROMO = "promo"                # 宣传片
    HOTSPOT = "hotspot"            # 热点追踪
    PLANTING = "planting"          # 种植日记


class VideoStatus(Enum):
    DRAFT = "draft"
    SCRIPTING = "scripting"
    GENERATING = "generating"
    REVIEW = "review"
    READY = "ready"
    PUBLISHED = "published"
    FAILED = "failed"


@dataclass
class Script:
    """视频脚本"""
    script_id: str = ""
    script_type: ScriptType = ScriptType.AGRI_TECH
    title: str = ""
    cover_text: str = ""
    hook: str = ""           # 开头钩子
    content: str = ""        # 正文
    ending: str = ""         # 结尾
    hashtags: List[str] = field(default_factory=list)
    video_prompts: List[str] = field(default_factory=list)
    source_topic: str = ""   # 选题来源
    source_url: str = ""
    created_at: str = ""


@dataclass
class VideoTask:
    """视频生产任务"""
    task_id: str = ""
    script_id: str = ""
    status: VideoStatus = VideoStatus.DRAFT
    # 素材
    image_paths: List[str] = field(default_factory=list)
    video_clips: List[str] = field(default_factory=list)
    bgm_path: str = ""
    # TTS 配置
    voice_role_id: str = ""
    avatar_name: str = ""
    driving_video: str = ""
    # 字幕/封面
    subtitle_style: dict = field(default_factory=dict)
    cover_config: dict = field(default_factory=dict)
    ending_config: dict = field(default_factory=dict)
    transition_style: str = "all"
    # 输出
    output_path: str = ""
    duration: float = 0.0
    created_at: str = ""
    updated_at: str = ""


@dataclass
class PublishTask:
    """发布任务"""
    task_id: str = ""
    video_task_id: str = ""
    platform: str = "douyin"    # douyin / wechat_channels
    account_id: str = ""
    title: str = ""
    description: str = ""
    hashtags: List[str] = field(default_factory=list)
    cover_image: str = ""
    schedule_time: str = ""
    status: str = "pending"     # pending / published / failed
    platform_url: str = ""
    metrics: dict = field(default_factory=dict)
    created_at: str = ""


@dataclass
class ContentAsset:
    """内容素材"""
    asset_id: str = ""
    name: str = ""
    path: str = ""
    asset_type: str = ""       # image / video / audio / avatar / driving
    tags: List[str] = field(default_factory=list)
    source: str = ""           # hotspot / planting / uploaded / generated
    created_at: str = ""


@dataclass
class PlantingRecord:
    """瓜菜日记种植记录"""
    record_id: str = ""
    crop_name: str = ""        # 作物名称
    plant_date: str = ""       # 播种时间
    location: str = ""         # 种植位置
    method: str = ""           # 种植方式
    area: str = ""             # 种植面积
    quantity: int = 0          # 种植数量
    current_quantity: int = 0  # 当前数量
    survival_rate: float = 0.0 # 成活率
    # 农事记录
    waterings: List[dict] = field(default_factory=list)
    fertilizings: List[dict] = field(default_factory=list)
    photos: List[str] = field(default_factory=list)
    weather: List[dict] = field(default_factory=list)
    tasks: List[dict] = field(default_factory=list)
    timeline: List[dict] = field(default_factory=list)
    notes: str = ""
    created_at: str = ""
    updated_at: str = ""
