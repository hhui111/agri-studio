"""
ASR RAG 联动 · 情报卡增强 · 深度研究前置检索 · 飞书发布合规复检
被 api_intelligence / api_research_engine / api_feishu 调用
"""
import os
import json
import re
import hashlib
import time
import httpx
from pathlib import Path
from typing import List, Dict, Any, Optional


# ---------- 配置 ----------
INDEX_PATH = Path.home() / ".hermes/doubao_vector_memory/index.json"
AGRI_INDEX_PATH = Path.home() / ".hermes/doubao_vector_memory/agri_rag_index.json"
ARK_URL = os.environ.get("CLIPROXYAPI_BASE_URL", "http://127.0.0.1:8317/v1").rstrip("/")
EMBED_URL = "https://generativelanguage.googleapis.com/v1beta/models"
EMBED_MODEL = os.environ.get("GOOGLE_EMBEDDING_MODEL", "gemini-embedding-001")
GOOGLE_EMBED_DIMS = {768, 3072}
API_KEY = ""

# 辉哥 10 大铁律违禁词
COMPLIANCE_BLACKLIST = [
    "包治百病", "一药通杀", "彻底根除", "永不复发", "绝对安全",
    "无毒无害", "药到病除", "一次见效",
    "保证增产", "保产", "包产量", "亩产万斤", "翻倍增产", "增产100%", "增产50%",
    "保赚不赔", "稳赚不赔", "包回收", "年入百万", "月入十万", "轻松赚", "躺着赚",
    "政策内幕", "政策绝密", "国家绝密", "内部消息",
    "一种药治所有", "一个配方通用", "适用所有作物",
]
EXEMPTION_KEYWORDS = [
    "骗局", "揭露", "警惕", "小心", "别上当", "陷阱", "被骗", "曝光", "谨防",
    "识破", "假货", "套路", "血本无归", "别信", "别买", "不要相信", "拒赔",
    "揭秘", "揭穿", "打假",
]

_INDEX_CACHE = {"mtime": 0.0, "items": []}
_AGRI_CACHE = {"mtime": 0.0, "items": []}


def _read_index_file(path: Path, cache: dict) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    try:
        st = path.stat().st_mtime
    except OSError:
        return cache.get("items") or []
    if st == cache.get("mtime"):
        return cache.get("items") or []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        items = data.get("items", []) if isinstance(data, dict) else []
    except Exception:
        return cache.get("items") or []
    cache["items"] = items
    cache["mtime"] = st
    return items


def _load_index():
    """合并 Hermes 主 index + 独立 agri_rag 索引，按 id 去重。"""
    merged = []
    seen = set()
    for path, cache in ((INDEX_PATH, _INDEX_CACHE), (AGRI_INDEX_PATH, _AGRI_CACHE)):
        for item in _read_index_file(path, cache):
            item_id = item.get("id")
            if item_id in seen:
                continue
            if item_id:
                seen.add(item_id)
            merged.append(item)
    return merged


def _embed(text: str) -> Optional[List[float]]:
    if not text:
        return None
    try:
        import llm_router
        result = llm_router.embed(text)
        values = (result or {}).get("embedding")
        return values if isinstance(values, list) and values else None
    except Exception:
        return None


def _cosine(a, b) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    try:
        s = sum(x * y for x, y in zip(a, b))
        na = sum(x * x for x in a) ** 0.5
        nb = sum(y * y for y in b) ** 0.5
        return s / (na * nb + 1e-9)
    except Exception:
        return 0.0


def rag_search(query: str, limit: int = 5, min_score: float = 0.35) -> List[Dict[str, Any]]:
    """按语义相似度检索 agri_rag / manual 目标条目"""
    items = _load_index()
    if not items:
        return []
    q_emb = _embed(query)
    if not q_emb:
        return []
    scored = []
    for it in items:
        tgt = it.get("target", "") or ""
        if not (tgt.startswith("agri_rag") or tgt == "manual"):
            continue
        s = _cosine(q_emb, it.get("embedding") or [])
        if s >= min_score:
            scored.append({
                "id": it.get("id"),
                "score": round(s, 4),
                "text": (it.get("text") or "")[:1500],
                "metadata": it.get("metadata") or {},
            })
    scored.sort(key=lambda x: -x["score"])
    return scored[:limit]


def rag_boost_score(text: str, base_score: int) -> Dict[str, Any]:
    """基于 RAG 命中的语料库共识提升 business_value_score
    - 高共识（Top1≥0.55 且 命中3+高质博主）→ +15 分
    - 中共识（Top1≥0.45 或 命中2+博主）→ +8 分
    - 低共识（Top1≥0.35）→ +3 分
    - 无共识 → 0
    并返回详细 provenance 用于情报卡
    """
    hits = rag_search(text[:600], limit=5, min_score=0.35)
    if not hits:
        return {"boost": 0, "hits": [], "top_score": 0.0, "consensus_level": "none"}
    top_score = hits[0]["score"]
    # 独立高质博主数量
    high_quality_authors = set()
    all_authors = set()
    for h in hits:
        m = h["metadata"] or {}
        au = m.get("author") or ""
        if au:
            all_authors.add(au)
            q = m.get("quality_avg") or 0
            try:
                if float(q) >= 7.0:
                    high_quality_authors.add(au)
            except Exception:
                pass
    if top_score >= 0.55 and len(high_quality_authors) >= 3:
        boost, level = 15, "high"
    elif top_score >= 0.45 or len(all_authors) >= 2:
        boost, level = 8, "medium"
    else:
        boost, level = 3, "low"
    new_score = min(100, base_score + boost)
    return {
        "boost": boost,
        "consensus_level": level,
        "top_score": top_score,
        "distinct_authors": len(all_authors),
        "high_quality_authors": len(high_quality_authors),
        "hits": [
            {
                "score": h["score"],
                "author": (h["metadata"] or {}).get("author"),
                "topic": (h["metadata"] or {}).get("topic"),
                "quality_avg": (h["metadata"] or {}).get("quality_avg"),
                "publish_date": (h["metadata"] or {}).get("publish_date"),
                "region": (h["metadata"] or {}).get("region"),
            } for h in hits
        ],
        "adjusted_score": new_score,
    }


def compliance_check(text: str, title: str = "") -> Dict[str, Any]:
    """辉哥 10 大铁律合规复检 — 用于飞书发布前门禁"""
    hits = []
    for w in COMPLIANCE_BLACKLIST:
        if w in text:
            hits.append(w)
    if not hits:
        return {"passed": True, "hits": [], "exempt": False}
    # 检查豁免（揭露/骗局类反向内容）
    combined = (title or "") + " || " + (text[:250] or "")
    if any(kw in combined for kw in EXEMPTION_KEYWORDS):
        promo = ["加我微信", "私信", "扫码", "报名", "找我合作"]
        if not any(p in text[:500] for p in promo):
            return {"passed": True, "hits": hits, "exempt": True,
                    "note": "揭露/警惕反向内容豁免"}
    return {"passed": False, "hits": hits, "exempt": False}


def rag_prefetch_for_research(topic: str) -> Dict[str, Any]:
    """深度研究引擎前置检索：先看库内有无共识，再决定是否调用外网 LLM
    返回结构：
    - has_consensus: bool
    - materials: List[dict] 用于注入 LLM 提示词
    - saved_tokens: 估算节省的 API tokens
    """
    hits = rag_search(topic, limit=5, min_score=0.4)
    if not hits:
        return {"has_consensus": False, "materials": [], "hits": [], "saved_tokens": 0}
    return {
        "has_consensus": True,
        "materials": [
            f"【{(h['metadata'] or {}).get('author','?')}·{(h['metadata'] or {}).get('publish_date','?')}·质量{(h['metadata'] or {}).get('quality_avg','?')}】"
            f"{h['text'][:800]}"
            for h in hits
        ],
        "hits": hits,
        "saved_tokens": len(hits) * 500,  # 粗估
    }


def _is_search_target(item: Dict[str, Any]) -> bool:
    target = str(item.get("target") or "")
    return target.startswith("agri_rag") or target == "manual"


def _already_current(item: Dict[str, Any]) -> bool:
    import llm_router
    return str(item.get("model") or "") == llm_router.active_embed_model() and bool(item.get("embedding"))


def _atomic_write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def rebuild_search_embeddings(force: bool = False, delay: float = 0.25) -> Dict[str, Any]:
    """把 agri_rag / manual 条目重刷为当前后端的 embedding，恢复语义检索。其余条目不动。"""
    import shutil
    from datetime import datetime
    import llm_router

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    text_cache: Dict[str, Dict[str, Any]] = {}
    stats: Dict[str, Any] = {
        "reembedded": 0,
        "skipped": 0,
        "failed": 0,
        "files": [],
        "model": None,
        "dim": None,
    }

    def embed_text(text: str) -> Optional[Dict[str, Any]]:
        cached = text_cache.get(text)
        if cached:
            return cached
        last_error = ""
        for attempt in range(5):
            result = llm_router.embed(text)
            if result.get("success") and result.get("embedding"):
                text_cache[text] = result
                return result
            last_error = str((result or {}).get("error") or "")
            time.sleep(2 * (attempt + 1))
        print(f"❌ embed fail: {last_error[:160]}")
        return None

    for path in (INDEX_PATH, AGRI_INDEX_PATH):
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            stats["files"].append({"path": str(path), "error": str(exc)})
            continue
        items = data.get("items") if isinstance(data, dict) else None
        if not isinstance(items, list):
            continue
        backup = path.with_name(path.name + f".bak-embed-{stamp}")
        shutil.copy2(path, backup)
        changed = 0
        for item in items:
            if not _is_search_target(item):
                continue
            if not force and _already_current(item):
                stats["skipped"] += 1
                continue
            text = str(item.get("text") or "").strip()
            if not text:
                stats["failed"] += 1
                continue
            result = embed_text(text)
            time.sleep(max(0.0, delay))
            if not result:
                stats["failed"] += 1
                continue
            item["embedding"] = result["embedding"]
            item["model"] = result.get("model")
            item["embedding_provider"] = result.get("provider")
            stats["reembedded"] += 1
            stats["model"] = result.get("model")
            stats["dim"] = result.get("dim")
            changed += 1
        data["updated_at"] = time.time()
        if stats["model"]:
            data["embedding_model"] = stats["model"]
            data["embedding_dim"] = stats["dim"]
        _atomic_write_json(path, data)
        stats["files"].append({
            "path": str(path),
            "backup": str(backup),
            "changed": changed,
            "total": len(items),
        })

    _INDEX_CACHE["mtime"] = 0.0
    _AGRI_CACHE["mtime"] = 0.0
    return stats


if __name__ == "__main__":
    print(json.dumps(rebuild_search_embeddings(), ensure_ascii=False, indent=2))
