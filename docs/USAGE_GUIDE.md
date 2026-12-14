# Agri Studio 安装与使用指南

本指南覆盖本地开发环境搭建、环境变量配置、服务启动、可选组件接入以及常见问题排查。

---

## 1. 系统依赖准备

### 必备工具
- **Python 3.10+**
- **FFmpeg & FFprobe**（音视频混剪、抽帧、转码必备）

```bash
# macOS (Homebrew)
brew install python ffmpeg

# Ubuntu / Debian
sudo apt update && sudo apt install -y python3 python3-venv ffmpeg
```

### 可选工具
- **Node.js 18+**：启用 `remotion_ending/`（Remotion 片尾/封面渲染）或 CloudBase 桥接时需要。
- **Playwright Chromium**：启用浏览器自动发布（`api_browser_publish.py`）时需要。

---

## 2. 安装 Python 依赖

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

如需运行完整的可选媒体/文档/云推理功能，可按需安装可选依赖：

```bash
pip install -r requirements-optional.txt
```

如使用浏览器自动化发布：

```bash
playwright install chromium
```

---

## 3. 配置环境变量

复制模板并按需填写：

```bash
cp .env.example .env
```

### 关键配置项说明

| 变量名 | 是否必填 | 说明 |
| :--- | :--- | :--- |
| `ARK_API_KEY` | 推荐 | 火山引擎 Ark 文本与多模态推理 API Key |
| `ARK_CODING_BASE_URL` | 推荐 | Ark API 基础地址（默认 `https://ark.cn-beijing.volces.com/api/plan/v3`） |
| `ARK_VISION_API_KEY` | 按需 | 视觉理解与视频抽帧质检专用 Key（留空时可复用主 Key） |
| `AI_MEDIA_ARK_API_KEY` / `AI_IMAGE_ARK_API_KEY` | 按需 | AI 生图与图生视频模型 Key |
| `ARK_EMBEDDING_ARK_API_KEY` | 按需 | RAG 知识库向量化专用 Key |
| `DOUBAO_SPEECH_APP_ID` / `DOUBAO_SPEECH_API_KEY` | 按需 | 豆包语音合成（TTS）凭证 |
| `FEISHU_APP_ID` / `FEISHU_APP_SECRET` | 按需 | 飞书机器人消息通知与安全水闸审批凭证 |
| `DOUYIN_CLIENT_KEY` / `DOUYIN_CLIENT_SECRET` | 按需 | 抖音开放平台 OAuth 授权凭证 |
| `WECHAT_CHANNELS_APP_ID` / `WECHAT_CHANNELS_APP_SECRET` | 按需 | 视频号授权凭证 |
| `TCB_SECRET_ID` / `TCB_SECRET_KEY` / `TCB_ENV_ID` | 按需 | 腾讯云开发（CloudBase）小程序商机同步 |
| `DAILY_TOTAL_VIDEO_COUNT` | 可选 | 每日自动生产总视频数（默认 `3`） |
| `AGRI_STUDIO_HOME` | 可选 | 工作台本地状态与数据根目录 |

> **安全提示**：切勿将包含真实密钥的 `.env` 提交到 Git 仓库。

---

## 4. 启动方式

### 4.1 启动 Web 工作台（默认端口 8899）

```bash
source .venv/bin/activate
python3 agri_studio.py
```

打开浏览器访问：`http://127.0.0.1:8899`

### 4.2 启动 MCP 服务（供 AI Agent 调用）

```bash
source .venv/bin/activate
python3 agri_studio_mcp.py
```

### 4.3 运行定时任务调度

```bash
source .venv/bin/activate
python3 agri_cron.py
```

### 4.4 Remotion 视频片尾/封面渲染（可选）

```bash
cd remotion_ending
npm install
npm test
```

---

## 5. 常用工作流操作

1. **日更短视频生产**
   - 打开 `每日编排`（`daily_ops.html`）或 `内容策划中心`（`content_planning_hub.html`）
   - 触发热点抓取与选题生成 → 确认口播文案与配音角色 → 提交视频合成队列 → 在 `质检评审中心`（`audit_center.html`）抽检画面与字幕 → 推送至矩阵待发布队列。
2. **产业短剧制作**
   - 打开 `产业短剧`（`short_drama_studio.html`）
   - 建立剧集与角色定妆锁 → 生成分镜与配音 → 通过导演门禁校验一致性 → 合成最终横/竖屏成片。
3. **安全水闸审批**
   - 所有对外公开发布或高风险动作会先进入安全水闸队列（`/api/gate/list`），人工核验内容与目标账号后批准放行。

---

## 6. 常见问题排查 (FAQ)

- **Q：macOS 启动报 `Too many open files`？**
  - `agri_studio.py` 启动时会自动尝试提升文件描述符软限制；如系统上限过低，可在终端先执行 `ulimit -n 4096`。
- **Q：视频合成或抽帧失败？**
  - 请确认 `ffmpeg -version` 与 `ffprobe -version` 在当前 `PATH` 中可用。
- **Q：部分可选接口提示缺少依赖？**
  - 请确认已安装 `requirements-optional.txt` 中对应的扩展包（如 `edge-tts`、`openai`、`pypdf`、`python-docx` 等）。
- **Q：如何只跑部分单元测试验证改动？**
  - 运行 `pytest tests/<test_file>.py -v` 即可，测试默认采用隔离目录，不会污染生产数据。
