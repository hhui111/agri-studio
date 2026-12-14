"""
ASR RAG 二创脚本生成模块 · v1
- 接口: POST /api/asr_rag/generate_script
- 输入: {topic: str, region?: str, style?: str, want_count?: int}
- 流程:
  1. doubao_vector_search 拉 Top5 精品语料
  2. 提取三要素（动作/剂量/时机）+ provenance
  3. 调 ark-code-latest 按辉哥10大铁律改写口播脚本
  4. 强制注入署名+合规免责声明
- 输出: 3-5 条候选脚本，每条附出处、10大铁律自检结果
"""
import os
import json
import httpx
import re
from pathlib import Path


ARK_API_KEY = os.environ.get("CLIPROXYAPI_KEY", "").strip()
EMBED_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
LLM_URL = os.environ.get("CLIPROXYAPI_BASE_URL", "http://127.0.0.1:8317/v1").rstrip("/")
EMBED_URL = "https://generativelanguage.googleapis.com/v1beta/models"
ARK_URL = LLM_URL
EMBED_MODEL = os.environ.get("GOOGLE_EMBEDDING_MODEL", "gemini-embedding-001")
LLM_MODEL = os.environ.get("ARK_CODE_MODEL", "gemini-3-flash")
INDEX_PATH = Path.home() / ".hermes/doubao_vector_memory/index.json"
AGRI_INDEX_PATH = Path.home() / ".hermes/doubao_vector_memory/agri_rag_index.json"
# 独立的 agri_rag 索引，由 asr_corpus 管线维护，Hermes doubao_vector provider 不会碰
# 因为 Hermes save() 会覆盖 index.json 只保留会话侧数据

_INDEX_CACHE = {"mtime": 0, "items": []}
_AGRI_INDEX_CACHE = {"mtime": 0, "items": []}


def _load_index():
    """惰性加载向量库 index，按 mtime 缓存。合并 Hermes 主 index + agri_rag 独立 index。"""
    items = []
    # 1. Hermes 主 index（含 manual 老库 + turn:user 会话向量）
    if INDEX_PATH.exists():
        st = INDEX_PATH.stat().st_mtime
        if st != _INDEX_CACHE["mtime"]:
            try:
                d = json.load(open(INDEX_PATH, encoding="utf-8"))
                _INDEX_CACHE["items"] = d.get("items", [])
                _INDEX_CACHE["mtime"] = st
            except Exception:
                pass
        items.extend(_INDEX_CACHE["items"])
    # 2. 独立 agri_rag index（由 7_ingest_rag_direct_v3.py 维护）
    if AGRI_INDEX_PATH.exists():
        st2 = AGRI_INDEX_PATH.stat().st_mtime
        if st2 != _AGRI_INDEX_CACHE["mtime"]:
            try:
                d2 = json.load(open(AGRI_INDEX_PATH, encoding="utf-8"))
                _AGRI_INDEX_CACHE["items"] = d2.get("items", [])
                _AGRI_INDEX_CACHE["mtime"] = st2
            except Exception:
                pass
        # agri_rag 条目会被合并进主 index，两个文件都有时只保留一份
        seen = {it.get("id") for it in items if it.get("id")}
        items.extend(it for it in _AGRI_INDEX_CACHE["items"] if not it.get("id") or it.get("id") not in seen)
    return items


def _embed(text: str):
    import llm_router
    result = llm_router.embed(text)
    values = (result or {}).get("embedding")
    if isinstance(values, list) and values:
        return values
    raise RuntimeError((result or {}).get("error") or "Google embedding 不可用")


def _cosine(a, b):
    if not a or not b or len(a) != len(b):
        return 0.0
    s = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    return s / (na * nb + 1e-9)


def _freshness_multiplier(publish_date: str, primary_category: str = "") -> float:
    """时效性衰减因子（辉哥 2026-07-20 加）
    - policy: 12 个月半衰期（补贴/政策过期问题）
    - market: 3 个月半衰期（行情价格）
    - technique/experience: 不衰减（1.0）
    - 无日期 → 中性 0.85
    返回 [0.4, 1.0] 区间的乘数。
    """
    if not publish_date:
        return 0.85
    try:
        import datetime as _dt
        # 支持 "2026-07-20" / "20260720" / iso 格式
        s = str(publish_date).strip()[:10].replace("/", "-").replace(".", "-")
        if len(s) == 8 and s.isdigit():
            s = f"{s[:4]}-{s[4:6]}-{s[6:8]}"
        d = _dt.datetime.fromisoformat(s)
        days = (_dt.datetime.now() - d).days
        if days < 0:
            return 1.0
        pc = str(primary_category or "").lower()
        if pc == "policy":
            # 12 个月半衰期
            return max(0.4, 0.5 ** (days / 365))
        if pc == "market":
            # 3 个月半衰期
            return max(0.4, 0.5 ** (days / 90))
        # technique/experience/emotional：不衰减
        return 1.0
    except Exception:
        return 0.85


def search_rag(query: str, limit: int = 5, min_score: float = 0.35, target_prefix: str = "agri_rag"):
    """检索向量库，返回带 provenance 的 Top N（含时效性加权）"""
    items = _load_index()
    if not items:
        return []
    q_emb = _embed(query)
    scored = []
    for it in items:
        tgt = it.get("target", "")
        # 只查 agri_rag / manual 目标（避开会话记忆）
        if not (tgt.startswith(target_prefix) or tgt == "manual"):
            continue
        raw_score = _cosine(q_emb, it.get("embedding") or [])
        if raw_score < min_score:
            continue
        meta = it.get("metadata") or {}
        # 时效性衰减
        fresh = _freshness_multiplier(meta.get("publish_date", ""), meta.get("primary_category", ""))
        final_score = raw_score * fresh
        scored.append({
            "id": it.get("id"),
            "score": round(final_score, 4),
            "raw_score": round(raw_score, 4),
            "freshness": round(fresh, 3),
            "text": (it.get("text") or "")[:1200],
            "metadata": meta,
        })
    scored.sort(key=lambda x: -x["score"])
    return scored[:limit]


def _load_action_templates(crop: str = "", top_k: int = 5):
    """加载 action_triplet 模板库并按 crop 匹配。"""
    import json as _json
    idx_path = Path.home() / "csMVP/asr_corpus/data/action_templates_index.json"
    if not idx_path.exists():
        return []
    try:
        idx = _json.loads(idx_path.read_text(encoding="utf-8"))
    except Exception:
        return []
    # 优先精确匹配 crop，否则回退 "未提及" 分区
    crop = (crop or "").strip()
    hits = []
    if crop and crop in idx:
        hits = idx[crop][:top_k]
    if len(hits) < top_k:
        # 补充未提及类
        for t in idx.get("未提及", []):
            if len(hits) >= top_k:
                break
            hits.append(t)
    return hits[:top_k]


def _build_action_templates_block(templates):
    """把 action_triplet 模板拼成 prompt 注入块。"""
    if not templates:
        return ""
    lines = ["【历史真实动作参考·同类作物】"]
    for i, t in enumerate(templates, 1):
        action = t.get("action") or "?"
        dosage = t.get("dosage") or "?"
        timing = t.get("timing") or "?"
        crop = t.get("crop") or "?"
        season = t.get("season") or ""
        src = t.get("source_author") or ""
        q = t.get("quality_avg") or 0
        tag = f"[{crop}×{season}]" if season and season != "未提及" else f"[{crop}]"
        prov = f" ({src} q={q})" if src else ""
        lines.append(f"{i}. {tag} 动作:{action} | 剂量:{dosage} | 时机:{timing}{prov}")
    return "\n".join(lines) + "\n"


PROMPT_SCRIPT = """你是芋灵辉市场部「九万」旗下的短视频编剧。根据下面的农业专家共识素材，生成 {want_count} 条 15-30 秒短视频口播脚本。

# 【辉哥 10 大铁律】必须全部满足
1. 真实性：只用素材里出现的真实案例/数据，禁止编造亩产/利润/收益数字
2. 科学性：符合农业科学，禁止"一种药治百病"
3. 准确性：数字/时间/品种必须精确到素材内容
4. 时效性：明确说明适用季节/月份
5. 实用性：农户看完能马上用
6. 可操作性：必须包含「动作+剂量+时机」三要素
7. 地域适配：明确作物×地区×季节，若地域为"未提及"必须提醒观众"以当地为准"
8. 合规性：禁用"包治百病/保赚不赔/年入百万/绝对安全/包回收"等词
9. 验证性：末尾必须署原作者名+日期
10. 价值性：结尾给出「学到什么/避开什么坑」

# 用户诉求
主题：{topic}
地域偏好：{region}
风格：{style}

# 素材（Top 检索结果）
{materials}

# 输出格式（严格 JSON 数组，不要多余文字）
[
  {{
    "hook": "0-3秒开场钩子（≤20字）",
    "body": "3-25秒主体口播（80-150字，含三要素）",
    "cta": "25-30秒行动召唤（≤25字）",
    "provenance": "本条依据的原作者+日期，多个用；分隔",
    "triplet": {{"动作":"...", "剂量":"...", "时机":"..."}},
    "region_tag": "适用地域",
    "compliance_check": {{"合规":true|false, "问题":"..."}}
  }}
]"""


def _build_materials_block(rag_results):
    lines = []
    for i, r in enumerate(rag_results, 1):
        m = r["metadata"]
        lines.append(f"---素材{i} (相似度 {r['score']:.2f})---")
        lines.append(f"作者：{m.get('author','')}｜作物：{m.get('crop','')}｜地域：{m.get('region','')}｜日期：{m.get('publish_date','')}｜质量：{m.get('quality_avg','?')}")
        lines.append(r["text"][:800])
        lines.append("")
    return "\n".join(lines)


def generate_scripts(topic: str, region: str = "四川", style: str = "口播直给", want_count: int = 3, crop_hint: str = ""):
    """核心入口：从主题→RAG检索→LLM生成→合规自检"""
    # 1. RAG 检索（含时效性衰减）
    query = f"{topic} {region}".strip()
    rag = search_rag(query, limit=5, min_score=0.35)
    if not rag:
        return {
            "success": False,
            "error": "库内暂无高置信语料，建议辉哥先补库或换主题",
            "rag_results": [],
        }

    # 1.5 从检索结果推断主 crop（作为 action_triplet 模板查询依据）
    inferred_crop = crop_hint
    if not inferred_crop:
        crop_votes = {}
        for r in rag:
            c = str((r.get("metadata") or {}).get("crop") or "").strip()
            if c and c != "未提及":
                crop_votes[c] = crop_votes.get(c, 0) + 1
        if crop_votes:
            inferred_crop = max(crop_votes.items(), key=lambda x: x[1])[0]

    # 2. 加载 action_triplet 模板并组装 prompt
    action_templates = _load_action_templates(crop=inferred_crop, top_k=5)
    action_block = _build_action_templates_block(action_templates)
    materials = _build_materials_block(rag)
    if action_block:
        materials = action_block + "\n" + materials
    try:
        from asr_learning import build_prompt_injection
        evo_block = build_prompt_injection() or ""
    except Exception as _evo_ex:
        print(f"[asr_learning] build_prompt_injection 失败: {_evo_ex}")
        evo_block = ""
    if evo_block:
        materials = evo_block + "\n\n" + materials

    prompt = PROMPT_SCRIPT.format(
        want_count=max(1, min(want_count, 5)),
        topic=topic,
        region=region or "未指定（提醒观众以当地为准）",
        style=style or "口播直给",
        materials=materials,
    )

    # 3. 人手点的口播脚本走 Gemini 4，不降级到 3.8 Flash
    import llm_router
    routed = llm_router.complete_writing(prompt, max_tokens=4096, timeout=180)
    content = str((routed or {}).get("text") or "")
    if not content:
        raise RuntimeError((routed or {}).get("error") or "三级模型链无输出")

    # 4. 解析 JSON（容错：截断时尝试截取最后一个完整 }）
    m = re.search(r"\[[\s\S]+\]", content)
    raw_json = m.group() if m else content
    scripts = None
    try:
        scripts = json.loads(raw_json)
    except Exception:
        # 尝试修复：找最后一个完整 } 前的位置
        last = raw_json.rfind("}")
        if last > 0:
            try:
                fixed = raw_json[:last+1] + "]"
                scripts = json.loads(fixed)
            except Exception as e:
                return {"success": False, "error": f"JSON 解析失败: {e}",
                        "raw": content[:800], "rag_results": rag}
    if not scripts:
        return {"success": False, "error": "LLM 未返回可解析脚本",
                "raw": content[:800], "rag_results": rag}

    # 5. 合规复检（本地黑名单再过一遍）
    BLACKLIST = ["包治百病", "保赚不赔", "年入百万", "月入十万", "绝对安全",
                 "无毒无害", "包回收", "包产量", "增产100%", "增产50%",
                 "药到病除", "一次见效", "彻底根除"]
    for s in scripts:
        full = f"{s.get('hook','')}\n{s.get('body','')}\n{s.get('cta','')}"
        hits = [w for w in BLACKLIST if w in full]
        if hits:
            s["compliance_check"] = {"合规": False, "问题": f"命中违禁词: {hits}"}
        else:
            s.setdefault("compliance_check", {"合规": True, "问题": ""})

    return {
        "success": True,
        "topic": topic,
        "region": region,
        "count": len(scripts),
        "scripts": scripts,
        "rag_results": [
            {"score": r["score"], "author": r["metadata"].get("author"),
             "topic": r["metadata"].get("topic"), "publish_date": r["metadata"].get("publish_date"),
             "quality_avg": r["metadata"].get("quality_avg")}
            for r in rag
        ],
    }


if __name__ == "__main__":
    # 自测
    import sys
    topic = sys.argv[1] if len(sys.argv) > 1 else "四川蒜薹种植与施肥"
    result = generate_scripts(topic, region="四川", want_count=2)
    print(json.dumps(result, ensure_ascii=False, indent=2))
