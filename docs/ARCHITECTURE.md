# Agri Studio 系统架构设计

## 1. 总体分层

Agri Studio 采用轻量、易部署的单体模块化架构，核心分为 5 层：

1. **交互层 (`web/` & `agri_studio_mcp.py`)**
   - Web 前端位于 `web/`，采用“主框架 + 34 个独立业务页签 (`web/tabs/*.html`) + 模块化前端脚本 (`web/static/js/`)”组织，无需复杂前端构建链路即可直接加载。
   - 同时通过 `agri_studio_mcp.py` 暴露标准 MCP 工具接口，支持外部 AI Agent 协同调用工作台能力。
2. **接入与路由层 (`agri_studio.py` & `blueprints/`)**
   - 基于 Flask + Flask-CORS + Flask-Limiter 提供 HTTP API 与静态资源托管，默认监听 `8899` 端口。
   - 领域子系统通过独立模块或 Flask Blueprint 挂载，职责边界清晰。
3. **业务引擎层 (`api_*.py` 与领域包)**
   - **内容生产**：`api_daily_ops.py`、`api_topic.py`、`api_content_loop.py`、`content/`、`weekly_content_planner/`、`official_policy_engine/`
   - **媒体与短剧**：`api_ai_media_generation.py`、`api_video.py`、`api_short_drama.py`、`core_media/`、`remotion_ending/`、`lightning_cloud/`
   - **矩阵与增长**：`api_matrix_publish.py`、`api_browser_publish.py`、`api_creator.py`、`growth/`
   - **产业与商业**：`land/`、`api_resource_management.py`、`api_foreign_trade.py`、`api_drawing_estimator.py`
4. **治理与安全层 (`audit/`、`ceo/`、`api_security_gate.py`、`compliance_guard.py`)**
   - **质量门禁**：静帧检测、事实核验（`fact_span.py`）、短剧角色/音色一致性校验（`drama_director_gates.py`）。
   - **安全水闸**：针对对外发布、商务发信与高风险数据变更设置待审批拦截队列，落实人工确认边界。
   - **成本与行为审计**：`audit/cost.py` 与 `audit/qa.py` 记录任务消耗与执行证据，支持问题回溯与自动恢复。
5. **外部能力适配层**
   - 多模态模型统一按配置路由（火山 Ark、Lightning 云端 GPU、本地 TTS/ASR），支持降级策略与通道告警。

---

## 2. 数据流与运行态隔离

- **代码与数据分离**：源码目录仅保存程序逻辑与配置模板；运行态产物（数据库、缓存、生成视频、日志）默认写入本地运行目录，并被 `.gitignore` 严格忽略。
- **测试隔离**：`tests/` 目录下的 357 个测试套件通过临时目录与 Mock/Stub 隔离真实外部服务，确保回归测试安全可重复执行。

---

## 3. 安全设计原则

- **零硬编码凭证**：所有 Token、API Key 与 Webhook 仅从 `.env` 或操作系统 Keyring 读取。
- **最小权限与显式确认**：内部自愈任务（如服务探活、索引修复、重试）可自动闭环；涉及外部公开动作的链路必须经过安全水闸显式放行。
