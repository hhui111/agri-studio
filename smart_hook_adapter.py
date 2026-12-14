#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
smart_hook_adapter.py — 农业知识合集短视频黄金 3 秒强吸引力钩子自适应适配器

【核心业务定位】
针对 8899 工作台五大农业知识合集（第二轮土地延包、设施大棚造价、种粮补贴申领、农机装备服务、防灾减灾实操）
及四维 AI 选题矩阵，根据内容主题特征与受众痛点自动匹配四种爆款短视频钩子模型：
  - 方案 A（危机与损失恐惧型）：适用政策法理、确权红线、承包合同争议
  - 方案 B（辟谣维权与资金被卡型）：适用强农惠农直补、先建后补申报、资金倒查追缴
  - 方案 C（大户算账与工程防坑型）：适用大棚选型、设施造价、隐性成本、每亩盈亏线
  - 方案 D（认知颠覆与错误纠偏型）：适用田保姆托管、智能农机作业、农时抗灾排涝实操

【多模态视听增强配置】
  - 开场 0.5s 视听唤醒 SFX 预置
  - 前 3.0s 动态警告浮标（Hook Badge）高亮渲染
  - 前 5.0s 语速加急（+8% ~ 10%）节奏控制
"""

from typing import Dict, Any, Optional, Tuple
from pathlib import Path


# ─────────────────────────────────────────────────────────────
# 一、四大短视频钩子模型元数据定义
# ─────────────────────────────────────────────────────────────

SCHEME_HOOK_DEFINITIONS = {
    "A": {
        "scheme_id": "A",
        "name": "危机与损失恐惧型",
        "psychological_driver": "损失厌恶（Loss Aversion）— 恐惧资产被收回、补偿清零与政策触雷",
        "badge_text": "【⚠️ 政策红线预警】",
        "badge_colors": {
            "fill": (220, 38, 38, 235),       # 警报深红底
            "border": (254, 240, 138, 255),   # 柠檬黄高亮边框
            "text": (255, 255, 255, 255),     # 纯白大字
        },
        "sfx_cue": "alert_drop_bass",          # 0.5s 低频震颤唤醒音
        "speech_rate_mod": "+8%",              # 前 5 秒语速适度加急
        "hook_template": "千万别以为{subject}一到期，你的{asset}就高枕无忧了！如果触碰这{count}种红线，你的{asset}不仅可能被{penalty}，投入{cost}连一分钱补偿都拿不到！",
    },
    "B": {
        "scheme_id": "B",
        "name": "辟谣维权与资金被卡型",
        "psychological_driver": "利益穿透与权益焦虑 — 破除补贴申请信息差与被卡痛点",
        "badge_text": "【💰 资金审核卡点】",
        "badge_colors": {
            "fill": (180, 83, 9, 235),        # 琥珀金棕底
            "border": (253, 224, 71, 255),    # 金黄边框
            "text": (255, 255, 255, 255),     # 纯白大字
        },
        "sfx_cue": "coin_cash_ping",          # 到账警醒金属音
        "speech_rate_mod": "+6%",
        "hook_template": "承包了{scale}，别人一亩领{benefit}，为什么你的补贴一分钱没到账还被直接卡住？不是你没资格，而是申报卡在{audit_step}这一个致命细节上！",
    },
    "C": {
        "scheme_id": "C",
        "name": "大户算账与工程防坑型",
        "psychological_driver": "商业避坑与投资止损 — 揭露工程队偷工减料与隐性成本吞噬利润",
        "badge_text": "【🔨 施工偷工排雷】",
        "badge_colors": {
            "fill": (185, 28, 28, 235),       # 砖红底色
            "border": (245, 158, 11, 255),    # 警示橙黄边框
            "text": (255, 255, 255, 255),
        },
        "sfx_cue": "metal_gauge_strike",      # 机械量尺卡尺撞击声
        "speech_rate_mod": "+10%",
        "hook_template": "建{facility}造价一旦超过{price_benchmark}一平，你前面{years}年全是在替工程队白打工！偷工减料{material_fault}，一场{disaster}就能让你几十上百万资产瞬间报废！",
    },
    "D": {
        "scheme_id": "D",
        "name": "认知颠覆与错误纠偏型",
        "psychological_driver": "打破惯性思维与经验陷阱 — 纠正常规自杀式农事操作",
        "badge_text": "【❌ 致命误区纠偏】",
        "badge_colors": {
            "fill": (15, 23, 42, 235),        # 藏青深色底
            "border": (56, 189, 248, 255),    # 科技亮蓝边框
            "text": (250, 204, 21, 255),      # 荧光黄色大字
        },
        "sfx_cue": "emergency_brake_cue",     # 刹车急停/警讯提示音
        "speech_rate_mod": "+8%",
        "hook_template": "搞了十几年农业的老把式，千万别再凭老经验办这事了！{wrong_action}不仅救不了庄稼，反而直接导致{severe_result}！最新权威实测数据告诉你，这{count}个致命误区必须马上纠正！",
    },
}


# ─────────────────────────────────────────────────────────────
# 二、合集与题材类型自动适配映射表
# ─────────────────────────────────────────────────────────────

# 五大旗舰知识合集默认钩子方案映射
KNOWLEDGE_COLLECTION_HOOK_MAPPING = {
    "series_land_extension_30y": {
        "default_scheme": "A",
        "episode_schemes": {
            1: "A",  # 第1集：整省试点法理红线与收地风险（方案A）
            2: "A",  # 第2集：四步法定程序，走错一步老权证失效（方案A）
            3: "A",  # 第3集：流转大户防毁约平移续签，强拆与涨租风险（方案A）
            4: "A",  # 第4集：进城落户与非粮化地块确权限制（方案A）
            5: "B",  # 第5集：面积缩水与四至争议维权调处（方案B维权型）
            6: "B",  # 第6集：新权证领钱红线与补贴信贷通道（方案B资金型）
        }
    },
    "series_greenhouse_cost_accounting": {
        "default_scheme": "C",
        "episode_schemes": {
            1: "C",  # 第1集：南北方温室平米造价真实区间与适种匹配（方案C）
            2: "C",  # 第2集：骨架钢管防风雪抗压，偷工减料0.5mm压塌（方案C）
            3: "C",  # 第3集：变压器、渠网与水肥隐性成本账（方案C）
            4: "C",  # 第4集：亩均投入保本线精算（方案C）
            5: "A",  # 第5集：设施农用地备案大棚房防强拆红线（方案A法理合规型）
        }
    },
    "series_grain_subsidy_handbook": {
        "default_scheme": "B",
        "episode_schemes": {
            1: "B",  # 第1集：大户每年能领哪几笔钱，为什么别人领几百你领几十（方案B）
            2: "B",  # 第2集：申报门槛与合同备案一票否决细节（方案B）
            3: "B",  # 第3集：申报流程与绿色通道资料一次备齐（方案B）
            4: "A",  # 第4集：先建后补项目终验与防追回铁律（方案A风险防追回型）
        }
    },
    "series_socialized_machinery_services": {
        "default_scheme": "D",
        "episode_schemes": {
            1: "B",  # 第1集：大马力农机补贴额度与优机优补申领（方案B）
            2: "D",  # 第2集：田保姆单环节/全托管定价机制与服务误区（方案D）
            3: "C",  # 第3集：农机作业燃油折旧精算，盈亏线（方案C）
            4: "D",  # 第4集：老把式算不透北斗导航回报（方案D）
            5: "A",  # 第5集：合作社散伙风险与机手安全规程（方案A）
        }
    },
    "series_disaster_prevention_weather": {
        "default_scheme": "D",
        "episode_schemes": {
            1: "D",  # 第1集：暴雨洪涝黄金24小时抢护误区（方案D）
            2: "D",  # 第2集：排涝水泵进水滤网与应急操作误区（方案D）
            3: "A",  # 第3集：水淹农田灾后处置与施肥死苗红线（方案A/D）
            4: "B",  # 第4集：农业保险现场定损与理赔被拒维权（方案B）
        }
    },
}

# 四维 AI 主题矩阵与赛道兜底映射
LANE_OR_DIMENSION_HOOK_MAPPING = {
    "compliance": "A",           # 合规政策赛道 -> 优先方案 A (危机与损失恐惧型)
    "policy_timeliness": "A",    # 政策时效维度 -> 优先方案 A (危机与损失恐惧型)
    "customer_concerns": "C",    # 经营顾虑维度 -> 优先方案 C (商业账本防坑型)
    "feasibility": "C",          # 可行性精算赛道 -> 优先方案 C (商业账本防坑型)
    "industrial_features": "D",  # 产业实操特征 -> 优先方案 D (认知颠覆纠偏型)
    "seasonal_phenology": "D",   # 物候农时防灾 -> 优先方案 D (认知颠覆纠偏型)
}


# ─────────────────────────────────────────────────────────────
# 三、核心接口实现
# ─────────────────────────────────────────────────────────────

def resolve_hook_scheme_for_topic(
    series_id: str,
    episode_index: int = 1,
    topic_info: Optional[Dict[str, Any]] = None,
    preferred_scheme: Optional[str] = None
) -> Dict[str, Any]:
    """
    根据合集 ID、分集序号与主题信息，智能裁决适配的爆款钩子方案定义。

    参数:
      series_id: 知识合集标识 (如 'series_land_extension_30y')
      episode_index: 分集序号 (1, 2, ...)
      topic_info: 选题上下文元数据 (含 title, lane, dimension 等)
      preferred_scheme: 显式强行指定的方案 (如用户明确选择 'A')

    返回:
      SCHEME_HOOK_DEFINITIONS 对应的方案配置字典
    """
    if preferred_scheme and preferred_scheme.upper() in SCHEME_HOOK_DEFINITIONS:
        chosen_scheme = preferred_scheme.upper()
        return SCHEME_HOOK_DEFINITIONS[chosen_scheme]

    topic_info = topic_info or {}
    sid = str(series_id or topic_info.get("series_id", "")).strip()
    title = str(topic_info.get("title", "")).strip()
    lane = str(topic_info.get("lane", "")).strip()
    dim = str(topic_info.get("dimension") or topic_info.get("series_dimension", "")).strip()

    # 1. 优先从旗舰知识合集映射表查询
    if sid in KNOWLEDGE_COLLECTION_HOOK_MAPPING:
        cfg = KNOWLEDGE_COLLECTION_HOOK_MAPPING[sid]
        ep_map = cfg.get("episode_schemes", {})
        if episode_index in ep_map:
            scheme_id = ep_map[episode_index]
            return SCHEME_HOOK_DEFINITIONS[scheme_id]
        scheme_id = cfg.get("default_scheme", "A")
        return SCHEME_HOOK_DEFINITIONS[scheme_id]

    # 2. 从赛道与四维矩阵维度查询
    if lane in LANE_OR_DIMENSION_HOOK_MAPPING:
        scheme_id = LANE_OR_DIMENSION_HOOK_MAPPING[lane]
        return SCHEME_HOOK_DEFINITIONS[scheme_id]

    if dim in LANE_OR_DIMENSION_HOOK_MAPPING:
        scheme_id = LANE_OR_DIMENSION_HOOK_MAPPING[dim]
        return SCHEME_HOOK_DEFINITIONS[scheme_id]

    # 3. 关键词文本语义智能判定
    if any(k in title for k in ("红线", "延包", "强拆", "收回", "违法", "合规", "法律", "底线")):
        return SCHEME_HOOK_DEFINITIONS["A"]
    if any(k in title for k in ("补贴", "直补", "先建后补", "资金", "申报", "领钱", "审核")):
        return SCHEME_HOOK_DEFINITIONS["B"]
    if any(k in title for k in ("造价", "大棚", "温室", "成本", "盈亏", "算账", "偷工减料", "骨架")):
        return SCHEME_HOOK_DEFINITIONS["C"]
    if any(k in title for k in ("农机", "田保姆", "防灾", "排涝", "误区", "老把式", "抢收", "暴雨")):
        return SCHEME_HOOK_DEFINITIONS["D"]

    # 4. 默认兜底：方案 A (高警惕危机型完播率最高)
    return SCHEME_HOOK_DEFINITIONS["A"]


def build_adapted_opening_script(
    series_id: str,
    episode_index: int = 1,
    topic_info: Optional[Dict[str, Any]] = None,
    preferred_scheme: Optional[str] = None
) -> Dict[str, Any]:
    """
    根据匹配出的钩子方案，为特定合集与分集动态装配短视频黄金 3 秒高完播率开场文案。
    """
    scheme = resolve_hook_scheme_for_topic(series_id, episode_index, topic_info, preferred_scheme)
    scheme_id = scheme["scheme_id"]

    topic_info = topic_info or {}
    sid = str(series_id or topic_info.get("series_id", "")).strip()

    # ── 针对【第二轮土地延包30年·第1~6集】的专属深度定制 ──
    if sid == "series_land_extension_30y":
        if episode_index == 1:
            hook_text = "千万别以为二轮延包一到期，你的地就高枕无忧了！如果触碰这三种红线，你的地不仅可能被村集体依法收回，投入几十上百万建的设施连一分钱补偿都拿不到！"
            policy_bridge = "依据中办、国办印发的《关于保持土地承包关系稳定并长久不变的意见》，以及《农村土地承包法》最新规定，第二轮延包全国整省推进中，这三大收地雷区必须提前排查！"
        elif episode_index == 2:
            hook_text = "千万别以为土地延包文件一下来，换发新证就是走个过场！如果四步法定程序走错一步，或者申报要件漏了一项，老承包权证很可能直接作废失效，投入几十上百万全被卡住！"
            policy_bridge = "依据农业农村部《农村土地承包合同管理办法》及整省推进落地规程，土地延包落地严格遵循四步法定程序，老农人和大户赶紧对照自查！"
        elif episode_index == 3:
            hook_text = "流转大户最怕二轮延包！你签了二十年的土地流转合同，原承包户一旦以延包为由单方面毁约收地或者漫天涨租，你的大棚和地上附着物可能血本无归！"
            policy_bridge = "依据最高人民法院指导案例及《农村土地承包法》，流转合同延包平移续签有三道法理铁律，必须提前把补充协议签死防违约！"
        elif episode_index == 4:
            hook_text = "全家进城落户了，老家的承包地还会不会被强行收回？你的地如果违规种了草皮苗木，新一轮延包确权到底给不给发证？触碰这两大红线很可能直接停发新证！"
            policy_bridge = "依据自然资源部与农业农村部最新负面清单，进城落户承包权受国家法律刚性保护，但基本农田非粮化整改有绝对红线！"
        elif episode_index == 5:
            hook_text = "权证上白纸黑字写着十亩地，GPS实地测绘下来只有八亩半，白白多掏好几年冤枉地租！为什么缩水的一亩半地租没人认账？调处纠纷千万别私下吵架，卡点全在法定调处程序上！"
            policy_bridge = "依照《农村土地承包经营纠纷调解仲裁法》，遇到地块面积缩水和四至边界争议，教你用好三招法定维权通道，把糊涂账查得清清楚楚！"
        elif episode_index == 6:
            hook_text = "延包新不动产权证书拿到手，千万别锁进柜子压箱底！别人拿着新权证一年多领几十万补贴、办下低息贷款，为什么你的申请却被直接卡住？不是你没资格，而是申报卡在这三个关键节点上！"
            policy_bridge = "依据财政部与农业农村部最新强农惠农政策，二轮延包新权证是撬动三项核心扶持资金的黄金通行证，大户一次备齐材料合规落袋！"
        else:
            hook_text = "千万别以为手续办完就能高枕无忧！动工经营前如果不搞清法理红线，你的投资不仅随时可能被叫停收回，连一分钱补偿都拿不到！"
            policy_bridge = "依据权威部门发布的相关法规与指导意见，这几大违规雷区必须提前排查封账！"

        full_opening = f"{hook_text}{policy_bridge}"
        return {
            "scheme_id": scheme_id,
            "scheme_name": scheme["name"],
            "hook_text": hook_text,
            "policy_bridge": policy_bridge,
            "full_opening": full_opening,
            "badge_text": scheme["badge_text"],
            "badge_colors": scheme["badge_colors"],
            "sfx_cue": scheme["sfx_cue"],
            "speech_rate_mod": scheme["speech_rate_mod"],
        }

    # ── 通用自适应装配逻辑 ──
    raw_hook = topic_info.get("hook", "")
    authority = topic_info.get("authority_source") or "农业农村部标准规范"
    doc_no = topic_info.get("doc_no") or ""

    if scheme_id == "A":
        badge_text = "【⚠️ 政策红线预警】"
        hook_text = f"千万别以为手续办完就能高枕无忧！动工经营前如果不搞清这三大法理红线，你的投资不仅随时可能被叫停收回，连一分钱补偿都拿不到！"
        bridge_text = f"依据权威部门发布的相关法规与指导意见，这几大违规雷区必须提前排查封账！"
    elif scheme_id == "B":
        badge_text = "【💰 资金审核卡点】"
        hook_text = f"承包了几百亩地，别人一亩领几百块补贴，为什么你的申报一交上去就被直接驳回？不是你没资格，而是申报卡在村镇审核这一个致命细节上！"
        bridge_text = f"依照{authority}最新直补规范，带你一次备齐材料，确保国家扶持资金合规安全直达公户！"
    elif scheme_id == "C":
        badge_text = "【🔨 施工偷工排雷】"
        hook_text = f"大棚造价敢超75块一平，你前面三年全是在替工程队白打工！工程队钢管厚度偷工减料半毫米，一场暴雪就能让你几十万大棚瞬间报废！"
        bridge_text = f"对照国家农业设施工程荷载标准，老农人带你算透这本每平米真实造价与隐性工程账！"
    else:  # D
        badge_text = "【❌ 致命误区纠偏】"
        hook_text = f"搞了十几年农业的老把式，千万别再凭老经验办这事了！常规做法不仅救不了庄稼，反而直接导致重大损失！"
        bridge_text = f"依据专家团队与实测数据，这套标准化作业规范赶紧收藏备用！"

    if raw_hook and len(raw_hook) > 10:
        # 若已有高质量 hook，融入方案前缀
        hook_text = f"{raw_hook}"

    full_opening = f"{hook_text}{bridge_text}"

    return {
        "scheme_id": scheme_id,
        "scheme_name": scheme["name"],
        "hook_text": hook_text,
        "policy_bridge": bridge_text,
        "full_opening": full_opening,
        "badge_text": badge_text,
        "badge_colors": scheme["badge_colors"],
        "sfx_cue": scheme["sfx_cue"],
        "speech_rate_mod": scheme["speech_rate_mod"],
    }


def build_card_0_data(
    series_id: str,
    episode_index: int = 1,
    topic_info: Optional[Dict[str, Any]] = None,
    preferred_scheme: Optional[str] = None
) -> Dict[str, Any]:
    """
    根据合集与爆款钩子方案智能生成 Card 0（开场排雷钩子卡片）高保真结构化渲染数据。
    """
    scheme = resolve_hook_scheme_for_topic(series_id, episode_index, topic_info, preferred_scheme)
    scheme_id = scheme["scheme_id"]
    topic_info = topic_info or {}
    sid = str(series_id or topic_info.get("series_id", "")).strip()
    topic_title = str(topic_info.get("title") or topic_info.get("series_title") or "农业实务核心要点").strip()

    # 1. 针对【第二轮土地延包30年·第1~6集】的方案 A/B 专属排雷卡片
    if sid == "series_land_extension_30y":
        if episode_index == 1:
            return {
                "badge_text": "【⚠️ 政策红线预警】",
                "badge_colors": scheme["badge_colors"],
                "tag": "核心预警",
                "title": "二轮延包到期 · 绝非高枕无忧",
                "items": [
                    {"label": "① 触碰三类红线：", "value": "依法收回承包地", "note": "（村集体依规强制收回，承包权灭失）", "color": (248, 113, 113, 255)},
                    {"label": "② 设施补偿归零：", "value": "一分钱都拿不到", "note": "（投入几十上百万大棚喷灌分文不赔）", "color": (250, 204, 21, 255)},
                    {"label": "③ 2026全国整省：", "value": "政策推进动真格", "note": "（长久不变大稳定，违规翻盖无缓冲）", "color": (56, 189, 248, 255)},
                ],
                "warning_tag": "避雷提醒",
                "warning_head": "三大收地雷区必须提前排查封账！",
                "warning_desc": "严守「大稳定、小调整」法理防线，杜绝资产重大损失！",
            }
        elif episode_index == 2:
            return {
                "badge_text": "【⚠️ 政策红线预警】",
                "badge_colors": scheme["badge_colors"],
                "tag": "程序预警",
                "title": "延包法定四步 · 走错老证失效",
                "items": [
                    {"label": "① 遗漏关键要件：", "value": "四件套缺一不可", "note": "（身份证户籍簿老合同承包权证）", "color": (248, 113, 113, 255)},
                    {"label": "② 村务公示违规：", "value": "必须满十五天", "note": "（未公示或异议未核准直接按手印无效）", "color": (250, 204, 21, 255)},
                    {"label": "③ 错办继承变更：", "value": "离世成员份额", "note": "（共有人名单未变更导致权证作废）", "color": (56, 189, 248, 255)},
                    {"label": "④ 私自代签冒领：", "value": "亲笔核验手印", "note": "（严禁他人私自代签必须户主亲笔按手印）", "color": (239, 68, 68, 255)},
                ],
                "warning_tag": "程序底线",
                "warning_head": "申报四步法定流程必须步步留痕！",
                "warning_desc": "依照农业农村部整省推进规范，严防权证失效失去承包地！",
            }
        elif episode_index == 3:
            return {
                "badge_text": "【⚠️ 政策红线预警】",
                "badge_colors": scheme["badge_colors"],
                "tag": "合同预警",
                "title": "流转合同衔接 · 严防毁约收地",
                "items": [
                    {"label": "① 原承包户毁约：", "value": "以延包为由收地", "note": "（约定继续履行条款受法律刚性保护）", "color": (248, 113, 113, 255)},
                    {"label": "② 租金递增红线：", "value": "拒绝单方面暴涨", "note": "（必须严格按照老合同约定幅度执行）", "color": (250, 204, 21, 255)},
                    {"label": "③ 地上设施归属：", "value": "白纸黑字写对赌", "note": "（大棚喷灌设施必须明确清算赔偿）", "color": (56, 189, 248, 255)},
                ],
                "warning_tag": "法理防线",
                "warning_head": "延包前必须签订平移补充协议！",
                "warning_desc": "最高法指导案例明确平移顺延，村集体盖章鉴证加固防线！",
            }
        elif episode_index == 4:
            return {
                "badge_text": "【⚠️ 政策红线预警】",
                "badge_colors": scheme["badge_colors"],
                "tag": "权属红线",
                "title": "进城落户非粮化 · 两大铁律",
                "items": [
                    {"label": "① 进城落户权益：", "value": "严禁强迫退出收回", "note": "（任何组织不得剥夺农民合法承包权）", "color": (56, 189, 248, 255)},
                    {"label": "② 耕地非粮化查：", "value": "违规占用一律清退", "note": "（占用基本农田种草皮苗木暂缓发证）", "color": (248, 113, 113, 255)},
                    {"label": "③ 长年撂荒抛荒：", "value": "超两年取消补贴", "note": "（通过社会化托管或依法流转防空置）", "color": (250, 204, 21, 255)},
                ],
                "warning_tag": "避雷警示",
                "warning_head": "坚守耕地红线守牢合法土地资产！",
                "warning_desc": "自然资源部与农业农村部负面清单，违规非粮化限期整改！",
            }
        elif episode_index == 5:
            return {
                "badge_text": "【💰 资金审核卡点】",
                "badge_colors": scheme["badge_colors"],
                "tag": "资金卡点",
                "title": "面积缩水与纠纷 · 三大调处通道",
                "items": [
                    {"label": "① 历史航测误差：", "value": "导致纸面面积虚高", "note": "（GPS实测精准对账杜绝冤枉地租）", "color": (248, 113, 113, 255)},
                    {"label": "② 公摊沟渠路系：", "value": "未核减公摊扣除比", "note": "（明确公摊扣减系数按实测净地结算）", "color": (250, 204, 21, 255)},
                    {"label": "③ 四至争议调处：", "value": "启动仲裁委员会", "note": "（村组实地拉尺以二轮航测数字正射图为准）", "color": (56, 189, 248, 255)},
                ],
                "warning_tag": "申领要领",
                "warning_head": "遇到地块面积缩水立即启动法定调处！",
                "warning_desc": "依据农村土地承包纠纷调解仲裁法，杜绝按虚高纸面面积付款！",
            }
        elif episode_index == 6:
            return {
                "badge_text": "【💰 资金审核卡点】",
                "badge_colors": scheme["badge_colors"],
                "tag": "申报卡点",
                "title": "延包新权证 · 三大资金申报通道",
                "items": [
                    {"label": "① 耕地地力补贴：", "value": "新权证直接打卡", "note": "（核定有效面积直达个人一卡通）", "color": (52, 211, 153, 255)},
                    {"label": "② 农村产权抵押：", "value": "低息信贷黄金资质", "note": "（凭经营权证向农发行申请3.25%低息）", "color": (56, 189, 248, 255)},
                    {"label": "③ 高标准田建设：", "value": "每亩千元补贴通道", "note": "（纳入新型经营主体名录库按图申报）", "color": (250, 204, 21, 255)},
                ],
                "warning_tag": "申领要领",
                "warning_head": "新不动产权证书是申报涉农补贴通行证！",
                "warning_desc": "依据财政部与农业农村部惠农政策，一次备齐资料合规落袋！",
            }
    elif sid == "series_grain_subsidy_handbook" or "补贴" in sid or "补贴" in topic_title:
        if episode_index == 1:
            return {
                "badge_text": "【💰 种粮补贴漏报排查】",
                "badge_colors": scheme["badge_colors"],
                "tag": "漏报排查",
                "title": "别人一亩领400多你只领几十块 · 四大补贴排查",
                "items": [
                    {"label": "① 补贴金额悬殊：", "value": "一亩差三百多元", "note": "（别人领四百多/亩，自己只领几十块）", "color": (248, 113, 113, 255)},
                    {"label": "② 四大通道漏报：", "value": "政策信息不畅", "note": "（耕地地力+农资+大户奖补+单产攻关）", "color": (250, 204, 21, 255)},
                    {"label": "③ 权威政策依据：", "value": "财农〔2023〕24号", "note": "（财政部农业农村部下达耕地建设与利用资金）", "color": (56, 189, 248, 255)},
                ],
                "warning_tag": "政策底线",
                "warning_head": "政策铁律：谁种粮谁受益，绝不落空！",
                "warning_desc": "依照财政部财农〔2023〕24号通知，全面自查合规足额领齐！",
            }

    # 2. 四大方案通用自适应 Card 0 结构
    if scheme_id == "A":
        return {
            "badge_text": scheme["badge_text"],
            "badge_colors": scheme["badge_colors"],
            "tag": "政策红线",
            "title": f"{topic_title[:14]} · 动工经营前三必核",
            "items": [
                {"label": "① 触碰法理红线：", "value": "随时面临清退", "note": "（严禁违规占用耕地或擅自改变用途）", "color": (248, 113, 113, 255)},
                {"label": "② 地上设施补偿：", "value": "违规分文不赔", "note": "（未办合规备案投资面临全额损失）", "color": (250, 204, 21, 255)},
                {"label": "③ 政策动态监管：", "value": "倒查严格动真格", "note": "（长久稳定大原则，违规经营无侥幸）", "color": (56, 189, 248, 255)},
            ],
            "warning_tag": "排雷警示",
            "warning_head": "三大政策雷区动工前必须排查清楚！",
            "warning_desc": "严守国家土地与产业政策红线，杜绝重大经济损失！",
        }
    elif scheme_id == "B":
        return {
            "badge_text": scheme["badge_text"],
            "badge_colors": scheme["badge_colors"],
            "tag": "资金卡点",
            "title": f"{topic_title[:14]} · 补贴申报致命细节",
            "items": [
                {"label": "① 申报一票否决：", "value": "流转合同未备案", "note": "（未经村镇两级鉴证平台一律不予发放）", "color": (248, 113, 113, 255)},
                {"label": "② 弃耕撂荒超期：", "value": "直接停发补贴", "note": "（抛荒超两年一律取消耕地地力补贴）", "color": (250, 204, 21, 255)},
                {"label": "③ 倒查穿透审计：", "value": "违规全额追回", "note": "（虚报冒领追缴资金并列入失信黑名单）", "color": (56, 189, 248, 255)},
            ],
            "warning_tag": "申领要领",
            "warning_head": "申报四件套材料必须一次备齐！",
            "warning_desc": "依照农业农村部最新直补规范，确保国家补贴合规直达公户！",
        }
    elif scheme_id == "C":
        return {
            "badge_text": scheme["badge_text"],
            "badge_colors": scheme["badge_colors"],
            "tag": "造价排雷",
            "title": f"{topic_title[:14]} · 施工防坑三大要点",
            "items": [
                {"label": "① 钢管壁厚偷薄：", "value": "暴雪必压塌", "note": "（承重管低于2.0mm抗雪载严重不足）", "color": (248, 113, 113, 255)},
                {"label": "② 隐性成本漏算：", "value": "造价超支翻倍", "note": "（变压器扩容与水泥排灌渠系吞噬利润）", "color": (250, 204, 21, 255)},
                {"label": "③ 质保节点未留：", "value": "工程队失联烂尾", "note": "（必须预留15%尾款待首场风雪验证后结清）", "color": (56, 189, 248, 255)},
            ],
            "warning_tag": "施工底线",
            "warning_head": "切勿贪图便宜选用非标劣质工程队！",
            "warning_desc": "严格对照国家农业设施工程荷载标准，守牢投资安全线！",
        }
    else:  # D
        return {
            "badge_text": scheme["badge_text"],
            "badge_colors": scheme["badge_colors"],
            "tag": "误区纠偏",
            "title": f"{topic_title[:14]} · 传统老经验三大误区",
            "items": [
                {"label": "① 凭老经验作业：", "value": "反致严重减产", "note": "（违规超速漏播与土壤板结硬化）", "color": (248, 113, 113, 255)},
                {"label": "② 灾后盲目施肥：", "value": "沤根死苗绝收", "note": "（水淹农田严禁立即撒施高浓度化肥）", "color": (250, 204, 21, 255)},
                {"label": "③ 避灾排灌延误：", "value": "错失黄金24小时", "note": "（提前疏通三沟，及时清淤排涝降渍）", "color": (56, 189, 248, 255)},
            ],
            "warning_tag": "专家纠偏",
            "warning_head": "坚决摒弃违背农艺规程的自杀式操作！",
            "warning_desc": "遵循权威农技规程与标准指引，科学增产避险！",
        }
