"""推流与算法规范全链路闭环应用集成中枢（v2.0 主动运营指导版）。

负责将 8899 工作台定期或手动从抖音创作者中心、抖音安全与信任中心、巨量学、
视频号助手、微信公开课、网信办等官方源抓取的最新推荐算法与推流机制，
全链路主动注入到：
1. 短视频运营助手 · 账号诊断（平台专属算法处方与加权纠偏动作）
2. 短视频运营助手 · 选题参谋（每条选题自动配齐算法命中指标、SEO搜索埋词、推流结构指导与合规红线）
3. 选题入队与六账号自动排产（携带算法处方下发至 topic_queue 与 content_loop）
4. 今日编排 · 出片大模型文案生成与改写（按单账号平台+症状+选题处方三合一精准注入）
5. ASR 智能口播策划流水线与矩阵发布（标题/话题/封面符合最新推荐机制）
6. 合规治理门禁与 2h/24h/72h 赛马复盘 & 每日 08:00 主动晨报
彻底打通“定期更新算法规范 → 主动指导诊断与选题 → 驱动内容生产 → 复盘反哺”的完整闭环。
"""

import json
import re
from pathlib import Path
from typing import Dict, Any, List, Optional

try:
    from creator_paths import CREATOR_PUSH_MECHANISM_FILE
except ImportError:
    CREATOR_PUSH_MECHANISM_FILE = (
        Path.home() / ".openclaw" / "skills" / "douyin-creator-cn" / "output" / "push_mechanism" / "mechanism_state.json"
    )


def load_current_push_mechanism() -> Dict[str, Any]:
    """安全加载最新推流与算法机制状态文件。若缺失或过期可联动 api_creator 补齐。"""
    try:
        if CREATOR_PUSH_MECHANISM_FILE.exists():
            text = CREATOR_PUSH_MECHANISM_FILE.read_text(encoding="utf-8")
            if text.strip():
                data = json.loads(text)
                if isinstance(data, dict):
                    return data
    except Exception as ex:
        print(f"[push_mechanism_integration] 加载 push_mechanism 失败: {ex}")
    try:
        import api_creator
        return api_creator._creator_build_push_mechanism(auto_refresh=True)
    except Exception:
        return {}


def ensure_push_mechanism_fresh(force: bool = False) -> Dict[str, Any]:
    """主动巡检推流算法机制是否到期（默认 15 天周期），若到期或强制刷新则立即同步更新。"""
    try:
        import api_creator
        state = api_creator._creator_load_push_mechanism()
        age_days = api_creator._creator_mechanism_age_days(state)
        refresh_days = int(state.get("refresh_days") or 15)
        if force or age_days >= refresh_days or not state.get("dynamic_signals"):
            return api_creator._creator_refresh_push_mechanism_sync()
        return api_creator._creator_build_push_mechanism(auto_refresh=False)
    except Exception as ex:
        print(f"[push_mechanism_integration] ensure_push_mechanism_fresh 异常: {ex}")
        return load_current_push_mechanism()


def extract_dynamic_algo_signals(state: Dict[str, Any]) -> Dict[str, Any]:
    """从官方抓取源 (sources) 的最新摘录中动态提炼可执行算法风向与治理信号。"""
    sources = (state or {}).get("sources") or []
    douyin_signals: List[str] = []
    wechat_signals: List[str] = []
    regulatory_signals: List[str] = []

    for src in sources:
        if not isinstance(src, dict):
            continue
        title = str(src.get("title") or "")
        platform = str(src.get("platform") or "both")
        excerpt = re.sub(r"\s+", " ", str(src.get("excerpt") or "")).strip()
        if not excerpt or "JavaScript" in excerpt:
            continue

        # 提炼巨量学/巨量引擎/抖音中心关键规则与新工具信号
        if platform == "douyin":
            if "搜索种草通" in excerpt or "抖音搜索" in excerpt or "搜索营销" in excerpt:
                douyin_signals.append("官方强化「看后搜/搜索种草通」联动：标题、首屏花字与口播需埋入明确地域+品类长尾搜索词，承接主动搜索流量。")
            if "五环账号定位" in excerpt or "五维四率" in excerpt:
                douyin_signals.append("巨量引擎推行「五环账号定位+五维四率」诊断模型：严控垂直度标签，重点考核前3秒留存率、完播率、收藏复看率与互动转化率。")
            if "随心推" in excerpt or "DOU+助力自然流" in excerpt:
                douyin_signals.append("自然流与微付费赛马协同：自然流完播与收藏率达标的高潜作品，保留 7 天长效推荐周期，切勿提前隐藏或删除。")
        elif platform == "wechat":
            if "AI" in excerpt or "小程序" in excerpt or "开放" in excerpt:
                wechat_signals.append("微信全域联动加深：视频号与搜一搜、小程序、公众号及企业微信私域组件深度打通，强化熟人『在看/转发』撬动公域。")
        elif platform == "both":
            if "清朗" in excerpt or "算法向善" in excerpt or "好友推荐" in excerpt or "破茧" in excerpt:
                regulatory_signals.append("网信办「清朗·算法治理」最新要求：严打低俗夸张与虚假营销，加权「有用、真实、信任」正能量实用干货，视频号强化「好友推荐+算法推荐」双审核。")

    # 去重保序
    def _dedup(items: List[str]) -> List[str]:
        seen = set()
        out = []
        for x in items:
            if x not in seen:
                seen.add(x)
                out.append(x)
        return out

    return {
        "extracted_at": (state or {}).get("updated_at") or "",
        "douyin_signals": _dedup(douyin_signals) or [
            "抖音 7 天长效赛马漏斗：先测前 3-5 秒留存，再按收藏率、复看率与铁粉互动逐级放量。",
        ],
        "wechat_signals": _dedup(wechat_signals) or [
            "视频号社交信任+算法双引擎：发布首小时私域真实转发与在看是撬动『朋友都在看』公域推荐的核心杠杆。",
        ],
        "regulatory_signals": _dedup(regulatory_signals) or [
            "官方算法治理红线：严禁虚假承诺、标题党绝对化用语、未标注 AI 伪造实景及违规外链导流。",
        ],
    }


def get_push_mechanism_brief(platform: str = "both") -> Dict[str, Any]:
    """返回轻量化的最新推荐算法与推流规范摘要，供前端运营助手顶部横幅与决策接口直接展示。"""
    state = load_current_push_mechanism()
    updated_at = str(state.get("updated_at") or "")[:16].replace("T", " ") or "近期"
    refresh_days = int(state.get("refresh_days") or 15)
    age_days = int(state.get("age_days") or 0)
    douyin = state.get("douyin") or {}
    wechat = state.get("wechat") or {}
    dynamic = state.get("dynamic_signals") or extract_dynamic_algo_signals(state)

    return {
        "updated_at": updated_at,
        "refresh_days": refresh_days,
        "age_days": age_days,
        "refresh_due": bool(state.get("refresh_due")),
        "refresh_status": state.get("refresh_status") or "ok",
        "douyin": {
            "title": douyin.get("title") or "抖音推荐推流机制",
            "summary": douyin.get("summary") or "AI 行为预测 + 7 天长效赛马漏斗分发",
            "key_metrics": (douyin.get("key_metrics") or [])[:6],
            "operating_rules": (douyin.get("operating_rules") or [])[:4],
            "latest_signals": dynamic.get("douyin_signals") or [],
        },
        "wechat": {
            "title": wechat.get("title") or "视频号推荐推流机制",
            "summary": wechat.get("summary") or "社交关系链 + 算法兴趣分发双引擎",
            "key_metrics": (wechat.get("key_metrics") or [])[:6],
            "operating_rules": (wechat.get("operating_rules") or [])[:4],
            "latest_signals": dynamic.get("wechat_signals") or [],
        },
        "common_rules": state.get("common_rules") or [],
        "regulatory_signals": dynamic.get("regulatory_signals") or [],
    }


def get_account_algo_prescription(platform: str, verdict_id: str, stage: str = "") -> Dict[str, Any]:
    """
    【运营助手·第1步诊断闭环】
    根据账号所属平台（douyin / wechat）、当前诊断症状（verdict_id）与账号阶段（stage），
    结合最新推荐算法与推流规范，生成极具针对性的「平台算法专属处方」。
    """
    state = load_current_push_mechanism()
    updated_at = str(state.get("updated_at") or "")[:10] or "最新"
    norm_plat = "wechat" if "wechat" in str(platform).lower() else "douyin"
    plat_data = state.get(norm_plat) or {}
    dynamic = state.get("dynamic_signals") or extract_dynamic_algo_signals(state)
    key_metrics = plat_data.get("key_metrics") or (
        ["熟人真实互动", "整体停留时长", "复看率", "收藏率", "私域转公域扩散能力", "搜索关键词匹配"]
        if norm_plat == "wechat"
        else ["收藏率", "复访/复看率", "铁粉老粉深度互动", "长停留时长", "前3/5秒初始留存", "优质评论"]
    )
    op_rules = plat_data.get("operating_rules") or []

    if norm_plat == "douyin":
        formula = "AI 行为预测 + 7天长效赛马漏斗（冷启动测前3/5s留存 → 放量池测收藏率/复看率/铁粉互动）"
        by_verdict = {
            "no_recommend": {
                "focus_metrics": ["前3/5秒初始留存", "垂直标签精准度", "原创合规度"],
                "diagnosis_insight": "抖音冷启动池未放量，通常因垂直标签发散、疑似搬运模板感或踩中硬广导流限流词。",
                "algo_actions": [
                    "【算法破冰·标签校准】标题、封面大字与前3秒口播必须同时出现「地域+土地流转/大棚造价/农业政策」核心垂直词，帮巨量五环模型迅速锁定三农精准人群",
                    "【冷启动赛马】采用实勘现场抓包画面起手，严禁固定片头与空洞套话，确保前 3 秒留存率冲破 55% 冷启动线",
                    "【7天长效观察】作品发布后 7 天内严禁随意删除或隐藏有基础播放的作品，避免破坏账号权重与长尾搜索推荐",
                ],
            },
            "no_stay": {
                "focus_metrics": ["前3/5秒初始留存", "条均点击率", "长停留时长"],
                "diagnosis_insight": "曝光进入初始池但 2s 跳出率高，未通过抖音第一轮初始留存赛马漏斗。",
                "algo_actions": [
                    "【首帧视听拦截】0.5 秒内必须出现高反差实景（如铁锹挖土测石层/合同红印特写）+ 首屏黄黑高对比悬念大字",
                    "【首句生死铁律】前 3 秒口播控制在 12-18 字，以感叹号或反问号收尾，直抛金钱损失或认知反差（禁『大家好/今天分享』）",
                    "【搜索种草联动】在标题前 10 字前置具体区县或作物名称，承接抖音「看后搜」与同城推荐双通道流量",
                ],
            },
            "no_finish": {
                "focus_metrics": ["长停留时长", "复访/复看率", "收藏率"],
                "diagnosis_insight": "前 3 秒进来了但中途划走，缺乏结构化信息增量与值得反复回看的干货锚点。",
                "algo_actions": [
                    "【倒逼收藏与复看】按抖音最高权重指标（收藏率 > 复看率），在视频中段放入一张『可截图核对的参数表/造价单/避坑清单』，促使用户暂停复看与点击收藏",
                    "【高密叙事节奏】总时长压在 20-28 秒（1.2倍速），每 5 秒抛出一个可核验数字或现场证据，砍掉一切讲课排比句",
                    "【铁粉深度互动】结尾针对老粉抛出二选一实操争议（如『这种地300一亩你敢接吗？』），拉升评论区停留时长",
                ],
            },
            "no_convert": {
                "focus_metrics": ["优质评论", "收藏率", "转化/成交"],
                "diagnosis_insight": "完播合格但缺乏触发『收藏/评论/私信』的明确工具抓手，未能进入高价值转化池。",
                "algo_actions": [
                    "【单一工具型 CTA】将结尾引导改为『收藏这份18项实勘排雷表，看地现场逐条打钩』或『评论区留地区+面积，帮你测算保本线』",
                    "【看后搜词埋设】在口播结尾与评论区置顶自然植入『芋灵辉农业信息』与地块编号，方便意向客户搜索回访",
                    "【合规避坑】严禁口播直接念手机号或出现『加微信/进群』等抖音高危截流词，改用主页与合规私信承接",
                ],
            },
        }
        default_presc = {
            "focus_metrics": key_metrics[:4],
            "diagnosis_insight": "当前对齐抖音 7 天长效赛马漏斗，核心抓手为「高收藏率 + 高复看率 + 铁粉互动」。",
            "algo_actions": [
                "【冲刺更高流量池】围绕『收藏率 > 复看率』最高加权链，持续输出土地流转避坑清单、大棚造价实测账本与真实勘测案例",
                "【搜索长尾布局】标题与字幕固定埋入『四川/成都周边 + 土地流转/设施大棚/农业政策』精准搜索词",
                "【7天长尾养护】对发布后 24h-72h 收藏率高的作品，通过评论区置顶补充细节问答，二次激活 7 天长效推流",
            ],
        }
    else:
        formula = "社交关系链 + 算法兴趣双引擎（私域点赞/在看/转发 → 撬动『朋友都在看』与搜一搜长尾公域）"
        by_verdict = {
            "no_recommend": {
                "focus_metrics": ["熟人真实互动", "私域转公域扩散能力", "搜索关键词匹配"],
                "diagnosis_insight": "视频号冷启动高度依赖私域关系链点火，若首小时无熟人『点赞/在看/转发』且缺搜索关键词，公域算法很难激活。",
                "algo_actions": [
                    "【私域点火撬公域】发布后 15-30 分钟内，优先转发至朋友圈、老客户群与农友社群，引导 3-5 位真实老客点击『在看（❤️）』与转发，触发『朋友都在看』推荐池",
                    "【微信搜一搜埋词】标题、封面大字与口播前两句必须自然嵌入『地区+土地流转/大棚/农机/政策』热搜词，直接截流微信搜一搜长尾曝光",
                    "【信任分养护】保持真诚稳健的一线实勘语气（1.1倍速），严禁刷量与外链硬广，维护账号长期信任分",
                ],
            },
            "no_stay": {
                "focus_metrics": ["整体停留时长", "熟人真实互动", "复看率"],
                "diagnosis_insight": "视频号受众偏成熟务实，夸张噱头或节奏拖沓会导致熟人圈不愿停留、不愿点『在看』。",
                "algo_actions": [
                    "【熟人社交共鸣开场】前 3 秒用『一线老手实勘交底/真实合同账本』切入（14-22字），封面采用大字号高对比实景图，兼顾中老年农友阅读习惯",
                    "【激发社交背书】内容设计成『值得转给合伙人/村干部/家里人一起避坑』的实用指南，提高熟人转发率",
                    "【全文关键词覆盖】字幕与描述补齐具体区县、作物与政策名称，提升搜一搜精准匹配度",
                ],
            },
            "no_finish": {
                "focus_metrics": ["整体停留时长", "复看率", "收藏率"],
                "diagnosis_insight": "中段干货密度或结构清晰度不足，未能支撑 30-45 秒的完整停留与复看。",
                "algo_actions": [
                    "【黄金三段式处方单】严格控制在 30-45 秒：3秒病症前置 → 20秒实地抓包细节与隐形成本算账 → 7秒可保存核对清单",
                    "【拉升收藏与复看】把核心合同免责条款或造价明细做成清晰字幕条，引导农友『先收藏备用，签字前拿出来对照』",
                    "【多入口联动】关联公众号文章或合规微信客服入口，拉长用户在微信生态内的整体停留时长",
                ],
            },
            "no_convert": {
                "focus_metrics": ["熟人真实互动", "私域转公域扩散能力", "账号信任分"],
                "diagnosis_insight": "有播放但净增关注与评论偏低，未利用好视频号『农友群转发+评论区答疑』的社交转化优势。",
                "algo_actions": [
                    "【社交裂变型 CTA】结尾明确引导：『觉得实在的老乡点个在看，转给身边正准备包地建棚的朋友避坑！』或『评论区报地区和亩数，帮你核对当地口径』",
                    "【私域闭环承接】评论区第一条置顶具体资源编号或答疑指引，24h 内及时回复老乡留言以提升算法互动权重",
                    "【微信全域沉淀】结合视频号主页微信客服/小程序入口，将公域观众无缝沉淀为私域精准客户",
                ],
            },
        }
        default_presc = {
            "focus_metrics": key_metrics[:4],
            "diagnosis_insight": "当前对齐视频号「社交关系链 + 公域算法 + 搜一搜」双引擎，核心抓手为「熟人真实验证（在看/转发）+ 搜索关键词长尾」。",
            "algo_actions": [
                "【私域冷启动SOP】每条发布后第一时间同步朋友圈与核心农友群，用真实熟人『在看/转发』撬动公域推荐池",
                "【搜一搜长尾霸屏】标题、字幕、话题固定布局『地区 + 土地/大棚/补贴/农机』高搜索量词根",
                "【高信任叙事】坚持一线实勘交底与真实算账风格，积累高粘性老粉复看与转发",
            ],
        }

    presc = by_verdict.get(verdict_id, default_presc)
    latest_sigs = dynamic.get("wechat_signals" if norm_plat == "wechat" else "douyin_signals") or []

    return {
        "platform": norm_plat,
        "platform_title": plat_data.get("title") or ("视频号推荐推流机制" if norm_plat == "wechat" else "抖音推荐推流机制"),
        "updated_at": updated_at,
        "core_formula": formula,
        "priority_metrics": key_metrics[:6],
        "focus_metrics": presc["focus_metrics"],
        "diagnosis_insight": presc["diagnosis_insight"],
        "algo_actions": presc["algo_actions"],
        "operating_rules": op_rules[:3],
        "latest_official_signals": latest_sigs[:2],
        "regulatory_redline": (dynamic.get("regulatory_signals") or ["先过合规原创门槛，严禁搬运洗稿与违规导流"])[0],
    }


def enrich_topic_candidate_with_algo(
    candidate: Dict[str, Any],
    platform: str,
    account_id: str,
    verdict_id: str = "",
    core_topic: str = "",
) -> Dict[str, Any]:
    """
    【运营助手·第2步选题参谋闭环】
    为每条候选选题主动注入平台最新推荐算法与推流规范指导（algo_guidance, target_algo_metrics, seo_keywords, compliance_redline），
    使选题从诞生起就自带平台算法基因，并随选题一同送入生产队列。
    """
    if not isinstance(candidate, dict):
        return candidate

    norm_plat = "wechat" if "wechat" in str(platform).lower() else "douyin"
    presc = get_account_algo_prescription(norm_plat, verdict_id or "healthy")
    title = str(candidate.get("title") or "")
    angle = str(candidate.get("creative_angle") or "")
    topic_word = str(core_topic or "土地流转").strip("# ")

    # 提取/生成高价值搜索与垂直标签词 (SEO Keywords)
    seo_kws: List[str] = []
    for kw in ("成都周边", "四川农业", "土地流转", "设施大棚", "实地核验", "农业补贴", "大棚造价", "合同避坑", "农机设备"):
        if kw in title or kw in str(candidate.get("hook_first3s") or ""):
            seo_kws.append(kw)
    if topic_word and topic_word not in seo_kws:
        seo_kws.insert(0, topic_word)
    slot_default_kws = {
        ("douyin", "1"): ["实地核验", "土地流转", "水电路实勘"],
        ("douyin", "2"): ["大棚造价", "农业算账", "适种模型"],
        ("douyin", "3"): ["土地合同", "流转避坑", "设施农用地"],
        ("wechat", "1"): ["地块详勘", "农村土地", "现场核验"],
        ("wechat", "2"): ["农业投资算账", "大棚成本", "经营账本"],
        ("wechat", "3"): ["农村土地政策", "合同排雷", "耕地合规"],
    }.get((norm_plat, str(account_id)), ["土地流转", "实地核验", "农业避坑"])
    for kw in slot_default_kws:
        if kw not in seo_kws and len(seo_kws) < 4:
            seo_kws.append(kw)

    if norm_plat == "douyin":
        target_metrics = ["前3/5秒初始留存", "收藏率", "复访/复看率", "铁粉深度互动"]
        if angle == "asset_fission":
            algo_guidance = (
                "【抖音算法对齐·7天赛马+看后搜】前3秒实景红线桩+面积单价数字直出（锁死初始留存）；"
                "中段展示水电路/土质实测参数表（倒逼截图收藏与复看）；标题与首屏花字埋入区县+品类词承接抖音搜索流量。"
            )
        elif angle == "community_faq":
            algo_guidance = (
                "【抖音算法对齐·铁粉互动+收藏加权】以老乡真实提问弹幕开场触发同温层停留；"
                "正文给出3条可核验判断标准（促收藏）；结尾反问同类农户经历，激发评论区盖楼拉升赛马池权重。"
            )
        else:
            algo_guidance = (
                "【抖音算法对齐·收藏复看第一权重】首句12-18字反差/损失预警钩子（严禁废话开场，压降2s跳出率）；"
                "15秒高密度拆解实勘证据与隐形成本账（每5秒1个新数字，倒逼收藏与二次复看）；保留7天长尾推荐周期。"
            )
    else:
        target_metrics = ["熟人真实互动(在看/转发)", "整体停留时长", "搜索关键词匹配", "私域转公域扩散"]
        if angle == "asset_fission":
            algo_guidance = (
                "【视频号算法对齐·社交裂变+搜一搜】语气平实可信（1.1x稳健语速），标题与字幕埋入『地区+面积+地块类型』承接微信搜一搜；"
                "结尾引导『转给正在找地的朋友一起参谋』，发布后首小时激活私域老客在看与转发。"
            )
        elif angle == "community_faq":
            algo_guidance = (
                "【视频号算法对齐·熟人圈共鸣+在看撬动】用老乡真实求助切入，解答详实接地气；"
                "引导观众『点个在看或转发家族群/农友群提醒避坑』，用私域真实互动撬动『朋友都在看』公域大池。"
            )
        else:
            algo_guidance = (
                "【视频号算法对齐·社交信任+长尾搜索】首句14-22字点明真实痛点与账本反差，30-45秒把病理与核对清单讲透；"
                "自然埋入地域、作物、土地等搜一搜关键词，结尾设计适合转给合伙人/村集体的协同决策钩子。"
            )

    candidate["algo_guidance"] = algo_guidance
    candidate["target_algo_metrics"] = target_metrics
    candidate["seo_keywords"] = seo_kws[:4]
    candidate["compliance_redline"] = presc["regulatory_redline"]
    candidate["algo_updated_at"] = presc["updated_at"]
    return candidate


def build_push_mechanism_prompt_injection(
    platform: str = "both",
    verdict_id: str = "",
    algo_guidance: str = "",
    target_metrics: Optional[List[str]] = None,
    seo_keywords: Optional[List[str]] = None,
) -> str:
    """
    将抓取的最新推流机制 + 账号诊断症状处方 + 选题专属算法要求，
    转化为大模型短视频文案生成的硬约束注入块。
    platform: 'douyin' | 'wechat' | 'both'
    """
    state = load_current_push_mechanism()
    if not state:
        return ""

    raw_p = str(platform or "both").lower()
    if "wechat" in raw_p or "channel" in raw_p:
        norm_plat = "wechat"
    elif "douyin" in raw_p:
        norm_plat = "douyin"
    else:
        norm_plat = "both"

    updated_at = str(state.get("updated_at") or "")[:10] or "近期"
    douyin = state.get("douyin") or {}
    wechat = state.get("wechat") or {}
    dynamic = state.get("dynamic_signals") or extract_dynamic_algo_signals(state)

    lines = [
        f"\n【平台官方最新推荐算法与推流规范·必须严格对齐指标（更新时间：{updated_at}）】",
    ]

    # 1. 核心推流考核加权指标链（倒逼文案结构）
    if norm_plat in ("douyin", "both") and douyin:
        metrics = " > ".join(douyin.get("key_metrics", [])[:6])
        lines.append(f"1. 【抖音推荐加权链】：{metrics}")
        lines.append(
            "   - 动作倒逼：前 3-5 秒必须设计强吸引力钩子（反差/痛点/悬念，12-18字感叹或反问），严打废话开场以锁死初始留存；"
            "正文必须是可核验、可对照的结构化干货/避坑清单，倒逼用户「点击收藏」与「二次复看」；"
            "标题与口播埋入地域+品类搜索词承接「看后搜」；结尾设计单一明确互动议题激发评论。"
        )
        for sig in (dynamic.get("douyin_signals") or [])[:2]:
            lines.append(f"   - 最新风向：{sig}")

    if norm_plat in ("wechat", "both") and wechat:
        w_metrics = " > ".join(wechat.get("key_metrics", [])[:6])
        idx_num = "2" if norm_plat == "both" else "1"
        lines.append(f"{idx_num}. 【微信视频号分发双引擎】：{w_metrics}")
        lines.append(
            "   - 动作倒逼：以社交信任为基石，语气务求真诚平实、一线交底，切忌浮夸喊叫；"
            "标题、口播与字幕自然埋入地域、作物、农机或土地搜索关键词，承接微信「搜一搜」长尾流量；"
            "内容兼顾老农人与新农人，结尾设计适宜熟人「点在看」及转发给合伙人/农友群的实用工具价值。"
        )
        for sig in (dynamic.get("wechat_signals") or [])[:2]:
            lines.append(f"   - 最新风向：{sig}")

    # 2. 若上游运营助手传入了本账号诊断症状或本条选题专属算法指导，强制注入！
    if verdict_id or algo_guidance or target_metrics or seo_keywords:
        lines.append("【短视频运营助手·本条专属算法处方（最高优先级执行）】：")
        if verdict_id:
            presc = get_account_algo_prescription(norm_plat if norm_plat != "both" else "douyin", verdict_id)
            lines.append(f"   - 针对当前账号症状（{verdict_id}）的算法破局重点：{presc.get('diagnosis_insight', '')}")
            for act in (presc.get("algo_actions") or [])[:2]:
                lines.append(f"   - 处方动作：{act}")
        if algo_guidance:
            lines.append(f"   - 选题推流规范指导：{algo_guidance}")
        if target_metrics:
            lines.append(f"   - 本条主攻算法指标：{'、'.join(str(m) for m in target_metrics)}")
        if seo_keywords:
            lines.append(f"   - 必埋搜索/垂直标签词：{'、'.join(str(k) for k in seo_keywords)}（须自然融入标题、前3秒或字幕）")

    # 3. 官方最新运营与推流原则
    op_rules = []
    if norm_plat in ("douyin", "both"):
        op_rules.extend(douyin.get("operating_rules", [])[:3])
    if norm_plat in ("wechat", "both"):
        op_rules.extend(wechat.get("operating_rules", [])[:2])
    if op_rules:
        lines.append("【平台运营最新动作红线】：")
        for r in op_rules:
            lines.append(f"   - {r}")

    # 4. 官方抓取源最新治理避坑摘录
    governance_excerpts = list(dynamic.get("regulatory_signals") or [])
    for src in state.get("sources", []):
        excerpt = src.get("excerpt", "").strip()
        title = src.get("title", "")
        if "安全" in title or "治理" in title or "网信" in title or "信任" in title:
            cleaned = re.sub(r"\s+", " ", excerpt)[:80]
            if cleaned and "JavaScript" not in cleaned:
                governance_excerpts.append(f"{title}提示：{cleaned}")

    if governance_excerpts:
        lines.append("【官方生态治理最新避坑提示】：")
        for g in governance_excerpts[:3]:
            lines.append(f"   - {g}")

    lines.append("【算法对齐硬要求】：生成的标题、口播与分镜必须严格满足上述加权指标逻辑与专属处方，拒绝任何违规导流与低质模板感！\n")
    return "\n".join(lines)


def get_push_mechanism_compliance_notes() -> List[str]:
    """提取平台最新治理规则中的红线关注点，供合规质检使用。"""
    state = load_current_push_mechanism()
    notes = []
    for r in state.get("common_rules", []):
        notes.append(r)
    dynamic = state.get("dynamic_signals") or extract_dynamic_algo_signals(state)
    for sig in dynamic.get("regulatory_signals") or []:
        if sig not in notes:
            notes.append(sig)
    for src in state.get("sources", []):
        if src.get("status") == "ok" and src.get("excerpt"):
            excerpt = src.get("excerpt", "")
            if any(w in excerpt for w in ["合规", "治理", "打击", "处罚", "违规", "清朗"]):
                notes.append(f"{src.get('title')}: {excerpt[:120]}")
    return notes


def get_push_mechanism_application_status() -> Dict[str, Any]:
    """获取推流规范在 8899 工作台各业务模块中的实装与应用状态（6大核心闭环）。"""
    state = load_current_push_mechanism()
    has_state = bool(state)
    updated_at = state.get("updated_at", "")
    sources_count = len(state.get("sources", []))

    return {
        "enabled": True,
        "active": has_state,
        "updated_at": updated_at,
        "sources_count": sources_count,
        "integrated_modules": [
            {
                "module_id": "assistant_diagnose",
                "name": "1. 运营助手·账号流量急诊与算法处方",
                "status": "active",
                "description": "结合抖音7天赛马漏斗与视频号社交+搜一搜双引擎，为每个账号症状开具平台专属算法纠偏处方",
            },
            {
                "module_id": "assistant_topic_propose",
                "name": "2. 运营助手·选题参谋算法对齐与SEO埋词",
                "status": "active",
                "description": "每条候选选题自动配齐主攻算法指标(收藏/复看/在看)、搜一搜长尾关键词、推流结构指导与合规红线",
            },
            {
                "module_id": "content_loop_dispatch",
                "name": "3. 选题队列与六账号自动排产加权",
                "status": "active",
                "description": "选题入队完整携带算法处方，自动排产按算法对齐度评分择优并分平台下发至生产管线",
            },
            {
                "module_id": "daily_ops",
                "name": "4. 今日编排·出片大模型双轨文案生成与改写",
                "status": "active",
                "description": "按目标账号所属平台(抖音/视频号)+症状处方+选题算法要求三合一动态注入Prompt",
            },
            {
                "module_id": "asr_video_workflow",
                "name": "5. ASR智能口播策划与矩阵发布协同",
                "status": "active",
                "description": "多视频拆解、标题五维门禁与话题标签严格对齐最新推荐加权指标",
            },
            {
                "module_id": "compliance_and_review",
                "name": "6. 合规治理门禁与2h/24h/72h赛马复盘及晨报",
                "status": "active",
                "description": "同步网信办与安全中心最新红线，按2h冷启动/24h收藏加热/72h长尾保流执行复盘与08:00晨报指导",
            },
        ],
    }
