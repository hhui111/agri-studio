#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 Hermes「短视频爆款拆解与创作建议」当天归档读成选题和创作方向。

只认落盘的 Markdown。cron 的 last_status 不算数。
点赞、糖度、海拔、互动率、价格从口播里拿掉。
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

REPORT_DIR = Path("/path/to/home/Documents/00_系统复盘与进化")
REPORT_PREFIX = "短视频爆款拆解与创作建议_"
FRESH_HOURS = 30

_METRIC = re.compile(
    r"\d+(?:\.\d+)?\s*(?:万|%|％|度|米|亩|元|斤|吨|公斤|公里|枚|箱)"
)
_SALES = re.compile(r"点击左下角[^。]{0,40}|顺丰冷链送到家|源头[^。]{0,12}直发")
_CASE = re.compile(r"案例[一二三四五六123][：:]")
_BOOK = re.compile(r"《([^》]{4,80})》")
_TOPIC = re.compile(r"【选题[：:]([^】]{4,80})】")
_GOLDEN = re.compile(r"黄金前\s*3\s*秒[：:]\s*([^\n]+)")
_EMOTION = re.compile(r"情绪钩子[：:]\s*([^\n]+)")

JOB_LINE = {
    "douyin_1": "现场对不上就先别拍成我们的货。",
    "wechat_1": "转发出去之前先核这一项。",
    "douyin_2": "货和凭证对不上就先别发。",
    "wechat_2": "两边没对齐就先别撮合。",
    "douyin_3": "对不上合同就先别套。",
    "wechat_3": "这笔账算不清就先别做。",
}
METHOD = "前3秒先做一个看得见的动作，再讲这一件要核的事"
BOUNDARY = "不念点赞、糖度、价格、亩数和互动率"


def contains_untrusted_metric(text: str) -> bool:
    return bool(_METRIC.search(str(text or "")))


def strip_untrusted_metrics(text: str) -> str:
    cleaned = re.sub(r"\*\*", "", str(text or ""))
    cleaned = cleaned.replace("我们", "")
    cleaned = _SALES.sub("", cleaned)
    cleaned = _METRIC.sub("", cleaned)
    cleaned = re.sub(r"(点赞|完播互动率|完播率|互动率|测糖仪实测|测糖仪|糖度)\s*", "", cleaned)
    cleaned = re.sub(r"[ \t]+", "", cleaned)
    cleaned = re.sub(r"[，,、]{2,}", "，", cleaned)
    cleaned = re.sub(r"（\s*）", "", cleaned)
    return cleaned.strip("，,、。；; ")


def _section(text: str, marker: str, stops: tuple) -> str:
    start = text.find(marker)
    if start < 0:
        return ""
    end = len(text)
    for stop in stops:
        found = text.find(stop, start + len(marker))
        if found >= 0:
            end = min(end, found)
    return text[start:end]


_SUBJECTS = ("爱媛", "苹果", "石榴", "蜂蜜", "蜂桶", "柑橘", "丑苹果", "软籽")


def _clauses(raw: str) -> List[str]:
    text = strip_untrusted_metrics(raw)
    text = re.sub(r"[《》【】]", "", text)
    parts = [part.strip() for part in re.split(r"[，,！!。；;·]", text) if part.strip()]
    return [part for part in parts if not part.startswith(("别再", "别去", "城里人", "很多人"))]


def _agri_title(raw: str) -> str:
    parts = _clauses(raw)
    chosen = ""
    for part in parts:
        if any(word in part for word in _SUBJECTS):
            chosen = part
            break
    if not chosen and parts:
        chosen = parts[0]
    chosen = chosen[:18]
    if not any(term in chosen for term in ("农产品", "农业", "果园", "粮食", "土地", "种植", "大棚")):
        chosen = "农产品" + chosen
    suffix = "，先看这一口"
    if "先看" not in chosen and len(chosen) + len(suffix) <= 36:
        chosen += suffix
    return chosen[:36]


def _short_action(raw: str) -> str:
    """留到主体和动作都出现的那一截。只切前 42 字会把后面的拔藕、撬笋切掉。"""
    text = strip_untrusted_metrics(raw)
    text = re.split(r"配台词|台词", text)[0].strip("，,、。；; ")
    parts = [part.strip("，,、。；; ") for part in re.split(r"[，,]", text) if part.strip("，,、。；; ")]
    if not parts:
        return ""

    def ready(blob: str, payoff_only: bool) -> bool:
        subject = _best_subject(blob)
        verb = _best_action(blob)
        if not subject or not verb:
            return False
        return bool(verb["payoff"]) if payoff_only else True

    end = None
    for index in range(len(parts)):
        if ready("，".join(parts[: index + 1]), True):
            end = index
            break
    if end is None:
        for index in range(len(parts)):
            if ready("，".join(parts[: index + 1]), False):
                end = index
                break
    if end is None:
        end = 0
    while end + 1 < len(parts) and len("，".join(parts[: end + 1])) < 18:
        end += 1
    return "，".join(parts[: end + 1])[:80]


def _close(left: str, right: str) -> bool:
    a = re.sub(r"农产品|先看这一口|[，,]", "", left)
    b = re.sub(r"农产品|先看这一口|[，,]", "", right)
    if len(a) < 4 or len(b) < 4:
        return False
    if any(word in a and word in b for word in _SUBJECTS):
        return True
    return a[:6] in b or b[:6] in a


def _angle_from_case(block: str) -> Optional[Dict[str, str]]:
    booked = _BOOK.search(block)
    title_raw = booked.group(1) if booked else block.splitlines()[0]
    golden = _GOLDEN.search(block)
    action = _short_action(golden.group(1) if golden else "")
    if len(action) < 8:
        return None
    title = _agri_title(title_raw)
    if len(title) < 8:
        return None
    emotion = strip_untrusted_metrics((_EMOTION.search(block).group(1) if _EMOTION.search(block) else ""))
    return {"title": title, "action": action[:80], "emotion": emotion[:40]}


def parse_viral_brief(text: str, day: date, path: str = "") -> Optional[Dict[str, Any]]:
    body = str(text or "")
    if "签发" not in body or "💡" not in body or len(body) < 180:
        return None
    section_two = _section(body, "🔍", ("💡", "🎯", "签发"))
    section_three = _section(body, "💡", ("🎯", "签发"))
    angles: List[Dict[str, str]] = []
    chunks = _CASE.split(section_two)
    for chunk in chunks[1:]:
        angle = _angle_from_case(chunk)
        if not angle:
            continue
        if any(_close(angle["title"], old["title"]) for old in angles):
            continue
        angles.append(angle)
        if len(angles) >= 3:
            break
    topic_match = _TOPIC.search(section_three)
    if topic_match and len(angles) < 3:
        topic_title = _agri_title(topic_match.group(1))
        spoken = re.search(r"台词[：:]\s*[“\"']?([^\n”\"']+)", section_three)
        action = _short_action(spoken.group(1) if spoken else topic_match.group(1))
        if topic_title and len(action) >= 8 and not any(_close(topic_title, old["title"]) for old in angles):
            angles.append({
                "title": topic_title,
                "action": action[:80],
                "emotion": "",
            })
    angles = [item for item in angles if not contains_untrusted_metric(item["title"] + item["action"])]
    if not angles:
        return None
    first = angles[0]
    return {
        "day": day.isoformat(),
        "path": path,
        "angles": angles[:3],
        "emotion": first.get("emotion") or "",
        "direction": {
            "method": METHOD,
            "boundary": BOUNDARY,
            "report_day": day.isoformat(),
        },
    }


def _report_path(day: date, report_dir: Path) -> Optional[Path]:
    today_path = report_dir / f"{REPORT_PREFIX}{day.strftime('%Y%m%d')}.md"
    if today_path.is_file():
        return today_path
    yesterday = day - timedelta(days=1)
    previous = report_dir / f"{REPORT_PREFIX}{yesterday.strftime('%Y%m%d')}.md"
    if not previous.is_file():
        return None
    age = datetime.now() - datetime.fromtimestamp(previous.stat().st_mtime)
    if age > timedelta(hours=FRESH_HOURS):
        return None
    return previous


def load_viral_brief(
    day: date,
    path: Optional[Path] = None,
    report_dir: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    try:
        target = Path(path) if path else _report_path(day, Path(report_dir) if report_dir else REPORT_DIR)
        if target is None or not target.is_file():
            return None
        text = target.read_text(encoding="utf-8")
        return parse_viral_brief(text, day, str(target))
    except Exception:
        return None


def candidate_from_angle(angle: Dict[str, str], account_key: str, brief: Dict[str, Any]) -> Dict[str, Any]:
    action = str(angle.get("action") or "").strip()
    job = JOB_LINE.get(account_key) or "对不上就先停。"
    hook = f"{action}。{job}"
    return {
        "rank": 0,
        "title": str(angle.get("title") or "").strip(),
        "hook_first3s": hook[:180],
        "structure": "前3秒动作 → 账号自己的核对 → 评论区留作物和地区",
        "solves": "爆款拆解方向",
        "reason": "当天爆款拆解报告",
        "source_signal": "爆款拆解报告",
        "content_kind": "knowledge",
        "ylh_id": "",
        "lane": "viral_brief",
        "selection_score": 76,
        "selection_reasons": ["当天爆款拆解报告"],
        "evidence_manifest": {
            "level": "viral_brief",
            "generation_mode": "viral_brief",
            "interpretation": {"boundary": BOUNDARY},
            "creative_direction": {
                "method": METHOD,
                "opening_action": action[:80],
                "emotion": str(angle.get("emotion") or brief.get("emotion") or "")[:40],
                "boundary": BOUNDARY,
                "report_day": brief.get("day") or "",
            },
            "sources": [{
                "type": "viral_brief",
                "title": str(angle.get("title") or ""),
                "excerpt": action[:80],
                "published_at": brief.get("day") or "",
                "source_url": brief.get("path") or "",
            }],
        },
    }


# 当天开场里认得出的主体。只决定“拍什么”，不决定哪一天用哪一套。
# 更长的叫法放前面，避免“梨膏”被收成“梨”、“丑苹果”被收成“苹果”。
_VISUAL_SUBJECTS = (
    ("爱媛", "citrus orange", "薄皮柑橘", "果园", "orchard fruit trees", "orchard"),
    ("柑桔", "citrus orange", "薄皮柑橘", "果园", "orchard fruit trees", "orchard"),
    ("柑橘", "citrus orange", "薄皮柑橘", "果园", "orchard fruit trees", "orchard"),
    ("橙子", "citrus orange", "薄皮柑橘", "果园", "orchard fruit trees", "orchard"),
    ("丑苹果", "apple", "表皮粗糙的苹果", "果园", "orchard fruit trees", "orchard"),
    ("红富士", "apple", "苹果", "果园", "orchard fruit trees", "orchard"),
    ("苹果", "apple", "苹果", "果园", "orchard fruit trees", "orchard"),
    ("石榴", "pomegranate", "石榴", "果园", "orchard fruit trees", "orchard"),
    ("软籽", "pomegranate", "石榴", "果园", "orchard fruit trees", "orchard"),
    ("蜂桶", "wooden beehive honeycomb", "圆木蜂桶", "林下蜂桶", "forest beehive", "forest"),
    ("巢蜜", "honeycomb", "蜂巢蜜", "林下蜂桶", "forest beehive", "forest"),
    ("蜂蜜", "honeycomb", "蜂巢蜜", "林下蜂桶", "forest beehive", "forest"),
    ("梨膏", "pear syrup", "梨膏", "柴火灶台", "wood stove iron pot", "stove"),
    ("秋梨", "pear", "梨", "果园", "orchard fruit trees", "orchard"),
    ("猕猴桃", "kiwi fruit", "猕猴桃", "果园", "orchard fruit trees", "orchard"),
    ("葡萄", "grape", "葡萄", "果园", "orchard fruit trees", "orchard"),
    ("草莓", "strawberry", "草莓", "地里", "berry field", "field"),
    ("梨", "pear", "梨", "果园", "orchard fruit trees", "orchard"),
    ("吊柿", "persimmon", "柿子", "果园", "orchard fruit trees", "orchard"),
    ("柿", "persimmon", "柿子", "果园", "orchard fruit trees", "orchard"),
    ("栗蓬", "chestnut burr", "带刺栗蓬", "林下", "woodland ground", "woodland"),
    ("板栗", "chestnut", "板栗", "林下", "woodland ground", "woodland"),
    ("栗子", "chestnut", "板栗", "林下", "woodland ground", "woodland"),
    ("莲藕", "lotus root", "莲藕", "泥塘", "mud pond", "pond"),
    ("鲜藕", "lotus root", "莲藕", "泥塘", "mud pond", "pond"),
    ("嫩藕", "lotus root", "莲藕", "泥塘", "mud pond", "pond"),
    ("藕", "lotus root", "莲藕", "泥塘", "mud pond", "pond"),
    ("粉葛", "kudzu root", "粉葛", "地里", "soil field", "field"),
    ("葛根", "kudzu root", "粉葛", "地里", "soil field", "field"),
    ("蜜薯", "sweet potato", "红薯", "沙地", "sandy soil field", "field"),
    ("红薯", "sweet potato", "红薯", "沙地", "sandy soil field", "field"),
    ("南瓜", "pumpkin", "南瓜", "地里", "farm field", "field"),
    ("鲈鱼", "live bass fish", "鲈鱼", "鱼塘水面", "fish pond water", "pond"),
    ("桂花", "osmanthus flowers", "桂花", "树下", "flowering tree", "tree"),
    ("冬笋", "bamboo shoot", "冬笋", "竹林地面", "bamboo soil", "field"),
    ("竹笋", "bamboo shoot", "竹笋", "竹林地面", "bamboo soil", "field"),
    ("谷粒", "rice grain", "稻谷", "稻田", "rice paddy", "paddy"),
    ("稻", "rice", "稻谷", "稻田", "rice paddy", "paddy"),
    ("玉米", "corn", "玉米", "地里", "corn field", "field"),
    ("小麦", "wheat", "麦穗", "麦田", "wheat field", "field"),
    ("茶叶", "tea leaves", "茶叶", "茶园", "tea garden", "field"),
    ("香菇", "mushroom", "香菇", "林下", "woodland", "woodland"),
    ("蘑菇", "mushroom", "蘑菇", "林下", "woodland", "woodland"),
    ("糯米", "glutinous rice dough", "糯米团", "石臼", "stone mortar", "stove"),
)

# payoff=False 的是铺垫（摘下、航拍、打开）。同一句里还有结果动作时，用结果动作。
_VISUAL_ACTIONS = (
    {"triggers": ("收割",), "en": "harvest machine", "cn": "在田里收割行进", "result_en": "grain closeup", "result_cn": "颗粒清楚", "hand": False, "shot": "远景", "payoff": True},
    {"triggers": ("撕", "捏", "攥"), "en": "peel squeeze juice", "cn": "撕开并一攥，汁水溅出", "result_en": "peeled juicy interior", "result_cn": "撕开的断面带着汁水", "hand": True, "shot": "特写", "payoff": True},
    {"triggers": ("横切", "切开", "横刀", "劈开", "一刀"), "en": "cut cross section juicy knife", "cn": "被刀切开，断面清楚", "result_en": "cut interior juicy", "result_cn": "切开的断面", "hand": True, "shot": "特写", "payoff": True},
    {"triggers": ("掰开", "掰"), "en": "split open", "cn": "被掰开", "result_en": "split interior", "result_cn": "掰开的断面", "hand": True, "shot": "特写", "payoff": True},
    {"triggers": ("拔出", "刨出", "挖出", "撬出", "挖开"), "en": "pull out", "cn": "被取出", "result_en": "freshly pulled", "result_cn": "刚取出的主体", "hand": True, "shot": "特写", "payoff": True},
    {"triggers": ("捞起", "抄网", "捞"), "en": "net lift splash", "cn": "被捞起，水花溅起", "result_en": "lifted from water", "result_cn": "离水的主体", "hand": True, "shot": "特写", "payoff": True},
    {"triggers": ("舀", "拉丝", "熬"), "en": "ladle pour", "cn": "被舀起", "result_en": "thick texture", "result_cn": "浓稠的表面", "hand": True, "shot": "特写", "payoff": True},
    {"triggers": ("割下", "割开", "切入"), "en": "cut open", "cn": "被割开", "result_en": "cut surface", "result_cn": "割开的断面", "hand": True, "shot": "特写", "payoff": True},
    {"triggers": ("敲",), "en": "tap branch", "cn": "被轻轻敲落", "result_en": "fallen closeup", "result_cn": "敲落后的主体", "hand": True, "shot": "特写", "payoff": True},
    {"triggers": ("挤开", "砸开", "砸", "碾"), "en": "crack open", "cn": "被敲开", "result_en": "opened interior", "result_cn": "打开后的内里", "hand": True, "shot": "特写", "payoff": True},
    {"triggers": ("晾晒",), "en": "sun dry", "cn": "在架子上晾晒", "result_en": "dried closeup", "result_cn": "晾着的主体", "hand": False, "shot": "中景", "payoff": True},
    {"triggers": ("咬",), "en": "bite into", "cn": "被咬开", "result_en": "bitten interior", "result_cn": "咬开的断面", "hand": True, "shot": "特写", "payoff": True},
    {"triggers": ("航拍",), "en": "aerial harvest", "cn": "成片铺开", "result_en": "crop closeup", "result_cn": "作物清楚", "hand": False, "shot": "远景", "payoff": False},
    {"triggers": ("摘下", "采摘", "摘"), "en": "pick by hand", "cn": "从植株上摘下", "result_en": "just picked", "result_cn": "刚摘下的主体", "hand": True, "shot": "特写", "payoff": False},
    {"triggers": ("捧起", "捧"), "en": "hold in hands", "cn": "被捧起", "result_en": "handful", "result_cn": "捧起的主体", "hand": True, "shot": "特写", "payoff": False},
    {"triggers": ("打开",), "en": "open", "cn": "被打开", "result_en": "opened interior", "result_cn": "打开后的内里", "hand": True, "shot": "特写", "payoff": False},
    {"triggers": ("挂满", "挂着"), "en": "hanging", "cn": "挂在植株上", "result_en": "hanging closeup", "result_cn": "挂着的主体", "hand": False, "shot": "特写", "payoff": False},
)
_NO_TEXT = "不出现任何文字、数字和标牌"
_QUERY_NEGATIVES = ["supermarket", "bottle", "packaged", "candy", "text", "logo", "city"]


def _best_subject(text: str):
    found = []
    for spec in _VISUAL_SUBJECTS:
        at = text.find(spec[0])
        if at >= 0:
            found.append((len(spec[0]), -at, spec))
    if not found:
        return None
    found.sort(reverse=True)
    return found[0][2]


def _trigger_at(text: str, trigger: str) -> int:
    start = 0
    while True:
        at = text.find(trigger, start)
        if at < 0:
            return -1
        if trigger == "摘" and at > 0 and text[at - 1] == "采":
            start = at + len(trigger)
            continue
        return at


def _best_action(text: str):
    hits = []
    for spec in _VISUAL_ACTIONS:
        positions = [_trigger_at(text, trigger) for trigger in spec["triggers"]]
        positions = [pos for pos in positions if pos >= 0]
        if positions:
            hits.append((min(positions), spec))
    payoffs = [item for item in hits if item[1]["payoff"]]
    pool = payoffs or hits
    if not pool:
        return None
    pool.sort(key=lambda item: item[0])
    return pool[0][1]


def _shot_anchor(shot: str, sentence: str, anchor: str, binding: str, opening: bool = False) -> Dict[str, Any]:
    return {
        "sentence": sentence,
        "anchor": anchor,
        "shot_type": shot,
        "binding_terms": binding,
        "key_number": "",
        "strict_bindable": True,
        "locked": True,
        "opening": opening,
    }


def _query(text: str, sentence: str, intent: str, master: str, master_en: str) -> Dict[str, Any]:
    words = [part for part in text.split() if part]
    return {
        "query": text,
        "sentence": sentence,
        "intent": intent,
        "keywords": words,
        "fallbacks": [" ".join(words[:3]), " ".join(words[:2]) + " closeup"],
        "negatives": list(_QUERY_NEGATIVES),
        "master_type": master,
        "master_en": master_en,
    }


def _compose_opening(subject, action) -> Dict[str, Any]:
    _trigger, en, visual, setting_cn, setting_en, master = subject
    verb_en = action["en"]
    verb_cn = action["cn"]
    hand = bool(action["hand"])
    shot = action["shot"]
    intent = f"{en.split()[0]}_{verb_en.split()[0]}"
    opening_sentence = f"{visual}{verb_cn}"
    result_sentence = f"{visual}{action['result_cn']}"
    place_sentence = f"{setting_cn}里的{visual}"
    if hand:
        opening_anchor = (
            f"{shot}：一只结构完整的手部把{visual}{verb_cn}，"
            f"{visual}占画面主体，{_NO_TEXT}"
        )
        repeat_anchor = f"特写：同一只结构完整的手部再次把{visual}{verb_cn}，{_NO_TEXT}"
        opening_binding = f"{visual}、{verb_cn}、手部"
    else:
        opening_anchor = f"{shot}：{setting_cn}里的{visual}{verb_cn}，{_NO_TEXT}，无手部"
        repeat_anchor = f"远景：{setting_cn}里再次看到{visual}，{_NO_TEXT}，无手部"
        opening_binding = f"{visual}、{setting_cn}"
    anchors = [
        _shot_anchor(shot, opening_sentence, opening_anchor, opening_binding, opening=True),
        _shot_anchor("中景", place_sentence, f"中景：{place_sentence}清楚，{_NO_TEXT}，无手部", f"{visual}、{setting_cn}"),
        _shot_anchor("特写", result_sentence, f"特写：{result_sentence}占满画面，{_NO_TEXT}", f"{visual}、{action['result_cn']}"),
        _shot_anchor("远景", place_sentence, f"远景：{setting_cn}，{visual}清楚，{_NO_TEXT}，无手部", f"{setting_cn}、{visual}"),
        _shot_anchor("特写" if hand else "远景", opening_sentence, repeat_anchor, opening_binding),
    ]
    queries = [
        _query(f"{en} {verb_en} closeup", opening_sentence, intent, master, en),
        _query(f"{en} {setting_en}", place_sentence, intent, master, setting_en),
        _query(f"{en} {action['result_en']}", result_sentence, intent, master, en),
        _query(f"{setting_en} {en}", place_sentence, intent, master, setting_en),
        _query(f"{verb_en} {en} closeup", opening_sentence, intent, master, en),
    ]
    return {
        "kind": intent,
        "scene": f"只拍{visual}和这一下动作，场景是{setting_cn}，不出现地名标牌、碉楼、青稞或无关地貌",
        "anchors": anchors,
        "queries": queries,
    }


def opening_visual(title: str, action: str) -> Optional[Dict[str, Any]]:
    """按当天这句开场配画面。主体或动作对不上已知叫法时不配，避免套错品种。"""
    action_text = strip_untrusted_metrics(action)
    title_text = strip_untrusted_metrics(title)
    subject = _best_subject(f"{action_text} {title_text}")
    verb = _best_action(action_text) or _best_action(title_text)
    if not subject or not verb:
        return None
    return _compose_opening(subject, verb)


def direction_card(brief: Dict[str, Any], opening_action: str = "") -> Dict[str, str]:
    card = {
        "method": METHOD,
        "boundary": BOUNDARY,
        "report_day": str(brief.get("day") or ""),
    }
    action = strip_untrusted_metrics(opening_action)
    if action and not contains_untrusted_metric(action):
        card["opening_action"] = action[:80]
        emotion = strip_untrusted_metrics(str(brief.get("emotion") or ""))
        if emotion:
            card["emotion"] = emotion[:40]
    return card
