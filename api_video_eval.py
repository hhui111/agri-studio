import json
import logging
import os
import re
import time
from typing import Dict, Any, List

# 导入火山引擎 / 豆包模型的调用方法（这里假设基于现有的 api_ai_media_generation.py 或 api_intelligence.py 提供大模型能力）

logger = logging.getLogger(__name__)

# ==========================================
# 1. 账号画像与受众配置 (Account Profiles)
# ==========================================
ACCOUNT_PROFILES = {
    "1": {
        "name": "账号1",
        "douyin_demo": "31–50岁占69%，男性90%",
        "wechat_demo": "50岁以上63.23%，男性75.91%",
        "core_psychology": "怕信息不真实、怕合同吃亏、怕资源描述与现场不符",
        "content_direction": "资源核验、价格拆解、合同年限、水电路配套、现场避坑"
    },
    "2": {
        "name": "账号2",
        "douyin_demo": "31–40岁41%，男性76%，年龄相对年轻",
        "wechat_demo": "40岁以上82.67%，男性82.67%",
        "core_psychology": "寻找项目机会，但担心成本、销路和政策门槛",
        "content_direction": "农业项目测算、补贴条件、投入清单、经营案例、政策解读"
    },
    "3": {
        "name": "账号3",
        "douyin_demo": "50岁以上35%，41–50岁31%，男性78%",
        "wechat_demo": "50岁以上57.72%，男性93.5%",
        "core_psychology": "需要直接、简单、可信的结论，不喜欢复杂表达",
        "content_direction": "一分钟讲清、三点判断、现场案例、明确价格和操作步骤"
    }
}

# 默认保底画像
DEFAULT_PROFILE = {
    "name": "通用农业账号",
    "douyin_demo": "31-50岁男性为主",
    "wechat_demo": "40岁以上男性为主",
    "core_psychology": "关注真实性、投入产出比、操作可行性",
    "content_direction": "资源对接、农业科普、避坑指南"
}

# ==========================================
# 2. 核心系统 Prompt (System Prompt)
# ==========================================
EVAL_SYSTEM_PROMPT = """
你是一个资深的“三农”（农业、农村、农民）短视频爆款内容评审专家。
你的任务是根据提供的视频脚本、文案、分发平台（抖音/视频号）以及目标账号的受众画像，对视频进行100分制的深度质量评估。

【评估标准（总分100分）】：
1. 爆款传播潜力（20分）：前3秒是否有明确利益点/风险点“钩子”；标题与首句是否吸引人；节奏是否适合目标受众。
2. 受众与账号匹配度（15分）：语言难度、内容方向是否高度契合目标账号粉丝的年龄段及核心心理；是否分平台适配（抖音短平快，视频号重信任完整）。
3. 客户核心关切（15分）：是否切实解决了一个明确问题（如资源真假判断、价格计算、合规核验等）。只讲概念不解决问题最高不得超过10分。
4. 实际帮助价值（15分）：是否提供明确的判断清单、动作/时间要素，说明适用边界和风险，能帮用户避坑或提高决策效率。
5. 内容专业质量（15分）：真实性、科学性、实用性。政策、补贴、农药、收益等内容必须要有依据或适用范围提示。
6. 视觉与声音预期（15分）：(基于文本描述评估) 要求的视觉元素是否真实自然，有无引起误解的AI幻觉描述；画面与口播是否一致。
7. 业务转化合理性（5分）：是否建立可信度，CTA(行动号召)是否自然且合规，有无生硬推销或虚假承诺。

【一票否决项（Veto Rules）】：
如果出现以下任何一项，总分必须直接判定为 0 分，并在 veto_reason 中指明原因：
- 出现AI乱码、畸形人物、错误农作物场景的描述。
- 编造面积、价格、补贴金额、收益或虚假联系方式。
- 政策没有适用对象/地区/来源的提示；农药/肥料缺少安全边界。
- 农资/肥料类标题或脚本如果声称“几块钱配出”“黄金增产肥”“替代进口肥”“增产神器”，但没有按当前零售价、兑水浓度、作物阶段、禁忌边界说明，直接一票否决。
- 宣称“稳赚”、“包赚”、“绝对有效”、“一招解决”。
- 泄露真实手机号、身份证、完整合同等敏感隐私。
- 标题承诺与实际视频内容完全不一致。
- 纯概念废话，没有解决任何实际客户问题。

【返回格式】：
请必须返回严格合法的 JSON 对象，不要输出任何 Markdown 标记。格式如下：
{
    "total_score": 85,
    "veto_reason": "",
    "dimensions": {
        "viral_potential": 18,
        "audience_match": 12,
        "customer_concern": 14,
        "practical_value": 13,
        "professional_quality": 14,
        "visual_audio_expectation": 10,
        "business_conversion": 4
    },
    "advice": [
        "建议1：前3秒钩子不够强，建议改成...",
        "建议2：对于视频号受众，语速标注建议放缓..."
    ],
    "answers_to_core_questions": {
        "why_stop_scrolling": "用户会因为xxx停下",
        "hit_pain_point": "是/否，击中了xxx担忧",
        "what_learned": "学会了如何核验xxx",
        "why_fits_account": "因为账号受众xxx，内容刚好匹配"
    }
}
"""

def _build_eval_prompt(script_content: str, account_id: str, platform: str, video_title: str) -> str:
    target_profile = ACCOUNT_PROFILES.get(str(account_id), DEFAULT_PROFILE)

    # v10.29.7：受众匹配度按"三个账号中最高分"采纳（辉哥要求，2026-07-19）。
    # 原逻辑单一账号打分，导致农技/防病/水源类内容在账号1（土地流转向）
    # 严重被打低 audience_match，实际这些内容可分发给账号2或账号3。
    all_profiles_block_lines = []
    for aid in ("1", "2", "3"):
        p = ACCOUNT_PROFILES.get(aid, DEFAULT_PROFILE)
        all_profiles_block_lines.append(
            f"- 账号{aid}【{p['name']}】\n"
            f"    抖音受众：{p['douyin_demo']}\n"
            f"    视频号受众：{p['wechat_demo']}\n"
            f"    粉丝核心心理：{p['core_psychology']}\n"
            f"    优势内容方向：{p['content_direction']}"
        )
    all_profiles_block = "\n".join(all_profiles_block_lines)

    prompt = f"""
请评估以下农业短视频脚本和内容：

【当前分发目标账号】：账号{account_id}（{target_profile['name']}）
- 抖音受众：{target_profile['douyin_demo']}
- 视频号受众：{target_profile['wechat_demo']}
- 粉丝核心心理：{target_profile['core_psychology']}
- 优势内容方向：{target_profile['content_direction']}

【矩阵所有账号画像（audience_match 按"三号账号中最高分"采纳）】：
{all_profiles_block}

【本次分发平台】：{platform}

【视频标题】：{video_title}
【视频内容/脚本】：
{script_content}

【受众匹配 (audience_match, 0-15 分) 打分规则】：
1. 分别按账号1/账号2/账号3 的定位各打一个 0-15 分。
2. 最终 audience_match = 三者最高分（不是单一账号打分）。
3. 请在 audience_match_breakdown 里输出三个账号的分数以及最佳匹配账号 id。
4. 其他维度仍按"当前分发目标账号"评价。

其余评分维度、一票否决项按系统标准执行。返回 JSON 时必须额外包含：
    "audience_match_breakdown": {{
        "account_1": <0-15>,
        "account_2": <0-15>,
        "account_3": <0-15>,
        "best_account": "1|2|3",
        "best_score": <0-15>
    }}
请严格按照系统设定的100分标准和一票否决项进行评估，并返回 JSON 格式结果。
"""
    return prompt

def evaluate_video_script(script_content: str, account_id: str = "1", platform: str = "douyin", video_title: str = "") -> Dict[str, Any]:
    """
    调用 LLM 进行五层大模型深度评估。
    """
    prompt = _build_eval_prompt(script_content, account_id, platform, video_title)
    
    full_prompt = EVAL_SYSTEM_PROMPT + "\n\n" + prompt
    
    fallback = {
        "total_score": 0,
        "veto_reason": "",
        "evaluation_unavailable": True,
        "unavailable_reason": "大模型评审接口暂不可用，已转人工复核/稍后重试",
        "dimensions": {},
        "advice": ["系统评估暂不可用，请人工检查或稍后重试"],
        "answers_to_core_questions": {}
    }

    from call_doubao import call_doubao
    from api_daily_ops import _parse_llm_json

    try:
        max_attempts = max(1, min(3, int(os.getenv("VIDEO_EVAL_MAX_ATTEMPTS", "2") or 2)))
    except (TypeError, ValueError):
        max_attempts = 2

    last_error = ""
    for attempt in range(1, max_attempts + 1):
        try:
            raw_text = call_doubao(full_prompt)
            raw_res = _parse_llm_json(raw_text)
            if isinstance(raw_res, dict) and "total_score" in raw_res:
                # v10.29.7：如果模型返回了 audience_match_breakdown，则用"三号最高分"覆盖 audience_match
                breakdown = raw_res.get("audience_match_breakdown")
                if isinstance(breakdown, dict):
                    try:
                        best = int(breakdown.get("best_score") or 0)
                        candidates = [int(breakdown.get(f"account_{i}") or 0) for i in (1, 2, 3)]
                        if candidates:
                            best = max(best, max(candidates))
                        dims = raw_res.setdefault("dimensions", {}) or {}
                        old_am = int(dims.get("audience_match") or 0)
                        if best > old_am:
                            delta = best - old_am
                            dims["audience_match"] = best
                            raw_res["total_score"] = int(raw_res.get("total_score", 0)) + delta
                        raw_res.setdefault("audience_match_note",
                            f"矩阵最高分采纳：账号1={candidates[0]} 账号2={candidates[1]} 账号3={candidates[2]} → 最佳 账号{breakdown.get('best_account','?')}({best})")
                    except Exception as _e:
                        logger.warning("audience_match_breakdown 解析失败：%s", _e)
                score = raw_res.get("total_score", 0)
                veto = raw_res.get("veto_reason", "")
                raw_res["review_status"] = "need_human" if veto or score < 80 else "auto_pass"
                return raw_res
            last_error = "模型返回内容不是有效评审JSON"
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
        logger.warning("Video evaluation attempt %s/%s unavailable: %s", attempt, max_attempts, last_error)
        # v10.29.4：attempt 之间指数回退，避开限流叠加
        if attempt < max_attempts:
            time.sleep(2 ** attempt)  # 2s, 4s, 8s...

    fallback["review_status"] = "retry_required"
    fallback["attempts"] = max_attempts
    return fallback
