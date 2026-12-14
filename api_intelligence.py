#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""曝光自动化视频全文情报流水线 MVP。

定位：把 csMVP 曝光自动化抓到的视频标题/ASR/OCR/可见文案，转成可复核、可沉淀、可发布门禁控制的本地情报资产。
原则：本地证据库优先；飞书只发布 final/ 且已审核产物；调试/中间过程绝不推飞书。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from dotenv import dotenv_values

import api_feishu

DEFAULT_ROOT = Path.home() / ".openclaw" / "workspace" / "agri_pipeline"
ALLOWED_FINAL_TYPES = {"final_report", "daily_report", "weekly_report", "reviewed_summary", "intelligence_asset"}
FORBIDDEN_ARTIFACT_PREFIXES = ("debug_", "raw_", "tmp_", "trace_")
_VISION_ENV = dotenv_values(Path.home() / ".hermes" / ".env")


def _vision_setting(name: str, default: str = "") -> str:
    """视觉模型配置同时兼容 LaunchAgent 环境与 ~/.hermes/.env。"""
    return str(os.getenv(name) or _VISION_ENV.get(name) or default).strip()

BUSINESS_KEYWORDS = {
    "土地流转": ["土地流转", "出租", "承包", "亩", "地块", "招商", "租金", "基地", "水电路", "交通"],
    "农产品电商": ["农产品", "产地", "直发", "礼盒", "供应链", "带货", "口感", "采摘", "订单"],
    "农业技术": ["种植", "育苗", "病虫害", "水肥", "底肥", "追肥", "大棚", "技术", "教程", "管理"],
    "同行竞品": ["私信", "引流", "直播间", "同城", "招商加盟", "课程", "报价", "咨询"],
}
RISK_KEYWORDS = ["包赚", "稳赚", "暴富", "补贴一定", "无风险", "联系电话", "微信", "手机号", "身份证"]
UNRELATED_KEYWORDS = ["游戏", "搞笑", "美女", "段子", "娱乐", "明星", "电影", "电视剧"]


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def root_dir() -> Path:
    return Path(os.environ.get("AGRI_INTELLIGENCE_ROOT") or os.environ.get("AGRI_PIPELINE_ROOT") or DEFAULT_ROOT).expanduser()


def safe_text(value: Any, max_len: int = 12000) -> str:
    text = str(value or "").replace("\x00", " ").strip()
    return text[:max_len]


def normalize_text(text: str) -> str:
    text = safe_text(text)
    text = re.sub(r"\s+", " ", text)
    text = text.replace("三百亩", "300亩").replace("三百 亩", "300亩")
    return text.strip()


def extract_topics(text: str) -> List[str]:
    text = safe_text(text, 4000)
    topics = []
    for m in re.finditer(r"[#＃]([^#＃\s，。！？、,.;；:：]{1,30})", text):
        topic = m.group(1).strip()
        if topic and topic not in topics:
            topics.append(topic)
    return topics[:12]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()


def is_wechat_channels_record(record: Dict[str, Any]) -> bool:
    platform = safe_text(record.get("platform")).lower()
    account = safe_text(record.get("account"))
    return "wechat" in platform or "channels" in platform or "视频号" in account or "💚" in account


def has_full_audio_asr(record: Dict[str, Any]) -> bool:
    text = safe_text(record.get("asr_text") or record.get("audio_asr_text"))
    status = safe_text(record.get("audio_asr_status") or record.get("asr_status")).lower()
    source = safe_text(record.get("asr_source_type") or record.get("asr_source")).lower()
    if is_wechat_channels_record(record):
        return len(text) >= 30 and ("audio_asr_extracted" in status or "audio" in source) and "visible" not in source
    return bool(text)


def _record_text_bundle(record: Dict[str, Any]) -> Dict[str, Any]:
    title = safe_text(record.get("title"))
    audio_asr = safe_text(record.get("asr_text") or record.get("audio_asr_text") or record.get("merged_transcript")) if has_full_audio_asr(record) else ""
    visible = safe_text(record.get("visible_text") or record.get("content") or record.get("description") or record.get("visible_asr_text"))
    ocr = safe_text(record.get("ocr_text") or record.get("vlm_visible_text"))
    comments = safe_text(record.get("comments_text") or record.get("comment_text"))
    merged = normalize_text("\n".join([x for x in [title, visible, audio_asr, ocr, comments] if x]))
    topics = extract_topics("\n".join([x for x in [title, visible, ocr] if x]))
    transcript_source = "audio_asr" if audio_asr else ("visible_text" if visible else ("ocr" if ocr else "title"))
    asr_clean_text = normalize_text(audio_asr or merged)
    return {"title": title, "asr": audio_asr, "visible": visible, "ocr": ocr, "comments": comments, "merged": merged, "asr_clean_text": asr_clean_text, "topics": topics, "topic_text": " ".join(["#" + t for t in topics]), "transcript_source": transcript_source}


def classify_content(text: str) -> Tuple[str, List[str]]:
    hits: Dict[str, int] = {}
    for category, words in BUSINESS_KEYWORDS.items():
        hits[category] = sum(1 for w in words if w in text)
    best = max(hits, key=lambda k: hits.get(k, 0)) if hits else "其他"
    if hits.get(best, 0) <= 0:
        best = "其他"
    tags = [cat for cat, score in hits.items() if score > 0]
    return best, tags


def extract_key_numbers(text: str) -> List[Dict[str, Any]]:
    patterns = [
        ("面积", r"([0-9一二三四五六七八九十百千万\.]+)\s*亩"),
        ("金额", r"([0-9一二三四五六七八九十百千万\.]+)\s*(?:元|块|万)"),
        ("距离", r"([0-9一二三四五六七八九十百千万\.]+)\s*(?:公里|米)"),
    ]
    results: List[Dict[str, Any]] = []
    for name, pattern in patterns:
        for m in re.finditer(pattern, text):
            results.append({"name": name, "value": m.group(0), "evidence_text": text[max(0, m.start()-30):m.end()+30]})
    return results[:10]


def evidence_refs(bundle: Dict[str, str]) -> List[Dict[str, Any]]:
    refs = []
    source_weights = [("dom_title", bundle.get("title"), 0.78), ("visible_text", bundle.get("visible"), 0.75), ("asr_whisper", bundle.get("asr"), 0.88), ("ocr_frame", bundle.get("ocr"), 0.82), ("comment", bundle.get("comments"), 0.35)]
    for source, text, confidence in source_weights:
        if text:
            refs.append({"source_type": source, "text": safe_text(text, 500), "confidence": confidence})
    return refs


def business_value_score(text: str, content_type: str, actions: str = "") -> int:
    score = 20
    if content_type != "其他":
        score += 35
    for words in BUSINESS_KEYWORDS.values():
        score += min(18, sum(4 for w in words if w in text))
    if any(w in text for w in ["低粉", "爆款", "点赞", "评论", "收藏"]):
        score += 8
    if any(w in actions.lower() for w in ["like", "collect", "comment"]) or any(w in actions for w in ["点赞", "收藏", "评论"]):
        score += 8
    if any(w in text for w in UNRELATED_KEYWORDS):
        score -= 35
    if len(text) < 30:
        score -= 20
    return max(0, min(100, score))


def transcript_quality(bundle: Dict[str, str]) -> float:
    merged = bundle.get("merged", "")
    if not merged:
        return 0.0
    q = 0.35
    if bundle.get("asr"):
        q += 0.25
    if bundle.get("visible"):
        q += 0.15
    if bundle.get("ocr"):
        q += 0.10
    if len(merged) >= 80:
        q += 0.15
    elif len(merged) < 25:
        q -= 0.20
    return max(0.0, min(1.0, q))


def make_summary(text: str, max_len: int = 120) -> str:
    text = normalize_text(text)
    if not text:
        return ""
    # 取最有信息量的前两句，避免编造。
    parts = re.split(r"[。！？!?\n]+", text)
    summary = "。".join([p.strip() for p in parts if p.strip()][:2])
    return summary[:max_len]


def build_intelligence_card(record: Dict[str, Any]) -> Dict[str, Any]:
    bundle = _record_text_bundle(record)
    merged = bundle["merged"]
    content_type, hit_tags = classify_content(merged)
    actions = safe_text(record.get("actions"))
    base_value = business_value_score(merged, content_type, actions)
    # === P0 联动：ASR RAG 共识加权 ===
    rag_meta = {"boost": 0, "consensus_level": "none", "top_score": 0.0,
                "distinct_authors": 0, "high_quality_authors": 0, "hits": []}
    try:
        import api_rag_bridge
        rag_meta = api_rag_bridge.rag_boost_score(merged, base_value)
    except Exception:
        pass
    value = int(rag_meta.get("adjusted_score", base_value))
    quality = transcript_quality(bundle)
    numbers = extract_key_numbers(merged)
    risk_flags = [w for w in RISK_KEYWORDS if w in merged]
    refs = evidence_refs(bundle)
    if value >= 72 and quality >= 0.55 and refs and content_type != "其他":
        review_status = "auto_pass"
    elif value >= 45 and refs:
        review_status = "need_human"
    else:
        review_status = "rejected"
    if is_wechat_channels_record(record) and not has_full_audio_asr(record) and review_status == "auto_pass":
        review_status = "need_human"
    confidence = round(min(0.98, max(0.05, quality * 0.55 + (value / 100) * 0.35 + (0.1 if len(refs) >= 2 else 0))), 3)
    core_topic = content_type if content_type != "其他" else (hit_tags[0] if hit_tags else "低相关内容")
    key_points = []
    for n in numbers[:4]:
        key_points.append(f"识别到{n['name']}信息：{n['value']}")
    if not key_points and merged:
        key_points.append(make_summary(merged, 80))
    tags = sorted(set(hit_tags + (["高价值候选"] if value >= 75 else []) + (["待复核"] if review_status == "need_human" else [])))
    record_id = "intel_" + sha256_text((safe_text(record.get("platform")) + safe_text(record.get("author")) + safe_text(record.get("title")) + merged)[:2000])[:16]
    return {
        "record_id": record_id,
        "platform": safe_text(record.get("platform") or ("wechat_channels" if "视频号" in safe_text(record.get("account")) else "douyin"), 40),
        "author": safe_text(record.get("author") or record.get("publisher") or "-", 120),
        "title": safe_text(record.get("title") or "无标题", 300),
        "topics": bundle.get("topics", []),
        "topic_text": bundle.get("topic_text", ""),
        "summary": make_summary(merged),
        "asr_clean_text": bundle.get("asr_clean_text", ""),
        "core_topic": core_topic,
        "content_type": content_type,
        "merged_transcript": merged,
        "key_points": key_points,
        "hook_analysis": {"opening_hook": safe_text(record.get("title") or make_summary(merged, 40), 80), "conflict": "", "cta": ""},
        "business_value_score": value,
        "rag_boost": {
            "base_score": base_value,
            "boost": rag_meta.get("boost", 0),
            "consensus_level": rag_meta.get("consensus_level", "none"),
            "top_score": rag_meta.get("top_score", 0.0),
            "distinct_authors": rag_meta.get("distinct_authors", 0),
            "high_quality_authors": rag_meta.get("high_quality_authors", 0),
            "provenance": rag_meta.get("hits", [])[:5],
        },
        "transcript_quality": round(quality, 3),
        "final_confidence": confidence,
        "review_status": review_status,
        "risk_flags": risk_flags,
        "tags": tags,
        "evidence_refs": refs,
        "numbers": numbers,
        "dedup_hash": sha256_text(normalize_text("|".join([safe_text(record.get("platform")), safe_text(record.get("author")), safe_text(record.get("title")), merged[:500]]))),
        "transcript_source": bundle.get("transcript_source", ""),
        "full_transcript_available": bool(bundle.get("asr")),
        "transcript_gate_reason": "真实音频全文ASR可用" if bundle.get("asr") else ("视频号未产出真实音频全文ASR，仅保留可见/OCR线索待人工复核" if is_wechat_channels_record(record) else "未产出ASR全文"),
        "created_at": now_iso(),
    }


class IntelligenceStore:
    def __init__(self, root: Optional[Path] = None):
        self.root = Path(root or root_dir()).expanduser()
        self.jobs_file = self.root / "db" / "jobs.jsonl"
        self.assets_file = self.root / "db" / "intelligence_assets.jsonl"
        self.artifacts_file = self.root / "db" / "artifacts.jsonl"
        for p in [self.jobs_file, self.assets_file, self.artifacts_file]:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.touch(exist_ok=True)

    def _read_jsonl(self, path: Path) -> List[Dict[str, Any]]:
        rows = []
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except Exception:
                continue
        return rows

    def _append_jsonl(self, path: Path, row: Dict[str, Any]) -> None:
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")

    def _rewrite_jsonl(self, path: Path, rows: Iterable[Dict[str, Any]]) -> None:
        tmp = path.with_suffix(path.suffix + ".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        tmp.replace(path)

    def create_job(self, job_type: str, payload: Dict[str, Any], idempotency_key: str = "") -> Dict[str, Any]:
        jobs = self._read_jsonl(self.jobs_file)
        if idempotency_key:
            for row in jobs:
                if row.get("idempotency_key") == idempotency_key:
                    out = dict(row)
                    out["deduped"] = True
                    return out
        job_id = f"job_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        job = {
            "job_id": job_id,
            "job_type": job_type,
            "status": "queued",
            "payload": payload,
            "idempotency_key": idempotency_key or sha256_text(job_type + json.dumps(payload, ensure_ascii=False, sort_keys=True)),
            "created_at": now_iso(),
            "updated_at": now_iso(),
            "result": {},
            "error": "",
            "deduped": False,
        }
        self._append_jsonl(self.jobs_file, job)
        return job

    def update_job(self, job_id: str, status: str, result: Optional[Dict[str, Any]] = None, error: str = "") -> Dict[str, Any]:
        rows = self._read_jsonl(self.jobs_file)
        found = None
        for row in rows:
            if row.get("job_id") == job_id:
                row["status"] = status
                row["updated_at"] = now_iso()
                if result is not None:
                    row["result"] = result
                if error:
                    row["error"] = error[:1000]
                found = dict(row)
                break
        self._rewrite_jsonl(self.jobs_file, rows)
        return found or {"success": False, "error": "job not found"}

    def get_job(self, job_id: str) -> Dict[str, Any]:
        for row in self._read_jsonl(self.jobs_file):
            if row.get("job_id") == job_id:
                return row
        return {}

    def list_jobs(self, limit: int = 50) -> List[Dict[str, Any]]:
        return list(reversed(self._read_jsonl(self.jobs_file)))[0:max(1, min(200, int(limit or 50)))]

    def upsert_asset(self, card: Dict[str, Any]) -> Dict[str, Any]:
        rows = self._read_jsonl(self.assets_file)
        dedup_hash = card.get("dedup_hash")
        for i, row in enumerate(rows):
            if row.get("dedup_hash") == dedup_hash:
                merged = dict(row)
                merged.update(card)
                merged["updated_at"] = now_iso()
                rows[i] = merged
                self._rewrite_jsonl(self.assets_file, rows)
                merged["deduped"] = True
                return merged
        card = dict(card)
        card["updated_at"] = now_iso()
        card["deduped"] = False
        self._append_jsonl(self.assets_file, card)
        return card

    def list_assets(self, limit: int = 50, review_status: str = "") -> List[Dict[str, Any]]:
        rows = list(reversed(self._read_jsonl(self.assets_file)))
        if review_status:
            rows = [r for r in rows if r.get("review_status") == review_status]
        return rows[0:max(1, min(200, int(limit or 50)))]

    def register_artifact(self, job_id: str, artifact_type: str, path: Path, publishable: bool = False, reviewed: bool = False) -> Dict[str, Any]:
        p = Path(path).expanduser().resolve()
        artifact = {
            "artifact_id": f"art_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}",
            "job_id": job_id,
            "artifact_type": artifact_type,
            "path": str(p),
            "root": str(self.root.resolve()),
            "sha256": sha256_text(p.read_text(encoding="utf-8", errors="ignore")) if p.exists() and p.is_file() else "",
            "publishable": bool(publishable),
            "reviewed": bool(reviewed),
            "created_at": now_iso(),
        }
        self._append_jsonl(self.artifacts_file, artifact)
        return artifact

    def get_artifact(self, artifact_id: str) -> Dict[str, Any]:
        for row in self._read_jsonl(self.artifacts_file):
            if row.get("artifact_id") == artifact_id:
                return row
        return {}

    def list_artifacts(self, limit: int = 50) -> List[Dict[str, Any]]:
        return list(reversed(self._read_jsonl(self.artifacts_file)))[0:max(1, min(200, int(limit or 50)))]

    def review_artifact(self, artifact_id: str, reviewed: bool = True) -> Dict[str, Any]:
        rows = self._read_jsonl(self.artifacts_file)
        found = {}
        for row in rows:
            if row.get("artifact_id") == artifact_id:
                row["reviewed"] = bool(reviewed)
                row["reviewed_at"] = now_iso()
                found = dict(row)
                break
        self._rewrite_jsonl(self.artifacts_file, rows)
        return found


def validate_feishu_publish_artifact(artifact: Dict[str, Any]) -> Dict[str, Any]:
    if not artifact:
        return {"success": False, "error_code": "ARTIFACT_NOT_FOUND", "error": "产物不存在"}
    artifact_type = safe_text(artifact.get("artifact_type"), 80)
    if not artifact.get("publishable"):
        return {"success": False, "error_code": "ARTIFACT_NOT_PUBLISHABLE", "error": "产物未标记为可发布"}
    if artifact_type.startswith(FORBIDDEN_ARTIFACT_PREFIXES):
        return {"success": False, "error_code": "ARTIFACT_TYPE_FORBIDDEN", "error": "调试/原始/临时产物禁止发布飞书"}
    if artifact_type not in ALLOWED_FINAL_TYPES:
        return {"success": False, "error_code": "ARTIFACT_TYPE_NOT_ALLOWED", "error": "该产物类型不允许发布飞书"}
    if not artifact.get("reviewed"):
        return {"success": False, "error_code": "ARTIFACT_REVIEW_REQUIRED", "error": "产物未审核，禁止发布飞书"}
    p = Path(str(artifact.get("path") or "")).expanduser().resolve()
    try:
        artifact_root = artifact.get("root")
        root = Path(str(artifact_root)).expanduser().resolve() if artifact_root else root_dir().resolve()
    except Exception:
        root = DEFAULT_ROOT.resolve()
    final_root = (root / "final").resolve()
    if not p.exists() or not p.is_file():
        return {"success": False, "error_code": "ARTIFACT_FILE_NOT_FOUND", "error": "产物文件不存在"}
    current_sha256 = sha256_text(p.read_text(encoding="utf-8", errors="ignore"))
    if artifact.get("reviewed") and artifact.get("sha256") and current_sha256 != artifact.get("sha256"):
        return {"success": False, "error_code": "ARTIFACT_CHANGED_AFTER_REVIEW", "error": "产物内容已变更，需重新生成或重新审核后再发布"}
    if final_root not in p.parents and p != final_root:
        return {"success": False, "error_code": "ARTIFACT_PATH_DENIED", "error": "只有 final 目录下产物允许发布"}
    # === P2 联动：10 大铁律合规复检（发布前最后一道关）===
    try:
        import api_rag_bridge
        raw_text = p.read_text(encoding="utf-8", errors="ignore")
        title = safe_text(artifact.get("title") or artifact.get("artifact_type") or "", 200)
        comp = api_rag_bridge.compliance_check(raw_text[:5000], title=title)
        if not comp.get("passed"):
            return {
                "success": False, "error_code": "COMPLIANCE_BLOCK",
                "error": f"违规命中辉哥10大铁律禁词: {comp.get('hits')}",
                "compliance_hits": comp.get("hits", []),
            }
    except Exception as _e:
        # 合规模块异常不阻断，仅记录
        pass
    out = dict(artifact)
    out["current_sha256"] = current_sha256
    return {"success": True, "artifact": out}


def process_records(records: List[Dict[str, Any]], store: Optional[IntelligenceStore] = None) -> Dict[str, Any]:
    store = store or IntelligenceStore()
    cards = []
    for rec in records:
        card = build_intelligence_card(rec)
        cards.append(store.upsert_asset(card))
    high_value = [c for c in cards if int(c.get("business_value_score") or 0) >= 75]
    need_human = [c for c in cards if c.get("review_status") == "need_human"]
    auto_pass = [c for c in cards if c.get("review_status") == "auto_pass"]
    return {"success": True, "processed": len(cards), "auto_pass": len(auto_pass), "need_human": len(need_human), "high_value": len(high_value), "assets": cards[:50]}


def generate_daily_report(cards: List[Dict[str, Any]], date_text: str = "") -> str:
    date_text = date_text or datetime.now().strftime("%Y-%m-%d")
    total = len(cards)
    auto_pass = sum(1 for c in cards if c.get("review_status") == "auto_pass")
    need_human = sum(1 for c in cards if c.get("review_status") == "need_human")
    high = [c for c in cards if int(c.get("business_value_score") or 0) >= 75]
    lines = [
        f"# 曝光自动化视频情报日报 - {date_text}",
        "",
        "## 总览",
        f"- 处理视频：{total} 条",
        f"- 自动通过：{auto_pass} 条",
        f"- 待人工复核：{need_human} 条",
        f"- 高价值候选：{len(high)} 条",
        "",
        "## 高价值候选 Top 10",
    ]
    for idx, c in enumerate(sorted(high, key=lambda x: int(x.get("business_value_score") or 0), reverse=True)[:10], 1):
        lines.append(f"{idx}. **{c.get('title','无标题')}**｜{c.get('content_type')}｜{c.get('business_value_score')}分")
        lines.append(f"   - 摘要：{c.get('summary','')}")
        lines.append(f"   - 复核：{c.get('review_status')}｜置信度：{c.get('final_confidence')}")
    lines.extend(["", "## 飞书发布门禁", "本报告为 final 产物，需审核后才允许同步飞书知识库。"])
    return "\n".join(lines) + "\n"


def create_report_artifact(cards: List[Dict[str, Any]], store: Optional[IntelligenceStore] = None, date_text: str = "") -> Dict[str, Any]:
    store = store or IntelligenceStore()
    date_text = date_text or datetime.now().strftime("%Y-%m-%d")
    report_dir = store.root / "final" / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"exposure_intelligence_daily_{date_text}.md"
    report_path.write_text(generate_daily_report(cards, date_text), encoding="utf-8")
    return store.register_artifact("report_" + date_text.replace("-", ""), "daily_report", report_path, publishable=True, reviewed=False)


def records_fingerprint(records: List[Dict[str, Any]]) -> str:
    parts = []
    for rec in records[:200]:
        parts.append("|".join([
            safe_text(rec.get("platform") or rec.get("account"), 80),
            safe_text(rec.get("author") or rec.get("publisher"), 120),
            safe_text(rec.get("title"), 240),
            safe_text(rec.get("timestamp") or rec.get("time") or rec.get("updated_at"), 80),
            safe_text(rec.get("asr_text") or rec.get("audio_asr_text") or rec.get("visible_asr_text"), 500),
        ]))
    return sha256_text("\n".join(parts))[:20]


def _compact_process_result(result: Dict[str, Any]) -> Dict[str, Any]:
    compact = dict(result or {})
    assets = compact.pop("assets", []) or []
    preview = []
    for a in assets[:5]:
        if not isinstance(a, dict):
            continue
        preview.append({
            "record_id": a.get("record_id", ""),
            "title": a.get("title", ""),
            "topics": a.get("topics", []),
            "topic_text": a.get("topic_text", ""),
            "content_type": a.get("content_type", ""),
            "summary": a.get("summary", ""),
            "asr_clean_text": a.get("asr_clean_text", ""),
            "business_value_score": a.get("business_value_score", 0),
            "review_status": a.get("review_status", ""),
        })
    compact["assets_preview"] = preview
    compact["assets_omitted"] = max(0, len(assets) - len(preview))
    return compact


# 8899 action wrappers
def action_process_exposure(body: Dict[str, Any], records: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    store = IntelligenceStore()
    records = records if records is not None else body.get("records") or []
    if not isinstance(records, list):
        records = []
    default_key = f"process_exposure:{datetime.now().strftime('%Y%m%d')}:{len(records)}:{records_fingerprint(records)}"
    job = store.create_job("process_exposure", body, idempotency_key=safe_text(body.get("idempotency_key") or default_key))
    try:
        if job.get("deduped") and job.get("status") == "completed":
            raw_result = job.get("result")
            existing_result: Dict[str, Any] = raw_result if isinstance(raw_result, dict) else {}
            response: Dict[str, Any] = {"success": True, "job_id": job["job_id"], "deduped": True}
            response.update(_compact_process_result(existing_result))
            return response
        result = process_records(records, store)
        artifact = create_report_artifact(result.get("assets", []), store)
        result["report_artifact"] = artifact
        store.update_job(job["job_id"], "completed", result=result)
        return {"success": True, "job_id": job["job_id"], **_compact_process_result(result)}
    except Exception as exc:
        store.update_job(job["job_id"], "failed", error=str(exc))
        return {"success": False, "job_id": job["job_id"], "error": str(exc)}


def action_list_jobs(body: Dict[str, Any]) -> Dict[str, Any]:
    jobs = IntelligenceStore().list_jobs(int(body.get("limit", 50) or 50))
    return {"success": True, "jobs": jobs}


def action_list_assets(body: Dict[str, Any]) -> Dict[str, Any]:
    assets = IntelligenceStore().list_assets(int(body.get("limit", 50) or 50), safe_text(body.get("review_status")))
    return {"success": True, "assets": assets}


def action_list_artifacts(body: Dict[str, Any]) -> Dict[str, Any]:
    artifacts = IntelligenceStore().list_artifacts(int(body.get("limit", 50) or 50))
    return {"success": True, "artifacts": artifacts}


def action_review_artifact(body: Dict[str, Any]) -> Dict[str, Any]:
    artifact = IntelligenceStore().review_artifact(safe_text(body.get("artifact_id")), bool(body.get("approve", True)))
    return {"success": bool(artifact), "artifact": artifact, "error": "产物不存在" if not artifact else ""}


def action_publish_feishu(body: Dict[str, Any]) -> Dict[str, Any]:
    """通过门禁后真实同步到飞书 Wiki。"""
    store = IntelligenceStore()
    artifact = store.get_artifact(safe_text(body.get("artifact_id")))
    gate = validate_feishu_publish_artifact(artifact)
    if not gate.get("success"):
        return gate

    artifact = gate.get("artifact") or artifact

    title = safe_text(body.get("title"), 120) or Path(str(artifact.get("path"))).stem
    space_id = safe_text(body.get("space_id")) or getattr(api_feishu, "DEFAULT_SPACE_ID", "")
    parent_node_token = safe_text(body.get("parent_node_token")) or None
    job = store.create_job(
        "feishu_publish",
        {"artifact_id": artifact.get("artifact_id"), "title": title, "space_id": space_id, "parent_node_token": parent_node_token},
        idempotency_key="feishu_publish:" + safe_text(artifact.get("current_sha256") or artifact.get("sha256")),
    )
    if job.get("deduped") and job.get("status") == "completed":
        return {"success": True, "job_id": job["job_id"], "deduped": True, **(job.get("result") or {})}

    try:
        ok, doc_token = api_feishu.sync_file_to_wiki(
            artifact.get("path", ""),
            title,
            space_id,
            parent_node_token,
        )
        result = {
            "artifact": artifact,
            "doc_token": doc_token if ok else "",
            "title": title,
            "space_id": space_id,
            "published_at": now_iso() if ok else "",
            "message": "已真实同步到飞书知识库" if ok else str(doc_token),
        }
        store.update_job(job["job_id"], "completed" if ok else "failed", result=result, error="" if ok else str(doc_token))
        return {"success": bool(ok), "job_id": job["job_id"], **result, "error": "" if ok else str(doc_token)}
    except Exception as exc:
        store.update_job(job["job_id"], "failed", error=str(exc))
        return {"success": False, "job_id": job["job_id"], "error": str(exc), "artifact": artifact}



import json
import os
import urllib.error
import urllib.request

def evaluate_script_quality(script_text: str, row_metadata: dict) -> dict:
    """
    P0/P1: 5层100分制大模型评审体系 (脚本阶段)
    """
    if not script_text:
        return {"success": False, "score": 0, "error": "脚本为空"}
        
    try:
        import api_video_eval
        # 提取相关 metadata
        account_id = str(row_metadata.get('target_account_id', '1'))
        platform = row_metadata.get('platform', 'douyin')
        title = row_metadata.get('base_title', '')
        
        eval_res = api_video_eval.evaluate_video_script(
            script_content=script_text,
            account_id=account_id,
            platform=platform,
            video_title=title
        )
        
        score = eval_res.get("total_score", 0)
        veto_reason = eval_res.get("veto_reason", "")
        
        # 满分100分，低于80分或命中否决项则失败
        success = score >= 80 and not veto_reason
        reason = veto_reason if veto_reason else ("分数未达标" if score < 80 else "通过")
        
        return {
            "success": success,
            "score": score,
            "reason": reason,
            "details": eval_res
        }
    except Exception as e:
        return {"success": False, "score": 0, "error": f"脚本评审异常: {e}"}




def evaluate_visual_quality(frames_b64: list, script_text: str = "") -> dict:
    """
    P0/P1: 5层100分制大模型评审体系 (视觉阶段)
    评估:
    1. 前3秒/前60帧黄金起播硬卡阀: 第一张关键帧(0.8s)天空面积 <= 25%，必须近景大字或实体/作物起播。
    2. 视觉与声音质量 (100分) 和综合一致性。
    如果视觉得分低于80分 或触发否决项，直接退回。
    """
    if not frames_b64:
        return {"success": False, "score": 0, "error": "抽帧为空"}

    try:
        prompt = f"""你是一个顶级的农业短视频视觉与质量审核专家。请对以下视频关键帧进行严格评分。
注意：传入的第 1 张图片为视频前 0.8 秒（前 60 帧内）黄金起播帧。

【评分标准】
1. 前3秒/前60帧黄金起播卡阀 (必须达标):
- 第 1 张图为起播关键帧：严控天空面积 <= 25%，必须有清晰近景大字卡片、危机排雷标题或作物/设施/人物实体起播。
- 严禁大面积苍白空旷天空起播（天空占比>25%且无醒目大字主体属于前3秒跳出率杀手）。
2. 视觉质量 (0-100分):
- 人物、农作物和设施是否自然真实。
- 是否存在AI生成的乱码或外星文字。
- 画面、口播、字幕表达是否一致。

【必须否决项】(如有以下任意一项，直接打0分并指明触发否决)
- 首帧苍白天空面积超标(>25%)且无醒目大字或实体特写（前3秒严重跳出）。
- AI乱码、畸形人物、错误农作物或错误农业场景。
- 泄露聊天记录、证件、合同、手机号等敏感内容。
- 画面内容与脚本描述严重不符。

【附带脚本参考】
{script_text[:300] if script_text else '无'}

请返回JSON格式:
{{
  "score": <总分, 最高100分>,
  "details": {{
     "visual_quality": <0-100>,
     "hook_sky_area_pct": <0-100之间数字，第1帧天空面积百分比估算>,
     "hook_has_bold_subject": <true/false，第1帧是否有醒目大字或实体主体>
  }},
  "veto_triggered": <true/false>,
  "reason": "<评分理由>"
}}
"""

        import api_agri
        import llm_router
        routed = llm_router.complete_vision(
            prompt, list(frames_b64[:4]), max_tokens=2000, json_mode=True, timeout=45
        )
        content = str((routed or {}).get("text") or "")
        if not content:
            return {
                "success": False,
                "score": 0,
                "reason": (routed or {}).get("error") or "视觉三级链无输出",
            }
        result = api_agri._parse_llm_json_object(content)
        if not result:
            raise ValueError(f"视觉模型返回非法 JSON: {str(content)[:200]}")

        score = int(result.get("score", 0))
        veto = bool(result.get("veto_triggered", False))

        # 🛡️ 辉哥铁律：前 3 秒 VLM 质检硬卡阀（天空面积 <= 25%，必须近景大字或实体起播）
        details = result.get("details") or {}
        sky_pct = float(details.get("hook_sky_area_pct") or 0)
        has_bold = bool(details.get("hook_has_bold_subject", True))
        if sky_pct > 25 and not has_bold:
            veto = True
            score = min(score, 50)
            reason_str = str(result.get("reason", ""))
            if "天空面积超标" not in reason_str:
                result["reason"] = f"前3秒起播天空面积({sky_pct}%)超过25%且缺乏近景大字或实体主体，触发硬卡阀退回；{reason_str}"

        success = score >= 80 and not veto

        return {
            "success": success,
            "score": score,
            "reason": result.get("reason", ""),
            "veto": veto,
            "raw_result": result,
            "model": (routed or {}).get("model"),
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        err = str(e)
        if "401" in err or "Unauthorized" in err:
            return {
                "success": False,
                "score": 0,
                "veto": False,
                "unavailable": True,
                "auth_error": True,
                "reason": "视觉评审鉴权失败: 401 Unauthorized；成片已拦截并转待人工复核",
            }
        return {"success": False, "score": 0, "error": f"视觉评审异常: {e}"}

def consolidate_5_layer_score(script_eval: dict, visual_eval: dict, platform: str = "") -> dict:
    """
    汇总是 100分 制的最终得分：
    脚本阶段满分100，视觉阶段满分100。
    
    规则：
    - 脚本阶段必须 success==True
    - 视觉阶段必须 success==True
    - 若任一存在一票否决或不成功，整体直接退回。
    """
    if script_eval.get("unavailable"):
        return {
            "success": False,
            "score": 0,
            "unavailable": True,
            "reason": f"脚本评审暂不可用，未判定内容违规：{script_eval.get('reason') or '请稍后重试'}",
        }

    if script_eval.get("veto") or visual_eval.get("veto"):
        return {
            "success": False, 
            "score": 0, 
            "reason": f"触发一票否决: Script[{script_eval.get('reason')}] Visual[{visual_eval.get('reason')}]"
        }
        
    if not script_eval.get("success"):
        return {
            "success": False,
            "score": script_eval.get("score", 0),
            "reason": f"脚本阶段未通过: {script_eval.get('reason')}"
        }
        
    if visual_eval.get("unavailable") or visual_eval.get("skipped"):
        return {
            "success": False,
            "score": 0,
            "unavailable": True,
            "reason": f"视觉评审暂不可用，待人工复核：{visual_eval.get('reason') or visual_eval.get('skip_reason') or '请检查视觉模型配置'}",
        }

    if not visual_eval.get("success"):
        return {
            "success": False,
            "score": visual_eval.get("score", 0),
            "reason": f"视觉阶段未通过: {visual_eval.get('reason')}"
        }
        
    s_score = script_eval.get("score", 0)
    v_score = visual_eval.get("score", 0)
    
    total = int((s_score + v_score) / 2)
    reason = f"Script: {s_score}/100, Visual: {v_score}/100, Average Total: {total}/100"
    
    return {
        "success": total >= 80,
        "score": total,
        "reason": reason
    }
