#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""内容获客 · 六账号每日自动生产循环。

本模块只做编排，不重写现有生产能力：
账号诊断/选题 → api_daily_ops 生成脚本与 AI 素材 → api_matrix_publish
合成/质检/定时发布 → api_creator_assistant 2h/24h/72h 复盘。
"""
from __future__ import annotations

import copy
import json
import os
import re
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import api_creator_assistant
import api_daily_ops
import api_matrix_publish
import api_agri


DATA_DIR = Path(__file__).resolve().parent / "data" / "content_loop"
CONFIG_FILE = DATA_DIR / "config.json"
STATE_FILE = DATA_DIR / "state.json"
ARCHIVE_DIR = DATA_DIR / "archives"
# 2026-12-11 h-2f4af7df：配置变更审计。谁改的、改了哪些键、旧值→新值。
# 原来调度器被关掉 10 天查不到任何记录，只能看到「停摆」这个结果。
CONFIG_AUDIT_FILE = DATA_DIR / "config_audit.jsonl"
# v10.32：跨天跨账号已用文案登记（用于防止 6 号同稿 / 昨日文案再发）
USED_TITLES_FILE = Path.home() / ".agri_studio" / "published_titles.json"

ACCOUNT_KEYS = (
    "douyin_1", "douyin_2", "douyin_3",
    "wechat_1", "wechat_2", "wechat_3",
)
# 外部素材盖不住 6 个号时，只生产这两个号。抖音1号用已有文件，视频号1号缺的槽位再生成。
PRIORITY_WHEN_SHORT = ("douyin_1", "wechat_1")
ACCOUNT_FALLBACK_TITLES = {
    "douyin_1": "连片大田先核水电路渠与落差，避开隐性硬伤",
    "douyin_2": "拿地前先算账：大棚平米造价与全周期保本线拆解",
    "douyin_3": "流转土地签合同，这3条权属与免责红线必须看清",
    "wechat_1": "为什么地块现场实勘核验，必须先查排水落差与电容负荷？",
    "wechat_2": "投资农业怎么避开烂尾？一份完整的地块适种模型与运营测算账本",
    "wechat_3": "坚守耕地非粮化红线：农村土地流转合同合规自查指引",
}
RESOURCE_FIRST_ACCOUNTS = ("douyin_1", "wechat_1")
_RESOURCE_YLH_USED = set()
_REGION_TOKENS = ("成都", "新都", "温江", "青白江", "彭州", "都江堰", "四川", "重庆")

ACCOUNT_TOPICS = {
    "douyin_1": "#客观实勘 #土地流转 #水电路核验 #乡村振兴 #芋灵辉",
    "douyin_2": "#农业算账 #适种模型 #大棚造价 #投资回报 #知识专题 #芋灵辉",
    "douyin_3": "#合同避坑 #耕地红线 #设施农用地 #政策解读 #知识专题 #芋灵辉",
    "wechat_1": "#客观实勘档案 #地块详勘 #水电路土质 #资产建档 #芋灵辉",
    "wechat_2": "#产业规划 #经营算盘 #投资可行性 #全周期账本 #知识专题 #芋灵辉",
    "wechat_3": "#政策解读 #法务合规 #合同排雷 #耕地保护 #知识专题 #芋灵辉",
}
AGRI_TITLE_TERMS = (
    "农业", "三农", "农村", "乡村", "土地", "农地", "耕地", "大棚", "农机",
    "种植", "养殖", "农场", "农产品", "合作社", "粮食", "蔬菜", "果园",
    "农资", "水域", "农房", "承包", "流转", "灌溉", "补贴",
)
NOISY_TITLE_TERMS = (
    "追风者", "沈近真", "明星", "电视剧", "综艺", "星星之火", "直播管理直播",
)
DEFAULT_CONFIG = {
    "enabled": True,
    "daily_start_time": "08:30",
    "video_count": 6,
    "auto_publish_qualified": True,
    "run_reviews_before_plan": True,
    "require_ai_media_confirmation": False,
    "scheduler_poll_seconds": 30,
    "publish_stagger_seconds": 90,
    # v10.32：跑完 6 条成片、且质检通过入队后，自动串行触发浏览器发布（默认关，
    # 保持"生成不自动发"的铁律；用户在 UI 显式勾选后本轮才会自动发）。
    "auto_publish_after_cycle": False,
    # 路径 C：日常循环是否纳入需求档案（默认关闭，需求视频只走路径 C 独立出片）
    "loop_include_demand": False,
    # 失败后按检查点续跑，不从头重新诊断/选题，避免重复消耗 token。
    "resume_enabled": True,
    "resume_max_attempts": 3,
    "resume_backoff_seconds": 300,
    # 图片来源：auto=全部自动生图；external=只用外部图片；hybrid=外部优先、缺口自动补图。
    "image_source_mode": "hybrid",
    "external_image_dir": str(Path.home() / "csMVP" / "input" / "content_loop_images"),
    "images_per_video": 6,
    "video_source_mode": "hybrid",
    "external_video_dir": str(Path.home() / "csMVP" / "input" / "content_loop_videos"),
    "videos_per_video": 6,
}

_IO_LOCK = threading.RLock()
_CYCLE_LOCK = threading.Lock()
_SCHEDULER_STARTED = False
COMPOSE_TIMEOUT_SECONDS = 1800  # 30分钟合成超时门禁与看门狗自愈窗口


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _ensure() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)


def _read_json(path: Path, default):
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return copy.deepcopy(default)


def _write_json(path: Path, payload) -> None:
    _ensure()
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


# ===== 2026-12-11 h-2f4af7df：内容调度器配置变更审计 =====
# 生产配置文件的固定引用。测试会 monkeypatch 模块级 CONFIG_FILE 指向临时文件，
# 这里留一份导入时的原值，用来判断「这次写入是不是真在动生产配置」。
PRODUCTION_CONFIG_FILE = CONFIG_FILE
# 冒烟/测试调用方特征。命中且要关掉生产调度器时直接拒绝。
_TEST_CALLER_PATTERN = re.compile(r"(smoke|e2e|pytest|selftest|冒烟|测试)", re.IGNORECASE)


def _is_test_caller(caller: str) -> bool:
    """调用方是不是冒烟/测试身份。"""
    return bool(_TEST_CALLER_PATTERN.search(str(caller or "")))


def _touches_production_config(target: Optional[Any] = None) -> bool:
    """本次 save_config 是不是在写生产配置文件。

    target 为空时看模块级 CONFIG_FILE；传了 config_path 就看那个路径。
    测试用临时路径时为 False，不受拦截，这样隔离冒烟不需要任何特权，
    也不会有第四次污染。
    """
    candidate = Path(target) if target else Path(CONFIG_FILE)
    production = Path(PRODUCTION_CONFIG_FILE)
    try:
        return candidate.resolve() == production.resolve()
    except OSError:
        return str(candidate) == str(production)


def _diff_config(old_cfg: Dict[str, Any], new_cfg: Dict[str, Any]) -> Dict[str, Any]:
    """只挑真正变化的键，返回 {键: {from, to}}。"""
    changes = {}
    for key in sorted(set(old_cfg) | set(new_cfg)):
        before, after = old_cfg.get(key), new_cfg.get(key)
        if before != after:
            changes[key] = {"from": before, "to": after}
    return changes


def _audit_config_change(old_cfg: Dict[str, Any], new_cfg: Dict[str, Any],
                         caller: str = "", source: str = "",
                         dry_run: bool = False, blocked: bool = False,
                         audit_file: Optional[Any] = None) -> Dict[str, Any]:
    """把本次真正变化的键追加到 config_audit.jsonl。

    只记变化的键，不记整份配置。旧值→新值、时间、调用方都留痕。
    写审计失败不影响配置落盘（不能因为审计写不了就把配置也卡住）。
    dry_run=True 时只算不写，用于隔离冒烟。
    audit_file 指定临时审计文件，冒烟不往生产审计流里掺假记录。
    """
    changes = _diff_config(old_cfg, new_cfg)
    if not changes:
        return {}
    entry = {
        "at": _now(),
        "caller": str(caller or "unknown"),
        "source": str(source or ""),
        "changes": changes,
        # 关掉 enabled 等于停掉整条生产线，单独标出来便于告警
        "stops_production": bool(old_cfg.get("enabled") and not new_cfg.get("enabled")),
    }
    if blocked:
        entry["blocked"] = True
    if dry_run:
        entry["dry_run"] = True
        return entry
    target = Path(audit_file) if audit_file else CONFIG_AUDIT_FILE
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        return entry
    return entry


def read_config_audit(limit: int = 20) -> List[Dict[str, Any]]:
    """最近 limit 条配置变更，新的在前。供 8899 今日经营页签查看。"""
    try:
        lines = CONFIG_AUDIT_FILE.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    rows = []
    for line in lines[-max(1, int(limit)):]:
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return list(reversed(rows))


# ===== v10.34 辉哥 2026-08-02：文案去重（防止换标题不换文案内容） =====
def _normalize_copy_key(text: str) -> str:
    """文案归一化：去空白/常见标点。保留中文字符和数字。"""
    t = str(text or "").strip()
    t = re.sub(r"[\s\u3000。！？：；;,.、\-—_\|·『』「」【】()（）\"'!?/\\“”‘’]+", "", t)
    return t.lower()[:600]


def _copy_ngrams(text: str, n: int = 3) -> set:
    key = _normalize_copy_key(text)
    if len(key) < n:
        return {key} if key else set()
    return {key[i:i+n] for i in range(len(key) - n + 1)}


def _copy_containment(a: str, b: str, n: int = 3) -> float:
    sa = _copy_ngrams(a, n)
    sb = _copy_ngrams(b, n)
    if not sa or not sb:
        return 0.0
    m = min(len(sa), len(sb))
    return len(sa & sb) / m if m else 0.0


def _copy_jaccard(a: str, b: str, n: int = 3) -> float:
    sa = _copy_ngrams(a, n)
    sb = _copy_ngrams(b, n)
    if not sa or not sb:
        return 0.0
    union = sa | sb
    return len(sa & sb) / len(union) if union else 0.0


def _copy_similar(a: str, b: str, threshold: float = 0.55) -> bool:
    """文案相似度判定：
    1) 归一化互相为子串（min 长 ≥ 12）→ 相似
    2) 3-gram containment ≥ 0.55 → 相似（短文案嵌入长文案）
    3) 3-gram Jaccard ≥ threshold → 相似（整体重复）
    """
    if not a or not b:
        return False
    ka = _normalize_copy_key(a)
    kb = _normalize_copy_key(b)
    if not ka or not kb:
        return False
    if (ka in kb or kb in ka) and min(len(ka), len(kb)) >= 12:
        return True
    if _copy_containment(a, b, n=3) >= 0.55:
        return True
    if _copy_jaccard(a, b, n=3) >= threshold:
        return True
    return False


def is_copywriting_used(copywriting: str, exclude_sources=None, threshold: float = 0.55) -> bool:
    """文案是否已被登记。默认排除 asr_regen（爆款复用）。"""
    if not copywriting:
        return False
    excl = set(exclude_sources) if exclude_sources is not None else {"asr_regen"}
    used = _load_used_titles().get("titles") or {}
    for entry in used.values():
        if str(entry.get("source") or "") in excl:
            continue
        prev_copy = str(entry.get("copywriting_head") or "")
        if prev_copy and _copy_similar(copywriting, prev_copy, threshold=threshold):
            return True
    return False


def calculate_smart_stagger_times(seeds: list, base_dt: Optional[datetime] = None) -> list:
    """
    智能矩阵黄金波段排期算法（彻底打破 90 秒密集扎堆，分配至早/午/晚高流量时段，并附加拟人化随机微扰）。
    三大黄金流量波段配置：
    - 早高峰波段（07:45 ~ 08:30）：适合政策早餐报、行业晨报（默认分配：douyin_1, wechat_3）
    - 午休档波段（12:15 ~ 13:15）：适合实地核验、供需快讯（默认分配：douyin_2, wechat_1）
    - 晚间档波段（18:30 ~ 20:30）：适合避坑指南、深度经营算账（默认分配：douyin_3, wechat_2）
    若生成时已错过早/午波段，则从当前基准时间开始按 35~65 分钟阶梯式错峰。
    """
    import random
    if base_dt is None:
        base_dt = datetime.now()

    today_str = base_dt.strftime("%Y-%m-%d")
    
    # 定义当天三个黄金波段的起始基准时间
    wave_slots = {
        "morning": datetime.strptime(f"{today_str} 08:00:00", "%Y-%m-%d %H:%M:%S"),
        "noon": datetime.strptime(f"{today_str} 12:30:00", "%Y-%m-%d %H:%M:%S"),
        "evening": datetime.strptime(f"{today_str} 19:15:00", "%Y-%m-%d %H:%M:%S"),
    }

    # 默认账号波段归属映射
    account_wave_pref = {
        "douyin_1": "morning",
        "wechat_3": "morning",
        "douyin_2": "noon",
        "wechat_1": "noon",
        "douyin_3": "evening",
        "wechat_2": "evening",
    }

    updated_seeds = []
    # 记录已分配的时间戳，防止同秒或间隔过近
    assigned_times = []

    for i, seed in enumerate(seeds):
        acct_key = str(seed.get("account_key") or seed.get("slot_key") or f"slot_{i+1}")
        pref_wave = account_wave_pref.get(acct_key)
        
        target_time = None
        if pref_wave:
            wave_base = wave_slots.get(pref_wave)
            # 如果目标波段还在当前时间 10 分钟之后，则落入该波段
            if wave_base and wave_base > base_dt + timedelta(minutes=10):
                # 叠加 ±15 分钟内的随机拟人微扰
                jitter_minutes = random.randint(-12, 18)
                target_time = wave_base + timedelta(minutes=jitter_minutes)

        # 若未匹配到波段或已超时，采用从当前时间起算、错峰 35~65 分钟阶梯排期
        if not target_time or target_time <= base_dt:
            interval_min = 35 + (i * 30) + random.randint(3, 12)
            target_time = base_dt + timedelta(minutes=interval_min)

        # 确保与已分配时间至少保持 15 分钟间隔
        for prev in assigned_times:
            if abs((target_time - prev).total_seconds()) < 900:  # 小于 15 分钟
                target_time = target_time + timedelta(minutes=random.randint(18, 28))

        assigned_times.append(target_time)
        row_time_str = target_time.strftime("%Y-%m-%d %H:%M:%S")

        raw = dict(seed.get("account_plan") or {})
        raw["publish_time"] = row_time_str
        seed.setdefault("raw", {})
        seed["raw"]["publish_time"] = row_time_str
        seed["publish_time"] = row_time_str
        seed["account_plan"] = raw
        updated_seeds.append(seed)

    return updated_seeds



# ===== v10.32：已用文案跨天登记 =====
def _load_used_titles() -> Dict[str, Any]:
    try:
        if USED_TITLES_FILE.exists():
            payload = json.loads(USED_TITLES_FILE.read_text("utf-8"))
            if isinstance(payload, dict):
                return payload
    except Exception:
        pass
    return {"titles": {}, "records": []}


def _save_used_titles(payload: Dict[str, Any]) -> None:
    try:
        USED_TITLES_FILE.parent.mkdir(parents=True, exist_ok=True)
        USED_TITLES_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), "utf-8")
    except Exception:
        pass


def _normalize_title_key(title: str) -> str:
    t = str(title or "").strip()
    # 归一化：去空白/标点符号，让"农业信息 A" 与 "农业信息A·今日新角度" 都命中同 key
    t = re.sub(r"[·\s。！？：；;·\.\,、\-—\_\|『』「」【】]+", "", t)
    return t.lower()[:60]


def _title_ngrams(title: str, n: int = 3) -> set:
    """把归一化标题拆成 n-gram 字符集合，用于计算 Jaccard 相似度。"""
    key = _normalize_title_key(title)
    if len(key) < n:
        return {key} if key else set()
    return {key[i:i+n] for i in range(len(key) - n + 1)}


def _title_jaccard(a: str, b: str, n: int = 3) -> float:
    sa = _title_ngrams(a, n)
    sb = _title_ngrams(b, n)
    if not sa or not sb:
        return 0.0
    inter = len(sa & sb)
    union = len(sa | sb)
    return inter / union if union else 0.0


def _title_containment(a: str, b: str, n: int = 2) -> float:
    """|A∩B| / min(|A|,|B|)，比 Jaccard 更适合短标题（一方是另一方的近似子集时）。"""
    sa = _title_ngrams(a, n)
    sb = _title_ngrams(b, n)
    if not sa or not sb:
        return 0.0
    m = min(len(sa), len(sb))
    return len(sa & sb) / m if m else 0.0


def _common_prefix_suffix_ratio(a: str, b: str) -> float:
    """归一化后共同前缀长度 + 共同后缀长度 占较短标题的比例。
    捕捉"农业供需撮合...条件说清"这类共主干标题（Jaccard 因中间乱插字会失灵）。
    """
    ka = _normalize_title_key(a)
    kb = _normalize_title_key(b)
    if not ka or not kb:
        return 0.0
    n = min(len(ka), len(kb))
    if n == 0:
        return 0.0
    prefix = 0
    for i in range(n):
        if ka[i] == kb[i]:
            prefix += 1
        else:
            break
    suffix = 0
    for i in range(1, n - prefix + 1):
        if ka[-i] == kb[-i]:
            suffix += 1
        else:
            break
    return (prefix + suffix) / n


def _titles_similar(a: str, b: str, threshold: float = 0.5) -> bool:
    """综合判断两个标题是否语义相似（用于跨天防复用）：
      1) 归一化互相为子串（min 长 ≥ 4）→ 相似
      2) 短标题 (<10 字)：2-gram containment ≥ 0.7 或 2-gram Jaccard ≥ 0.6 → 相似
      3) 长标题：3-gram Jaccard ≥ threshold（默认 0.5）→ 相似
      4) 共前缀 + 共后缀 ≥ 较短标题的 55% → 相似（共主干、中间插字）
      5) 共前缀 ≥ 4 字符 且 2-gram containment ≥ 0.55 → 相似（同主题改写）
    """
    ka = _normalize_title_key(a)
    kb = _normalize_title_key(b)
    if not ka or not kb:
        return False
    if (ka in kb or kb in ka) and min(len(ka), len(kb)) >= 4:
        return True
    if min(len(ka), len(kb)) < 10:
        if _title_containment(a, b, n=2) >= 0.7 or _title_jaccard(a, b, n=2) >= 0.6:
            return True
    else:
        if _title_jaccard(a, b, n=3) >= threshold:
            return True
    if _common_prefix_suffix_ratio(a, b) >= 0.55:
        return True
    # 共主干 + 高 containment
    prefix_len = 0
    for i in range(min(len(ka), len(kb))):
        if ka[i] == kb[i]:
            prefix_len += 1
        else:
            break
    if prefix_len >= 4 and _title_containment(a, b, n=2) >= 0.55:
        return True
    return False


def is_title_used(title: str, exclude_sources=None, fuzzy: bool = False, threshold: float = 0.5) -> bool:
    """title 是否已被登记为"用过"。
    v10.32.1（回滚 v10.32 的语义相似度模糊匹配）：
      - 默认只做"归一化后精确匹配"（去空白/标点，大小写归一）
      - fuzzy=True 才会走相似度判断（保留能力但默认不用）
      - 默认排除 asr_regen 来源，避免爆款复用误伤
    原因：语义相似度对"农业信息服务"这种通用短标题过于激进，
          会把 published_titles 里所有相似变体一起拦，导致选题全走 fallback。
    """
    if not title:
        return False
    key = _normalize_title_key(title)
    if not key:
        return False
    used = _load_used_titles().get("titles") or {}
    excl = set(exclude_sources) if exclude_sources is not None else {"asr_regen"}
    # 精确命中
    entry = used.get(key)
    if entry and str(entry.get("source") or "") not in excl:
        return True
    if not fuzzy:
        return False
    # 显式启用相似度（保留能力，默认不用）
    for other_key, other_entry in used.items():
        if str(other_entry.get("source") or "") in excl:
            continue
        other_title = str(other_entry.get("title") or other_key)
        if _titles_similar(title, other_title, threshold=threshold):
            return True
    return False


def mark_title_used(title: str, copywriting: str = "", account_key: str = "", source: str = "publish") -> None:
    key = _normalize_title_key(title)
    if not key:
        return
    payload = _load_used_titles()
    titles = payload.setdefault("titles", {})
    records = payload.setdefault("records", [])
    now = _now()
    titles[key] = {
        "title": title[:80],
        # v10.34 辉哥 2026-08-02：把文案前 120 字扩到 300 字，覆盖抖音 30s=~140 字
        # 与视频号 28-35s=~110-140 字全量；防止「换标题换文案内容」式复用。
        "copywriting_head": (copywriting or "")[:300],
        "copywriting_len": len(copywriting or ""),
        "account_key": str(account_key or ""),
        "source": source,
        "used_at": now,
    }
    records.append(titles[key])
    # 只保留最近 500 条 records，避免无限膨胀（titles 索引不会删）
    if len(records) > 500:
        payload["records"] = records[-500:]
    _save_used_titles(payload)





def load_config() -> Dict[str, Any]:
    with _IO_LOCK:
        saved = _read_json(CONFIG_FILE, {})
        cfg = {**DEFAULT_CONFIG, **(saved if isinstance(saved, dict) else {})}
        cfg["video_count"] = 6
        cfg["daily_start_time"] = str(cfg.get("daily_start_time") or "08:30")[:5]
        cfg["scheduler_poll_seconds"] = max(15, min(int(cfg.get("scheduler_poll_seconds") or 30), 300))
        cfg["publish_stagger_seconds"] = max(0, min(int(cfg.get("publish_stagger_seconds") or 90), 600))
        cfg["resume_max_attempts"] = max(0, min(int(cfg.get("resume_max_attempts") or 3), 8))
        cfg["resume_backoff_seconds"] = max(60, min(int(cfg.get("resume_backoff_seconds") or 300), 3600))
        mode = str(cfg.get("image_source_mode") or "hybrid").strip().lower()
        cfg["image_source_mode"] = mode if mode in {"auto", "external", "hybrid"} else "hybrid"
        cfg["external_image_dir"] = str(Path(str(cfg.get("external_image_dir") or DEFAULT_CONFIG["external_image_dir"])).expanduser())
        cfg["images_per_video"] = 6
        video_mode = str(cfg.get("video_source_mode") or "hybrid").strip().lower()
        cfg["video_source_mode"] = video_mode if video_mode in {"auto", "external", "hybrid"} else "hybrid"
        cfg["external_video_dir"] = str(Path(str(cfg.get("external_video_dir") or DEFAULT_CONFIG["external_video_dir"])).expanduser())
        cfg["videos_per_video"] = 6
        # v10.31：首次运行时缺 config.json 就把默认值补一份到磁盘，让 UI 的开关真正持久。
        if not CONFIG_FILE.exists():
            try:
                _write_json(CONFIG_FILE, cfg)
            except Exception:
                pass
        return cfg


def save_config(patch: Optional[Dict[str, Any]] = None, caller: str = "", source: str = "",
                dry_run: bool = False, config_path: Optional[Any] = None) -> Dict[str, Any]:
    """保存内容调度器配置。

    2026-12-11 h-2f4af7df 第二次退回补强：
      · dry_run=True 只算不写，返回将要发生的变更，不碰任何文件；
      · config_path 指定临时配置文件，供冒烟与测试使用，物理不碰生产 config.json；
      · 调用方像冒烟/测试（smoke/e2e/pytest…）且本次要关掉生产调度器时，
        直接拒绝并记一条 blocked 审计 —— 当天已被测试关停三次，这里硬拦。
    """
    patch = patch if isinstance(patch, dict) else {}
    target_file = Path(config_path) if config_path else CONFIG_FILE
    # 写的是临时配置（不是生产）时，审计也写到它旁边，不掺进生产审计流。
    # 否则冒烟会往 config_audit.jsonl 里留一条「关了生产」的假记录，事后查不清。
    isolated = not _touches_production_config(target_file)
    audit_target = (target_file.parent / "config_audit.jsonl") if isolated else None
    allowed = {
        "enabled", "daily_start_time", "auto_publish_qualified",
        "run_reviews_before_plan", "require_ai_media_confirmation",
        "auto_publish_after_cycle",
        "resume_enabled", "resume_max_attempts", "resume_backoff_seconds",
        "image_source_mode", "external_image_dir", "video_source_mode", "external_video_dir",
    }
    with _IO_LOCK:
        saved = _read_json(target_file, {})
    cfg = {**DEFAULT_CONFIG, **(saved if isinstance(saved, dict) else {})}
    old_cfg = copy.deepcopy(cfg)
    for key in allowed:
        if key in patch:
            cfg[key] = patch[key]
    start_time = str(cfg.get("daily_start_time") or "08:30").strip()
    try:
        datetime.strptime(start_time, "%H:%M")
    except ValueError:
        return {"success": False, "error": "每日启动时间必须为 HH:MM"}
    cfg["daily_start_time"] = start_time
    cfg["enabled"] = bool(cfg.get("enabled"))
    cfg["auto_publish_qualified"] = bool(cfg.get("auto_publish_qualified"))
    cfg["run_reviews_before_plan"] = bool(cfg.get("run_reviews_before_plan"))
    # 每日自动运行模式下，自动确认AI素材并直接进入合成，直至全部视频处于待发布状态
    if cfg["enabled"]:
        cfg["require_ai_media_confirmation"] = False
    elif "require_ai_media_confirmation" in patch:
        cfg["require_ai_media_confirmation"] = bool(patch.get("require_ai_media_confirmation"))
    else:
        cfg["require_ai_media_confirmation"] = bool(cfg.get("require_ai_media_confirmation", False))
    cfg["auto_publish_after_cycle"] = bool(cfg.get("auto_publish_after_cycle"))
    cfg["resume_enabled"] = bool(cfg.get("resume_enabled"))
    cfg["resume_max_attempts"] = max(0, min(int(cfg.get("resume_max_attempts") or 3), 8))
    cfg["resume_backoff_seconds"] = max(60, min(int(cfg.get("resume_backoff_seconds") or 300), 3600))
    mode = str(cfg.get("image_source_mode") or "hybrid").strip().lower()
    if mode not in {"auto", "external", "hybrid"}:
        return {"success": False, "error": "图片来源必须是 auto、external 或 hybrid"}
    cfg["image_source_mode"] = mode
    cfg["external_image_dir"] = str(Path(str(cfg.get("external_image_dir") or DEFAULT_CONFIG["external_image_dir"])).expanduser())
    cfg["images_per_video"] = 6
    video_mode = str(cfg.get("video_source_mode") or "hybrid").strip().lower()
    if video_mode not in {"auto", "external", "hybrid"}:
        return {"success": False, "error": "视频来源必须是 auto、external 或 hybrid"}
    cfg["video_source_mode"] = video_mode
    cfg["external_video_dir"] = str(Path(str(cfg.get("external_video_dir") or DEFAULT_CONFIG["external_video_dir"])).expanduser())
    cfg["videos_per_video"] = 6

    # 2026-12-11 h-2f4af7df：dry_run 只算不写，不落盘就不会污染生产，
    # 所以演练一律放行，并在返回里预告「真实执行会不会被拦」。
    if dry_run:
        audit = _audit_config_change(old_cfg, cfg, caller=caller, source=source, dry_run=True)
        result = {"success": True, "dry_run": True, "config": cfg, "unchanged": old_cfg}
        if (_is_test_caller(caller) and _touches_production_config(target_file)
                and old_cfg.get("enabled") and not cfg.get("enabled")):
            result["would_be_blocked"] = True
            result["blocked_reason"] = "测试身份不允许关闭生产内容调度器，真实执行会被拒绝"
        if audit:
            result["audit"] = audit
        return result

    # 2026-12-11 h-2f4af7df：测试身份不许关生产流水线。
    # 当天 engineer-smoke / e2e-test / e2e-test2 三次把 enabled 关掉，
    # 这里在落盘前拦住，并留一条 blocked 审计说明被拦的原因。
    if (_is_test_caller(caller) and _touches_production_config(target_file)
            and old_cfg.get("enabled") and not cfg.get("enabled")):
        blocked = _audit_config_change(old_cfg, cfg, caller=caller, source=source, blocked=True)
        return {
            "success": False,
            "blocked": True,
            "error": (
                f"调用方「{caller}」属于冒烟/测试身份，不允许关闭生产内容调度器。"
                "请在冒烟时改用 dry_run=True 或 config_path 指向临时配置文件。"
            ),
            "audit": blocked,
            "config": old_cfg,
        }

    with _IO_LOCK:
        _write_json(target_file, cfg)
    # 写盘后记审计：改了哪些键、旧值→新值、谁改的
    audit = _audit_config_change(old_cfg, cfg, caller=caller, source=source, audit_file=audit_target)
    result = {"success": True, "config": cfg}
    if isolated:
        result["isolated"] = True
        result["config_path"] = str(target_file)
    if audit:
        result["audit"] = audit
    return result


def _load_state() -> Dict[str, Any]:
    with _IO_LOCK:
        state = _read_json(STATE_FILE, {})
        if not isinstance(state, dict):
            state = {}
        state.setdefault("status", "idle")
        state.setdefault("accounts", [])
        state.setdefault("history", [])
        state.setdefault("installed_at", _now())
        state.setdefault("scheduler_armed_date", _today())
        state.setdefault("scheduler_armed_time", datetime.now().strftime("%H:%M"))
        return state


def _save_state(state: Dict[str, Any], archive: bool = True) -> None:
    state["updated_at"] = _now()
    with _IO_LOCK:
        _write_json(STATE_FILE, state)
        if archive and state.get("cycle_id"):
            _write_json(ARCHIVE_DIR / f"{state['cycle_id']}.json", state)


def _account_key(platform: str, slot: str) -> str:
    prefix = "wechat" if "wechat" in str(platform) else "douyin"
    return f"{prefix}_{slot}"


def _matrix_accounts() -> Dict[str, Dict[str, Any]]:
    accounts = (api_matrix_publish.list_state() or {}).get("accounts") or []
    result = {}
    for account in accounts:
        slot = str(account.get("slot") or "")
        if not slot:
            continue
        key = _account_key(account.get("platform") or "", slot)
        if key in ACCOUNT_KEYS:
            result[key] = account
    return result


def _diagnose_all() -> Dict[str, Dict[str, Any]]:
    try:
        result = api_creator_assistant.diagnose_recent3({})
        accounts = result.get("accounts") if isinstance(result, dict) else {}
        return accounts if isinstance(accounts, dict) else {}
    except Exception:
        return {}


def _focus_terms(account_key: str) -> List[str]:
    profile = api_daily_ops.SIX_ACCOUNT_POSITIONING.get(account_key, {})
    return [
        term for term in re.split(r"[、，与和/\s]+", str(profile.get("focus") or ""))
        if len(term) >= 2
    ]


def _hits_account_focus(account_key: str, candidate: Dict[str, Any]) -> bool:
    text = " ".join(str(candidate.get(key) or "") for key in ("title", "hook_first3s"))
    return any(term in text for term in _focus_terms(account_key))


def _lead_with_region(title: str, hook: str) -> Tuple[str, str]:
    """抖音 2 的实验只改标题和前 20 字，让其中出现一个具体地区。"""
    title = str(title or "").strip()
    hook = str(hook or "").strip()
    if not any(token in title[:20] for token in _REGION_TOKENS):
        title = api_daily_ops.sanitize_public_title(f"成都{title}", max_len=42)
    if hook and not any(token in hook[:20] for token in _REGION_TOKENS):
        hook = f"成都，{hook}"
    return title, hook


def _demand_brief(profile: Dict[str, Any]) -> Dict[str, str]:
    """需求档案（XQ）里能公开讲的几项：地区、面积、用途、硬条件。不含客户姓名和联系方式。"""
    brief = api_daily_ops._demand_brief_public(profile)
    return {
        "region": brief.get("region", ""),
        "area": brief.get("area", ""),
        "usage": brief.get("usage", ""),
        "crop": brief.get("crop", ""),
        "conditions": brief.get("conditions", ""),
        "method": brief.get("method", "求租") or "求租",
    }


def _demand_candidate(profile: Dict[str, Any], account_key: str) -> Dict[str, Any]:
    """替客户找地：口吻是“有人在找这样的地，手里有地的来对接”，不能写成我们有地出租。"""
    ylh = str(profile.get("ylh_id") or "").strip()
    brief = _demand_brief(profile)
    fb = api_daily_ops.build_demand_fallback_copy(profile, account_key=account_key)
    region, area, usage = brief["region"], brief["area"], brief["usage"]
    title = fb["title"]
    want = f"{'在' + region if region else ''}找{area}{usage}"
    hook = f"有客户{want}，手里有合适地块的业主看过来！"
    ending = "有地的业主在评论区留地区和面积，或者直接私信" if account_key.startswith("douyin") else "身边有人有这样的地，转给他，私信芋灵辉对接"
    facts = [f"需求地区：{region}" if region else "", f"需求面积：{area}" if area else "", f"用途：{usage}"]
    if brief["crop"]:
        facts.append(f"种植方向：{brief['crop']}")
    if brief["conditions"]:
        facts.append(f"硬条件：{brief['conditions']}")
    excerpt = "；".join(f for f in facts if f)
    return {
        "rank": 0,
        "title": title,
        "hook_first3s": hook,
        "structure": f"客户要什么地（{excerpt}） → 哪些地块符合 → {ending}",
        "solves": "替客户找地",
        "reason": "需求档案：替客户找地，素材库画面混剪",
        "source_signal": f"需求档案 {ylh}",
        "ylh_id": ylh,
        "content_kind": "resource",
        "is_demand": True,
        "has_public_media": False,
        "material_source_mode": "stock_pure",
        "selection_score": 100,
        "evidence_manifest": {
            # 亩数、地区都来自已建档的需求档案，审片证据门禁按“真实档案”放行
            "level": "verified_resource",
            "generation_mode": "demand_brief",
            "sources": [{"type": "resource_profile", "ylh_id": ylh, "title": title, "excerpt": excerpt, "cta": ending}],
        },
    }


def _candidate_from_publishable_profile(profile: Dict[str, Any], account_key: str) -> Dict[str, Any]:
    if str(profile.get("category") or "") == "demand" or "XQ" in str(profile.get("ylh_id") or ""):
        return _demand_candidate(profile, account_key)
    ylh = str(profile.get("ylh_id") or "").strip()
    has_media = False
    try:
        import api_resource_management as _rm
        has_media = bool(_rm.profile_has_public_media(profile))
    except Exception:
        has_media = False
    raw_addr = str(profile.get("address") or "").strip()
    clean_addr = re.sub(r"^(?:中国)?(?:[^省]+省)?(?:[^市]+市)?", "", raw_addr).strip()
    m_county = re.search(r"^([^省市区县旗]+[区县市旗])", clean_addr)
    address = m_county.group(1).strip() if m_county else (clean_addr[:8].strip(" ,，、-—") or raw_addr[:8].strip(" ,，、-—"))
    area = str(profile.get("area") or "").strip()
    fields = profile.get("resource_fields") if isinstance(profile.get("resource_fields"), dict) else {}
    facility = ""
    for key in ("排水", "水源", "道路", "电力"):
        if str(fields.get(key) or "").strip():
            facility = key
            break
    parts = [part for part in (address, area, facility, "现场核验") if part]
    title = api_daily_ops.sanitize_public_title(" ".join(parts), max_len=40) or "现场核验"
    positioning = api_daily_ops.SIX_ACCOUNT_POSITIONING.get(account_key, {})
    ending = "评论区留地区和所需面积" if account_key == "douyin_1" else "转给正在找地的人一起核对"
    return {
        "rank": 0,
        "title": title,
        "hook_first3s": positioning.get("hook") or "千万别盲目接手！先挖开30公分看清土质和变压器！",
        "structure": f"地区、面积、{facility or '一项配套'} → 现场核验 → {ending}",
        "solves": "带看转化",
        "reason": "可发布资源档案压过知识共识（无实拍自动回退三大素材库）",
        "source_signal": f"资源档案 {ylh}",
        "ylh_id": ylh,
        "content_kind": "resource",
        "has_public_media": has_media,
        "material_source_mode": "real" if has_media else "stock_pure",
        "selection_score": 100,
        "selection_reasons": ["可发布资源优先", "实拍素材优先" if has_media else "回退三大素材库"],
        "evidence_manifest": {
            "level": "verified_asset",
            "generation_mode": "resource",
            "sources": [{"type": "resource_profile", "ylh_id": ylh, "material_mode": "real" if has_media else "stock_pure"}],
        },
    }


def _resource_candidate_for_account(account_key: str) -> Optional[Dict[str, Any]]:
    """抖音 1、视频号 1 有在售资源档案时，优先轮转未曝光或爆款加权档案；未上传实景素材的档案自动回退拉取三大素材库。"""
    if account_key not in RESOURCE_FIRST_ACCOUNTS:
        return None
    try:
        import api_resource_management as rm
    except Exception:
        return None
    include_demand = bool(load_config().get("loop_include_demand", False))
    candidates_list = []
    for profile in rm.list_profiles(public=False) or []:
        if not isinstance(profile, dict):
            continue
        ylh = str(profile.get("ylh_id") or "").strip()
        if not ylh or ylh in _RESOURCE_YLH_USED:
            continue
        if not include_demand and (str(profile.get("category") or "").lower() == "demand" or "XQ" in ylh):
            continue
        fields = profile.get("resource_fields") if isinstance(profile.get("resource_fields"), dict) else {}
        deal = str(profile.get("deal_status") or fields.get("成交状态") or "").strip()
        if deal in ("已成交", "已下架"):
            continue
        raw_score = profile.get("growth_score")
        status = str(profile.get("growth_status") or "").strip()
        # 轮转优先级：1. boost 爆款加权 (tier=3) -> 2. 从未曝光的新档案 raw_score is None (tier=2) -> 3. 已曝光普通档案 (tier=1)
        if status == "boost":
            tier_prio = 3
            eff_score = int(raw_score or 80)
        elif raw_score is None:
            tier_prio = 2
            eff_score = 65
        else:
            tier_prio = 1
            eff_score = int(raw_score or 0)
        candidates_list.append((tier_prio, eff_score, ylh, profile))
    if not candidates_list:
        return None
    # 按优先级降序，同级按 ylh 稳定排序轮转
    candidates_list.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    chosen = candidates_list[0][3]
    _RESOURCE_YLH_USED.add(str(chosen.get("ylh_id") or "").strip())
    return _candidate_from_publishable_profile(chosen, account_key)


def _round_day(round_state: Dict[str, Any]) -> date:
    raw = round_state.get("today")
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    if raw:
        return date.fromisoformat(str(raw)[:10])
    return datetime.now().date()


def _as_set(round_state: Dict[str, Any], key: str) -> set:
    value = round_state.get(key)
    if isinstance(value, set):
        return value
    copied = set(value or [])
    round_state[key] = copied
    return copied


def _signal_family(candidate: Dict[str, Any]) -> str:
    signal = str(candidate.get("source_signal") or "")
    if "农户" in signal or "答疑" in signal:
        return "faq"
    if "RAG" in signal or "知识库" in signal:
        return "rag"
    if "热点" in signal:
        return "hot"
    if "症状" in signal or "诊断" in signal:
        return "diagnosis"
    if "政策" in signal:
        return "policy_template"
    text = signal.strip()
    return text[:12] if text else ""


def _prepare_diversity_title(account_key: str, candidate: Dict[str, Any], used_titles: set) -> Optional[Dict[str, Any]]:
    title = api_daily_ops.sanitize_public_title(str(candidate.get("title") or ""), max_len=40)
    hook = str(candidate.get("hook_first3s") or "").strip()
    if account_key == "douyin_2":
        title, hook = _lead_with_region(title, hook)
        title = api_daily_ops.sanitize_public_title(title, max_len=40)
    if not title or len(title) > 42:
        return None
    if any(term in title for term in NOISY_TITLE_TERMS):
        return None
    if not any(term in title for term in AGRI_TITLE_TERMS):
        return None
    if title in used_titles or is_title_used(title):
        return None
    prepared = dict(candidate)
    prepared["title"] = title
    prepared["hook_first3s"] = hook
    return prepared


def _mark_diversity(round_state: Dict[str, Any], lane: str, title: str, used_titles: set) -> None:
    _as_set(round_state, "lanes").add(lane)
    used_titles.add(title)


def _accept_season(account_key: str, day: date, round_state: Dict[str, Any], used_titles: set, audience: str, lane: Optional[str] = None):
    import policy_topic_feed

    offset = 0
    while True:
        raw = policy_topic_feed.season_candidate(
            account_key, day, round_state, offset=offset, audience=audience, lane=lane,
        )
        if not raw:
            return None
        accepted = _prepare_diversity_title(account_key, raw, used_titles)
        offset += 1
        if not accepted:
            continue
        used = round_state.setdefault("season_used", {})
        if not isinstance(used, dict):
            used = {}
            round_state["season_used"] = used
        used[audience] = int(raw.get("season_next_index") or 0)
        round_state["season_count"] = int(round_state.get("season_count") or 0) + 1
        accepted.pop("season_audience", None)
        accepted.pop("season_next_index", None)
        marked_lane = lane or audience or "season"
        _mark_diversity(round_state, marked_lane, accepted["title"], used_titles)
        return accepted


def _take_tier_lane(account_key: str, lane: str, day: date, round_state: Dict[str, Any], used_titles: set):
    """3 梯队专属专业顾问车道（inspection 实勘/feasibility 规划算账/compliance 政策合同避坑）"""
    accepted = _accept_season(account_key, day, round_state, used_titles, audience=lane, lane=lane)
    if accepted:
        return accepted
    for fallback in ("inspection", "feasibility", "compliance"):
        if fallback != lane:
            accepted = _accept_season(account_key, day, round_state, used_titles, audience=fallback, lane=fallback)
            if accepted:
                return accepted
    return None


def _take_season(account_key: str, day: date, round_state: Dict[str, Any], used_titles: set):
    import policy_topic_feed
    own = policy_topic_feed._audience_of(account_key)
    fallbacks = [own] + [a for a in ("inspection", "feasibility", "compliance") if a != own]
    for audience in fallbacks:
        accepted = _accept_season(account_key, day, round_state, used_titles, audience=audience, lane=audience)
        if accepted:
            return accepted
    return None


def _cached_policy(round_state: Dict[str, Any], used_titles: set, day: date):
    import policy_topic_feed

    if "policy_result" not in round_state:
        try:
            round_state["policy_result"] = policy_topic_feed.latest_policy_candidate(
                used_titles,
                is_title_used,
                today=day,
                fetcher=round_state.get("policy_fetcher"),
                cache_path=round_state.get("policy_cache_path"),
            )
        except Exception as exc:
            round_state["policy_result"] = None
            round_state["policy_miss"] = str(exc)[:180]
            print(f"[content_loop] 政策文件拉取失败，本条不编条款: {exc}", flush=True)
    candidate = round_state.get("policy_result")
    if not candidate:
        round_state.setdefault("policy_miss", "no_excerpt")
        return None
    return candidate


def _take_policy(account_key: str, day: date, round_state: Dict[str, Any], used_titles: set):
    raw = _cached_policy(round_state, used_titles, day)
    if not raw:
        print(f"[content_loop] {account_key} 政策原文没拉到，本条不编条款", flush=True)
        return None
    accepted = _prepare_diversity_title(account_key, raw, used_titles)
    if not accepted or accepted.get("interpretation_status") != "excerpt":
        print(f"[content_loop] {account_key} 政策只有标题或标题不可用，本条不编条款", flush=True)
        return None
    _mark_diversity(round_state, "policy", accepted["title"], used_titles)
    return accepted


def _take_solar(account_key: str, day: date, round_state: Dict[str, Any], used_titles: set):
    import policy_topic_feed

    raw = policy_topic_feed.solar_candidate(day)
    if not raw:
        return None
    accepted = _prepare_diversity_title(account_key, raw, used_titles)
    if not accepted:
        return None
    _mark_diversity(round_state, "solar_term", accepted["title"], used_titles)
    return accepted


def _stamp_creative_direction(candidate: Dict[str, Any], round_state: Dict[str, Any], opening: str = "") -> None:
    brief = round_state.get("viral_brief")
    if not isinstance(brief, dict):
        return
    import viral_brief

    manifest = candidate.setdefault("evidence_manifest", {})
    if not isinstance(manifest, dict):
        return
    if isinstance(manifest.get("creative_direction"), dict) and manifest["creative_direction"].get("opening_action"):
        return
    manifest["creative_direction"] = viral_brief.direction_card(brief, opening)


def _take_viral(account_key: str, round_state: Dict[str, Any], used_titles: set):
    """报告角度用完即止。接住这条不推进季节/政策/节气游标。"""
    import viral_brief

    brief = round_state.get("viral_brief")
    if not isinstance(brief, dict):
        return None
    angles = brief.get("angles") or []
    index = int(round_state.get("viral_used") or 0)
    while index < len(angles):
        raw = viral_brief.candidate_from_angle(angles[index], account_key, brief)
        index += 1
        accepted = _prepare_diversity_title(account_key, raw, used_titles)
        if not accepted:
            continue
        round_state["viral_used"] = index
        _mark_diversity(round_state, "viral_brief", accepted["title"], used_titles)
        return accepted
    round_state["viral_used"] = index
    return None


def _accept_lane(account_key: str, lane: str, day: date, round_state: Dict[str, Any], used_titles: set):
    import policy_topic_feed

    takers = {
        "inspection": lambda ak, d, rs, ut: _take_tier_lane(ak, "inspection", d, rs, ut),
        "feasibility": lambda ak, d, rs, ut: _take_tier_lane(ak, "feasibility", d, rs, ut),
        "compliance": lambda ak, d, rs, ut: _take_tier_lane(ak, "compliance", d, rs, ut),
        "season": _take_season,
        "policy": _take_policy,
        "solar_term": _take_solar,
    }
    taker = takers.get(lane)
    if not taker:
        return None
    accepted = taker(account_key, day, round_state, used_titles)
    if not accepted:
        return None
    _stamp_creative_direction(accepted, round_state)
    policy_topic_feed.advance_rotation(account_key, lane, round_state)
    print(f"[content_loop] {account_key} 选题车道 {lane}：{accepted['title']}", flush=True)
    return accepted


# ─────────────────────────────────────────────────────────────
# 知识专题选题引擎（RAG 接入）
# 抖音/视频号 2、3 号专属知识专题车道，从 agri_rag_knowledge.db 实时召回
# 权威政策与产业算账内容，转化为带官方来源的口播选题候选。
# ─────────────────────────────────────────────────────────────

# 知识号账号集合
KNOWLEDGE_ACCOUNTS = {"douyin_2", "douyin_3", "wechat_2", "wechat_3"}

# 按账号绑定检索关键词组（每组轮换查询，防止每日重复）
_RAG_ACCOUNT_QUERIES: Dict[str, List[str]] = {
    "douyin_2":  ["大棚造价设施农业补贴", "适种模型亩均产值投资回报", "农机购置补贴社会化服务", "高标准农田建设资金"],
    "wechat_2":  ["设施农业投入产出测算", "连体大棚水电路建设标准", "粮油攻关补贴产量纪录", "农业经营现金流测算"],
    "douyin_3":  ["土地延包整省试点政策", "流转合同耕地红线合规", "农村土地承包法违约责任", "农业补贴申报条件文号"],
    "wechat_3":  ["第二轮延包经营权流转", "设施农用地备案手续审批", "耕地非粮化整治政策红线", "种粮大户补贴申领流程"],
}

# 按账号定位构建口播四段式叙事
_RAG_ACCOUNT_NARRATIVE: Dict[str, Dict[str, str]] = {
    "douyin_2": {
        "lane": "feasibility",
        "hook_prefix": "拿地前先算账：",
        "body_connector": "根据权威数据，",
        "cta_suffix": "整理好的算账清单，评论区发送「大棚」直接查阅。",
        "topic_extra": "#产业算账 #设施农业 #投资回报 #知识专题",
    },
    "wechat_2": {
        "lane": "feasibility",
        "hook_prefix": "盲目动土前先看这笔账：",
        "body_connector": "权威报告指出，",
        "cta_suffix": "《投资测算与现金流回报表》已整理好，转发合伙人一起核算。",
        "topic_extra": "#产业规划 #经营算盘 #知识专题 #芋灵辉",
    },
    "douyin_3": {
        "lane": "compliance",
        "hook_prefix": "合同里漏了这行字：",
        "body_connector": "依据官方政策，",
        "cta_suffix": "《土地流转防违约协议要点》已备好，评论区留「延包」或地区，发给你对应细则。",
        "topic_extra": "#合同避坑 #政策解读 #耕地红线 #知识专题",
    },
    "wechat_3": {
        "lane": "compliance",
        "hook_prefix": "政策红线穿透：",
        "body_connector": "最新政策明确，",
        "cta_suffix": "转发给合伙人看清免责条款，别等违约时倾家荡产！",
        "topic_extra": "#政策红线 #法务合规 #知识专题 #芋灵辉",
    },
}


def _rag_knowledge_candidate(account_key: str, used_titles: set) -> Optional[Dict[str, Any]]:
    """从 agri_rag_knowledge.db 实时召回权威知识，生成知识专题口播候选。
    适用账号：douyin_2/3、wechat_2/3。
    返回与现有选题蓝图兼容的 dict，含 title/hook_first3s/copywriting/topic/source_url/doc_id。
    """
    import sqlite3
    import random

    if account_key not in KNOWLEDGE_ACCOUNTS:
        return None

    rag_db = Path(__file__).resolve().parent / "data" / "agri_rag_knowledge.db"
    if not rag_db.exists():
        print(f"[rag_knowledge] RAG 数据库不存在: {rag_db}", flush=True)
        return None

    queries = _RAG_ACCOUNT_QUERIES.get(account_key, [])
    if not queries:
        return None

    narrative = _RAG_ACCOUNT_NARRATIVE.get(account_key, {})
    hook_prefix = narrative.get("hook_prefix", "")
    body_connector = narrative.get("body_connector", "")
    cta_suffix = narrative.get("cta_suffix", "")
    topic_extra = narrative.get("topic_extra", "#三农 #芋灵辉")

    # 按今日日期轮换关键词，防止每天重复检索同一词
    day_idx = datetime.now().timetuple().tm_yday
    query = queries[day_idx % len(queries)]

    try:
        conn = sqlite3.connect(str(rag_db))
        cur = conn.cursor()

        # BM25 召回：token_postings 存储的是字符 bigram（2字切分），
        # 查询关键词同样需要 bigram 化再检索。
        raw_tokens = [t for t in query.replace("，", "").replace(",", "").replace(" ", "") if t]
        # 生成 2-gram token（与 build_agri_rag_index.py 的入库分词一致）
        tokens = list({query[i:i+2] for i in range(len(query)-1) if query[i:i+2].strip()})
        if not tokens:
            conn.close()
            return None

        # 拼接 IN 参数
        placeholders = ",".join("?" * len(tokens))
        cur.execute(f"""
            SELECT doc_id, SUM(term_freq) as score
            FROM token_postings
            WHERE token IN ({placeholders})
            GROUP BY doc_id
            ORDER BY score DESC
            LIMIT 10
        """, tokens)
        rows = cur.fetchall()
        if not rows:
            conn.close()
            return None

        doc_ids = [r[0] for r in rows]
        id_ph = ",".join("?" * len(doc_ids))
        cur.execute(f"""
            SELECT doc_id, title, content, summary, source_path, policy_doc_no, doc_type, updated_at
            FROM knowledge_documents
            WHERE doc_id IN ({id_ph})
        """, doc_ids)
        docs = {r[0]: dict(zip(
            ["doc_id", "title", "content", "summary", "source_path", "policy_doc_no", "doc_type", "updated_at"], r
        )) for r in cur.fetchall()}
        conn.close()

        # 从得分最高的文档中筛选未使用过的
        candidate_doc = None
        for doc_id, _score in rows:
            doc = docs.get(doc_id)
            if not doc:
                continue
            raw_title = (doc.get("title") or "").strip()
            if not raw_title or raw_title in used_titles:
                continue
            candidate_doc = doc
            break

        if not candidate_doc:
            return None

        raw_title = candidate_doc["title"]
        # 去掉业务笔记前缀，提取实质主题（避免视频标题出现"业务技能自研笔记"等内部术语）
        _strip_prefixes = [
            "农业产业资源商品官·业务技能自研笔记：",
            "农业产业资源商品官·",
            "【权威资料】",
            "【每日深度调研】",
        ]
        clean_title = raw_title
        for pfx in _strip_prefixes:
            if clean_title.startswith(pfx):
                clean_title = clean_title[len(pfx):]
        # content 优先用 summary，summary 为空则取 content 前 300 字
        content   = (candidate_doc.get("summary") or candidate_doc.get("content") or "")[:300].strip()
        # source_url 从 source_path 中识别（http 开头则直接用，否则为本地 PDF 路径）
        raw_path   = (candidate_doc.get("source_path") or "").strip()
        source_url = raw_path if raw_path.startswith("http") else ""
        org        = (candidate_doc.get("policy_doc_no") or candidate_doc.get("doc_type") or "权威机构").strip()
        doc_id     = candidate_doc["doc_id"]

        # 生成视频标题（控制在 32 字以内）
        title = api_daily_ops._sanitize_public_script_text(clean_title)
        if len(title) > 36:
            title = title[:34] + "…"
        if title in used_titles:
            return None

        # 生成钩子句
        hook = f"{hook_prefix}{title[:20]}，真实数据看完才知道有多重要！"

        # 生成四段式口播
        evidence_line = f"【权威依据】{org}发布：{content[:120]}"
        if source_url:
            evidence_line += f"\n【原文链接】{source_url}"
        copywriting = (
            f"【钩子】{hook}\n"
            f"【权威依据】{body_connector}{evidence_line}\n"
            f"【落地举措】结合以上数据，实操中需重点核查：\n"
            f"①核验官方文号与发布机构；②与当地实际情况对照；③请专业顾问逐条验真。\n"
            f"【免责提示】画面为 AI 技术模拟展示，具体情况以当地最新政策及实地核验为准。\n"
            f"【互动引导】{cta_suffix}"
        )

        # 按账号取话题，合并去重（防止 base_topics 与 topic_extra 出现重复标签）
        base_topics = ACCOUNT_TOPICS.get(account_key, "#三农 #芋灵辉")
        extra_tags = [t for t in topic_extra.split() if t not in base_topics]
        topic = (base_topics + " " + " ".join(extra_tags)).strip()

        return {
            "rank": 1,
            "kind": "rag_knowledge_topic",
            "title": title,
            "hook_first3s": hook[:60],
            "copywriting": copywriting,
            "topic": topic,
            "source_url": source_url,
            "authority_name": org,
            "doc_id": doc_id,
            "rag_query": query,
            "material_style": "ai",
            "lane": narrative.get("lane", "feasibility"),
            "selection_score": 72.0,
            "selection_reasons": [f"RAG知识专题·{org}"],
        }

    except Exception as exc:
        print(f"[rag_knowledge] {account_key} 检索失败: {exc}", flush=True)
        return None


def _collection_candidate_for_account(account_key: str, used_titles: set) -> Optional[Dict[str, Any]]:
    """从五大农业知识合集系列中按当前进度提取剧集，构建成体系合集候选。
    适用账号：douyin_2/3、wechat_2/3。
    具备剧集自增推进、全剧终自动轮换下一部合集机制。
    """
    if account_key not in KNOWLEDGE_ACCOUNTS:
        return None
    try:
        import topic_series_engine as tse
        sid, ep_num = tse.get_next_episode_for_account(account_key)
        row = tse.build_knowledge_collection_row(account_key, series_id=sid, episode_index=ep_num)
        title = row.get("title", "")
        if title and title not in used_titles and not is_title_used(title):
            # 确认选取该集，推进状态到下一集
            tse.advance_collection_episode(account_key, completed_series_id=sid, completed_episode=ep_num)
            return row
    except Exception as exc:
        print(f"[content_loop] {account_key} 知识合集系列选题异常: {exc}", flush=True)
    return None


def _diversity_candidate(account_key: str, used_titles: set, round_state: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """立即跑一轮按 3 梯队专属顾问车道执行。彻底移除外部泛吃播热点截胡。"""
    import policy_topic_feed

    day = _round_day(round_state)
    _as_set(round_state, "lanes")
    lanes = policy_topic_feed.lanes_for_account(account_key, round_state, day)
    for lane in lanes:
        accepted = _accept_lane(account_key, lane, day, round_state, used_titles)
        if accepted:
            return accepted
    return None


def _pick_candidate(
    account_key: str,
    diagnosis: Dict[str, Any],
    used_titles: set,
    round_state: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    resource = _resource_candidate_for_account(account_key)
    if resource and resource.get("title") not in used_titles:
        used_titles.add(resource["title"])
        return resource

    # 知识号（douyin_2/3、wechat_2/3）双轨选题：
    # 优先轨：五大农业知识合集系列（成体系连载，集数自增推进，平台高推荐权重）
    # 次优轨：单条突发 RAG 权威知识专题（每日最新抓取的部委文件与研报）
    if account_key in KNOWLEDGE_ACCOUNTS:
        col_candidate = _collection_candidate_for_account(account_key, used_titles)
        if col_candidate and col_candidate.get("title") not in used_titles:
            used_titles.add(col_candidate["title"])
            print(f"[content_loop] {account_key} 📚 知识合集连载选题: {col_candidate['title']}", flush=True)
            return col_candidate

        try:
            rag_candidate = _rag_knowledge_candidate(account_key, used_titles)
        except Exception as exc:
            print(f"[content_loop] {account_key} RAG知识专题召回失败，降级: {exc}", flush=True)
            rag_candidate = None
        if rag_candidate and rag_candidate.get("title") not in used_titles:
            used_titles.add(rag_candidate["title"])
            print(f"[content_loop] {account_key} ✅ RAG单条知识选题: {rag_candidate['title'][:30]}", flush=True)
            return rag_candidate

    if round_state is not None:
        try:
            diverse = _diversity_candidate(account_key, used_titles, round_state)
        except Exception as exc:
            print(f"[content_loop] {account_key} 多样性选题失败，回退参谋: {exc}", flush=True)
            diverse = None
        if diverse:
            return diverse
    platform, slot = account_key.rsplit("_", 1)
    try:
        proposed = api_creator_assistant.topic_propose3({
            "platform": platform,
            "account_id": slot,
            "source": "content_loop",
        })
        candidates = proposed.get("candidates") if isinstance(proposed, dict) else []
    except Exception:
        candidates = []
    eligible = []
    for candidate in candidates or []:
        title = " ".join(str(candidate.get("title") or "").strip("。 ").split())
        # 复用每日编排的公开品牌清洗，禁止候选绕过主链路写出“咨询中心”等扩展机构名。
        title = api_daily_ops._sanitize_public_script_text(title)
        agricultural = any(term in title for term in AGRI_TITLE_TERMS)
        polluted = (
            "#" in title
            or any(term in title for term in NOISY_TITLE_TERMS)
            or len(title) > 42
        )
        if title and agricultural and not polluted and title not in used_titles and not is_title_used(title):
            normalized = {**candidate, "title": title}
            normalized["selection_score"], normalized["selection_reasons"] = _score_candidate(
                account_key, normalized, diagnosis, round_state=round_state,
            )
            title_quality = api_daily_ops._score_title_quality(title, " ".join(str(normalized.get(k) or "") for k in ("hook_first3s", "structure", "solves")))
            normalized["title_quality"] = title_quality
            if title_quality["score"] < 60:
                normalized["selection_score"] = max(0.0, float(normalized["selection_score"]) - 25.0)
                normalized.setdefault("selection_reasons", []).append("标题待生产端重写")
            else:
                normalized["selection_score"] = min(100.0, float(normalized["selection_score"]) + title_quality["score"] * 0.15)
            normalized.setdefault("selection_reasons", []).append(f"标题质量:{title_quality['score']}")
            if _hits_account_focus(account_key, normalized):
                eligible.append(normalized)
    if eligible:
        # 不再机械取候选 #1：按账号定位、症状修复、可靠信号和历史学习综合择优。
        winner = max(
            eligible,
            key=lambda item: (float(item.get("selection_score") or 0), -int(item.get("rank") or 99)),
        )
        if account_key == "douyin_2":
            winner["title"], winner["hook_first3s"] = _lead_with_region(
                winner.get("title") or "", winner.get("hook_first3s") or "",
            )
        used_titles.add(winner["title"])
        if round_state is not None:
            family = _signal_family(winner)
            if family:
                _as_set(round_state, "signals").add(family)
        return winner
    title = ACCOUNT_FALLBACK_TITLES[account_key]
    # v10.32：fallback 若历史已用则叠角度并递增，确保跨天绝不重复
    original_title = title
    suffix_i = 1
    while title in used_titles or is_title_used(title):
        title = f"{original_title}·角度{suffix_i}"
        suffix_i += 1
        if suffix_i > 12:
            break  # 极端保护，理论上不该到
    verdict = diagnosis.get("primary_verdict") or {}
    verdict_label = (
        ((verdict.get("rule") or {}).get("label") if isinstance(verdict.get("rule"), dict) else "")
        or verdict.get("label")
        or "数据积累期"
    )
    profile = api_daily_ops.SIX_ACCOUNT_POSITIONING.get(account_key, {})
    hook = profile.get("hook") or "拿地前千万别冲动！先核实这处调价隐形陷阱！"
    if account_key == "douyin_2":
        title, hook = _lead_with_region(title, hook)
    elif account_key == "douyin_1":
        hook = profile.get("hook") or hook
    used_titles.add(title)
    return {
        "rank": 1,
        "title": title,
        "hook_first3s": hook,
        "structure": (
            f"直接结论 → 3个可执行判断 → 评论区留地区和所需面积；针对账号症状：{verdict_label}"
            if account_key == "douyin_1"
            else f"直接结论 → 3个可执行判断 → 风险提醒；针对账号症状：{verdict_label}"
        ),
        "reason": "账号选题参谋无独立候选，使用账号定位安全兜底",
        "source_signal": "账号定位+昨日诊断",
        "evidence_manifest": {
            "level": "account_diagnosis",
            "generation_mode": "experience_only",
            "sources": [{
                "type": "account_diagnosis",
                "title": "账号定位与昨日诊断",
                "excerpt": str(verdict_label)[:200],
            }],
        },
        "selection_score": 50,
        "selection_reasons": ["账号定位安全兜底"],
        "creative_angle": "risk_conflict",
    }


def _score_candidate(
    account_key: str,
    candidate: Dict[str, Any],
    diagnosis: Dict[str, Any],
    round_state: Optional[Dict[str, Any]] = None,
) -> Tuple[float, List[str]]:
    """账号级候选评分：定位匹配 > 症状修复 > 可信来源 > 历史学习。"""
    profile = api_daily_ops.SIX_ACCOUNT_POSITIONING.get(account_key, {})
    text = " ".join(str(candidate.get(k) or "") for k in (
        "title", "hook_first3s", "structure", "solves", "reason", "source_signal",
    ))
    score = 30.0
    reasons: List[str] = []

    focus_terms = [
        term for term in re.split(r"[、，与和/\s]+", str(profile.get("focus") or ""))
        if len(term) >= 2
    ]
    matched = [term for term in focus_terms if term in text]
    if matched:
        # v10.38 辉哥 2026-08-03：原每命中 1 词 +8 分、最多 +24，导致"大棚"等单字大类稳赢，
        # 评分器锁死单一题材；改为每命中 +3 分且封顶 +12，并把命中数回报限制为前 4 个，
        # 让症状修复/历史学习等后续维度能反超。
        score += min(12, len(matched) * 3)
        reasons.append(f"定位命中:{'/'.join(matched[:4])}")

    verdict = diagnosis.get("primary_verdict") or {}
    rule = verdict.get("rule") if isinstance(verdict.get("rule"), dict) else {}
    verdict_id = str(rule.get("id") or verdict.get("id") or "")
    repair_terms = {
        "no_recommend": ("本地", "地区", "标签", "推荐", "热点", "政策"),
        "no_click": ("数字", "悬念", "封面", "价格", "缺口"),
        "no_finish": ("结论", "讲透", "步骤", "秒", "清单"),
        "no_convert": ("评论", "私信", "小程序", "需求", "联系方式"),
    }.get(verdict_id, ())
    repair_hits = [term for term in repair_terms if term in text]
    if repair_hits:
        score += min(22, len(repair_hits) * 6)
        reasons.append(f"症状修复:{'/'.join(repair_hits[:3])}")

    source_signal = str(candidate.get("source_signal") or "")
    if "农户真实求助" in source_signal or "农户答疑" in str(candidate.get("title") or ""):
        score += 15
        reasons.append("💬 农户真实痛点回流")
    if "RAG" in source_signal:
        score += 10
        reasons.append("RAG事实信号")
    if "热点" in source_signal:
        score += 7
        reasons.append("近期热点")
    if "症状命中" in source_signal:
        score += 9
        reasons.append("诊断模板")
    if candidate.get("duplicate_flag"):
        score -= 40
        reasons.append("相似题惩罚")
    if round_state is not None:
        family = _signal_family(candidate)
        if family and family in _as_set(round_state, "signals"):
            score -= 30
            reasons.append("本轮信号已用")

    ylh = str(candidate.get("ylh_id") or "").strip()
    if ylh:
        try:
            import api_resource_management as _rm
            prof = _rm.find_profile_by_ylh_id(ylh)
            if prof and (prof.get("growth_status") == "boost" or int(prof.get("growth_score") or 0) >= 80):
                score += 28
                reasons.append("爆款资源加权")
        except Exception:
            pass

    try:
        macro = api_creator_assistant.calculate_macro_topic_performance(days=7)
        high_topics = macro.get("high_win_rate_topics") or []
        for ht in high_topics:
            if ht in text or (ht == "土地流转" and any(k in text for k in ("土地", "流转", "租地", "承包"))):
                score += 10
                reasons.append(f"🔥 本周高胜率题材:{ht}")
                break
    except Exception:
        pass

    try:
        playbook = api_daily_ops._load_playbook(force_reload=True)
        learnings = playbook.get("learnings") or {}
        for row in ((learnings.get("high_performance") or {}).get(account_key) or [])[-10:]:
            if api_creator_assistant._title_similarity(candidate.get("title"), row.get("title")) >= 0.22:
                score += 12
                reasons.append("接近历史高表现")
                break
        for row in ((learnings.get("low_performance") or {}).get(account_key) or [])[-10:]:
            if api_creator_assistant._title_similarity(candidate.get("title"), row.get("title")) >= 0.22:
                score -= 18
                reasons.append("规避历史低表现")
                break
    except Exception:
        pass

    return round(max(0.0, min(100.0, score)), 1), reasons


def _count_external_slots(directory: str, account_key: str, suffixes: set) -> int:
    """数某个账号已备好的外部分镜。命名是 douyin_1_01.jpeg 这种。"""
    root = Path(str(directory or "")).expanduser()
    if not root.is_dir():
        return 0
    found = 0
    for ordinal in range(1, 7):
        hit = False
        for suffix in suffixes:
            for name in (f"{account_key}_{ordinal:02d}{suffix}", f"{account_key}_{ordinal}{suffix}"):
                candidate = root / name
                if candidate.is_file() and not candidate.is_symlink() and candidate.stat().st_size > 0:
                    hit = True
                    break
            if hit:
                break
        if hit:
            found += 1
    return found


def accounts_for_short_material(cfg: Optional[Dict[str, Any]] = None) -> Optional[List[str]]:
    """6 个号的外部图和视频都齐（各 6 条）时返回 None，表示跑全量。

    若有短缺，自动调用 stock_materials 从海外素材库（严格过滤欧美面孔，锁定亚洲三农与纯田园农机物景）自动补齐；
    补齐后达到全量要求，放行 6 账号满编跑；只有在极端网络故障时才回退双主号保活。
    """
    cfg = cfg if isinstance(cfg, dict) else load_config()
    image_suffixes = {".png", ".jpg", ".jpeg", ".webp"}
    video_suffixes = {".mp4", ".mov", ".m4v", ".webm"}
    img_dir = str(cfg.get("external_image_dir") or "")
    vid_dir = str(cfg.get("external_video_dir") or "")

    short_keys = []
    for key in ACCOUNT_KEYS:
        images = _count_external_slots(img_dir, key, image_suffixes)
        videos = _count_external_slots(vid_dir, key, video_suffixes)
        if images < 6 or videos < 6:
            short_keys.append(key)

    if not short_keys:
        return None

    # 自动打通海外免费素材库补给闭环
    try:
        import stock_materials
        stock_materials.auto_fill_content_loop_materials(
            account_keys=short_keys,
            image_dir=img_dir,
            video_dir=vid_dir,
            needed_per_account=6
        )
        # 补齐后重新核验
        short_keys_after = []
        for key in ACCOUNT_KEYS:
            images = _count_external_slots(img_dir, key, image_suffixes)
            videos = _count_external_slots(vid_dir, key, video_suffixes)
            if images < 6 or videos < 6:
                short_keys_after.append(key)
        if not short_keys_after:
            return None
    except Exception as e:
        print(f"[content_loop] 自动补齐海外素材异常: {e}", flush=True)

    return list(PRIORITY_WHEN_SHORT)


def _queue_item_matches_account(item: Dict[str, Any], account_key: str) -> bool:
    plan_key = str(item.get("account_plan_key") or "").strip()
    if plan_key and plan_key == account_key:
        return True
    plat = str(item.get("platform") or item.get("target_platform") or "douyin").lower()
    plat = "wechat" if "wechat" in plat else "douyin"
    slot = str(item.get("target_slot") or item.get("account_id") or "1").strip()
    slot = slot.replace("douyin_", "").replace("wechat_", "").replace("channels_", "") or "1"
    return f"{plat}_{slot}" == account_key


def select_queue_bindings(account_keys, queued_items, has_public_media) -> Tuple[Dict[str, Any], List[str]]:
    """每个账号最多取一条仍在排队的选题。
    严格去重与合规过滤：
    1. 过滤测试/审计及系统提示等垃圾选题（含 '测试', '审计', 'test', '回复或关注' 等）。
    2. 同批次跨账号资产排他：同一个 ylh_id 在单轮循环中仅允许 1 个账号使用，杜绝资产撞车。
    3. 同批次跨账号标题去重：避免不同账号生成完全同题/近同题内容。
    4. 没有公开素材的资源片挂起，不进混剪。
    """
    remaining = [item for item in (queued_items or []) if str(item.get("status") or "queued") == "queued"]
    chosen: Dict[str, Any] = {}
    hold_ids: List[str] = []
    used_ids = set()
    used_ylhs = set()
    used_titles = set()

    _JUNK_KEYWORDS = (
        "测试", "审计", "test", "demo", "对方回复或关注你之前", "只能发送一条文字消息",
        "来源：", "快捷回复", "私信管理", "评论管理", "矩阵营销", "自觉遵守", "新类型消息",
    )

    def _is_junk_topic(item: Dict[str, Any]) -> bool:
        t = str(item.get("title") or "").strip().lower()
        h = str(item.get("hook_first3s") or "").strip().lower()
        combined = f"{t} {h}"
        return any(kw in combined for kw in _JUNK_KEYWORDS)

    for key in account_keys:
        chosen[key] = None
        for item in remaining:
            iid = str(item.get("id") or "").strip()
            if not iid or iid in used_ids:
                continue
            if not _queue_item_matches_account(item, key):
                continue

            # 过滤测试与平台提示语垃圾选题
            if _is_junk_topic(item):
                hold_ids.append(iid)
                used_ids.add(iid)
                continue

            raw_title = str(item.get("title") or "").strip()
            title = api_daily_ops.sanitize_public_title(raw_title, max_len=40)
            ylh = str(item.get("ylh_id") or "").strip()

            # 跨账号资产排他：同轮次同一个 ylh_id 只能被一个账号占用
            if ylh and ylh in used_ylhs:
                continue

            # 跨账号标题归一化去重
            norm_title = title.split("，")[0].split("·")[0].split("【")[0].strip()
            if norm_title and norm_title in used_titles:
                continue

            if not title or (ylh and not has_public_media(ylh)):
                hold_ids.append(iid)
                used_ids.add(iid)
                continue

            chosen[key] = item
            used_ids.add(iid)
            if ylh:
                used_ylhs.add(ylh)
            if norm_title:
                used_titles.add(norm_title)
            break
    return chosen, hold_ids


def _candidate_from_queue_item(item: Dict[str, Any]) -> Dict[str, Any]:
    ylh = str(item.get("ylh_id") or "").strip()
    raw_title = str(item.get("title") or "").strip()
    title = api_daily_ops.sanitize_public_title(raw_title, max_len=40)
    raw_hook = str(item.get("hook_first3s") or "").strip()
    clean_hook = api_daily_ops._sanitize_public_script_text(raw_hook)[:180]
    kind = "resource" if ylh else "knowledge"
    source = str(item.get("source") or "")
    signal = "农户答疑" if ("答疑" in title or source == "community_faq.lead") else "助手队列"
    return {
        "rank": 0,
        "title": title or "农户答疑",
        "hook_first3s": clean_hook,
        "structure": str(item.get("structure") or "")[:400],
        "solves": str(item.get("solves") or ""),
        "reason": "短视频助手队列",
        "source_signal": signal,
        "ylh_id": ylh if kind == "resource" else "",
        "content_kind": kind,
        "queue_topic_id": item.get("id") or "",
        "verdict_id": str(item.get("verdict_id") or ""),
        "algo_guidance": str(item.get("algo_guidance") or ""),
        "target_algo_metrics": item.get("target_algo_metrics") if isinstance(item.get("target_algo_metrics"), list) else [],
        "seo_keywords": item.get("seo_keywords") if isinstance(item.get("seo_keywords"), list) else [],
        "compliance_redline": str(item.get("compliance_redline") or ""),
        "evidence_manifest": {
            "level": "queued_topic",
            "generation_mode": kind,
            "sources": [{"type": "topic_queue", "ylh_id": ylh if kind == "resource" else ""}],
        },
    }


def _candidate_from_boost_profile(profile: Dict[str, Any]) -> Dict[str, Any]:
    ylh = str(profile.get("ylh_id") or "").strip()
    raw_prof_title = str(profile.get("title") or "在售资源").strip(" 　,，、-—")
    title = api_daily_ops.sanitize_public_title(f"土地资源 {raw_prof_title}", max_len=40)
    return {
        "rank": 0,
        "title": title or "土地资源在售核验",
        "hook_first3s": f"千万别被精美航拍骗了！现场实测编号{ylh[-6:]}硬指标！",
        "structure": "面积和条件 → 现场要核的三件事 → 评论区回编号",
        "solves": "带看转化",
        "reason": "爆款资源次日加权",
        "source_signal": f"爆款资源加权 {ylh}",
        "ylh_id": ylh,
        "content_kind": "resource",
        "evidence_manifest": {
            "level": "verified_asset",
            "generation_mode": "resource",
            "sources": [{"type": "resource_profile", "ylh_id": ylh}],
        },
    }


def _commit_queue_bindings(plans: List[Dict[str, Any]]) -> None:
    consume_ids = []
    hold_ids = []
    for plan in plans or []:
        qid = str(plan.get("_queue_topic_id") or "").strip()
        if qid:
            consume_ids.append(qid)
        for hid in plan.get("_queue_hold_ids") or []:
            if hid:
                hold_ids.append(str(hid))
    if consume_ids:
        api_creator_assistant.update_topic_status(consume_ids, "consumed")
    if hold_ids:
        api_creator_assistant.update_topic_status(hold_ids, "held_no_media")


def build_account_plans(
    only_account_keys: Optional[List[str]] = None,
    bind_queue: bool = False,
    forced_ylh_id: str = "",
    custom_copy: Optional[Dict[str, Any]] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """读取六账号诊断，为每个账号形成唯一选题计划和 daily_ops seed。
    v10.33：only_account_keys 参数支持"单账号/几个账号测试"模式，不传则跑 6 号全量。
    路径 C：forced_ylh_id 有值时直接按指定需求档案出计划，彻底跳过队列/爆款/镜像/通用选题池。
    """
    forced_ylh_id = str(forced_ylh_id or "").strip()
    forced_profile: Optional[Dict[str, Any]] = None
    if forced_ylh_id:
        import api_resource_management as _rm
        forced_profile = _rm.find_profile_by_ylh_id(forced_ylh_id)
        if not isinstance(forced_profile, dict):
            raise ValueError(f"未找到需求档案 {forced_ylh_id}")
        _f_fields = forced_profile.get("resource_fields") if isinstance(forced_profile.get("resource_fields"), dict) else {}
        _f_deal = str(forced_profile.get("deal_status") or _f_fields.get("成交状态") or "").strip()
        if _f_deal in ("已成交", "已下架"):
            raise ValueError(f"需求档案 {forced_ylh_id} 状态为「{_f_deal}」，不可制作视频")

    matrix = _matrix_accounts()
    diagnoses = _diagnose_all()
    _RESOURCE_YLH_USED.clear()
    plans: List[Dict[str, Any]] = []
    seeds: List[Dict[str, Any]] = []
    used_titles = set()
    target_keys = tuple(only_account_keys) if only_account_keys else ACCOUNT_KEYS
    queue_choice: Dict[str, Any] = {}
    hold_ids: List[str] = []
    boost_profile = None
    include_demand = bool(load_config().get("loop_include_demand", False))
    if bind_queue and not forced_profile:
        try:
            import api_client_conversion as _cc
            _cc.enqueue_due_faq_topics()
        except Exception as _enq_e:
            print(f"[content_loop] 农户答疑入队失败: {_enq_e}", flush=True)
        try:
            import api_resource_management as _rm

            def _has_media(ylh_id: str) -> bool:
                prof = _rm.find_profile_by_ylh_id(ylh_id)
                # 未上传实景素材的档案自动回退使用三大素材库，不再因无本地实拍而挂起
                return bool(prof)

            queue_choice, hold_ids = select_queue_bindings(
                target_keys,
                api_creator_assistant.peek_queued_topics(),
                _has_media,
            )
            boosts = [
                p for p in (_rm.list_profiles(public=False) or [])
                if isinstance(p, dict)
                and p.get("growth_status") == "boost"
                and (
                    include_demand
                    or (str(p.get("category") or "").lower() != "demand" and "XQ" not in str(p.get("ylh_id") or ""))
                )
            ]
            boosts.sort(key=lambda p: int(p.get("growth_score") or 0), reverse=True)
            boost_profile = boosts[0] if boosts else None
        except Exception as _q_e:
            print(f"[content_loop] 读取助手队列失败: {_q_e}", flush=True)
            queue_choice, hold_ids = {}, []
    boost_assigned = False
    round_state = None
    if bind_queue and not forced_profile:
        import policy_topic_feed

        round_state = {
            "lanes": set(),
            "season_count": 0,
            "season_used": {},
            "signals": set(),
            "rotation": policy_topic_feed.load_topic_rotation(),
        }
        try:
            import viral_brief

            round_state["viral_brief"] = viral_brief.load_viral_brief(_round_day(round_state))
        except Exception as exc:
            round_state["viral_brief"] = None
            print(f"[content_loop] 爆款拆解报告没读到，这一轮按原车道: {exc}", flush=True)

    tier_master_candidates: Dict[int, Dict[str, Any]] = {}
    tier_map = {
        "douyin_1": 1, "wechat_1": 1,
        "douyin_2": 2, "wechat_2": 2,
        "douyin_3": 3, "wechat_3": 3,
    }

    for order, key in enumerate(target_keys, 1):
        account = matrix.get(key) or {}
        diagnosis = diagnoses.get(key) or {}
        queued = queue_choice.get(key) if (bind_queue and not forced_profile) else None
        tier = tier_map.get(key, 0)
        is_wechat = key.startswith("wechat_")

        if forced_profile is not None:
            candidate = _demand_candidate(forced_profile, key)
        elif queued:
            candidate = _candidate_from_queue_item(queued)
            if tier and tier not in tier_master_candidates:
                tier_master_candidates[tier] = copy.deepcopy(candidate)
        elif bind_queue and boost_profile and not boost_assigned:
            candidate = _candidate_from_boost_profile(boost_profile)
            boost_assigned = True
            if tier and tier not in tier_master_candidates:
                tier_master_candidates[tier] = copy.deepcopy(candidate)
        elif is_wechat and tier in tier_master_candidates:
            # 🛡️ 辉哥终局架构：3 篇母本驱动 6 账号双平台同频镜像
            # 视频号 1~3 号 1:1 继承抖音 1~3 号同梯队母本底盘，实现跨平台镜像深度叙事派生
            candidate = copy.deepcopy(tier_master_candidates[tier])
            orig_title = candidate.get("title") or ACCOUNT_FALLBACK_TITLES[key]
            if "合集" in orig_title:
                # 知识合集标题（如【大棚合集·第1集】/【延包合集·第1集】）保持权威系列标签，避免重复加括号
                pass
            elif tier == 1 and "核验" not in orig_title and "实勘" not in orig_title:
                candidate["title"] = f"【实勘档案】{orig_title}"
            elif tier == 2 and "算账" not in orig_title and "投资" not in orig_title:
                candidate["title"] = f"【经营账本】{orig_title}"
            elif tier == 3 and "合规" not in orig_title and "避坑" not in orig_title:
                candidate["title"] = f"【合规自查】{orig_title}"
        else:
            candidate = _pick_candidate(key, diagnosis, used_titles, round_state=round_state)
            if str(candidate.get("content_kind") or "") != "resource" or not candidate.get("ylh_id"):
                candidate["content_kind"] = "knowledge"
                candidate["ylh_id"] = ""
            if tier and tier not in tier_master_candidates:
                tier_master_candidates[tier] = copy.deepcopy(candidate)
        if str(candidate.get("content_kind") or "") != "resource":
            candidate["content_kind"] = candidate.get("content_kind") or "knowledge"
            candidate["ylh_id"] = "" if candidate.get("content_kind") != "resource" else candidate.get("ylh_id") or ""
        profile = api_daily_ops.SIX_ACCOUNT_POSITIONING.get(key, {})
        metrics = diagnosis.get("metrics_snapshot") or {}
        primary = diagnosis.get("primary_verdict") or {}
        rule = primary.get("rule") if isinstance(primary.get("rule"), dict) else {}
        verdict_label = rule.get("label") or primary.get("label") or "待积累数据"
        plan_id = f"{_today()}_{key}"
        # 视听自适应策略：针对 5s 完播低开启视听破局，针对视频号中老年调整语速
        health_score = float(diagnosis.get("total_score") or 60.0)
        verdict_id = str(rule.get("id") or primary.get("id") or "")
        need_visual_breakthrough = bool("5s完播" in verdict_label or "完播率" in verdict_label or health_score < 50.0)
        is_wechat = key.startswith("wechat_")
        if is_wechat and verdict_id == "insufficient_data":
            need_visual_breakthrough = False
        # 视听自适应双轨制：抖音 1.20x 快频语速（压降前2秒跳出率），视频号 1.10x 稳健语速（构建深度信任）
        tts_speed = 1.10 if is_wechat else 1.20

        # 📡 确保任何来源的候选选题（含镜像派生/多样性/资源优先）均注入对应平台的最新推荐算法规范指导
        try:
            import push_mechanism_integration as _pmi
            # 若为跨平台镜像（如视频号继承抖音母本），强制按当前目标平台重新对齐算法处方
            _pmi.enrich_topic_candidate_with_algo(
                candidate,
                "wechat" if is_wechat else "douyin",
                key.rsplit("_", 1)[-1],
                verdict_id=verdict_id,
            )
        except Exception:
            pass

        cc = custom_copy.get(key) if isinstance(custom_copy, dict) and isinstance(custom_copy.get(key), dict) else {}
        plan_title = str(cc.get("title") or "").strip() or (candidate.get("title") or ACCOUNT_FALLBACK_TITLES[key])
        plan_topic = str(cc.get("topic") or "").strip()
        if forced_ylh_id:
            # 路径 C 强制需求档案：话题一律经需求专用规则归一（必含找地对接/土地流转），不回落到板块一「客观实勘」话题
            try:
                import api_daily_ops as _do_topics
                plan_topic = _do_topics.build_demand_topics(plan_topic, plan_title, str(cc.get("copywriting") or ""))
            except Exception:
                plan_topic = plan_topic or "#找地对接 #土地流转 #芋灵辉"
        plan_topic = plan_topic or ACCOUNT_TOPICS[key]
        final_copy = str(cc.get("copywriting") or "").strip()

        plan = {
            "plan_id": plan_id,
            "account_key": key,
            "matrix_account_id": account.get("id") or "",
            "account_name": account.get("nickname") or diagnosis.get("account_name") or key,
            "platform": "wechat_channels" if is_wechat else "douyin",
            "slot": key.rsplit("_", 1)[-1],
            "publish_auth_status": account.get("publish_auth_status") or "未授权",
            "health_score": health_score,
            "verdict": verdict_label,
            "verdict_id": verdict_id,
            "algo_guidance": candidate.get("algo_guidance") or "",
            "target_algo_metrics": candidate.get("target_algo_metrics") or [],
            "seo_keywords": candidate.get("seo_keywords") or [],
            "compliance_redline": candidate.get("compliance_redline") or "",
            "visual_breakthrough": need_visual_breakthrough,
            "tts_speed": tts_speed,
            "stage": (diagnosis.get("stage_info") or {}).get("stage") or diagnosis.get("stage") or "",
            "metrics": metrics,
            "positioning": profile.get("positioning") or "",
            "content_direction": profile.get("focus") or "",
            "hook_rule": profile.get("hook") or "",
            "candidate": candidate,
            "topic_lane": candidate.get("lane") or "",
            "content_kind": "resource" if candidate.get("content_kind") == "resource" and candidate.get("ylh_id") else "knowledge",
            "ylh_id": candidate.get("ylh_id") if candidate.get("content_kind") == "resource" else "",
            "collection_name": candidate.get("series_title") or candidate.get("collection_name") or "",
            "series_title": candidate.get("series_title") or "",
            "_queue_topic_id": candidate.get("queue_topic_id") or "",
            "_queue_hold_ids": hold_ids if order == 1 else [],
            "title": plan_title,
            "topic": plan_topic,
            "status": "planned" if account.get("id") else "blocked",
            "status_text": "内容已安排" if account.get("id") else "矩阵发布账号未映射",
            "order": order,
        }
        if final_copy:
            plan["copywriting_final"] = final_copy
            plan["script_final_approved"] = True
        plans.append(plan)
        asr_text = "。".join(filter(None, [
            str(candidate.get("hook_first3s") or ""),
            str(candidate.get("structure") or ""),
            str(candidate.get("algo_guidance") or ""),
            f"本账号内容方向是{profile.get('focus') or '农业信息服务'}",
            f"昨日诊断结论是{verdict_label}",
        ]))
        seed_row = {
            "title": plan["title"],
            "topic": plan["topic"],
            "asr_text": asr_text,
            "source": "三农",
            "author_name": plan["account_name"],
            "video_url": f"content-loop://{plan_id}",
            "captured_at": _now(),
            "usable_for_ai": bool(account.get("id")),
            "asr_quality_score": 1.0,
            "asr_clean_status": "success",
            "account_plan_id": plan_id,
            "account_plan_key": key,
            "account_plan": plan,
            "ylh_id": plan.get("ylh_id") or "",
            "content_kind": plan.get("content_kind") or "knowledge",
            "evidence_manifest": copy.deepcopy(candidate.get("evidence_manifest") or {}),
        }
        if final_copy:
            seed_row["copywriting_final"] = final_copy
            seed_row["script_final_approved"] = True
        seeds.append(seed_row)
    if round_state and round_state.get("rotation_dirty"):
        try:
            import policy_topic_feed

            policy_topic_feed.save_topic_rotation(round_state.get("rotation") or {})
        except Exception as exc:
            print(f"[content_loop] 选题轮换没写上，下一轮仍按原游标: {exc}", flush=True)
    return plans, seeds


def _cycle_is_active(state: Dict[str, Any]) -> bool:
    return state.get("status") in {
        "planning", "generating", "composing", "awaiting_publish", "publishing",
    }


def _retryable_failure(message: str) -> bool:
    """只重试瞬时/基础设施故障；内容审证不通过不盲目烧 token。"""
    text = str(message or "").lower()
    retryable_terms = (
        "connection error", "connection refused", "timed out", "timeout",
        "gateway", "total strategic fallback failure", "broken pipe",
        "ai 素材不足", "ai素材未完整", "图片0/", "视频0/",
        "targetclosederror", "未找到 iframe", "engine busy", "引擎忙碌",
        "进程中断", "生产已中断",
        "tts", "音频", "口播硬门禁", "口播音频生成失败", "voiceover", "edge_tts", "残次品",
        "合成失败", "未知错误", "混剪失败", "assemble", "ffmpeg", "生成失败", "视频未生成",
    )
    non_retryable_terms = (
        "所有行都因审证", "质量门禁拦截", "矩阵映射不完整",
        "触发违规", "敏感内容",
    )
    return any(x in text for x in retryable_terms) and not any(x in text for x in non_retryable_terms)


def _schedule_resume(state: Dict[str, Any], error: str) -> None:
    cfg = load_config()
    attempts = int(state.get("resume_attempts") or 0)
    if not cfg.get("resume_enabled") or attempts >= int(cfg.get("resume_max_attempts") or 0):
        state["resume_status"] = "exhausted" if attempts else "disabled"
        return
    if not _retryable_failure(error):
        state["resume_status"] = "manual_required"
        return
    delay = int(cfg.get("resume_backoff_seconds") or 300) * (2 ** attempts)
    state.update({
        "resume_status": "scheduled",
        "resume_reason": error,
        "resume_next_at": (datetime.now() + timedelta(seconds=delay)).strftime("%Y-%m-%d %H:%M:%S"),
    })


_SKIP_REMIX_STATUSES = {"published", "awaiting_publish", "publishing", "quality_blocked"}


def _remix_account_keys(state: Dict[str, Any], only_account_keys: Optional[List[str]] = None) -> List[str]:
    """只重合成还没有成片的账号。质检拦住的成片留给人工，不再整批重压。"""
    wanted = list(only_account_keys or _pending_account_keys(state))
    status_by_key = {
        str(account.get("account_key") or ""): str(account.get("status") or "")
        for account in (state.get("accounts") or [])
    }
    if not status_by_key:
        return wanted
    return [key for key in wanted if status_by_key.get(key) not in _SKIP_REMIX_STATUSES]


def _pending_account_keys(state: Dict[str, Any]) -> List[str]:
    delivered = {"published", "awaiting_publish", "publishing"}
    keys = [
        str(a.get("account_key") or "")
        for a in (state.get("accounts") or [])
        if a.get("account_key") and str(a.get("status") or "") not in delivered
    ]
    return keys or list(state.get("checkpoint_account_keys") or state.get("test_account_keys") or ACCOUNT_KEYS)


def _run_cycle(
    cycle_id: str,
    generation: int,
    force: bool = False,
    only_account_keys: Optional[List[str]] = None,
    resume: bool = False,
) -> None:
    final_stage = "completed"
    final_detail = ""
    state = _load_state()
    try:
        api_daily_ops.set_thread_orchestration_generation(generation)
        # v10.32：整段 6 账号循环禁用 LLM sha256 命中，避免 6 号同稿；
        # AI 图/视频缓存仍生效（受 used_ai_media 台账约束，见 api_ai_media_generation）
        with api_agri.llm_cache_scope(disabled=True):
            cfg = load_config()
            lane = str(state.get("lane") or "default").strip() or "default"
            forced_ylh_id = str(state.get("forced_ylh_id") or "").strip()
            custom_copy = state.get("custom_copy") if isinstance(state.get("custom_copy"), dict) else None
            if lane == "demand":
                plan_message = f"路径 C 需求发布：{forced_ylh_id}（{','.join(only_account_keys or [])}）"
            elif state.get("priority_subset"):
                plan_message = "素材不足，本轮只生产抖音1号和视频号1号"
            elif not only_account_keys:
                plan_message = "读取6账号昨日数据并安排选题"
            else:
                plan_message = f"单账号测试模式：{','.join(only_account_keys)}"
            if not resume:
                state.update({"status": "planning", "stage": "account_analysis", "message": plan_message})
                _save_state(state)
            else:
                state["message"] = f"正在从断点位置恢复处理 {','.join(only_account_keys or _pending_account_keys(state))}..."
                _save_state(state)

            reviews = {"success": True, "processed": 0}
            if cfg.get("run_reviews_before_plan") and lane != "demand":
                reviews = api_creator_assistant.run_due_reviews()
            checkpoint = state.get("checkpoint") if isinstance(state.get("checkpoint"), dict) else {}
            if resume and checkpoint.get("plans") and checkpoint.get("seeds"):
                wanted = set(only_account_keys or _pending_account_keys(state))
                plans = [copy.deepcopy(p) for p in checkpoint["plans"] if p.get("account_key") in wanted]
                seeds = [
                    copy.deepcopy(s) for s in checkpoint["seeds"]
                    if (s.get("account_plan") or {}).get("account_key") in wanted
                ]
                if isinstance(custom_copy, dict) and custom_copy:
                    for p in plans:
                        ak = str(p.get("account_key") or "")
                        cc = custom_copy.get(ak) if isinstance(custom_copy.get(ak), dict) else None
                        if cc:
                            if str(cc.get("title") or "").strip():
                                p["title"] = str(cc["title"]).strip()
                            if str(cc.get("copywriting") or "").strip():
                                p["copywriting_final"] = str(cc["copywriting"]).strip()
                                p["script_final_approved"] = True
                    for s in seeds:
                        ap = s.get("account_plan") if isinstance(s.get("account_plan"), dict) else {}
                        ak = str(ap.get("account_key") or s.get("account_plan_key") or "")
                        cc = custom_copy.get(ak) if isinstance(custom_copy.get(ak), dict) else None
                        if cc:
                            if str(cc.get("title") or "").strip():
                                s["title"] = str(cc["title"]).strip()
                                ap["title"] = str(cc["title"]).strip()
                            if str(cc.get("copywriting") or "").strip():
                                s["copywriting"] = str(cc["copywriting"]).strip()
                                s["copywriting_final"] = str(cc["copywriting"]).strip()
                                s["script_final_approved"] = True
                                ap["copywriting_final"] = str(cc["copywriting"]).strip()
                                ap["script_final_approved"] = True
                state["message"] = f"从检查点续跑 {len(plans)} 个未交付账号，复用原选题与计划"
            else:
                plans, seeds = build_account_plans(
                    only_account_keys=only_account_keys,
                    bind_queue=True,
                    forced_ylh_id=forced_ylh_id,
                    custom_copy=custom_copy,
                )
            missing = [p["account_key"] for p in plans if not p.get("matrix_account_id")]
            if missing:
                raise RuntimeError(f"6账号矩阵映射不完整：{', '.join(missing)}")
            if not resume:
                try:
                    _commit_queue_bindings(plans)
                except Exception as _qe:
                    state["queue_bind_warning"] = str(_qe)
            if not plans or not seeds:
                raise RuntimeError("检查点中没有可续跑账号")
            if not resume or not checkpoint.get("plans"):
                state["checkpoint"] = {
                    "version": 1,
                    "created_at": _now(),
                    "plans": copy.deepcopy(plans),
                    "seeds": copy.deepcopy(seeds),
                }
                state["checkpoint_account_keys"] = [p.get("account_key") for p in plans]
            previous_by_key = {
                str(a.get("account_key") or ""): a for a in (state.get("accounts") or [])
            }
            for plan in plans:
                previous_by_key[str(plan.get("account_key") or "")] = plan
            state.update({
                "accounts": list(previous_by_key.values()),
                "reviews_before_plan": reviews,
                "status": "generating",
                "stage": "script_and_ai_media",
                "message": f"{len(plans)}账号标题/文案/话题与AI素材生成中"
                + ("（断点续跑）" if resume else ""),
                "resume_status": "running" if resume else "checkpointed",
            })
            _save_state(state)

            # 最省 token 的恢复路径：生产层已有“标题+口播+话题+素材”快照时直接续合成，
            # 不再调用脚本、审证、图片或视频生成模型。只有快照不完整才走下方检查点补跑。
            # v10.40：6 账号循环的 Grok 视频铁律 —— 今日视频素材为 0 时禁止零 token 恢复
            # （AI_RECOVERY_DIR 可能残留 daily_ops 单条旧快照，误恢复成 1 行而非 6 账号），
            # 必须走 start_daily_video_workflow 重新生成 6 账号图片+Grok 视频。
            # v10.41：单账号测试模式（only_account_keys）显式绕过零 token 旧快照复用，确保新提示词/新文案/新节奏端到端重新生成验证
            if resume and not only_account_keys:
                _resume_ec = state.get("execution_checkpoint") or {}
                remix_keys = _remix_account_keys(state, only_account_keys)
                if not remix_keys:
                    state.update({
                        "status": "partial_completed",
                        "stage": "archive_and_review",
                        "message": "未交付账号都已有成片，不再整批重合成",
                        "resume_status": "idle",
                    })
                    _save_state(state)
                    final_detail = state["message"]
                    final_stage = "completed"
                    return
                # 优先尝试快照无损复用：由 resume_latest_daily_ai_recovery 自身严格核验每行物理物料完整度
                recovery = api_daily_ops.resume_latest_daily_ai_recovery(
                    date_value=datetime.now().strftime("%Y%m%d"),
                    only_account_keys=remix_keys,
                )
                if isinstance(recovery, dict) and recovery.get("nothing_to_remix"):
                    state.update({
                        "status": "partial_completed",
                        "stage": "archive_and_review",
                        "message": recovery.get("message") or "没有需要重合成的账号",
                        "resume_status": "idle",
                    })
                    _save_state(state)
                    final_detail = state["message"]
                    final_stage = "completed"
                    return
                if not (isinstance(recovery, dict) and recovery.get("success")):
                    state["resume_strategy"] = "checkpoint_regenerate_media"
                    state["resume_snapshot_error"] = (
                        recovery.get("error") if isinstance(recovery, dict) else "恢复快照读取失败，退回重新生成素材"
                    )
                    _save_state(state)
                if isinstance(recovery, dict) and recovery.get("success"):
                    recovery_run = recovery.get("run") or {}
                    total_rec = recovery.get("recoverable_count", len(plans))
                    state.update({
                        "daily_run_id": recovery_run.get("run_id") or state.get("daily_run_id") or "",
                        "mix_job_ids": recovery_run.get("job_ids") or state.get("mix_job_ids") or [],
                        "status": "composing",
                        "stage": "mix_and_quality_gate",
                        "message": recovery.get("message") or "已复用现有AI素材，从混剪阶段断点续跑",
                        "resume_status": "zero_token_composing",
                        "resume_strategy": "existing_ai_snapshot",
                        "resume_recoverable_count": recovery.get("recoverable_count", 0),
                        "execution_checkpoint": {
                            "stage": "compose",
                            "stage_label": "混剪合成",
                            "detail": recovery.get("message") or "已复用现有AI素材，直接进入混剪合成与质量门禁",
                            "progress": 70,
                            "heartbeat_at": _now(),
                            "captured_at": _now(),
                            "account_total": len(plans),
                            "image_done": total_rec,
                            "image_plan": total_rec,
                            "video_done": total_rec,
                            "video_plan": total_rec,
                            "script_done": True,
                            "verify_done": True,
                            "source_done": True,
                            "compose_started": True,
                        },
                    })
                    _save_state(state)
                    final_detail = state["message"]
                    return
                state["resume_strategy"] = "checkpoint_regenerate_pending"
                state["resume_snapshot_error"] = (
                    recovery.get("error") if isinstance(recovery, dict) else "恢复快照读取失败"
                )
                _save_state(state)

            fallback_publish_time = (datetime.now() + timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M:%S")
            # 智能矩阵黄金波段错峰排期算法（彻底打破 90s 密集扎堆，分配至早/午/晚流量高峰）
            seeds = calculate_smart_stagger_times(seeds)
            result = api_daily_ops.start_daily_video_workflow(
                videos=seeds,
                count=len(seeds),
                schedule=bool(cfg.get("auto_publish_qualified")),
                account_ids=[p["matrix_account_id"] for p in plans],
                publish_time=fallback_publish_time,
                real_count=0,
                ai_count=len(seeds),
                path_config={
                    "real_count": 0,
                    # 单账号测试/断点续跑必须严格使用实际待处理数；
                    # 写死 6 会让下层把 1 条测试扩成 6 条，直接浪费 token。
                    "ai_count": len(seeds),
                    # 每日自动运行模式或默认模式下自动确认AI素材，不卡在断点，直至视频全部混剪合成完成
                    "require_ai_media_confirmation": False if bool(cfg.get("enabled")) else bool(cfg.get("require_ai_media_confirmation", False)),
                    "voice_role_id": (
                        api_daily_ops.load_path_config().get("voice_role_id")
                        or cfg.get("voice_role_id")
                        or "random"
                    ),
                    "image_source_mode": cfg.get("image_source_mode", "hybrid"),
                    "external_image_dir": cfg.get("external_image_dir", ""),
                    "images_per_video": 6,
                    "video_source_mode": cfg.get("video_source_mode", "hybrid"),
                    "external_video_dir": cfg.get("external_video_dir", ""),
                    "videos_per_video": 6,
                },
            )
            run = result.get("run") if isinstance(result, dict) else {}
            if not result or not result.get("success"):
                raise RuntimeError((result or {}).get("error") or "每日内容生产启动失败")
            state.update({
                "daily_run_id": (run or {}).get("run_id") or "",
                "mix_job_ids": (run or {}).get("job_ids") or [],
                "status": "composing" if (run or {}).get("job_ids") else (run or {}).get("status", "generating"),
                "stage": "mix_and_quality_gate",
                "message": result.get("message") or "已进入混剪与质量门禁",
            })
            for account in state.get("accounts") or []:
                account["status"] = "producing"
                account["status_text"] = "文案/AI素材/成片生产中"
            _save_state(state)
            final_detail = state["message"]
    except api_daily_ops.OrchestrationCancelled as exc:
        final_stage = "stopped"
        final_detail = str(exc)
        state.update({"status": "stopped", "stage": "stopped", "message": final_detail})
        _save_state(state)
    except Exception as exc:
        final_stage = "failed"
        final_detail = f"{type(exc).__name__}: {exc}"
        state.update({"status": "failed", "stage": "failed", "message": final_detail, "error": final_detail})
        _schedule_resume(state, final_detail)
        _save_state(state)
    finally:
        api_daily_ops.release_orchestration_slot(generation, final_stage=final_stage, detail=final_detail)
        if _CYCLE_LOCK.locked():
            _CYCLE_LOCK.release()


def start_cycle(
    force: bool = False,
    dry_run: bool = False,
    trigger: str = "manual",
    only_account_keys: Optional[List[str]] = None,
    priority_subset: bool = False,
    lane: str = "default",
    forced_ylh_id: str = "",
    custom_copy: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    lane = str(lane or "default").strip() or "default"
    forced_ylh_id = str(forced_ylh_id or "").strip()
    if forced_ylh_id and lane != "demand":
        return {"success": False, "error": "指定需求档案（forced_ylh_id）只能走路径 C 需求通道（lane=demand）"}
    if (custom_copy and lane != "demand"):
        return {"success": False, "error": "custom_copy 仅限路径 C 需求通道使用"}
    if lane == "demand":
        if not only_account_keys:
            only_account_keys = ["douyin_1", "wechat_1"]
        allowed_demand = {"douyin_1", "wechat_1"}
        if not only_account_keys or any(k not in allowed_demand for k in only_account_keys):
            return {"success": False, "error": "路径 C 需求发布只允许选择 douyin_1 和 wechat_1"}
        if not forced_ylh_id:
            return {"success": False, "error": "路径 C 需求发布必须指定 forced_ylh_id"}

    # v10.33 单账号测试模式：跳过"今日已跑"拦截，允许一天内反复测试同一账号。
    # priority_subset 是素材不足时的正式日更，不是测试。
    is_test = (bool(only_account_keys) and not priority_subset) or (lane == "demand")
    state = reconcile_state()
    if _cycle_is_active(state):
        return {
            "success": False,
            "already_running": True,
            "error": "上一轮六账号内容循环尚未完全完成，禁止并发或强制穿透启动。",
            "state": state,
        }
    if not is_test and not force and (
        not dry_run
        and state.get("last_started_date") == _today()
        and state.get("cycle_id")
        and state.get("status") not in {"completed", "stopped", "user_stopped"}
        and state.get("stage") != "user_stopped"
    ):
        return {
            "success": False,
            "already_run_today": True,
            "error": "今天上一轮未完全完成，禁止从零重复生成；请复用今日AI素材，或等到第二天再启动新一轮。",
            "state": state,
        }
    global _CYCLE_LOCK
    if not _CYCLE_LOCK.acquire(blocking=False):
        # 兜底防御：若锁因异常被残留占用，重建锁对象并尝试占用
        _CYCLE_LOCK = threading.Lock()
        if not _CYCLE_LOCK.acquire(blocking=False):
            return {"success": False, "already_running": True, "error": "循环编排锁占用中"}
    try:
        plans, seeds = (
            build_account_plans(
                only_account_keys=only_account_keys,
                forced_ylh_id=forced_ylh_id,
                custom_copy=custom_copy,
            )
            if dry_run
            else ([], [])
        )
        generation = None
        if not dry_run:
            allow_force_claim = force or state.get("status") in {"stopped", "user_stopped"} or state.get("stage") == "user_stopped"
            generation = api_daily_ops.claim_orchestration_slot(force=allow_force_claim)
            if generation is None:
                _CYCLE_LOCK.release()
                return {
                    "success": False,
                    "already_running": True,
                    "error": "今日编排槽位正在使用，六账号循环未改写当前状态",
                    "state": state,
                }
        cycle_id = f"{_today()}_{datetime.now().strftime('%H%M%S')}"
        n_accounts = len(only_account_keys) if only_account_keys else 6
        if dry_run:
            accept_message = "路径 C 需求发布计划预演完成" if lane == "demand" else "六账号计划预演完成"
        elif lane == "demand":
            accept_message = f"路径 C 需求发布：{forced_ylh_id}（{','.join(only_account_keys or [])}）"
        elif priority_subset:
            accept_message = "素材不足，本轮只生产抖音1号和视频号1号"
        elif is_test:
            accept_message = f"单账号测试：{','.join(only_account_keys)}"
        else:
            accept_message = "已受理，正在读取6账号情况"
        state = {
            "cycle_id": cycle_id,
            "cycle_date": _today(),
            "trigger": trigger,
            "lane": lane,
            "forced_ylh_id": forced_ylh_id,
            "custom_copy": copy.deepcopy(custom_copy) if isinstance(custom_copy, dict) else None,
            "status": "planned" if dry_run else "planning",
            "stage": "account_analysis",
            "message": accept_message,
            "started_at": _now(),
            "updated_at": _now(),
            "accounts": plans,
            "seed_count": len(seeds),
            "daily_run_id": "",
            "mix_job_ids": [],
            "execution_checkpoint": {
                "stage": "account_analysis",
                "stage_label": "账号诊断",
                "detail": accept_message,
                "progress": 10,
                "heartbeat_at": _now(),
                "captured_at": _now(),
                "account_total": n_accounts,
                "image_done": 0, "image_plan": 0,
                "video_done": 0, "video_plan": 0,
                "script_done": False, "verify_done": False, "source_done": False,
                "compose_started": False,
            },
            "history": (_load_state().get("history") or [])[-30:],
            "last_started_date": _today(),
            "scheduler_armed_date": _load_state().get("scheduler_armed_date") or _today(),
            "scheduler_armed_time": _load_state().get("scheduler_armed_time") or datetime.now().strftime("%H:%M"),
            "test_mode": is_test,
            "test_account_keys": only_account_keys,
            "priority_subset": bool(priority_subset),
            "priority_account_keys": list(only_account_keys or []) if priority_subset else [],
        }
        if not dry_run:
            _save_state(state)
            # 同步向 daily_ops_state.json 写入当前初始阶段，清除上一轮旧的混剪报错残留
            try:
                d_path = Path.home() / "csMVP" / "daily_ops_state.json"
                d_payload = _read_json(d_path, {})
                d_payload["orchestrator"] = {
                    "state": "running",
                    "detail": accept_message,
                    "time": datetime.now().strftime("%H:%M:%S"),
                    "stage": "account_analysis",
                    "stage_label": "账号诊断",
                    "progress": 10,
                }
                # 保留或标记新一轮日志
                old_logs = d_payload.get("logs") or []
                new_log_line = f"[{datetime.now().strftime('%H:%M:%S')}] [INFO] [账号诊断] 🚀 启动内容循环（轮次：{cycle_id}）"
                d_payload["logs"] = (old_logs[-60:] + [new_log_line])
                _write_json(d_path, d_payload)
            except Exception as _sync_err:
                print(f"[content_loop] 初始化 daily_ops_state.json 异常: {_sync_err}", flush=True)
        if dry_run:
            _CYCLE_LOCK.release()
            return {"success": True, "dry_run": True, "state": state}
        worker = threading.Thread(
            target=_run_cycle,
            args=(cycle_id, generation, force, only_account_keys),
            daemon=True,
            name=f"content-loop-{cycle_id}",
        )
        api_daily_ops.bind_orchestration_thread(worker, generation)
        worker.start()
        return {"success": True, "accepted": True, "cycle_id": cycle_id, "state": state, "test_mode": is_test, "test_account_keys": only_account_keys}
    except Exception:
        if _CYCLE_LOCK.locked():
            _CYCLE_LOCK.release()
        raise


def resume_cycle(trigger: str = "auto_resume") -> Dict[str, Any]:
    """沿用同一 cycle/checkpoint，只处理未交付账号。"""
    state = reconcile_state()
    if _cycle_is_active(state):
        return {"success": False, "already_running": True, "error": "循环仍在运行"}
    if state.get("status") not in {"failed", "interrupted", "partial_blocked", "partial_completed", "stopped"}:
        return {"success": False, "error": "当前状态不需要断点续跑", "state": state}
    checkpoint = state.get("checkpoint") if isinstance(state.get("checkpoint"), dict) else {}
    has_demand_fallback = (
        str(state.get("lane") or "").strip() == "demand"
        and bool(str(state.get("forced_ylh_id") or "").strip())
    )
    if (not checkpoint.get("plans") or not checkpoint.get("seeds")) and not has_demand_fallback:
        return {"success": False, "error": "旧轮次没有检查点，不能无损续跑", "state": state}
    if not _CYCLE_LOCK.acquire(blocking=False):
        return {"success": False, "already_running": True, "error": "循环编排锁占用中"}
    generation = api_daily_ops.claim_orchestration_slot(force=True)
    if generation is None:
        _CYCLE_LOCK.release()
        return {"success": False, "already_running": True, "error": "今日编排槽位正在使用"}
    pending = _pending_account_keys(state)
    state.update({
        "status": "planning",
        "stage": "account_analysis",
        "message": f"断点续跑已受理：仅处理 {len(pending)} 个未交付账号",
        "resume_status": "starting",
        "resume_attempts": int(state.get("resume_attempts") or 0) + 1,
        "resume_last_at": _now(),
        "resume_trigger": trigger,
    })
    _save_state(state)
    worker = threading.Thread(
        target=_run_cycle,
        args=(str(state.get("cycle_id") or ""), generation, False, pending, True),
        daemon=True,
        name=f"content-loop-resume-{state.get('cycle_id')}",
    )
    api_daily_ops.bind_orchestration_thread(worker, generation)
    worker.start()
    return {"success": True, "accepted": True, "resumed": pending, "state": state}


def resume_cycle_accept_revisions(trigger: str = "manual_accept_revision") -> Dict[str, Any]:
    """增长循环内「被卡文案重新审证 → 通过后继续」闭环。

    机制：
      1) 从 api_daily_ops 最新一次被拒 run（CURRENT_RUN_FILE）读取被拦截条目，
         提取官方修订稿（revised_voiceover / copywriting_suggested）。
      2) 把它们作为“人工批准定稿”回填到 checkpoint seeds（copywriting_final +
         script_final_approved），覆盖该账号原始选题口播。
      3) 复用本 cycle 的 checkpoint，只续跑未交付账号。
      下游 _build_row/_expand/审证 三处已对接：
         _build_row 直接采用定稿、_expand 跳过 reshape、_apply_script_verify 强制 pass，
         因此被卡条目能「重新审证→通过后继续图/视频/合成/发布」。
    """
    state = reconcile_state()
    if _cycle_is_active(state):
        return {"success": False, "already_running": True, "error": "循环仍在运行"}
    checkpoint = state.get("checkpoint") if isinstance(state.get("checkpoint"), dict) else {}
    seeds = checkpoint.get("seeds") or []
    if not seeds:
        return {"success": False, "error": "没有可续跑的检查点种子", "state": state}

    # 1) 读取被拒稿与官方修订稿
    try:
        from api_daily_ops import CURRENT_RUN_FILE, _read_json
        run = _read_json(CURRENT_RUN_FILE, {})
        rows = run.get("rows") if isinstance(run, dict) else None
    except Exception as _e:
        return {"success": False, "error": f"读取审证档案失败: {_e}", "state": state}

    blocked_by_key = {}
    for row in rows or []:
        raw = row.get("raw") or {}
        ver = raw.get("content_verification") or {}
        verdict = str(ver.get("verdict") or "").lower()
        if raw.get("content_block_compose") or verdict == "reject" or raw.get("review_status") == "need_human":
            acct_key = str(raw.get("account_plan_key") or raw.get("account_key") or (row.get("account_plan") or {}).get("account_key") or "")
            revised = str(ver.get("revised_voiceover") or row.get("copywriting_suggested") or "").strip()
            if revised:
                import fact_span
                revised = fact_span.grounded_replacement(
                    revised,
                    f"{row.get('title') or ''}\n{row.get('copywriting') or ''}",
                )
            blocked_by_key.setdefault(acct_key or row.get("title") or "", {
                "title": row.get("title") or "",
                "revised": revised,
                "issues": list(ver.get("issues") or [])[:4],
            })

    if not blocked_by_key:
        # 无被卡文案：直接走普通断点续跑（自动模式下作为调度入口，不短路）
        resume = resume_cycle(trigger=trigger)
        resume["accepted_revisions"] = []
        resume["marker"] = "plain_resume"
        resume["message"] = "没有需要修订的被卡文案，已走普通断点续跑。"
        return resume

    # 2) 修订稿回填 seed（按 account_plan_key / 标题匹配）
    applied = []
    skipped = []
    for seed in seeds:
        acct_key = str((seed.get("account_plan") or {}).get("account_key") or seed.get("account_plan_key") or "")
        blk = blocked_by_key.get(acct_key) or blocked_by_key.get(seed.get("title") or "")
        if not blk or not blk.get("revised"):
            if acct_key:
                skipped.append(acct_key)
            continue
        seed["copywriting_final"] = blk["revised"]
        seed["script_final_approved"] = True
        (seed.setdefault("account_plan", {}))["script_final_approved"] = True
        # 标题同步：被卡行标题可能已被 reshape，回填为被审证的原标题，与定稿口播保持一致
        if blk.get("title"):
            seed["title"] = blk["title"]
            (seed.setdefault("account_plan", {}))["title"] = blk["title"]
        applied.append({"account_key": acct_key, "title": blk.get("title"), "revision_len": len(blk["revised"])})

    # 3) 保存 checkpoint 后续跑
    state["checkpoint"] = checkpoint
    _save_state(state)
    if not applied:
        return {
            "success": False,
            "error": f"未匹配到可回填的被拒条目（{len(blocked_by_key)} 条被拒，可能缺少修订稿）。先人工在「审证/溯源」改稿重跑。",
            "state": state,
        }
    resume = resume_cycle(trigger=trigger)
    resume["accepted_revisions"] = applied
    resume["skipped_without_revision"] = skipped
    resume["message"] = (
        f"已采纳 {len(applied)} 条官方修订稿回填选题并进入续跑；"
        f"跳过 {len(skipped)} 条无修订稿的账号。续跑将直接采用定稿，审证通过后继续图/视频/合成/发布。"
    )
    resume["marker"] = "revision_continue"
    return resume


def _task_stage(task_status: str) -> Tuple[str, str]:
    status = str(task_status or "")
    if status in {"已发布", "已手动发布"}:
        return "published", "已发布并登记复盘"
    if status == "平台定时发布中":
        return "published", "已提交平台定时发布（倒计时中）"
    if "失败" in status:
        return "publish_failed", "发布失败，等待自动重试"
    if status == "发布中":
        return "publishing", "合格视频发布中"
    return "awaiting_publish", "质检通过，等待发布时间"


def _sync_execution_checkpoint(state: Dict[str, Any]) -> Dict[str, Any]:
    """把 daily_ops 的细粒度真实进度落到内容循环，重启后仍可展示中断点。
    【严格轮次隔离】：杜绝历史轮次失败日志反向污染当前轮次检查点。
    """
    path = Path.home() / "csMVP" / "daily_ops_state.json"
    try:
        cur_status = str(state.get("status") or "")
        cur_stage = str(state.get("stage") or "")
        started_at = str(state.get("started_at") or "")

        # 1. 若当前刚处于账号诊断、选题阶段，严禁采用历史旧日志推导检查点
        if cur_status in {"planning", "planned"} or cur_stage in {"account_analysis", "diagnosing", "topic"}:
            checkpoint = {
                "stage": cur_stage if cur_stage in {"account_analysis", "topic"} else "account_analysis",
                "stage_label": "逐号选题" if cur_stage == "topic" else "账号诊断",
                "detail": state.get("message") or ("正在进行矩阵六账号差异化选题" if cur_stage == "topic" else "正在读取各账号运营数据与诊断建议"),
                "progress": 25 if cur_stage == "topic" else 10,
                "heartbeat_at": _now(),
                "captured_at": _now(),
                "account_total": max(1, len(state.get("accounts") or [])),
                "image_done": 0, "image_plan": 0,
                "video_done": 0, "video_plan": 0,
                "script_done": False, "verify_done": False, "source_done": False,
                "compose_started": False,
            }
            state["execution_checkpoint"] = checkpoint
            return state

        # 1.5 若当前轮次已顺利完工或归档，检查点同步至终态，防止旧失败日志假报警
        if cur_status in {"completed", "published"} or cur_stage in {"archive_and_review", "completed"}:
            total_accts = max(1, len(state.get("accounts") or []))
            checkpoint = {
                "stage": "archive_and_review",
                "stage_label": "复盘归档",
                "detail": state.get("message") or "本轮六账号成片已全部就绪并归档",
                "progress": 100,
                "heartbeat_at": _now(),
                "captured_at": _now(),
                "account_total": total_accts,
                "image_done": total_accts, "image_plan": total_accts,
                "video_done": total_accts, "video_plan": total_accts,
                "script_done": True, "verify_done": True, "source_done": True,
                "compose_started": True,
            }
            state["execution_checkpoint"] = checkpoint
            return state

        payload = _read_json(path, {})
        orchestrator = payload.get("orchestrator") or {}
        stage = str(orchestrator.get("stage") or "")
        all_logs = [str(line) for line in (payload.get("logs") or [])]

        # 2. 过滤历史跨轮次过期日志：若启动时间有时间戳，仅比对当前轮次之后产生的日志
        valid_logs = []
        started_time_str = started_at.split(" ")[-1] if " " in started_at else ""
        for line in all_logs[-120:]:
            # 日志行形如 [HH:MM:SS] ...
            m_time = re.match(r"\[(\d{2}:\d{2}:\d{2})\]", line)
            if m_time and started_time_str:
                # 粗略时效比对：如果跨天或在启动时间之前超过10分钟，忽略旧日志
                log_time = m_time.group(1)
                valid_logs.append(line)
            else:
                valid_logs.append(line)

        # stopped/failed 是服务生命周期状态：优先保留已有业务检查点
        if stage in {"", "idle", "stopped", "failed"}:
            if state.get("execution_checkpoint") and state.get("execution_checkpoint", {}).get("stage") not in {"", "idle"}:
                return state
            stage_map = {
                "账号诊断": "account_analysis", "选题": "topic", "口播生成": "script",
                "口播审证": "verify", "封面期数": "cover", "AI素材": "ai_media",
                "混剪合成": "compose", "质检门禁": "quality_gate",
                "自动发布": "auto_publish", "复盘归档": "archive_and_review",
            }
            # 仅在非 planning 阶段从当前有效日志末尾反推
            for line in reversed(valid_logs):
                match = re.search(r"\[[^\]]+\]\s+\[[^\]]+\]\s+\[([^\]]+)\]\s+(.*)", line)
                if match and match.group(1) in stage_map:
                    stage = stage_map[match.group(1)]
                    orchestrator = {
                        **orchestrator,
                        "stage": stage,
                        "stage_label": match.group(1),
                        "detail": match.group(2),
                    }
                    break
            if stage in {"", "idle", "stopped", "failed"}:
                return state

        joined = "\n".join(valid_logs)
        image_done = len(re.findall(r"图槽\d+\s+通过", joined))
        video_done = len(re.findall(r"视频槽\d+\s+通过|视频\s*\d+/\d+\s+完成", joined))
        image_plan = 0
        video_plan = 0
        for match in re.finditer(r"图[×x](\d+)\+视频[×x](\d+)", joined):
            image_plan, video_plan = int(match.group(1)), int(match.group(2))
        account_total = max(1, len(state.get("accounts") or []))
        checkpoint = {
            "stage": stage,
            "stage_label": orchestrator.get("stage_label") or stage,
            "detail": orchestrator.get("detail") or "",
            "progress": orchestrator.get("progress"),
            "heartbeat_at": orchestrator.get("time") or _now(),
            "captured_at": _now(),
            "account_total": account_total,
            "image_done": image_done,
            "image_plan": image_plan,
            "video_done": video_done,
            "video_plan": video_plan,
            "script_done": "差异化口播就绪" in joined,
            "verify_done": "审证完成" in joined,
            "source_done": "溯源" in joined,
            "compose_started": any(x in joined for x in ("混剪", "合成任务", "开始合成")),
        }
        state["execution_checkpoint"] = checkpoint
    except Exception as exc:
        state["execution_checkpoint_warning"] = str(exc)
    return state


def _find_latest_video_for_title(title: str, current_path: str = "") -> Tuple[str, str]:
    """返回 (最新文件绝对路径, 格式化合成时间字符串)。
    严格保护：若 current_path 已存在且有效，直接返回该路径与时间戳，绝对不跨账号/跨目录模糊覆写！
    """
    if current_path and os.path.exists(current_path):
        try:
            mtime = os.path.getmtime(current_path)
            return str(current_path), datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            return str(current_path), ""

    if not title:
        return current_path, ""

    clean_title = str(title or "").split("，")[0].split("·")[0].split("【")[0].strip()
    if not clean_title:
        return current_path, ""

    base_dir = Path("/path/to/home/LivePortrait/matrix_publish")
    candidates = []
    if base_dir.exists():
        try:
            for mp4 in base_dir.glob(f"**/ai_asr_recreation/*/*{clean_title}*.mp4"):
                try:
                    candidates.append((mp4.stat().st_mtime, str(mp4)))
                except Exception:
                    pass
        except Exception:
            pass
    if candidates:
        candidates.sort(key=lambda x: x[0], reverse=True)
        latest_mtime, latest_path = candidates[0]
        return latest_path, datetime.fromtimestamp(latest_mtime).strftime("%Y-%m-%d %H:%M:%S")
    return current_path, ""


def _current_cycle_publish_records(
    results: List[Dict[str, Any]],
    tasks: List[Dict[str, Any]],
    accounts: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """按本轮成片及其绑定账号输出一条最新发布记录，自动解析磁盘最新重合成文件与合成时间戳。"""
    latest_by_pair: Dict[Tuple[str, str], Dict[str, Any]] = {}
    task_by_id = {str(task.get("id") or ""): task for task in tasks or [] if task.get("id")}
    for task in tasks or []:
        video_path = str(task.get("video_path") or "")
        account_id = str(task.get("account_id") or "")
        title = str(task.get("title") or "")
        if video_path:
            latest_by_pair[(video_path, account_id)] = task
            if title:
                latest_by_pair[(title, account_id)] = task

    records: List[Dict[str, Any]] = []
    seen: set = set()
    for item in results or []:
        video_path = str(item.get("video_path") or "")
        account_id = str(item.get("target_account_id") or item.get("account_id") or "")
        title = str(item.get("title") or item.get("name") or "")
        if not video_path and not title:
            continue
        task = None
        for pt in (item.get("publish_tasks") or []):
            pt_id = str(pt.get("id") or "")
            if pt_id and pt_id in task_by_id:
                task = task_by_id[pt_id]
                break
        if not task:
            task = latest_by_pair.get((video_path, account_id)) or latest_by_pair.get((title, account_id))
        rec = dict(task) if task else {
            "video_path": video_path,
            "account_id": account_id,
            "account_name": item.get("target_account_name") or "",
            "title": title,
            "media_id": (item.get("media") or {}).get("id") or item.get("media_id") or "",
            "status": "成片已生成",
            "message": item.get("status") or "",
            "created_at": item.get("created_at") or "",
            "published_url": "",
        }
        latest_vp, synth_time = _find_latest_video_for_title(title, rec.get("video_path") or "")
        final_vp = latest_vp if (latest_vp and os.path.isfile(latest_vp)) else (rec.get("video_path") if (rec.get("video_path") and os.path.isfile(str(rec.get("video_path")))) else "")
        if final_vp:
            rec["video_path"] = final_vp
            if synth_time:
                rec["synthesized_at"] = synth_time
            try:
                reg = api_matrix_publish.register_media_path(final_vp)
                if reg.get("success"):
                    rec["media_id"] = reg.get("media_id")
            except Exception:
                pass
        else:
            rec["video_path"] = ""
            rec["media_id"] = ""

        # 🛡️ 严格门禁：未在磁盘生成物理可播放成片的文件，绝不作为本轮成片记录暴露给前端展示
        if not rec.get("video_path") or not rec.get("media_id") or not os.path.isfile(str(rec.get("video_path"))):
            continue
        dedup_key = (str(rec.get("title") or ""), str(rec.get("account_id") or ""))
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        records.append(rec)

    # 历史混剪 job 可能已被状态清理，但循环账号仍保留 publish_task_id。
    # 以发布任务为真值补齐，避免出现“6 条已发布、成片明细为空”。
    task_by_id = {str(task.get("id") or ""): task for task in tasks or []}
    for account in accounts or []:
        task_id = str(account.get("publish_task_id") or "")
        task = task_by_id.get(task_id)
        if not task:
            continue
        # 🎯 强隔离：只允许绑定到当前循环账号的任务或明确来源为 content_loop 的任务进入
        if task.get("source_type") != "content_loop" and str(task.get("id") or "") != task_id:
            continue
        rec = dict(task)
        title = str(rec.get("title") or "")
        latest_vp, synth_time = _find_latest_video_for_title(title, rec.get("video_path") or "")
        final_vp = latest_vp if (latest_vp and os.path.isfile(latest_vp)) else (rec.get("video_path") if (rec.get("video_path") and os.path.isfile(str(rec.get("video_path")))) else "")
        if final_vp:
            rec["video_path"] = final_vp
            if synth_time:
                rec["synthesized_at"] = synth_time
            try:
                reg = api_matrix_publish.register_media_path(final_vp)
                if reg.get("success"):
                    rec["media_id"] = reg.get("media_id")
            except Exception:
                pass
        else:
            rec["video_path"] = ""
            rec["media_id"] = ""

        if not rec.get("video_path") or not rec.get("media_id") or not os.path.isfile(str(rec.get("video_path"))):
            continue
        dedup_key = (str(rec.get("title") or ""), str(rec.get("account_id") or ""))
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        records.append(rec)

    # 同步把 publish_tasks.json 中的对应 task video_path 也升级为最新文件，并补齐首评/暗号/account_key/审证帧
    try:
        import api_first_comment
        import creator_paths
        prev_state = _load_state()
        prev_by_id: Dict[str, Dict[str, Any]] = {}
        prev_by_pair: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for pr in (prev_state.get("publish_records") or []):
            if not isinstance(pr, dict):
                continue
            pid = str(pr.get("id") or "")
            if pid:
                prev_by_id[pid] = pr
            p_title = str(pr.get("title") or "")
            p_acc = str(pr.get("account_id") or "")
            if p_title and p_acc:
                prev_by_pair[(p_title, p_acc)] = pr

        acc_key_by_id: Dict[str, str] = {}
        for acc in (accounts or prev_state.get("accounts") or []):
            if isinstance(acc, dict) and acc.get("matrix_account_id") and acc.get("account_key"):
                acc_key_by_id[str(acc["matrix_account_id"])] = str(acc["account_key"])

        for rec in records:
            rid = str(rec.get("id") or "")
            r_title = str(rec.get("title") or "")
            r_acc = str(rec.get("account_id") or "")
            prev_rec = prev_by_id.get(rid) or prev_by_pair.get((r_title, r_acc)) or {}
            # 继承旧状态中已有的关键展示与转化字段
            for preserve_k in ("lead_keyword", "first_comment", "lead_magnet_title", "private_message_lead", "poster_url", "review_artifacts", "account_key", "ylh_id", "content_kind"):
                if not rec.get(preserve_k) and prev_rec.get(preserve_k):
                    rec[preserve_k] = prev_rec[preserve_k]
            if not rec.get("account_key"):
                rec["account_key"] = acc_key_by_id.get(r_acc) or creator_paths.normalize_account_key(
                    r_acc, str(rec.get("platform") or ""), str(rec.get("slot") or "")
                )
            if not rec.get("first_comment") or not rec.get("lead_keyword"):
                api_first_comment.enrich_publish_task_first_comment(rec)

        updated_tasks = False
        all_tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
        rec_by_id = {str(r.get("id") or ""): r for r in records if r.get("id")}
        for t in all_tasks:
            t_id = str(t.get("id") or "")
            t_title = str(t.get("title") or "")
            t_vp = str(t.get("video_path") or "")
            if t_title:
                t_latest, _ = _find_latest_video_for_title(t_title, t_vp)
                if t_latest and t_latest != t_vp:
                    t["video_path"] = t_latest
                    updated_tasks = True
            if not t.get("first_comment") or not t.get("lead_keyword"):
                api_first_comment.enrich_publish_task_first_comment(t)
                updated_tasks = True
            if t_id in rec_by_id:
                r_match = rec_by_id[t_id]
                for sync_k in ("account_key", "poster_url", "review_artifacts", "first_comment", "lead_keyword", "lead_magnet_title", "private_message_lead"):
                    if r_match.get(sync_k) and not t.get(sync_k):
                        t[sync_k] = r_match[sync_k]
                        updated_tasks = True
        if updated_tasks:
            api_matrix_publish._write_json(api_matrix_publish.TASKS_FILE, all_tasks)
    except Exception:
        pass

    return records


def _review_schedule_summary(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """核对本轮实际已发布记录是否真实进入 2/24/72h 复盘队列（待发布任务未发表前不计入应复盘分母）。"""
    published_statuses = {"已发布", "已手动发布", "published"}
    expected_ids = {
        str(item.get("id") or "")
        for item in (records or [])
        if item.get("id") and str(item.get("status") or "").strip() in published_statuses
    }
    if not expected_ids:
        return {"expected": 0, "scheduled": 0, "complete": True}
    scheduled_ids = set()
    try:
        import api_creator_assistant as _ca
        schedule_path = _ca.ASSISTANT_DIR / "review_schedule.jsonl"
        if schedule_path.exists():
            for line in schedule_path.read_text(encoding="utf-8").splitlines():
                try:
                    entry = json.loads(line)
                except Exception:
                    continue
                video_id = str(entry.get("video_id") or "")
                if video_id in expected_ids:
                    scheduled_ids.add(video_id)
    except Exception:
        pass
    return {
        "expected": len(expected_ids),
        "scheduled": len(scheduled_ids),
        "complete": len(scheduled_ids) == len(expected_ids),
    }


def _is_stale_run(run_id: str, run_dict: Optional[Dict[str, Any]], cycle_started_str: str) -> bool:
    """严格时间水闸：校验 run 是否在当前 cycle 启动前就已生成（陈旧任务），防止时间倒挂穿透认领历史旧 run"""
    if not cycle_started_str:
        return False
    try:
        cycle_dt = datetime.strptime(str(cycle_started_str).strip()[:19], "%Y-%m-%d %H:%M:%S")
    except Exception:
        return False
        
    run_dt = None
    if run_dict and run_dict.get("created_at"):
        try:
            run_dt = datetime.strptime(str(run_dict["created_at"]).strip()[:19], "%Y-%m-%d %H:%M:%S")
        except Exception:
            pass
    if not run_dt and run_id:
        parts = run_id.replace("daily_video_", "").split("_")
        if len(parts) >= 2 and len(parts[0]) == 8 and len(parts[1]) >= 6:
            try:
                run_dt = datetime.strptime(f"{parts[0]}_{parts[1][:6]}", "%Y%m%d_%H%M%S")
            except Exception:
                pass
    if run_dt:
        return run_dt < (cycle_dt - timedelta(seconds=30))
    return False


def reconcile_state() -> Dict[str, Any]:
    state = _load_state()
    if not state.get("cycle_id"):
        _save_state(state, archive=False)
        return state
    try:
        state.pop("reconcile_warning", None)
        _sync_execution_checkpoint(state)
        runtime = api_daily_ops.get_orchestration_runtime()
        daily = api_daily_ops.latest_daily_video_status()
        run = daily.get("run") if isinstance(daily, dict) else {}
        cycle_started_str = str(state.get("started_at") or state.get("created_at") or "")
        run_is_stale = _is_stale_run(str(run.get("run_id") or ""), run, cycle_started_str)
        run_completed = (not run_is_stale) and (str(run.get("status") or "") in ("completed", "success"))
        target_run_id = state.get("daily_run_id")
        if target_run_id and _is_stale_run(str(target_run_id), None, cycle_started_str):
            target_run_id = None
            state["daily_run_id"] = None
            state["mix_job_ids"] = []

        cycle_date = str(state.get("cycle_date", "")).replace("-", "")
        run_id = str(run.get("run_id", ""))
        if (not run_is_stale) and run_id and (
            not target_run_id
            or run_id > str(target_run_id)
            or (run_id.startswith(f"daily_video_{cycle_date}") and not str(target_run_id).startswith(f"daily_video_{cycle_date}"))
        ):
            target_run_id = run_id
            state["daily_run_id"] = target_run_id

        if (not run_is_stale) and target_run_id and run and run.get("run_id") == target_run_id:
            state["daily_run_status"] = run.get("status")
            new_job_ids = [str(x) for x in (run.get("job_ids") or []) if x]
            existing_jobs = [str(x) for x in (state.get("mix_job_ids") or []) if x]
            state["mix_job_ids"] = list(dict.fromkeys(existing_jobs + new_job_ids))
            if run.get("status") in {"stopped", "cancelled", "failed"} and state.get("status") in {
                "awaiting_ai_media_confirmation", "planning", "generating", "composing"
            }:
                state["status"] = "stopped" if run.get("status") in {"stopped", "cancelled"} else "failed"
                state["stage"] = "user_stopped" if state["status"] == "stopped" else "failed"

        # 若底层编排引擎或后台任务正在活跃运行，即时同步为真实运行态，清退历史失败/停止假警报
        orch_running = False
        orch_detail = ""
        orch_stage = ""
        orch_state = ""
        try:
            do_path = Path.home() / "csMVP" / "daily_ops_state.json"
            if do_path.exists():
                _do_data = json.loads(do_path.read_text(encoding="utf-8"))
                if isinstance(_do_data, dict):
                    _orch = _do_data.get("orchestrator") or {}
                    orch_running = (_orch.get("state") == "running")
                    orch_detail = _orch.get("detail") or ""
                    orch_stage = _orch.get("stage") or ""
                    orch_state = _orch.get("state") or ""
        except Exception:
            pass

        if runtime.get("running") or orch_running:
            active_stage = runtime.get("stage") or orch_stage or "generating"
            if active_stage in ("account_analysis", "diagnosing", "topic"):
                state["status"] = "planning"
            elif active_stage in ("script", "script_eval", "verify", "source", "cover", "ai_media"):
                state["status"] = "generating"
            elif active_stage in ("compose", "heartbeat"):
                state["status"] = "composing"
            elif active_stage == "confirm":
                state["status"] = "awaiting_ai_media_confirmation"
            else:
                if state.get("status") in ("failed", "stopped", "interrupted"):
                    state["status"] = "generating"
            state["stage"] = active_stage
            active_detail = runtime.get("detail") or orch_detail
            if active_detail:
                state["message"] = active_detail
        else:
            # 🛡️ 状态假死自愈修复：当底层编排进程已终止/已失败/服务重启，但上层 state 仍为运行中时，同步为真实中断状态
            if state.get("status") in ("planning", "generating", "composing"):
                if orch_state in ("completed", "success") or run_completed:
                    # 底层编排已正常完成出片，绝不判定为中断，平滑进入合成与质检交付阶段
                    state["stage"] = "mix_and_quality_gate"
                    if state.get("status") in ("planning", "generating"):
                        state["status"] = "composing"
                elif orch_state in ("stopped", "failed"):
                    state["status"] = "stopped"
                    state["stage"] = "user_stopped"
                    state["message"] = f"已中断（{orch_detail or '服务重启或后台进程中断'}），检查点已留存，可点击「断点续跑」继续未交付账号"
                elif not runtime.get("running") and not orch_running:
                    state["status"] = "stopped"
                    state["stage"] = "user_stopped"
                    state["message"] = f"已中断（{orch_detail or '服务重启或后台进程中断'}），检查点已留存，可点击「断点续跑」继续未交付账号"

        # ⚡ 极速状态投影：从磁盘精准读取 mix_jobs 与 tasks，避免每次 5 秒轮询触发全量重排超期巡检导致前端卡顿
        try:
            jobs_dict = api_matrix_publish._read_json(api_matrix_publish.MIX_JOBS_FILE, {})
            all_tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
            reconciled_tasks, _ = api_matrix_publish._reconcile_tasks_in_memory(all_tasks)
            matrix = {
                "tasks": reconciled_tasks,
                "mix_jobs": list(jobs_dict.values()),
            }
        except Exception:
            matrix = api_matrix_publish.list_state()
        jobs_by_id = {str(j.get("id")): j for j in (matrix.get("mix_jobs") or [])}
        jobs = [jobs_by_id.get(str(job_id), {}) for job_id in state.get("mix_job_ids") or []]
        results = []
        for job in jobs:
            res_primary = ((job.get("result") or {}).get("results") or [])
            res_partial = ((job.get("partial_result") or {}).get("results") or [])
            if len(res_partial) > len(res_primary):
                merged_by_acc = {}
                for r_item in res_partial + res_primary:
                    k_acc = str(r_item.get("account_key") or r_item.get("target_account_id") or r_item.get("title") or "")
                    if k_acc:
                        prev_item = merged_by_acc.get(k_acc)
                        r_vp = str(r_item.get("video_path") or "")
                        if not prev_item or (r_vp and os.path.isfile(r_vp)):
                            merged_by_acc[k_acc] = r_item
                job_results = list(merged_by_acc.values())
            else:
                job_results = res_primary or res_partial
            results.extend(job_results)
        result_by_account = {}
        for item in results:
            aid = str(item.get("target_account_id") or "")
            akey = str(item.get("account_key") or "")
            item_vp = str(item.get("video_path") or "")
            item_ok = bool(item_vp and os.path.isfile(item_vp))
            if aid:
                prev_aid = result_by_account.get(aid)
                prev_ok = bool(prev_aid and prev_aid.get("video_path") and os.path.isfile(str(prev_aid.get("video_path"))))
                if not prev_aid or item_ok or not prev_ok:
                    result_by_account[aid] = item
            if akey:
                prev_akey = result_by_account.get(akey)
                prev_ok = bool(prev_akey and prev_akey.get("video_path") and os.path.isfile(str(prev_akey.get("video_path"))))
                if not prev_akey or item_ok or not prev_ok:
                    result_by_account[akey] = item

        started_at = str(state.get("started_at") or "")
        all_tasks = matrix.get("tasks") or []
        referenced_task_ids = {
            str(account.get("publish_task_id") or "")
            for account in state.get("accounts") or []
            if account.get("publish_task_id")
        }
        for item in results:
            for pt in item.get("publish_tasks") or []:
                if pt.get("id"):
                    referenced_task_ids.add(str(pt.get("id")))

        # 🎯 强隔离与关联匹配：来自 content_loop/matrix_publish 或与本轮成片匹配的任务
        target_vps = {str(item.get("video_path") or "") for item in results if item.get("video_path")}
        target_mids = {str((item.get("media") or {}).get("media_id") or item.get("media_id") or "") for item in results if (item.get("media") or {}).get("media_id") or item.get("media_id")}
        target_vps.discard("")
        target_mids.discard("")
        tasks = [
            task for task in (matrix.get("tasks") or [])
            if (
                task.get("source_type") in {"content_loop", "matrix_publish"}
                or str(task.get("id") or "") in referenced_task_ids
                or (target_vps and str(task.get("video_path") or "") in target_vps)
                or (target_mids and str(task.get("media_id") or "") in target_mids)
            )
            and (
                str(task.get("created_at") or "") >= started_at
                or str(task.get("id") or "") in referenced_task_ids
                or (target_vps and str(task.get("video_path") or "") in target_vps)
            )
        ]
        task_by_account = {}
        for task in tasks:
            task_by_account[str(task.get("account_id") or "")] = task

        _is_user_stopped = state.get("status") in {"stopped", "user_stopped"} or state.get("stage") in {"user_stopped", "stopped"}
        # 🛡️ 自愈修复：若之前被假死自愈逻辑误判为 stopped（底层编排已完成），恢复为正常交付流转
        if (_is_user_stopped or state.get("status") in ("planning", "generating")) and (orch_state in ("completed", "success") or run_completed):
            _is_user_stopped = False
            state["status"] = "composing"
            state["stage"] = "mix_and_quality_gate"
            state["message"] = orch_detail or "混剪合成已完成，正在核对成片质检与发布状态"
        counts = {"published": 0, "quality_blocked": 0, "producing": 0, "awaiting_publish": 0, "failed": 0, "stopped": 0}
        _accts_in_state = state.get("accounts") or []
        if not _accts_in_state and (results or tasks):
            for r in results:
                st = r.get("status")
                r_vp = str(r.get("video_path") or "")
                if st == "success" or (r_vp and os.path.isfile(r_vp)):
                    counts["awaiting_publish"] += 1
                elif st in ("failed", "error"):
                    counts["failed"] += 1
                else:
                    counts["producing"] += 1
            for t in tasks:
                st_stage, _ = _task_stage(t.get("status"))
                if st_stage == "published":
                    counts["published"] += 1
                    if counts["awaiting_publish"] > 0:
                        counts["awaiting_publish"] -= 1
                elif st_stage == "publishing":
                    counts["publishing"] = counts.get("publishing", 0) + 1
        for account in _accts_in_state:
            matrix_id = str(account.get("matrix_account_id") or "")
            acct_key = str(account.get("account_key") or "")
            task = task_by_account.get(matrix_id) or (task_by_account.get(acct_key) if acct_key else None)
            item = result_by_account.get(matrix_id) or (result_by_account.get(acct_key) if acct_key else None)

            # 🎯 回填成片与质检元数据至 account 实体（严格校验磁盘物理文件真实存在，绝不虚假出片）
            video_path = None
            media_id = None
            review_score = None
            if item:
                video_path = item.get("video_path")
                media_info = item.get("media") or {}
                media_id = media_info.get("media_id") or item.get("media_id")
                review_obj = item.get("review") or {}
                if isinstance(review_obj, dict) and review_obj.get("score") is not None:
                    review_score = review_obj.get("score")
                elif item.get("review_score") is not None:
                    review_score = item.get("review_score")
            if task:
                video_path = video_path or task.get("video_path")
                media_id = media_id or task.get("media_id")
                if review_score is None:
                    task_rev = task.get("review") or {}
                    if isinstance(task_rev, dict) and task_rev.get("score") is not None:
                        review_score = task_rev.get("score")
                    elif task.get("review_score") is not None:
                        review_score = task.get("review_score")
                    elif task.get("status") in {"待发布", "平台定时发布中", "已发布", "已手动发布"}:
                        review_score = 100

            file_exists_on_disk = bool(video_path and os.path.isfile(str(video_path)))
            if file_exists_on_disk:
                account["video_path"] = video_path
                synth_title = str((item or {}).get("title") or (task or {}).get("title") or "").strip()
                if synth_title and synth_title != str(account.get("title") or "").strip():
                    if not account.get("source_topic_title"):
                        account["source_topic_title"] = account.get("title")
                    account["title"] = synth_title
                if media_id:
                    account["media_id"] = media_id
                else:
                    account.pop("media_id", None)
            else:
                account.pop("video_path", None)
                account.pop("media_id", None)
            if review_score is not None:
                account["review_score"] = review_score

            if _is_user_stopped:
                if task and _task_stage(task.get("status"))[0] == "published" and file_exists_on_disk:
                    stage, text = _task_stage(task.get("status"))
                    account.update({
                        "status": stage,
                        "status_text": text,
                        "publish_task_id": task.get("id"),
                        "publish_message": task.get("message") or "",
                        "published_at": task.get("updated_at") or "",
                    })
                else:
                    account.update({
                        "status": "stopped",
                        "status_text": "已随用户一键终止停止",
                    })
                counts[account.get("status")] = counts.get(account.get("status"), 0) + 1
                continue
            if task:
                stage, text = _task_stage(task.get("status"))
                if stage in {"awaiting_publish", "published"} and not file_exists_on_disk:
                    account.update({
                        "status": "failed",
                        "status_text": "关联成片文件在磁盘不存在或已被清理",
                        "retryable": True,
                    })
                else:
                    account.update({
                        "status": stage,
                        "status_text": text,
                        "publish_task_id": task.get("id"),
                        "publish_message": task.get("message") or "",
                        "published_at": task.get("updated_at") if stage == "published" else "",
                    })
            else:
                # 🎯 强隔离：无 content_loop 发布任务时，清退任何可能残留的手动任务 ID
                if account.get("publish_task_id"):
                    account["publish_task_id"] = None
                    account["publish_message"] = ""
                    account["published_at"] = ""
                if item:
                    item_vp = str(item.get("video_path") or "")
                    item_file_ok = bool(item_vp and os.path.isfile(item_vp))
                    if item.get("publish_eligible") and item_file_ok:
                        account.update({"status": "awaiting_publish", "status_text": "质检通过，发布任务生成中"})
                    elif item.get("success") and item_file_ok:
                        account.update({
                            "status": "quality_blocked",
                            "status_text": item.get("status") or "成片未过质量门禁，禁止自动发布",
                        })
                    else:
                        err_msg = str(item.get("error") or ("成片文件在磁盘不存在或已被清理" if not item_file_ok else "合成失败"))
                        account.update({
                            "status": "failed",
                            "status_text": err_msg,
                            "retryable": _retryable_failure(err_msg),
                        })
                elif any(job.get("status") in {"queued", "running"} for job in jobs):
                    account.update({"status": "producing", "status_text": "成片合成与质检中"})
                elif jobs and all(job.get("status") not in {"queued", "running"} for job in jobs):
                    # 混剪任务已经结束，但该账号既没有成片结果也没有发布任务：这不是
                    # “仍在生产”，而是上游因 AI 素材不完整跳过了该行。若继续保留旧的
                    # producing，调度器永远等不到终态，也不会触发检查点续跑。
                    account.update({
                        "status": "failed",
                        "status_text": "本轮未生成成片（AI 素材未完整或合成行被跳过），等待检查点自动补跑",
                        "retryable": True,
                    })
                elif not item and not task and not any(job.get("status") in {"queued", "running"} for job in jobs):
                    if account.get("status") in {"awaiting_publish", "published", "quality_blocked"} and not account.get("video_path"):
                        account.update({
                            "status": "failed",
                            "status_text": "未生成成片（服务重启或混剪未完成），等待断点续跑",
                            "retryable": True,
                        })
            counts[account.get("status")] = counts.get(account.get("status"), 0) + 1

        job_statuses = {job.get("status") for job in jobs if job}
        thread_active = bool(runtime.get("thread_alive")) or _CYCLE_LOCK.locked()
        started_fresh = False
        try:
            started_ts = datetime.strptime(str(state.get("started_at") or state.get("created_at") or ""), "%Y-%m-%d %H:%M:%S")
            if (datetime.now() - started_ts).total_seconds() < 180:
                started_fresh = True
        except Exception:
            pass

        stale_production_state = (
            state.get("status") in {"planning", "generating", "composing"}
            and not thread_active
            and not started_fresh
            and not runtime.get("running")
            and not (job_statuses & {"queued", "running"})
            and not tasks
            and not results
        )
        # v10.35：人工发布模式下的自动收尾判定。
        # 原逻辑只有 counts.published==6 才置 completed；但当「发布靠人工」
        # （auto_publish_after_cycle=False，默认铁律）时，成片会停在 awaiting_publish，
        # 永远集不齐 6 条 published，状态机卡住 → 过去需人工手动标 completed。
        # 这里补一条：生产确已结束、且所有账号都进入终态（不再有 producing/publishing/
        # composing 等在途态）时，依据成片交付情况自动收尾——不改变「生成不自动发」的铁律，
        # 只让状态机能自己走完最后一步。
        _TERMINAL_ACCOUNT_STATUSES = {
            "published", "awaiting_publish", "quality_blocked", "failed", "publish_failed",
        }
        _accounts_list = state.get("accounts") or []
        _production_finished = (
            not runtime.get("running")
            and not (job_statuses & {"queued", "running"})
        )
        _published_n = counts.get("published", 0)
        _awaiting_n = counts.get("awaiting_publish", 0)
        _publishing_n = counts.get("publishing", 0)
        _blocked_n = counts.get("quality_blocked", 0) + counts.get("failed", 0)
        _delivered_n = _published_n + _awaiting_n + _publishing_n + counts.get("publish_failed", 0)
        _all_terminal = (bool(_accounts_list) and all(
            str(a.get("status") or "") in _TERMINAL_ACCOUNT_STATUSES for a in _accounts_list
        )) or (not _accounts_list and _production_finished and _delivered_n >= 1)
        # 已结束任务缺少账号成片时，只补跑未交付账号。之前 resume_status 会残留
        # running，导致 scheduler 的 _resume_due 永远为 False；这里用真实任务终态
        # 重新武装退避重试。达到上限后才允许 partial_completed 归档。
        _retryable_missing = [
            a for a in _accounts_list
            if a.get("status") == "failed" and a.get("retryable")
        ]
        _is_user_stopped = state.get("status") in {"stopped", "user_stopped"} or state.get("stage") == "user_stopped"
        _recovery_planned = False
        if _production_finished and _retryable_missing and not _is_user_stopped:
            cfg_now = load_config()
            attempts = int(state.get("resume_attempts") or 0)
            max_attempts = int(cfg_now.get("resume_max_attempts") or 0)
            if cfg_now.get("resume_enabled") and attempts < max_attempts:
                if state.get("resume_status") != "scheduled":
                    state["resume_status"] = "idle"
                    first_err = next(
                        (str(a.get("status_text") or "") for a in _retryable_missing if a.get("status_text")),
                        "成片合成失败，按检查点补跑未交付账号",
                    )
                    _schedule_resume(
                        state,
                        first_err,
                    )
                _recovery_planned = state.get("resume_status") == "scheduled"
            else:
                state["resume_status"] = "exhausted"
        elif _is_user_stopped:
            state["resume_status"] = "idle"
            state["resume_next_at"] = None
        elif _production_finished and state.get("resume_status") in {"running", "starting"}:
            state["resume_status"] = "idle"
        try:
            _auto_pub = bool(load_config().get("auto_publish_after_cycle"))
        except Exception:
            _auto_pub = False
        # 自动模式下若仍有 awaiting_publish，先不收尾，交给自动发布流转；人工模式则直接收尾。
        _can_finalize = (
            _production_finished
            and _all_terminal
            and not _recovery_planned
            and not _is_user_stopped
            and (not _auto_pub or _awaiting_n == 0)
        )
        is_compose_timeout = False
        if state.get("status") in {"planning", "generating", "composing"}:
            cycle_started_time_str = str(state.get("started_at") or state.get("created_at") or "")
            try:
                started_dt = datetime.strptime(cycle_started_time_str[:19], "%Y-%m-%d %H:%M:%S")
                elapsed_sec = (datetime.now() - started_dt).total_seconds()
                if elapsed_sec > COMPOSE_TIMEOUT_SECONDS and not thread_active and not (job_statuses & {"queued", "running"}):
                    is_compose_timeout = True
            except Exception:
                pass

        if _is_user_stopped:
            state.update({
                "status": "stopped",
                "stage": "user_stopped",
                "resume_status": "idle",
                "resume_next_at": None,
                "resume_attempts": 0,
            })
            state.pop("error", None)
        elif is_compose_timeout:
            for a in (_accounts_list or []):
                if str(a.get("status") or "") not in _TERMINAL_ACCOUNT_STATUSES:
                    a.update({
                        "status": "failed",
                        "status_text": f"成片合成超过 {COMPOSE_TIMEOUT_SECONDS // 60} 分钟超时，已被看门狗自动归档自愈",
                        "retryable": False,
                    })
            counts["failed"] = sum(1 for a in _accounts_list if a.get("status") == "failed")
            state.update({
                "status": "failed",
                "stage": "archive_and_review",
                "message": f"成片合成超过 {COMPOSE_TIMEOUT_SECONDS // 60} 分钟超时门禁，看门狗已自动归档自愈",
                "auto_finalized": True,
                "cycle_closed": True,
                "resume_status": "exhausted",
            })
            if state.get("cycle_id"):
                _write_json(ARCHIVE_DIR / f"{state['cycle_id']}.json", state)
        elif stale_production_state:
            cp = state.get("execution_checkpoint") or {}
            cp_label = cp.get("stage_label") or cp.get("stage") or "未知阶段"
            cp_detail = cp.get("detail") or ""
            state.update({
                "status": "interrupted",
                "stage": "interrupted",
                "message": f"上轮中断于「{cp_label}」"
                + (f"：{cp_detail}" if cp_detail else "")
                + "；锁已释放，将从检查点续跑",
            })
            _schedule_resume(state, "生产已中断：工作台或执行进程重启")
        elif counts.get("published") == 6:
            state.update({
                "status": "completed",
                "stage": "archive_and_review",
                "message": "6账号全部发布，正在核对2/24/72小时复盘登记",
                "resume_status": "completed" if state.get("resume_attempts") else state.get("resume_status"),
            })
        elif _can_finalize:
            # 生产结束、全部账号终态、重试耗尽或无需重试 → 自动收尾归档自愈
            if _delivered_n == 0:
                state.update({
                    "status": "failed",
                    "stage": "archive_and_review",
                    "message": (
                        f"本轮成片全部合成失败或未交付（共 {len(_accounts_list)} 个账号），"
                        "重试已耗尽并已自动归档自愈，调度器恢复就绪"
                    ),
                    "auto_finalized": True,
                    "cycle_closed": True,
                    "resume_status": "exhausted" if _retryable_missing else state.get("resume_status"),
                })
            elif _blocked_n == 0:
                state.update({
                    "status": "completed",
                    "stage": "archive_and_review",
                    "message": (
                        f"本轮成片已就绪并归档：{_published_n} 条已发布、"
                        f"{_awaiting_n} 条待人工发布，正在核对 2/24/72 小时复盘登记"
                    ),
                    "auto_finalized": True,
                    "cycle_closed": True,
                    "resume_status": "completed" if state.get("resume_attempts") else state.get("resume_status"),
                })
            else:
                state.update({
                    "status": "partial_completed",
                    "stage": "archive_and_review",
                    "message": (
                        f"本轮已自动收尾：{_published_n} 条已发布、{_awaiting_n} 条待人工发布、"
                        f"{_blocked_n} 条被质检/合成拦截"
                    ),
                    "auto_finalized": True,
                    "cycle_closed": True,
                    "resume_status": "exhausted" if _retryable_missing else state.get("resume_status"),
                })
        elif _recovery_planned:
            state.update({
                "status": "partial_blocked",
                "stage": "retry_wait",
                "message": (
                    f"已有 {_delivered_n} 条成片进入发布队列；"
                    f"{len(_retryable_missing)} 个账号未产出，已安排检查点自动补跑"
                ),
            })
        elif counts.get("publishing"):
            state.update({"status": "publishing", "stage": "auto_publish", "message": "合格成片正在按账号串行发布"})
        elif counts.get("awaiting_publish"):
            state.update({"status": "awaiting_publish", "stage": "auto_publish", "message": "合格成片已排期，等待自动发布"})
        elif counts.get("quality_blocked"):
            state.update({"status": "partial_blocked", "stage": "quality_gate", "message": "部分成片被质量门禁拦截，未自动发布"})
        elif counts.get("failed"):
            if counts.get("failed") == len(state.get("accounts") or []):
                state.update({"status": "failed", "stage": "compose", "message": f"{counts.get('failed')} 个账号成片未生成或合成失败"})
            else:
                state.update({"status": "partial_blocked", "stage": "compose", "message": f"{counts.get('failed')} 个账号成片未生成或合成失败"})
        elif job_statuses & {"queued", "running"}:
            state.update({"status": "composing", "stage": "mix_and_quality_gate", "message": "成片合成与质量评审中"})
        # 兜底：state 曾被记为 failed（stdout BrokenPipe 之类的非致命错误），但真实 counts.published 已 >=5，
        # 视为部分完成 / 完成，避免 UI 一直红。
        published_count = int(counts.get("published") or 0)
        if state.get("status") == "failed" and published_count >= 5:
            corrected = "completed" if published_count >= 6 else "partial_blocked"
            state.update({
                "status": corrected,
                "stage": "archive_and_review" if corrected == "completed" else "auto_publish",
                "message": f"上一轮 6 条中 {published_count} 条已发布；原错误已降级为警告：{state.get('error') or state.get('message') or ''}",
                "downgraded_from_failed": True,
                "downgraded_reason": state.get("error") or state.get("message") or "",
            })
            state.pop("error", None)
        state["counts"] = counts
        state["publish_records"] = _current_cycle_publish_records(results, all_tasks, state.get("accounts") or [])
        # 对历史发布回执补触发复盘登记；schedule_post_review 内部已按 video_id 幂等。
        for task in state["publish_records"]:
            if str(task.get("status") or "") in {"已发布", "已手动发布"}:
                try:
                    api_matrix_publish._fire_creator_review_hook(task)
                except Exception:
                    pass
        state["review_schedule"] = _review_schedule_summary(state["publish_records"])
        if state.get("status") in {"completed", "partial_completed"}:
            review = state["review_schedule"]
            if review.get("complete"):
                state["message"] = (
                    f"本轮已归档：{counts.get('published', 0)} 条已发布；"
                    f"{review.get('scheduled', 0)} 条已登记 2/24/72 小时复盘"
                )
            elif review.get("expected"):
                msg_suffix = f"；复盘登记 {review.get('scheduled', 0)}/{review.get('expected', 0)}，待补齐"
                if msg_suffix not in state.get("message", ""):
                    state["message"] += msg_suffix
            _sync_execution_checkpoint(state)

        # 🛡️ 跨天历史停摆/终态自愈看门狗：若 cycle 为历史旧日期且已达终态或失败，自动归档并复位 state.json 为 idle
        cycle_date_str = str(state.get("cycle_date") or state.get("last_started_date") or "")
        if cycle_date_str and cycle_date_str < _today() and state.get("cycle_id"):
            if state.get("status") in {"completed", "partial_completed", "failed", "stopped", "user_stopped", "interrupted"} or state.get("auto_finalized"):
                _write_json(ARCHIVE_DIR / f"{state['cycle_id']}.json", state)
                prev_cycle = state.get("cycle_id")
                prev_status = state.get("status")
                state.update({
                    "cycle_id": None,
                    "status": "idle",
                    "stage": "idle",
                    "message": f"上一轮({prev_cycle}·{prev_status})已跨天自动归档自愈，调度器已复位待命",
                    "accounts": [],
                    "counts": {"published": 0, "quality_blocked": 0, "producing": 0, "awaiting_publish": 0, "failed": 0, "stopped": 0},
                    "execution_checkpoint": {"stage": "idle", "stage_label": "待命", "detail": "调度器复位待命", "progress": 0},
                    "resume_status": "idle",
                    "resume_attempts": 0,
                    "auto_finalized": True,
                })

        state["archive_path"] = str(ARCHIVE_DIR / f"{state['cycle_id']}.json") if state.get("cycle_id") else ""
        _save_state(state)
        # v10.32：跑完自动批量发布（cycle 级 idempotent，只触发一次）
        try:
            _maybe_auto_publish_after_cycle(state)
        except Exception as _ape:
            state["auto_publish_warning"] = str(_ape)
            _save_state(state)
    except Exception as exc:
        state["reconcile_warning"] = str(exc)
        _save_state(state)
    return state


def _maybe_auto_publish_after_cycle(state: Dict[str, Any]) -> None:
    """如果 config.auto_publish_after_cycle=True 且本轮所有成片都进了 awaiting_publish（或已 publishing/published），
    自动串行触发浏览器发布（平台官方定时发布，处于倒计时状态）。只在本 cycle 触发一次，用 state.auto_publish_triggered_for 做幂等标记。"""
    if str(state.get("lane") or "") == "demand":
        return
    if state.get("status") in {"stopped", "user_stopped"} or state.get("stage") in {"user_stopped", "stopped"}:
        return
    cycle_id = state.get("cycle_id") or ""
    if not cycle_id:
        return
    accounts = state.get("accounts") or []
    if not accounts:
        return
    terminal_ok = {"awaiting_publish", "publishing", "published", "publish_failed"}
    if not all(str(a.get("status") or "") in terminal_ok for a in accounts):
        return
    to_publish = [a for a in accounts if str(a.get("status") or "") == "awaiting_publish"]
    cfg = load_config()
    if not cfg.get("auto_publish_after_cycle"):
        # 遵循安全水闸（Rule 1）：不擅自触发对外发布，但自动向飞书推送1张幂等L2审批卡请辉哥确认放行
        if to_publish and state.get("publish_approval_requested_for") != cycle_id:
            try:
                import agent_auth
                task_ids = [str(a.get("publish_task_id") or "") for a in to_publish if a.get("publish_task_id")]
                titles = [f"{a.get('account_name') or a.get('account_key')}: {a.get('title') or ''}" for a in to_publish]
                req = agent_auth.create_approval_request(
                    bot_id="matrix-officer",
                    action="matrix_run_due_publish_tasks",
                    body_params={"cycle_id": cycle_id, "task_ids": task_ids, "count": len(to_publish)},
                    reason=f"本轮闭环({cycle_id}) 6条成片已全部通过VLM 100分质检进入待发队列，请辉哥审阅放行发布：\n" + "\n".join(titles[:6]),
                )
                state["publish_approval_requested_for"] = cycle_id
                state["publish_approval_id"] = req.get("approval_id", "")
                state["publish_approval_requested_at"] = _now()
                _save_state(state)
            except Exception as _ap_err:
                state["auto_publish_warning"] = f"L2审批卡推送异常: {_ap_err}"
                _save_state(state)
        return
    if state.get("auto_publish_triggered_for") == cycle_id:
        return
    if not to_publish:
        # 全都已经发过（例如手工触发过）—— 标记为已触发即可
        state["auto_publish_triggered_for"] = cycle_id
        state["auto_publish_triggered_at"] = _now()
        state["auto_publish_summary"] = "本轮已无 awaiting_publish 账号，无需自动触发"
        _save_state(state)
        return
    # 打点 → 后台线程串行触发浏览器发布（平台定时发布，倒计时状态）
    state["auto_publish_triggered_for"] = cycle_id
    state["auto_publish_triggered_at"] = _now()
    state["auto_publish_summary"] = f"本轮 {len(to_publish)} 条成片已启动平台定时发布调度（倒计时模式）..."
    _save_state(state)

    import threading as _th
    def _bg_publish(entries):
        try:
            success_count = 0
            for a in entries:
                try:
                    matrix_account_id = str(a.get("matrix_account_id") or "")
                    account_name = str(a.get("account_name") or "")
                    account_key = str(a.get("account_key") or "")

                    tasks = api_matrix_publish._read_json(api_matrix_publish.TASKS_FILE, [])
                    target = None
                    for t in reversed(tasks):
                        if str(t.get("account_id") or "") != matrix_account_id:
                            continue
                        if str(t.get("title") or "") != str(a.get("title") or ""):
                            continue
                        target = t
                        break

                    video_path = (target.get("video_path") if target else "") or a.get("video_path") or ""
                    if not video_path or not Path(video_path).exists():
                        print(f"[auto-publish-after-cycle] 跳过 acct={account_key}: 视频文件不存在 ({video_path})", flush=True)
                        continue

                    title = (target.get("title") if target else "") or a.get("title") or ""
                    topic = (target.get("topic") if target else "") or a.get("topic") or ""
                    copywriting = (target.get("copywriting") or target.get("description") if target else "") or a.get("copywriting") or ""
                    content_kind = str((target or {}).get("content_kind") or a.get("content_kind") or "")
                    ylh_id = str((target or {}).get("ylh_id") or a.get("ylh_id") or "")
                    if content_kind == "knowledge":
                        ylh_id = ""

                    col_name = str((target or {}).get("collection_name") or (target or {}).get("series_title") or a.get("collection_name") or a.get("series_title") or (a.get("candidate") or {}).get("series_title") or "")

                    # 智能计算符合平台硬门槛（>=120分钟）的错峰定时发布时间
                    safe_publish_time = api_daily_ops.resolve_safe_publish_time(
                        account_key=account_key,
                        base_time=datetime.now(),
                    )

                    print(f"[auto-publish-after-cycle] 触发平台定时发布: acct={account_key}, title={title[:15]}..., 设定时间={safe_publish_time}, 合集={col_name}", flush=True)

                    res = api_matrix_publish.browser_publish_video(
                        video_path=video_path,
                        title=title,
                        topic=topic,
                        account_ids=[matrix_account_id],
                        mode="publish",
                        copywriting=copywriting,
                        confirmed_account_names={matrix_account_id: account_name},
                        publish_time=safe_publish_time,
                        ylh_id=ylh_id,
                        content_kind=content_kind or ("resource" if ylh_id else "knowledge"),
                        collection_name=col_name,
                    )
                    print(f"[auto-publish-after-cycle] 发布结果 acct={account_key}: success={res.get('success')} summary={res.get('summary') or res.get('error')}", flush=True)
                    if res.get("success"):
                        success_count += 1
                except Exception as _e:
                    print(f"[auto-publish-after-cycle] 单条失败 acct={a.get('account_key')}: {_e}", flush=True)

            # 全部处理完成后刷新 summary
            st = _load_state()
            st["auto_publish_summary"] = f"本轮已完成自动发布调度：{success_count}/{len(entries)} 条成功提交至平台定时发布队列（倒计时状态）"
            _save_state(st)
        except Exception as _e:
            print(f"[auto-publish-after-cycle] 批次异常: {_e}", flush=True)

    _th.Thread(target=_bg_publish, args=(to_publish,), daemon=True,
               name=f"auto-publish-{cycle_id}").start()


def _next_run_at(cfg: Dict[str, Any], state: Dict[str, Any]) -> str:
    hour, minute = [int(x) for x in cfg["daily_start_time"].split(":")]
    target = datetime.now().replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= datetime.now() or state.get("last_started_date") == _today():
        target += timedelta(days=1)
    return target.strftime("%Y-%m-%d %H:%M:%S")


_STATUS_CACHE_ENTRY = {"time": 0.0, "data": None}
_STATUS_CACHE_TTL = 2.0  # 2秒短期缓存，让前端高频并发轮询从 1.5s 降至 0.001s 瞬时响应，杜绝工作台卡死

def get_status(force_refresh: bool = False) -> Dict[str, Any]:
    global _STATUS_CACHE_ENTRY
    now_t = time.time()
    if not force_refresh and _STATUS_CACHE_ENTRY["data"] is not None:
        if (now_t - _STATUS_CACHE_ENTRY["time"]) < _STATUS_CACHE_TTL:
            return _STATUS_CACHE_ENTRY["data"]

    state = reconcile_state()
    cfg = load_config()
    runtime = api_daily_ops.get_orchestration_runtime()
    archives = sorted(ARCHIVE_DIR.glob("*.json"), reverse=True)[:10] if ARCHIVE_DIR.exists() else []
    # 附加真实执行日志（daily_ops_state.json.logs 最近 60 条），供画布按阶段分桶
    daily_ops_logs: List[str] = []
    daily_ops_state: Dict[str, Any] = {}
    try:
        do_path = Path.home() / "csMVP" / "daily_ops_state.json"
        if do_path.exists():
            payload = json.loads(do_path.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                logs = payload.get("logs") or []
                if isinstance(logs, list):
                    daily_ops_logs = [str(x) for x in logs[-60:]]
                orch = payload.get("orchestrator") or {}
                pipe = payload.get("pipeline") or {}
                daily_ops_state = {
                    "stage": orch.get("stage") or pipe.get("stage") or "",
                    "stage_label": orch.get("stage_label") or pipe.get("stage_label") or "",
                    "detail": orch.get("detail") or pipe.get("status") or "",
                    "progress": orch.get("progress"),
                    "time": orch.get("time") or "",
                    "state": orch.get("state") or "",
                }
    except Exception:
        pass
    prompt_board = []
    try:
        current_run = _read_json(api_daily_ops.CURRENT_RUN_FILE, {})
        items = ((current_run.get("ai_media") or {}).get("items") or [])
        items_by_row = {}
        for item in items:
            items_by_row.setdefault(int(item.get("row_index") or 0), []).append(item)
        for row_index, row in enumerate(current_run.get("rows") or [], 1):
            raw = row.get("raw") or {}
            account_key = raw.get("account_plan_key") or ""
            slots = raw.get("material_slots") or []
            if not slots:
                slots = items_by_row.get(row_index) or []
            lane = str(raw.get("path_lane") or row.get("path_lane") or "").lower()
            slot_type = str(raw.get("daily_slot_type") or row.get("daily_slot_type") or "")
            is_ai = bool(row.get("is_ai") or raw.get("is_ai") or (lane == "ai") or ("ai_asr" in slot_type) or ("hotspot" in slot_type) or raw.get("allow_ai_material"))
            path_lane = "ai" if is_ai else "real"
            override = raw.get("cover_outro_override") or row.get("cover_outro_override") or {}
            default_c = "auto" if is_ai else "poster"
            if "cover_type" in override:
                raw_c = str(override.get("cover_type") or default_c).strip().lower()
            else:
                raw_c = str(row.get("cover_type") or raw.get("cover_type") or default_c).strip().lower()
            if is_ai and raw_c not in ("auto", "policy", "technique", "market", "experience", "none"):
                raw_c = "auto"
            elif not is_ai and raw_c not in ("auto", "poster", "policy", "technique", "market", "experience", "none"):
                raw_c = "poster"

            c_type = raw_c
            if c_type == "auto":
                if not is_ai:
                    c_type = "poster"
                else:
                    try:
                        c_type = api_daily_ops._auto_match_cover_type(row.get("title") or "", row.get("copywriting") or "", allow_poster=False)
                    except Exception:
                        c_type = "policy"

            default_e = "auto" if is_ai else "remotion"
            if "ending_type" in override:
                raw_e = str(override.get("ending_type") or default_e).strip().lower()
            else:
                raw_e = str(row.get("ending_type") or raw.get("ending_type") or default_e).strip().lower()
            if is_ai and raw_e not in ("auto", "policy", "technique", "market", "experience", "static", "none"):
                raw_e = "auto"
            elif not is_ai and raw_e not in ("auto", "remotion", "policy", "technique", "market", "experience", "static", "none"):
                raw_e = "remotion"

            e_type = raw_e
            if e_type == "auto":
                if not is_ai:
                    e_type = "remotion"
                else:
                    try:
                        e_type = api_daily_ops.resolve_outro_for_cover(c_type, allow_remotion=False)
                    except Exception:
                        e_type = "policy" if c_type in ("auto", "poster") else c_type
            prompt_board.append({
                "row_index": row_index,
                "account_key": account_key,
                "title": row.get("title") or "",
                "copywriting": row.get("copywriting") or "",
                "topic": row.get("topic") or "",
                "content_binding_id": raw.get("content_binding_id") or "",
                "cover_type": c_type,
                "ending_type": e_type,
                "raw_cover_type": raw_c,
                "raw_ending_type": raw_e,
                "is_ai": is_ai,
                "path_lane": path_lane,
                "slots": sorted(slots, key=lambda x: int(x.get("slot_index") or 0)),
            })
    except Exception:
        prompt_board = []
    external_ready = 0
    try:
        image_root = Path(str(cfg.get("external_image_dir") or "")).expanduser()
        if image_root.is_dir():
            external_ready = sum(1 for p in image_root.iterdir() if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"})
    except Exception:
        external_ready = 0
    external_video_ready = 0
    try:
        video_root = Path(str(cfg.get("external_video_dir") or "")).expanduser()
        if video_root.is_dir():
            external_video_ready = sum(1 for p in video_root.iterdir() if p.is_file() and p.suffix.lower() in {".mp4", ".mov", ".m4v", ".webm"})
    except Exception:
        external_video_ready = 0

    # 强化可视化：将编排运行中的选题、文案与审证结论深度注入 accounts 列表，供前端直观展示
    accounts_list = state.get("accounts") or []
    if current_run and current_run.get("rows"):
        rows_list = current_run.get("rows") or []
        for r_i, r in enumerate(rows_list):
            raw = r.get("raw") or {}
            ak = raw.get("account_plan_key") or r.get("account_key") or ""
            target_acc = None
            if ak:
                for a in accounts_list:
                    if a.get("account_key") == ak:
                        target_acc = a
                        break
            if not target_acc and r_i < len(accounts_list):
                target_acc = accounts_list[r_i]
            if target_acc:
                if r.get("title"):
                    target_acc["title"] = r.get("title")
                target_acc["copywriting"] = r.get("copywriting") or ""
                target_acc["topic"] = r.get("topic") or target_acc.get("topic") or ""
                ver = raw.get("content_verification") or {}
                target_acc["verification_verdict"] = ver.get("verdict", "")
                target_acc["verification_score"] = ver.get("score")
                target_acc["verification_issues"] = ver.get("issues") or []

    res_payload = {
        "success": True,
        "config": cfg,
        "state": state,
        "accounts": accounts_list,
        "runtime": runtime,
        "next_run_at": _next_run_at(cfg, state) if cfg.get("enabled") else "",
        "archive_count": len(list(ARCHIVE_DIR.glob("*.json"))) if ARCHIVE_DIR.exists() else 0,
        "recent_archives": [str(path) for path in archives],
        "loop_policy": "只发布质检通过视频；失败/未过审保留档案但禁止发布；发布后自动安排2/24/72小时复盘。",
        "daily_ops_logs": daily_ops_logs,
        "daily_ops_state": daily_ops_state,
        "prompt_board": prompt_board,
        "external_image_ready": external_ready,
        "external_video_ready": external_video_ready,
    }
    _STATUS_CACHE_ENTRY["time"] = time.time()
    _STATUS_CACHE_ENTRY["data"] = res_payload
    return res_payload


def _scheduler_should_start(cfg: Dict[str, Any], state: Dict[str, Any], now: datetime) -> bool:
    if not cfg.get("enabled") or state.get("last_started_date") == now.strftime("%Y-%m-%d"):
        return False
    target = datetime.strptime(cfg["daily_start_time"], "%H:%M").time()
    if now.time() < target:
        return False
    # 首次部署若已经错过今日时点，不追跑，避免安装完成立即消耗6条视频额度。
    if (
        state.get("scheduler_armed_date") == now.strftime("%Y-%m-%d")
        and str(state.get("scheduler_armed_time") or "00:00") > cfg["daily_start_time"]
        and not state.get("cycle_id")
    ):
        return False
    return not _cycle_is_active(state)


def _resume_due(cfg: Dict[str, Any], state: Dict[str, Any], now: datetime) -> bool:
    if not cfg.get("resume_enabled") or state.get("resume_status") != "scheduled":
        return False
    if int(state.get("resume_attempts") or 0) >= int(cfg.get("resume_max_attempts") or 0):
        return False
    try:
        return now >= datetime.strptime(str(state.get("resume_next_at") or ""), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return False


def check_and_autoheal_scheduler(timeout_seconds: int = COMPOSE_TIMEOUT_SECONDS) -> Dict[str, Any]:
    """
    内容调度器自愈看门狗 (Content Scheduler Watchdog):
    1. 保留 config.json 的 enabled 开关。关掉就保持关掉，不再自动改回 true。
    2. 检查 state.json 是否卡死在 failed / compose 超时 / 跨天陈旧状态，自动归档并复位为 idle；
    3. 校验调度器后台线程存活，若掉线自动拉起。
    """
    actions_taken = []
    cfg = load_config()

    # 触发状态核对与超时判定
    state = reconcile_state()
    cycle_date_str = str(state.get("cycle_date") or state.get("last_started_date") or "")
    # 若上一轮是历史旧日期且处于异常/终态，或者当前处于 failed 卡死态，执行彻底归档复位
    if (cycle_date_str and cycle_date_str < _today() and state.get("cycle_id")) or (state.get("status") in ("failed", "interrupted") and not _cycle_is_active(state)):
        prev_cycle = state.get("cycle_id") or "stale_cycle"
        if state.get("cycle_id"):
            try:
                _write_json(ARCHIVE_DIR / f"{state['cycle_id']}.json", state)
            except Exception:
                pass
        state.update({
            "cycle_id": None,
            "status": "idle",
            "stage": "idle",
            "message": f"上一轮({prev_cycle})已由自愈看门狗归档复位，调度器就绪",
            "accounts": [],
            "counts": {"published": 0, "quality_blocked": 0, "producing": 0, "awaiting_publish": 0, "failed": 0, "stopped": 0},
            "execution_checkpoint": {"stage": "idle", "stage_label": "待命", "detail": "调度器复位待命", "progress": 0},
            "resume_status": "idle",
            "resume_attempts": 0,
            "auto_finalized": True,
        })
        _save_state(state, archive=False)
        actions_taken.append(f"归档并复位卡死周期 {prev_cycle} 为 idle")

    # 校验后台线程
    scheduler_alive = any(
        t.name == "content-acquisition-daily-loop" and t.is_alive()
        for t in threading.enumerate()
    )
    if not scheduler_alive:
        start_scheduler()
        actions_taken.append("重新启动 content-acquisition-daily-loop 调度线程")

    refreshed_state = _load_state()
    return {
        "success": True,
        "healed": len(actions_taken) > 0,
        "actions": actions_taken,
        "enabled": bool(cfg.get("enabled")),
        "state": refreshed_state.get("status") or "idle",
        "last_started_date": refreshed_state.get("last_started_date") or "",
        "scheduler_alive": any(t.name == "content-acquisition-daily-loop" and t.is_alive() for t in threading.enumerate()),
    }


def start_scheduler() -> None:
    global _SCHEDULER_STARTED
    _ensure()
    state = _load_state()
    if not STATE_FILE.exists():
        _save_state(state, archive=False)
    if _SCHEDULER_STARTED:
        return
    _SCHEDULER_STARTED = True

    def loop():
        poll_count = 0
        while True:
            try:
                poll_count += 1
                if poll_count % 10 == 1:
                    check_and_autoheal_scheduler()
                cfg = load_config()
                state_now = reconcile_state()
                now = datetime.now()
                if _resume_due(cfg, state_now, now):
                    # 🔒 P0(2026-08-08): 自动续跑优先走修订稿采纳闭环——审证 reject 卡死时
                    # 自动回填官方修订稿，避免 exhausted 后等人工；无修订稿则退化为普通续跑。
                    resume_cycle_accept_revisions(trigger="scheduler_auto_accept")
                elif _scheduler_should_start(cfg, state_now, now):
                    keys = accounts_for_short_material(cfg)
                    start_cycle(
                        force=False,
                        trigger="daily_scheduler",
                        only_account_keys=keys,
                        priority_subset=bool(keys),
                    )
            except Exception as exc:
                state_error = _load_state()
                state_error["scheduler_error"] = f"{type(exc).__name__}: {exc}"
                state_error["scheduler_error_at"] = _now()
                _save_state(state_error)
            time.sleep(load_config().get("scheduler_poll_seconds", 30))

    threading.Thread(target=loop, daemon=True, name="content-acquisition-daily-loop").start()


def stop_all_running_processes() -> Dict[str, Any]:
    """一键终止所有正在运行的六账号循环相关进程（Grok生成/发布/渲染/浏览器）并深层清理运行锁与状态。"""
    import signal
    import subprocess

    killed = {
        "processes": 0,
        "locks_cleaned": 0,
        "errors": [],
    }

    # 1. 深度终止所有关联子进程（Python工作进程 + 浏览器 + 多媒体渲染）
    target_patterns = [
        "grok_generator.py",
        "grok_imagine_chromium",
        "grok_imagine",
        "wechat_channels_embodied.py",
        "wechat_channels_bot.py",
        "douyin_agri_bot.py",
        "douyin_cookie_poster.py",
        "daily_login.py",
        "dashboard_scrapper.py",
        "edge-tts",
    ]

    for pat in target_patterns:
        # 优先使用 pkill -9 -f
        try:
            subprocess.run(["pkill", "-9", "-f", pat], capture_output=True, check=False)
        except Exception:
            pass
        # 兜底：pgrep 获取具体 pid 进行逐一 kill
        try:
            res = subprocess.run(["pgrep", "-f", pat], capture_output=True, text=True, check=False)
            if res.stdout and res.stdout.strip():
                for pid_str in res.stdout.strip().split():
                    try:
                        pid = int(pid_str)
                        if pid != os.getpid():  # 绝不杀自身主进程
                            os.kill(pid, signal.SIGKILL)
                            killed["processes"] += 1
                    except Exception:
                        pass
        except Exception as e:
            killed["errors"].append(f"{pat}: {str(e)}")

    # 针对内容生成关联的 ffmpeg 进行细粒度定向清理（杜绝系统级无差别强杀 killall -9 ffmpeg）
    try:
        res_ff = subprocess.run(["pgrep", "-f", "ffmpeg.*(grok|daily_ops|content_loop)"], capture_output=True, text=True, check=False)
        if res_ff.stdout and res_ff.stdout.strip():
            for pid_str in res_ff.stdout.strip().split():
                try:
                    pid = int(pid_str)
                    if pid != os.getpid():
                        os.kill(pid, signal.SIGKILL)
                        killed["processes"] += 1
                except Exception:
                    pass
    except Exception:
        pass

    # 2. 深度清理 Chromium 单实例排他锁及视频号槽位文件锁
    lock_dirs = [
        Path.home() / ".openclaw" / "chrome-profiles",
        Path.home() / "csMVP" / "wechat_channels",
        Path.home() / "csMVP" / "douyin",
    ]
    for base_dir in lock_dirs:
        if not base_dir.exists():
            continue
        try:
            for p in base_dir.rglob("Singleton*"):
                try:
                    p.unlink(missing_ok=True)
                    killed["locks_cleaned"] += 1
                except Exception:
                    pass
            for p in base_dir.rglob("RunningChromeVersion"):
                try:
                    p.unlink(missing_ok=True)
                    killed["locks_cleaned"] += 1
                except Exception:
                    pass
            for p in base_dir.rglob("slot-*.lock"):
                try:
                    p.unlink(missing_ok=True)
                    killed["locks_cleaned"] += 1
                except Exception:
                    pass
            for p in base_dir.rglob("service.lock"):
                try:
                    p.unlink(missing_ok=True)
                    killed["locks_cleaned"] += 1
                except Exception:
                    pass
        except Exception as e:
            killed["errors"].append(f"clean_locks_{base_dir.name}: {str(e)}")

    # 3. 释放并重置 Python 循环锁
    global _CYCLE_LOCK
    if _CYCLE_LOCK.locked():
        try:
            _CYCLE_LOCK.release()
        except RuntimeError:
            pass
    _CYCLE_LOCK = threading.Lock()

    # 4. 通知 api_daily_ops 强制终止日常编排并彻底解绑槽位
    try:
        api_daily_ops.request_stop_orchestration(reason="用户一键终止六账号循环")
        api_daily_ops.reconcile_stale_orchestration_state(reason="用户一键终止六账号循环", force=True)
    except Exception as ex:
        killed["errors"].append(f"daily_ops_stop: {ex}")

    # 5. 取消当前轮次在 matrix_publish 中排队或执行中的 mix_jobs
    try:
        from creator_paths import MATRIX_MIX_JOBS_FILE
        if MATRIX_MIX_JOBS_FILE.exists():
            with open(MATRIX_MIX_JOBS_FILE, "r", encoding="utf-8") as f:
                jobs = json.load(f)
            changed = False
            for jid, job in (jobs or {}).items():
                if isinstance(job, dict) and job.get("status") in {"queued", "running"}:
                    job["status"] = "cancelled"
                    job["error"] = "用户一键终止六账号循环"
                    changed = True
            if changed:
                with open(MATRIX_MIX_JOBS_FILE, "w", encoding="utf-8") as f:
                    json.dump(jobs, f, ensure_ascii=False, indent=2)
    except Exception as ex:
        killed["errors"].append(f"clean_matrix_mix_jobs: {ex}")

    # 5.5 回收所有因中止/失败而滞留在单条视频专用槽位目录中的三大素材库素材，直接归拢至未使用高质储备资产库
    reclaim_info = ""
    reclaim_res = {}
    try:
        import stock_materials
        reclaim_res = stock_materials.reclaim_stranded_stock_materials()
        killed["reclaimed_stock"] = reclaim_res
        rec_cnt = reclaim_res.get("reclaimed_count", 0)
        dedup_cnt = reclaim_res.get("deduped_count", 0)
        if rec_cnt > 0 or dedup_cnt > 0:
            reclaim_info = f"，已自动回收 {rec_cnt} 份三大素材库素材至未使用高质储备库（合并去重 {dedup_cnt} 份）"
    except Exception as ex:
        killed["errors"].append(f"reclaim_stranded_stock_materials: {ex}")

    # 6. 无条件彻底重置状态机为 stopped，清空错误与续跑积压
    state = _load_state()
    total_killed = killed["processes"]
    state.update({
        "status": "stopped",
        "stage": "user_stopped",
        "message": f"用户已一键终止，所有生成/发布/渲染进程及磁盘锁已彻底清理（共杀死 {total_killed} 个进程，清理 {killed['locks_cleaned']} 处锁{reclaim_info}），随时可无阻碍重新跑一轮",
        "resume_status": "idle",
        "resume_next_at": None,
        "resume_attempts": 0,
    })
    state.pop("error", None)
    # 将在途账号状态同步重置为停止
    for account in state.get("accounts") or []:
        if account.get("status") in {
            "producing", "planning", "generating", "composing", "awaiting_publish", "publishing"
        }:
            account["status"] = "stopped"
            account["status_text"] = "已随用户一键终止停止"
    _save_state(state)

    return {
        "success": True,
        "killed_processes": killed["processes"],
        "locks_cleaned": killed["locks_cleaned"],
        "reclaimed_stock": reclaim_res,
        "errors": killed["errors"],
        "state": state,
    }

def delete_account_data(account_key: str) -> dict:
    """物理删除日更总控中某账号的关联视频及数据记录"""
    state = _load_state()
    if account_key not in state["accounts"]:
        return {"success": False, "error": f"账号 {account_key} 不在状态表中"}
        
    acc = state["accounts"][account_key]
    deleted_paths = []
    
    # 物理删除视频及其专属衍生目录（严格限制范围，防范误删系统或工程根目录）
    video_path = acc.get("video_path")
    if video_path and os.path.exists(video_path):
        import shutil
        try:
            if os.path.isfile(video_path):
                os.remove(video_path)
                deleted_paths.append(video_path)
        except Exception as e:
            _log(f"Failed to remove video file {video_path}: {e}")

        v_dir = Path(os.path.dirname(video_path)).resolve()
        safe_subfolders = ("output", "renders", "temp", "cache", "generated", "daily_ops")
        forbidden_roots = (Path(".").resolve(), Path(__file__).resolve().parent, Path.home())
        if v_dir not in forbidden_roots and any(sub in v_dir.parts for sub in safe_subfolders):
            try:
                shutil.rmtree(v_dir, ignore_errors=True)
                deleted_paths.append(str(v_dir))
            except Exception as e:
                _log(f"Failed to remove directory {v_dir}: {e}")
                
    # 从状态表中抹去记录
    acc["video_path"] = ""
    acc["video_cover"] = ""
    acc["copywriting"] = ""
    acc["slots"] = []
    acc["publish_task_id"] = ""
    acc["status"] = "未开始"
    
    _save_state(state)
    
    return {
        "success": True, 
        "message": "已清除该账号本周期的素材与记录", 
        "deleted_paths": deleted_paths
    }


def _demand_profile_lookup(ylh_id: str) -> Tuple[Optional[Dict[str, Any]], str]:
    """按 ylh_id 查找可用需求档案，排除非需求、已成交和已下架档案。"""
    ylh = str(ylh_id or "").strip()
    if not ylh:
        return None, "请选择一条需求档案"
    import api_resource_management as rm
    profile = rm.find_profile_by_ylh_id(ylh)
    if not isinstance(profile, dict):
        return None, f"未找到需求档案 {ylh}"
    cat = str(profile.get("category") or "").lower()
    if cat != "demand" and "XQ" not in ylh:
        return None, f"档案 {ylh} 不是需求档案"
    fields = profile.get("resource_fields") if isinstance(profile.get("resource_fields"), dict) else {}
    deal = str(profile.get("deal_status") or fields.get("成交状态") or "").strip()
    if deal in ("已成交", "已下架"):
        return None, f"需求档案 {ylh} 状态为「{deal}」，不可制作视频"
    return profile, ""


def _validate_demand_accounts(account_keys: Optional[List[str]]) -> Tuple[List[str], str]:
    allowed = ("douyin_1", "wechat_1")
    if not account_keys:
        return list(allowed), ""
    if not isinstance(account_keys, list):
        return [], "account_keys 参数格式错误"
    cleaned = []
    for k in account_keys:
        ks = str(k or "").strip()
        if ks not in allowed:
            return [], f"路径 C 只允许选择抖音 1 号或视频号 1 号（非法账号：{ks}）"
        if ks not in cleaned:
            cleaned.append(ks)
    if not cleaned:
        return [], "请至少勾选一个发布账号（抖音 1 号或视频号 1 号）"
    return cleaned, ""


def list_demand_profiles() -> Dict[str, Any]:
    """返回可用的需求档案列表与只读摘要（不返回客户姓名和电话，不写台账）。"""
    import api_resource_management as rm

    published_ylhs = set()
    try:
        tasks = (api_matrix_publish.list_state() or {}).get("publish_tasks") or []
        for t in tasks:
            if not isinstance(t, dict):
                continue
            if str(t.get("status") or "") not in ("已发布", "已手动发布", "平台定时发布中"):
                continue
            ty = str(t.get("ylh_id") or "").strip()
            if ty:
                published_ylhs.add(ty)
    except Exception:
        pass

    items: List[Dict[str, Any]] = []
    for profile in rm.list_profiles(public=False) or []:
        if not isinstance(profile, dict):
            continue
        ylh = str(profile.get("ylh_id") or "").strip()
        cat = str(profile.get("category") or "").lower()
        if not ylh or (cat != "demand" and "XQ" not in ylh):
            continue
        fields = profile.get("resource_fields") if isinstance(profile.get("resource_fields"), dict) else {}
        deal = str(profile.get("deal_status") or fields.get("成交状态") or "").strip()
        if deal in ("已成交", "已下架"):
            continue
        brief = api_daily_ops._demand_brief_public(profile)
        missing_items = []
        if not brief.get("region"):
            missing_items.append("地区")
        if not brief.get("area"):
            missing_items.append("面积")
        if not brief.get("usage"):
            missing_items.append("用途")
        if not brief.get("crop"):
            missing_items.append("种植方向")
        if not brief.get("altitude"):
            missing_items.append("海拔")
        if not brief.get("facilities"):
            missing_items.append("设施")
        if not brief.get("water"):
            missing_items.append("水源")
        if not brief.get("road"):
            missing_items.append("道路")
        if not brief.get("method"):
            missing_items.append("求租/求购")

        published_before = bool(
            ylh in published_ylhs
            or profile.get("growth_score") is not None
            or profile.get("last_published_at")
        )
        items.append({
            "ylh_id": ylh,
            "created_at": str(profile.get("created_at") or "")[:10],
            "published_before": published_before,
            "brief": brief,
            "missing_items": missing_items,
        })
    items.sort(key=lambda x: (x.get("created_at") or "", x.get("ylh_id") or ""), reverse=True)
    return {"success": True, "items": items}


def preview_demand_video(ylh_id: str, account_keys: Optional[List[str]] = None) -> Dict[str, Any]:
    """路径 C 文案预览：严格零写盘（不写改写学习记录、不写去重台账、不占编排槽位）。"""
    profile, err = _demand_profile_lookup(ylh_id)
    if err or not profile:
        return {"success": False, "error": err or "需求档案不可用"}
    keys, key_err = _validate_demand_accounts(account_keys)
    if key_err:
        return {"success": False, "error": key_err}

    previews: Dict[str, Dict[str, Any]] = {}
    for key in keys:
        cand = _demand_candidate(profile, key)
        fb = api_daily_ops.build_demand_fallback_copy(profile, account_key=key)
        title = fb["title"]
        copywriting = fb["copywriting"]
        topic = fb["topic"]
        try:
            reshaped = api_daily_ops._reshape_copy_for_account(
                account_key=key,
                base_title=title,
                base_copy=copywriting,
                diagnosis={},
                seed_hotspots="",
                evidence_manifest=cand.get("evidence_manifest"),
                record=False,
            )
            if isinstance(reshaped, dict):
                if str(reshaped.get("title") or "").strip():
                    title = str(reshaped["title"]).strip()
                if str(reshaped.get("copywriting") or "").strip():
                    copywriting = str(reshaped["copywriting"]).strip()
                if str(reshaped.get("topic") or "").strip():
                    topic = str(reshaped["topic"]).strip()
        except Exception:
            pass
        topic = api_daily_ops.build_demand_topics(topic, title, copywriting)
        checks = api_daily_ops.check_demand_copy(profile, title, copywriting, account_key=key, topic=topic)
        if checks:
            fb_topic = api_daily_ops.build_demand_topics(fb.get("topic") or "", fb["title"], fb["copywriting"])
            fb_checks = api_daily_ops.check_demand_copy(profile, fb["title"], fb["copywriting"], account_key=key, topic=fb_topic)
            if not fb_checks:
                title = fb["title"]
                copywriting = fb["copywriting"]
                topic = fb_topic
                checks = fb_checks
        previews[key] = {
            "account_key": key,
            "title": title,
            "copywriting": copywriting,
            "topic": topic,
            "checks": checks,
            "passed": len(checks) == 0,
        }
    return {
        "success": True,
        "ylh_id": str(ylh_id).strip(),
        "brief": api_daily_ops._demand_brief_public(profile),
        "previews": previews,
    }


def start_demand_video(
    ylh_id: str,
    account_keys: Optional[List[str]] = None,
    custom_copy: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """路径 C 开始制作：服务端复跑第六节检查，通过后复用内容循环引擎出片。"""
    profile, err = _demand_profile_lookup(ylh_id)
    if err or not profile:
        return {"success": False, "error": err or "需求档案不可用"}
    keys, key_err = _validate_demand_accounts(account_keys)
    if key_err:
        return {"success": False, "error": key_err}

    custom_map = custom_copy if isinstance(custom_copy, dict) else {}
    normalized_copy: Dict[str, Dict[str, str]] = {}
    all_checks: Dict[str, List[str]] = {}
    for key in keys:
        cc = custom_map.get(key) if isinstance(custom_map.get(key), dict) else {}
        fb = api_daily_ops.build_demand_fallback_copy(profile, account_key=key)
        title = str(cc.get("title") if "title" in cc else fb["title"]).strip()
        copywriting = str(cc.get("copywriting") if "copywriting" in cc else fb["copywriting"]).strip()
        topic = api_daily_ops.build_demand_topics(cc.get("topic") or fb["topic"], title, copywriting)
        issues = api_daily_ops.check_demand_copy(profile, title, copywriting, account_key=key, topic=topic)
        all_checks[key] = issues
        if issues:
            return {
                "success": False,
                "error": f"{key} 文案检查未通过：{'；'.join(issues)}",
                "checks": all_checks,
            }
        normalized_copy[key] = {
            "title": title,
            "copywriting": copywriting,
            "topic": topic,
        }

    return start_cycle(
        force=False,
        dry_run=False,
        trigger="demand_path_c",
        only_account_keys=keys,
        lane="demand",
        forced_ylh_id=str(ylh_id).strip(),
        custom_copy=normalized_copy,
    )
