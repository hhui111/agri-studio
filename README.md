# Agri Studio (8899 农业信息与智能内容工作台)

Agri Studio 是一个面向农业信息管理、AI 短视频/图文内容生产、矩阵发布、土地流转与产业资源协同的全栈智能工作台（默认服务端口 `8899`）。

> 本仓库为**全新脱敏公开版**，仅包含核心后端、前端页面、视频渲染模板及单元测试代码；不包含任何真实运行数据、数据库、密钥、代理配置或商务机密文件。

## 核心模块

- **主服务与工作台入口**：`agri_studio.py`、`api_daily_ops.py`、`api_agri.py`
- **AI 媒体生成与视频管线**：`api_ai_media_generation.py`、`api_video.py`、`api_short_drama.py`、`core_media/`、`remotion_ending/`、`lightning_cloud/`
- **内容策划与矩阵发布**：`api_content_loop.py`、`api_matrix_publish.py`、`api_creator.py`、`weekly_content_planner/`、`official_policy_engine/`
- **业务与增长引擎**：`api_foreign_trade.py`、`api_resource_management.py`、`api_commercial_engine.py`、`growth/`、`land/`、`blueprints/`、`ceo/`
- **前端界面**：`web/`
- **自动化测试与审计**：`tests/`、`audit/`

## 快速开始

1. **配置环境变量**

   ```bash
   cp .env.example .env
   # 按需填入你的模型 API Key 及第三方平台配置（切勿提交真实 .env）
   ```

2. **安装依赖**

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

   如需使用 Remotion 片尾/封面渲染：

   ```bash
   cd remotion_ending && npm install
   ```

3. **启动工作台**

   ```bash
   python3 agri_studio.py
   ```

   启动后访问 `http://127.0.0.1:8899`。

## 安全说明

- 所有密钥、Webhook、账号凭证均通过环境变量加载，请勿硬编码到源码中。
- 本地运行产生的 `data/`、`db/`、`runtime/`、`logs/` 等目录已纳入 `.gitignore`。
