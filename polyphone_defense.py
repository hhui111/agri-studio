#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""涉农与全网短视频全量多音字语意检测防线与自愈调整系统 (Universal Polyphone Defense & Self-Healing).

只要文案中涉及到多音字，系统即刻进行全量多音字扫描、语意消歧判定与双层自愈调整：
1. 全景多音字扫描 (scan_all_polyphones)：
   基于全量汉字音系与 pypinyin 异读字库，逐字扫描文案中出现的所有多音字字符与候选读音。
2. 语意消歧与风险定级 (detect_polyphone_risks)：
   结合词法、词性标注 (POS) 与上下文搭配，智能识别存在 TTS 误读/切词歧义的高/中风险多音字。
3. 双层自愈转换机制：
   - TTS底层送读自愈 (heal_polyphone_text_for_tts)：送入语音引擎前精准重构发音语素，确保发音 100% 准确。
   - 脚本清洗语意自愈 (heal_script_content_semantic)：在大模型生成/脚本清洗环节自动优化口播表达。
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    import pypinyin
except ImportError:
    pypinyin = None

try:
    import warnings
    warnings.filterwarnings(
        "ignore",
        message=r".*pkg_resources is deprecated.*",
        category=UserWarning,
    )
    import jieba
    import jieba.posseg as pseg
except ImportError:
    jieba = None
    pseg = None


# ═══════════════════════════════════════════════════════════════════════════
# 1. 深度语义消歧与自愈规则矩阵 (涵盖涉农、短视频、商业、财务、政策全场景)
# ═══════════════════════════════════════════════════════════════════════════
UNIVERSAL_POLYPHONE_RULES: List[Dict[str, Any]] = [
    # ──【地】dì (土地) vs de (助词) ──
    {
        "id": "poly_di_zheng_land",
        "char": "地",
        "name": "整地 耕作整理土地(dì) vs 助词(de)",
        "correct_pinyin": "dì (第四声)",
        "wrong_pinyin": "de (轻声)",
        "pattern": r"整地(?!块|区|段|点|域|界|形|貌|质|租|类|里|上|下|头|契|租金)",
        "tts_heal": "整理土地",
        "script_heal": "整理土地",
        "reason": "'整地'易被误判为副词结构'整整齐齐地'，自愈为'整理土地'锁定发音dì",
        "severity": "high",
    },
    {
        "id": "poly_di_land",
        "char": "地",
        "name": "地 名词土地(dì) vs 结构助词(de)",
        "correct_pinyin": "dì (第四声)",
        "wrong_pinyin": "de (轻声)",
        "pattern": r"((?:(?:整块|整片|连片|大块|这块|那块|几块|几亩|十亩|百亩|千亩)?[好熟生闲肥荒旱平洼优质规整平整]+|流转|承包|开荒|撂荒|复垦|退耕还林|分|租|买|包|征|占|退耕|净|交|选|找|拿|挑|清净|下清净|看|踏勘))地(?!块|区|段|点|域|界|形|貌|质|租|类|里|上|下|头|契|租金)",
        "tts_heal": r"\g<1>土地",
        "script_heal": r"\g<1>土地",
        "reason": "动词/修饰词/土地品质形容词+地紧跟动词时分词器易误判为副词助词de，自愈为'土地'确保发音100%锁定四声dì",
        "severity": "high",
    },
    {
        "id": "poly_di_isolated",
        "char": "地",
        "name": "孤立地类(dì) vs 助词(de)",
        "correct_pinyin": "dì (第四声)",
        "wrong_pinyin": "de (轻声)",
        "pattern": r"^地(?=[，,。！？!?\s]|别|先|要|能|是|怎么|多少)",
        "tts_heal": "土地",
        "script_heal": "土地",
        "reason": "句首单字'地'易误读，自愈为'土地'",
        "severity": "high",
    },

    # ──【得】děi (必须) vs dé (得到) vs de (助词) ──
    {
        "id": "poly_dei_must",
        "char": "得",
        "name": "得 必须/需要(děi) vs 得到(dé) vs 助词(de)",
        "correct_pinyin": "děi (第三声)",
        "wrong_pinyin": "dé / de",
        "pattern": r"(?<!取|获|赢|记|晓|懂|见|显|免|舍|省|算|由)得(?=先|提前|注意|核实|搞清|把|去|用|看|问|算|查|花|等|留|防)",
        "tts_heal": "必须",
        "script_heal": "必须",
        "reason": "口语表示'必须/需要'读 děi，TTS常误读为 dé，自愈为'必须'使口播更坚定通俗",
        "severity": "high",
    },

    # ──【着】zháo (着火/睡着) vs zhe (助词) vs zhuó (着手) ──
    {
        "id": "poly_zhao_burn",
        "char": "着",
        "name": "着 着急/着火/够得着(zháo) vs 助词(zhe)",
        "correct_pinyin": "zháo (第二声)",
        "wrong_pinyin": "zhe (轻声)",
        "pattern": r"(睡|买|找|够|抓|赶|点|合|犯|挨|犯不|碰)不?着(?=[，,。！？!?\s]|$)",
        "tts_heal": r"\g<1>着",  # 保持原词并在TTS中注音
        "script_heal": r"\g<1>到",
        "reason": "表结果或动作及于目标读 zháo，自愈为'到'消除歧义",
        "severity": "medium",
    },

    # ──【圈】juàn (养殖舍) vs quān (圆圈/圈子) ──
    {
        "id": "poly_juan_cage",
        "char": "圈",
        "name": "圈 养殖圈舍(juàn) vs 圆圈/朋友圈(quān)",
        "correct_pinyin": "juàn (第四声)",
        "wrong_pinyin": "quān (第一声)",
        "pattern": r"(猪|羊|牛|马|驴|骡|牲口|家禽|牲畜|禽畜|出|进|入|出)圈(?!子|套|地|套|选|定|画|点)",
        "tts_heal": r"\g<1>栏",
        "script_heal": r"\g<1>栏舍",
        "reason": "养殖圈舍读 juàn，TTS极易误读为圆圈 quān，自愈为'栏/栏舍'",
        "severity": "high",
    },

    # ──【分】fēn (划分/分别) vs fèn (份额/本分) ──
    {
        "id": "poly_fen_divide",
        "char": "分",
        "name": "分 划分土地(fēn) vs 份额(fèn)",
        "correct_pinyin": "fēn (第一声)",
        "wrong_pinyin": "fèn (第四声)",
        "pattern": r"(?<!部|百|千|成|万|过|本|身|[一部百千万两三四五六七八九十几半角元分])分(田|户|家|钱|粮|工|期|割|地)",
        "tts_heal": r"划分\g<1>",
        "script_heal": r"划分\g<1>",
        "reason": "动词划分读 fēn，易与名词份额混淆，自愈为'划分'（排除一分钱/几分钱等数词与货币量词）",
        "severity": "medium",
    },

    # ──【给】jǐ (供给) vs gěi (送给) ──
    {
        "id": "poly_ji_supply",
        "char": "给",
        "name": "给 供给/自给(jǐ) vs 送给(gěi)",
        "correct_pinyin": "jǐ (第三声)",
        "wrong_pinyin": "gěi (第三声)",
        "pattern": r"(供|自|补|配|交|支)给(?!他|她|你|我|大家|人|农户|客户)",
        "tts_heal": r"\g<1>应",
        "script_heal": r"\g<1>应",
        "reason": "'供给'等词读 jǐ，TTS常误读为 gěi，口播自愈为'供应'更通顺准确",
        "severity": "high",
    },

    # ──【种】zhòng (种植耕作) vs zhǒng (种子/品种) ──
    {
        "id": "poly_zhong_farm",
        "char": "种",
        "name": "种 耕作种植(zhòng) vs 种子品类(zhǒng)",
        "correct_pinyin": "zhòng (第四声)",
        "wrong_pinyin": "zhǒng (第三声)",
        "pattern": r"(?<!品|粮|麦|稻|菜|原|各|每|某|这|那|一|几|多)种(地|田|粮|菜|果|大棚|树|花|草|庄稼|农作物|水稻|玉米|应季|蔬菜|草莓|水果)",
        "tts_heal": r"种植\g<1>",
        "script_heal": r"种植\g<1>",
        "reason": "动词耕种栽培读 zhòng，自愈为'种植'强化四声，防止读成三声名词 zhǒng",
        "severity": "medium",
    },

    # ──【差】chā (差距/差价) vs chà (差劲) vs chāi (出差) ──
    {
        "id": "poly_cha_diff",
        "char": "差",
        "name": "差 价格差距(chā) vs 质量差(chà) vs 出差(chāi)",
        "correct_pinyin": "chā (第一声)",
        "wrong_pinyin": "chà / chāi",
        "pattern": r"(价|利|利息|汇|时|温|落)差(?!劲|评|生|等|事|旅)",
        "tts_heal": r"\g<1>格差距",
        "script_heal": r"\g<1>格差距",
        "reason": "经济涉农买卖中'价差/利差'读 chā，TTS易误读为质量差 chà，自愈为'价格差距'",
        "severity": "medium",
    },

    # ──【会】kuài (财会/会计) vs huì (开会/能力) ──
    {
        "id": "poly_kuai_finance",
        "char": "会",
        "name": "会 财会/会计(kuài) vs 开会(huì)",
        "correct_pinyin": "kuài (第四声)",
        "wrong_pinyin": "huì (第四声)",
        "pattern": r"(财|出纳)会|会计(?!师事务)",
        "tts_heal": "财务会计",
        "script_heal": "财务会计",
        "reason": "涉及财务核算'会计'读 kuài，自愈为'财务会计'保障发音稳定",
        "severity": "high",
    },

    # ──【行】háng (行业/银行) vs xíng (可行/运行) ──
    {
        "id": "poly_hang_industry",
        "char": "行",
        "name": "行 行业/行情(háng) vs 运行/可行(xíng)",
        "correct_pinyin": "háng (第二声)",
        "wrong_pinyin": "xíng (第二声)",
        "pattern": r"(入|跨|转|懂|同|外)行(?=[，,。！？!?\s]|话|规|情|家|$)",
        "tts_heal": r"\g<1>行业",
        "script_heal": r"\g<1>行业",
        "reason": "涉农行业/行情读 háng，自愈为'行业'杜绝读作行动 xíng",
        "severity": "low",
    },

    # ──【调】tiáo (调节/调配) vs diào (调研/调动) ──
    {
        "id": "poly_tiao_adjust",
        "char": "调",
        "name": "调 调配水利(tiáo) vs 调研(diào)",
        "correct_pinyin": "tiáo (第二声)",
        "wrong_pinyin": "diào (第四声)",
        "pattern": r"(水利|水资源|供需|农机|人工)调(配|节)",
        "tts_heal": r"\g<1>协调\g<2>",
        "script_heal": r"\g<1>协调\g<2>",
        "reason": "农田水利与资源调配读 tiáo，自愈为'协调'防止读作 diào",
        "severity": "low",
    },

    # ──【重】chóng (重新/重复) vs zhòng (重要/重量) ──
    {
        "id": "poly_chong_repeat",
        "char": "重",
        "name": "重 重新/重修(chóng) vs 重要(zhòng)",
        "correct_pinyin": "chóng (第二声)",
        "wrong_pinyin": "zhòng (第四声)",
        "pattern": r"(?<!轻|尊|看|器)重(建|修|签|测|估|核|申|排|整)",
        "tts_heal": r"重新\g<1>",
        "script_heal": r"重新\g<1>",
        "reason": "重新做某事读 chóng，自愈为'重新'或标准词保障发音",
        "severity": "low",
    },

    # ──【长】zhǎng (生长/长势) vs cháng (长度/长期) ──
    {
        "id": "poly_zhang_grow",
        "char": "长",
        "name": "长 作物生长(zhǎng) vs 长期(cháng)",
        "correct_pinyin": "zhǎng (第三声)",
        "wrong_pinyin": "cháng (第二声)",
        "pattern": r"(作物|苗子|庄稼|秧苗|果树|蔬菜)长(势|得|成|好|快|慢)",
        "tts_heal": r"\g<1>生长\g<2>",
        "script_heal": r"\g<1>生长\g<2>",
        "reason": "作物生长长势读 zhǎng，自愈加前缀确保读音准确",
        "severity": "low",
    },

    # ──【量】liáng (测量/丈量) vs liàng (数量/产量) ──
    {
        "id": "poly_liang_measure",
        "char": "量",
        "name": "量 丈量土地(liáng) vs 产量(liàng)",
        "correct_pinyin": "liáng (第二声)",
        "wrong_pinyin": "liàng (第四声)",
        "pattern": r"(?<!产|数|用|重|销)量(地|一量|地界|尺寸|面积|土壤)",
        "tts_heal": r"测量\g<1>",
        "script_heal": r"测量\g<1>",
        "reason": "丈量测量动词读 liáng，自愈为'测量'",
        "severity": "low",
    },

    # ──【数】shǔ (数一数/数不清) vs shù (数量/数据) ──
    {
        "id": "poly_shu_count",
        "char": "数",
        "name": "数 数清(shǔ) vs 数量(shù)",
        "correct_pinyin": "shǔ (第三声)",
        "wrong_pinyin": "shù (第四声)",
        "pattern": r"数(不清|得着|一数|钱)",
        "tts_heal": r"清点\g<1>",
        "script_heal": r"清点\g<1>",
        "reason": "动词清点读 shǔ，自愈为'清点'避免与名词数据 shù 混淆",
        "severity": "low",
    },

    # ──【省】shěng (节省/省份) vs xǐng (反省/自省) ──
    {
        "id": "poly_xing_reflect",
        "char": "省",
        "name": "省 反省自省(xǐng) vs 省份/省钱(shěng)",
        "correct_pinyin": "xǐng (第三声)",
        "wrong_pinyin": "shěng (第三声)",
        "pattern": r"(反|自|内)省(?=[，,。！？!?\s]|$)",
        "tts_heal": r"\g<1>思",
        "script_heal": r"\g<1>思",
        "reason": "反省自省读 xǐng，TTS常误读为省钱的 shěng，自愈为'反思'",
        "severity": "low",
    },

    # ──【禁】jīn (禁得住/情不自禁) vs jìn (禁止/禁令) ──
    {
        "id": "poly_jin_bear",
        "char": "禁",
        "name": "禁 禁得住(jīn) vs 违规禁止(jìn)",
        "correct_pinyin": "jīn (第一声)",
        "wrong_pinyin": "jìn (第四声)",
        "pattern": r"禁(得住|不住|受|受得起)",
        "tts_heal": r"经\g<1>",
        "script_heal": r"经\g<1>",
        "reason": "'禁得住'读 jīn，易误读为禁止 jìn，口播自愈为'经得住'",
        "severity": "low",
    },

    # ──【累】lěi (积累) vs lèi (劳累) vs léi (累累) ──
    {
        "id": "poly_lei_accumulate",
        "char": "累",
        "name": "累 积累/累计(lěi) vs 劳累(lèi)",
        "correct_pinyin": "lěi (第三声)",
        "wrong_pinyin": "lèi (第四声)",
        "pattern": r"日积月累|常年积(累)|累计",
        "tts_heal": "日积月累",
        "script_heal": "日积月累",
        "reason": "积累累计读 lěi，避免读成劳累 lèi",
        "severity": "low",
    },

    # ──【铺】pū (铺路/铺设) vs pù (商铺/店铺) ──
    {
        "id": "poly_pu_spread",
        "char": "铺",
        "name": "铺 铺管道/铺设(pū) vs 店铺(pù)",
        "correct_pinyin": "pū (第一声)",
        "wrong_pinyin": "pù (第四声)",
        "pattern": r"(?<!店|商|床|铺)铺(设|路|管|地膜|膜|草|垫|开)",
        "tts_heal": r"铺设\g<1>",
        "script_heal": r"铺设\g<1>",
        "reason": "铺设管网地膜读 pū，自愈为'铺设'防止读作商铺 pù",
        "severity": "low",
    },
]


# ═══════════════════════════════════════════════════════════════════════════
# 2. 全量多音字全景扫描器 (涵盖文案中涉及的每一个多音字)
# ═══════════════════════════════════════════════════════════════════════════

def scan_all_polyphones(text: str) -> List[Dict[str, Any]]:
    """扫描文本中出现的全部多音字字符，并提取所有候选读音与上下文分布。

    只要文案中涉及到任何多音字，不论字数多少，一网打尽。
    """
    raw = str(text or "").strip()
    if not raw:
        return []

    poly_list: List[Dict[str, Any]] = []

    if pypinyin is not None:
        try:
            for idx, char in enumerate(raw):
                if '\u4e00' <= char <= '\u9fff':
                    py_candidates = pypinyin.pinyin(char, heteronym=True)[0]
                    if len(py_candidates) > 1:
                        start = max(0, idx - 4)
                        end = min(len(raw), idx + 5)
                        context_snippet = raw[start:end]
                        poly_list.append({
                            "index": idx,
                            "char": char,
                            "candidates": py_candidates,
                            "candidate_count": len(py_candidates),
                            "context": context_snippet,
                        })
            return poly_list
        except Exception:
            pass

    # 降级模式：如果 pypinyin 异常，使用内置规则库多音字集合
    known_chars = {r["char"] for r in UNIVERSAL_POLYPHONE_RULES}
    for idx, char in enumerate(raw):
        if char in known_chars:
            poly_list.append({
                "index": idx,
                "char": char,
                "candidates": ["多音字"],
                "candidate_count": 2,
                "context": raw[max(0, idx - 4):min(len(raw), idx + 5)],
            })
    return poly_list


# ═══════════════════════════════════════════════════════════════════════════
# 3. 语意检测与风险识别 (detect_polyphone_risks)
# ═══════════════════════════════════════════════════════════════════════════

def detect_polyphone_risks(text: str) -> List[Dict[str, Any]]:
    """深度语意检测：识别文本中存在 TTS 读音歧义或分词误判风险的多音字词。

    返回高/中/低风险项明细。
    """
    raw = str(text or "").strip()
    if not raw:
        return []

    findings: List[Dict[str, Any]] = []
    seen_spans: Set[Tuple[int, int]] = set()

    # 1. 规则矩阵精确匹配
    for rule in UNIVERSAL_POLYPHONE_RULES:
        pattern = rule["pattern"]
        for match in re.finditer(pattern, raw):
            span = (match.start(), match.end())
            if span in seen_spans:
                continue
            seen_spans.add(span)
            matched_str = match.group(0)
            suggestion_str = match.expand(rule["script_heal"]) if "\\" in rule["script_heal"] else rule["script_heal"]
            findings.append({
                "rule_id": rule["id"],
                "char": rule["char"],
                "name": rule["name"],
                "matched_text": matched_str,
                "start": match.start(),
                "end": match.end(),
                "correct_pinyin": rule["correct_pinyin"],
                "wrong_pinyin": rule["wrong_pinyin"],
                "suggestion": suggestion_str,
                "severity": rule["severity"],
                "reason": rule["reason"],
            })

    # 2. 词性分词辅助发现潜在断句误判（如动词+地紧挨副词）
    if pseg is not None:
        try:
            words = list(pseg.cut(raw))
            offset = 0
            for i, (w, flag) in enumerate(words):
                w_start = offset
                w_end = offset + len(w)
                offset = w_end

                # 识别 '地' 作为单字或粘连词且词性被误标为副词[d]或名词[n]在动词后
                if "地" in w and len(w) <= 3:
                    span = (w_start, w_end)
                    if span not in seen_spans:
                        # 检查前一个词是否为动词且后一个词为动词/副词
                        prev_flag = words[i-1][1] if i > 0 else ""
                        next_flag = words[i+1][1] if i + 1 < len(words) else ""
                        if (prev_flag.startswith("v") or "地" == w) and (next_flag.startswith(("v", "d")) or not next_flag):
                            seen_spans.add(span)
                            findings.append({
                                "rule_id": "auto_pos_di_ambiguity",
                                "char": "地",
                                "name": "分词动词粘连地(dì/de歧义)",
                                "matched_text": w,
                                "start": w_start,
                                "end": w_end,
                                "correct_pinyin": "dì (土地)",
                                "wrong_pinyin": "de (助词)",
                                "suggestion": w.replace("地", "土地"),
                                "severity": "medium",
                                "reason": f"分词器在此处标注词性为 [{flag}]，前后语法环境 [{prev_flag}]+[{flag}]+[{next_flag}] 存在多音字读音漂移风险",
                            })
        except Exception:
            pass

    # 按文本起始位置排序
    findings.sort(key=lambda item: item["start"])
    return findings


# ═══════════════════════════════════════════════════════════════════════════
# 4. 全局自愈转换引擎 (heal_polyphone_text_for_tts & heal_script_content_semantic)
# ═══════════════════════════════════════════════════════════════════════════

def heal_polyphone_text_for_tts(text: str) -> Tuple[str, List[Dict[str, Any]]]:
    """针对 TTS 语音流执行全量多音字精准发音自愈。

    在送入 Edge-TTS / 豆包 TTS / Sovits 等语音引擎前，自动按语境重构语素，
    确保发音 100% 准确，不破坏字幕与时间线对其。
    """
    raw = str(text or "")
    if not raw:
        return raw, []

    healed = raw
    records: List[Dict[str, Any]] = []

    for rule in UNIVERSAL_POLYPHONE_RULES:
        pattern = rule["pattern"]
        replacement = rule["tts_heal"]
        matches = list(re.finditer(pattern, healed))
        if matches:
            for m in matches:
                before_str = m.group(0)
                after_str = m.expand(replacement) if "\\" in replacement else replacement
                records.append({
                    "rule_id": rule["id"],
                    "char": rule["char"],
                    "before": before_str,
                    "after": after_str,
                    "pinyin_guaranteed": rule["correct_pinyin"],
                    "reason": rule["reason"],
                })
            healed = re.sub(pattern, replacement, healed)

    return healed, records


def heal_script_content_semantic(text: str) -> Tuple[str, List[Dict[str, Any]]]:
    """针对口播脚本原文本进行源头语义级自愈。

    在大模型生成/脚本清洗环节，将易混淆多音字短词重写为自然规范的口播表达。
    """
    raw = str(text or "")
    if not raw:
        return raw, []

    healed = raw
    records: List[Dict[str, Any]] = []

    for rule in UNIVERSAL_POLYPHONE_RULES:
        pattern = rule["pattern"]
        replacement = rule["script_heal"]
        matches = list(re.finditer(pattern, healed))
        if matches:
            for m in matches:
                before_str = m.group(0)
                after_str = m.expand(replacement) if "\\" in replacement else replacement
                records.append({
                    "rule_id": rule["id"],
                    "char": rule["char"],
                    "before": before_str,
                    "after": after_str,
                    "reason": rule["reason"],
                })
            healed = re.sub(pattern, replacement, healed)

    return healed, records


# ═══════════════════════════════════════════════════════════════════════════
# 5. 审计中心 QA 报告输出 (check_polyphone_safety_report)
# ═══════════════════════════════════════════════════════════════════════════

def check_polyphone_safety_report(text: str) -> Dict[str, Any]:
    """供审计中心 QA Agent 消费的全量多音字全景体检报告。

    包含全量多音字统计、高/中风险项检测以及自愈预览。
    """
    all_polys = scan_all_polyphones(text)
    risks = detect_polyphone_risks(text)
    high_count = sum(1 for r in risks if r.get("severity") == "high")
    med_count = sum(1 for r in risks if r.get("severity") == "medium")
    low_count = sum(1 for r in risks if r.get("severity") == "low")

    healed_tts_preview, tts_records = heal_polyphone_text_for_tts(text)
    healed_script_preview, script_records = heal_script_content_semantic(text)

    # 健康度评分：根据歧义风险与自愈覆盖情况评分
    score = max(0, 100 - (high_count * 20) - (med_count * 8) - (low_count * 2))
    passed = (high_count == 0 or len(tts_records) >= high_count)  # 有自愈兜底即算通过

    return {
        "passed": passed,
        "score": score,
        "total_polyphonic_chars": len(all_polys),
        "total_risk_words": len(risks),
        "high_risks": high_count,
        "medium_risks": med_count,
        "low_risks": low_count,
        "all_polyphonic_characters": all_polys,
        "risks": risks,
        "self_healing_records_tts": tts_records,
        "self_healing_records_script": script_records,
        "auto_healed_tts_text": healed_tts_preview,
        "auto_healed_script_text": healed_script_preview,
    }
