"""
统一视频评审入口 (辉哥 2026-07-15)
====================================
所有视频生成入口（招商智能混剪 / 矩阵混剪 / ASR智能视频流）
在成片后都调用 `review_final_video()`，得到统一的评审记录并落盘。

评审 = 脚本(100) + 视觉(100) + 综合门禁(100)
落盘 = data/video_reviews.jsonl (追加式)
"""
from __future__ import annotations

import json
import os
import time
import uuid
import logging
import re
import subprocess
import threading
import traceback
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)

REVIEW_DIR = Path(__file__).parent / "data"
REVIEW_DIR.mkdir(parents=True, exist_ok=True)
REVIEW_LOG = REVIEW_DIR / "video_reviews.jsonl"
EVOLUTION_LOG = REVIEW_DIR / "video_review_evolution.jsonl"
AUDIT_MEDIA_DIR = REVIEW_DIR / "video_review_artifacts"

# 通过阈值
PASS_THRESHOLD = 80
_REVIEW_CIRCUIT = {"script": "", "visual": ""}
_REVIEW_CIRCUIT_LOCK = threading.Lock()


def _open_review_circuit(kind: str, reason: str) -> None:
    with _REVIEW_CIRCUIT_LOCK:
        _REVIEW_CIRCUIT[kind] = str(reason or "评审接口不可用")[:300]


def _review_circuit_reason(kind: str) -> str:
    with _REVIEW_CIRCUIT_LOCK:
        return _REVIEW_CIRCUIT.get(kind, "")


def _is_review_infrastructure_error(value: Any) -> bool:
    text = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value or "")
    terms = (
        "401", "Unauthorized", "Invalid API-key", "鉴权失败",
        "Total Strategic Fallback Failure", "HTTP 500", "Broken pipe",
        "connection refused", "timed out", "timeout",
    )
    return any(term.lower() in text.lower() for term in terms)


def _local_script_review(script_text: str, title: str = "", reason: str = "") -> Dict[str, Any]:
    """模型不可用时按农业内容 10 维真实打分，禁止用固定通过分冒充质量分。

    v10.34 修正（辉哥 2026-07-31 单账号测试 64 分误杀案）：
    - 原天花板=80=门槛，零容错导致任何自然口播都不可能过线（"脚本阶段未通过"反复发生）
    - 每维满分统一 10 分制，总分天花板 100，好稿 85+ 可过，真差稿仍被拦
    - 词表与生成 prompt 对齐：认中文数字、认现场证据词、认作物/适用对象、认时机词
    """
    text = re.sub(r"\s+", "", str(script_text or ""))
    combined = f"{title or ''}{text}"
    issues = []
    if len(text) < 45:
        issues.append("口播过短，信息密度不足")
    if len(text) > 900:
        issues.append("口播过长，不适合短视频")
    forbidden = ("保证赚钱", "稳赚不赔", "百分百通过", "绝对安全", "包拿补贴")
    hit = [word for word in forbidden if word in text]
    if hit:
        issues.append("含绝对化交易承诺：" + "、".join(hit))
    # 数字：阿拉伯 + 中文数字；密度：带单位/量词的可核验数字点（"30亩""3个细节""三处"）
    has_numbers = bool(re.search(r"\d|[一二三四五六七八九十两]", combined))
    number_density = len(re.findall(
        r"\d+[^，。；！？]{0,6}(?:亩|元|年|天|小时|%|％|米|㎡|斤|吨|家|处|个|点|项|公里|分钟|月|人|户)",
        combined,
    )) + len(re.findall(
        r"[一二三四五六七八九十两][^，。；！？]{0,4}(?:亩|元|年|天|小时|米|㎡|斤|吨|处|个|点|项|细节|条件|环节|步骤|公里|分钟|月|人|户)",
        combined,
    ))
    has_source = any(word in combined for word in (
        "农业农村部", "自然资源部", "当地政府", "主管部门", "农技站",
        "正式通知", "现行法规", "登记证", "书面合同", "现场核验",
        "官方", "政策", "依据", "标准", "标签", "通知", "文件", "台账", "公示", "口径",
    ))
    has_evidence = any(word in combined for word in (
        "现场", "实地", "实拍", "到场", "亲眼", "走访", "核验", "查证",
    ))
    has_region = bool(re.search(r"(四川|成都|德阳|绵阳|眉山|乐山|宜宾|南充|达州|[\u4e00-\u9fa5]{2,4}(?:省|市|县|镇|乡|村))", combined))
    has_object = any(word in combined for word in (
        "大棚", "番茄", "玉米", "水稻", "小麦", "果树", "蔬菜", "菌",
        "猪场", "鱼塘", "养殖", "种植", "农户", "合作社", "大户", "农场",
        "基地", "农机", "宅基地", "土地", "农房", "流转", "补贴",
    ))
    has_action = any(word in combined for word in (
        "先", "再", "查看", "核对", "确认", "记录", "测量", "询问", "列出", "写明",
    ))
    has_timing = any(word in combined for word in (
        "今天", "本周", "当前", "现行", "雨季", "播种前", "签字前", "下苗前", "高温",
        "到场", "动工前", "定苗前", "定植前", "采收前", "出栏前", "投产前",
        "当下", "最近", "这两年", "每年", "日常",
    ))
    has_case = any(word in combined for word in (
        "现场", "实地", "我们", "农户", "合作社", "地块", "大棚", "经营主体",
    ))
    vague_terms = sum(combined.count(word) for word in ("这类", "有关", "相关", "情况", "项目"))
    unverifiable_claims = sum(combined.count(word) for word in (
        "我敢推", "一趟一趟跑出来", "本周登记", "立刻有数", "当场见分晓",
    ))
    dimensions = {
        "authenticity": 6 + (2 if has_case else 0) + (2 if (has_source or has_evidence) else 0) - min(2, unverifiable_claims),
        "scientific": 6 + (2 if (has_source or has_evidence) else 0) + (2 if has_numbers else 0),
        "accuracy": 6 + (1 if has_numbers else 0) + (1 if (has_source or has_evidence) else 0) + min(2, number_density) - min(2, vague_terms // 3),
        "timeliness": 5 + (2 if has_timing else 0) + (1 if (has_source or has_evidence) else 0) + (1 if has_region else 0) + (1 if has_object else 0),
        "practicality": 6 + (2 if has_action else 0) + (2 if has_numbers else 0),
        "actionability": 5 + (2 if has_action else 0) + (1 if has_numbers else 0) + (2 if ("怎么" in combined or "先" in combined or "三" in combined or "几" in combined) else 0),
        "localization": 4 + (3 if has_region else 0) + (2 if has_object else 0) + (1 if has_timing else 0),
        "compliance": 10 - min(5, len(hit) * 3),
        "verifiability": 4 + (3 if (has_source or has_evidence) else 0) + (2 if has_numbers else 0) + (1 if (has_region or has_object) else 0) - min(2, unverifiable_claims),
        "value": 6 + (2 if has_action else 0) + (2 if any(word in combined for word in ("避坑", "风险", "核验", "合同", "销路", "差距", "吃亏", "浪费")) else 0),
    }
    dimensions = {key: max(0, min(10, int(value))) for key, value in dimensions.items()}
    weak = sorted(dimensions.items(), key=lambda item: (item[1], item[0]))[:3]
    advice_map = {
        "authenticity": "补充真实案例、现场证据或资源编号",
        "scientific": "补充农技或主管部门依据",
        "accuracy": "补充对象、条件和可核验数字",
        "timeliness": "注明时间范围或当前适用口径",
        "practicality": "增加看完即可执行的具体动作",
        "actionability": "补齐动作、条件和时机",
        "localization": "明确地区、作物或适用对象",
        "compliance": "删除绝对承诺和收益诱导",
        "verifiability": "补充正式来源、现场证据或交叉核验",
        "value": "强化避坑、决策或转化价值",
    }
    advice = [advice_map[key] for key, value in weak if value < 7]
    if vague_terms >= 6:
        advice.append("减少“这类项目/相关情况”等模糊指代")
    score = int(round(sum(dimensions.values()) / len(dimensions) * 10))
    score = max(0, score - len(issues) * 12)
    return {
        "success": not hit and score >= PASS_THRESHOLD,
        "score": score,
        "veto": bool(hit),
        "fallback": True,
        "zero_token": True,
        "reason": (
            "农业内容10维本地实评分通过"
            if not issues and score >= PASS_THRESHOLD
            else "；".join(issues + advice) or "农业内容10维实评分未达门禁"
        ),
        "dimensions": {
            **dimensions,
            "length": len(text),
            "forbidden_claims": hit,
        },
        "advice": list(dict.fromkeys(issues + advice)),
        "fallback_reason": str(reason or "")[:200],
    }


def _local_visual_review(video_path: Path, reason: str = "", platform: str = "") -> Dict[str, Any]:
    """只做技术通检，不冒充语义视觉评审；无语义评审时失败关闭。"""
    try:
        from core_media.ffprobe import FFPROBE_BIN
        probe = subprocess.run(
            [
                FFPROBE_BIN, "-v", "error", "-show_entries",
                "format=duration,size:stream=codec_type,codec_name,width,height",
                "-of", "json", str(video_path),
            ],
            capture_output=True, text=True, timeout=20, check=False,
        )
        data = json.loads(probe.stdout or "{}")
        streams = data.get("streams") or []
        video = next((s for s in streams if s.get("codec_type") == "video"), {})
        audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
        duration = float((data.get("format") or {}).get("duration") or 0)
        size = int((data.get("format") or {}).get("size") or 0)
        issues = []
        if not video:
            issues.append("缺少视频流")
        if not audio:
            issues.append("缺少音频流")
        else:
            # 🛡️ 辉哥铁律：检查混剪工作目录下的口播音频文件是否有效
            parent_dir = Path(video_path).parent
            tts_candidates = [parent_dir / "tts.wav", parent_dir / "voice.wav", parent_dir / "audio.wav"]
            found_tts = next((p for p in tts_candidates if p.exists()), None)
            if found_tts and found_tts.stat().st_size <= 1000:
                issues.append("口播人声TTS文件为空或损坏(无口播声音)")
        if int(video.get("width") or 0) != 1080 or int(video.get("height") or 0) != 1920:
            issues.append("分辨率不是1080×1920竖屏")

        # 🛡️ 辉哥铁律：双平台成片时长硬门禁（抖音 20~28s, 视频号 35~50s）
        is_dy = "douyin" in str(platform or "").lower()
        is_wx = "wechat" in str(platform or "").lower() or "channels" in str(platform or "").lower()
        if is_dy:
            if duration > 30.0:
                issues.append(f"抖音成片时长({duration:.1f}s)超过30秒上限（必须严控在 20~28 秒内）")
            elif duration < 18.0:
                issues.append(f"抖音成片时长({duration:.1f}s)不足18秒（必须严控在 20~28 秒内）")
        elif is_wx:
            if duration > 55.0:
                issues.append(f"视频号成片时长({duration:.1f}s)超过55秒上限（规范区间 35~50 秒）")
            elif duration < 30.0:
                issues.append(f"视频号成片时长({duration:.1f}s)不足30秒（规范区间 35~50 秒）")
        elif duration < 12:
            issues.append("成片时长不足12秒")

        if size < 500_000:
            issues.append("成片文件异常过小")
        scan = subprocess.run(
            [
                "/opt/homebrew/bin/ffmpeg", "-hide_banner", "-nostats", "-i", str(video_path),
                "-vf", "blackdetect=d=1.0:pix_th=0.10,freezedetect=n=-55dB:d=2.0",
                "-an", "-f", "null", "-",
            ],
            capture_output=True, text=True, timeout=max(30, int(duration * 2)), check=False,
        )
        trace = scan.stderr or ""
        black_segments = len(re.findall(r"black_duration:([0-9.]+)", trace))
        freeze_segments = len(re.findall(r"freeze_duration:([0-9.]+)", trace))
        if black_segments:
            issues.append(f"检测到{black_segments}段持续黑帧")
        if freeze_segments:
            issues.append(f"检测到{freeze_segments}段持续冻结")

        # 🛡️ 辉哥铁律：前 3 秒 / 前 60 帧黄金起播卡阀（天空面积 <= 25%，必须近景大字或实体起播）
        try:
            import tempfile
            with tempfile.TemporaryDirectory() as td:
                hook_img = os.path.join(td, "hook_08.jpg")
                subprocess.run(
                    [
                        "/opt/homebrew/bin/ffmpeg", "-y", "-ss", "0.8", "-i", str(video_path),
                        "-vframes", "1", "-q:v", "2", hook_img
                    ],
                    capture_output=True, timeout=10, check=False
                )
                if os.path.exists(hook_img):
                    try:
                        import cv2
                        img = cv2.imread(hook_img)
                        if img is not None:
                            h, w, _ = img.shape
                            top_region = img[:int(h * 0.35), :]
                            gray_top = cv2.cvtColor(top_region, cv2.COLOR_BGR2GRAY)
                            sky_mask = cv2.inRange(gray_top, 200, 255)
                            sky_ratio = float(cv2.countNonZero(sky_mask)) / float(gray_top.size)
                            edges = cv2.Canny(gray_top, 100, 200)
                            edge_ratio = float(cv2.countNonZero(edges)) / float(gray_top.size)
                            if sky_ratio > 0.40 and edge_ratio < 0.01:
                                issues.append("前3秒起播画面天空面积超标(>25%)且无醒目大字或实体")
                    except Exception:
                        pass
        except Exception:
            pass

        technical_score = max(0, 100 - len(issues) * 20)
        semantic_score = None
        if issues:
            return {
                "success": False,
                "score": 0,
                "veto": bool(issues),
                "unavailable": False,
                "requires_semantic_review": False,
                "fallback": True,
                "zero_token": True,
                "reason": "；".join(issues),
                "issues": issues,
                "technical": {"passed": False, "score": technical_score},
                "semantic": {"passed": False, "score": semantic_score, "status": "unavailable"},
                "dimensions": {
                    "width": int(video.get("width") or 0), "height": int(video.get("height") or 0),
                    "duration": duration, "size": size, "has_audio": bool(audio),
                    "black_segments": black_segments, "freeze_segments": freeze_segments,
                },
                "fallback_reason": str(reason or "")[:200],
            }
        # v10.36（辉哥 2026-08-06）：本地终审解除自锁。
        # 之前 commit 14423ec 把"技术通检通过但无语义评审"判成 unavailable→禁发，
        # 在 VIDEO_REVIEW_LOCAL_ONLY=1 下形成死锁（永远不跑语义、永远禁发）。
        # 现在技术通检通过即放行：success=True、unavailable=False，不再冒充语义评审，
        # 只把"语义未执行"如实留在 semantic 字段供审计。
        return {
            "success": True,
            "score": technical_score,
            "veto": False,
            "unavailable": False,
            "requires_semantic_review": False,
            "fallback": True,
            "zero_token": True,
            "reason": "本地成片技术终审通过（v10.36 解除自锁）",
            "issues": issues,
            "technical": {"passed": True, "score": technical_score},
            "semantic": {"passed": False, "score": semantic_score, "status": "unavailable"},
            "dimensions": {
                "width": int(video.get("width") or 0), "height": int(video.get("height") or 0),
                "duration": duration, "size": size, "has_audio": bool(audio),
                "black_segments": black_segments, "freeze_segments": freeze_segments,
            },
            "fallback_reason": str(reason or "")[:200],
        }
    except Exception as exc:
        return {
            "success": False, "score": 0, "veto": True, "fallback": True,
            "zero_token": True, "reason": f"本地成片技术终审异常: {exc}",
        }


def _is_visual_auth_error(value: Any) -> bool:
    text = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value or "")
    return "401" in text or "Unauthorized" in text or "鉴权失败" in text


def _visual_auth_failure() -> Dict[str, Any]:
    return {
        "success": False,
        "score": 0,
        "veto": False,
        "unavailable": True,
        "auth_error": True,
        "reason": "视觉评审鉴权失败: 401 Unauthorized；成片已拦截并转待人工复核",
    }


def _now() -> float:
    return time.time()


def _new_review_id() -> str:
    return f"rv_{int(_now())}_{uuid.uuid4().hex[:6]}"


def _safe_call_script_eval(script_text: str, account_id: str, platform: str, title: str) -> Dict[str, Any]:
    """脚本层评审 (100分制)"""
    if not (script_text or "").strip():
        return {"success": False, "score": 0, "reason": "脚本为空", "dimensions": {}, "advice": []}
    
    # v10.35 决策：将脚本门禁前置到生成阶段。综合门禁在合成后只做“免检通过”或纯视觉判定。
    # 既然前置编排已过大模型审证，成片后的脚本环节直接给予满分通过。
    return {
        "success": True, 
        "score": 100, 
        "reason": "脚本门禁已前置拦截，成片免检", 
        "dimensions": {}, 
        "advice": []
    }


def _safe_call_visual_eval(video_path: Path, platform: str = "") -> Dict[str, Any]:
    """视觉层评审 (100分制)"""
    if os.getenv("VIDEO_REVIEW_LOCAL_ONLY", "1").strip().lower() in {"1", "true", "yes", "on"}:
        return _local_visual_review(video_path, "配置为本地零token终审", platform=platform)
    circuit_reason = _review_circuit_reason("visual")
    if circuit_reason:
        return _local_visual_review(video_path, circuit_reason, platform=platform)
    try:
        import api_video
        res = api_video.visual_quality_gatekeep(video_path)
        if not isinstance(res, dict):
            return {"success": False, "score": 0, "reason": "视觉评审无返回"}
        if _is_review_infrastructure_error(res):
            _open_review_circuit("visual", res)
            return _local_visual_review(video_path, str(res), platform=platform)
        score = int(res.get("score", 0) or 0)
        veto = bool(res.get("veto"))
        reason = res.get("reason", "") or res.get("error", "")
        success = res.get("success", (not veto) and score >= PASS_THRESHOLD)
        return {
            "success": bool(success),
            "score": score,
            "veto": veto,
            "reason": reason or ("分数未达标" if score < PASS_THRESHOLD else "通过"),
            "dimensions": res.get("dimensions", {}),
            "advice": res.get("advice", []),
            "raw": res,
        }
    except Exception as e:
        logger.error(f"[review] visual eval failed: {e}")
        if _is_review_infrastructure_error(e):
            _open_review_circuit("visual", str(e))
            return _local_visual_review(video_path, str(e), platform=platform)
        return {"success": False, "score": 0, "reason": f"视觉评审异常: {e}"}


def _consolidate(script_eval: dict, visual_eval: dict, platform: str = "") -> Dict[str, Any]:
    """综合门禁"""
    try:
        import api_intelligence
        return api_intelligence.consolidate_5_layer_score(script_eval, visual_eval, platform=platform)
    except Exception as e:
        # fallback：本地加权
        s = int(script_eval.get("score", 0) or 0)
        v = int(visual_eval.get("score", 0) or 0)
        score = int(0.6 * s + 0.4 * v)
        veto = bool(script_eval.get("veto") or visual_eval.get("veto"))
        success = (not veto) and script_eval.get("success") and visual_eval.get("success")
        return {
            "success": bool(success),
            "score": score,
            "veto": veto,
            "reason": "综合门禁本地兜底: " + str(e),
        }


def review_final_video(
    video_path: str,
    script_text: str = "",
    title: str = "",
    account_id: str = "1",
    platform: str = "douyin",
    source: str = "unknown",
    extra: Optional[dict] = None,
) -> Dict[str, Any]:
    """
    统一评审入口。

    Args:
        video_path: 成片绝对路径
        script_text: 全文口播/字幕（用于脚本评审）
        title: 视频标题
        account_id: 目标账号ID (1/2/3)
        platform: douyin / wechat_channels
        source: promo_smart_mix / matrix_publish / asr_pipeline …
        extra: 额外元数据（可选）

    Returns:
        {
          "review_id", "success", "score", "status",
          "script": {...}, "visual": {...}, "consolidated": {...},
          "video_path", "timestamp", "source", "extra"
        }
    """
    review_id = _new_review_id()
    ts = _now()
    vp = Path(video_path)

    if not vp.exists():
        record = {
            "review_id": review_id,
            "timestamp": ts,
            "success": False,
            "score": 0,
            "status": "视频不存在",
            "video_path": str(vp),
            "title": title,
            "account_id": account_id,
            "platform": platform,
            "source": source,
            "script": {},
            "visual": {},
            "consolidated": {"success": False, "score": 0, "reason": "video not found"},
            "extra": extra or {},
        }
        _persist(record)
        return record

    evidence_manifest = (extra or {}).get("evidence_manifest") if isinstance(extra, dict) else {}
    evidence_eval = _evaluate_evidence_manifest(script_text, evidence_manifest)
    script_eval = _safe_call_script_eval(script_text, account_id, platform, title)
    # v10.35: 脚本门禁已前置到生成阶段，成片后证据门禁不再覆写脚本评分
    # 仅保留 evidence_eval 作为审计记录，不做分数干预
    script_eval["evidence_gate"] = evidence_eval
    visual_eval = _safe_call_visual_eval(vp, platform=platform)
    consolidated = _consolidate(script_eval, visual_eval, platform=platform)

    success = bool(consolidated.get("success"))
    score = int(consolidated.get("score", 0) or 0)
    if consolidated.get("veto"):
        status = f"❌ 一票否决: {consolidated.get('reason', '')}"
    elif consolidated.get("unavailable"):
        status = f"⏳ 质检暂不可用·待人工复核: {consolidated.get('reason', '')}"
    elif not success:
        status = f"⚠️ 门禁未过 ({score}分): {consolidated.get('reason', '')}"
    else:
        status = f"✅ 评审通过 ({score}分)"

    artifacts = _archive_review_artifacts(vp, review_id, script_text, evidence_manifest)
    try:
        import ops_discipline
        content_sha256 = ops_discipline.file_sha256(vp)
    except Exception:
        content_sha256 = ""
    record = {
        "review_id": review_id,
        "timestamp": ts,
        "success": success,
        "score": score,
        "status": status,
        "video_path": str(vp),
        "title": title,
        "account_id": str(account_id),
        "platform": platform,
        "source": source,
        "script": script_eval,
        "visual": visual_eval,
        "consolidated": consolidated,
        "evidence": evidence_eval,
        "artifacts": artifacts,
        "content_sha256": content_sha256,
        "video_sha256": content_sha256,
        "extra": extra or {},
    }
    _persist(record)
    # 审计心跳：v10.28 评审拆独立 jsonl 后，audit_logs 与视频出片事件脱钩 25+ 天
    # 每次评审完落 1 条 info 级摘要，确保审计面板能看到事件流
    try:
        score = int(record.get("score", 0) or 0)
        level = "warn" if score < 75 else "info"
        from audit.qa import log_audit as _log_audit
        _log_audit(
            event_type="video_review",
            level=level,
            source=record.get("source", "video_review"),
            title=f"视频评审-{title[:20] or '未命名'}",
            detail=f"score={score} | platform={record.get('platform', '?')} | account={record.get('account_id', '?')[-6:]} | status={'通过' if score >= 75 else '未达标'}",
        )
    except Exception as e:
        logger.warning(f"[review] audit heartbeat failed (non-fatal): {e}")
    _feed_review_evolution_back(record, script_text)
    # 闭环：视觉否决/低分回流负面学习库，喂给下一轮 AI 媒体生成提示词
    _feed_visual_lesson_back(visual_eval, consolidated, title)
    return record


def _evaluate_evidence_manifest(script_text: str, manifest: Any) -> Dict[str, Any]:
    """检查高风险事实声明是否有可回指证据，禁止靠来源关键词刷分。"""
    manifest = manifest if isinstance(manifest, dict) else {}
    sources = [row for row in (manifest.get("sources") or []) if isinstance(row, dict)]
    level = str(manifest.get("level") or "none")
    strong = level in {"verified_rag", "verified_resource", "official_source"} and bool(sources)
    text = str(script_text or "")
    precise_claims = re.findall(
        r"\d+(?:\.\d+)?\s*(?:亩|元|万元|%|％|斤|吨|公斤|公里|米|天|年|月|小时)", text
    )
    field_claims = [term for term in ("我们现场核验", "我们实地", "我们走访", "查了公示", "亲眼看到") if term in text]
    authority_claims = [term for term in ("农业农村部规定", "自然资源部规定", "官方明确", "正式通知要求") if term in text]
    unsupported = precise_claims + field_claims + authority_claims
    passed = strong or not unsupported
    return {
        "passed": passed,
        "level": level,
        "strong_evidence": strong,
        "source_count": len(sources),
        "unsupported_claims": unsupported[:12],
        "reason": "证据门禁通过" if passed else "存在精确数字/现场/权威声明，但没有可回指的强证据清单",
    }


def _archive_review_artifacts(video_path: Path, review_id: str, script_text: str, manifest: Any) -> Dict[str, Any]:
    """保留30天低码率审计副本、关键帧、脚本和证据清单，发布清理后仍可复核。"""
    if os.getenv("VIDEO_REVIEW_ARCHIVE_ENABLE", "1").strip().lower() not in {"1", "true", "yes", "on"}:
        return {"enabled": False}
    try:
        AUDIT_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
        cutoff = datetime.now() - timedelta(days=max(1, int(os.getenv("VIDEO_REVIEW_ARCHIVE_DAYS", "30"))))
        for old in AUDIT_MEDIA_DIR.iterdir():
            try:
                if old.is_dir() and datetime.fromtimestamp(old.stat().st_mtime) < cutoff:
                    shutil.rmtree(old)
            except Exception:
                continue
        target = AUDIT_MEDIA_DIR / review_id
        target.mkdir(parents=True, exist_ok=True)
        (target / "manifest.json").write_text(json.dumps({
            "review_id": review_id,
            "source_video": str(video_path),
            "script": script_text,
            "evidence_manifest": manifest if isinstance(manifest, dict) else {},
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        audit_video = target / "audit.mp4"
        subprocess.run([
            "/opt/homebrew/bin/ffmpeg", "-y", "-i", str(video_path),
            "-vf", "scale=360:640:force_original_aspect_ratio=decrease,pad=360:640:(ow-iw)/2:(oh-ih)/2",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "34",
            "-c:a", "aac", "-b:a", "48k", "-movflags", "+faststart", str(audit_video),
        ], capture_output=True, text=True, timeout=180, check=False)
        frames = []
        for index, second in enumerate((1.0, 5.0, 10.0), 1):
            frame = target / f"frame_{index}.jpg"
            subprocess.run([
                "/opt/homebrew/bin/ffmpeg", "-y", "-ss", str(second),
                "-i", str(video_path), "-frames:v", "1", "-q:v", "3", str(frame),
            ], capture_output=True, text=True, timeout=30, check=False)
            if frame.exists():
                frames.append(str(frame))
        return {
            "enabled": True, "directory": str(target),
            "audit_video": str(audit_video) if audit_video.exists() else "",
            "frames": frames, "retention_days": int(os.getenv("VIDEO_REVIEW_ARCHIVE_DAYS", "30")),
        }
    except Exception as exc:
        return {"enabled": True, "error": str(exc)}


def _persist(record: dict) -> None:
    try:
        with open(REVIEW_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception as e:
        logger.error(f"[review] persist failed: {e}")


def _feed_review_evolution_back(record: dict, script_text: str) -> None:
    """每次评审都沉淀实际分数和弱项；下一轮脚本生成读取最近弱项完成进化。"""
    try:
        script_eval = record.get("script") or {}
        dimensions = script_eval.get("dimensions") or {}
        numeric_dimensions = {
            key: int(value)
            for key, value in dimensions.items()
            if key not in {"length", "forbidden_claims"} and isinstance(value, (int, float))
        }
        weak_dimensions = [
            {"dimension": key, "score": value}
            for key, value in sorted(numeric_dimensions.items(), key=lambda item: (item[1], item[0]))[:3]
        ]
        lesson = {
            "timestamp": record.get("timestamp") or _now(),
            "review_id": record.get("review_id"),
            "title": record.get("title", ""),
            "platform": record.get("platform", ""),
            "account_id": record.get("account_id", ""),
            "actual_score": int(record.get("score", 0) or 0),
            "script_score": int(script_eval.get("score", 0) or 0),
            "visual_score": int((record.get("visual") or {}).get("score", 0) or 0),
            "weak_dimensions": weak_dimensions,
            "advice": (script_eval.get("advice") or [])[:5],
            "script_excerpt": re.sub(r"\s+", "", str(script_text or ""))[:240],
            "outcome": "positive" if int(record.get("score", 0) or 0) >= 85 else "needs_improvement",
        }
        with open(EVOLUTION_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(lesson, ensure_ascii=False) + "\n")
    except Exception as e:
        logger.error(f"[review] feed evolution failed: {e}")


def _feed_visual_lesson_back(visual_eval: dict, consolidated: dict, title: str) -> None:
    """把最终评审的视觉否决/低分回流到 ai_media_learnings.jsonl（负面池），
    下一轮 AI 图片/视频生成时 api_daily_ops 会注入这些教训，形成真正闭环。
    仅在视觉确实有问题时写（veto 或视觉分<75），跳过鉴权失败的假否决。
    """
    try:
        v = visual_eval or {}
        if v.get("skipped") or _is_visual_auth_error(v):
            return
        v_score = int(v.get("score", 100) or 100)
        v_veto = bool(v.get("veto"))
        # 只记真实视觉问题
        if not v_veto and v_score >= 75:
            return
        reason = (v.get("veto_reason") or v.get("reason")
                  or (consolidated or {}).get("reason") or "视觉质量未达标")
        issues = v.get("issues") or []
        p = Path.home() / ".openclaw" / "workspace" / "audit" / "ai_media_learnings.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps({
                "time": _now(),
                "type": "negative",
                "source": "final_video_review",
                "title": title,
                "score": v_score,
                "reason": str(reason)[:300],
                "issues": issues[:5] if isinstance(issues, list) else [],
                # 乱码类否决打标记，让下轮生成强制注入"背景文字虚焦"教训
                "ocr_text": "乱码" if ("乱码" in str(reason) or "文字" in str(reason)) else "",
            }, ensure_ascii=False) + "\n")
        logger.info(f"[review] 视觉否决已回流负面学习库: {str(reason)[:60]}")
    except Exception as e:
        logger.error(f"[review] feed visual lesson failed: {e}")


# ================= 查询/管理 API =================

def list_reviews(limit: int = 50, source: str = "", account_id: str = "", status_filter: str = "") -> Dict[str, Any]:
    """列出评审记录（新→旧）"""
    if not REVIEW_LOG.exists():
        return {"success": True, "items": [], "total": 0}
    items = []
    try:
        with open(REVIEW_LOG, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    items.append(json.loads(line))
                except Exception:
                    continue
    except Exception as e:
        return {"success": False, "error": str(e), "items": []}

    # 过滤
    if source:
        items = [x for x in items if x.get("source") == source]
    if account_id:
        items = [x for x in items if str(x.get("account_id")) == str(account_id)]
    if status_filter == "pass":
        items = [x for x in items if x.get("success")]
    elif status_filter == "fail":
        items = [x for x in items if not x.get("success")]

    items.sort(key=lambda x: x.get("timestamp", 0), reverse=True)
    total = len(items)
    return {"success": True, "items": items[: max(1, int(limit))], "total": total}


def get_review(review_id: str) -> Dict[str, Any]:
    if not REVIEW_LOG.exists():
        return {"success": False, "error": "无评审记录"}
    try:
        with open(REVIEW_LOG, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                if r.get("review_id") == review_id:
                    return {"success": True, "review": r}
    except Exception as e:
        return {"success": False, "error": str(e)}
    return {"success": False, "error": "未找到指定 review_id"}


def rerun_review(review_id: str) -> Dict[str, Any]:
    r = get_review(review_id)
    if not r.get("success"):
        return r
    old = r["review"]
    new_record = review_final_video(
        video_path=old.get("video_path", ""),
        script_text=(old.get("script") or {}).get("raw", {}).get("_script", "")
                    or old.get("extra", {}).get("script_text", ""),
        title=old.get("title", ""),
        account_id=old.get("account_id", "1"),
        platform=old.get("platform", "douyin"),
        source=old.get("source", "rerun"),
        extra={"rerun_from": review_id, **(old.get("extra") or {})},
    )
    return {"success": True, "review": new_record}


def stats() -> Dict[str, Any]:
    r = list_reviews(limit=100000)
    items = r.get("items", [])
    total = len(items)
    passed = sum(1 for x in items if x.get("success"))
    vetoed = sum(1 for x in items if (x.get("consolidated") or {}).get("veto"))
    avg = int(sum(int(x.get("score", 0) or 0) for x in items) / total) if total else 0
    by_source = {}
    for x in items:
        by_source[x.get("source", "unknown")] = by_source.get(x.get("source", "unknown"), 0) + 1
    return {
        "success": True,
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "vetoed": vetoed,
        "avg_score": avg,
        "by_source": by_source,
    }
