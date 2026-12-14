# Agri Studio 功能详细手册

本文档按业务板块详细说明 Agri Studio（8899 工作台）的 8 大核心模块、34 个 Web 页签及对应的后端引擎能力。

---

## 一、每日编排与内容生产循环

面向高频日更场景，实现“热点捕获 → 选题策划 → 脚本生成 → 批量出片 → 历史追踪”自动化流水线。

- **核心页签**
  - `web/tabs/daily_ops.html` / `daily_ops_history.html`：每日热点转三条视频任务编排与执行历史追踪
  - `web/tabs/content_planning_hub.html`：内容策划中心，统一管理周度/日度选题与排期
  - `web/tabs/content_router.html`：内容分发路由器，按账号定位与题材自动分流
  - `web/tabs/hotspot.html`：农业与行业热点雷达
  - `web/tabs/policy.html`：官方涉农政策解读视频专版工作流
- **核心后端**
  - `api_daily_ops.py`、`daily_ops_orchestrator.py`
  - `api_topic.py`（四川农业专版选题与文案生成）
  - `api_content_loop.py`（六账号每日自动生产循环）
  - `weekly_content_planner/`（周度排期与外部素材自动组装）
  - `official_policy_engine/`（政策抓取、分配与解读成片）

---

## 二、AI 媒体生成与视频剪辑管线

提供从素材预处理、配音合成、视觉生成到成片封装的完整视听生产工具链。

- **核心页签**
  - `web/tabs/ai_fast_mix.html`：AI 快剪混剪工坊（标题文案、素材编排、一键出片）
  - `web/tabs/agri.html`：农业视频处理工具箱（含智能批量无损分段去水印等）
  - `web/tabs/asr_video_workflow.html`：ASR 语音识别驱动的视频字幕与重构工作流
  - `web/tabs/promo.html`：实拍宣传片智能编排引擎
  - `web/tabs/video_ops_history.html`：视频生产任务历史与产物预览
- **核心后端**
  - `api_ai_media_generation.py`：对接火山 Ark（Seedream / Seedance）、Lightning（Z-Image / Wan 2.1）与 Grok 等多模态生成后端
  - `api_video.py`、`core_media/ffprobe.py`、`real_shot_promo_engine.py`：FFmpeg 剪辑、抽帧与元数据探测
  - `api_voice_roles.py`、`api_sichuan_voice_config.py`、`api_local_voice_engines.py`：多角色口播配音、四川方言韵律配置与本地 TTS 引擎
  - `api_transitions.py`（50+ 剪映标准转场库）与 `api_sfx.py`（随机音效库）
  - `remotion_ending/`：基于 Remotion 的程序化封面与品牌片尾渲染

---

## 三、产业短剧与特色创意工坊

围绕高传播度垂直内容形态打造专用制作引擎。

- **核心页签**
  - `web/tabs/short_drama_studio.html` / `short_drama_history.html`：产业短剧制片平台（分集脚本、角色定妆一致性、音色锁定、导演门禁与后期封装）
  - `web/tabs/old_photo_studio.html`：老照片本地 AI 修复与纪念短视频工坊
  - `web/tabs/emoji_custom_studio.html`：动态表情包定制与量产工坊
- **核心后端**
  - `api_short_drama.py`、`drama_consistency.py`、`drama_director_gates.py`、`drama_voice_lock.py`、`drama_post.py`
  - `api_old_photo.py`、`api_emoji_studio.py`、`api_moments_generator.py`（真实农业资产朋友圈九宫格图文生成）

---

## 四、矩阵发布与账号健康运营

管理多账号内容分发、评论区互动转化与账号状态监控。

- **核心页签**
  - `web/tabs/matrix_social.html` / `matrix_history.html`：多平台矩阵发布控制台与发布台账
  - `web/tabs/creator.html`：创作者中心与最近视频诊断
  - `web/tabs/wechat.html`：微信/视频号联动运营
  - `web/tabs/exposure.html`：曝光自动化与情报追踪
- **核心后端**
  - `api_matrix_publish.py`、`api_browser_publish.py`（Playwright 浏览器自动发布引擎）
  - `api_creator.py`、`api_creator_assistant.py`（短视频运营决策助手）
  - `api_account_doctor.py`、`account_health_guard.py`（矩阵账号医生与异常自愈）
  - `api_first_comment.py`、`api_pin_first_comment.py`（首评生成、双向核验与自动置顶）

---

## 五、农业产业、土地流转与工程测算

将内容流量与实体农业产业服务结合，支持土地撮合、资源台账与涉农工程造价辅助。

- **核心页签**
  - `web/tabs/v2r_land.html`：土地流转采集、加工与撮合（V2R）
  - `web/tabs/resource_management.html` / `resource_loop.html` / `resource_history.html`：产业资源台账与闭环流转
  - `web/tabs/labor_budget_manager.html`：四川官方定额数据基座与图纸清单价格测算
  - `web/tabs/miniprogram.html`：微信小程序商机列表与素材转化对接
- **核心后端**
  - `land/`（`collector.py`、`processor.py`、`publisher.py`、`dealmaker.py`）与 `api_v2r.py`
  - `api_resource_management.py`
  - `api_drawing_estimator.py`、`api_drawing_estimator_dispatch.py`、`api_drawing_bridge.py`、`blueprints/labor_budget.py`

---

## 六、主动获客、商业转化与外贸成长

面向 B2B/B2C 客户开发与外贸业务流程推进。

- **核心页签**
  - `web/tabs/active_mining.html`：主动获客与精准线索挖掘
  - `web/tabs/conversion_history.html`：客户线索转化与跟进记录
  - `web/tabs/foreign_trade_growth.html`：外贸成长中心（选品建档、阶段门禁、任务证据与复盘反馈）
- **核心后端**
  - `api_active_mining.py`、`api_client_conversion.py`、`api_commercial_engine.py`
  - `api_foreign_trade.py`、`blueprints/foreign_trade.py`、`foreign_trade_social_auth.py`
  - `growth/`（`discoverer.py`、`engager.py`、`converter.py`、`crm.py`）

---

## 七、知识库、RAG 检索与风暴 AI

沉淀行业知识资产，辅助内容创作与商业决策。

- **核心页签**
  - `web/tabs/knowledge.html`：业务知识中心（即点即展）
  - `web/tabs/brainstorm.html`：风暴 AI（独立头脑风暴沙盒 + 多 AI 圆桌讨论）
- **核心后端**
  - `api_knowledge.py`、`api_rag_bridge.py`、`asr_rag_script.py`、`asr_learning.py`
  - `api_gdrive.py`、`gdrive_knowledge_series_engine.py`（Google Drive 云盘素材挂载与系列内容拉取）
  - `api_brainstorm.py`、`brainstorm_ai_engine.py`、`brainstorm_ai_daemon.py`

---

## 八、质检评审、机器人审计与安全水闸

保障全系统自治运行的可观测性、成本可控性与对外合规安全。

- **核心页签**
  - `web/tabs/audit_center.html`：统一内容与视频质检评审中心
  - `web/tabs/robot_audit_center.html`：业务机器人全盘监控与行为审计总控台
  - `web/tabs/loop_map.html`：业务闭环全链路状态视图
- **核心后端**
  - `api_video_review.py`、`api_video_eval.py`、`fact_span.py`（事实核验与视频评审）
  - `api_security_gate.py`、`compliance_guard.py`（安全水闸待审批中心与合规校验）
  - `audit/`（`cost.py`、`qa.py`、`recovery.py`、`evolution.py`）与 `ceo/`（`orchestrator.py`）
  - `agri_studio_mcp.py`（对外暴露 MCP 工具接口，供 AI Agent 编排调用）
