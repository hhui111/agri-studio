# -*- coding: utf-8 -*-
"""文稿目录路径的集中配置。规则真源：~/Documents/00_存储总规则.md

新代码要往文稿里写文件时，从这里取路径，不要再写死。
- 现有文件夹不改名，这里的名称必须和磁盘上的文件夹一致。
- 新增常量前先确认总规则里有这个位置，不要新建同义文件夹。
- AGRI_DOCUMENTS_ROOT 可以覆盖文稿根目录，用于测试隔离。
"""
import os
from pathlib import Path

_override = os.environ.get("AGRI_DOCUMENTS_ROOT", "").strip()
DOCUMENTS_ROOT = Path(_override).expanduser() if _override else Path.home() / "Documents"

# ========== 各机器人文件夹名称 ==========
RESOURCE_FOLDER = "农业产业资源管理（Agri Resource）"
MATRIX_FOLDER = "账号管理与视频分发（Agri Matrix）"
SHORT_DRAMA_FOLDER = "产业短剧平台（Short Drama）"
FOREIGN_TRADE_FOLDER = "外贸经营管理（Lao W）"
LABOR_FOLDER = "造价管理（Cost Management）"
XIAOYU_FOLDER = "业务统筹（Xiaoyu）"
CONVERSION_FOLDER = "微信客户维护（Client Conversion）"
VIDEO_OPS_FOLDER = "短视频运营助手（Video Ops）"
EVOLUTION_FOLDER = "00_系统复盘与进化"

# ========== 各机器人根目录 ==========
RESOURCE_ROOT = DOCUMENTS_ROOT / RESOURCE_FOLDER
MATRIX_ROOT = DOCUMENTS_ROOT / MATRIX_FOLDER
SHORT_DRAMA_ROOT = DOCUMENTS_ROOT / SHORT_DRAMA_FOLDER
FOREIGN_TRADE_ROOT = DOCUMENTS_ROOT / FOREIGN_TRADE_FOLDER
LABOR_ROOT = DOCUMENTS_ROOT / LABOR_FOLDER
XIAOYU_ROOT = DOCUMENTS_ROOT / XIAOYU_FOLDER
CONVERSION_ROOT = DOCUMENTS_ROOT / CONVERSION_FOLDER
VIDEO_OPS_ROOT = DOCUMENTS_ROOT / VIDEO_OPS_FOLDER
EVOLUTION_ROOT = DOCUMENTS_ROOT / EVOLUTION_FOLDER

# ========== 农业产业资源管理（AR）==========
RESOURCE_ASSET_ROOT = RESOURCE_ROOT / "01_产业资源资产库"

# ========== 账号管理与视频分发（AM）==========
# 成片和封面的正式位置。AR 的 04_混剪成片与发布记录 只留发布记录和成片路径。
MATRIX_VIDEO_DIR = MATRIX_ROOT / "04_成片与矩阵发布" / "03_成品视频库"
MATRIX_COVER_DIR = MATRIX_ROOT / "04_成片与矩阵发布" / "04_成片专属封面库"
MATRIX_SHOTS_ROOT = MATRIX_ROOT / "03_分镜与素材资产"
STOCK_MATRIX_ROOT = MATRIX_SHOTS_ROOT / "三大素材库专区"
STOCK_RESERVE_DIR = STOCK_MATRIX_ROOT / "04_未用高质储备资产库"

# ========== 产业短剧平台（SD）==========
SHORT_DRAMA_PROJECTS = SHORT_DRAMA_ROOT / "01_项目库 (Projects)"
SHORT_DRAMA_HANDOVER = SHORT_DRAMA_ROOT / "03_运营交接与发布箱 (Handover_To_Matrix)"

# ========== 外贸经营管理（FT）==========
SOCIAL_PATROL_DIR = FOREIGN_TRADE_ROOT / "08_自动化" / "social_patrol"
QUOTE_PI_DIR = FOREIGN_TRADE_ROOT / "04_报价单与PI账册"
FT_OPS_LEDGER = FOREIGN_TRADE_ROOT / "07_运行台账与过程记录" / "ft_ops.json"
UQD_QUOTE_TEMPLATE = FOREIGN_TRADE_ROOT / "09_买家数据库与客拓SOP" / "客拓SOP与破冰话术" / "UQD_英文报价单模板_20260814.md"

# ========== 造价管理（LB）==========
LABOR_PROJECTS_ROOT = LABOR_ROOT / "03_在建项目卷宗"

# ========== 微信客户维护（CC）==========
CLOSED_DEALS_PLAYBOOK = CONVERSION_ROOT / "02_客户资产与线索管理" / "CLOSED_DEALS_PLAYBOOK.jsonl"
