# 周末批量内容编排器（weekly_content_planner）

> 目标：每周日自动产出**下一周 7 天 × 6 账号 = 42 条内容计划**（选题/标题/文案要点/素材绑定方案）+ 一份可验收清单，主人周日晚一次性验收；确认放行后，周一到周日每天 08:30 由现有进程内日调度器自动产片、合格片自动发布。

## 它是什么 / 不是什么

- **是**：只读的周计划生成器。复用 `api_content_loop` 的只读零件（`_pick_candidate` 选题链路、六账号常量、`is_title_used`），复用 `six_account_playbook.json` 人设与 `topic_propose3` 选题提案。
- **不是**：不调用 `start_cycle/_run_cycle`，不启动调度器，不产片、不混剪、不发布，**不改 `config.json` 的 `enabled`**，不写 `state.json / published_titles / materials.json / mix_jobs.json / media_registry.json`，不做素材拷贝/改名/注册，外发动作只有文本选题提案（与每日 08:30 同一模型代理；要完全离线可用 `--offline`）。
- 仓库内**没有现成飞书告警函数**（`api_feishu.py` 是云文档 API，不是告警通道），按约束**不新建 webhook**：告警写本地占位文件 `weekly_plans/alerts/<区间>.alert.md`，飞书外发跳过且不阻塞。

## 手动运行（与中台同一个 Python）

```bash
cd /path/to/home/csMVP/agri_studio
/opt/miniconda3/bin/python3 weekly_content_planner/weekly_content_planner.py --days 7 --dry-run
# 自定义起始日（默认下周一）
/opt/miniconda3/bin/python3 weekly_content_planner/weekly_content_planner.py --days 7 --dry-run --start 2026-09-28
# 完全离线（不调选题提案，全部用人设保守兜底，0 对外请求）
/opt/miniconda3/bin/python3 weekly_content_planner/weekly_content_planner.py --days 7 --dry-run --offline
```

运行约 2–4 分钟（42 次文本选题提案，无媒体生成）。只允许 `--dry-run`，不带该参数直接退出。

## 产物在哪

全部在新增目录，不动任何现有文件：

| 文件 | 含义 |
|---|---|
| `agri_studio/data/content_loop/weekly_plans/<起>_<止>.json` | 42 条结构化计划（日期/账号/人设/选题/标题/文案要点/12 个素材槽位绑定/阻断项） |
| `agri_studio/data/content_loop/weekly_plans/<起>_<止>.md` | **主人验收清单**：按天分节、每号一行，末尾「🚩素材缺口」红字章节 |
| `agri_studio/data/content_loop/weekly_plans/alerts/<区间>.alert.md` | 飞书告警本地占位（未外发） |
| `weekly_content_planner/logs/planner.{out,err}.log` | launchd 运行日志 |

## 启用每周日自动跑（launchd，模板不自动加载）

模板已放在脚本目录：`com.yulinghui.weekly-content-planner.plist`（每周日 18:00）。

```bash
# 1) 先手动跑一遍确认无误（上面命令），然后：
cp /path/to/home/csMVP/agri_studio/weekly_content_planner/com.yulinghui.weekly-content-planner.plist \
   ~/Library/LaunchAgents/com.yulinghui.weekly-content-planner.plist

# 2) 加载（不碰 8899 现有任何 launchd 任务）
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.yulinghui.weekly-content-planner.plist

# 验证已登记
launchctl print gui/$(id -u)/com.yulinghui.weekly-content-planner | head -20

# 想立刻试跑一次（不等周日）
launchctl start com.yulinghui.weekly-content-planner

# 停用 / 卸载
launchctl bootout gui/$(id -u)/com.yulinghui.weekly-content-planner
```

机器周日 18:00 若关机/休眠，launchd 会在下次唤醒后补跑一次（StartCalendarInterval 语义）。

## 周日晚怎么「确认放行」

1. 打开最新一份 `weekly_plans/<区间>.md`：看 42 条标题/钩子/要点，🔴 条目是素材不过线、当天产不出来的；
2. 看末尾「素材缺口」章节（红字 = 必须补）：补素材，或接受只有 `douyin_1` 每天 1 条；
3. **放行动作只有一个**：告诉塞米纳「放行下周内容循环」，由塞米纳或主人本人把
   `agri_studio/data/content_loop/config.json` 里 `"enabled": false` 改成 `true`；
   planner **永远不会改 enabled**。无需重启 8899，轮询 ≤30 秒，下一个 08:30 自动 `start_cycle`；
4. 想随时停：`enabled` 改回 `false`（日调度立即不再起新 cycle）。周编排器本身不参与日产，bootout 它也不影响 8899。

## 素材怎么补（external 模式硬规则）

- 命名必须是 `{账号}_{两位序号}.jpg/png/jpeg/webp`、`{账号}_{两位序号}.mp4/mov/m4v/webm`，
  例如 `douyin_2_01.jpeg`、`wechat_1_03.mp4`；支持行号兜底名 `02_01.mp4`（规则复刻自 `api_daily_ops._external_image_for_slot`）。
- 每条视频计划 **6 图 + 6 视**槽位（`images_per_video/videos_per_video=6` 被 `load_config` 写死，config 调不了；要降槽位必须改核心代码，本次不动）。
- 产线最低素材合同：每账号 ≥1 图 + ≥1 视（共 ≥2 素材）才允许合成；0图0视的账号当日必挂。
- external 文件**只登记原路径、不搬运**，同名文件可跨天复用；若要防平台查重要求每槽独占，按清单「口径B」补量。
- `materials.json` 混剪库文件名不符合 external 命名，严格 external 模式**不会自动绑定**；可人工改名/复制入槽（planner 不代劳）。

## 2026-09-24 首次实跑结论（详见当次 .md）

- 区间 2026-09-28 ~ 2026-10-04，42 条已生成；敏感系统文件前后哈希对比 **0 改动**，8899 进程未受影响。
- 素材缺口：单轮需 36 图/36 视，现有仅 6/6（全是 douyin_1 的），**各缺 30**；不重复保守口径 252 槽位各缺 246。
- 当前素材下即使 `enabled=true`，每天只有 douyin_1 能过素材合同，其余 5 账号 0 产出。
- 选题侧观察：6 账号 RAG 候选同质化明显，共享去重后多数账号/多数天走生产链路自带的安全兜底标题（`ACCOUNT_FALLBACK_TITLES·角度N`），验收时可人工改题；这是现有选题链路的真实表现，planner 未做修饰。
