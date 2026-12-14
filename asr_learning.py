"""
ASR / 日更 自主进化 · 学习闭环
- reject 落 rejects.jsonl：违规文案 + issues + evidence（负面案例）
- pass   落 passes.jsonl：高分文案（正面模仿池）
- repairs.jsonl：3 轮自愈轨迹（哪一轮修好、仍失败）
- lessons.md：LLM 从 rejects 蒸馏的避雷通则，注入下一次生成/改写

被 api_agri.verify_asr_scripts / generate_asr_pipeline_prompts /
    api_daily_ops 文案生成与 3 轮自愈 调用。

原则：视频/口播产出越多 → 反面池+正面池越厚 → lessons 越准 → 文案越高质。
"""
import json
import time
from pathlib import Path
from typing import List, Dict, Any, Optional

# 统一 ASR 分类入口（8899 工作台落学习样本时同步打标）
try:
    import sys as _sys
    _CSMVP_ROOT = str(Path(__file__).resolve().parents[1])  # csMVP/
    if _CSMVP_ROOT not in _sys.path:
        _sys.path.insert(0, _CSMVP_ROOT)
    from asr_corpus.classifier import classify as _classify_asr  # type: ignore
except Exception:
    _classify_asr = None  # type: ignore


def _quick_classify(title: str, asr_text: str, author: str = "") -> Dict[str, Any]:
    """asr_learning 侧的轻量分类：只补主字段，永不抛异常。"""
    if _classify_asr is None:
        return {}
    try:
        r = _classify_asr(author or "", title or "", asr_text or "")
        return {
            "primary_category": r.get("primary_category", ""),
            "legacy_label": r.get("legacy_label", ""),
            "crop": r.get("crop", ""),
            "region": r.get("region", ""),
            "topic": r.get("topic", ""),
        }
    except Exception:
        return {}

BASE = Path(__file__).parent / "data" / "asr_learning"
BASE.mkdir(parents=True, exist_ok=True)
REJECTS_PATH = BASE / "rejects.jsonl"
PASSES_PATH = BASE / "passes.jsonl"
REPAIRS_PATH = BASE / "repairs.jsonl"
LESSONS_PATH = BASE / "lessons.md"
STATS_PATH = BASE / "stats.json"

MAX_REJECTS_INJECT = 8   # prompt 里最多注入负面示例
MAX_PASS_INJECT = 4      # 最多注入正面模仿
LESSONS_TRIGGER_EVERY = 3  # 每累积 3 条新 reject 触发 lessons 重炼（更勤）
PASS_SCORE_THRESHOLD = 80  # ≥80 记入正面池（原 85，便于积累好样本）


def _append_jsonl(path: Path, item: Dict[str, Any]) -> None:
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"[asr_learning] append 失败 {path.name}: {e}")


def _read_jsonl(path: Path, tail: int = 200) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    try:
        lines = path.read_text(encoding="utf-8").strip().splitlines()
        items = []
        for line in lines[-tail:]:
            try:
                items.append(json.loads(line))
            except Exception:
                continue
        return items
    except Exception:
        return []


def _load_stats() -> Dict[str, Any]:
    default = {
        "total_rejects": 0,
        "total_passes": 0,
        "total_repairs": 0,
        "repairs_rescued": 0,
        "repairs_failed": 0,
        "rejects_since_lessons": 0,
        "last_lessons_at": 0,
        "total_verify_runs": 0,
    }
    if not STATS_PATH.exists():
        return dict(default)
    try:
        data = json.loads(STATS_PATH.read_text(encoding="utf-8"))
        for k, v in default.items():
            data.setdefault(k, v)
        return data
    except Exception:
        return dict(default)


def _save_stats(stats: Dict[str, Any]) -> None:
    try:
        STATS_PATH.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[asr_learning] save stats 失败: {e}")


def record_verification(video: Dict[str, Any], verification: Dict[str, Any],
                        source: str = "verify") -> None:
    """审证结果落库：reject 进反面池，pass(≥阈值) 进正面池。"""
    verdict = str(verification.get("verdict", "")).lower()
    ts = int(time.time())
    stats = _load_stats()
    stats["total_verify_runs"] = int(stats.get("total_verify_runs", 0)) + 1

    try:
        score = int(verification.get("score", 0) or 0)
    except Exception:
        score = 0

    if verdict == "reject":
        _cls = _quick_classify(video.get("title", ""), video.get("voiceover_text", ""), video.get("author", ""))
        _append_jsonl(REJECTS_PATH, {
            "ts": ts,
            "source": source,
            "title": video.get("title", ""),
            "voiceover_text": video.get("voiceover_text", ""),
            "issues": verification.get("issues", []),
            "evidence": verification.get("evidence", ""),
            "revised_voiceover": verification.get("revised_voiceover", ""),
            "score": score,
            **_cls,
        })
        stats["total_rejects"] = int(stats.get("total_rejects", 0)) + 1
        stats["rejects_since_lessons"] = int(stats.get("rejects_since_lessons", 0)) + 1
    elif verdict in ("pass", "warn") and score >= PASS_SCORE_THRESHOLD:
        # pass 与高分 warn 都进正面池（warn 常可发布）
        _cls = _quick_classify(video.get("title", ""), video.get("voiceover_text", ""), video.get("author", ""))
        _append_jsonl(PASSES_PATH, {
            "ts": ts,
            "source": source,
            "title": video.get("title", ""),
            "voiceover_text": video.get("voiceover_text", ""),
            "score": score,
            "verdict": verdict,
            **_cls,
        })
        stats["total_passes"] = int(stats.get("total_passes", 0)) + 1

    _save_stats(stats)


def record_repair_cycle(
    title: str,
    original_text: str,
    final_text: str,
    rounds: List[Dict[str, Any]],
    final_verdict: str,
    final_score: int = 0,
    source: str = "daily_ops",
) -> None:
    """记录 3 轮自愈轨迹：哪一轮修好、失败原因、最终稿。

    rounds: [{round, text, verdict, score, issues}, ...]
    """
    ts = int(time.time())
    final_verdict = str(final_verdict or "").lower()
    rescued = final_verdict in ("pass", "warn")
    item = {
        "ts": ts,
        "source": source,
        "title": title or "",
        "original_text": (original_text or "")[:500],
        "final_text": (final_text or "")[:500],
        "final_verdict": final_verdict,
        "final_score": int(final_score or 0),
        "rescued": rescued,
        "rounds_used": len(rounds or []),
        "rounds": rounds or [],
    }
    _append_jsonl(REPAIRS_PATH, item)
    stats = _load_stats()
    stats["total_repairs"] = int(stats.get("total_repairs", 0)) + 1
    if rescued:
        stats["repairs_rescued"] = int(stats.get("repairs_rescued", 0)) + 1
        # 自愈成功的最终稿进正面池（强化「修好什么样」）
        if (final_text or "").strip() and int(final_score or 0) >= max(70, PASS_SCORE_THRESHOLD - 10):
            _append_jsonl(PASSES_PATH, {
                "ts": ts,
                "source": f"{source}_repaired",
                "title": title or "",
                "voiceover_text": final_text,
                "score": int(final_score or 0),
                "verdict": final_verdict,
                "repaired": True,
                "rounds_used": len(rounds or []),
            })
            stats["total_passes"] = int(stats.get("total_passes", 0)) + 1
    else:
        stats["repairs_failed"] = int(stats.get("repairs_failed", 0)) + 1
        # 3 轮仍败：强化反面样本（带多轮 issues）
        all_issues = []
        for r in rounds or []:
            for iss in (r.get("issues") or []):
                if iss not in all_issues:
                    all_issues.append(iss)
        _append_jsonl(REJECTS_PATH, {
            "ts": ts,
            "source": f"{source}_repair_exhausted",
            "title": title or "",
            "voiceover_text": final_text or original_text,
            "issues": all_issues[:8],
            "evidence": "3轮自愈仍 reject",
            "revised_voiceover": "",
            "score": int(final_score or 0),
            "rounds_used": len(rounds or []),
        })
        stats["total_rejects"] = int(stats.get("total_rejects", 0)) + 1
        stats["rejects_since_lessons"] = int(stats.get("rejects_since_lessons", 0)) + 1
    _save_stats(stats)


def get_lessons() -> str:
    """返回当前避雷通则（Markdown 文本），若从未生成过则空串"""
    if LESSONS_PATH.exists():
        try:
            return LESSONS_PATH.read_text(encoding="utf-8").strip()
        except Exception:
            return ""
    return ""


def build_prompt_injection(for_rewrite: bool = False) -> str:
    """构造注入到生成 / 改写 prompt 的进化块。

    for_rewrite=True 时更强调「必须修掉历史同类错误」。
    """
    parts = []

    lessons = get_lessons()
    if lessons:
        head = (
            "【避雷通则 · 自愈改写必须全部遵守】"
            if for_rewrite else
            "【避雷通则 · 来自历史被拒案例的自主总结，本次生成必须遵守】"
        )
        parts.append(head + "\n" + lessons)

    rejects = _read_jsonl(REJECTS_PATH, tail=40)
    if rejects:
        sel = [r for r in rejects if r.get("issues")][-MAX_REJECTS_INJECT:]
        if sel:
            lines = ["【历史被拒案例 · 不要重蹈覆辙】"]
            for i, r in enumerate(sel, 1):
                issues = "；".join(r.get("issues", [])[:3])
                snippet = (r.get("voiceover_text") or "")[:80]
                lines.append(f"{i}. ❌「{snippet}」→ 问题：{issues}")
            parts.append("\n".join(lines))

    # 自愈成功样本：比普通 pass 更有价值
    repairs = _read_jsonl(REPAIRS_PATH, tail=30)
    rescued = [r for r in repairs if r.get("rescued") and r.get("final_text")][-3:]
    if rescued:
        lines = ["【自愈成功范文 · 按此标准写可过审】"]
        for i, r in enumerate(rescued, 1):
            lines.append(
                f"{i}. ✅ (r{r.get('rounds_used', '?')}轮/{r.get('final_score')}) "
                f"「{(r.get('final_text') or '')[:100]}」"
            )
        parts.append("\n".join(lines))

    passes = _read_jsonl(PASSES_PATH, tail=30)
    if passes:
        sel = passes[-MAX_PASS_INJECT:]
        if sel:
            lines = ["【历史高分范文 · 可参考风格与信息密度】"]
            for i, p in enumerate(sel, 1):
                snippet = (p.get("voiceover_text") or "")[:100]
                lines.append(f"{i}. ✅ (score {p.get('score')}) 「{snippet}」")
            parts.append("\n".join(lines))

    if not parts:
        return ""
    return "\n\n".join(parts) + "\n\n"


def _distill_lessons_with_llm(rejects: List[Dict[str, Any]], repairs: Optional[List[Dict]] = None) -> str:
    """从历史 reject + 失败自愈 中用 LLM 抽取避雷通则。"""
    try:
        from api_agri import call_llm
    except Exception:
        return ""
    if not rejects and not repairs:
        return ""
    samples = []
    for r in (rejects or [])[-25:]:
        issues = "；".join(r.get("issues", [])[:3])
        samples.append(f"- 文案:「{(r.get('voiceover_text') or '')[:100]}」问题:{issues}")
    for r in (repairs or [])[-10:]:
        if r.get("rescued"):
            continue
        last_issues = []
        for rnd in (r.get("rounds") or [])[-1:]:
            last_issues = rnd.get("issues") or []
        samples.append(
            f"- 3轮仍败:「{(r.get('final_text') or r.get('original_text') or '')[:100]}」"
            f"问题:{'；'.join(str(x) for x in last_issues[:3])}"
        )
    if not samples:
        return ""
    prompt = (
        "你是农业短视频合规负责人。下面是最近被拒/自愈失败的口播清单。"
        "请总结 6-10 条 简短、可执行的『避雷通则』，"
        "用于指导下一批文案生成与 3 轮自愈改写。\n\n"
        "【要求】\n"
        "- 每条 1 句话，不超过 36 字\n"
        "- 必须覆盖：机构称谓层级、政策试点边界、避坑类可执行性、绝对化词、剂量/数字依据\n"
        "- 具体到能落地执行\n"
        "- 用 Markdown 列表 `- ` 输出\n"
        "- 不要客套、不要解释、不要重复\n\n"
        "反面案例：\n" + "\n".join(samples)
    )
    out = call_llm(prompt, clean=True, max_tokens=900) or ""
    return out.strip()


def refresh_lessons_if_needed(force: bool = False) -> Dict[str, Any]:
    """若累积 reject 达阈值则触发 LLM 重炼 lessons.md；force=True 强制重炼。"""
    stats = _load_stats()
    rej_since = int(stats.get("rejects_since_lessons", 0))
    if not force and rej_since < LESSONS_TRIGGER_EVERY:
        return {"refreshed": False, "reason": f"未达阈值 ({rej_since}/{LESSONS_TRIGGER_EVERY})"}

    rejects = _read_jsonl(REJECTS_PATH, tail=80)
    repairs = _read_jsonl(REPAIRS_PATH, tail=40)
    if not rejects and not repairs:
        return {"refreshed": False, "reason": "无历史 reject/repair 可学"}

    new_lessons = _distill_lessons_with_llm(rejects, repairs)
    if not new_lessons:
        return {"refreshed": False, "reason": "LLM 抽取失败或空"}

    header = (
        f"# ASR/日更 避雷通则 (自主进化)\n"
        f"> 最近更新：{time.strftime('%Y-%m-%d %H:%M:%S')} · "
        f"基于 {len(rejects)} 条 reject + {len(repairs)} 条自愈轨迹\n\n"
    )
    try:
        LESSONS_PATH.write_text(header + new_lessons, encoding="utf-8")
    except Exception as e:
        return {"refreshed": False, "reason": f"写入失败: {e}"}

    stats["rejects_since_lessons"] = 0
    stats["last_lessons_at"] = int(time.time())
    _save_stats(stats)
    print(f"[asr_learning] lessons 已重炼 · rejects={len(rejects)} repairs={len(repairs)}", flush=True)
    return {"refreshed": True, "lessons": new_lessons, "reject_count": len(rejects), "repair_count": len(repairs)}


def get_evolution_status() -> Dict[str, Any]:
    """返回学习闭环状态，供前端 badge / 驾驶舱展示。"""
    stats = _load_stats()
    total_repairs = int(stats.get("total_repairs", 0) or 0)
    rescued = int(stats.get("repairs_rescued", 0) or 0)
    return {
        "total_rejects": stats.get("total_rejects", 0),
        "total_passes": stats.get("total_passes", 0),
        "total_repairs": total_repairs,
        "repairs_rescued": rescued,
        "repairs_failed": stats.get("repairs_failed", 0),
        "rescue_rate": round(rescued / total_repairs, 3) if total_repairs else 0,
        "rejects_since_lessons": stats.get("rejects_since_lessons", 0),
        "lessons_trigger_every": LESSONS_TRIGGER_EVERY,
        "last_lessons_at": stats.get("last_lessons_at", 0),
        "has_lessons": LESSONS_PATH.exists(),
        "lessons_preview": get_lessons()[:800],
        "pass_score_threshold": PASS_SCORE_THRESHOLD,
        "smarter_hint": (
            f"已学 reject {stats.get('total_rejects', 0)} · "
            f"高分范文 {stats.get('total_passes', 0)} · "
            f"自愈成功 {rescued}/{total_repairs}"
        ),
    }
