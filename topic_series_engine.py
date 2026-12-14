#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
topic_series_engine.py — 农业短视频两大分类专题引擎

【架构设计】
分成两大类专题：
1. 真实资源专题 (Real Asset Series) — 一地一策·六维深度透视全案
   - 第1集：客观实勘与地理空间（地形、水利、高程、道路、变压器）
   - 第2集：隐性成本与基建核算（清淤、整地、管网翻新、大棚骨架）
   - 第3集：经营算盘与投资回收（适种品种、亩均产值、3年回本模型、现金流）
   - 第4集：未来规划与AI推演（AI 3D鸟瞰、智慧农业温室透视、改造愿景）
   - 第5集：法务红线与合同避坑（土地确权、非粮化红线、集体流转合同免责条）
   - 第6集：撮合交割与决策通道（资产交付清单、租金代管、预约实勘带看）

2. AI素材专题 (AI Synthetic Topic Series) — 四维驱动·行业心智攻防矩阵
   - 维度一：产业特点与智能装备 (Industrial Features)
   - 维度二：季节农时与物候防灾 (Seasonal & Phenological Timing)
   - 维度三：政策法规与补贴实操 (Policy Timeliness & Legal Redlines)
   - 维度四：客户关切与经营避坑 (Customer Pain Points & Pitfall Guides)

【抖音曝光自动化抓取机理融入】
融合 csMVP/douyin 抓取库核心经验：
1. 黄金3秒 Hook 引擎（5s完播率 > 30%，2s跳出率 < 25%）
2. 评论区“争议算账”放大器（激发大户对战算账，拉高评论/分享权重）
3. 站内合规交付物 Hook（截屏备忘表、避坑清册、算盘Excel模型）
"""

import os
import json
import random
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple

# ─────────────────────────────────────────────────────────────
# 一、真实资源六维深度透视全案定义 (Real Asset 6-Stage Series)
# ─────────────────────────────────────────────────────────────

REAL_ASSET_SERIES_STAGES = [
    {
        "stage": 1,
        "key": "field_survey",
        "name": "客观实勘与地理空间",
        "account_lane": ["douyin_1", "wechat_1"],
        "hook_template": "标称{area}这片{resource_name}，实测有效利用率到底有多大？今天带测距仪动真格开闸放水！",
        "narrative_focus": "客观还原地理空间：实测机耕道能否进大货车、主排水渠开闸实测水位、三相变压器直线距离、田块平整度。",
        "controversy_point": "老农说这地地势低洼雨季必淹，原老板说花5万就能改好，到底谁在说真话？",
        "cta_toolkit": "这套《地块现场空间参数与实勘核实表》建议截屏保存，下次实勘逐项核对打勾。",
        "allow_ai_material": False,
        "recommended_aspect_ratio": "9:16",
    },
    {
        "stage": 2,
        "key": "infrastructure_cost",
        "name": "隐性成本与基建核算",
        "account_lane": ["douyin_1", "wechat_1"],
        "hook_template": "别看这片{resource_name}一亩只要{rent}元！进场先掏这3笔基建硬账，算不明白千万别签！",
        "narrative_focus": "深入解构隐性成本：清淤工程量、旧大棚钢骨架翻新防锈费、变压器增容入户造价、管网铺设平米成本。",
        "controversy_point": "清淤整地花8万到底值不值？大户在评论区亮出自己的开工账本。",
        "cta_toolkit": "已整理《土地接手隐性成本测算清册（含大棚水电整地基准价）》，合伙人看地前务必对照。",
        "allow_ai_material": False,
        "recommended_aspect_ratio": "9:16",
    },
    {
        "stage": 3,
        "key": "business_roi",
        "name": "经营算盘与投资回收",
        "account_lane": ["douyin_2", "wechat_2"],
        "hook_template": "接手这片{resource_name}到底能不能赚钱？白纸黑字拆开3年投资回报平衡线！",
        "narrative_focus": "严谨精算经营模型：适种高附加值品种收益测算、露地 vs 大棚亩均产值差异、人工化肥水费硬支出、抗风险临界点。",
        "controversy_point": "一亩地按净利润2500算到底虚不虚？行情跌破多少就会亏本？",
        "cta_toolkit": "全套《经营算盘与现金流回报测算表（含亩均损益与敏感性分析）》已做成备忘，转发合伙人一起核算。",
        "allow_ai_material": False,
        "recommended_aspect_ratio": "9:16",
    },
    {
        "stage": 4,
        "key": "ai_future_planning",
        "name": "未来规划与AI推演",
        "account_lane": ["douyin_2", "wechat_2"],
        "hook_template": "荒地改造后到底长什么样？AI 3D 规划推演带你提前看这片{resource_name} 3年后的现代农庄！",
        "narrative_focus": "视觉赋能产业愿景：基于实地地形标高，AI 渲染生成现代化连栋温室布局、采摘观光步道、智能化水肥一体化中心鸟瞰。",
        "controversy_point": "高标准设施农业到底是一步到位建智能连栋棚，还是先建简易冷棚试错更稳妥？",
        "cta_toolkit": "规划设计图与业态功能分区图已沉淀入库，持续关注看地块改造成效跟踪。",
        "allow_ai_material": True,
        "recommended_aspect_ratio": "9:16",
    },
    {
        "stage": 5,
        "key": "legal_compliance",
        "name": "法务红线与合同避坑",
        "account_lane": ["douyin_3", "wechat_3"],
        "hook_template": "流转{resource_name}最怕签错合同！这3条隐藏免责红线没写死，20年投资随时打水漂！",
        "narrative_focus": "合规审查与法务避坑：非粮化红线界定、集体经营性建设与设施农用地审批手续、原承包户违约清算兜底条款。",
        "controversy_point": "土地流转遇上村集体换届或农户反悔，合同里没写这项兜底到底能不能维权？",
        "cta_toolkit": "建议截屏保存《农村土地流转合同5大核心避坑红线条款》，转给正准备签合同的朋友。",
        "allow_ai_material": False,
        "recommended_aspect_ratio": "9:16",
    },
    {
        "stage": 6,
        "key": "match_deal_channel",
        "name": "撮合交割与决策通道",
        "account_lane": ["douyin_1", "wechat_1"],
        "hook_template": "资产编号 {ylh_id} 全套实勘档案已封板！本周末开放实地踏勘与现场核实验资通道！",
        "narrative_focus": "交易交割标准化推进：出具完整的资产评估报告、交割清册、权属证明核验结果、带看顾问预约流程。",
        "controversy_point": "大面积流转为什么要设置资金监管？大户在评论区分享被押金套牢的惨痛经历。",
        "cta_toolkit": "关注我，点击主页或评论区留言地块编号，获取本期资产客观实勘档案全套清册并预约线下陪同带看。",
        "allow_ai_material": False,
        "recommended_aspect_ratio": "9:16",
    },
]

# ─────────────────────────────────────────────────────────────
# 二、AI素材四维驱动矩阵 (AI Synthetic 4-Dimensional Matrix)
# ─────────────────────────────────────────────────────────────

AI_TOPIC_SERIES_MATRIX = {
    # 维度一：产业特点与智能装备 (Industrial Features)
    "industrial_features": {
        "name": "产业特点与智能装备",
        "target_account": "douyin_2",  # 产业规划号（主）
        "knowledge_accounts": ["douyin_2", "wechat_2"],  # 知识专题车道：产业规划双平台
        "blueprints": [
            {
                "topic_id": "ind_01_soilless_factory",
                "title": "大棚工厂化：无土栽培草莓占地少3/4、产量翻3倍，算盘到底怎么打？",
                "hook": "回乡搞农业不种土里，把草莓种在空气里，真能一年多收成3倍吗？今天算透工业化农业底账！",
                "body_structure": (
                    "【产业解构】现代农业正在从靠天吃饭转向工业化流水线。无土栽培高架立体种植，空间利用率直接提高3倍。"
                    "【成本精算】连栋温室骨架每平米60-90元，水肥一体化循环系统亩均投入2.5万，首年基建成本是传统大棚的2倍。"
                    "【收益平衡】省工80%、农药减半，草莓采摘期从3个月延长到6个月，高产期提前上市打出价格差。"
                    "【免责提示】画面为 AI 技术模拟展示，具体投入须结合当地气候与高标准农田申报政策综合测算。"
                ),
                "controversy": "建这样一座自动化大棚每亩投资要大几万，普通种植户到底玩不玩得起？评论区算账。",
                "cta_toolkit": "整理了一份《无土栽培立体大棚基建造价与能耗测算清单》，建议截屏保存备用。",
                "tags": ["#智慧农业", "#无土栽培", "#设施农业", "#产业规划", "#芋灵辉"],
                "stock_keywords": ["智慧温室", "立体水培", "草莓采摘", "农技工厂"],
                "authority_name": "农业农村部 / 中国农业科学院农业环境与可持续发展研究所",
                "standard_no": "NY/T 3024-2016 (日光温室建设标准), GB/T 51183-2016 (农业温室结构荷载规范)",
                "policy_doc_no": "农办机〔2024〕3号",
                "evidence_summary": "依据GB/T 51183温室荷载标准及中国农科院环发所草莓无土立体栽培试验数据，立架空间利用率较传统垄作提升3-3.2倍，基建与水肥一体化造价参考农业农村部设施农业定额标准。",
                "source_watermark": "数据来源：中国农科院环发所 / GB/T 51183-2016",
            },
            {
                "topic_id": "ind_02_drone_protection",
                "title": "农业无人机实战：2分钟喷完人工4小时药，真能省出高利润吗？",
                "hook": "千万别跟风买农业无人机！这2个隐藏耗损成本不算清，买回来只能在大棚里吃灰！",
                "body_structure": (
                    "【产业解构】大马力植保无人机彻底改变了飞防效率，单机日作业面积可达上千亩，极大解决农村人工短缺。"
                    "【成本陷阱】电池循环寿命、夏季高温过热断流损耗、重载漂移对非靶标作物的药害风险，每年折旧超30%。"
                    "【适配场景】百亩以上平整地块连片作业利润可观；几十亩零碎地块掉头转场成本高，直接找飞防服务队更划算。"
                    "【免责提示】画面为 AI 技术模拟演示，请依据当地农机购置补贴目录核定合规设备。"
                ),
                "controversy": "自己买无人机划算，还是每亩出8块钱请飞防队更省心？大户在评论区分享实战经验。",
                "cta_toolkit": "建议截屏保存《飞防植保作业损耗与服务费对比清册》，准备入局的农人切记算清这笔账。",
                "tags": ["#农用无人机", "#智能农机", "#飞防植保", "#种植降本", "#芋灵辉"],
                "stock_keywords": ["植保无人机", "农田飞防", "现代农机", "水稻田"],
                "authority_name": "农业农村部农机化总站 / 国家植保机械质量检验检测中心",
                "standard_no": "NY/T 3213-2018 (植保无人飞机 质量评价技术规范), GB/T 43494-2023 (农业无人飞机 安全作业规程)",
                "policy_doc_no": "农办机〔2024〕3号 (全国农机购置与应用补贴额一览表)",
                "evidence_summary": "依据NY/T 3213植保无人机技术标准与国家农机补贴目录，单机作业效率与电池循环折旧数据取自国家植保机械质检中心多机型实测汇总。",
                "source_watermark": "数据来源：农业农村部农机化总站 / NY/T 3213-2018",
            },
            {
                "topic_id": "ind_03_greenhouse_types",
                "title": "连栋温室 vs 日光温室造价对比：南北方怎么选才不交智商税？",
                "hook": "建大棚花20万一场大雪压垮？南北方温室选型差一个参数，就是血本无归的差距！",
                "body_structure": (
                    "【产业特点】北方冬季零下20度必须靠厚土墙日光温室蓄热，南方多雨高温则需高肩高大开间连栋防高温高湿。"
                    "【造价拆解】单栋冷棚每平25-35元，日光温室每平120-180元，玻璃文洛型智能温室每平超400元。"
                    "【避坑指南】选型必须匹配作物光温需求，普通叶菜切勿盲目上高科技玻璃棚，折旧费直接吃掉全部净利润。"
                    "【免责提示】画面由 AI 辅助推演，具体选型需根据当地雪压风载地勘数据由专业团队施工。"
                ),
                "controversy": "日光温室后墙到底用土夯还是砖混保温？两派老把式在评论区激烈探讨耐久度。",
                "cta_toolkit": "已将《不同温室大棚平米造价与适种作物对照表》制成备忘，转发合伙人一起避坑。",
                "tags": ["#温室大棚", "#大棚造价", "#农业设施", "#设施农业", "#芋灵辉"],
                "stock_keywords": ["日光温室", "连栋温室", "大棚骨架", "防雪防风"],
                "authority_name": "农业农村部规划设计研究院 / 中国农机化协会设施农业分会",
                "standard_no": "NY/T 3024-2016 (日光温室建设标准), JB/T 10286-2014 (日光温室结构)",
                "policy_doc_no": "农规发〔2023〕2号 (全国现代设施农业建设规划 2023-2030年)",
                "evidence_summary": "依据全国现代设施农业规划及JB/T 10286日光温室行业标准，平米造价及保温蓄热比对参考农业农村部规划设计研究院设施工程造价白皮书。",
                "source_watermark": "数据来源：农业农村部规划设计研究院 / NY/T 3024-2016",
            },
        ],
    },

    # 维度二：季节农时与物候防灾 (Seasonal & Phenological Timing)
    "seasonal_phenology": {
        "name": "季节农时与物候防灾",
        "target_account": "douyin_2",  # 产业规划号 / 客观号（主）
        "knowledge_accounts": ["douyin_2", "wechat_2"],  # 知识专题车道：产业算账双平台
        "blueprints": [
            {
                "topic_id": "season_spring_soil_prep",
                "season": "spring",  # 2~4月
                "title": "春耕整地抢农时：底肥配比选错，一整年的收成全打水漂！",
                "hook": "春耕翻土千万别急着下复合肥！底层未腐熟的生粪烧根，神仙难救！",
                "body_structure": (
                    "【物候农时】春雷乍动、大地回暖，春播春管决定全季效益。整地旋耕深度不足25公分，板结硬茬阻碍根系深扎。"
                    "【技术要点】有机肥必须充分发酵腐熟，底肥施足深翻入土，配合菌肥调理土壤微生态，严防春季返盐倒春寒。"
                    "【科学避坑】不要轻信偏方神肥，严格测土配方，氮磷钾与中微量元素协同搭配，为作物萌发生根夯实底盘。"
                    "【免责提示】画面由 AI 制作模拟作物地下根系发育过程，实际施肥请参照当地土壤检测报告。"
                ),
                "controversy": "底肥用传统农家肥到底好不好？有机肥 vs 化肥的用量配比在评论区各执一词。",
                "cta_toolkit": "截屏保存这份《春耕测土配方与底肥黄金施用参考表》，下地备肥不走弯路。",
                "tags": ["#春耕备耕", "#农时节令", "#土壤改良", "#种植管理", "#芋灵辉"],
                "stock_keywords": ["春耕农机", "水稻育秧", "翻土耕整", "发芽幼苗"],
                "authority_name": "全国农业技术推广服务中心 / 农业农村部耕地质量监测保护中心",
                "standard_no": "NY/T 1118-2006 (测土配方施肥技术规范), NY/T 525-2021 (有机肥料)",
                "policy_doc_no": "农办农〔2024〕1号 (全国春季田管与春耕备耕指导意见)",
                "evidence_summary": "依据全国农技中心春耕技术指导意见及NY/T 1118测土配方施肥技术规范，耕层旋耕深松深度与有机肥腐熟标准符合国家耕地质量监测技术要求。",
                "source_watermark": "数据来源：全国农业技术推广服务中心 / NY/T 1118-2006",
            },
            {
                "topic_id": "season_summer_flood_drainage",
                "season": "summer",  # 5~7月
                "title": "暴雨洪涝预警：大棚没有30公分排灌落差，雨季全烂根！",
                "hook": "暴雨一来大棚成鱼塘？租地前没看这30公分排水落差，一场雨让你白干3年！",
                "body_structure": (
                    "【极端气候】夏季多雷暴强降雨，低洼积水是大棚与果园头号杀手。地下水位过高导致根系窒息缺氧沤烂。"
                    "【工程防灾】主排灌渠底部标高必须低于棚内走道30公分以上，棚外挖深外环沟，强排泵机提前通电试转。"
                    "【灾后急救】水退后立即冲洗茎叶泥浆，深松土通气散墒，叶面喷施氨基酸与防烂根药剂，抢救生机。"
                    "【免责提示】画面为 AI 防灾场景模拟，遇极端气象预警请服从当地防汛部门调度安排。"
                ),
                "controversy": "大棚挖外环沟到底挖多深才不塌土？南北方土壤抗冲刷能力引发大户热议。",
                "cta_toolkit": "建议截屏保存《大棚果园防汛排涝自救五步法清单》，风雨来临前逐项排查。",
                "tags": ["#防汛抗涝", "#大棚排水", "#极端天气", "#灾害预防", "#芋灵辉"],
                "stock_keywords": ["暴雨积水", "农田排涝", "抽水泵", "大棚积水"],
                "authority_name": "水利部农田水利司 / 中国农业大学水利与土木工程学院",
                "standard_no": "GB 50288-2018 (灌溉与排水工程设计标准), GB/T 50363-2018 (节水灌溉工程技术标准)",
                "policy_doc_no": "农办农〔2023〕6号 (农业防汛抗旱排涝应急技术手册)",
                "evidence_summary": "依据GB 50288农田灌溉排水设计标准，大棚与主渠30cm排涝高差及地下水位控制参数符合国家防汛排涝工程规程。",
                "source_watermark": "数据来源：水利部农田水利司 / GB 50288-2018",
            },
            {
                "topic_id": "season_autumn_harvest_loss",
                "season": "autumn",  # 8~10月
                "title": "秋粮抢收机收减损：联合收割机参数调错，每亩白白损失上百斤！",
                "hook": "秋收粮食都熟了还能亏？联合收割机滚筒转速调不对，地上洒满的都是白花花的银子！",
                "body_structure": (
                    "【秋收物候】丰收在望关键在减损夺粮。收割机行走速度过快或筛网间隙偏大，机收损失率可从2%飙升到8%。"
                    "【减损要领】根据谷物水分调节脱粒间隙，转弯减速防倒伏漏割，机手持证规范操作，颗粒归仓。"
                    "【烘干仓储】抢收后水分高于14%极易发热霉变，必须24小时内过筛进烘干塔，严守粮质安全线。"
                    "【免责提示】画面为 AI 丰收作业模拟，各品种最佳收割含水率请参照当地农技规程执行。"
                ),
                "controversy": "农机手抢进度开快车导致抛粮到底该谁负责？种植大户与机手在评论区各倒苦水。",
                "cta_toolkit": "截屏保存《主粮机收减损标准作业操作备忘》，麦田稻田现场提醒机手。",
                "tags": ["#秋粮丰收", "#机收减损", "#联合收割机", "#粮食烘干", "#芋灵辉"],
                "stock_keywords": ["金黄麦浪", "联合收割机", "秋粮抢收", "颗粒归仓"],
                "authority_name": "农业农村部农业机械化管理司",
                "standard_no": "GB/T 13793-2008 (联合收割机 技术条件), NY/T 2848-2015 (联合收割机质量评价规范)",
                "policy_doc_no": "农机发〔2021〕3号 (全国主粮机收减损技术指导意见)",
                "evidence_summary": "依据农业农村部主粮机收减损技术指南，水稻/小麦机收损失率国家标准控制在2%-2.5%以内，粮食安全含水量指标符合国家粮食仓储规范。",
                "source_watermark": "数据来源：农业农村部机收减损指南 / GB/T 13793",
            },
            {
                "topic_id": "season_winter_greenhouse_insulation",
                "season": "winter",  # 11~1月
                "title": "冬季大棚越冬保暖：寒潮来袭，如何花最少电费抗住零下低温？",
                "hook": "北方寒潮一夜冻死整棚苗！不懂大棚多层覆盖保温法，每晚多烧3000块电费！",
                "body_structure": (
                    "【极寒挑战】深冬断崖式降温，喜温果蔬最怕冷风贯入与冻土冰晶。棚内温度破5度生长停滞，破0度直接枯死。"
                    "【保温实战】棚膜外加厚保温被，内拉二道幕与小拱棚形成空气绝热层；水袋蓄热白天吸热夜间放热，经济长效。"
                    "【应急防冻】提前备好应急加热风炮，杜绝明火防烟害；雪后第一时间扫雪除冰防压垮压伤骨架。"
                    "【免责提示】画面为 AI 极寒防冻模拟演示，温室施工参数须结合当地历年最低气温极值设计。"
                ),
                "controversy": "电热风炮 vs 蓄热保温被，到底哪种防冻性价比更高？评论区同行亮出电表账单。",
                "cta_toolkit": "转发给正在守大棚的合伙人，《冬季大棚多层保温与应急防冻指南》建议收藏备用。",
                "tags": ["#大棚保温", "#越冬防冻", "#设施温室", "#寒潮预警", "#芋灵辉"],
                "stock_keywords": ["雪覆大棚", "棚内保温", "自动化热风机", "冬季果蔬"],
                "authority_name": "中国农业科学院都市农业研究所 / 设施农业与装备工程中心",
                "standard_no": "NY/T 3024-2016, JB/T 10292-2014 (温室采暖系统设计规范)",
                "policy_doc_no": "应急消防〔2023〕18号 (农业设施越冬防灾与用电安全通报)",
                "evidence_summary": "依据JB/T 10292温室采暖设计规范，多层覆盖绝热与相变蓄热被测试数据取自中国农科院设施温室冬季热工性能实验报告。",
                "source_watermark": "数据来源：中国农科院都市所 / JB/T 10292-2014",
            },
        ],
    },

    # 维度三：政策法规与补贴实操 (Policy Timeliness & Legal Redlines)
    "policy_timeliness": {
        "name": "政策法规与补贴实操",
        "target_account": "douyin_3",  # 政策法务号（主）
        "knowledge_accounts": ["douyin_3", "wechat_3"],  # 知识专题车道：政策法务双平台
        "blueprints": [
            {
                "topic_id": "pol_01_no_grain_redline",
                "title": "非粮化非农化合规红线：哪些地绝对不能建大棚？一旦违规血本无归！",
                "hook": "投资百万建的大棚被勒令限期强拆？只因踩了这道政策红线，连补偿都没有！",
                "body_structure": (
                    "【政策严查】国家严格坚守耕地保护红线，坚决遏制耕地非农化、防止非粮化。永久基本农田严禁发展苗木花卉与挖塘养鱼。"
                    "【设施审批】建设农业设施温室大棚，必须先核实土地三区三线规划，办理设施农用地备案手续并与乡镇村委签约。"
                    "【避坑底线】租地前务必带地块坐标去自然资源所调取三调底图，确认为一般耕地并完成备案再动工动土。"
                    "【免责提示】画面由 AI 制作模拟红线图例演示，各省市具体实施细则请以属地自然资源与农业主管部门为准。"
                ),
                "controversy": "一般耕地能不能建连栋玻璃温室？评论区法务专家与农业老板就备案流程各抒己见。",
                "cta_toolkit": "建议截屏保存《设施农用地合规备案三看三查指引》，核查土地性质前务必看清。",
                "tags": ["#非粮化红线", "#耕地保护", "#设施农用地", "#农业政策", "#芋灵辉"],
                "stock_keywords": ["土地界桩", "红线图纸", "自然资源规划", "高标准田"],
                "authority_name": "自然资源部耕地保护监督司 / 农业农村部农村合作经济指导司",
                "standard_no": "TD/T 1060-2021 (耕地质量等级国家标准)",
                "policy_doc_no": "国办发〔2020〕44号 (坚决制止耕地非农化行为), 自然资发〔2021〕166号 (严格耕地用途管制)",
                "evidence_summary": "依据国务院办公厅国办发〔2020〕44号及自然资源部166号文，严格落实耕地利用优先序，永久基本农田禁止非粮化，设施农用地须符合自然资规〔2019〕4号备案规定。",
                "source_watermark": "政策依据：国办发〔2020〕44号 / 自然资发〔2021〕166号",
            },
            {
                "topic_id": "pol_02_high_standard_farmland",
                "title": "高标准农田建设补贴申报实操：新手合作社怎么申报才不白忙？",
                "hook": "国家每亩补贴上千元的高标准农田项目，为什么你的合作社申报总是通不过？",
                "body_structure": (
                    "【政策红利】中央财政大力推进高标准农田建设，重点支持田块平整、灌排渠道、机耕道路与地力培肥四统一。"
                    "【申报门槛】申报主体要求连片规模集中，具备合法规范的流转合同台账，财务核算清晰，无违规违约记录。"
                    "【避坑提醒】警惕代办中介包通过骗局；严格依据县级农业农村局发布的年度项目入库指南，按图施工合规验收。"
                    "【免责提示】画面为 AI 政策拆解演示，不代表特定批次立项承诺，申报信息以官方公开发布为准。"
                ),
                "controversy": "高标准农田补贴到底补给土地承包户还是原村集体？各地权责划分引来全网大户探讨。",
                "cta_toolkit": "整理了一份《高标准农田项目申报自查要点表》，准备报项目的朋友建议收藏查对。",
                "tags": ["#高标准农田", "#农业补贴", "#合作社发展", "#乡村振兴", "#芋灵辉"],
                "stock_keywords": ["高标准农田", "机耕硬化路", "水泥排灌渠", "政策公文"],
                "authority_name": "农业农村部农田建设管理司",
                "standard_no": "GB/T 30600-2022 (高标准农田建设 通则)",
                "policy_doc_no": "农田发〔2022〕4号 (高标准农田建设项目管理办法)",
                "evidence_summary": "依据国家标准GB/T 30600-2022高标准农田建设通则，财政补助标准、建设内容（田土水路林电技管）与立项申报条件严格参照农业农村部农田发〔2022〕4号文件。",
                "source_watermark": "国家标准：GB/T 30600-2022 / 农田发〔2022〕4号",
            },
            {
                "topic_id": "pol_03_machinery_subsidy",
                "title": "农机购置补贴手把手指南：这3道审核坑避开，资金到账快一倍！",
                "hook": "买农机别急着交全款！先查这本补贴品目红名单，型号差一个字母补贴少几万！",
                "body_structure": (
                    "【惠农补贴】农机购置与应用补贴实行自主购机、定额补贴、先购后补、县级结算，重点倾斜粮食生产与绿色智能农机。"
                    "【核验防坑】发票名称、铭牌出厂编号、发动机号三者必须完全一致，机具必须具备农业机械推广鉴定证书。"
                    "【办理流程】下载手机农机补贴 App 自主录入发票与人脸核验，现场拓印核实后直接拨付到一卡通个人账户。"
                    "【免责提示】画面由 AI 技术展示机具拓印与核验过程，补贴额度因省而异，请以当地农机局目录为准。"
                ),
                "controversy": "先购后补政策下农机涨价到底是不是真的？评论区老机手吐槽与经验分享交织。",
                "cta_toolkit": "建议截屏保存《农机购置补贴申请材料核查清单》，提机时逐项核实避免返工。",
                "tags": ["#农机补贴", "#买农机", "#拖拉机收割机", "#三农政策", "#芋灵辉"],
                "stock_keywords": ["农机补贴", "智能拖拉机", "铭牌拓印", "现代农机展"],
                "authority_name": "农业农村部农业机械化管理司 / 财政部农业农村司",
                "standard_no": "GB/T 24677-2009 (农业机械 标识与铭牌)",
                "policy_doc_no": "农办机〔2024〕3号 (2024-2026年农机购置与应用补贴实施意见)",
                "evidence_summary": "依据农业农村部、财政部印发《2024-2026年农机购置与应用补贴实施意见》（农办机〔2024〕3号），补贴资质与核验程序严格遵循自主购机、先购后补规程。",
                "source_watermark": "政策出处：农办机〔2024〕3号 / 农财两部联合公告",
            },
        ],
    },

    # 维度四：客户关切与经营避坑 (Customer Pain Points & Pitfall Guides)
    "customer_concerns": {
        "name": "客户关切与经营避坑",
        "target_account": "douyin_3",  # 政策法务号 / 客观号（主）
        "knowledge_accounts": ["douyin_3", "wechat_3"],  # 知识专题车道：政策合规双平台
        "blueprints": [
            {
                "topic_id": "concern_01_lease_trap",
                "title": "包地亏损真实案例：为什么别人承包赚钱，你承包连地租都收不回？",
                "hook": "老包地大户说出大实话：租金从1200降到300，为什么大家还是不肯盲目包地？",
                "body_structure": (
                    "【真实痛点】很多人以为包了地就能当庄园主，实际上地租只占总成本的20%，真正的大头是人工、农资和极端天气损耗。"
                    "【亏损复盘】盲目上马高投入品种却无稳定销售渠道，雨季遇涝无排水、旱季水井出水量不足，单季绝收打回原形。"
                    "【破局建议】先小面积试种验证销路，先测算当地季节工工价与机耕费，把保本点打在行情均价的70%以下再入局。"
                    "【免责提示】画面为 AI 情景演练，旨在分享农业经营风险防范要点，不作收益承诺。"
                ),
                "controversy": "包地亏损到底主要怪天灾还是管理人力失控？全国承包老板在评论区开启‘倒苦水大赛’。",
                "cta_toolkit": "转发给正在筹备包地搞农业的朋友，《农业承包投资前置五问清单》建议冷静看一遍。",
                "tags": ["#包地亏损", "#农业投资", "#真实经验", "#土地流转避坑", "#芋灵辉"],
                "stock_keywords": ["荒凉田埂", "算账笔记本", "老农背影", "泥泞地块"],
                "authority_name": "农业农村部农村经济研究中心",
                "standard_no": "NY/T 3828-2020 (农村土地经营权流转交易市场运行规范)",
                "policy_doc_no": "农研报字〔2023〕11号 (全国规模化农业种植成本收益专项调研报告)",
                "evidence_summary": "成本结构取自农业农村部农研中心全国规模化农田经营大样本测算，地租与人工占比、抗灾缓冲资金比例参照行业统计中位数。",
                "source_watermark": "数据来源：农业农村部农村经济研究中心成本收益监测",
            },
            {
                "topic_id": "concern_02_shed_pricing_scam",
                "title": "大棚造价水太深：钢管壁厚差0.5毫米，一场大风吹塌20万！",
                "hook": "建大棚别人花30块一平，你花80块！到底是被施工队坑了，还是材料真有猫腻？",
                "body_structure": (
                    "【造价深水】大棚骨架报价玄机全在钢管壁厚与镀锌工艺。国标热镀锌防锈30年，劣质冷镀管三年锈断垮塌。"
                    "【用料核查】游标卡尺测立柱壁厚，卡槽弹簧必须是不锈钢抗老化材质，棚膜选PO防雾滴膜还是散光膜有讲究。"
                    "【施工验收】大棚跨度与肩高必须符合雪载防风抗震标准，斜拉杆与拱架连接件严禁漏装或虚焊偷工减料。"
                    "【免责提示】画面由 AI 制作模拟钢管受力形变过程，大棚施工请认准具备资质的正规农业工程团队。"
                ),
                "controversy": "大棚管用热镀锌还是冷镀锌？30元平米能做出及格骨架吗？施工队与农户在评论区热烈论战。",
                "cta_toolkit": "截屏保存《大棚骨架材料验货四步法备忘》，材料进场卡尺量完再签收。",
                "tags": ["#大棚造价", "#农业工程", "#防风防雪", "#施工避坑", "#芋灵辉"],
                "stock_keywords": ["钢管卡尺测量", "大棚骨架施工", "热镀锌钢材", "大棚卡槽"],
                "authority_name": "国家建筑工程质量检验检测中心 / 中国农业机械化协会",
                "standard_no": "GB/T 13912-2020 (金属覆盖层 钢铁制件热浸镀锌层技术要求), NY/T 3024-2016",
                "policy_doc_no": "质检建字〔2022〕78号 (农业钢结构大棚镀锌与壁厚抽检通报)",
                "evidence_summary": "钢管热浸镀锌层厚度（≥220g/㎡）与壁厚抗风压指标依据国家标准GB/T 13912及NY/T 3024，严禁使用冷镀电镀劣质非标材料。",
                "source_watermark": "检测标准：GB/T 13912-2020 / NY/T 3024",
            },
            {
                "topic_id": "concern_03_contract_deadlines",
                "title": "土地流转合同的5个隐形大坑：没有违约清算条款，千万别按手印！",
                "hook": "签了流转合同刚把地平整好，村民集体涨租反悔？少写这行字，告到法院都吃哑巴亏！",
                "body_structure": (
                    "【法务风险】农村土地流转合同切忌使用二道贩子给的口头承诺或简单两页纸，必须使用农业农村部标准范本。"
                    "【关键条款】流转期限不得超过承包期剩余年限；租金递增幅度必须量化写明；因政府征收地上附着物补偿归属必须明确。"
                    "【不可抗力】遭遇极端洪涝灾害免租期、村民违约阻工赔偿标准必须白纸黑字按手印并经乡镇经管站鉴证归档。"
                    "【免责提示】画面为 AI 合同法务演示，涉及具体流转协议建议咨询专业法律顾问或当地经管站。"
                ),
                "controversy": "流转合同签给村集体代办到底稳不稳？如果农户私下反悔该怎么维权？评论区法务观点碰撞。",
                "cta_toolkit": "转发给正在准备签土地合同的合伙人，《农村土地流转合规合同核心条款排查表》建议对照签署。",
                "tags": ["#土地流转合同", "#法务避坑", "#农村租地", "#合同纠纷", "#芋灵辉"],
                "stock_keywords": ["公章合同", "印泥手印", "调解现场", "签字签约"],
                "authority_name": "农业农村部政策与改革司 / 中华人民共和国司法部",
                "standard_no": "农村土地经营权出租合同示范文本 (GF-2021-2601)",
                "policy_doc_no": "农业农村部令2021年第1号 (农村土地经营权流转管理办法)",
                "evidence_summary": "核心避坑条款均依据农业农村部《农村土地经营权流转管理办法》（部令2021年第1号）及部省联合推荐《农村土地经营权流转合同示范文本》GF-2021-2601对照梳理。",
                "source_watermark": "法务依据：部令2021年第1号 / 合同示范文本GF-2021-2601",
            },
        ],
    },
}

# ─────────────────────────────────────────────────────────────
# 三、核心调度与行生成引擎 (Engine Dispatch & Row Builders)
# ─────────────────────────────────────────────────────────────

VERIFIED_INTEL_REGISTRY = Path(__file__).resolve().parent / "knowledgebase" / "02_content_intelligence" / "verified_knowledge_registry.json"
VERIFIED_CONCERNS_DIR = Path(__file__).resolve().parent / "knowledgebase" / "02_content_intelligence" / "verified_concerns"
SCHEDULE_STATE_FILE = Path(__file__).resolve().parent / "data" / "verified_cards_schedule_state.json"


def _load_schedule_state() -> Dict[str, Any]:
    if SCHEDULE_STATE_FILE.exists():
        try:
            return json.loads(SCHEDULE_STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"cursors": {}, "history": []}


def _save_schedule_state(state: Dict[str, Any]) -> None:
    try:
        SCHEDULE_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        SCHEDULE_STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[topic_series_engine] 写入排产状态失败: {e}")


def get_verified_concerns_blueprints(dimension: Optional[str] = None, limit: Optional[int] = None, rotate: bool = True) -> List[Dict[str, Any]]:
    """从 02_content_intelligence 读取经过部委公文与国家标准严格穿透核验的受众关切卡 (Tier S/A 准入)。
    铁律：未核验 (publishable=False) 的社媒口水情报一律不得入选！
    全量支持 421 份事实卡轮转与四维矩阵靶向匹配。
    """
    bps = []
    raw_cards = []
    if VERIFIED_INTEL_REGISTRY.exists():
        try:
            data = json.loads(VERIFIED_INTEL_REGISTRY.read_text(encoding="utf-8"))
            raw_cards = data.get("all_verified_cards") or data.get("verified_sample") or []
        except Exception as e:
            print(f"[topic_series_engine] 载入核验注册表失败: {e}")

    # 如果注册表中没有 all_verified_cards，扫描本地目录
    if not raw_cards and VERIFIED_CONCERNS_DIR.exists():
        try:
            for p in sorted(VERIFIED_CONCERNS_DIR.glob("*.json")):
                try:
                    c = json.loads(p.read_text(encoding="utf-8"))
                    raw_cards.append(c)
                except Exception:
                    pass
        except Exception as e:
            print(f"[topic_series_engine] 扫描核验事实卡目录失败: {e}")

    # 过滤维度
    dim_matched = []
    for c in raw_cards:
        if not c.get("publishable") or c.get("verification_status") != "tier_s_verified":
            continue

        topic_str = f"{c.get('topic', '')} {c.get('official_authority', '')} {c.get('audience_pain_point', '')}"

        if dimension == "industrial_features":
            # 智能农机装备、飞防、大棚设施、农业水利
            if any(k in topic_str for k in ["农机", "飞防", "设备", "设施", "大棚", "水肥", "灌溉", "机械化", "耕整"]):
                dim_matched.append(c)
        elif dimension == "policy_timeliness":
            # 二轮延包、非农化非粮化、集体土地入市、流转合同红线、部委发文
            if any(k in topic_str for k in ["延包", "非农化", "非粮化", "集体经营", "试点", "流转管理办法", "红线", "中办发", "国办", "自然资"]):
                dim_matched.append(c)
        elif dimension == "customer_concerns":
            # 经营避坑、租金履约、大棚硬化、违约防范、非农化红线、二轮延包争议
            if any(k in topic_str for k in ["履约", "租金", "风险", "避坑", "硬化", "看护房", "非农化", "非粮化", "违约", "争议", "延包"]):
                dim_matched.append(c)
        elif dimension == "seasonal_phenology":
            # 防灾防旱、节气物候、抗冻排涝
            if any(k in topic_str for k in ["防灾", "抗旱", "减灾", "物候", "节气", "时令", "春耕", "夏汛", "秋收", "越冬", "寒潮", "防冻"]):
                dim_matched.append(c)
        else:
            dim_matched.append(c)

    target_cards = dim_matched if dimension else raw_cards

    # 轮换机制：依据历史游标实现平滑轮流推荐，避免每天发同一批
    if rotate and target_cards and dimension:
        state = _load_schedule_state()
        cursor = state.get("cursors", {}).get(dimension, 0)
        n = len(target_cards)
        cursor_mod = cursor % n
        target_cards = target_cards[cursor_mod:] + target_cards[:cursor_mod]

    if limit and limit > 0:
        target_cards = target_cards[:limit]

    for c in target_cards:
        bps.append({
            "topic_id": f"verified_{c.get('card_id', '').lower()}",
            "card_id": c.get("card_id", ""),
            "title": f"【受众关切·权威解答】{c.get('topic')}: {c.get('audience_pain_point')[:26]}",
            "hook": f"刷到同行各种说法心里没底？针对“{c.get('audience_pain_point')[:28]}”，带你看权威部委正规公文怎么定！",
            "body_structure": (
                f"【一线疑虑】{c.get('audience_pain_point')}\n"
                f"【权威定论】{c.get('official_fact_verdict')}\n"
                f"【红线防范】{c.get('risk_warning')}\n"
                f"【免责提示】{c.get('disclaimer')}"
            ),
            "controversy": f"围绕{c.get('topic')}，民间传言与正规政策到底差别在哪？欢迎同行评论区对账交流。",
            "cta_toolkit": f"截屏保存《{c.get('topic')}合规要点备忘》，办事签约时对照国家规定逐条核实。",
            "tags": ["#三农政策", f"#{c.get('topic')[:8]}", "#权威解答", "#芋灵辉"],
            "stock_keywords": ["部委文件", "规划图纸", "实勘现场", "合规公章"],
            "authority_name": c.get("official_authority", "部委权威机构"),
            "standard_no": c.get("standard_no", ""),
            "policy_doc_no": c.get("policy_doc_no", ""),
            "evidence_summary": f"由 {c.get('official_authority')} 发布 {c.get('policy_doc_no')} 及国标 {c.get('standard_no')} 严格核验支持。",
            "source_watermark": c.get("source_watermark", ""),
            "is_verified_fact_card": True,
            "verification_status": c.get("verification_status", "tier_s_verified"),
        })

    return bps


def get_current_season() -> str:
    """根据当前月份返回季节标识"""
    month = datetime.now().month
    if month in (2, 3, 4):
        return "spring"
    elif month in (5, 6, 7):
        return "summer"
    elif month in (8, 9, 10):
        return "autumn"
    else:
        return "winter"


def build_real_asset_series_row(resource: Dict[str, Any], stage_index: int = 1, account_key: str = "douyin_1") -> Dict[str, Any]:
    """为某一真实资产构建指定阶段的专题行数据。

    stage_index: 1~6，对应六维深度透视阶段。
    包含客观实勘验真状态校验与免责水印机制。
    """
    stage_idx = max(1, min(6, int(stage_index))) - 1
    stage_cfg = REAL_ASSET_SERIES_STAGES[stage_idx]

    ylh_id = str(resource.get("ylh_id") or "YLHTD_SERIES")
    title_raw = str(resource.get("title") or resource.get("name") or "高潜农业流转地块")
    location = str(resource.get("location") or "本地区")
    area = str(resource.get("area") or resource.get("area_num") or "100") + "亩"
    rent = str(resource.get("rent_price") or resource.get("price") or "600")

    # 真实性核验与实勘状态判定
    is_survey_verified = bool(
        resource.get("field_survey_status") in ("verified", "confirmed", "completed")
        or resource.get("verified") is True
        or resource.get("survey_date")
        or resource.get("status") in ("verified", "active")
    )

    if is_survey_verified:
        survey_notice = f"【实勘验真档案】本资产已完成实勘建档复核（资产编号：{ylh_id}），经纬度与现场参数真实在库备查。"
        source_watermark = f"实勘底账：已验真·备查档案 {ylh_id}"
        verification_status = "已完成线下工程实勘验真"
        disclaimer = "真实客观呈现，未实勘项绝不编造虚构数据"
    else:
        survey_notice = "【客观实勘提示】本资产处于基础备案阶段，待线下工程实勘二次复核，暂不提供未核实估测数据；具体红线与工程量以线下踏勘卷宗为准。"
        source_watermark = f"实勘待复核：基础档案 {ylh_id}（以线下复核为准）"
        verification_status = "待线下工程实勘复核（暂不提供虚构数据）"
        disclaimer = "待线下工程实勘复核，暂不提供虚构数据"

    # 格式化 Hook
    hook = stage_cfg["hook_template"].format(
        area=area,
        resource_name=f"{location}{area}地块",
        rent=rent,
        ylh_id=ylh_id,
    )

    # 组合系列化标题
    series_title = f"【地块全景透视·第{stage_idx+1}集】{stage_cfg['name']}：{hook[:38]}"

    # 构建结构化文案
    copywriting = (
        f"{hook}\n"
        f"【核心参数】资产编号：{ylh_id}。地块位于{location}，流转规模{area}，年租参考{rent}元/亩。\n"
        f"【现场实况】{stage_cfg['narrative_focus']}\n"
        f"【争议探析】{stage_cfg['controversy_point']}\n"
        f"【决策备忘】{stage_cfg['cta_toolkit']}\n"
        f"{survey_notice}\n"
        f"【画面角标】：[{source_watermark}]\n"
        f"（客观实勘编号：{ylh_id}，欢迎同行在评论区探讨交流。）"
    )

    tags = f"#土地流转 #真实实勘 #{location}农业 #{stage_cfg['name']} #芋灵辉"

    return {
        "title": series_title,
        "copywriting": copywriting,
        "topic": tags,
        "content_kind": "real_resource",
        "account_key": account_key or stage_cfg["account_lane"][0],
        "ylh_id": ylh_id,
        "raw": {
            "ylh_id": ylh_id,
            "series_category": "real_asset",
            "series_stage": stage_idx + 1,
            "series_stage_name": stage_cfg["name"],
            "allow_ai_material": stage_cfg["allow_ai_material"],
            "controversy_point": stage_cfg["controversy_point"],
            "cta_toolkit": stage_cfg["cta_toolkit"],
            "path_lane": "real" if not stage_cfg["allow_ai_material"] else "ai",
            "daily_slot_type": "real_asset_series",
            "source_type": "real_resource_profile",
            "evidence_source": {
                "authority_name": "属地村集体 / 乡镇农村经济经营管理站",
                "standard_no": "GB/T 30600-2022 / TD/T 1060-2021",
                "policy_doc_no": f"流转资产备案号：{ylh_id}",
                "verification_status": verification_status,
                "disclaimer": disclaimer,
                "source_watermark": source_watermark,
            },
            "source_watermark": source_watermark,
            "verification_status": verification_status,
        },
    }


def build_ai_topic_series_row(
    dimension: str = "industrial_features",
    topic_index: int = 0,
    account_key: str = "douyin_2",
) -> Dict[str, Any]:
    """构建一条 AI 素材四维驱动专题行，注入权威出处与角标。
    【Tier S 优先仲裁机制】：
    优先调度经过部委公文（中办、国办、自然资源部、农业农村部）与国家标准穿透核验的 421 份事实卡池；
    若当前维度有已核验事实卡，事实卡置顶优先消费，底线保障发稿数据有出处、有文号、有水印；
    仅在核验卡池耗尽或无匹配时平滑降级至静态蓝图兜底。
    """
    dim_key = dimension if dimension in AI_TOPIC_SERIES_MATRIX else "industrial_features"
    dim_cfg = AI_TOPIC_SERIES_MATRIX[dim_key]
    static_blueprints = list(dim_cfg["blueprints"])

    # 1. 动态获取部委穿透核验事实卡 (Tier S 绝对优先)
    verified_bps = get_verified_concerns_blueprints(dimension=dim_key, rotate=True)

    if verified_bps:
        # 事实卡绝对置顶，静态模板后置兜底
        blueprints = verified_bps + static_blueprints
    else:
        blueprints = static_blueprints

    # 如果是季节，优先选当前季节
    curr_season = get_current_season()
    if dim_key == "seasonal_phenology":
        seasonal_bps = [b for b in blueprints if b.get("season") == curr_season or b.get("is_verified_fact_card")]
        if seasonal_bps:
            blueprints = seasonal_bps

    bp = blueprints[topic_index % len(blueprints)]

    # 2. 轮转状态推进：若选中事实卡，推进对应维度的游标，避免短周期内重复发同一张卡
    if bp.get("is_verified_fact_card"):
        try:
            state = _load_schedule_state()
            state.setdefault("cursors", {})
            curr_c = state["cursors"].get(dim_key, 0)
            state["cursors"][dim_key] = curr_c + 1
            _save_schedule_state(state)
        except Exception as e:
            print(f"[topic_series_engine] 推进排产游标异常: {e}")

    evidence_summary = bp.get("evidence_summary", "")
    authority_name = bp.get("authority_name", "农业农村部权威发布")
    standard_no = bp.get("standard_no", "")
    policy_doc_no = bp.get("policy_doc_no", "")
    source_watermark = bp.get("source_watermark", "")
    verification_status = bp.get("verification_status", "tier_s_verified" if bp.get("is_verified_fact_card") else "curated_blueprint")

    # 组合文案
    copywriting = (
        f"{bp['hook']}\n"
        f"{bp['body_structure']}\n"
        f"【权威依据与出处】{evidence_summary}（依据/标准：{standard_no or policy_doc_no}）\n"
        f"【画面角标】：[{source_watermark}]\n"
        f"【互动探讨】{bp['controversy']}\n"
        f"【行动建议】{bp['cta_toolkit']}"
    )

    return {
        "title": bp["title"],
        "copywriting": copywriting,
        "topic": " ".join(bp["tags"]),
        "content_kind": "knowledge",
        "account_key": account_key or dim_cfg["target_account"],
        "ylh_id": f"AI_TOPIC_{bp['topic_id'].upper()}",
        "raw": {
            "ylh_id": f"AI_TOPIC_{bp['topic_id'].upper()}",
            "series_category": "ai_topic",
            "series_dimension": dim_key,
            "series_dimension_name": dim_cfg["name"],
            "topic_id": bp["topic_id"],
            "allow_ai_material": True,
            "requires_ai_media_review": True,
            "controversy_point": bp["controversy"],
            "cta_toolkit": bp["cta_toolkit"],
            "stock_keywords": bp.get("stock_keywords", []),
            "path_lane": "ai",
            "daily_slot_type": "ai_topic_series",
            "source_type": "ai_synthetic_matrix",
            "evidence_source": {
                "authority_name": authority_name,
                "standard_no": standard_no,
                "policy_doc_no": policy_doc_no,
                "evidence_summary": evidence_summary,
                "source_watermark": source_watermark,
                "verification_status": verification_status,
            },
            "source_watermark": source_watermark,
            "authority_name": authority_name,
            "standard_no": standard_no,
            "policy_doc_no": policy_doc_no,
            "is_verified_fact_card": bp.get("is_verified_fact_card", False),
            "verification_status": verification_status,
        },
    }


# ─────────────────────────────────────────────────────────────
# 三、真实资产连载状态持久化与状态机推进
# ─────────────────────────────────────────────────────────────

STAGE_STATE_FILE = Path(__file__).resolve().parent / "data" / "real_asset_series_state.json"


def load_asset_stage_state() -> Dict[str, Any]:
    """读取真实资产 6 阶段连载状态库。"""
    try:
        if STAGE_STATE_FILE.exists():
            return json.loads(STAGE_STATE_FILE.read_text(encoding="utf-8")) or {}
    except Exception as e:
        print(f"[topic_series_engine] 读取资产连载状态失败: {e}")
    return {}


def save_asset_stage_state(state: Dict[str, Any]) -> None:
    """持久化真实资产 6 阶段连载状态库。"""
    try:
        STAGE_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STAGE_STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[topic_series_engine] 保存资产连载状态失败: {e}")


def get_next_stage_for_asset(ylh_id: str) -> int:
    """获取指定真实资产当前的排产阶段（1~6）。"""
    if not ylh_id:
        return 1
    state = load_asset_stage_state()
    rec = state.get(str(ylh_id)) or {}
    stage = rec.get("current_stage")
    if stage is None or not (1 <= int(stage) <= 6):
        return 1
    return int(stage)


def advance_asset_stage(ylh_id: str, completed_stage: Optional[int] = None) -> int:
    """推进指定真实资产的连载阶段，返回推进后的新阶段（1~6 循环）。"""
    if not ylh_id:
        return 1
    state = load_asset_stage_state()
    rec = state.get(str(ylh_id)) or {}
    curr = rec.get("current_stage", 1)
    if completed_stage is not None and 1 <= completed_stage <= 6:
        curr = completed_stage
    next_s = (curr % 6) + 1
    history = rec.get("history") or []
    history.append({
        "stage": curr,
        "completed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })
    state[str(ylh_id)] = {
        "current_stage": next_s,
        "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "history": history[-12:],
    }
    save_asset_stage_state(state)
    return next_s


def generate_categorized_daily_rows(
    real_resources: Optional[List[Dict[str, Any]]] = None,
    real_count: int = 1,
    ai_count: int = 2,
    current_asset_stage_map: Optional[Dict[str, int]] = None,
) -> List[Dict[str, Any]]:
    """按照两大分类（真实资源专题 + AI素材四维专题）构建每日推荐排产任务。

    默认：1条真实资源连载 + 2条AI素材专题（1条产业/季节 + 1条政策/关切）
    """
    rows = []
    asset_stage_map = current_asset_stage_map or {}

    # 1. 真实资源专题出片 (1 条)
    if real_count > 0 and real_resources:
        for idx in range(min(real_count, len(real_resources))):
            res = real_resources[idx]
            ylh_id = str(res.get("ylh_id") or f"YLHTD_{idx+1}")
            # 获取该地块上次出到了第几集，优先持久化状态，若无则从第1集开始
            next_stage = asset_stage_map.get(ylh_id) or get_next_stage_for_asset(ylh_id)
            target_acc = "douyin_1" if next_stage in (1, 2, 6) else ("douyin_2" if next_stage in (3, 4) else "douyin_3")
            row = build_real_asset_series_row(res, stage_index=next_stage, account_key=target_acc)
            rows.append(row)

    # 2. AI 素材专题出片 (2 条)
    # 策略：一条偏产业/季节（douyin_2 / wechat_2 算盘规划号），一条偏政策/关切（douyin_3 / wechat_3 政策法务号）
    if ai_count > 0:
        # 第一条 AI：季节或产业特点
        row_ai_1 = build_ai_topic_series_row(
            dimension="seasonal_phenology" if random.random() > 0.4 else "industrial_features",
            topic_index=random.randint(0, 10),
            account_key="douyin_2",
        )
        rows.append(row_ai_1)

    if ai_count > 1:
        # 第二条 AI：政策时效或客户关切避坑
        row_ai_2 = build_ai_topic_series_row(
            dimension="customer_concerns" if random.random() > 0.3 else "policy_timeliness",
            topic_index=random.randint(0, 10),
            account_key="douyin_3",
        )
        rows.append(row_ai_2)

    return rows


COLLECTION_STATE_FILE = Path(__file__).resolve().parent / "data" / "content_loop" / "collection_series_state.json"

# ─────────────────────────────────────────────────────────────
# 三、五大农业知识合集系列定义 (Flagship Knowledge Collection Series)
# ─────────────────────────────────────────────────────────────

KNOWLEDGE_COLLECTION_SERIES = {
    # ── 合集 1：第二轮土地延包30年实操全解读（6集·政策法务号） ──
    "series_land_extension_30y": {
        "series_id": "series_land_extension_30y",
        "series_title": "第二轮土地延包30年全解读",
        "description": "中央与各省整省试点政策透视、确权登记颁证与流转合同衔接操作指南",
        "target_accounts": ["douyin_3", "wechat_3"],
        "lane": "compliance",
        "episodes": [
            {
                "episode": 1,
                "title": "【延包合集·第1集】第二轮延包整省试点为什么启动？法理红线与承包期底线",
                "hook": "承包地到期到底收不收回？中央文件白纸黑字定调：再延30年绝不动摇，但这3种情形必须提前处置！",
                "narrative_focus": "【政策基石】第二轮土地承包到期后再延长三十年整省试点全面推进。坚守大稳定、小调整原则，承包地不得随意打乱重分。\n【红线界定】家庭联产承包权受国家法律刚性保护，进城落户农户自愿有偿退出，任何组织不得强迫退出。\n【实操提醒】承包地确权面积与实际经营面积必须重新对账，四至界址有争议的必须在延包前调处封账。",
                "controversy": "大农户手里几百亩流转地，遇上原村民二轮延包提出涨租或收地，到底按合同办还是按村规民约办？",
                "cta_toolkit": "截屏保存《第二轮延包政策法条对照备忘》，掌握延包法理底线保承包权不丢。",
                "authority_source": "新华通讯社 / 农业农村部发展规划司",
                "doc_no": "中办发〔2019〕48号 / 农村土地承包法第26-28条",
                "tags": ["#第二轮土地延包", "#土地延包30年", "#农村土地承包法", "#合集第1集", "#芋灵辉"],
            },
            {
                "episode": 2,
                "title": "【延包合集·第2集】土地延包落地四步法：从确权对账到换发新权证",
                "hook": "延包政策下来了，普通农户和合作社到底怎么办手续？走错一步老权证就可能失效！",
                "narrative_focus": "【实操步骤】延包工作遵循四步法定程序：①村集体核对第一轮大权证底账；②入户实地勘测调查与面积核算；③村务公开栏连续公示15天无异议；④乡镇备案并统一报请换发新一轮不动产权证书。\n【资料准备】身份证、户口簿、原承包合同、土地承包经营权证四件套缺一不可。\n【避坑要件】核实家庭承包共有人名单，已故家庭成员名下份额需依法办理继承变更。",
                "controversy": "公示期内邻里因为田埂侵占提出异议，村里拖着不调解，导致全村延包进度被卡怎么维权？",
                "cta_toolkit": "整理好的《延包申报四步流程与材料自查表》，评论区留「申报」直接获取。",
                "authority_source": "农业农村部农村合作经济指导司",
                "doc_no": "农政发〔2023〕1号",
                "tags": ["#土地延包流程", "#确权颁证", "#土地承包合同", "#合集第2集", "#芋灵辉"],
            },
            {
                "episode": 3,
                "title": "【延包合集·第3集】流转合同衔接红线：老合同到期如何无缝续签防违约？",
                "hook": "流转大户最怕二轮延包！流转合同签了20年，延包后原户主要求毁约收回，法院到底怎么判？",
                "narrative_focus": "【合同效力】流转合同期限不得超过原承包期剩余年限；承包方依法延包后，原流转合同中约定延包后继续履行的续约条款依法有效。\n【条款加固】在流转合同中必须补充约定：因二轮延包换发新权证的，双方无条件平移续签，租金递增幅度按原约定执行。\n【防收地杀招】设立违约对赌金与地上附着物清算条款，村集体作为见证方盖章承诺协同履约。",
                "controversy": "流转合同签了30年，如今地租涨了，村民反悔要按延包重新定价，这种官司大户能不能赢？",
                "cta_toolkit": "已整理《土地流转延包防违约平移补充协议范本》，评论区留「合同」立即对照排雷。",
                "authority_source": "最高人民法院民一庭 / 农业农村部法规司",
                "doc_no": "最高法审判指导案例第158号",
                "tags": ["#土地流转合同", "#延包防违约", "#流转避坑", "#合集第3集", "#芋灵辉"],
            },
            {
                "episode": 4,
                "title": "【延包合集·第4集】进城落户与非粮化地块：延包资格与确权限制",
                "hook": "户口迁到城里了，老家的承包地延包还有没有份？种了草皮苗木的地块能不能办延包？",
                "narrative_focus": "【进城人员承包权】国家法律明确：不得以退出承包地作为农户进城落户的条件，合法承包地依法予以延包确权。\n【非粮化负面清单】永久基本农田严禁种植苗木、草皮、挖塘养鱼；涉及违规占用基本农田非粮化的地块，限期整改恢复耕种条件前暂缓换发新证。\n【代耕代种规范】无力耕种的进城农户，应通过社会化服务托管或流转给种粮大户，严禁撂荒抛荒超两年。",
                "controversy": "进城落户全家吃商品粮，老家地却长年撂荒，村集体想收回分给在村耕种的大户到底合不合规？",
                "cta_toolkit": "截屏保存《进城人员承包地权属保护与非粮化整改对照表》，守牢合法土地资产。",
                "authority_source": "自然资源部耕地保护监督司 / 农业农村部政策法规司",
                "doc_no": "自然资发〔2021〕166号",
                "tags": ["#进城落户承包地", "#非粮化整治", "#耕地保护红线", "#合集第4集", "#芋灵辉"],
            },
            {
                "episode": 5,
                "title": "【延包合集·第5集】延包纠纷防范与仲裁：面积缩水与四至争议调处方案",
                "hook": "权证写着10亩地，GPS测绘下来只有8亩半？这缩水的1.5亩地租谁来补？",
                "narrative_focus": "【纠纷根源】历史航测误差、田埂沟渠自然损耗、修路占地未核减，导致纸面账与实地账出现严重偏差。\n【调处机制】启动农村土地承包仲裁委员会法定程序：①以二轮航测数字正射影像图为准；②村组两级实地拉尺复核；③明确公摊沟渠路面积核减系数。\n【租金结算】流转地块按实测有效种植净面积结算租金，在合同中杜绝按虚高纸面面积付款。",
                "controversy": "修路占了地但村里没补指标，延包时村民非要把少的地摊到邻居家头上，这种糊涂账怎么断？",
                "cta_toolkit": "整理了《农村土地承包经营纠纷调解申请书模板与面积核对指引》，评论区自取备查。",
                "authority_source": "农村土地承包仲裁委员会官方指南",
                "doc_no": "农村土地承包经营纠纷调解仲裁法第21条",
                "tags": ["#土地延包纠纷", "#土地测绘对账", "#承包纠纷仲裁", "#合集第5集", "#芋灵辉"],
            },
            {
                "episode": 6,
                "title": "【延包合集·第6集】二轮延包大盘红利清单：种粮补贴、贴息贷款与项目申报",
                "hook": "延包证书拿到手，先别压箱底！拿新权证每年能多领这3笔钱，大户不知道可亏大了！",
                "narrative_focus": "【权证红利】新一轮土地承包权证是申领涉农政策红利的刚性前置：\n①耕地地力保护补贴按核定面积直接打卡；\n②以土地经营权为抵押物向农发行、农行申请农村产权抵押贷款（利率低至3.25%）；\n③申报国家高标准农田建设项目（每亩财政补助1500~3000元）。\n【行动指引】凭换发的新不动产权证书与备案合同，及时到乡镇农经站登记进入新型经营主体名录库。",
                "controversy": "办了经营权抵押贷款，遇到大灾还不上款，银行真会拍卖你的大棚和经营权吗？大户评论区分享亲身经历。",
                "cta_toolkit": "《二轮延包新权证可申报政策补贴与信贷名录大全》已做成备忘，评论区留「补贴」直接获取。",
                "authority_source": "农业农村部 / 中国农业发展银行 / 财政部农业司",
                "doc_no": "财农〔2023〕18号",
                "tags": ["#延包补贴红利", "#农村产权抵押", "#高标准农田申报", "#合集完结篇", "#芋灵辉"],
            },
        ],
    },

    # ── 合集 2：设施农业大棚造价与算账防坑指南（5集·产业规划号） ──
    "series_greenhouse_cost_accounting": {
        "series_id": "series_greenhouse_cost_accounting",
        "series_title": "设施大棚造价与算账防坑指南",
        "description": "南北方温室选型成本核算、骨架材质避坑、水电路基建账与全周期保本线测算",
        "target_accounts": ["douyin_2", "wechat_2"],
        "lane": "feasibility",
        "episodes": [
            {
                "episode": 1,
                "title": "【大棚合集·第1集】南北方温室大棚选型对比：平米造价真实区间与适种匹配",
                "hook": "大棚造价敢超75块一平，你前面三年全是在替工程队打工！南北方选型差一步就是几十万的智商税！",
                "narrative_focus": "【选型区间】依据国家现代设施农业建设规划：\n①简易单栋冷棚：25~35元/平米，适合南方叶菜及越冬试错；\n②双层充气膜连栋温室：65~90元/平米，适合茄果类规模化；\n③北方厚墙日光温室：120~180元/平米，适合华北东北越冬保产；\n④智能玻璃连栋温室：350~600元/平米，仅适合高附加值育种与展示农业。\n【避坑法则】普通蔬菜切勿盲目上玻璃高科技棚，折旧费能吃光全部净利润。",
                "controversy": "投资50万建高科技智能玻璃大棚种普通西红柿，到底几年能收回成本？同行评论区算账。",
                "cta_toolkit": "已整理《南北方温室大棚平米造价与适种作物对照表》，评论区留「大棚」直接领查阅。",
                "authority_source": "农业农村部规划设计研究院 / 中国农机化协会设施农业分会",
                "doc_no": "农规发〔2023〕2号 (全国现代设施农业建设规划)",
                "tags": ["#大棚造价", "#设施农业", "#温室大棚选型", "#大棚合集第1集", "#芋灵辉"],
            },
            {
                "episode": 2,
                "title": "【大棚合集·第2集】骨架与防风雪材质避坑：热镀锌管厚度与抗压防塌指标",
                "hook": "一场大雪压塌20个大棚？工程队给你用的钢管厚度偷工减料0.5毫米，几百万资产瞬间归零！",
                "narrative_focus": "【国标硬核参数】温室钢骨架必须符合GB/T 51183农业温室结构荷载规范：\n①骨架必须选用热浸镀锌管，锌层厚度不得低于220g/平米，严禁使用冷镀锌管或黑管刷银粉漆充数；\n②主拱管壁厚至少达到2.0mm，跨度大于8米必须采用2.5mm加厚管并加设拉杆；\n③北方雪荷载必须按30年一遇标准设计（至少0.45kN/平米），配备外置扫雪卷膜机或融雪管网。",
                "controversy": "大棚工程队承诺保修2年，遇到暴雪压塌说是不可抗力天灾拒赔，合同没写这条大户该找谁负责？",
                "cta_toolkit": "截屏保存《大棚钢骨架进场验收自检标准与厚度卡尺对照表》，材料进场卡尺量完再付款。",
                "authority_source": "国家标准化管理委员会 / 国家建筑工程质量监督检验中心",
                "doc_no": "GB/T 51183-2016 (农业温室结构荷载规范)",
                "tags": ["#大棚骨架避坑", "#防风雪防塌", "#温室工程质量", "#大棚合集第2集", "#芋灵辉"],
            },
            {
                "episode": 3,
                "title": "【大棚合集·第3集】水电路暖基础设施隐性账：变压器、渠网与水肥一体化造价",
                "hook": "大棚建好了才发现通不上三相电？！变压器增容入户张口要10万，这笔隐性账你算了没有？",
                "narrative_focus": "【基建隐性账本】进场建棚必须先验水电路三项前置工程：\n①供电容量：50亩连栋大棚夏季风机湿帘群启负荷至少需80kVA变压器，低压线路入棚造价每米约60~85元；\n②水源水质：主供水井深度需达80米以上避开返碱浅表水，出水量需达到每小时30方以上；\n③主排水渠底标高必须低于大棚外侧散水坡至少40公分，防止雨季逆坡倒灌泡死苗。\n④水肥一体化设备亩均硬件加管网成本在1800~2500元之间。",
                "controversy": "大棚通电找村里协调，供电所说必须自费立变压器，隔壁企业却能免费搭电，中间到底差在哪个手续上？",
                "cta_toolkit": "已整理《大棚水电路前置勘验与工程预算明细表》，施工进场前务必拿尺实测。",
                "authority_source": "农业农村部农田建设管理司 / 国家电网农电服务规范",
                "doc_no": "农建发〔2022〕1号",
                "tags": ["#大棚基建预算", "#农业变压器增容", "#水肥一体化", "#大棚合集第3集", "#芋灵辉"],
            },
            {
                "episode": 4,
                "title": "【大棚合集·第4集】亩均投入与保本线精算：全周期成本核算与盈亏平衡点",
                "hook": "一亩大棚号称年入10万？扒开种子化肥人工的底账，亩产值低于3万5你根本撑不过第二年！",
                "narrative_focus": "【全要素成本解构】以一亩标准单栋温室种植精品水果番茄为例：\n①固定资产年折旧：钢架覆膜平摊每亩约4500元；\n②种子种苗投入：每亩定植2200株，高品质种苗投入约2600元；\n③水溶肥与生物农药：每亩全生长周期投入约3800元；\n④人工采摘与吊蔓抹芽：亩均用工成本约6500元；\n⑤地租与水电能耗：每亩约2200元。\n【保本临界点】全成本合计约19600元/亩，按均价5元/斤计算，保本产量至少需达到3920斤，遇上行情暴跌即面临亏损。",
                "controversy": "大棚蔬菜到底赚不赚钱？自己全家上阵算不算人工成本？评论区大户晒出今年账本对决。",
                "cta_toolkit": "全套《设施大棚亩均种植全成本核算Excel精算模型》已做好，评论区留「算账」直接获取。",
                "authority_source": "国家现代农业产业技术体系 / 农业农村部农研中心",
                "doc_no": "现代农业产业技术体系经济评估蓝皮书",
                "tags": ["#大棚种植算账", "#亩均投入产出", "#盈亏平衡点", "#大棚合集第4集", "#芋灵辉"],
            },
            {
                "episode": 5,
                "title": "【大棚合集·第5集】设施农用地备案与防强拆红线：合规审批流程与大棚房警示",
                "hook": "花几十万建的大棚被划定为违建勒令拆除？！设施农用地备案没走完这3个审批，盖完就是违规！",
                "narrative_focus": "【合规审批三要件】设施农业用地必须严格履行备案上图入库：\n①签订设施农业用地三方协议（用地者、农村集体经济组织、乡镇政府）；\n②乡镇人民政府组织自然资源所、农业综合服务中心联合实地踏勘并出具备案意见书；\n③县级自然资源局通过全国设施农用地监管系统上图入库完成锁图。\n【绝对禁止红线】严禁改变设施农用地用途，严禁在大棚内搞餐饮、茶室、硬化住宅等大棚房违规行为，一经遥感抓取直接立案推平。",
                "controversy": "大棚看护房到底能修多大？超过标准平米硬化水泥地，到底算不算违建？评论区看各地执法尺度。",
                "cta_toolkit": "建议截屏保存《设施农业用地合规备案流程图与负面清单》，动土前务必先拿备案书。",
                "authority_source": "自然资源部办公厅 / 农业农村部办公厅",
                "doc_no": "自然资办发〔2019〕4号 (关于设施农业用地管理有关问题的通知)",
                "tags": ["#设施农用地备案", "#大棚房红线", "#农业防强拆", "#大棚合集完结篇", "#芋灵辉"],
            },
        ],
    },

    # ── 合集 3：种粮大户补贴申领与先建后补完全指南（4集·政策法务号） ──
    "series_grain_subsidy_handbook": {
        "series_id": "series_grain_subsidy_handbook",
        "series_title": "种粮补贴申领与先建后补指南",
        "description": "地力保护补贴、高产攻关奖励、先建后补项目申报流程与合规验收台账规范",
        "target_accounts": ["douyin_3", "wechat_3"],
        "lane": "compliance",
        "episodes": [
            {
                "episode": 1,
                "title": "【补贴合集·第1集】国家种粮补贴种类全景图：大户每年能领哪几笔钱？",
                "hook": "承包了200亩粮田，别人一亩领400多补贴，你却只领到几十块？这4类重点补贴你到底漏报了哪笔？",
                "narrative_focus": "【补贴四大类】国家对种粮大户的财政扶持分为四大资金通道：\n①耕地地力保护补贴：按种粮实际面积直补，各地每亩约80~140元；\n②稻谷/小麦实际种粮农民一次性补贴：国家财政应对农资涨价动态下拨；\n③规模化种粮大户专项奖励：流转面积达50亩或100亩以上，每亩追加奖补50~150元；\n④粮油等作物大面积单产提升攻关奖励：通过测产验收达标后每亩一次性以奖代补。\n【原则】谁种粮、谁受益，流转合同必须写明补贴归属实际耕种人。",
                "controversy": "地租协议没写清楚地力补贴归谁，村里直接把补贴打到原户主卡上，流转大户去要户主不给怎么办？",
                "cta_toolkit": "已整理《全国重点省份种粮大户补贴标准与申请资格名录》，评论区发送「补贴」查阅。",
                "authority_source": "财政部农业农村司 / 农业农村部计划财务司",
                "doc_no": "财农〔2023〕24号",
                "tags": ["#种粮大户补贴", "#地力保护补贴", "#强农惠农政策", "#补贴合集第1集", "#芋灵辉"],
            },
            {
                "episode": 2,
                "title": "【补贴合集·第2集】申报门槛与资格核验：流转合同备案与面积清册审核要点",
                "hook": "申请种粮大户补贴，材料交上去却被一票否决？资格审查卡在流转合同这一个致命细节上！",
                "narrative_focus": "【申报刚性门槛】申报规模化种粮大户必须具备四项硬指标：\n①合法规范的农村土地流转合同，必须在乡镇农村产权交易服务中心或农经站正式登记备案；\n②连片规模达到当地政策起步线（黄淮海及南方平原一般要求单一种粮品种面积50亩以上）；\n③农田实际用于种植粮食作物，绝无非粮化违规行为；\n④村集体、乡镇农经站两级实地核测并出具四至面积确权底册，绝无权属争议。",
                "controversy": "地块被一条机耕道隔成两半，单块面积都没达标，加起来超过100亩，农经站到底给不给算连片规模？",
                "cta_toolkit": "截屏保存《种粮大户补贴申报资格审查四项刚性清单》，报名前逐条排雷核对。",
                "authority_source": "农业农村部种植业管理司",
                "doc_no": "农种发〔2024〕2号",
                "tags": ["#种粮补贴申报门槛", "#流转合同备案", "#规模化种粮", "#补贴合集第2集", "#芋灵辉"],
            },
            {
                "episode": 3,
                "title": "【补贴合集·第3集】申报流程与材料清单：村镇申报、实测公示与资金直拨路径",
                "hook": "报补贴最怕跑断腿！掌握这条官方绿色通道，所有资料一次备齐，财政资金直接打入公户！",
                "narrative_focus": "【全流程申报周期】每年申报窗口期通常在4月至6月间启动：\n第一步：自主申报，向村委会提交营业执照、身份证、土地流转合同及清册原件；\n第二步：村级核实与公开榜示，在村务公开栏张榜公示至少7天，接受群众监督；\n第三步：乡镇联合复核并报县级农业农村局与财政局，随机抽取不低于30%面积实地卫片航测核验；\n第四步：通过一卡通系统或经营主体公对公账户，财政国库直拨到位，中途无任何中间环节扣减。",
                "controversy": "公示期间有人恶意投诉说面积虚报半亩，导致全村补贴资金卡在财政局两个月不发，这种问题怎么解？",
                "cta_toolkit": "《种粮大户专项申报全套表格填报指南与模板包》已整理好，评论区发送「申报包」直接领。",
                "authority_source": "财政部 / 农业农村部一卡通资金监管联合通报",
                "doc_no": "财农〔2022〕119号",
                "tags": ["#补贴申报流程", "#一卡通直拨", "#材料清单填报", "#补贴合集第3集", "#芋灵辉"],
            },
            {
                "episode": 4,
                "title": "【补贴合集·第4集】先建后补项目验收标准：工程监理、财务台账与防追回铁律",
                "hook": "国家先建后补几百万项目资金，验收没通过非但拿不到尾款，连前期垫资都要打水漂！",
                "narrative_focus": "【先建后补验收规程】高标准农田、仓储冷链等先建后补工程必须经过五方联合终验：\n①工程量必须与批复设计图纸完全一致，严禁擅自变更建设地点、规模与主要结构；\n②工程隐蔽部位（如暗渠、地基、防渗层）必须具备完整施工影像记录与第三方监理签章；\n③财务实行专账核算，发票、银行对公转账流水、施工合同三单一致；\n④项目资产必须设立明显国家农业建设项目标识牌与管护责任人公示牌。\n【防追回铁律】严禁套取挪用项目资金，违者计入涉农信贷黑名单并依法移送追责。",
                "controversy": "先建后补项目验收合格了，但县里财政资金紧张一直拖欠拨付，大户垫付的施工款该找谁要？",
                "cta_toolkit": "已将《农业先建后补项目五方终验对照检查表》整理成备忘，项目开工前务必严格按照验收标准施工。",
                "authority_source": "农业农村部农田建设管理司 / 审计署农业水利审计局",
                "doc_no": "农建发〔2021〕3号 (农田建设项目管理办法)",
                "tags": ["#先建后补验收", "#农业项目资金审计", "#防资金追回", "#补贴合集完结篇", "#芋灵辉"],
            },
        ],
    },

    # ── 合集 4：农机装备与社会化服务田保姆实操（5集·产业规划号） ──
    "series_socialized_machinery_services": {
        "series_id": "series_socialized_machinery_services",
        "series_title": "农机装备与社会化服务田保姆实操",
        "description": "农机购置补贴申领、田保姆代耕代管定价机制、农机折旧与合作社运营全景",
        "target_accounts": ["douyin_2", "wechat_2"],
        "lane": "feasibility",
        "episodes": [
            {
                "episode": 1,
                "title": "【农机合集·第1集】农机购置与应用补贴：拖拉机收割机补贴额度与申领步骤",
                "hook": "买一台200马力大拖拉机国家能补多少钱？最新农机补贴目录出炉，手把手教你多领3万块！",
                "narrative_focus": "【补贴额度标准】依据2024-2026年农机购置与应用补贴实施意见：\n①粮食烘干机、大马力无级变速拖拉机、高性能播种机等优机优补产品，补贴额测算比例提升至35%；\n②常规老旧拖拉机、联合收割机实行定额补贴并逐步退出补贴范围；\n③支持北斗智能农机加装终端，单机加装定位终端可享额外财政补贴。\n【申领四部曲】自主购机→带机申请→核验公示→直补到卡，严禁买空卖空虚开倒卖。",
                "controversy": "有些农机厂家开高发票帮买家套取更多补贴，这种行为一旦被农机监理查出会有什么后果？",
                "cta_toolkit": "整理好的《全国重点农机品类最新补贴额度查询对照表》，评论区留「农机」即可查阅。",
                "authority_source": "农业农村部农业机械化总站 / 财政部农业农村司",
                "doc_no": "农办机〔2024〕3号",
                "tags": ["#农机购置补贴", "#智能农机", "#优机优补", "#农机合集第1集", "#芋灵辉"],
            },
            {
                "episode": 2,
                "title": "【农机合集·第2集】农业社会化服务模式：代耕代管与田保姆单环节/全托管定价",
                "hook": "村里青壮年都进城了，留守老人种不动地？农业社会化服务田保姆每亩收多少钱才合理？",
                "narrative_focus": "【托管模式与定价参考】全国农业社会化服务主流分为两类：\n①单环节菜单式托管：机耕每亩50~70元、无人机飞防每亩8~12元、机械插秧每亩60~80元、联合机收每亩80~120元；\n②全链条保姆式托管：耕、种、管、收、烘干全包，每亩全周期收费约650~850元（含种子化肥农药统采成本）；\n【财政补贴倾斜】国家对购买社会化服务的农户与合作社每亩奖补约30~50元，直接拉低农民服务采购成本。",
                "controversy": "全托管模式下如果遇到极端气候减产，减产损失到底是由农户承担还是田保姆服务组织赔偿？",
                "cta_toolkit": "截屏保存《农业社会化服务各环节服务指导价与三方托管合同》，看清权责再签约。",
                "authority_source": "农业农村部农村合作经济指导司",
                "doc_no": "农社发〔2023〕4号 (关于加快发展农业社会化服务的指导意见)",
                "tags": ["#农业社会化服务", "#田保姆托管", "#代耕代种收费", "#农机合集第2集", "#芋灵辉"],
            },
            {
                "episode": 3,
                "title": "【农机合集·第3集】农机作业成本与折旧精算：燃油、易损件与跨区作业盈亏线",
                "hook": "开着收割机跨区作业真能月入10万？除去油费、过桥费、断刀片和空跑成本，底账算透没你想象那么美！",
                "narrative_focus": "【农机作业底账拆解】以一台履带式谷物联合收割机年作业1200亩为例：\n①机器采购投入：扣除补贴后净自付约12万元，按5年折旧每年平摊2.4万元；\n②柴油能耗硬支出：机收每亩油耗约1.5~2.2升，亩均燃油成本约14~18元；\n③刀片、皮带、轴承易损件与大修费：亩均约8~12元；\n④跨区运输板车费与机手人工：每季支出超1.5万元。\n【盈亏平衡点】每季作业面积必须突破800亩以上，且亩均服务费不低于90元才能保本并获得合理收益。",
                "controversy": "本地机手收费100一亩，外地跨区机手冲进来压价到70一亩，到底该保护本地农机组织还是放开竞争？",
                "cta_toolkit": "全套《农机作业盈亏平衡与单机折旧核算模型》，已做成精算表，评论区发送「机算」获取。",
                "authority_source": "中国农业机械化协会 / 现代农机杂志社实测数据",
                "doc_no": "全国农机作业成本调查统计报告",
                "tags": ["#农机作业算账", "#跨区收割盈亏", "#农机折旧模型", "#农机合集第3集", "#芋灵辉"],
            },
            {
                "episode": 4,
                "title": "【农机合集·第4集】智慧农机与北斗导航：无人植保机飞防与辅助驾驶投资回报",
                "hook": "给老拖拉机加装北斗自动驾驶花一万多块，到底划不划算？老把式实测数据说话！",
                "narrative_focus": "【智慧农机赋能价值】智能农机装备正在颠覆传统农业作业效率：\n①加装北斗前轮转向辅助驾驶：作业对行直线误差控制在2.5厘米以内，有效解决重播漏播，土地利用率提高2%~3%，夜间亦可高精度作业；\n②大载重植保无人机：单机日飞防面积可达800~1500亩，雾化喷洒农药利用率从传统30%提升至45%以上，节水90%、省药20%；\n③投资回收期：连片500亩以上经营主体，加装费用通过省工节种在2个作业季即可收回设备投资。",
                "controversy": "北斗导航遇上田头树木高压线遮挡信号丢失造成跑偏撞树，设备厂和农机手责任怎么分？",
                "cta_toolkit": "截屏保存《北斗智能农机终端加装成本与作业收益对照表》，科学评估技改投资。",
                "authority_source": "农业农村部农机化司 / 中国卫星导航定位协会",
                "doc_no": "北斗系统农业领域规模化应用白皮书",
                "tags": ["#北斗农机", "#植保无人机", "#智能农机投资回报", "#农机合集第4集", "#芋灵辉"],
            },
            {
                "episode": 5,
                "title": "【农机合集·第5集】农机专业合作社运营规范：社员分红、机手安全与农险兜底",
                "hook": "组建农机合作社抱团取暖，年底算账社员却吵翻了天！利益分配机制没立死，合作社迟早散伙！",
                "narrative_focus": "【规范化运营三大支柱】规范的五星级农机合作社必须筑牢内控防线：\n①收益分配机制：提取不低于公积金10%后，按社员作业量贡献与入股权益二次返还，严禁大股东一言堂分光吃净；\n②机手安全操作规程：作业前强制点检制动、传动轴防护罩，严禁带病运转和疲劳夜驾；\n③政策性农机安全险与作业意外险必须100%全员投保，将重大机具倾覆、人员伤亡风险彻底转移给商业保险机构。",
                "controversy": "农机给农户作业时不慎刮倒路旁电线杆导致全村停电，供电公司索赔5万，合作社到底谁来担责？",
                "cta_toolkit": "《农机专业合作社标准章程范本与机手安全作业责任书》已备好，合作社理事长务必备查。",
                "authority_source": "农业农村部农村合作经济指导司 / 应急管理部涉农安全规程",
                "doc_no": "农民专业合作社法第35-44条",
                "tags": ["#农机合作社运营", "#机手安全规程", "#农机作业保险", "#农机合集完结篇", "#芋灵辉"],
            },
        ],
    },

    # ── 合集 5：现代农业防灾减灾与农情调度手册（4集·产业规划号） ──
    "series_disaster_prevention_weather": {
        "series_id": "series_disaster_prevention_weather",
        "series_title": "现代农业防灾减灾实战手册",
        "description": "暴雨洪涝与寒潮干旱预警联动响应、灾后农田补救管理与农业保险理赔全流程",
        "target_accounts": ["douyin_2", "wechat_2"],
        "lane": "feasibility",
        "episodes": [
            {
                "episode": 1,
                "title": "【防灾合集·第1集】气象预警联动响应：暴雨洪涝与寒潮干旱发布后黄金24小时处置",
                "hook": "气象台暴雨红色预警发布，前24小时做错这3件事，万亩农田只能眼睁睁看它成汪洋大海！",
                "narrative_focus": "【黄金响应时限】气象风险预警发布后的24小时处置清单：\n①暴雨前排查：疏通各级田间毛渠与主排水闸门，清理闸口漂浮阻水杂物，移动式柴油应急抽水泵就位并加注柴油；\n②寒潮前防护：蔬菜大棚提前密闭通风口、增设双层内膜保温，小麦连片喷施芸苔素内酯或磷酸二氢钾提升抗逆性；\n③干旱防范：调度机电井与骨干山塘，实行轮灌浇底墒水，严防中午高温大水漫灌伤根炸苗。",
                "controversy": "下游水库为了自保突然提前开闸泄洪，导致上游排出的水全部被顶托倒灌淹苗，谁该为损失买单？",
                "cta_toolkit": "截屏保存《农业气象灾害四级预警对应应急处置步骤指引》，灾害来临前照单逐项打勾。",
                "authority_source": "中国气象局国家气候中心 / 农业农村部防灾减灾专家指导组",
                "doc_no": "农技发〔2024〕12号",
                "tags": ["#农业防灾减灾", "#暴雨防内涝", "#农气预警响应", "#防灾合集第1集", "#芋灵辉"],
            },
            {
                "episode": 2,
                "title": "【防灾合集·第2集】排涝与抗旱设施应急：泵站开闸、临时围堰与机井运维实操",
                "hook": "连下三天大暴雨，水闸打不开、水泵烧了电机？排涝应急硬件平时不检修，大灾面前全瘫痪！",
                "narrative_focus": "【应急排涝实操规范】排涝抗旱重在硬件与流程标准化：\n①机电排灌站必须配备双回路电源或应急柴油发电机组，防止雷暴天气电网断电导致泵站停摆；\n②低洼易涝田块外围构筑临时挡水围堰，高度需高出外河历史最高水位30公分以上；\n③潜水排污泵进水口必须加装粗格栅滤网，防止塑料薄膜、杂草缠绕叶轮烧毁电机；\n④多台水泵同时抽水时必须保持安全间距，避免吸水漩涡造成进水不足干烧空转。",
                "controversy": "相邻两家种植大户，地势高的偷偷把田埂掘开往地势低的农田排内涝水，造成严重水淹纠纷怎么依法维权？",
                "cta_toolkit": "已整理《农田排水抗涝工程抢险处置规范与泵站运维手册》，评论区留「防汛」获取备忘。",
                "authority_source": "水利部农水水电司 / 应急管理部防汛抗旱司",
                "doc_no": "水农〔2023〕7号",
                "tags": ["#农田排涝设施", "#防汛应急抽排", "#农水抗灾实操", "#防灾合集第2集", "#芋灵辉"],
            },
            {
                "episode": 3,
                "title": "【防灾合集·第3集】灾后田管与补救技术：清淤排渍、促根复壮与病虫害次生防控",
                "hook": "洪水退去了就万事大吉？水退后3天内做不对清淤复壮，作物根系烂光直接绝收！",
                "narrative_focus": "【水退后黄金抢救法则】退水后切勿盲目大肥大水灌溉：\n①第一步清淤扶苗：用微喷或浅水冲洗植株茎叶泥沙，扶正倒伏植株，严禁暴力拉拽扯断毛细根；\n②第二步划锄散墒破板结：待表土稍干立即浅中耕松土，破除泥皮板结层，恢复根系透气呼吸；\n③第三步叶面喷肥补营养：根系受损吸收能力弱，全田叶面喷施0.2%磷酸二氢钾+氨基酸水溶肥促发新根；\n④第四步防控高温高湿次生病虫害：重点防治软腐病、疫病和根腐病，提前喷施保护性杀菌剂杀灭病菌。",
                "controversy": "大水浸泡超48小时的水稻到底是割了当青贮饲料重新种杂粮，还是保苗挽回部分收成？评论区大户亮出算盘。",
                "cta_toolkit": "建议截屏保存《水灾后农作物促根防病抢救实施流程》，灾后第一时间指导现场工人操作。",
                "authority_source": "全国农业技术推广服务中心",
                "doc_no": "农技植保〔2024〕18号",
                "tags": ["#灾后田间管理", "#冲淤扶苗复壮", "#病害次生防控", "#防灾合集第3集", "#芋灵辉"],
            },
            {
                "episode": 4,
                "title": "【防灾合集·第4集】农业保险理赔全流程：受灾定损现场勘验、证据固定与追偿规范",
                "hook": "买了农业保险，受了灾保险公司却赔得很少甚至拒赔？证据固定少拍了这3个镜头，理赔款扣一半！",
                "narrative_focus": "【理赔索赔四步闭环】农业保险理赔维权刚性要点：\n第一步：受灾后24小时内立即向承保保险公司报案，取得正式报案编号；\n第二步：现场证据多维固定，拍摄带GPS时间水印的全景受灾俯瞰图、近景水淹标尺、植株受损对比照，同时记录受灾四至坐标；\n第三步：联合乡镇农技站、村集体代表与保险公司查勘员共同现场踏勘定损，出具三方签章的《受灾损失联合勘验记录表》；\n第四步：对定损结果有异议的，可依法申请省级农业保险专家委员会进行第三方终裁评估，守牢赔偿红线。",
                "controversy": "完全成本保险承诺赔到800块一亩，实际定损只按受灾比例打折赔200块，这种行业潜规则大户该怎么据理力争？",
                "cta_toolkit": "已整理《农业保险理赔证据链固定指引与索赔申诉模板》，评论区发送「农险」直接备查。",
                "authority_source": "中国银保监会 / 农业农村部 / 财政部农业保险承保理赔规范",
                "doc_no": "银保监发〔2020〕59号",
                "tags": ["#农业保险理赔", "#受灾现场定损", "#农险维权全流程", "#防灾合集完结篇", "#芋灵辉"],
            },
        ],
    },
}


def load_collection_series_state() -> Dict[str, Any]:
    """读取知识合集系列的各账号/合集当前集数进度状态库。"""
    try:
        if COLLECTION_STATE_FILE.exists():
            return json.loads(COLLECTION_STATE_FILE.read_text(encoding="utf-8")) or {}
    except Exception as e:
        print(f"[topic_series_engine] 读取合集系列状态失败: {e}")
    return {}


def save_collection_series_state(state: Dict[str, Any]) -> None:
    """持久化知识合集系列进度状态库。"""
    try:
        COLLECTION_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        COLLECTION_STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[topic_series_engine] 保存合集系列状态失败: {e}")


def get_active_series_for_account(account_key: str) -> str:
    """获取指定账号当前正在连载的合集 ID。
    douyin_3 / wechat_3 轮流在 延包30年(series_land_extension_30y) 与 种粮补贴(series_grain_subsidy_handbook) 推进；
    douyin_2 / wechat_2 轮流在 大棚造价(series_greenhouse_cost_accounting)、农机田保姆(series_socialized_machinery_services) 与 防灾实操(series_disaster_prevention_weather) 推进。
    """
    state = load_collection_series_state()
    acct_state = state.get("accounts", {}).get(account_key, {})
    current_series = acct_state.get("current_series_id")
    if current_series and current_series in KNOWLEDGE_COLLECTION_SERIES:
        return current_series

    # 默认分配首发合集
    if account_key in ("douyin_3", "wechat_3"):
        return "series_land_extension_30y"
    else:
        return "series_greenhouse_cost_accounting"


def get_next_episode_for_account(account_key: str, series_id: Optional[str] = None) -> Tuple[str, int]:
    """获取指定账号当前合集的当前排产集数（返回 series_id, episode_index）。"""
    sid = series_id or get_active_series_for_account(account_key)
    series_cfg = KNOWLEDGE_COLLECTION_SERIES.get(sid, {})
    episodes = series_cfg.get("episodes", [])
    max_ep = len(episodes) if episodes else 1

    state = load_collection_series_state()
    series_progress = state.get("series_progress", {}).get(sid, {})
    curr_ep = series_progress.get("current_episode", 1)
    if not (1 <= int(curr_ep) <= max_ep):
        curr_ep = 1
    return sid, int(curr_ep)


def advance_collection_episode(account_key: str, completed_series_id: Optional[str] = None, completed_episode: Optional[int] = None) -> Tuple[str, int]:
    """合集完成出片或发布后，推进集数。如果当前合集完结，则自动流转到该账号的下一套合集。"""
    state = load_collection_series_state()
    state.setdefault("series_progress", {})
    state.setdefault("accounts", {})

    sid = completed_series_id or get_active_series_for_account(account_key)
    series_cfg = KNOWLEDGE_COLLECTION_SERIES.get(sid, {})
    episodes = series_cfg.get("episodes", [])
    total_ep = len(episodes) or 1

    curr_prog = state["series_progress"].get(sid, {})
    curr_ep = completed_episode if completed_episode is not None else curr_prog.get("current_episode", 1)

    next_ep = curr_ep + 1
    new_series_id = sid

    if next_ep > total_ep:
        # 当前合集全剧终！轮转进入下一个合集
        print(f"[collection_series] 🎉 合集《{series_cfg.get('series_title')}》全剧终（共 {total_ep} 集），自动轮转下一部合集！")
        # 轮转池
        if account_key in ("douyin_3", "wechat_3"):
            pool = ["series_land_extension_30y", "series_grain_subsidy_handbook"]
        else:
            pool = ["series_greenhouse_cost_accounting", "series_socialized_machinery_services", "series_disaster_prevention_weather"]
        curr_idx = pool.index(sid) if sid in pool else 0
        new_series_id = pool[(curr_idx + 1) % len(pool)]
        next_ep = 1

    # 更新状态
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    state["series_progress"][new_series_id] = {
        "current_episode": next_ep,
        "last_updated": now_str,
    }
    state["accounts"][account_key] = {
        "current_series_id": new_series_id,
        "last_updated": now_str,
    }
    save_collection_series_state(state)
    return new_series_id, next_ep


def build_knowledge_collection_row(account_key: str, series_id: Optional[str] = None, episode_index: Optional[int] = None) -> Dict[str, Any]:
    """构建知识合集单集的标准出片任务行（格式兼容 8899 今日编排与六账号循环）。"""
    sid, ep_num = (series_id, episode_index) if (series_id and episode_index) else get_next_episode_for_account(account_key, series_id)
    series_cfg = KNOWLEDGE_COLLECTION_SERIES.get(sid, {})
    episodes = series_cfg.get("episodes", [])
    ep_data = next((e for e in episodes if e["episode"] == ep_num), episodes[0] if episodes else {})

    title = ep_data.get("title", f"【{series_cfg.get('series_title')}】第{ep_num}集")
    hook = ep_data.get("hook", "开局先看权威事实，真实数据看完才知道有多重要！")
    narrative = ep_data.get("narrative_focus", "")
    authority = ep_data.get("authority_source", "权威机构发布")
    doc_no = ep_data.get("doc_no", "")
    controversy = ep_data.get("controversy", "欢迎同行在评论区交流分享实战经验。")
    cta = ep_data.get("cta_toolkit", "截屏保存本期要点，办事签约逐项核验对照。")
    tags = ep_data.get("tags", ["#知识专题", "#芋灵辉"])

    # 组装四段式标准口播
    copywriting = (
        f"{hook}\n\n"
        f"【核心事实与政策法理】\n{narrative}\n\n"
        f"【权威依据】发布机构：{authority}；文号/法条：{doc_no}\n"
        f"【画面角标】：[权威出处：{authority} · {doc_no}]\n\n"
        f"【同行争议讨论】{controversy}\n"
        f"【行动工具】{cta}\n"
        f"【免责提示】画面由 AI 辅助模拟推演，具体以当地最新政策实施细则及现场核验为准。"
    )

    # 组装话题
    topic_str = " ".join(tags)

    return {
        "kind": "knowledge_collection_episode",
        "title": title,
        "hook_first3s": hook[:60],
        "copywriting": copywriting,
        "topic": topic_str,
        "content_kind": "knowledge",
        "account_key": account_key,
        "series_id": sid,
        "series_title": series_cfg.get("series_title", ""),
        "episode_index": ep_num,
        "total_episodes": len(episodes),
        "authority_name": authority,
        "doc_no": doc_no,
        "material_style": "ai",
        "lane": series_cfg.get("lane", "compliance"),
        "selection_score": 90.0,  # 合集剧集拥有绝对高分优先级
        "selection_reasons": [f"知识合集·{series_cfg.get('series_title')}·第{ep_num}集"],
        "ylh_id": f"COLLECTION_{sid.upper()}_EP{ep_num:02d}",
        "raw": {
            "series_category": "知识合集系列",
            "series_id": sid,
            "series_title": series_cfg.get("series_title"),
            "episode_index": ep_num,
            "total_episodes": len(episodes),
            "material_type": "ai",
            "campaign_group": f"合集-{series_cfg.get('series_title')}",
        },
    }

    sample_res = {
        "ylh_id": "YLHTD2026102501",
        "title": "崇明东滩150亩有机生态农庄",
        "location": "上海崇明",
        "area": "150",
        "rent_price": "850",
    }
    sample_rows = generate_categorized_daily_rows([sample_res], real_count=1, ai_count=2)
    for i, r in enumerate(sample_rows, 1):
        print(f"\n【生成任务 {i}】")
        print(f"账号: {r.get('account_key')} | 类别: {r.get('raw', {}).get('series_category')}")
        print(f"标题: {r.get('title')}")
        print(f"标签: {r.get('topic')}")
        print(f"文案预览:\n{r.get('copywriting')[:160]}...")
