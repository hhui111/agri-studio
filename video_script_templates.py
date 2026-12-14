"""
农业短视频脚本结构模板库（芋灵辉）

目的：让 AI 文案生成「填模板」而非「全自由发挥」，稳定性更高、更像真人运营的号。
每个模板对应一种经过验证的短视频叙事结构，字段说明各段该写什么。

三类日更内容各自的推荐模板：
  - real_resource  真实资源/需求      → RESOURCE_TEMPLATES
  - knowledge      农业知识/政策/补贴  → KNOWLEDGE_TEMPLATES
  - hotspot        热点二创/种植经验    → HOTSPOT_TEMPLATES

设计原则：
  - 开头 3 秒必须是强钩子（短视频完播率命门）
  - 结尾必须有明确行动引导（关注 / 看小程序 / 私信）
  - 不编造数据，涉及资源只用给定素材、隐藏隐私
"""

# 通用强钩子池（黄金 3 秒高完播生死钩子：极端危机自曝/极限反常识/算账反差/紧急喝止）
# ⚠️ 平台算法硬指标：首句必须且只能用感叹号「！」或问号「？」，严禁温吞句号「。」！
# 抖音首句严控 12~18 字，视频号首句严控 14~22 字！开门见山直击痛点，把 2 秒跳出率压在 25% 以下！
HOOK_PATTERNS = [
    "千万别急着签字！在{地区}包这片{资源}，变压器扩容能让你亏吐血！",
    "荒废大棚千万别直接接！没算清这笔暗账，二十万直接打水漂！",
    "老农看地为什么绝不先看土质？不懂这道死规矩，丰收了你也运不出去！",
    "赶紧踩刹车！流转{地区}{资源}，这三条隐藏违约条款能让你倾家荡产！",
    "别被低租金骗了！变压器超三百米、路宽不足四米，白送都别要！",
    "包地第一年就血亏几十万？全是因为开工前漏算了这笔硬骨头工程账！",
    "接手{地区}二手大棚别冲动！骨架壁厚没卡够两毫米，一场大雪全压塌！",
    "排灌渠底标高比外河还低？！这种地你敢种，下场暴雨直接淹没绝收！",
    "签流转合同没加防违约对赌？地头刚挂果就被原房东强行断水断电！",
    "表面看着一马平川！拿铁锹挖开三十公分，底下全是大石块和硬胶泥！",
]

# 通用结尾行动引导池（高价值资料诱饵与地域争论互动型 CTA：白皮书/自查表/对赌协议/租金热议）
# ⚠️ 平台合规与转化铁律：
#   - 严禁在视频文案里出现「点进小程序 / 看联系方式 / 加微信 / 搜微信 / 加V」等站外导流表达
#   - 严禁空泛的「评论区留地区面积/转发朋友/点赞备用」等温吞话术
#   - 必须植入具体高价值资料诱饵（《设施农用地排雷自查表》、《流转合同防违约对赌协议范本》、《老农实勘验地18条生死账本》）
#   - 或抛出具体地域租金争议，激活评论率与收藏率
CTA_PATTERNS = [
    "想要这套《老农实勘验地18条生死账本》的，评论区扣「实勘」，核对完底账再交定金！",
    "整理好的《设施农用地排雷自查表》电子版，评论区扣「排雷」直接领，防拆违罚款！",
    "这套《流转合同防违约对赌协议范本》先收藏，找村里签合同前逐条核对保平安！",
    "你在当地流转一亩地租金是多少？评论区报地区和租金，看看到底有没有被坑！",
    "准备合伙包地的，先把这份《流转地前期工程避坑清单》转发合伙人，算清底账再动工！",
    "《老农大棚选址与骨架测算表》已整理好，评论区回复「大棚」，照着打勾验收不踩雷！",
]

# ⚠️ 站外导流红线词（生成时须严格回避，命中会被 QA 拦截）
CTA_FORBIDDEN_HINT = (
    "严禁使用「点进小程序 / 看联系方式 / 加微信 / 搜微信 / 加V / 二维码 / 联系方式 / 电话」"
    "等站外导流表达；只用「关注 / 评论区留言 / 看主页 / 收藏」等站内合规引导。"
    "另：「转让/出租/流转」可作为资源类型客观描述使用，但严禁写「请联系/私信联系/价格面议可谈/"
    "寻找接手方/有意者联系」等促成交易的表达——只讲信息，不撮合交易。"
)

# 🔍 真实性与权威出处溯源铁律（针对真实资源客观实勘与AI素材数据来源）
TRACEABILITY_REQUIREMENT_HINT = (
    "【数据真实性与出处溯源铁律】\n"
    "1. 真实资产（real_resource）：必须基于客观实勘档案。已验真资产标明资产编号与经纬度实勘底账；"
    "未实勘/基础备案资产必须客观展示「【客观实勘提示】待线下工程实勘二次复核，暂不提供未核实估测数据」，严禁编造任何虚假红线与工程量。\n"
    "2. AI合成素材（ai_topic/knowledge）：凡涉及成本造价、折旧率、增产倍数、温室荷载、农机补贴标准、"
    "土壤有机质等数据页，必须在分镜画面中打出权威出处角标（国家标准GB/T、行业标准NY/T、部委政策红头文号或国家级农科院所），"
    "严禁使用无出处的空泛编造数字。\n"
    "3. 画面角标规范：数据与事实分镜需在 visual_intent 或 text_overlay 中强制体现 `[数据来源：...]` 或 `[实勘底账：...]`。"
)

# ── 真实资源/需求 ──
RESOURCE_TEMPLATES = [
    {
        "id": "resource_field_investigation",
        "name": "现场实勘·账本测算·合规交付",
        "structure": [
            {
                "seg": "钩子", "seconds": "0-3",
                "shot_type": "特写", "camera_fx": "slow_zoom_in", "sound_sfx": "impact_soft",
                "key_terms": ["现场实勘", "开闸实测", "生产账本", "硬核数据"],
                "visual_intent": "实地现场近景：开闸放水、测距仪测路宽、土壤取样捏土或排灌口特写，充满实干实战感",
                "guide": "黄金3秒强钩子：第一视角现场开工/实测带入（如：今天带老板实勘现场开闸放水测排灌、测距仪卡路宽、白纸黑字算清开工成本），击穿单纯租地信息浅层痛点"
            },
            {
                "seg": "现场硬核实测", "seconds": "3-18",
                "shot_type": "全景", "camera_fx": "slow_zoom_out", "sound_sfx": "whoosh_fast",
                "key_terms": ["水路实测", "机耕道宽度", "三相电容量", "地块平整"],
                "visual_intent": "真实地块机耕道、主排灌沟渠、变压器与平整田块大景实景",
                "guide": "真实呈现生产要素：讲清水路排灌落差、三相电距离、大农机掉头进场道路宽度等基础设施交付现状（只用给定素材，不编造）"
            },
            {
                "seg": "适种账本模型", "seconds": "18-35",
                "shot_type": "中景", "camera_fx": "pan_left", "sound_sfx": "click_sharp",
                "key_terms": ["适种模型", "亩均成本", "前期工程", "滴灌投入", "回本周期"],
                "visual_intent": "白板算账、规划图纸或土壤肥力测绘报告，专业严谨",
                "guide": "算清生产确定性账本：结合土质特点拆解建议种植方向（粮油/果蔬/中药材），算清前茬土壤、滴灌管网、平整整地的前期亩均工程投入与投资周期"
            },
            {
                "seg": "合规与配套交付", "seconds": "35-47",
                "shot_type": "特写", "camera_fx": "slow_zoom_in", "sound_sfx": "swoosh_up",
                "key_terms": ["流转备案", "权属证明", "补贴申报", "供应链对接"],
                "visual_intent": "红章备案凭证、土地合同原件特写与产业配套指引",
                "guide": "强调确定性交付：讲清村集体三级确权备案、设施农用地合规边界、农机/大棚奖补申报支持及产销直连保障，消除非粮化罚款和权属纠纷顾虑"
            },
            {
                "seg": "行动引导", "seconds": "47-55",
                "shot_type": "中景", "camera_fx": "slow_zoom_out", "sound_sfx": "impact_soft",
                "key_terms": ["合伙人把关", "账本备忘", "同行探讨", "理性投资"],
                "visual_intent": "芋灵辉现场核验服务底单或产业服务标识",
                "guide": "高分享欲合规收口：提示把这套实勘账本转给合伙人做决策参考，或评论区交流类似土壤的种植方案；⚠️严禁站外导流"
            },
        ],
    },
    {
        "id": "resource_pain_first",
        "name": "痛点开头·资源展示·信任·引导",
        "structure": [
            {
                "seg": "钩子", "seconds": "0-3",
                "shot_type": "特写", "camera_fx": "slow_zoom_in", "sound_sfx": "impact_soft",
                "key_terms": ["避坑", "踩坑", "核心核验", "硬核参数"],
                "visual_intent": "土地流转签约现场或农业设施全貌近景，警示与实战氛围",
                "guide": "黄金3秒强钩子：用一个痛点危机、算账反差或反常识行规开头（如路宽不足大车进不来、变压器过远拉线巨亏），直击同类投资/种植人群痛点"
            },
            {
                "seg": "资源亮点", "seconds": "3-20",
                "shot_type": "全景", "camera_fx": "slow_zoom_out", "sound_sfx": "whoosh_fast",
                "key_terms": ["流转", "大棚", "规模", "水电路", "硬核参数"],
                "visual_intent": "真实农业地块全景，平整土地与灌溉设施，阳光明媚",
                "guide": "讲清位置、规模与关键硬指标（如水泥路宽、动力电容量、水利排灌）（只用给定素材，不编造）。可以用「转让/出租/流转」描述资源类型；⚠️但严禁写「请联系/私信联系/价格面议可谈/寻找接手方/有意者联系」等促交易表达"
            },
            {
                "seg": "判断要点", "seconds": "20-40",
                "shot_type": "中景", "camera_fx": "pan_left", "sound_sfx": "click_sharp",
                "key_terms": ["权属", "合同期限", "核验要点", "避坑参数"],
                "visual_intent": "农业专家或核验员实地测绘与检查图表，专业严谨",
                "guide": "输出高密度干货：给出 3 个现场看地/看棚必查的硬核避坑参数与公式（如变压器距离<200m、主排涝沟深防倒灌、确权签字表与村集体决议双印章）"
            },
            {
                "seg": "信任背书", "seconds": "40-50",
                "shot_type": "特写", "camera_fx": "slow_zoom_in", "sound_sfx": "swoosh_up",
                "key_terms": ["实地核验", "真实信息", "平台背书", "独立第三方"],
                "visual_intent": "实地拍摄记录档案或核验证书印章特写",
                "guide": "强调独立第三方实勘核验、100%客观真实底单、不赚差价不夸大"
            },
            {
                "seg": "行动引导", "seconds": "50-55",
                "shot_type": "中景", "camera_fx": "slow_zoom_out", "sound_sfx": "impact_soft",
                "key_terms": ["合伙人把关", "截图备忘", "同行转发", "理性探讨"],
                "visual_intent": "芋灵辉工作台或品牌标识，专业农业服务愿景",
                "guide": "高分享欲合规收口：引导转发给合伙人/同行共同把关，或截屏作为看地自查备忘；⚠️严禁「点进小程序、看联系方式、加微信」等站外导流"
            },
        ],
    },
    {
        "id": "resource_qa",
        "name": "自问自答·资源解读",
        "structure": [
            {
                "seg": "钩子", "seconds": "0-3",
                "shot_type": "特写", "camera_fx": "slow_zoom_in", "sound_sfx": "impact_soft",
                "key_terms": ["关键问答", "核心问题", "算账反差"],
                "visual_intent": "种植户或农业创业者思考困惑特写",
                "guide": "黄金3秒强钩子：抛出目标人群最关心的算账难题或决策困惑（如闲置地怎么低成本激活、10万预算能否落地）"
            },
            {
                "seg": "解答", "seconds": "3-35",
                "shot_type": "全景", "camera_fx": "pan_right", "sound_sfx": "whoosh_fast",
                "key_terms": ["实测", "专业解读", "数据清晰", "分级预算"],
                "visual_intent": "现代农业基地与丰富作物场景，生机勃勃",
                "guide": "密集干货拆解：结合真实地块/大棚条件，给出分级预算（轻量级/激活级）、功能动线规划与关键产能账"
            },
            {
                "seg": "行动引导", "seconds": "35-45",
                "shot_type": "中景", "camera_fx": "slow_zoom_out", "sound_sfx": "impact_soft",
                "key_terms": ["同行交流", "方案探讨", "合伙人转发"],
                "visual_intent": "品牌结尾与服务承诺展示",
                "guide": "高分享欲合规收口：引导转给合伙人评估不同预算方案，或评论区交流类似地块改造思路；⚠️严禁站外导流"
            },
        ],
    },
]

# ── 农业知识/政策/补贴 ──
KNOWLEDGE_TEMPLATES = [
    {
        "id": "knowledge_myth_bust",
        "name": "破除误区·知识科普",
        "structure": [
            {
                "seg": "钩子", "seconds": "0-3",
                "shot_type": "特写", "camera_fx": "slow_zoom_in", "sound_sfx": "impact_soft",
                "key_terms": ["误区", "常识陷阱", "认知暴击"],
                "visual_intent": "常见错误农作行为对比或误区红叉图示",
                "guide": "黄金3秒强钩子：颠覆常规认知，指出一个流传甚广却导致严重减产/亏损的农作或经营误区"
            },
            {
                "seg": "正确知识", "seconds": "3-40",
                "shot_type": "中景", "camera_fx": "slow_zoom_out", "sound_sfx": "whoosh_fast",
                "key_terms": ["官方规范", "科学种植", "增产提质", "实操参数"],
                "visual_intent": "科学种植对比示范区，健康茂盛的作物与水肥系统",
                "guide": "输出高密度硬核干货：讲清权威标准与实操参数（水肥配比、控温节点、修剪法则），条理清晰可落地"
            },
            {
                "seg": "行动引导", "seconds": "40-50",
                "shot_type": "全景", "camera_fx": "pan_left", "sound_sfx": "swoosh_up",
                "key_terms": ["同行转发", "果农备忘", "合规探讨"],
                "visual_intent": "农业知识科普系列片尾与互动引导",
                "guide": "高分享欲合规收口：提示种植户同行转发给基地管护人员自查，或截屏备忘关键农事日历；⚠️严禁站外导流"
            },
        ],
    },
    {
        "id": "knowledge_policy",
        "name": "政策解读·要点拆解",
        "structure": [
            {
                "seg": "钩子", "seconds": "0-3",
                "shot_type": "特写", "camera_fx": "slow_zoom_in", "sound_sfx": "impact_soft",
                "key_terms": ["补贴通知", "官方政策", "申报门槛", "避坑红线"],
                "visual_intent": "农业农村部门官方公告红头文件摘要，庄重大气",
                "guide": "黄金3秒强钩子：点出最新权威政策通知针对哪些主体、哪些硬性门槛不满足一分钱都拿不到"
            },
            {
                "seg": "要点拆解", "seconds": "3-45",
                "shot_type": "中景", "camera_fx": "pan_right", "sound_sfx": "whoosh_fast",
                "key_terms": ["申报条件", "关键主体", "时限流程", "硬核准入"],
                "visual_intent": "农户在农业合作社按规程办理登记或田间验收核验",
                "guide": "高密度政策干货拆解：条目化拆解申报主体资格、验收硬指标、所需证明材料与申报截止窗口，以官方红头文件为准"
            },
            {
                "seg": "行动引导", "seconds": "45-55",
                "shot_type": "全景", "camera_fx": "slow_zoom_out", "sound_sfx": "impact_soft",
                "key_terms": ["转发合作社", "同行提醒", "以官方为准"],
                "visual_intent": "官方服务提示与合规指引",
                "guide": "高分享欲合规收口：提醒转发给合作社理事长或村集体负责人对照自查，建议以当地农业农村局最新正式通知为准；⚠️严禁站外导流"
            },
        ],
    },
]

# ── 热点二创/种植经验 ──
HOTSPOT_TEMPLATES = [
    {
        "id": "hotspot_recreation",
        "name": "热点二创·观点补充",
        "structure": [
            {
                "seg": "钩子", "seconds": "0-3",
                "shot_type": "特写", "camera_fx": "slow_zoom_in", "sound_sfx": "impact_soft",
                "key_terms": ["行业热点", "深度剖析", "底层逻辑"],
                "visual_intent": "农业行业焦点新闻事件或大事件图景",
                "guide": "黄金3秒强钩子：承接行业焦点动态，抛出反直觉的农业产业链底层规律"
            },
            {
                "seg": "观点展开", "seconds": "3-40",
                "shot_type": "全景", "camera_fx": "pan_left", "sound_sfx": "whoosh_fast",
                "key_terms": ["市场逻辑", "供求规律", "实战启示", "硬核数据"],
                "visual_intent": "农产品交易市场流通或田间丰收流通实景",
                "guide": "高密度商业与产业干货：基于真实供求走势与流通周期，深度解析行情背后的供需拐点与经营启示"
            },
            {
                "seg": "行动引导", "seconds": "40-50",
                "shot_type": "中景", "camera_fx": "slow_zoom_out", "sound_sfx": "impact_soft",
                "key_terms": ["同行交流", "行业探讨", "理性预判"],
                "visual_intent": "行业交流与粉丝互动界面",
                "guide": "高分享欲合规收口：引发农业投资客与种植同行对未来周期的理性探讨与交流；⚠️严禁站外导流"
            },
        ],
    },
    {
        "id": "experience_share",
        "name": "种植经验·实操分享",
        "structure": [
            {
                "seg": "钩子", "seconds": "0-3",
                "shot_type": "特写", "camera_fx": "slow_zoom_in", "sound_sfx": "impact_soft",
                "key_terms": ["高产秘诀", "实操经验", "数据对比"],
                "visual_intent": "高品质丰产果实特写或精细种植细节",
                "guide": "黄金3秒强钩子：亮出实测产量对比或品质提升数据，点出关键技术突破口"
            },
            {
                "seg": "经验步骤", "seconds": "3-45",
                "shot_type": "中景", "camera_fx": "pan_right", "sound_sfx": "whoosh_fast",
                "key_terms": ["关键节点", "水肥管理", "温控技巧", "实战口诀"],
                "visual_intent": "田间精细化管护操作特写与步骤展示",
                "guide": "高密度农技干货：步骤化输出田间管护、水肥配比与病虫害预防的具体参数与实操口诀"
            },
            {
                "seg": "行动引导", "seconds": "45-55",
                "shot_type": "全景", "camera_fx": "slow_zoom_out", "sound_sfx": "impact_soft",
                "key_terms": ["种植备忘", "转发技术员", "同行交流"],
                "visual_intent": "种植技术交流与片尾",
                "guide": "高分享欲合规收口：提示转给种植基地技术员作为农事操作规范，或截屏保存操作要点；⚠️严禁站外导流"
            },
        ],
    },
]

# ── 真实资源六维深度透视全案模板 (Real Asset 6-Stage Series) ──
REAL_ASSET_SERIES_TEMPLATES = [
    {
        "id": "real_asset_stage_1_field_survey",
        "stage": 1,
        "stage_key": "field_survey",
        "name": "真实资源·客观实勘与地理空间",
        "structure": [
            {
                "seg": "钩子", "seconds": "0-3",
                "shot_type": "特写", "camera_fx": "slow_zoom_in", "sound_sfx": "impact_soft",
                "key_terms": ["客观实勘", "有效利用率", "开闸放水", "测距仪卡路宽"],
                "visual_intent": "现场手持红外测距仪卡路宽、测绘图纸与排灌水渠放水实测近景特写",
                "guide": "黄金3秒强钩子：标称面积有效利用率到底有多大？今天带测距仪动真格开闸放水，直击流转第一步空间底数"
            },
            {
                "seg": "空间与通达实测", "seconds": "3-18",
                "shot_type": "全景", "camera_fx": "slow_zoom_out", "sound_sfx": "whoosh_fast",
                "key_terms": ["机耕道宽度", "9.6米货车进场", "三相电直线距离", "高程差"],
                "visual_intent": "主路通达性大景，大货车出入路口、高低标高差与变压器立杆直线距离全貌",
                "guide": "客观呈现地理空间硬指标：实测机耕道能否进大货车交车掉头、主排水渠开闸实测水位、三相变压器距离与田块平整度"
            },
            {
                "seg": "生产要素与水土实情", "seconds": "18-35",
                "shot_type": "中景", "camera_fx": "pan_left", "sound_sfx": "click_sharp",
                "key_terms": ["有效耕作面积", "地下水位", "排灌标高", "土壤质地"],
                "visual_intent": "土壤取样捏土、排水渠标高刻度与田块分区实测",
                "guide": "拆解生产要素实情：地下水位深度、雨季防倒灌落差、土壤黏重透气性，不掩饰低洼或修整工程量"
            },
            {
                "seg": "客观争议探析", "seconds": "35-47",
                "shot_type": "中景", "camera_fx": "pan_right", "sound_sfx": "swoosh_up",
                "key_terms": ["原老板 vs 老农", "雨季积水", "工程改造量", "客观还原"],
                "visual_intent": "地块边角洼地或水闸接驳口，真实施工改造成本核验",
                "guide": "抛出客观争议引发讨论：老农说雨季必淹，原老板说花几万能改好，实测水渠落差到底需要多少土石方？让同行在评论区算账"
            },
            {
                "seg": "行动引导", "seconds": "47-55",
                "shot_type": "特写", "camera_fx": "slow_zoom_out", "sound_sfx": "impact_soft",
                "key_terms": ["实勘备忘表", "截屏保存", "逐项核对", "理性看地"],
                "visual_intent": "《地块现场空间参数与实勘核实表》清单展示与芋灵辉实勘服务标志",
                "guide": "高分享欲合规收口：这套《地块现场空间参数与实勘核实表》建议截屏保存，下次实勘逐项核验；⚠️严禁站外导流"
            },
        ],
    },
    {
        "id": "real_asset_stage_2_infrastructure_cost",
        "stage": 2,
        "stage_key": "infrastructure_cost",
        "name": "真实资源·隐性成本与基建核算",
        "structure": [
            {
                "seg": "钩子", "seconds": "0-3",
                "shot_type": "特写", "camera_fx": "slow_zoom_in", "sound_sfx": "impact_soft",
                "key_terms": ["隐性成本", "开工硬账", "租金便宜", "基建防坑"],
                "visual_intent": "生锈大棚骨架、荒草杂灌或淤积水渠特写，算账警告",
                "guide": "黄金3秒强钩子：别看一亩租金便宜！进场先掏这3笔基建硬账，算不明白千万别签合同"
            },
            {
                "seg": "三大隐性工程拆解", "seconds": "3-20",
                "shot_type": "全景", "camera_fx": "slow_zoom_out", "sound_sfx": "whoosh_fast",
                "key_terms": ["清淤整地", "钢管防锈除锈", "变压器增容", "管网铺设"],
                "visual_intent": "挖掘机清淤作业、大棚立柱锈蚀程度对比与电力管网铺设现状",
                "guide": "硬核拆解隐形账本：清淤土石方量、旧大棚钢构除锈翻新与换膜成本、变压器增容入户造价及主管网接驳费"
            },
            {
                "seg": "前期工程亩均精算", "seconds": "20-38",
                "shot_type": "中景", "camera_fx": "pan_left", "sound_sfx": "click_sharp",
                "key_terms": ["前期亩均投入", "平米改造成本", "折旧摊销", "开工预算"],
                "visual_intent": "工程造价核算表格、施工材料基准单价与开工清册",
                "guide": "算清真金白银：结合地块现状核算开工首期亩均工程造价与摊销周期，讲清轻改造 vs 重基建的预算分水岭"
            },
            {
                "seg": "投入争议探析", "seconds": "38-48",
                "shot_type": "中景", "camera_fx": "pan_right", "sound_sfx": "swoosh_up",
                "key_terms": ["基建花8万值不值", "资产还是成本", "大户算账", "评论区交流"],
                "visual_intent": "施工翻新对比图或基建投资决算清单",
                "guide": "抛出行业争议：花几万块彻底清淤整地到底算固定资产还是打水漂？引发种植同行在评论区算账对战"
            },
            {
                "seg": "行动引导", "seconds": "48-55",
                "shot_type": "特写", "camera_fx": "slow_zoom_out", "sound_sfx": "impact_soft",
                "key_terms": ["隐性成本清册", "合伙人看地", "对照验单", "理性投资"],
                "visual_intent": "《土地接手隐性成本测算清册》界面展示与服务承诺",
                "guide": "高分享欲合规收口：已整理《土地接手隐性成本测算清册》，转发给合伙人看地前务必对照核算；⚠️严禁站外导流"
            },
        ],
    },
    {
        "id": "real_asset_stage_3_business_roi",
        "stage": 3,
        "stage_key": "business_roi",
        "name": "真实资源·经营算盘与投资回收",
        "structure": [
            {
                "seg": "钩子", "seconds": "0-3",
                "shot_type": "特写", "camera_fx": "slow_zoom_in", "sound_sfx": "impact_soft",
                "key_terms": ["经营算盘", "3年回本", "投资平衡线", "盈利临界点"],
                "visual_intent": "财务精算表白板、计算器敲击与成熟作物产出特写",
                "guide": "黄金3秒强钩子：接手这片地到底能不能赚钱？白纸黑字拆开3年投资回报平衡线！"
            },
            {
                "seg": "适种模型与产值测算", "seconds": "3-20",
                "shot_type": "全景", "camera_fx": "pan_left", "sound_sfx": "whoosh_fast",
                "key_terms": ["适种品种", "露地 vs 大棚", "亩均产值", "高附加值作物"],
                "visual_intent": "适种作物优质生长田块、产出采收与分级包装实景",
                "guide": "精算适种产值：依据土质气候推荐高附加值作物组合，拆解露地种植 vs 设施大棚的产值差异与上市时间差"
            },
            {
                "seg": "刚性支出与回收周期", "seconds": "20-38",
                "shot_type": "中景", "camera_fx": "pan_right", "sound_sfx": "click_sharp",
                "key_terms": ["人工工价", "农资水肥", "现金流回正", "敏感性分析"],
                "visual_intent": "采摘人工记工单、水肥采购成本票据与现金流平衡折线图",
                "guide": "算透支出与回本：扣除地租、季节工工价、农资水肥与损耗，测算净利润临界点，明确第几年现金流回正"
            },
            {
                "seg": "收益争议探析", "seconds": "38-48",
                "shot_type": "中景", "camera_fx": "slow_zoom_in", "sound_sfx": "swoosh_up",
                "key_terms": ["亩赚2500虚不虚", "行情下行跌停点", "抗风险临界"],
                "visual_intent": "价格波动行情图谱与农产品大宗走势对比",
                "guide": "抛出市场争议：一亩净利按2500算到底虚不虚？行情跌破多少就会亏本？引发各地老板在评论区对照自己账本"
            },
            {
                "seg": "行动引导", "seconds": "48-55",
                "shot_type": "特写", "camera_fx": "slow_zoom_out", "sound_sfx": "impact_soft",
                "key_terms": ["投资回报表", "现金流备忘", "合伙人把关", "同行研讨"],
                "visual_intent": "《经营算盘与现金流回报测算表》界面与分析工具",
                "guide": "高分享欲合规收口：全套《经营算盘与现金流回报测算表》已做成备忘，转发合伙人一起核算；⚠️严禁站外导流"
            },
        ],
    },
    {
        "id": "real_asset_stage_4_ai_future_planning",
        "stage": 4,
        "stage_key": "ai_future_planning",
        "name": "真实资源·未来规划与AI推演",
        "structure": [
            {
                "seg": "钩子", "seconds": "0-3",
                "shot_type": "特写", "camera_fx": "slow_zoom_in", "sound_sfx": "impact_soft",
                "key_terms": ["荒地改造", "AI 3D推演", "现代农庄", "3年后实景"],
                "visual_intent": "荒草土地与 AI 3D 渲染未来现代温室基地同角度画面震撼转场对比",
                "guide": "黄金3秒强钩子：荒地改造后到底长什么样？AI 3D 规划推演带你提前看3年后的现代农庄！"
            },
            {
                "seg": "AI三维概念推演", "seconds": "3-20",
                "shot_type": "全景", "camera_fx": "slow_zoom_out", "sound_sfx": "whoosh_fast",
                "key_terms": ["连栋温室布局", "水肥一体中心", "观光采摘动线", "航测标高输入"],
                "visual_intent": "基于真实地块航测标高生成的全景鸟瞰、智能连栋温室群与园区主干道",
                "guide": "视觉化呈现产业愿景：基于真实标高地形，AI 渲染现代化温室布局、智能化水肥中心、物流冷库与观光采摘动线"
            },
            {
                "seg": "分期实施与轻重路径", "seconds": "20-38",
                "shot_type": "中景", "camera_fx": "pan_left", "sound_sfx": "click_sharp",
                "key_terms": ["一期启动区", "滚动投入", "以耕养棚", "落地路径"],
                "visual_intent": "一期简易冷棚、二期连栋温室与三期配套加工区分期规划示意图",
                "guide": "输出可落地规划步骤：先做一期轻改造抢收当季，以耕养园滚动投资，避免开局重资产铺摊子导致资金链断裂"
            },
            {
                "seg": "规划争议探析", "seconds": "38-48",
                "shot_type": "中景", "camera_fx": "pan_right", "sound_sfx": "swoosh_up",
                "key_terms": ["高科技连栋棚 vs 简易冷棚", "一步到位还是试错", "老农论战"],
                "visual_intent": "高科技智能玻璃温室与传统冷棚并列对比图示",
                "guide": "抛出规划争议：高标准设施农业到底是一步到位上智能大棚，还是先建简易棚试错？两派农人在评论区激烈碰撞"
            },
            {
                "seg": "行动引导", "seconds": "48-55",
                "shot_type": "特写", "camera_fx": "slow_zoom_out", "sound_sfx": "impact_soft",
                "key_terms": ["规划图沉淀", "持续关注", "改造追踪", "免责声明"],
                "visual_intent": "地块改造跟踪档案与免责提示（画面为AI技术辅助推演）",
                "guide": "高分享欲合规收口：规划图与功能分区已沉淀入库，关注我持续跟踪地块改造成效；⚠️注：画面为AI模拟，严禁站外导流"
            },
        ],
    },
    {
        "id": "real_asset_stage_5_legal_compliance",
        "stage": 5,
        "stage_key": "legal_compliance",
        "name": "真实资源·法务红线与合同避坑",
        "structure": [
            {
                "seg": "钩子", "seconds": "0-3",
                "shot_type": "特写", "camera_fx": "slow_zoom_in", "sound_sfx": "impact_soft",
                "key_terms": ["流转合同", "免责红线", "20年打水漂", "违约清算"],
                "visual_intent": "土地流转合同文本、红头文件与严查非粮化界碑近景特写",
                "guide": "黄金3秒强钩子：流转土地最怕签错合同！这3条隐藏免责红线没写死，20年投资随时打水漂！"
            },
            {
                "seg": "红线核查与设施审批", "seconds": "3-20",
                "shot_type": "全景", "camera_fx": "slow_zoom_out", "sound_sfx": "whoosh_fast",
                "key_terms": ["非粮化红线", "永久基本农田", "设施农用地备案", "自然资源规划"],
                "visual_intent": "国土三调红线图层、乡镇设施农用地备案公示栏与确权签字单",
                "guide": "合规核查关键点：永久基本农田严禁非粮化非农化，建大棚看护房必须取得设施农用地三级合规备案，严防强拆处罚"
            },
            {
                "seg": "合同五大防坑条款", "seconds": "20-38",
                "shot_type": "中景", "camera_fx": "pan_left", "sound_sfx": "click_sharp",
                "key_terms": ["流转期限上限", "租金递增量化", "违约阻工清算", "征收补偿界定"],
                "visual_intent": "专业法务逐条划红线、手印印泥与标准合同示范文本",
                "guide": "拆解核心避坑条款：流转期限不可超剩余承包期、村民反悔阻工兜底清算、遇不可抗力免租期与地上附着物补偿权属界定"
            },
            {
                "seg": "法务争议探析", "seconds": "38-48",
                "shot_type": "中景", "camera_fx": "pan_right", "sound_sfx": "swoosh_up",
                "key_terms": ["村集体换届", "农户反悔私下违约", "维权成本", "律师探讨"],
                "visual_intent": "农村调解室或三资交易服务中心大门",
                "guide": "抛出法务争议：遇上村委换届或部分村民阻工闹事，合同没写这项兜底到底能不能维权？引发大户分享维权血泪史"
            },
            {
                "seg": "行动引导", "seconds": "48-55",
                "shot_type": "特写", "camera_fx": "slow_zoom_out", "sound_sfx": "impact_soft",
                "key_terms": ["避坑红线条款", "截屏保存", "签合同前必看", "合伙人转发"],
                "visual_intent": "《农村土地流转合同5大核心避坑红线条款》清册与合规服务",
                "guide": "高分享欲合规收口：建议截屏保存《农村土地流转合同5大核心避坑红线条款》，转给正准备签合同的朋友；⚠️严禁站外导流"
            },
        ],
    },
    {
        "id": "real_asset_stage_6_match_deal_channel",
        "stage": 6,
        "stage_key": "match_deal_channel",
        "name": "真实资源·撮合交割与决策通道",
        "structure": [
            {
                "seg": "钩子", "seconds": "0-3",
                "shot_type": "特写", "camera_fx": "slow_zoom_in", "sound_sfx": "impact_soft",
                "key_terms": ["资产编号", "实勘封板", "交割清册", "预约实勘带看"],
                "visual_intent": "带地块编号的封存档案袋、盖章实勘报告与现场实测核验卡片",
                "guide": "黄金3秒强钩子：资产编号全套客观实勘档案已封板！本周末开放实地踏勘与现场核实验资通道！"
            },
            {
                "seg": "全套交割清册公示", "seconds": "3-20",
                "shot_type": "全景", "camera_fx": "slow_zoom_out", "sound_sfx": "whoosh_fast",
                "key_terms": ["水电路交接单", "权属确权底单", "地上附着物清册", "资产评估"],
                "visual_intent": "标准化交割清单表格、水表电表读数封签与确权面积测绘底图",
                "guide": "客观公示交割标准化清单：水表电表交接底数、地上附着物清册、三级备案凭证原件、无纠纷承诺书"
            },
            {
                "seg": "交割保障与资金监管", "seconds": "20-38",
                "shot_type": "中景", "camera_fx": "pan_left", "sound_sfx": "click_sharp",
                "key_terms": ["资金安全监管", "居间履约担保", "分期支付", "公证鉴证"],
                "visual_intent": "规范交易流程图示、第三方监管账户与签约鉴证室现场",
                "guide": "标准化交易闭环：阐述资金安全监管流程、分期拨付履约节点、乡镇经管站鉴证与全程法律顾问护航"
            },
            {
                "seg": "交割争议探析", "seconds": "38-48",
                "shot_type": "中景", "camera_fx": "pan_right", "sound_sfx": "swoosh_up",
                "key_terms": ["押金套牢", "押一付一 vs 年付", "大户血泪", "交易保障"],
                "visual_intent": "流转保证金收据与履约担保签约印章",
                "guide": "抛出交易争议：大面积流转为什么要设置资金监管？大户在评论区分享因轻信私人转账被押金套牢的惨痛经历"
            },
            {
                "seg": "行动引导", "seconds": "48-55",
                "shot_type": "特写", "camera_fx": "slow_zoom_out", "sound_sfx": "impact_soft",
                "key_terms": ["主页留言编号", "预约线下带看", "客观档案全套", "合规指引"],
                "visual_intent": "芋灵辉现场带看预约卡片与服务指引",
                "guide": "高分享欲合规收口：关注我，在主页或评论区留言地块编号，获取本期客观实勘档案清册并预约线下陪同带看；⚠️严禁站外导流"
            },
        ],
    },
]

# ── AI 素材四维驱动矩阵模板 (AI Synthetic 4-Dimensional Matrix) ──
AI_SERIES_TEMPLATES = [
    {
        "id": "ai_series_industrial_features",
        "dimension_key": "industrial_features",
        "name": "AI素材·产业特点与智能装备",
        "structure": [
            {
                "seg": "钩子", "seconds": "0-3",
                "shot_type": "特写", "camera_fx": "slow_zoom_in", "sound_sfx": "impact_soft",
                "key_terms": ["颠覆认知", "智能农机", "算盘怎么打", "高科技农业"],
                "visual_intent": "无土栽培高架草莓、自动化植保无人机旋翼特写或智能连栋温室控制屏",
                "guide": "黄金3秒强钩子：回乡搞农业不种土里，把作物种在空气里，真能一年多赚3倍吗？今天算透工业化农业底账！"
            },
            {
                "seg": "产业解构与技术原理", "seconds": "3-20",
                "shot_type": "全景", "camera_fx": "slow_zoom_out", "sound_sfx": "whoosh_fast",
                "key_terms": ["立体空间利用", "水肥一体循环", "飞防日作业量", "标准化生产"],
                "visual_intent": "现代设施农业工厂全景，智能化灌溉管网与高效机械化作业",
                "guide": "产业特点深度剖析：从靠天吃饭转向标准化工业流水线，阐述无土立体空间倍增、无人机高效飞防或温室选型参数"
            },
            {
                "seg": "造价精算与折旧平衡", "seconds": "20-38",
                "shot_type": "中景", "camera_fx": "pan_left", "sound_sfx": "click_sharp",
                "key_terms": ["平米基建投入", "人工节约率", "设备折旧率", "回本周期"],
                "visual_intent": "设备采购造价清单、电费能耗损耗表与亩均产值提升对比柱状图",
                "guide": "算清真金白银：拆解设备平米造价、年折旧率、人工节省与采摘周期延长带来的增量收益，客观指出初期资金门槛"
            },
            {
                "seg": "行业争议论战", "seconds": "38-48",
                "shot_type": "中景", "camera_fx": "pan_right", "sound_sfx": "swoosh_up",
                "key_terms": ["普通农人玩得起吗", "高科技噱头 vs 实效", "折旧吃利润"],
                "visual_intent": "传统种植大户与现代农业设备操作员同屏探讨",
                "guide": "抛出行业争议：建高科技设施每亩投资大几万，普通种植户到底玩不玩得起？折旧会不会吃掉净利？引发评论区论战"
            },
            {
                "seg": "行动引导", "seconds": "48-55",
                "shot_type": "特写", "camera_fx": "slow_zoom_out", "sound_sfx": "impact_soft",
                "key_terms": ["装备测算清单", "截屏保存", "合伙人研判", "免责声明"],
                "visual_intent": "《设施装备基建造价与能耗测算清单》与免责提示（画面为AI技术模拟）",
                "guide": "高分享欲合规收口：整理了《设施装备基建造价与能耗测算清单》，建议截屏保存备用；⚠️注：画面为AI模拟，严禁站外导流"
            },
        ],
    },
    {
        "id": "ai_series_seasonal_phenology",
        "dimension_key": "seasonal_phenology",
        "name": "AI素材·季节农时与物候防灾",
        "structure": [
            {
                "seg": "钩子", "seconds": "0-3",
                "shot_type": "特写", "camera_fx": "slow_zoom_in", "sound_sfx": "impact_soft",
                "key_terms": ["农时黄金期", "极端气候预警", "白干三年", "防灾避坑"],
                "visual_intent": "暴雨漫堤积水、深冬寒潮冰雪覆盖或春耕翻土开工特写，紧迫感拉满",
                "guide": "黄金3秒强钩子：暴雨一来大棚成鱼塘/寒潮一夜冻死整棚苗！不懂这个防灾关键参数，一场气候让你白干三年！"
            },
            {
                "seg": "当季物候挑战剖析", "seconds": "3-20",
                "shot_type": "全景", "camera_fx": "slow_zoom_out", "sound_sfx": "whoosh_fast",
                "key_terms": ["降雨积水落差", "返盐烧根", "低温冰晶", "机收减损率"],
                "visual_intent": "季节更替农田全貌，大棚内湿度计报警、水渠标高与作物根系受损表现",
                "guide": "剖析当季物候规律：春耕生粪烧根、夏汛大棚积水烂根、秋粮机收跑粮跑籽、冬棚多层覆盖保暖失控机理"
            },
            {
                "seg": "科学防灾工程实操", "seconds": "20-38",
                "shot_type": "中景", "camera_fx": "pan_left", "sound_sfx": "click_sharp",
                "key_terms": ["30公分落差外环沟", "测土配方底肥", "蓄热保温被", "急救五步法"],
                "visual_intent": "农田外环防汛深沟挖掘、抽水泵通电试转与保温被铺设实操分解",
                "guide": "输出硬核可落地防灾参数：主排灌渠必须低于棚内30公分、强排泵机提前通电、发酵有机肥深翻25公分、灾后喷药补救"
            },
            {
                "seg": "物候防灾争议探析", "seconds": "38-48",
                "shot_type": "中景", "camera_fx": "pan_right", "sound_sfx": "swoosh_up",
                "key_terms": ["土夯墙 vs 砖混墙", "挖深沟防塌土", "电热风炮性价比"],
                "visual_intent": "防汛排水沟抗冲刷对比或电热加温账单核算",
                "guide": "抛出南北方经验争议：外环沟挖多深才不塌土？电热风炮 vs 蓄热保温被到底哪种划算？全国大户在评论区论战"
            },
            {
                "seg": "行动引导", "seconds": "48-55",
                "shot_type": "特写", "camera_fx": "slow_zoom_out", "sound_sfx": "impact_soft",
                "key_terms": ["防灾自救清单", "转发守棚人", "同行提醒", "免责声明"],
                "visual_intent": "《农时物候防灾自救清单》清册展示与免责声明（画面为AI技术演示）",
                "guide": "高分享欲合规收口：转发给正在守大棚的合伙人，《农时防灾自救清单》建议收藏备用；⚠️注：画面为AI模拟，严禁站外导流"
            },
        ],
    },
    {
        "id": "ai_series_policy_timeliness",
        "dimension_key": "policy_timeliness",
        "name": "AI素材·政策法规与补贴实操",
        "structure": [
            {
                "seg": "钩子", "seconds": "0-3",
                "shot_type": "特写", "camera_fx": "slow_zoom_in", "sound_sfx": "impact_soft",
                "key_terms": ["红头文件", "限期强拆", "补贴通不过", "合规红线"],
                "visual_intent": "红头公文政策标题、永久基本农田保护界牌与违规施工红叉警示",
                "guide": "黄金3秒强钩子：投资百万建的大棚被勒令限期强拆/国家上千元补贴你的合作社总通不过？只因踩了这道政策红线！"
            },
            {
                "seg": "政策红线与补贴要点", "seconds": "3-20",
                "shot_type": "全景", "camera_fx": "slow_zoom_out", "sound_sfx": "whoosh_fast",
                "key_terms": ["防止非粮化", "耕地非农化", "高标准农田", "农机自主购机"],
                "visual_intent": "高标准农田平整田块、机耕硬化路与农业部门官方验收现场",
                "guide": "政策核心条目化解读：永久基本农田绝对禁止挖塘建房种树、高标准农田四统一支持方向、农机购置自主购机定额补贴"
            },
            {
                "seg": "申报实操与准入门槛", "seconds": "20-38",
                "shot_type": "中景", "camera_fx": "pan_left", "sound_sfx": "click_sharp",
                "key_terms": ["三调底图核查", "主体申报资质", "发票铭牌一致", "经管站鉴证"],
                "visual_intent": "手机农机补贴APP录入界面、铭牌拓印示范与设施农用地三级备案证明",
                "guide": "手把手避坑实操：拿坐标去自然资源所调取三调图层、发票与发动机铭牌三一致、杜绝代办中介包过陷阱、按图施工规范验收"
            },
            {
                "seg": "政策利益争议探析", "seconds": "38-48",
                "shot_type": "中景", "camera_fx": "pan_right", "sound_sfx": "swoosh_up",
                "key_terms": ["补贴补给谁", "一般耕地能不能建棚", "先购后补涨价"],
                "visual_intent": "村集体公示栏补贴发放到户清单与大户探讨图景",
                "guide": "抛出政策执行争议：高标准农田补贴到底归承包户还是原村集体？一般耕地建温室审批难不难？评论区法务与农户各抒己见"
            },
            {
                "seg": "行动引导", "seconds": "48-55",
                "shot_type": "特写", "camera_fx": "slow_zoom_out", "sound_sfx": "impact_soft",
                "key_terms": ["政策自查清单", "以官方通知为准", "合伙人转发", "免责声明"],
                "visual_intent": "《农业政策申报与合规避坑排查清单》展示与以属地官方为准提示",
                "guide": "高分享欲合规收口：建议截屏保存《合规申报自查清单》，动工前对照查清，具体以当地农业农村局文件为准；⚠️严禁站外导流"
            },
        ],
    },
    {
        "id": "ai_series_customer_concerns",
        "dimension_key": "customer_concerns",
        "name": "AI素材·客户关切与经营避坑",
        "structure": [
            {
                "seg": "钩子", "seconds": "0-3",
                "shot_type": "特写", "camera_fx": "slow_zoom_in", "sound_sfx": "impact_soft",
                "key_terms": ["包地亏损大实话", "大棚偷工减料", "合同暗坑", "地租收不回"],
                "visual_intent": "老包地大户无奈背影、游标卡尺测出极薄钢管壁厚与合同霸王条款特写",
                "guide": "黄金3秒强钩子：老包地大户说出大实话：租金从1200降到300为什么大家还是不敢包地？钢管差0.5毫米一场大风吹塌20万！"
            },
            {
                "seg": "行业内幕与深水隐患", "seconds": "3-20",
                "shot_type": "全景", "camera_fx": "slow_zoom_out", "sound_sfx": "whoosh_fast",
                "key_terms": ["地租只占20%", "冷镀锌三年锈塌", "村民反悔涨租", "人工水肥失控"],
                "visual_intent": "断裂生锈大棚拱架、荒废杂草田间与工人工资条结算单实拍",
                "guide": "直面客户最深关切：地租只是冰山一角，人工、农资和极端天气才是巨额消耗；大棚报价低全靠减薄管材；合同无违约清算吃哑巴亏"
            },
            {
                "seg": "老法师硬核防坑法则", "seconds": "20-38",
                "shot_type": "中景", "camera_fx": "pan_left", "sound_sfx": "click_sharp",
                "key_terms": ["卡尺量立柱壁厚", "先小面积试种", "锁定违约清算", "70%保本红线"],
                "visual_intent": "卡尺规范验货卡位、农业标准流转合同文本与销售保底协议签署",
                "guide": "输出可操作避坑口诀：骨架必须认准国标热镀锌游标卡尺验货、合同必须约定村民阻工赔偿标准与不可抗力免租期、保本线打在均价70%"
            },
            {
                "seg": "客户痛点争议论战", "seconds": "38-48",
                "shot_type": "中景", "camera_fx": "pan_right", "sound_sfx": "swoosh_up",
                "key_terms": ["怪天灾还是管理人力", "30元平米大棚能不能用", "评论区吐槽"],
                "visual_intent": "种植老板与工程施工队同坐茶桌对质论战",
                "guide": "抛出行业深水争议：包地亏损到底怪天灾还是管理失控？30元一平的冷棚到底能不能用？全国大户在评论区开启倒苦水大赛"
            },
            {
                "seg": "行动引导", "seconds": "48-55",
                "shot_type": "特写", "camera_fx": "slow_zoom_out", "sound_sfx": "impact_soft",
                "key_terms": ["前置避坑五问", "截屏自查", "转发合伙人", "免责声明"],
                "visual_intent": "《农业承包投资前置五问避坑备忘》展示与理性经营指引",
                "guide": "高分享欲合规收口：转发给正在筹备包地搞农业的朋友，《农业承包投资前置五问清单》建议冷静看一遍；⚠️严禁站外导流"
            },
        ],
    },
]

KIND_TEMPLATES = {
    "real_resource": RESOURCE_TEMPLATES,
    "knowledge": KNOWLEDGE_TEMPLATES,
    "hotspot": HOTSPOT_TEMPLATES,
    "real_asset_series": REAL_ASSET_SERIES_TEMPLATES,
    "ai_topic_series": AI_SERIES_TEMPLATES,
}


def get_templates(kind):
    """按内容类型返回可用模板列表。未知类型回退到热点二创模板。"""
    return KIND_TEMPLATES.get(kind, HOTSPOT_TEMPLATES)


def get_real_asset_stage_template(stage: int = 1):
    """获取真实资源六维深度透视对应阶段的模板（stage: 1~6）"""
    idx = max(1, min(6, int(stage))) - 1
    return REAL_ASSET_SERIES_TEMPLATES[idx]


def get_ai_dimension_template(dimension_key: str = "industrial_features"):
    """获取AI素材四维驱动矩阵对应维度的模板"""
    for tpl in AI_SERIES_TEMPLATES:
        if tpl.get("dimension_key") == dimension_key:
            return tpl
    return AI_SERIES_TEMPLATES[0]


def pick_template(kind, index=0):
    """按类型取一个模板；index 可用于轮换（如按当日序号）。支持阶段号或维度标识识别。"""
    # 如果指定的是真实资产阶段类型，支持按 index 取 stage
    if kind in ("real_asset_series", "real_asset"):
        stage = (index % 6) + 1 if isinstance(index, int) else 1
        return get_real_asset_stage_template(stage)
    if kind in ("ai_topic_series", "ai_topic", "ai_synthetic"):
        if isinstance(index, str) and index in ("industrial_features", "seasonal_phenology", "policy_timeliness", "customer_concerns"):
            return get_ai_dimension_template(index)
        dim_keys = ["industrial_features", "seasonal_phenology", "policy_timeliness", "customer_concerns"]
        idx_int = index if isinstance(index, int) else 0
        dim_key = dim_keys[idx_int % len(dim_keys)]
        return get_ai_dimension_template(dim_key)

    templates = get_templates(kind)
    if not templates:
        return None
    return templates[index % len(templates)]


def render_template_brief(template):
    """把模板结构渲染成给 LLM 的简明分段说明。"""
    if not template:
        return ""
    lines = [f"叙事结构模板「{template['name']}」，请严格按以下分段组织口播与分镜："]
    for i, seg in enumerate(template.get("structure", []), 1):
        camera = seg.get("camera_fx", "slow_zoom_in")
        shot = seg.get("shot_type", "中景")
        lines.append(f"  {i}. [{seg['seg']}]（{seg['seconds']}秒 | 景别:{shot} | 运镜:{camera}）：{seg['guide']}")
    # 站外导流红线：每次模板都提醒 LLM，避免生成被平台限流的表达
    lines.append(f"\n【平台合规红线】{CTA_FORBIDDEN_HINT}")
    lines.append(f"\n【客观真实性与权威出处红线】{TRACEABILITY_REQUIREMENT_HINT}")
    return "\n".join(lines)


def get_storyboard_scenes_from_template(template):
    """获取模板对应的分镜骨架配置列表。"""
    if not template:
        return []
    return template.get("structure", [])

