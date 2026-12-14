"""
审计中心 · QA Agent（质量审计官 v2.0）
职责：
  1. 内容合规检测（敏感词）
  2. 土地档案 6 项硬校验（必填/标题长/重复率/可信度）
  3. 视频后置 10 项检查器（ffprobe 真检）
  4. 审计日志追溯
"""
import json, time, re, subprocess, hashlib, sys
from datetime import datetime
from pathlib import Path

_ROOT_DIR = Path(__file__).resolve().parent.parent
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

import polyphone_defense

DATA_DIR = Path.home() / ".openclaw" / "workspace" / "audit"
DATA_DIR.mkdir(parents=True, exist_ok=True)
AUDIT_LOGS_FILE = DATA_DIR / "audit_logs.jsonl"
LAND_HISTORY_FILE = DATA_DIR / "land_titles_history.jsonl"  # 用于重复率检测


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _append_jsonl(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _read_jsonl(path):
    if not path.exists():
        return []
    rows = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except Exception:
                    continue
    return rows


# ═══════════════════════════════════════════════════════════
# 一、内容合规检测（敏感词 + 农业专属违规词）
# ═══════════════════════════════════════════════════════════
SENSITIVE_PATTERNS = [
    (r"(虚假|诈骗|骗子|坑人)", "warn", "负面内容风险"),
    (r"(保证|包赚|稳赚|100%|绝对)", "warn", "绝对化承诺风险"),
    (r"(免费送|白送|不要钱)", "warn", "虚假优惠风险"),
    (r"(身份证号|银行卡号|密码)", "critical", "敏感信息泄露"),
    (r"(日赚|躺赚|暴利|一本万利)", "warn", "夸大收益风险"),
    # v10.17 新增：反向绝对化（"白投/血亏"类负面情绪煽动，抖音同样降权）
    (r"白投[^。！？\n]{0,6}?万|血亏|血本无归|亏惨了|白干[^。！？\n]{0,4}?年|三年白干|白搭[几多]?年", "critical", "反向绝对化·负面情绪煽动"),
    (r"(倾家荡产|一夜返贫|全赔进去|亏得一分不剩)", "critical", "反向绝对化·恐吓营销"),
    # v10.17 新增：标题党套路词（抖音已知降权词）
    (r"(必看|快看|火速看|速看|绝了|逆天|王炸|震惊|颠覆认知|不看后悔)", "warn", "标题党·平台降权词"),
    (r"\d+\s*招[！!]?\s*[必看避坑]|\d+\s*个必查前提", "warn", "标题党·数字招式套路"),
    # 农业专属违规
    (r"(转基因|激素|催熟剂)", "critical", "农产品违禁添加物"),
    (r"(包治百病|治愈|药到病除)", "critical", "医疗违规承诺"),
    (r"(祖传秘方|独家秘方)", "warn", "夸大宣传风险"),
    # 站外导流红线（v10.6 新增）——抖音/视频号明确打压「引导站外交易/私信截流/跳转其他平台」
    # 命中会被平台限流甚至扣违规分，属于路线 A 人工发布的最大合规雷区
    # 说明：用宽松匹配（.{0,15}? 允许中间隔字），因为 AI 常生成「点进咱们XX小程序」
    # 这种"动词+对象隔字"的表达，紧连关键词会漏检
    (r"(点进|点开|进入?|打开|去看?)[^。！？\n]{0,15}?小程序", "critical", "站外导流·抖音限流风险"),
    (r"小程序[^。！？\n]{0,10}?(查看|看|里|中)", "critical", "站外导流·抖音限流风险"),
    (r"(看|要|留|发|拿|给|发送)[^。！？\n]{0,15}?联系方式", "critical", "站外导流·发布联系方式违规"),
    (r"联系方式[^。！？\n]{0,10}?(在|看|留|发|加|见)", "critical", "站外导流·发布联系方式违规"),
    (r"(加|添加|扫|搜)[^。！？\n]{0,8}?(微信|V信|威信|VX|vx|weixin|WX|wx)", "critical", "站外导流·引导加微信违规"),
    (r"(微信|VX|vx|WX|wx)[^。！？\n]{0,8}?(搜|号|加|同号)", "critical", "站外导流·引导加微信违规"),
    # 短词硬命中：加V/加v/加威信 这种独立表达（前面没具体宾语时上面正则漏检）
    (r"加\s?[VvＶｖ](?![A-Za-z0-9])|加\s?V信|加威信", "critical", "站外导流·引导加微信违规"),
    (r"(私信|私聊|后台留言)[^。！？\n]{0,10}?(联系方式|电话|微信|加我|详谈|领|获取|发你|对接)", "critical", "站外导流·引导私下交易违规"),
    (r"(可以|欢迎|记得|请|赶紧)?\s*(私信|私聊)", "critical", "站外导流·引导私信违规"),
    (r"(二维码|扫码|扫一扫)", "warn", "站外导流·二维码引导风险"),
    (r"(打电话联系|电话咨询|拨打电话|留电话)", "warn", "站外导流·电话引导风险"),
    # 促交易表达（v10.7 新增）——区别于站外导流：
    # 「转让/出租/流转」本身是合规的类型描述，但与「请联系/私信/找我/谈价」组合时
    # 变成"撮合交易"意图，被抖音判为"引流交易"，会限流甚至违规。
    # 这里做"资源类词 + 交易动作"的组合检测，避免误伤"新都30亩大棚转让信息"这种客观描述。
    (r"(转让|出租|流转|出售|招租)[^。！？\n]{0,20}?(请联系|请私信|找我|加我|联系我|电话联系|私聊)", "critical", "促交易·引导私下联系"),
    (r"(转让|出租|流转|出售)[^。！？\n]{0,15}?(价格?面议|价格?可谈|价钱?可谈|议价)", "critical", "促交易·引导议价"),
    (r"(有意者|感兴趣的?|想接?手的?|意向方)[^。！？\n]{0,15}?(联系|私信|加|电话|来|留言.*微信)", "critical", "促交易·招募交易对象"),
    (r"(寻找|寻求|招).{0,8}?(接手方|接盘|买家|承租方|租客|意向方)", "critical", "促交易·招募交易对象"),
    (r"(急转|急售|急抛|急出租|急招租|甩卖)", "warn", "促交易·紧迫感营销"),
    (r"(低价|便宜|优惠|折扣|白菜价).{0,10}?(转让|出租|流转|出售)", "warn", "促交易·价格营销"),
    (r"(转让|出租|流转|出售).{0,10}?(便宜|优惠|划算|超值|低价)", "warn", "促交易·价格营销"),
]


def check_content_safety(text):
    """检测内容安全性"""
    issues = []
    for pattern, level, label in SENSITIVE_PATTERNS:
        matches = re.findall(pattern, text)
        if matches:
            # 多分组正则 re.findall 返回 tuple；这里统一拍平为字符串，避免下游 join 崩溃
            normalized = []
            for m in matches:
                if isinstance(m, tuple):
                    joined = "".join(x for x in m if x)
                    if joined:
                        normalized.append(joined)
                elif m:
                    normalized.append(m)
            issues.append({
                "level": level, "label": label,
                "matches": list(set(normalized)), "pattern": pattern,
            })
    safe = len([i for i in issues if i["level"] == "critical"]) == 0
    return {
        "safe": safe,
        "risk_level": "critical" if not safe else ("warn" if issues else "clean"),
        "issues": issues,
        "checked_at": _now(),
    }


# ═══════════════════════════════════════════════════════════
# 一·B、内容质量体检（大模型打分 · 介于技术合格与人工终审之间）
# ═══════════════════════════════════════════════════════════
# 说明：ffprobe 只能判断「技术合格」（能播/有声/不黑屏），无法判断
#       「内容好不好」。本函数用大模型对成片的口播文案+标题+选题按
#       5 个维度打分，把明显不合格的稿子拦在「待发布清单」之外，
#       大幅减少人工筛片负担。低于阈值 → passed=False。

# 各维度权重（合计 100）
QUALITY_DIMENSIONS = {
    "hook": ("开头钩子", 25),        # 前 3 秒有没有抓人的钩子
    "fluency": ("文案通顺", 20),      # 通顺、口语化、无 AI 味/无重复啰嗦
    "cta": ("行动引导", 15),          # 结尾有无明确互动引导（评论区/点赞收藏/合规互动）
    "compliance": ("合规稳健", 25),   # 无夸大收益/绝对化/伪科学/违禁
    "coherence": ("主题一致", 15),    # 口播与标题/选题主题是否一致
}
CONTENT_QUALITY_PASS_SCORE = 75  # 内容质量放行阈值（可后续做成配置）


def check_content_quality(copywriting, title="", topic="", kind="", pass_score=CONTENT_QUALITY_PASS_SCORE):
    """
    对成片文案做「内容质量」体检。返回结构与 check_video_output 对齐：
      { passed, score, checks[], recommendation, dimensions{}, issues[], checked_at }

    流程：
      1) 先跑硬合规（敏感词）——命中 critical 直接判不合格；
      2) 再用大模型对 5 个维度打分，加权汇总；
      3) 综合分 < pass_score 或存在 critical → passed=False，不进待发布清单。
    """
    copywriting = (copywriting or "").strip()
    checks = []
    if not copywriting:
        return {
            "passed": False, "score": 0, "checks": [{"item": "empty", "level": "critical", "label": "文案为空"}],
            "dimensions": {}, "issues": [], "recommendation": "文案缺失，重新生成", "checked_at": _now(),
        }

    # 1) 硬合规门（复用敏感词检测）
    safety = check_content_safety(f"{title}\n{copywriting}")
    for iss in safety.get("issues", []):
        matches_txt = "、".join(str(m) for m in iss.get("matches", []) if m)
        checks.append({"item": "compliance_word", "level": iss["level"], "label": iss["label"],
                       "value": matches_txt})
    hard_fail = not safety.get("safe", True)

    # 1.5) 多音字语意检测防线与自愈检查
    try:
        import polyphone_defense
        poly_report = polyphone_defense.check_polyphone_safety_report(f"{title}\n{copywriting}")
        risks_found = poly_report.get("risks") or []
        for r in risks_found:
            checks.append({
                "item": "polyphone_risk",
                "level": "warn" if r.get("severity") == "high" else "info",
                "label": f"多音字风险: [{r.get('matched_text')}] 易读错为 {r.get('wrong_pinyin')}，已注入自愈规则({r.get('suggestion')})",
                "value": r.get("matched_text"),
            })
    except Exception:
        pass

    # 2) 大模型维度打分
    dimensions, llm_issues, llm_ok = _llm_score_content(copywriting, title, topic, kind)

    if llm_ok:
        weighted = 0
        for key, (label, weight) in QUALITY_DIMENSIONS.items():
            d = dimensions.get(key, {})
            raw = d.get("score", 0)  # 0-10
            weighted += (raw / 10.0) * weight
            level = "pass" if raw >= 7 else ("warn" if raw >= 5 else "critical")
            checks.append({"item": key, "level": level,
                           "label": f"{label} {raw}/10 · {d.get('comment', '')}"[:80], "value": raw})
        score = int(round(weighted))
    else:
        # 大模型不可用 → 降级：只做硬合规，不阻断人工（记 info，让人工终审兜底）
        checks.append({"item": "llm", "level": "info", "label": "大模型打分不可用，仅做合规检测，转人工终审"})
        score = 0 if hard_fail else 60  # 给一个中性分，不误伤

    for it in llm_issues:
        checks.append({"item": "issue", "level": "warn", "label": it[:80]})

    passed = (not hard_fail) and (score >= pass_score if llm_ok else not hard_fail)
    if hard_fail:
        rec = "存在合规违禁词，禁止发布，需改写"
    elif not llm_ok:
        rec = "大模型不可用，请人工终审后决定是否发布"
    elif passed:
        rec = "内容质量达标 -> 可进入待发布清单" if score >= 85 else "达标 -> 建议人工快速过一眼"
    else:
        rec = f"内容质量不足（{score}<{pass_score}），建议重生成或人工改写"

    if not passed:
        log_audit("content_review", "critical" if hard_fail else "warn", "content_quality",
                  f"内容质量-{title[:20] or '未命名'}", rec)

    return {
        "passed": passed, "score": score,
        "critical_count": len([c for c in checks if c["level"] == "critical"]),
        "warn_count": len([c for c in checks if c["level"] == "warn"]),
        "checks": checks, "dimensions": dimensions, "issues": llm_issues,
        "recommendation": rec, "checked_at": _now(),
    }


def _llm_score_content(copywriting, title, topic, kind):
    """调用大模型给 5 维度打分。返回 (dimensions, issues, ok)。ok=False 表示大模型不可用。"""
    try:
        import sys, os
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from call_deepseek import call_deepseek
    except Exception:
        return {}, [], False

    dims_desc = "\n".join([f'  - {k}（{label}）' for k, (label, _) in QUALITY_DIMENSIONS.items()])
    prompt = f"""你是短视频质量审核专家，服务"芋灵辉农业信息"的农业三农短视频。
请对下面这条短视频口播文案打分，只输出 JSON，不要解释。

评分维度（每项 0-10 分整数）：
{dims_desc}

打分口径：
- hook：前 3 秒（第一句）是否有强钩子，能不能抓住三农人群；平铺直叙给低分。
- fluency：是否通顺口语化、无明显 AI 腔、无重复啰嗦。
- cta：结尾是否有明确的**站内合规引导**。合格 CTA 包括：关注 / 看主页 / 评论区留言 / 收藏——这些都算满分（10）。
       ⚠️ 芋灵辉走「站内承接 + 主页引流小程序」策略，**不允许**在文案里出现「点进小程序 / 看联系方式 / 加微信 / 私信我 / 二维码」等站外导流表达——这些是被平台限流的雷区，不该扣「CTA 不够明确」的分。
       没有任何行动引导才给低分；有站内合规 CTA 都算合格。
- compliance：是否稳健，无夸大收益、绝对化承诺、伪科学、违禁；有风险给低分。
- coherence：口播是否与标题/选题主题一致。

输出格式：
{{"hook":{{"score":8,"comment":"简评"}},"fluency":{{"score":7,"comment":""}},"cta":{{"score":6,"comment":""}},"compliance":{{"score":9,"comment":""}},"coherence":{{"score":8,"comment":""}},"issues":["最需要改进的1-3条建议"]}}

内容类型：{kind or '未指定'}
标题：{title or '（无）'}
选题/话题：{topic or '（无）'}
口播文案：
{copywriting[:1500]}
"""
    try:
        raw = call_deepseek(prompt)
    except Exception:
        return {}, [], False
    data = _extract_json(raw)
    if not isinstance(data, dict) or not data:
        return {}, [], False
    dimensions = {}
    for key in QUALITY_DIMENSIONS:
        d = data.get(key) or {}
        if isinstance(d, dict):
            try:
                sc = max(0, min(10, int(round(float(d.get("score", 0))))))
            except (TypeError, ValueError):
                sc = 0
            dimensions[key] = {"score": sc, "comment": str(d.get("comment", ""))[:60]}
        else:
            dimensions[key] = {"score": 0, "comment": ""}
    issues = [str(x)[:100] for x in (data.get("issues") or []) if str(x).strip()][:3]
    return dimensions, issues, True


def _extract_json(text):
    """从大模型返回里抽取第一个 JSON 对象。"""
    if not text:
        return {}
    cleaned = re.sub(r"```(?:json)?", "", str(text)).strip()
    match = re.search(r"\{.*\}", cleaned, flags=re.S)
    if not match:
        return {}
    try:
        return json.loads(match.group(0))
    except Exception:
        return {}


# ═══════════════════════════════════════════════════════════
# 二、土地档案 6 项硬校验（辉哥指定标准）
# ═══════════════════════════════════════════════════════════
def check_land_profile(profile):
    """
    土地档案 6 项硬校验：
      1. 面积必须存在（area > 0）
      2. 地区必须存在（city 非空）
      3. 电话必须存在（phone 或 wechat 非空）
      4. 标题长度 > 10
      5. 重复率 < 5%（与历史档案对比）
      6. 可信度 > 80%（联系方式格式 + 面积合理性 + 图片充足度）
    """
    checks = []

    # 1. 面积
    area = profile.get("area") or profile.get("亩数") or 0
    try:
        area_val = float(str(area).replace("亩", "").strip() or 0)
    except Exception:
        area_val = 0
    if area_val <= 0:
        checks.append({"item": "area", "level": "critical", "label": "面积必填且大于0", "value": area})
    else:
        checks.append({"item": "area", "level": "pass", "label": "面积存在", "value": area_val})

    # 2. 地区
    city = profile.get("city") or profile.get("region") or profile.get("地区") or ""
    if not str(city).strip():
        checks.append({"item": "city", "level": "critical", "label": "地区必填"})
    else:
        checks.append({"item": "city", "level": "pass", "label": "地区存在", "value": city})

    # 3. 电话
    phone = profile.get("phone") or profile.get("电话") or ""
    wechat = profile.get("wechat") or profile.get("微信") or ""
    if not str(phone).strip() and not str(wechat).strip():
        checks.append({"item": "contact", "level": "critical", "label": "电话/微信必填"})
    else:
        checks.append({"item": "contact", "level": "pass", "label": "联系方式存在"})

    # 4. 标题长度
    title = profile.get("title") or profile.get("标题") or ""
    title_len = len(str(title).strip())
    if title_len <= 10:
        checks.append({"item": "title", "level": "warn", "label": f"标题过短（{title_len}<=10 字）", "value": title})
    else:
        checks.append({"item": "title", "level": "pass", "label": f"标题达标（{title_len} 字）", "value": title})

    # 5. 重复率（与历史标题对比 SimHash 简版）
    dup_ratio = _calc_duplicate_ratio(title) if title else 0.0
    if dup_ratio >= 0.05:
        checks.append({"item": "duplicate", "level": "warn", "label": f"重复率过高 {dup_ratio:.1%}", "value": dup_ratio})
    else:
        checks.append({"item": "duplicate", "level": "pass", "label": f"重复率合格 {dup_ratio:.1%}"})

    # 6. 可信度评分（联系方式格式 + 面积合理性 + 图片数）
    trust = 100
    if phone and not re.match(r"^1[3-9]\d{9}$", str(phone).replace(" ", "").replace("-", "")):
        trust -= 20
    if area_val > 10000:  # 超过 1 万亩不合理
        trust -= 30
    imgs = profile.get("images") or []
    if len(imgs) < 2:
        trust -= 15
    address = profile.get("address") or profile.get("地址") or ""
    if len(str(address)) < 5:
        trust -= 15
    trust = max(0, trust)
    if trust < 80:
        checks.append({"item": "trust", "level": "warn", "label": f"可信度不足 {trust}<80", "value": trust})
    else:
        checks.append({"item": "trust", "level": "pass", "label": f"可信度达标 {trust}", "value": trust})

    # 汇总
    critical = [c for c in checks if c["level"] == "critical"]
    warns = [c for c in checks if c["level"] == "warn"]
    passed = len(critical) == 0 and len(warns) == 0
    score = max(0, 100 - len(critical) * 25 - len(warns) * 10)

    # 记账
    if not passed:
        for c in critical + warns:
            log_audit(
                event_type="content_review",
                level=c["level"],
                source="land_profile_qa",
                title=f"土地档案-{c['item']}",
                detail=c["label"],
            )

    # 通过后写入历史（下次查重用）
    if passed and title:
        _append_jsonl(LAND_HISTORY_FILE, {"title": title, "created_at": _now()})

    return {
        "passed": passed,
        "score": score,
        "trust": trust,
        "duplicate_ratio": dup_ratio,
        "critical_count": len(critical),
        "warn_count": len(warns),
        "checks": checks,
        "checked_at": _now(),
        "recommendation": "FAIL -> 退回 Data Agent 重新抽取" if not passed else "PASS -> 允许入库",
    }


def _calc_duplicate_ratio(title):
    """与历史标题对比重复率（基于 3-gram 集合相似度，简版 SimHash）"""
    history = _read_jsonl(LAND_HISTORY_FILE)
    if not history:
        return 0.0
    def ngrams(s, n=3):
        s = re.sub(r"\s+", "", str(s))
        return {s[i:i+n] for i in range(len(s) - n + 1)} if len(s) >= n else {s}
    cur = ngrams(title)
    if not cur:
        return 0.0
    max_ratio = 0.0
    for h in history[-500:]:  # 只对比最近 500 条
        prev = ngrams(h.get("title", ""))
        if not prev:
            continue
        inter = len(cur & prev)
        union = len(cur | prev)
        ratio = inter / union if union else 0
        max_ratio = max(max_ratio, ratio)
    return max_ratio


# ═══════════════════════════════════════════════════════════
# 三、视频后置 10 项检查器（ffprobe 真检）
# ═══════════════════════════════════════════════════════════
def check_video_output(video_path, expected_min_seconds=15, expected_max_seconds=180):
    """
    视频 10 项质量检查：
      1. 文件存在
      2. 文件可读且非空
      3. 容器格式合法（ffprobe 能读）
      4. 时长在合理区间
      5. 视频流存在
      6. 音频流存在（配音）
      7. 视频分辨率合理
      8. 音频非静音（RMS 音量检测）
      9. 无长时段黑屏
      10. 内容合规（文件名不含违禁词）
    """
    p = Path(str(video_path)).expanduser()
    checks = []

    # 1. 文件存在
    if not p.exists():
        return {"passed": False, "score": 0, "checks": [{"item": "exist", "level": "critical", "label": "文件不存在"}], "recommendation": "视频未生成，重新排产"}
    checks.append({"item": "exist", "level": "pass", "label": "文件存在"})

    # 2. 非空
    size = p.stat().st_size
    if size < 100 * 1024:
        checks.append({"item": "size", "level": "critical", "label": f"文件过小 {size}B", "value": size})
        return _finalize_video_check(checks, "文件损坏，重新排产")
    checks.append({"item": "size", "level": "pass", "label": f"文件大小 {size//1024}KB", "value": size})

    # 3-9. ffprobe 元数据
    probe = _ffprobe_json(p)
    if not probe:
        checks.append({"item": "container", "level": "critical", "label": "ffprobe 无法解析（容器损坏）"})
        return _finalize_video_check(checks, "容器损坏，重新排产")
    checks.append({"item": "container", "level": "pass", "label": "容器格式合法"})

    # 4. 时长
    duration = float(probe.get("format", {}).get("duration", 0) or 0)
    if duration < expected_min_seconds:
        checks.append({"item": "duration", "level": "warn", "label": f"时长过短 {duration:.1f}s < {expected_min_seconds}", "value": duration})
    elif duration > expected_max_seconds:
        checks.append({"item": "duration", "level": "warn", "label": f"时长过长 {duration:.1f}s > {expected_max_seconds}", "value": duration})
    else:
        checks.append({"item": "duration", "level": "pass", "label": f"时长合格 {duration:.1f}s", "value": duration})

    # 5. 视频流
    streams = probe.get("streams", [])
    v_streams = [s for s in streams if s.get("codec_type") == "video"]
    a_streams = [s for s in streams if s.get("codec_type") == "audio"]
    if not v_streams:
        checks.append({"item": "video_stream", "level": "critical", "label": "无视频流"})
        return _finalize_video_check(checks, "无视频流，重新排产")
    checks.append({"item": "video_stream", "level": "pass", "label": f"视频流 {len(v_streams)} 条"})

    # 6. 音频流
    if not a_streams:
        checks.append({"item": "audio_stream", "level": "warn", "label": "无音频流（可能缺配音）"})
    else:
        checks.append({"item": "audio_stream", "level": "pass", "label": f"音频流 {len(a_streams)} 条"})

    # 7. 分辨率
    if v_streams:
        w = int(v_streams[0].get("width", 0) or 0)
        h = int(v_streams[0].get("height", 0) or 0)
        if w < 480 or h < 480:
            checks.append({"item": "resolution", "level": "warn", "label": f"分辨率偏低 {w}x{h}", "value": f"{w}x{h}"})
        else:
            checks.append({"item": "resolution", "level": "pass", "label": f"分辨率 {w}x{h}", "value": f"{w}x{h}"})

    # 8. 静音检测（用 volumedetect）
    if a_streams:
        volume_mean = _detect_volume(p)
        if volume_mean is None:
            checks.append({"item": "silence", "level": "info", "label": "音量无法检测"})
        elif volume_mean < -60:
            checks.append({"item": "silence", "level": "warn", "label": f"音频接近静音 {volume_mean:.1f}dB", "value": volume_mean})
        else:
            checks.append({"item": "silence", "level": "pass", "label": f"音量正常 {volume_mean:.1f}dB", "value": volume_mean})

    # 9. 黑屏检测（用 blackdetect，超过 3s 认为异常）
    black_secs = _detect_blackframes(p)
    if black_secs > 3:
        checks.append({"item": "blackframe", "level": "warn", "label": f"检出连续黑屏 {black_secs:.1f}s", "value": black_secs})
    else:
        checks.append({"item": "blackframe", "level": "pass", "label": f"黑屏检测通过（{black_secs:.1f}s）", "value": black_secs})

    # 10. 文件名违禁词
    name_check = check_content_safety(p.name)
    if not name_check["safe"]:
        checks.append({"item": "compliance", "level": "critical", "label": "文件名含违禁词"})
    else:
        checks.append({"item": "compliance", "level": "pass", "label": "文件名合规"})

    return _finalize_video_check(checks, "PASS")


# ═══════════════════════════════════════════════════════════
# 三·B、视频成品内容质量体检（VLM 打分 · 介于技术合格与人工终审之间）
# ═══════════════════════════════════════════════════════════
# 说明：check_video_output 只判"技术合格"（能播/有声/不黑屏），无法判断
#       "画面对不对得上口播、字幕挡不挡脸、AI 味重不重"。本函数用豆包
#       vision（doubao-1.5-vision-pro 或 embedding-vision）抽 3-5 关键帧
#       + 口播文本一起打分，跟 check_content_quality 结构完全对齐。
#       低于阈值 → passed=False，不进待发布清单。

VIDEO_QUALITY_DIMENSIONS = {
    "coherence": ("画面-口播一致性", 30),  # 画面主题是否与口播讲的东西对得上（最重要）
    "visual": ("画面质量", 20),           # 画面清晰、色彩、构图；模糊/畸变给低分
    "subtitle": ("字幕规范", 15),          # 有字幕、位置不挡主体、无错别字
    "naturalness": ("观感自然度", 20),     # 转场自然、节奏合理、无明显 AI 味/跳帧
    "cover": ("封面吸引力", 15),          # 首帧作为封面能否抓眼球
}
VIDEO_QUALITY_PASS_SCORE = 70  # 视频阈值略低于文案 75（视频受素材限制波动大）


def check_video_quality(video_path, copywriting="", title="", topic="",
                        num_frames=4, pass_score=VIDEO_QUALITY_PASS_SCORE):
    """
    对合成视频做「内容质量」体检。返回结构与 check_content_quality 对齐：
      { passed, score, checks[], recommendation, dimensions{}, issues[], frames[], checked_at }

    流程：
      1) 校验文件存在与可读；
      2) 用 ffmpeg 均匀抽 num_frames 张关键帧；
      3) 抽帧 + 口播文本 + 标题一起送 VLM 打 5 维度分；
      4) 综合分 < pass_score → passed=False，不进待发布清单；
      5) VLM 不可用（无 key/网络失败）→ 降级为"转人工终审"，不误伤。
    """
    import subprocess, base64, tempfile
    p = Path(video_path) if video_path else None
    checks = []
    if not p or not p.exists():
        return {
            "passed": False, "score": 0,
            "critical_count": 1, "warn_count": 0,
            "checks": [{"item": "exist", "level": "critical", "label": "视频文件不存在"}],
            "dimensions": {}, "issues": [], "frames_used": 0,
            "recommendation": "视频未生成，重新排产", "checked_at": _now(),
        }

    # 1) 抽帧
    with tempfile.TemporaryDirectory(prefix="qa_frames_") as tmpdir:
        frames_b64 = _extract_frames_base64(p, tmpdir, num_frames)
        if not frames_b64:
            return {
                "passed": False, "score": 0,
                "critical_count": 1, "warn_count": 0,
                "checks": [{"item": "extract", "level": "critical", "label": "关键帧抽取失败"}],
                "dimensions": {}, "issues": [], "frames_used": 0,
                "recommendation": "视频不可读或损坏，重新排产", "checked_at": _now(),
            }
        checks.append({"item": "extract", "level": "pass",
                       "label": f"关键帧抽取成功 {len(frames_b64)} 张"})

        # 2) VLM 打分
        dimensions, llm_issues, llm_ok = _vlm_score_video(
            frames_b64, copywriting, title, topic,
        )

    if llm_ok:
        weighted = 0
        for key, (label, weight) in VIDEO_QUALITY_DIMENSIONS.items():
            d = dimensions.get(key, {})
            raw = d.get("score", 0)
            weighted += (raw / 10.0) * weight
            level = "pass" if raw >= 7 else ("warn" if raw >= 5 else "critical")
            checks.append({"item": key, "level": level,
                           "label": f"{label} {raw}/10 · {d.get('comment', '')}"[:80],
                           "value": raw})
        score = int(round(weighted))
    else:
        checks.append({"item": "vlm", "level": "info",
                       "label": "VLM 打分不可用（无 key 或网络失败），转人工终审"})
        score = 60  # 中性分，不误伤

    for it in llm_issues:
        checks.append({"item": "issue", "level": "warn", "label": it[:80]})

    passed = (score >= pass_score) if llm_ok else True  # VLM 不可用不阻断，人工兜底
    if not llm_ok:
        rec = "VLM 不可用，请人工终审后决定是否发布"
    elif passed:
        rec = "视频质量达标 -> 可进入待发布清单" if score >= 85 else "达标 -> 建议人工快速过一眼"
    else:
        rec = f"视频质量不足（{score}<{pass_score}），建议重生成素材或人工调整"

    if not passed and llm_ok:
        log_audit("content_review", "warn", "video_quality",
                  f"视频质量-{p.name[:20]}", rec)

    return {
        "passed": passed, "score": score,
        "critical_count": len([c for c in checks if c["level"] == "critical"]),
        "warn_count": len([c for c in checks if c["level"] == "warn"]),
        "checks": checks, "dimensions": dimensions, "issues": llm_issues,
        "frames_used": len(frames_b64), "recommendation": rec, "checked_at": _now(),
    }


def _extract_frames_base64(video_path, tmpdir, num_frames):
    """用 ffmpeg 均匀抽 num_frames 张关键帧，返回 base64 列表。"""
    import subprocess, base64
    frames = []
    # 先探时长
    duration = 0.0
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json",
             "-show_format", str(video_path)],
            capture_output=True, text=True, timeout=15,
        )
        if r.returncode == 0:
            duration = float(json.loads(r.stdout).get("format", {}).get("duration", 0) or 0)
    except Exception:
        return []
    if duration < 3:
        return []
    # 均匀取 num_frames 个时间点（避开开头 5% 和结尾 5% 的片头片尾）
    start = duration * 0.05
    end = duration * 0.95
    step = (end - start) / max(1, num_frames)
    for i in range(num_frames):
        t = start + step * i
        img_path = Path(tmpdir) / f"frame_{i:02d}.jpg"
        try:
            subprocess.check_call([
                "ffmpeg", "-y", "-ss", f"{t:.2f}", "-i", str(video_path),
                "-vframes", "1", "-q:v", "3", "-vf", "scale='min(720,iw)':-2",
                str(img_path),
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
            if img_path.exists() and img_path.stat().st_size > 0:
                with open(img_path, "rb") as f:
                    frames.append(base64.b64encode(f.read()).decode("utf-8"))
        except Exception:
            continue
    return frames


def _vlm_score_video(frames_b64, copywriting, title, topic):
    """把关键帧 + 口播/标题送 VLM 打 5 维度分。失败返回 ({}, [], False)。"""
    import os, urllib.request, ssl
    # 优先走本地 CLI API 多模态接口 (http://127.0.0.1:8317/v1)
    cli_base = os.getenv("CLIPROXYAPI_BASE_URL", "http://127.0.0.1:8317/v1").rstrip("/")
    cli_key_file = Path.home() / ".cli-proxy-api" / "client-api-key.txt"
    api_key = os.getenv("CLIPROXYAPI_KEY", "")
    if not api_key and cli_key_file.exists():
        try:
            api_key = cli_key_file.read_text(encoding="utf-8").strip()
        except Exception:
            api_key = ""
    if not api_key:
        api_key = os.getenv("ARK_API_KEY", "").strip()

    if not api_key or not frames_b64:
        return {}, [], False

    dims_desc = "\n".join(f"  - {k}（{label}）" for k, (label, _) in VIDEO_QUALITY_DIMENSIONS.items())
    prompt = f"""你是短视频质量审核专家，服务"芋灵辉农业信息"的农业三农短视频。
下面给你几张这条视频的关键帧和口播文案，请对视频**成品质量**打分，只输出 JSON，不要解释。

评分维度（每项 0-10 分整数）：
{dims_desc}

打分口径：
- coherence（最重要）：画面主题是否与口播讲的东西对得上？如果口播说"新都30亩大棚"，画面却是完全无关的农田或城市街道，给低分。
- visual：画面清晰度、色彩、构图；模糊/畸变/明显 AI 生成瑕疵给低分。
- subtitle：字幕存在与否、位置是否挡人物主体、有无错别字；无字幕给中低分。
- naturalness：转场是否自然、节奏是否合理；跳帧、突兀切换、明显 AI 味给低分。**如果口播是"第一…第二…第三…"这种整齐排比 + 每 4 秒机械切换素材的组合，给低分**——太像 PPT。
- cover：首帧作为封面能否抓眼球（三农人群视角）。**如果标题带"必看/快看/绝了/N 招/N 个必查前提"等标题党套路词，扣 2 分**——抖音会限流。

输出格式：
{{"coherence":{{"score":8,"comment":"简评"}},"visual":{{"score":7,"comment":""}},"subtitle":{{"score":6,"comment":""}},"naturalness":{{"score":8,"comment":""}},"cover":{{"score":7,"comment":""}},"issues":["最需要改进的1-3条建议"]}}

标题：{title or '（无）'}
话题：{topic or '（无）'}
口播文案：
{(copywriting or '')[:1200]}
"""
    # 组装 multi-modal 消息（沿用项目现有 doubao vision 调用格式）
    content = [{"type": "text", "text": prompt}]
    for b64 in frames_b64:
        content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})

    # 优先走本地 CLI API 端点，模型采用 gemini-3.8-flash-tiered
    url = f"{cli_base}/chat/completions"
    model = os.getenv("CLIAPI_VISION_MODEL", os.getenv("CLIAPI_MODEL", "gemini-3.8-flash-tiered"))
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "temperature": 0.2,
    }
    try:
        req = urllib.request.Request(
            url, data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        )
        with urllib.request.urlopen(req, timeout=60, context=ssl._create_unverified_context()) as resp:
            res = json.loads(resp.read().decode("utf-8"))
            raw = res.get("choices", [{}])[0].get("message", {}).get("content", "")
    except Exception:
        return {}, [], False

    data = _extract_json(raw)
    if not isinstance(data, dict) or not data:
        return {}, [], False
    dimensions = {}
    for key in VIDEO_QUALITY_DIMENSIONS:
        d = data.get(key) or {}
        if isinstance(d, dict):
            try:
                sc = max(0, min(10, int(round(float(d.get("score", 0))))))
            except (TypeError, ValueError):
                sc = 0
            dimensions[key] = {"score": sc, "comment": str(d.get("comment", ""))[:60]}
        else:
            dimensions[key] = {"score": 0, "comment": ""}
    issues = [str(x)[:100] for x in (data.get("issues") or []) if str(x).strip()][:3]
    return dimensions, issues, True


def _finalize_video_check(checks, base_rec):
    critical = [c for c in checks if c["level"] == "critical"]
    warns = [c for c in checks if c["level"] == "warn"]
    passed = len(critical) == 0
    score = max(0, 100 - len(critical) * 30 - len(warns) * 8)
    rec = base_rec if not passed else ("PASS -> 允许发布" if score >= 80 else "PASS -> 建议人工复核")
    if critical:
        for c in critical:
            log_audit("content_review", "critical", "video_qa", f"视频-{c['item']}", c["label"])
    return {
        "passed": passed, "score": score,
        "critical_count": len(critical), "warn_count": len(warns),
        "checks": checks,
        "checked_at": _now(),
        "recommendation": rec,
    }


def _ffprobe_json(path):
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(path)],
            capture_output=True, text=True, timeout=15,
        )
        if r.returncode == 0:
            return json.loads(r.stdout)
    except Exception:
        pass
    return None


def _detect_volume(path):
    """用 ffmpeg volumedetect 检测平均音量（dB）"""
    try:
        r = subprocess.run(
            ["ffmpeg", "-i", str(path), "-af", "volumedetect", "-vn", "-f", "null", "-"],
            capture_output=True, text=True, timeout=20,
        )
        m = re.search(r"mean_volume:\s*(-?\d+\.?\d*)\s*dB", r.stderr)
        return float(m.group(1)) if m else None
    except Exception:
        return None


def _detect_blackframes(path):
    """用 ffmpeg blackdetect 检测最长黑屏时长（秒）"""
    try:
        r = subprocess.run(
            ["ffmpeg", "-i", str(path), "-vf", "blackdetect=d=1:pix_th=0.1", "-an", "-f", "null", "-"],
            capture_output=True, text=True, timeout=25,
        )
        durations = [float(m) for m in re.findall(r"black_duration:(\d+\.?\d*)", r.stderr)]
        return max(durations) if durations else 0.0
    except Exception:
        return 0.0


# ═══════════════════════════════════════════════════════════
# 四、资源档案（旧版兼容）
# ═══════════════════════════════════════════════════════════
def check_resource_quality(profile):
    """旧版接口保留，内部委托给 check_land_profile"""
    result = check_land_profile(profile)
    return {
        "passed": result["passed"],
        "issues": [{"level": c["level"], "label": c["label"]} for c in result["checks"] if c["level"] != "pass"],
        "score": result["score"],
        "checked_at": result["checked_at"],
    }


# ═══════════════════════════════════════════════════════════
# 五、审计日志
# ═══════════════════════════════════════════════════════════
def log_audit(event_type, level, source, title, detail=""):
    log = {
        "log_id": f"AUDIT_{int(time.time() * 1000)}",
        "event_type": event_type, "level": level,
        "source": source, "title": title, "detail": detail,
        "resolved": False, "created_at": _now(),
    }
    _append_jsonl(AUDIT_LOGS_FILE, log)
    return log


def list_audit_logs(level=None, resolved=None, limit=50, offset=0):
    logs = _read_jsonl(AUDIT_LOGS_FILE)
    if level:
        logs = [l for l in logs if l.get("level") == level]
    if resolved is not None:
        logs = [l for l in logs if l.get("resolved") == resolved]
    logs.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    total = len(logs)
    return {"logs": logs[offset:offset + limit], "total": total}


def resolve_audit_log(log_id, title=None):
    """标记审计日志为已解决。

    v10.42（辉哥 2026-08-17 审计修复）：兼容同 log_id 多条记录场景
    （批量 QA 一次性写 N 条同 log_id 校验项），按 (log_id, title) 复合键
    或 log_id 单点匹配批量更新。
    """
    logs = _read_jsonl(AUDIT_LOGS_FILE)
    matched = 0
    for l in logs:
        if l.get("log_id") != log_id:
            continue
        # 复合键精确匹配（推荐），否则兜底命中所有同 log_id
        if title and l.get("title") != title:
            continue
        if not l.get("resolved"):
            l["resolved"] = True
            matched += 1
    if matched == 0:
        return {"success": False, "error": "日志不存在或已解决"}
    Path(AUDIT_LOGS_FILE).write_text(
        "\n".join(json.dumps(x, ensure_ascii=False) for x in logs) + "\n"
    )
    return {"success": True, "resolved_count": matched}


def get_qa_stats():
    logs = _read_jsonl(AUDIT_LOGS_FILE)
    stats = {
        "total_logs": len(logs),
        "unresolved": len([l for l in logs if not l.get("resolved")]),
        "by_level": {}, "by_type": {}, "today_issues": 0,
        "rule_counts": {
            "content_safety_rules": len(SENSITIVE_PATTERNS),
            "land_profile_checks": 6,
            "video_checks": 10,
        },
    }
    today = _now()[:10]
    for l in logs:
        lvl = l.get("level", "info")
        etype = l.get("event_type", "unknown")
        stats["by_level"][lvl] = stats["by_level"].get(lvl, 0) + 1
        stats["by_type"][etype] = stats["by_type"].get(etype, 0) + 1
        if today in l.get("created_at", ""):
            stats["today_issues"] += 1
    return stats
