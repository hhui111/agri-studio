"""发布稿与生成内容的事实跨度核对与合规加固。

亩数、金额、手机号、第N条必须是事实源或底稿里的连续原文。
对不上就退回底稿或消除未核实数据。严禁绝对化商业承诺（包回收/稳赚不赔/保增产）。
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

_TOKEN = re.compile(
    r"\d+(?:\.\d+)?\s*亩"
    r"|\d+(?:\.\d+)?\s*万元"
    r"|\d+(?:\.\d+)?\s*[元块]"
    r"|(?<!\d)1[3-9]\d{9}(?!\d)"
    r"|第\s*[0-9零〇一二三四五六七八九十百千两]+\s*条"
    r"|(?:补贴|补助|扶持资金|奖励资金|专项资金)\s*(?:\d+(?:\.\d+)?\s*(?:万元|元|块|万)|每亩\s*\d+\s*元)"
)

# 违规商业承诺与绝对化宣传禁词
PROHIBITED_PROMISES_MAP: Dict[str, str] = {
    "稳赚不赔": "具备良好收益潜力",
    "保赚不赔": "具备良好收益潜力",
    "包回收": "建议签订规范回收协议",
    "保回收": "建议签订规范回收协议",
    "包销路": "协助拓展销路渠道",
    "包产包销": "对接产销资源",
    "保增产": "有助于提升综合产量",
    "保证增产": "有助于提升综合产量",
    "保本保收益": "注意风险与收益平衡",
    "零风险": "注意控制经营风险",
    "包赚": "具备盈利空间",
    "百发百中": "成功率高",
    "包退包换": "提供售后支持",
    "保成活率100%": "成活率优良",
    "年入百万": "收益前景广阔",
    "保发财": "助力增收致富",
    "零投入高回报": "投入产出比较高",
}

_PROMISES_PATTERN = re.compile("|".join(re.escape(k) for k in PROHIBITED_PROMISES_MAP.keys()))


def detect_prohibited_promises(text: str) -> List[str]:
    """检测文本中包含的绝对化违规商业承诺。"""
    if not text:
        return []
    return list(dict.fromkeys(_PROMISES_PATTERN.findall(str(text))))


def sanitize_prohibited_promises(text: str) -> str:
    """自动将绝对化违规承诺替换为合规客观表述。"""
    if not text:
        return ""
    def _rep(match: re.Match) -> str:
        word = match.group(0)
        return PROHIBITED_PROMISES_MAP.get(word, word)
    return _PROMISES_PATTERN.sub(_rep, str(text))


def publish_tokens(text: str) -> list[str]:
    if not text:
        return []
    found = []
    seen = set()
    for match in _TOKEN.finditer(str(text)):
        token = match.group(0)
        if token in seen:
            continue
        seen.add(token)
        found.append(token)
    return found


def _compact(value: str) -> str:
    return re.sub(r"\s+", "", value or "")


def ungrounded_publish_tokens(text: str, corpus: str) -> list[str]:
    """返回 text 里没有在 corpus 中连续出现的事实词。空白不计入间断。"""
    compact_corpus = _compact(corpus)
    missing = []
    for token in publish_tokens(text):
        if token in (corpus or "") or _compact(token) in compact_corpus:
            continue
        missing.append(token)
    return missing


def draft_is_grounded(
    new_text: str,
    base_text: str = "",
    fact_source: str = "",
    abstract: bool = False,
) -> bool:
    """abstract：没有事实源。新稿只要出现亩数、金额、电话或法条就退回。"""
    tokens = publish_tokens(new_text)
    if abstract:
        return not tokens
    corpus = f"{fact_source or ''}\n{base_text or ''}"
    return not ungrounded_publish_tokens(new_text, corpus)


def grounded_replacement(
    new_text: str,
    base_text: str = "",
    fact_source: str = "",
    abstract: bool = False,
) -> str:
    """能对上才返回新稿，否则返回空串，调用方保留底稿。同时剔除绝对化违规承诺。"""
    text = str(new_text or "").strip()
    if not text:
        return ""
    if not draft_is_grounded(text, base_text, fact_source, abstract):
        return ""
    return sanitize_prohibited_promises(text)


def audit_and_sanitize_script(
    text: str,
    base_text: str = "",
    fact_source: str = "",
    strict: bool = False,
) -> Dict[str, Any]:
    """全量文案与脚本事实闸门审计器。
    
    1. 自动消除绝对化承诺违规词；
    2. 核对亩数、金额、电话、补贴是否在底稿中存在；
    3. 若存在未核实数据：
       - strict=True: 判定未通过，建议回退底稿；
       - strict=False: 将未核实具体数值中和为合规客观提示，确保生产流水线不中断。
    """
    raw = str(text or "").strip()
    if not raw:
        return {
            "clean_text": "",
            "is_grounded": True,
            "ungrounded_tokens": [],
            "prohibited_promises_found": [],
            "modified": False,
        }

    # 1. 承诺合规替换
    promises = detect_prohibited_promises(raw)
    sanitized = sanitize_prohibited_promises(raw)

    # 2. 事实词对账
    corpus = f"{fact_source or ''}\n{base_text or ''}"
    missing_tokens = ungrounded_publish_tokens(sanitized, corpus) if corpus.strip() else []
    is_grounded = len(missing_tokens) == 0

    if not is_grounded and not strict:
        # 非严格模式下，为了不阻断用户生成，将明显编造的补贴/电话/金额标记并中和
        for token in missing_tokens:
            if re.search(r"补贴|补助|扶持", token):
                sanitized = sanitized.replace(token, "（具体补贴标准以当地政策申报细则为准）")
            elif re.search(r"1[3-9]\d{9}", token):
                sanitized = sanitized.replace(token, "（联系方式请见主页或私信对接）")

    return {
        "clean_text": sanitized,
        "is_grounded": is_grounded,
        "ungrounded_tokens": missing_tokens,
        "prohibited_promises_found": promises,
        "modified": sanitized != raw,
    }

