"""平台文案合规治理与防违规红线安全拦截器。

针对抖音、微信视频号算法与监管规范，实施严格的短视频文案、口播、标题合规筛查与话语转换自愈：
1. 违规导流与站外/私域/小程序引导（严打口播或文案中出现“小程序/搜一搜/私信领/加微/私信/私聊”等诱导，自动转换合规表达）
2. 绝对承诺与违规收益词（包赚、暴利、人人可领、稳赚不赔、躺赢、必定获批等）
3. 伪造公文与权威借势（国家下发、红头特批、内部文件等冒用或夸大用语）
4. 广告法极限词（最强、第一、顶级、首屈一指、神级、100%保证等）
5. 农资/农药违规功效词（彻底根治、一喷就灵、特效神药、包治百病等）
6. 诱导互动与强迫动作（关注我、转发给、点赞必中、必须收藏等）
7. 虚假营销与恐吓噱头（出大事了、惨遭封杀、绝密内幕、再不看就删等）
"""

import re
from typing import Dict, List, Tuple, Any

class OpsError(Exception):
    pass

# ═══════════════════════════════════════════════════════════
# 一、违规词库分类与严苛拦截规则（用于安全扫描）
# ═══════════════════════════════════════════════════════════
PROHIBITED_PATTERNS = [
    # 1. 违规引流 / 站外导流 / 私域引导 / 私信截流（平台严厉打击的降权红线！）
    (
        re.compile(
            r"小程序|微信搜|搜一搜|公众号|加[微vV]|微信|私聊|私信|后台回复|发消息|电话|手机号|联系方式|点击主页|看主页|主页链接|点击下方|扫码|进群|社群|粉丝群|领方案|领资料|领报告|领图纸",
            re.I,
        ),
        "站外导流/私域诱导/提及小程序与私信（违反平台生态治理规范，极易导致限流或封禁）",
    ),
    # 2. 强迫关注 / 诱导互动（平台明确打击的机器化/强迫式口播）
    (
        re.compile(
            r"关注我|关注芋灵辉|关注少踩坑|点赞关注|必须收藏|赶紧点赞|赶紧转发|转发给身边|不转就亏",
            re.I,
        ),
        "口播诱导关注/点赞/转发（平台算法判定为低质强迫互动，应自然收口或仅留业务探讨）",
    ),
    # 3. 收益承诺 / 夸大商业前景
    (
        re.compile(
            r"稳赚不赔|包赚|暴利|必定盈利|年入百万|躺赚|无风险|包收|保证回本|保本保收益|现金奶牛|发家致富",
            re.I,
        ),
        "承诺收益与绝对化盈利（违反广告法与平台金融防诈规范）",
    ),
    # 4. 伪造政策优惠 / 绝对化申领
    (
        re.compile(
            r"人人可领|人人有份|免费送|直接打钱到账|不领就亏|国家下发红头|内部批文|特批款项|包批|确保立项",
            re.I,
        ),
        "夸大或误导性政策补贴宣传（违反时政/政策类内容真实性规则）",
    ),
    # 5. 广告法绝对化极限词（注意排除“第一步、第一项、第一次、第一点”等顺序结构词）
    (
        re.compile(
            r"最强|行业第一|天下第一|顶级|首屈一指|神级|全网最|绝对保真|100%保证|最专业|最高端|世界级",
            re.I,
        ),
        "广告法极限词（极高、最佳、第一等夸大修饰）",
    ),
    # 6. 农资/农药夸大药效
    (
        re.compile(
            r"彻底根治|绝不复发|特效神药|一喷就灵|一针见效|包治百病|药到病除",
            re.I,
        ),
        "违规夸大农药/化肥功效宣传（农业农村部农业生产资料广告审查红线）",
    ),
    # 7. 恐吓性/低俗震惊体标题与噱头
    (
        re.compile(
            r"出大事了|天塌了|惨遭|绝密|惊天内幕|快删|再不看就没了|挖坑|暴雷",
            re.I,
        ),
        "低俗营销与制造恐慌的标题党噱头（违反平台生态治理良好风尚标准）",
    ),
]


# ═══════════════════════════════════════════════════════════
# 二、文案话语转换规则库（平滑替换违规词为平台推荐的合规互动语言）
# ═══════════════════════════════════════════════════════════
# 针对短视频“私信引导”等违规表达，自动转换为促进评论区活跃度的高权重合规话术
SCRIPT_TRANSFORMATION_RULES: List[Tuple[re.Pattern, str, str]] = [
    # 1. 复杂复合私信短语优先转换
    (re.compile(r"点赞收藏或私信留下地区[，,]\s*帮你实名对接[！!]?", re.I), "点赞收藏并在评论区说说你的地区，帮你核验对接！", "优化私信对接为评论区合规互动"),
    (re.compile(r"私信留下地区[和与、]?所需面积", re.I), "在评论区说说地区和所需面积", "转为评论区留资表达"),
    (re.compile(r"私信供或求[、和与]?地区和数量", re.I), "在评论区留下供求类型、地区和数量", "转为评论区留资表达"),
    (re.compile(r"私信留下地区", re.I), "在评论区说说你的地区", "私信留地区转评论区"),
    (re.compile(r"私信留下需求", re.I), "在评论区留言你的具体需求", "私信留需求转评论区"),
    (re.compile(r"需要对接的朋友可以私信芋灵辉", re.I), "需要了解详情的朋友可以在评论区留言交流", "私信自称转评论区交流"),
    (re.compile(r"可以私信芋灵辉", re.I), "可以在评论区留言交流", "私信自称转评论区交流"),
    (re.compile(r"感兴趣的朋友欢迎私信咨询", re.I), "感兴趣的朋友欢迎在评论区交流讨论", "私信咨询转评论区交流"),
    (re.compile(r"感兴趣朋友欢迎私信咨询", re.I), "感兴趣的朋友欢迎在评论区交流讨论", "私信咨询转评论区交流"),
    (re.compile(r"价格私信详谈", re.I), "价格与具体细节评论区交流", "私信谈价转评论区交流"),
    (re.compile(r"转让费私信详谈", re.I), "转让费与细节在评论区讨论", "私信转让转评论区讨论"),
    (re.compile(r"费用私聊", re.I), "具体细节评论区沟通", "私聊转评论区沟通"),
    (re.compile(r"具体怎么搞[，,]私信聊", re.I), "具体怎么搞，大家在评论区说说看", "私信收尾转评论区互动"),
    (re.compile(r"私信详谈", re.I), "留言交流", "私信详谈转留言交流"),
    (re.compile(r"私信咨询", re.I), "评论区交流探讨", "私信咨询转评论区"),
    (re.compile(r"私信领(取)?(方案|资料|报告|图纸)?", re.I), "在评论区交流核实细节", "私信领资料转评论区交流"),
    (re.compile(r"私信发你", re.I), "在评论区交流", "私信发你转评论区"),
    (re.compile(r"私信我", re.I), "在评论区交流", "私信我转评论区"),
    (re.compile(r"可以私信", re.I), "可以在评论区留言", "可以私信转评论区"),
    (re.compile(r"欢迎私信", re.I), "欢迎在评论区留言", "欢迎私信转评论区"),
    (re.compile(r"后台私信", re.I), "评论区留言", "后台私信转评论区"),
    (re.compile(r"发私信", re.I), "在下方留言", "发私信转留言"),
    (re.compile(r"私聊", re.I), "交流探讨", "私聊转交流"),
    (re.compile(r"私信", re.I), "评论区交流", "独立私信转评论区交流"),

    # 2. 外部联系方式与引流清洗
    (re.compile(r"(?:想要|想拿)[^，。！？!?]*?(?:电话|联系)[^，。！？!?]*?(?:微信小程序|微信搜索|小程序)[^，。！？!?]*[！!]?", re.I), "想了解地块现场实勘与详细信息，欢迎在评论区留言交流！", "综合导流句式转评论区合规互动"),
    (re.compile(r"微信小程序[^\s，。！？!?、]*|微信搜索[^\s，。！？!?、]*小程序[^\s，。！？!?、]*|微信搜索|小程序", re.I), "公开核验平台", "小程序与微信引导转公开核验"),
    (re.compile(r"业主(?:直连)?电话|联系电话|电话联系", re.I), "详细信息", "电话转合规详细信息"),
    (re.compile(r"发[微vV]信|发我[微vV]信|加[微vV]信|加我[微vV]信|加[微vV]聊", re.I), "在评论区留言", "发微信加微信转评论区留言"),
    (re.compile(r"加[微vV](?![a-zA-Z0-9])", re.I), "关注交流", "加V转关注交流"),
    (re.compile(r"微信电话同号[:：]?\s*[\d\-+. ]+", re.I), "具体可在评论区交流", "电话微信号脱敏"),
    (re.compile(r"留(下)?联系方式", re.I), "在评论区说说你的情况", "留联系方式转评论区"),
    (re.compile(r"拨打电话|打电话咨询|致电咨询", re.I), "在评论区留言沟通", "电话咨询转留言沟通"),
    (re.compile(r"点进(咱们)?小程序|进小程序", re.I), "查阅公开核验数据", "小程序导流转公开数据"),
    (re.compile(r"微信搜一搜|搜一搜", re.I), "查阅公开资料", "搜一搜转公开资料"),
    (re.compile(r"看主页链接|点击主页|主页有惊喜", re.I), "持续关注我们", "主页引流平滑"),

    # 3. 强迫互动与机器感降级
    (re.compile(r"赶紧点赞[，,]?\s*赶紧转发", re.I), "建议点赞收藏", "强迫互动转温和建议"),
    (re.compile(r"必须收藏|赶紧收藏", re.I), "建议先收藏备用", "强迫收藏转建议"),
    (re.compile(r"不转就亏|不看就亏", re.I), "多了解不踩坑", "恐吓话术转客观科普"),
    (re.compile(r"关注芋灵辉(?:农业信息|农业|三农)?[，,]?\s*少踩坑", re.I), "了解真实农业信息，少走弯路", "关注自称平滑"),
    (re.compile(r"关注芋灵辉(?:农业信息|农业|三农)?[，,]?\s*", re.I), "了解真实农业信息，", "关注自称合规平滑"),
    (re.compile(r"关注芋灵辉", re.I), "了解真实农业信息", "关注自称合规平滑"),
    (re.compile(r"关注我[，,]?\s*", re.I), "多了解三农动态，", "强迫关注转客观建议"),
    (re.compile(r"点赞关注", re.I), "交流探讨", "互动词平滑"),

    # 4. 夸大承诺与神化词平滑
    (re.compile(r"稳赚不赔|包赚不赔", re.I), "测算成本周期", "收益承诺转测算"),
    (re.compile(r"包赚|躺赚|暴利", re.I), "合理测算收益", "绝对化词转理性经营"),
    (re.compile(r"人人可领|人人有份", re.I), "符合条件的主体可申领", "政策绝对化平滑"),
    (re.compile(r"直接打钱到账", re.I), "按正规申报流程发放", "资金承诺平滑"),
    (re.compile(r"彻底根治|绝不复发", re.I), "有效防控", "药效夸大平滑"),
    (re.compile(r"一喷就灵|包治百病|药到病除", re.I), "针对性科学防治", "神药神效平滑"),
    (re.compile(r"出大事了|天塌了", re.I), "提醒大家特别留意", "震惊体转理性提醒"),
]


def sanitize_script_text(text: str) -> Tuple[str, List[Dict[str, str]]]:
    """
    文案话语转换与智能自愈引擎：
    对口播、标题、文案正文进行多维度扫描，自动将违规词（特别是“私信/私聊/导流”）
    平滑转换为符合短视频平台推荐的评论区正向互动表达。
    返回: (cleaned_text, transformations)
    """
    if not text or not isinstance(text, str):
        return text, []

    cleaned = text
    transformations = []

    for pattern, replacement, desc in SCRIPT_TRANSFORMATION_RULES:
        if pattern.search(cleaned):
            # 记录匹配到的具体内容
            matched = list(set(pattern.findall(cleaned)))
            cleaned = pattern.sub(replacement, cleaned)
            transformations.append({
                "description": desc,
                "replacement": replacement,
                "matched": [str(m) if isinstance(m, str) else "".join(m) for m in matched],
            })

    return cleaned, transformations


def check_script_compliance(title: str, text: str, raise_error: bool = True) -> Dict[str, Any]:
    """
    对脚本标题与逐句旁白进行严格合规扫描（纯检查，不改动）。
    返回: {'passed': bool, 'violations': list}
    """
    full_content = f"{title or ''}\n{text or ''}"
    violations = []

    for pattern, reason in PROHIBITED_PATTERNS:
        matches = pattern.findall(full_content)
        if matches:
            unique_matches = list(set(matches))
            violations.append({"reason": reason, "matched_words": unique_matches})

    passed = len(violations) == 0
    if not passed and raise_error:
        details = "；".join(
            [f"{v['reason']}: [{', '.join(v['matched_words'])}]" for v in violations]
        )
        raise OpsError(f"文案触发平台合规红线，已终止出片：{details}")

    return {"passed": passed, "violations": violations}


def check_and_sanitize_script(
    title: str, text: str, auto_fix: bool = True, raise_error: bool = False
) -> Dict[str, Any]:
    """
    【推荐使用】文案合规审核与话语转换统一闭环接口：
    1. 自动执行话语转换（将‘私信’等敏感词降级为合规表达）
    2. 对转换后的文本进行严格扫描
    3. 返回完整质检与修复状态
    """
    clean_title, title_trans = sanitize_script_text(title) if auto_fix else (title, [])
    clean_text, text_trans = sanitize_script_text(text) if auto_fix else (text, [])
    all_trans = title_trans + text_trans

    # 扫描净化后的文案
    scan_res = check_script_compliance(clean_title, clean_text, raise_error=False)
    passed = scan_res["passed"]
    violations = scan_res["violations"]

    if not passed and raise_error:
        details = "；".join(
            [f"{v['reason']}: [{', '.join(v['matched_words'])}]" for v in violations]
        )
        raise OpsError(f"文案经自动转换后仍触发平台合规红线：{details}")

    try:
        import service_plane
        service_plane.note_case(
            "script",
            f"{clean_title}\n{clean_text}",
            "pass" if passed else "block",
            subject=(clean_title or "")[:80],
        )
    except Exception:
        pass

    return {
        "passed": passed,
        "clean_title": clean_title,
        "clean_text": clean_text,
        "transformations": all_trans,
        "violations": violations,
    }


def sanitize_prompt_for_compliance(prompt_text: str) -> str:
    """
    自动过滤与降级提示词中的潜在违规词，防止生成具有诱导性或夸大性的脚本。
    在输入大模型前强行植入合规互动纪律，并深度挂载抓取的最新平台推荐与治理规范。
    """
    if not prompt_text or not isinstance(prompt_text, str):
        return prompt_text

    # 1. 动态挂载最新平台推流与治理机制提示
    try:
        from push_mechanism_integration import get_push_mechanism_compliance_notes
        notes = get_push_mechanism_compliance_notes()
        if notes:
            dynamic_notes = "\n【平台最新治理红线提示】：" + "；".join(notes[:4])
            if "【平台最新治理红线提示】" not in prompt_text:
                prompt_text = prompt_text + dynamic_notes
    except Exception:
        pass

    cleaned, _ = sanitize_script_text(prompt_text)

    # 针对性替换提示词里的常见指令
    specific_replacements = {
        "稳赚不赔": "核算成本周期",
        "包赚": "测算收益",
        "人人可领": "符合条件的主体可按规定申领",
        "直接打钱到账": "按申报流程经核实后发放",
        "最强": "优质",
        "第一": "代表性",
        "出大事了": "需要特别留意",
        "彻底根治": "有效防控",
        "关注我": "共同探讨",
        "私信我": "在评论区交流",
        "私信详谈": "评论区交流",
        "加微信": "在评论区交流探讨",
        "小程序": "完整公开底单",
        "搜一搜": "查阅公开资料",
        "领图纸": "核实规划",
        "现金奶牛": "持续经营",
    }
    for bad, good in specific_replacements.items():
        cleaned = cleaned.replace(bad, good)

    # 确保提示词附带不可动摇的平台导流合规要求
    compliance_rule_suffix = (
        "\n\n【平台文案合规铁律（强制执行）】：\n"
        "1. 严禁口播或文案出现“私信”、“私聊”、“加V”、“微信”、“电话”或引导站外留资！\n"
        "2. 结尾行动引导（CTA）一律使用正向合规表达：如“在评论区说说你的地区和看法”、“想核对细节的朋友欢迎在评论区交流”、“点赞收藏慢慢核对”等！\n"
    )
    if "平台文案合规铁律" not in cleaned:
        cleaned += compliance_rule_suffix

    return cleaned
