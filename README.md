# Agri Studio（8899 农业信息与智能内容工作台）

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3.1-000000?logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![Remotion](https://img.shields.io/badge/Remotion-Video--as--Code-0B84F3)](https://www.remotion.dev/)
[![Tests](https://img.shields.io/badge/Tests-357%20pytest%20suites-2EA44F)](tests/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Agri Studio** 是一套面向现代农业运营、AI 媒体内容量产、多平台矩阵发布、土地流转与产业资源协同的全栈智能工作台（默认服务端口 `8899`）。系统以 **Flask 模块化后端 + 34 个业务页签前端 + Remotion 视频代码化渲染 + 安全水闸人工审批机制** 为核心，将“选题热点 → 文案与语音合成 → AI 生图/视频/短剧制作 → 质量门禁评审 → 多平台矩阵发布 → 客户转化与复盘审计”打通为完整闭环。

> **开源说明**：本仓库为全新脱敏公开版，仅包含核心源码、前端页面、视频渲染模板及自动化测试套件，不含任何真实业务数据、数据库、API 密钥、代理配置或商务机密。

---

## 目录

- [系统架构一览](#系统架构一览)
- [核心功能矩阵](#核心功能矩阵)
- [快速开始](#快速开始)
- [环境变量配置](#环境变量配置)
- [目录结构](#目录结构)
- [文档导航](#文档导航)
- [运行测试](#运行测试)
- [安全与合规边界](#安全与合规边界)
- [开源协议](#开源协议)

---

## 系统架构一览

```mermaid
flowchart TB
    UI["Web 工作台前端 (web/tabs · 34 个业务页签)"] --> API["Flask 主服务 (agri_studio.py · :8899)"]
    MCP["MCP 服务入口 (agri_studio_mcp.py)"] --> API

    API --> M1["内容与选题引擎<br/>api_daily_ops / api_topic / api_content_loop / weekly_content_planner"]
    API --> M2["AI 媒体与短剧工坊<br/>api_ai_media_generation / api_video / api_short_drama / remotion_ending"]
    API --> M3["矩阵发布与运营增长<br/>api_matrix_publish / api_creator / api_browser_publish / growth"]
    API --> M4["农业产业与商业引擎<br/>api_agri / land / api_resource_management / api_foreign_trade / blueprints"]
    API --> M5["安全水闸与行为审计<br/>api_security_gate / audit / ceo / compliance_guard"]

    M2 --> EXT1["多模态模型 & 渲染<br/>Volcengine Ark / Lightning / FFmpeg / TTS"]
    M3 --> EXT2["社媒与协作通道<br/>抖音 / 视频号 / 微信 / 飞书"]
    M5 --> GATE["人工审批水闸<br/>对外发布 / 商务发信 / 敏感操作拦截"]
```

---

## 核心功能矩阵

| 业务板块 | 核心能力 | 主要后端模块 | 对应前端页签 (`web/tabs/`) |
| :--- | :--- | :--- | :--- |
| **1. 每日编排与内容循环** | 热点捕获、四川专版农业选题、六账号每日自动生产循环、周度内容排期、官方政策解读视频 | `api_daily_ops.py`、`api_topic.py`、`api_content_loop.py`、`weekly_content_planner/`、`official_policy_engine/` | `daily_ops.html`、`content_planning_hub.html`、`content_router.html`、`hotspot.html`、`policy.html` |
| **2. AI 媒体与视频制作** | 文生图/图生视频、AI 快剪混剪、无损去水印、50+ 剪映标准转场、随机音效、四川方言/多角色配音、Remotion 封面与片尾渲染 | `api_ai_media_generation.py`、`api_video.py`、`api_voice_roles.py`、`api_sichuan_voice_config.py`、`api_sfx.py`、`api_transitions.py`、`core_media/`、`remotion_ending/` | `ai_fast_mix.html`、`agri.html`、`asr_video_workflow.html`、`promo.html`、`video_ops_history.html` |
| **3. 产业短剧与创意工坊** | 产业短剧制片与角色/音色一致性锁、老照片修复与纪念短视频、动态表情包定制与量产、朋友圈九宫格生成 | `api_short_drama.py`、`drama_*.py`、`api_old_photo.py`、`api_emoji_studio.py`、`api_moments_generator.py` | `short_drama_studio.html`、`short_drama_history.html`、`old_photo_studio.html`、`emoji_custom_studio.html` |
| **4. 矩阵发布与账号运营** | 多平台定时发布、浏览器自动发布、首评生成与置顶、账号健康诊断与自愈、短视频运营助手 | `api_matrix_publish.py`、`api_browser_publish.py`、`api_creator.py`、`api_creator_assistant.py`、`api_account_doctor.py`、`api_first_comment.py`、`api_pin_first_comment.py` | `matrix_social.html`、`matrix_history.html`、`creator.html`、`wechat.html`、`exposure.html` |
| **5. 农业产业与土地/工程** | 土地流转采集与撮合（V2R）、产业资源台账管理、工程图纸清单测算与四川定额基座、小程序商机对接 | `land/`、`api_v2r.py`、`api_resource_management.py`、`api_drawing_estimator.py`、`blueprints/labor_budget.py` | `v2r_land.html`、`resource_management.html`、`resource_loop.html`、`labor_budget_manager.html`、`miniprogram.html` |
| **6. 获客转化与外贸成长** | 主动获客与线索沉淀、客户转化漏斗、外贸选品建档与阶段门禁、CRM 闭环管理 | `api_active_mining.py`、`api_client_conversion.py`、`api_commercial_engine.py`、`api_foreign_trade.py`、`growth/`、`blueprints/foreign_trade.py` | `active_mining.html`、`conversion_history.html`、`foreign_trade_growth.html` |
| **7. 知识库与风暴 AI** | 业务知识中心、ASR 语料 RAG 联动检索、Google Drive 云盘素材挂载、多 AI 圆桌头脑风暴沙盒 | `api_knowledge.py`、`api_rag_bridge.py`、`api_gdrive.py`、`api_brainstorm.py`、`brainstorm_ai_engine.py` | `knowledge.html`、`brainstorm.html` |
| **8. 治理、审计与安全水闸** | 统一视频质检评审、七大业务机器人行为审计、成本与 Token 审计、安全水闸人工审批、MCP 协议接入 | `api_video_review.py`、`api_security_gate.py`、`audit/`、`ceo/`、`compliance_guard.py`、`agri_studio_mcp.py` | `audit_center.html`、`robot_audit_center.html`、`loop_map.html` |

> 各模块的详细说明与业务操作流程，请参阅 [功能手册 (docs/FEATURES.md)](docs/FEATURES.md)。

---

## 快速开始

### 环境要求

- **Python**：3.10 及以上
- **Node.js**：18 及以上（用于 Remotion 视频模板渲染与 CloudBase 桥接，可选）
- **FFmpeg / FFprobe**：视频剪辑、混音、转码与抽帧必需（macOS 可通过 `brew install ffmpeg` 安装）

### 安装与启动

```bash
# 1. 克隆仓库
git clone https://github.com/hhui111/agri-studio.git
cd agri-studio

# 2. 创建虚拟环境并安装核心依赖
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3. 如需启用浏览器自动发布（Playwright）
playwright install chromium

# 4. 复制环境变量模板并按需填写（切勿提交真实 .env）
cp .env.example .env

# 5. 启动 8899 工作台
python3 agri_studio.py
```

启动完成后，在浏览器中访问：`http://127.0.0.1:8899`

如需启用 Remotion 封面/片尾渲染：

```bash
cd remotion_ending
npm install
```

> 完整的依赖说明、可选云端推理配置、MCP 启动方式及常见问题排查，请参阅 [使用与部署指南 (docs/USAGE_GUIDE.md)](docs/USAGE_GUIDE.md)。

---

## 环境变量配置

所有 API 密钥、第三方平台凭证和本地路径均通过 `.env` 加载，模板见 [`.env.example`](.env.example)。核心分组如下：

| 配置分组 | 关键环境变量 | 用途说明 |
| :--- | :--- | :--- |
| **LLM / VLM 与多模态** | `ARK_API_KEY`、`ARK_CODING_BASE_URL`、`ARK_VISION_API_KEY`、`AI_IMAGE_MODEL`、`AI_VIDEO_MODEL` | 文本生成、视觉质检、文生图与图生视频 |
| **向量检索 (RAG)** | `ARK_EMBEDDING_MODEL`、`ARK_EMBEDDING_ARK_API_KEY` | 农业知识库与 ASR 语料向量检索 |
| **语音合成 (TTS)** | `DOUBAO_SPEECH_APP_ID`、`DOUBAO_SPEECH_API_KEY`、`DOUBAO_TTS_VOICE` | 口播配音与方言韵律合成 |
| **飞书协作与告警** | `FEISHU_APP_ID`、`FEISHU_APP_SECRET`、`FEISHU_BITABLE_APP_TOKEN` | 飞书消息推送、安全水闸审批与多维表格同步 |
| **社媒平台 OAuth** | `DOUYIN_CLIENT_KEY`、`DOUYIN_CLIENT_SECRET`、`WECHAT_CHANNELS_APP_ID` | 抖音与视频号账号授权及矩阵发布 |
| **腾讯云开发 (可选)** | `TCB_SECRET_ID`、`TCB_SECRET_KEY`、`TCB_ENV_ID` | 微信小程序商机与云数据库桥接 |
| **运行目录 (可选)** | `AGRI_STUDIO_HOME`、`AGRI_CREATOR_DIR`、`AGRI_MATRIX_PUBLISH_DATA_DIR` | 自定义本地运行数据与输出路径 |

---

## 目录结构

```text
agri-studio/
├── agri_studio.py              # Flask 主服务入口（默认端口 8899）
├── agri_studio_mcp.py          # MCP (Model Context Protocol) 服务端入口
├── agri_cron.py                # 定时任务调度入口
├── api_*.py                    # 43 个模块化业务 API 引擎
├── web/                        # 前端页面、34 个业务页签 (tabs/) 与静态脚本 (static/js/)
├── core_media/                 # FFprobe 与底层媒体处理封装
├── official_policy_engine/     # 农业官方政策抓取、分配与解读视频引擎
├── weekly_content_planner/     # 周度内容策划与外部素材组装
├── lightning_cloud/            # 云端 GPU 推理服务（Z-Image / Wan 2.1）
├── remotion_ending/            # Remotion 视频片尾与封面渲染工程
├── blueprints/                 # Flask Blueprints（工程造价定额、外贸等）
├── audit/                      # 成本审计、QA 质检、自愈恢复与路由
├── ceo/                        # 顶层编排与调度路由
├── content/                    # 内容规划、生产、发布与分析领域模型
├── growth/                     # 线索发现、互动、转化与 CRM 领域模型
├── land/                       # 土地流转采集、加工、发布与撮合领域模型
├── src/                        # 公共素材库工具
├── tests/                      # 357 个 pytest 自动化测试套件
├── docs/                       # 功能手册、使用指南与架构文档
├── .env.example                # 环境变量配置模板
└── requirements.txt            # Python 核心依赖清单
```

---

## 文档导航

- **[功能详细手册 (docs/FEATURES.md)](docs/FEATURES.md)**：逐模块拆解 8 大业务板块与 34 个工作台页签的功能与工作流
- **[安装与使用指南 (docs/USAGE_GUIDE.md)](docs/USAGE_GUIDE.md)**：环境搭建、配置详解、MCP 接入、Remotion 渲染与常见问题排查
- **[系统架构设计 (docs/ARCHITECTURE.md)](docs/ARCHITECTURE.md)**：前后端分层、AI 降级路由、质检门禁与安全水闸设计
- **[安全策略 (SECURITY.md)](SECURITY.md)**：密钥管理规范、越权拦截边界与漏洞反馈说明
- **[贡献指南 (CONTRIBUTING.md)](CONTRIBUTING.md)**：开发约定、测试规范与 PR 提交检查清单

---

## 运行测试

仓库包含 357 个 `pytest` 单元与回归测试文件，覆盖安全隔离、内容循环、外贸门禁、语音与视频工作流等核心逻辑：

```bash
# 运行全部测试
pytest -q

# 运行指定模块测试（示例）
pytest tests/test_daily_ops_token_guard.py -v
```

---

## 安全与合规边界

1. **禁止硬编码密钥**：所有凭证必须存放在本地 `.env` 或系统 Keyring 中，`.gitignore` 已默认屏蔽 `.env`、数据库、日志、运行态目录及商务/财务文件。
2. **安全水闸（Human-in-the-Loop）**：涉及对外社媒公开发布、商务外发邮件、破坏性数据清理等高风险操作，系统通过 `api_security_gate.py` 与 `compliance_guard.py` 提供审批拦截机制，确保关键动作经人工确认后方可执行。

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。
