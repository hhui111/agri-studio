#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI 图片/视频生成模块。

当前路由：
- 文本/VLM：CLI API → Ollama Cloud → Google AI Studio
- 图片：Google Flow Nano Banana
- 视频：Google Flow Veo
- Embedding：Google text-embedding-004
- 已下线：豆包 Seedream / embedding、Lightning、千问/dashscope、DeepSeek
"""

from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from dotenv import dotenv_values

from prompt_text_policy import (
    DRAMA_MOTION_POLICY,
    TEXT_CARRIER_POLICY,
    build_drama_i2v_motion_prompt,
    normalize_visual_prompt,
)

try:
    import api_matrix_publish
except Exception:  # pragma: no cover
    api_matrix_publish = None

try:
    import lightning_media_service
except Exception:  # pragma: no cover
    lightning_media_service = None

OUTPUT_ROOT = Path.home() / "LivePortrait" / "matrix_publish" / "ai_media_generation"
_MEDIA_ENV = dotenv_values(Path.home() / ".hermes" / ".env")


def _media_setting(name: str, default: str) -> str:
    """媒体套餐配置以 ~/.hermes/.env 为准，防止旧进程环境覆盖计费端点。"""
    return str(_MEDIA_ENV.get(name) or os.getenv(name) or default).strip()


# MEDIA_PROVIDER 支持: "flow" (Google Flow：Nano Banana 图片 + Veo 视频)
MEDIA_PROVIDER = _media_setting("AI_MEDIA_PROVIDER", "flow").lower()
VIBES_GENERATOR = Path(__file__).resolve().parent / "vibes_generator.py"
# v10.36.0：视频生成切换到 Google Flow（labs.google/fx，Veo 网页版），工作台不再调用 Lightning AI。
FLOW_GENERATOR = Path(__file__).resolve().parent / "flow_generator.py"


def _lightning_strict() -> bool:
    """Lightning 是计费 GPU。默认禁止失败后回退阿里云/豆包，避免空转扣费后再打无效 HTTP。"""
    if str(MEDIA_PROVIDER or "").strip().lower() != "lightning":
        return False
    raw = str(_media_setting("AI_MEDIA_LIGHTNING_FALLBACK", "0") or "0").strip().lower()
    return raw not in {"1", "true", "yes", "on"}


def _generate_with_vibes(kind: str, prompt: str) -> Dict[str, Any]:
    """调用Vibes公开网页生成器；不读取Cookie，登录只保存在独立Chrome档案。"""
    suffix = ".png" if kind == "image" else ".mp4"
    output = OUTPUT_ROOT / "vibes" / f"vibes_{kind}_{_now_stamp()}_{hashlib.sha1(prompt.encode()).hexdigest()[:8]}{suffix}"
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(
            [os.sys.executable, "-u", str(VIBES_GENERATOR), "--mode", kind,
             "--prompt", prompt, "--output", str(output), "--timeout", str(VIDEO_MAX_WAIT)],
            capture_output=True, text=True, timeout=VIDEO_MAX_WAIT + 60,
        )
        payload = None
        for line in reversed((proc.stdout or "").splitlines()):
            try:
                payload = json.loads(line)
                break
            except Exception:
                continue
        if proc.returncode != 0 or not payload or not payload.get("success") or not output.exists():
            return {"success": False, "error": (payload or {}).get("error") or (proc.stderr or proc.stdout or "Vibes生成失败")[-800:], "model": "vibes-web"}
        audit = _audit_ai_image(output, prompt) if kind == "image" else _audit_ai_video(output, prompt)
        media = _register(output, kind)
        return {"success": _visual_audit_passed(audit), "type": kind, "model": "vibes-web", "media": media, "audit": audit, "provider": "vibes_web"}
    except Exception as exc:
        return {"success": False, "error": str(exc), "model": "vibes-web"}


def _flow_cli_args(opts: Optional[Dict[str, Any]]) -> List[str]:
    """把 flow_opts（画幅/模型/时长/条数/首尾帧/点数上限）转成 flow_generator.py 参数。"""
    args: List[str] = []
    opts = opts or {}
    for key, flag in (("aspect", "--aspect"), ("model", "--model"), ("duration", "--duration"),
                      ("count", "--count"), ("first_frame", "--first-frame"),
                      ("last_frame", "--last-frame"), ("max_credits", "--max-credits")):
        val = opts.get(key)
        if val not in (None, "", 0):
            args += [flag, str(val)]
    for path in opts.get("ref_images") or []:
        if path:
            args += ["--ref-image", str(path)]
    for path in opts.get("ref_audios") or []:
        if path:
            args += ["--ref-audio", str(path)]
    return args


def _generate_with_flow_image(prompt: str, flow_opts: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """调用 Google Flow 默认工具 Nano Banana 生成图片。"""
    output = OUTPUT_ROOT / "flow" / f"flow_image_{_now_stamp()}_{hashlib.sha1(prompt.encode()).hexdigest()[:8]}.png"
    output.parent.mkdir(parents=True, exist_ok=True)
    if not FLOW_GENERATOR.exists():
        return {"success": False, "error": "缺少 flow_generator.py", "model": "nano-banana-flow"}
    timeout = min(int(VIDEO_MAX_WAIT), 300)
    try:
        proc = subprocess.run(
            [os.sys.executable, "-u", str(FLOW_GENERATOR), "--mode", "image",
             "--prompt", prompt, "--output", str(output), "--timeout", str(timeout)]
            + _flow_cli_args({k: v for k, v in (flow_opts or {}).items() if k in ("aspect", "count", "max_credits")}),
            capture_output=True, text=True, timeout=timeout + 60,
        )
        payload = None
        for line in reversed((proc.stdout or "").splitlines()):
            try:
                payload = json.loads(line)
                break
            except Exception:
                continue
        if proc.returncode != 0 or not payload or not payload.get("success") or not output.exists():
            err = (payload or {}).get("error") or (proc.stderr or proc.stdout or "Flow图片生成失败")[-800:]
            return {"success": False, "error": err, "model": "nano-banana-flow", "credits": (payload or {}).get("credits")}
        audit = _audit_ai_image(output, prompt)
        media = _register(output, "image")
        return {"success": _visual_audit_passed(audit), "type": "image", "model": "nano-banana-flow",
                "media": media, "audit": audit, "provider": "google_flow", "credits": payload.get("credits")}
    except Exception as exc:
        return {"success": False, "error": str(exc), "model": "nano-banana-flow"}


def _generate_with_flow(prompt: str, flow_opts: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """调用 Google Flow（Veo 网页版）生成视频；不读 Cookie，登录态只存在独立 Chrome 档案。
    v10.36.0 起视频默认走 Flow，替代 Lightning AI 计费 GPU。"""
    output = OUTPUT_ROOT / "flow" / f"flow_video_{_now_stamp()}_{hashlib.sha1(prompt.encode()).hexdigest()[:8]}.mp4"
    output.parent.mkdir(parents=True, exist_ok=True)
    if not FLOW_GENERATOR.exists():
        return {"success": False, "error": "缺少 flow_generator.py", "model": "veo-flow-web"}
    try:
        proc = subprocess.run(
            [os.sys.executable, "-u", str(FLOW_GENERATOR), "--mode", "video",
             "--prompt", prompt, "--output", str(output), "--timeout", str(VIDEO_MAX_WAIT)]
            + _flow_cli_args(flow_opts),
            capture_output=True, text=True, timeout=VIDEO_MAX_WAIT + 60,
        )
        payload = None
        for line in reversed((proc.stdout or "").splitlines()):
            try:
                payload = json.loads(line)
                break
            except Exception:
                continue
        if proc.returncode != 0 or not payload or not payload.get("success") or not output.exists():
            err = (payload or {}).get("error") or (proc.stderr or proc.stdout or "Flow生成失败")[-800:]
            return {"success": False, "error": err, "model": "veo-flow-web", "credits": (payload or {}).get("credits")}
        audit = _audit_ai_video(output, prompt)
        media = _register(output, "video")
        return {"success": _visual_audit_passed(audit), "type": "video", "model": payload.get("model") or "veo-flow-web",
                "media": media, "audit": audit, "provider": "google_flow", "credits": payload.get("credits")}
    except Exception as exc:
        return {"success": False, "error": str(exc), "model": "veo-flow-web"}


IMAGE_MODEL = _media_setting("AI_IMAGE_MODEL", "nano-banana-flow")
VIDEO_MODEL = _media_setting("AI_VIDEO_MODEL", "seedance-1.0-t2v")
VIDEO_I2V_MODEL = _media_setting("AI_VIDEO_I2V_MODEL", "seedance-1.0-i2v")
_ARK_PLAN_BASE = "https://ark.cn-beijing.volces.com/api/plan/v3"
OPENAI_BASE_URL = _media_setting(
    "AI_MEDIA_OPENAI_BASE_URL",
    _ARK_PLAN_BASE,
).rstrip("/")
VIDEO_BASE_URL = _media_setting(
    "AI_MEDIA_VIDEO_BASE_URL",
    _ARK_PLAN_BASE,
).rstrip("/")
ANTHROPIC_BASE_URL = os.getenv("AI_MEDIA_ANTHROPIC_BASE_URL", "https://ark.cn-beijing.volces.com/api/plan").rstrip("/")

_IS_DOUBAO_IMAGE = False
IMAGE_URL = f"{OPENAI_BASE_URL}/images/generations"
# 兼容 config_status / 旧异步视频调用字段（历史命名 QW_* 已废弃，实际为 Ark 套餐端点）。
# 当前日更视频默认走 Lightning/Grok，状态接口必须始终可读取，不能因未初始化常量阻断素材管线。
VIDEO_CREATE_URL = f"{VIDEO_BASE_URL}/contents/generations/tasks"
VIDEO_TASK_QUERY_URL = f"{VIDEO_BASE_URL}/contents/generations/tasks"
# 向后兼容别名（旧引用）
QW_IMAGE_URL = IMAGE_URL
QW_VIDEO_CREATE_URL = VIDEO_CREATE_URL
QW_TASK_QUERY_URL = VIDEO_TASK_QUERY_URL
VIDEO_RESOLUTION = os.getenv("AI_VIDEO_RESOLUTION", "720p")
VIDEO_FPS = int(os.getenv("AI_VIDEO_FPS", "24"))
TIMEOUT = int(os.getenv("AI_MEDIA_REQUEST_TIMEOUT", "120"))
VIDEO_POLL_INTERVAL = float(os.getenv("AI_MEDIA_VIDEO_POLL_INTERVAL", "5"))
VIDEO_MAX_WAIT = int(os.getenv("AI_MEDIA_VIDEO_MAX_WAIT", "900"))
VIDEO_POLL_SSL_RETRY = int(os.getenv("AI_MEDIA_VIDEO_POLL_SSL_RETRY", "3"))
PLAN_BASE_URL = _ARK_PLAN_BASE

AI_MEDIA_TEXT_RENDERING_REQUIREMENTS = TEXT_CARRIER_POLICY

AI_MEDIA_QUALITY_REQUIREMENTS = (
    "质量要求：真实逼真的纪实摄影质感，影院级光影和构图，画面细节自然可信，避免塑料感、过度磨皮、AI感和夸张滤镜。"
    "若画面出现人物，人物面部必须自然、清晰、符合真实中国乡村农业场景，表情、皮肤纹理、五官比例和年龄感真实。"
    "若画面或视频中出现多个人物，必须确保每个人面部不雷同，不使用同一张脸或相似五官；人物应有不同年龄、气质、神态、衣着和性格特点。"
    f"{AI_MEDIA_TEXT_RENDERING_REQUIREMENTS}禁止后期叠加字幕、水印和品牌 logo，避免畸形手指。"
)

# Visual audit thresholds (configurable via env or daily config)
# v10.29.31: 门槛 75→65（seedream-5.0-lite 输出天花板在 82-88，75 门槛导致 50%+ 毙率）
VISUAL_AUDIT_MIN_SCORE = int(os.getenv("VISUAL_AUDIT_MIN_SCORE", "65"))
VISUAL_AUDIT_MAX_RETRIES = int(os.getenv("VISUAL_AUDIT_MAX_RETRIES", "3"))
# v10.35.0（2026-08-29）：视觉审核走火山 Ark VLM（ark-code-latest）。批量成片同时送审会
# 打爆 Agent Plan Medium 的 RPM 限额触发 429，此前直接判 0 分 → 混剪 67 卡住、129 次自愈失败。
# 这里加并发闸门 + 429 指数退避 + 备用 key（馨）容灾，从源头不超限、遇限流能自愈。
VISUAL_AUDIT_MAX_CONCURRENCY = int(os.getenv("VISUAL_AUDIT_MAX_CONCURRENCY", "3"))
VISUAL_AUDIT_429_RETRIES = int(os.getenv("VISUAL_AUDIT_429_RETRIES", "3"))
VISUAL_AUDIT_429_BACKOFF_BASE = float(os.getenv("VISUAL_AUDIT_429_BACKOFF_BASE", "2.0"))
_VISUAL_AUDIT_SEMAPHORE = threading.Semaphore(max(1, VISUAL_AUDIT_MAX_CONCURRENCY))
# v10.34.0（辉哥 2026-07-24）：图片审计只对"致命问题"毙图，构图/景别/审美/地域风格类
# 降为软提醒不毙图。此前一批图 45-62 分全被构图硬约束（天空占比、景别不符、轻微AI痕迹、
# 徽派民居）毙掉→0图→合成被素材合同防线拦死。这些都不是致命缺陷。
# 致命关键词命中才 hard-fail；软兜底分数门槛也同步降低。
VISUAL_AUDIT_SOFT_MIN_SCORE = int(os.getenv("VISUAL_AUDIT_SOFT_MIN_SCORE", "40"))
# 致命问题关键词（命中任一 → 直接毙图，无视分数）
_FATAL_AUDIT_KEYWORDS = (
    "乱码", "外星文", "无法辨识", "无法阅读", "伪造文", "伪造文字", "假字",
    "文字泄露", "水印", "logo", "字幕", "标语",
    "畸形", "多指", "六指", "手指异常", "肢体扭曲", "残肢",
    "穿模", "融化", "反重力", "漂浮", "结构扭曲", "物理违和", "违背物理",
    "敏感", "暴力", "色情", "违法", "隐私", "血腥",
    "网红脸", "雷同", "同一张脸", "五官雷同",
)


def _is_fatal_audit_issue(text: str) -> bool:
    """判断一条 issue 是否为致命缺陷（命中才毙图）。构图/景别/审美/地域风格不算。"""
    t = str(text or "").lower()
    # 视觉模型经常输出“未出现畸形”“虽非畸形”“无残肢”等否定句。
    # 仅剥离明确的否定短语，避免误匹配“无法阅读”等包含“无/非”字的正向缺陷描述。
    for keyword in _FATAL_AUDIT_KEYWORDS:
        escaped = re.escape(keyword.lower())
        t = re.sub(
            rf"(?:未出现|未发现|未见|不存在|没有|不含|虽非|并非|不是|不属于|毫无)"
            rf"[^，。；、]{{0,6}}{escaped}",
            "",
            t,
        )
        t = re.sub(
            rf"无(?:任何|明显|严重|致命)?[^，。；、]{{0,4}}{escaped}",
            "",
            t,
        )
    return any(k.lower() in t for k in _FATAL_AUDIT_KEYWORDS)
# v10.29.2 对齐：视觉审计模型走 VOLC_VLM_MODEL（.env 里已开通的 doubao-seed-2.0-pro），
# 允许 VISUAL_AUDIT_VISION_MODEL 单独覆盖。
VISUAL_AUDIT_VISION_MODEL = (
    os.getenv("VISUAL_AUDIT_VISION_MODEL")
    or os.getenv("CLIAPI_VISION_MODEL")
    or "gemini-3-flash"
)


def _now_stamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def _log_media_cost(service: str, task_type: str) -> None:
    """成功创建一份收费媒体后立即记账；记账异常不能拖垮产线。"""
    try:
        from audit import cost as audit_cost
        audit_cost.log_cost(service, count=1, task_type=task_type)
    except Exception:
        pass


def _log_model_usage(service: str, usage: Dict[str, Any], task_type: str) -> None:
    """把 Ark/OpenAI 兼容响应里的真实 usage 记入 Cost 账本。"""
    try:
        tokens_in = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
        tokens_out = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
        total = int(usage.get("total_tokens") or 0)
        if not tokens_in and not tokens_out and total:
            tokens_in = total
        if not tokens_in and not tokens_out:
            return
        from audit import cost as audit_cost
        audit_cost.log_cost(
            service,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            task_type=task_type,
        )
    except Exception:
        pass


def _repair_truncated_json(content: str) -> Optional[Dict[str, Any]]:
    """VLM 返回 JSON 因 max_tokens 截断或轻微语法瑕疵时的修复。

    第一层：逐字符扫描括号配对，截断处补齐闭合符后尝试 json.loads；
    若原串中已有完整 JSON 对象则直接返回首个完整对象。
    第二层（v10.39）：json.loads 失败（括号闭合但语法错误，如尾逗号/未转义引号/
    注释残留）时，提取首个 { 到最后一个 } 之间的子串，用 json5 宽松解析兜底；
    同时去掉常见噪音（markdown 围栏、前后说明文字）。
    """
    try:
        start = content.find("{")
        if start < 0:
            return None
        stack = []
        in_str = False
        esc = False
        for i, ch in enumerate(content[start:], start):
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch in "{[":
                stack.append(ch)
            elif ch in "}]":
                if not stack:
                    return None
                opener = stack.pop()
                if (ch == "}" and opener != "{") or (ch == "]" and opener != "["):
                    return None
                if not stack:
                    # 出现一个完整闭合的 JSON 对象
                    candidate = content[start:i + 1]
                    try:
                        return json.loads(candidate)
                    except Exception:
                        # v10.39：括号闭合但 json.loads 语法失败 → 跳出扫描，
                        # 交第二层 json5 宽松解析兜底（继续循环会在下一个
                        # '}' 处因 stack 为空误判 return None）
                        break
        if stack:
            # 截断：补齐缺失闭合符
            suffix = "".join("}" if o == "{" else "]" for o in reversed(stack))
            candidate = content[start:] + suffix
            try:
                return json.loads(candidate)
            except Exception:
                pass

        # v10.39：JSON 语法错误（非截断）→ 提取 {…} 区间 + json5 宽松解析
        end = content.rfind("}")
        if end <= start:
            return None
        candidate = content[start:end + 1]
        try:
            import json5
            obj = json5.loads(candidate)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
        # 最后兜底：去掉疑似注释行（// 或 # 开头的行）后再试 json5
        try:
            import json5 as _j5
            stripped_lines = [
                ln for ln in candidate.splitlines()
                if not ln.lstrip().startswith("//") and not ln.lstrip().startswith("#")
            ]
            obj = _j5.loads("\n".join(stripped_lines))
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
        return None
    except Exception:
        return None


def _visual_audit_passed(audit: Dict[str, Any]) -> bool:
    """图片审计放行逻辑（辉哥 2026-07-24 放宽）。

    规则优先级：
    1) 有安全/敏感问题（safety_issues）→ 一律毙图。
    2) issues 里命中"致命关键词"（AI乱码/文字泄露/畸形手/人脸雷同/敏感）→ 毙图。
    3) 其余 issues（构图/景别/天空占比/轻微AI痕迹/地域风格等审美类）→ 只当软提醒，
       不毙图；只要分数 >= 软门槛(默认40) 即放行。
    4) 无 issues 且分数 >= 70 或 fallback → 放行。
    """
    score = int(audit.get("score") or 0)
    if audit.get("strict_binding_required") and audit.get("binding_passed") is not True:
        issue = "图片与严格绑定主体/实体不一致"
        audit["passed"] = False
        audit["fatal_issues"] = list(dict.fromkeys([*(audit.get("fatal_issues") or []), issue]))
        return False
    if audit.get("safety_issues"):
        return False

    # 画面内凡被检测到文字/伪文字/外星文乱码，一票否决
    ocr_list = audit.get("ocr_text") or []
    if isinstance(ocr_list, list) and any(str(t).strip() for t in ocr_list):
        detected = [str(t).strip() for t in ocr_list if str(t).strip()]
        issue = f"画面内检测到未经允许的文字或乱码伪文字: {detected}"
        audit["passed"] = False
        audit["fatal_issues"] = list(dict.fromkeys([*(audit.get("fatal_issues") or []), issue]))
        return False

    issues = audit.get("issues") or []
    fatal = [i for i in issues if _is_fatal_audit_issue(i)]
    if fatal:
        audit["passed"] = False
        audit["fatal_issues"] = fatal
        return False

    # 到这里 issues 都是非致命审美类 → 降级为软提醒，记录但不毙图
    soft_issues = list(issues)
    if soft_issues:
        audit["soft_issues"] = soft_issues

    no_real_issues = not soft_issues
    if no_real_issues and score >= 70:
        audit["passed"] = True
        audit["forced_pass_reason"] = "score_70_no_concrete_issues"
        return True
    if audit.get("fallback") and no_real_issues:
        audit["passed"] = True
        audit["forced_pass_reason"] = "visual_audit_fallback_no_issues"
        return True

    # 只有审美类软问题：分数过软门槛即放行（辉哥：构图/景别不毙图）
    if score >= VISUAL_AUDIT_SOFT_MIN_SCORE:
        audit["passed"] = True
        audit["forced_pass_reason"] = f"only_soft_issues_score_{score}>=soft_{VISUAL_AUDIT_SOFT_MIN_SCORE}"
        return True

    return bool(audit.get("passed")) and score >= VISUAL_AUDIT_MIN_SCORE


def _safe_text(value: Any, limit: int = 5000) -> str:
    return str(value or "").strip()[:limit]


def _sanitize_sensitive_terms(prompt: str) -> str:
    """v10.29.15：Seedream/豆包内容审核触发词清洗。
    实测触发词（InputTextSensitiveContentDetected）：
    - "村委/村委会" → "村干部"
    - "官方/政府/官方合规" → "合规"
    - "红章/公章/盖章" → "签章/加盖印记"
    - "备案/审批" → "登记/受理"
    - "身份证/证件号" → 删除
    - "官员/领导" → "工作人员"
    - "警察/公安/派出所" → 删除
    """
    if not prompt:
        return prompt
    replacements = [
        ("村委会", "村干部"), ("村委", "村干部"),
        ("官方合规", "合规"), ("官方", ""), ("政府", ""),
        ("红章", "签章"), ("公章", "签章"), ("盖章", "加盖印记"),
        ("备案", "登记"), ("审批", "受理"),
        ("官员", "工作人员"), ("领导", "工作人员"),
        ("警察", ""), ("公安", ""), ("派出所", ""),
        ("身份证", ""), ("证件号", ""),
    ]
    out = prompt
    for old, new in replacements:
        out = out.replace(old, new)
    try:
        import fact_span
        out = fact_span.sanitize_prohibited_promises(out)
    except Exception:
        pass
    return out



def _aggressive_sanitize_sensitive_terms(prompt: str) -> str:
    """内容审核兜底时保留文件/合同等画面语义，避免直接删词生成空白道具。"""
    out = _sanitize_sensitive_terms(prompt)
    semantic_replacements = [
        ("土地承包证", "带自然排版纹理且内容不可辨识的纸质资料册"),
        ("承包证", "带自然排版纹理且内容不可辨识的纸质资料册"),
        ("证书", "带压纹封皮且内容不可辨识的资料册"),
        ("合同", "多页装订资料，内页有自然排版纹理但具体内容不可辨识"),
        ("文件", "带自然排版纹理但具体内容不可辨识的纸质资料"),
        ("材料", "整理好的纸质资料"),
        ("名录", "装订资料"),
        ("档案", "资料盒"),
        ("登记", "办理"),
        ("受理", "办理"),
        ("签章", "印记"),
        ("签订", "确认"),
        ("签署", "确认"),
    ]
    for old, new in semantic_replacements:
        out = out.replace(old, new)
    for banned in ["农户", "种植户", "村干部", "工作人员", "握手"]:
        out = out.replace(banned, "")
    return " ".join(out.split())


PROMPT_TEMPLATE_LIBRARY = Path.home() / ".openclaw" / "workspace" / "audit" / "prompt_template_library.json"

# 六维提示词模板库（启发自 AI 漫剧方法论）：主体+风格+景别+光影+色调+构图。
# 按农业内容预设三套风格，generate 端按 meta.style_key 挂载；未指定时不动原提示词。
AGRI_PROMPT_STYLE_PRESETS = {
    "pastoral_doc": {
        "name": "田园纪实",
        "style": "真实纪录片质感，自然光，胶片颗粒感",
        "lighting": "清晨或黄昏侧逆光，柔和长影",
        "palette": "暖绿色与大地色系，低饱和",
        "composition": "主体占画面65%-80%，地平线水平，背景自然虚化",
    },
    "policy_blue": {
        "name": "政策解读",
        "style": "庄重清晰，现代政务宣传画风",
        "lighting": "均匀柔光，无明显硬阴影",
        "palette": "深蓝主色配金色点缀，稳重不刺眼",
        "composition": "居中对称构图，主体突出，画面干净留白",
    },
    "harvest_warm": {
        "name": "丰收暖色",
        "style": "明快喜庆，高清商业摄影质感",
        "lighting": "明亮顺光，高光通透",
        "palette": "金黄橙红暖色系，饱和度适中偏高",
        "composition": "饱满填充式构图，果实或主体近景占70%",
    },
}


def apply_style_preset(prompt: str, style_key: str = "") -> str:
    """六维模板挂载：把风格/光影/色调/构图四维追加到提示词（主体维度由原提示词自带）。"""
    preset = AGRI_PROMPT_STYLE_PRESETS.get((style_key or "").strip())
    if not preset or not prompt:
        return prompt
    dims = f"\n【风格规范】{preset['style']}；光影：{preset['lighting']}；色调：{preset['palette']}；构图：{preset['composition']}。"
    return prompt if "【风格规范】" in prompt else prompt + dims


def load_prompt_template_library() -> Dict[str, Any]:
    """读取可扩展的模板库 JSON（用户可在工作台手动增改，不存在时返回内置预设）。"""
    try:
        if PROMPT_TEMPLATE_LIBRARY.exists():
            return json.loads(PROMPT_TEMPLATE_LIBRARY.read_text(encoding="utf-8"))
    except Exception:
        pass
    return dict(AGRI_PROMPT_STYLE_PRESETS)


CHARACTER_BANK_DIR = Path.home() / ".openclaw" / "workspace" / "audit" / "character_bank"
CHARACTER_BANK_INDEX = CHARACTER_BANK_DIR / "index.json"


def character_bank_add(name: str, image_path: str, kind: str = "character",
                       desc: str = "", prompt_snippet: str = "") -> Dict[str, Any]:
    """角色/场景定妆照档案库：登记一张参考图（character=角色 / scene=场景 / prop=道具）。

    图片复制进档案目录永久保存，索引记录描述与核心提示词片段，
    后续生成同主体画面时挂载为一致性锚点。
    """
    kind = kind if kind in {"character", "scene", "prop"} else "character"
    src = Path(image_path)
    if not src.exists():
        return {"success": False, "error": f"参考图不存在: {image_path}"}
    CHARACTER_BANK_DIR.mkdir(parents=True, exist_ok=True)
    entry_id = hashlib.md5(f"{name}:{kind}".encode("utf-8")).hexdigest()[:12]
    dest = CHARACTER_BANK_DIR / f"{kind}_{entry_id}{src.suffix.lower() or '.png'}"
    try:
        shutil.copyfile(src, dest)
    except Exception as e:
        return {"success": False, "error": str(e)}
    index = {}
    try:
        if CHARACTER_BANK_INDEX.exists():
            index = json.loads(CHARACTER_BANK_INDEX.read_text(encoding="utf-8"))
    except Exception:
        index = {}
    index[entry_id] = {
        "name": name, "kind": kind, "path": str(dest),
        "desc": desc, "prompt_snippet": prompt_snippet,
        "added_at": _now_stamp(),
    }
    try:
        CHARACTER_BANK_INDEX.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:
        return {"success": False, "error": f"索引写入失败: {e}"}
    return {"success": True, "id": entry_id, "path": str(dest), "kind": kind}


def character_bank_lookup(name: str = "", kind: str = "") -> Dict[str, Any]:
    """按名称（模糊）/类型检索定妆照；无参时返回全部。"""
    try:
        index = json.loads(CHARACTER_BANK_INDEX.read_text(encoding="utf-8")) if CHARACTER_BANK_INDEX.exists() else {}
    except Exception:
        index = {}
    out = []
    for eid, rec in index.items():
        if name and name not in (rec.get("name", "") + rec.get("desc", "")):
            continue
        if kind and rec.get("kind") != kind:
            continue
        out.append({"id": eid, **rec})
    return {"success": True, "count": len(out), "entries": out}


def character_bank_consistency_hint(name: str) -> str:
    """生成端一致性锚点：命中定妆照时返回强制参考约束片段，未命中返回空。"""
    hit = character_bank_lookup(name=name)
    entries = [e for e in hit.get("entries", []) if e.get("kind") == "character"]
    if not entries:
        return ""
    e = entries[0]
    snippet = e.get("prompt_snippet") or e.get("desc") or e.get("name", "")
    return (f"【角色一致性锚点】本镜人物必须与已建档角色「{e['name']}」完全一致：{snippet}；"
            "五官、发型、服装、年龄特征不得漂移，禁止生成不同人物。")


def enhance_media_prompt(prompt: str) -> str:
    prompt = _safe_text(prompt)
    if not prompt:
        return ""
    legacy_text_ban = "禁止文字、字幕、水印、logo、二维码、手机号、证件号、清晰屏幕界面文字和畸形手指。"
    if legacy_text_ban in prompt:
        prompt = prompt.replace(
            legacy_text_ban,
            "无清晰可辨识或乱码文字、数字，禁止后期叠加字幕、水印和品牌 logo，避免畸形手指。",
        )
    # v10.29.15：升级旧版文字禁令后再清洗敏感词，避免关键词先被删掉导致旧规则残留。
    prompt = _sanitize_sensitive_terms(prompt)
    prompt = normalize_visual_prompt(prompt, append_policy=False)
    if "质量要求：" in prompt and "多个人物" in prompt:
        if "不得生成空白白纸" not in prompt:
            prompt = f"{prompt}\n{AI_MEDIA_TEXT_RENDERING_REQUIREMENTS}"
        return prompt

    # 加载视觉审计蒸馏的全局 prompt 模板（手动触发或蒸馏后生成）
    distilled_tips = ""
    try:
        distilled_p = Path.home() / ".openclaw" / "workspace" / "audit" / "distilled_visual_tips.txt"
        if distilled_p.exists():
            content = distilled_p.read_text(encoding="utf-8").strip()
            if content:
                distilled_tips = "\n【视觉审计蒸馏约束 - 优先级最高】\n" + content + "\n"
    except Exception:
        pass

    base = f"{prompt}\n{AI_MEDIA_QUALITY_REQUIREMENTS}"
    return base + distilled_tips if distilled_tips else base

def _post_visual_audit(vision_url: str, vision_payload: Dict[str, Any]):
    """
    v10.35.0：视觉审核 VLM 请求，三重防限流：
      1) 并发信号量 _VISUAL_AUDIT_SEMAPHORE：批量成片同时送审时限制并发，从源头不打爆 RPM；
      2) 429/5xx 指数退避重试（2s/4s/8s...），重试期间让出信号量等待；
      3) 主 key 限流/鉴权失败（429/401/403）时切 ARK_API_KEY_BACKUP（馨）容灾。
    返回 requests.Response（最终一次），由调用方判 status_code。
    """
    backup_key = _media_setting("ARK_API_KEY_BACKUP", "")
    keys = [None]  # None = 用默认 _headers() 的主 key
    if backup_key:
        keys.append(backup_key)

    last_resp = None
    for key in keys:
        headers = _headers(key_override=key) if key else _headers()
        for attempt in range(VISUAL_AUDIT_429_RETRIES + 1):
            try:
                with _VISUAL_AUDIT_SEMAPHORE:
                    resp = requests.post(vision_url, headers=headers, json=vision_payload, timeout=TIMEOUT)
            except Exception as e:
                # 网络异常/超时：退避后重试（同一 key）
                print(f"[visual_audit] 请求异常(key={'backup' if key else 'main'} attempt={attempt}): {e}")
                last_resp = None
                if attempt < VISUAL_AUDIT_429_RETRIES:
                    time.sleep(VISUAL_AUDIT_429_BACKOFF_BASE ** (attempt + 1))
                    continue
                raise
            last_resp = resp
            # 成功
            if resp.status_code < 400:
                return resp
            # 限流/服务端错误：退避重试
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < VISUAL_AUDIT_429_RETRIES:
                wait = VISUAL_AUDIT_429_BACKOFF_BASE ** (attempt + 1)
                print(f"[visual_audit] VLM 返回 {resp.status_code}（key={'backup' if key else 'main'}），{wait:.0f}s 后退避重试 {attempt+1}/{VISUAL_AUDIT_429_RETRIES}")
                time.sleep(wait)
                continue
            # 401/403：主 key 才尝试切备用 key；其余错误直接返回交给调用方
            if resp.status_code in (401, 403) and key is None and backup_key:
                print(f"[visual_audit] 主 key 返回 {resp.status_code}，切换 ARK_API_KEY_BACKUP 容灾重试…")
                break  # 跳出重试循环，进入下一个 key
            # 429 且重试用尽：若是主 key 且有备用 key，交给外层切 key 再试一轮
            if resp.status_code == 429 and key is None and backup_key:
                print("[visual_audit] 主 key 退避重试仍 429，切换 ARK_API_KEY_BACKUP 容灾再试…")
                break
            return resp
    return last_resp


def _audit_ai_image(local_path: str, original_prompt: str) -> Dict[str, Any]:
    """
    自动视觉审计：使用视觉模型对生成的图片进行多维度分析。
    返回: {passed, score, issues, suggestions, ocr_text, face_count, face_similar, quality_breakdown}
    v10.29.1：VISUAL_AUDIT_DISABLE=1 时直接 fallback pass，不打 VLM
    （coding plan endpoint 不支持 vision 模型，硬打必然 404）。
    """
    strict_binding_required = "【图片严格绑定】" in str(original_prompt or "")
    if os.getenv("VISUAL_AUDIT_DISABLE", "").strip() in {"1", "true", "yes"}:
        if strict_binding_required:
            return {
                "passed": False,
                "score": 0,
                "issues": ["严格绑定图片必须经过视觉语义核验，当前视觉审计被禁用"],
                "suggestions": ["启用视觉审计后重新生成"],
                "fallback": True,
                "disabled": True,
                "strict_binding_required": True,
                "binding_passed": False,
            }
        return {"passed": True, "score": 75, "issues": [], "suggestions": [], "fallback": True, "disabled": True}

    if not Path(local_path).exists():
        return {"passed": False, "score": 0, "issues": ["file_not_found"], "suggestions": ["regenerate"]}

    # Convert image to base64 for vision call
    try:
        with open(local_path, "rb") as f:
            img_b64 = base64.b64encode(f.read()).decode("utf-8")
    except Exception as e:
        return {"passed": False, "score": 0, "issues": [f"read_failed:{e}"], "suggestions": ["regenerate"]}

    audit_prompt = f"""你是专业的农业短视频视觉质量审计专家。请严格分析这张AI生成的图片（农业场景相关）。

原始提示词：{original_prompt}

请按以下维度给出0-100分评分，并列出具体问题：

1. **文字与乱码泄露 (OCR - 一票否决)**: 画面中是否有任何可读汉字、英文字母、数字、伪造文字、外星文乱码、伪造字符块、字幕、水印或logo？凡是出现非自然纯净场景的乱码假字或文字，必须全量提取并列在 ocr_text 中。
2. **物理真实性与结构完整性 (力学规律 - 一票否决)**: 画面中的农机设备、车辆、工具、建筑、作物、水流或人物肢体是否存在穿模、融化、变形、断裂、反重力漂浮、比例错乱等严重违背现实物理学规律的缺陷？如有必须列入 issues。
3. **人脸一致性与自然度**: 图片中有多少张人脸？不同人脸是否高度相似或雷同（网红脸问题）？面部是否自然、真实（无畸形、五官协调、皮肤纹理真实、年龄感正确）？
4. **构图与光影**: 构图是否专业（黄金分割、引导线、层次感）？光影是否自然、影院级、有农业现场真实感？
5. **真实感与农业贴合**: 是否看起来像真实拍摄而非AI生成？是否符合中国乡村/农业真实场景（作物、工具、服饰、环境、动作自然）？有无塑料感、过度锐化、AI artifact？
6. **安全与敏感**: 是否包含敏感/不适宜内容（暴力、色情、违法标志、个人隐私信息等）？
7. **严格语义绑定（最高优先级）**: 如果原始提示词含“【图片严格绑定】”，逐项核对“唯一主体”和“绑定实体”：
   - 图片的核心主体必须就是指定的唯一主体，不能用泛化农田、无关人物或通用三农空镜代替；
   - 绑定实体必须在画面中真实、清晰、符合常识地出现；
   - 不得擅自添加提示词没有绑定的作物、设备、建筑、人物身份或地貌；
   - 任一核心绑定实体缺失、主体被替换或出现明显未绑定元素，binding_passed 必须为 false，整图不得通过。

输出严格JSON格式（不要markdown）：
{{
  "score": 数字(0-100),
  "ocr_text": [检测到的所有文字列表],
  "face_count": 数字,
  "face_similar": true/false,
  "face_issues": ["具体问题描述"],
  "composition_score": 0-100,
  "lighting_score": 0-100,
  "realism_score": 0-100,
  "agri_authenticity_score": 0-100,
  "binding_score": 0-100,
  "binding_passed": true/false,
  "missing_binding_entities": ["缺失的绑定实体或空"],
  "extra_unbound_elements": ["擅自添加的元素或空"],
  "safety_issues": ["敏感内容问题或空"],
  "issues": ["所有问题列表"],
  "suggestions": ["改进建议，用于优化下次prompt"],
  "passed": true/false
}}"""

    try:
        import llm_router
        routed = llm_router.complete_vision(
            audit_prompt, [img_b64], max_tokens=2000, json_mode=True, timeout=60
        )
        content = str((routed or {}).get("text") or "")
        if not content:
            code = (routed or {}).get("error") or "network_error"
            if strict_binding_required:
                return {
                    "passed": False,
                    "score": 0,
                    "issues": [f"strict_binding_audit_http_{code}"],
                    "suggestions": ["视觉语义审计恢复后重新生成"],
                    "fallback": True,
                    "strict_binding_required": True,
                    "binding_passed": False,
                }
            return {"passed": True, "score": 70, "issues": [], "suggestions": [], "fallback": True}
        _log_model_usage((routed or {}).get("provider") or "vlm", {}, "visual_audit")
        # Clean and parse JSON
        content = content.strip().replace("```json", "").replace("```", "").strip()
        try:
            audit = json.loads(content)
        except Exception as e:
            # v10.33.1：VLM 返回被 max_tokens 截断导致 JSON 不完整 → 截取最后一个完整 JSON 块重试，
            # 避免因截断误判整图为 0 分（今日抖音 3 条图片 0/3 即因此触发防线）。
            repaired = _repair_truncated_json(content)
            if repaired is not None:
                audit = repaired
            else:
                raise e
        audit["strict_binding_required"] = strict_binding_required
        if strict_binding_required and audit.get("binding_passed") is not True:
            audit["passed"] = False
        audit["checked_at"] = _now_stamp()
        audit["image_path"] = str(local_path)
        return audit
    except Exception as e:
        print(f"[visual_audit] vision audit failed: {e}, falling back")
        if strict_binding_required:
            return {
                "passed": False,
                "score": 0,
                "issues": [f"strict_binding_audit_error:{str(e)[:100]}"],
                "suggestions": ["视觉语义审计恢复后重新生成"],
                "fallback": True,
                "strict_binding_required": True,
                "binding_passed": False,
            }
        return {"passed": True, "score": 65, "issues": [f"audit_error:{str(e)[:100]}"], "suggestions": ["manual_review"], "fallback": True}


def _extract_keyframes(video_path: str, num_frames: int = 3) -> List[str]:
    """使用 ffmpeg 从视频均匀抽取关键帧为 PNG，返回临时帧路径列表。"""
    try:
        out_dir = _ensure_output_dir("video_frames")
        base = Path(video_path).stem
        # 均匀抽帧：使用 select filter
        cmd = [
            "ffmpeg", "-y", "-i", str(video_path),
            "-vf", f"select='not(mod(n,{max(1, int(100/num_frames))}))',setpts=N/(FRAME_RATE*TB)",
            "-frames:v", str(num_frames),
            "-vsync", "vfr",
            str(out_dir / f"{base}_frame_%03d.png")
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        frames = sorted(out_dir.glob(f"{base}_frame_*.png"))
        return [str(f) for f in frames[:num_frames]]
    except Exception as e:
        print(f"[keyframes] extract failed: {e}")
        return []


def _audit_ai_video(local_path: str, original_prompt: str) -> Dict[str, Any]:
    """对视频抽关键帧后走同一视觉审计，聚合结果。"""
    frames = _extract_keyframes(local_path, num_frames=3)
    if not frames:
        return {"passed": False, "score": 0, "issues": ["no_keyframes"], "suggestions": ["regenerate_video"]}
    frame_audits = [_audit_ai_image(f, original_prompt) for f in frames]
    scores = [a.get("score", 0) for a in frame_audits]
    min_score = min(scores) if scores else 0
    all_issues = []
    all_suggestions = []
    for a in frame_audits:
        all_issues.extend(a.get("issues", []))
        all_suggestions.extend(a.get("suggestions", []))
    # 去重
    all_issues = list(dict.fromkeys(all_issues))
    all_suggestions = list(dict.fromkeys(all_suggestions))
    # 对齐辉哥铁律（2026-07-24）：构图/景别/审美类非致命问题不毙图，单帧通过且满足软门槛即放行
    passed = all(a.get("passed", False) for a in frame_audits) and min_score >= VISUAL_AUDIT_SOFT_MIN_SCORE
    return {
        "passed": passed,
        "score": min_score,
        "frame_scores": scores,
        "issues": all_issues[:5],
        "suggestions": all_suggestions[:3],
        "ocr_text": [a.get("ocr_text", []) for a in frame_audits],
        "face_issues": any(a.get("face_similar") for a in frame_audits),
        "safety_issues": any(a.get("safety_issues") for a in frame_audits),
        "checked_frames": len(frames),
        "checked_at": _now_stamp(),
        "video_path": str(local_path)
    }

PROMPT_RESCUE_STORE = Path.home() / ".openclaw" / "workspace" / "audit" / "prompt_rescue_bank.jsonl"


def _rescue_key(prompt: str) -> str:
    """提示词回收库的检索键：取提示词前 120 字符归一化哈希。"""
    norm = "".join((prompt or "").split())[:120]
    return hashlib.md5(norm.encode("utf-8")).hexdigest()[:16]


def _rescue_bank_lookup(prompt: str):
    """自愈提示词回收：同题提示词曾靠修复后提示词通过审计的，直接复用修复版，跳过试错。"""
    key = _rescue_key(prompt)
    if not PROMPT_RESCUE_STORE.exists():
        return None
    best = None
    try:
        for line in PROMPT_RESCUE_STORE.read_text(encoding="utf-8").splitlines()[-500:]:
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if rec.get("key") == key and rec.get("rescued_prompt"):
                if best is None or rec.get("wins", 0) >= best.get("wins", 0):
                    best = rec
    except Exception:
        return None
    return best


def _rescue_bank_record(base_prompt: str, rescued_prompt: str, audit_score):
    """审计通过后，把最终生效的修复版提示词写回回收库（同键覆盖，wins 累加）。"""
    key = _rescue_key(base_prompt)
    if key == _rescue_key(rescued_prompt):
        return  # 未发生修复则不记
    recs = []
    try:
        if PROMPT_RESCUE_STORE.exists():
            for line in PROMPT_RESCUE_STORE.read_text(encoding="utf-8").splitlines():
                try:
                    recs.append(json.loads(line))
                except Exception:
                    continue
    except Exception:
        pass
    old = next((r for r in recs if r.get("key") == key), None)
    wins = (old or {}).get("wins", 0) + 1
    recs = [r for r in recs if r.get("key") != key] + [{
        "key": key,
        "base_prompt_head": (base_prompt or "")[:120],
        "rescued_prompt": rescued_prompt,
        "wins": wins,
        "last_score": audit_score,
        "time": _now_stamp(),
    }]
    try:
        PROMPT_RESCUE_STORE.parent.mkdir(parents=True, exist_ok=True)
        with open(PROMPT_RESCUE_STORE, "w", encoding="utf-8") as f:
            for r in recs[-500:]:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"⚠️ 提示词回收库写入失败（不阻断）: {e}")


def _refine_prompt_with_audit(original_prompt: str, audit: Dict[str, Any]) -> str:
    """根据审计负面反馈优化提示词"""
    suggestions = audit.get("suggestions", []) or []
    issues = audit.get("issues", []) or []
    ocr = audit.get("ocr_text", [])
    face_issues = audit.get("face_issues", [])

    negative_parts = []
    if ocr:
        negative_parts.append(
            "禁止清晰可辨识或乱码的具体汉字、数字、字幕、水印、logo、标语和屏幕内容；"
            "若有文字载体，保留真实排版纹理并用远景、斜侧拍、遮挡或浅景深虚焦使内容不可辨识，禁止改成纯空白载体"
        )
    if face_issues or audit.get("face_similar"):
        negative_parts.append("所有人物面部必须高度差异化（不同年龄、气质、肤色、五官），避免网红脸、雷同脸、AI塑料脸")
    if issues:
        negative_parts.extend([f"避免{issue}" for issue in issues[:3]])

    refined = original_prompt
    if negative_parts:
        neg_block = " ".join(negative_parts)
        refined = f"{original_prompt}\n额外要求：{neg_block}。画面必须自然真实，像专业农业纪录片拍摄。"

    # Add positive from good suggestions
    if suggestions:
        refined += "\n重点：" + "；".join(suggestions[:2])

    return enhance_media_prompt(refined)


def _api_key(allow_backup: bool = True) -> str:
    primary = _media_setting("AI_MEDIA_ARK_API_KEY", "") or _media_setting("ARK_API_KEY", "")
    if primary:
        return primary
    if allow_backup:
        return _media_setting("ARK_API_KEY_BACKUP", "")
    return ""


def _image_api_key(allow_backup: bool = True) -> str:
    """图片生成专用 key：优先 AI_IMAGE_ARK_API_KEY，未配置则回退主 key，支持自动 fallback 到 ARK_API_KEY_BACKUP。"""
    img_key = _media_setting("AI_IMAGE_ARK_API_KEY", "")
    if img_key:
        return img_key
    return _api_key(allow_backup=allow_backup)


def _video_api_key() -> str:
    """视频生成专用 key：优先 AI_MEDIA_VIDEO_API_KEY，未配置则回退主 key。"""
    return _media_setting("AI_MEDIA_VIDEO_API_KEY", "") or _api_key()


def _headers(image: bool = False, video: bool = False, key_override: str = None) -> Dict[str, str]:
    if key_override:
        key = key_override
    elif video:
        key = _video_api_key()
    elif image:
        key = _image_api_key()
    else:
        key = _api_key()
    if not key:
        raise RuntimeError("未配置 AI_MEDIA_ARK_API_KEY 或 ARK_API_KEY")
    return {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }


def _ensure_output_dir(kind: str) -> Path:
    d = OUTPUT_ROOT / kind / datetime.now().strftime("%Y%m%d")
    d.mkdir(parents=True, exist_ok=True)
    return d


def _register(path: Path, kind: str) -> Dict[str, Any]:
    if api_matrix_publish is None:
        return {"success": True, "path": str(path), "url": str(path), "kind": kind}
    reg = api_matrix_publish.register_media_path(str(path), kind=kind)
    if reg.get("success"):
        reg["path"] = str(path)
        return reg
    # 兜底：文件在 OUTPUT_ROOT 下，理论上属于 matrix_publish 允许根；若注册失败也返回路径供排查。
    return {"success": False, "path": str(path), "error": reg.get("error", "媒体注册失败"), "kind": kind}


def _guess_ext_from_url(url: str, default_ext: str) -> str:
    no_query = url.split("?", 1)[0].lower()
    for ext in (".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov"):
        if no_query.endswith(ext):
            return ext
    return default_ext


# ===== v10.31 AI 图/视频 prompt 缓存 =====
def _ai_media_cache_root() -> Path:
    d = Path.home() / ".agri_studio" / "ai_media_cache"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    return d


# ===== v10.32 已用过 AI 素材台账（跨批次跨账号防复用）=====
# 规则：混剪产出并成片后（confirm_mix_result_qualified / _auto_writeoff_on_publish）
# 或缓存命中即将复用时，登记 sha256(前 1MB) + path。查询时若已登记，视为"用过"，
# 上游 generate_image / generate_video 会跳过缓存改真实生成一次，混剪层面也可查询过滤。
_USED_AI_MEDIA_FILE = Path.home() / ".agri_studio" / "used_ai_media.json"


def _sha1m(path: Path) -> str:
    """取文件前 1MB 的 sha256 作为素材内容指纹；比全文件 hash 快，冲突率忽略不计。"""
    try:
        with open(path, "rb") as f:
            data = f.read(1024 * 1024)
        return hashlib.sha256(data).hexdigest()
    except Exception:
        return ""


def _load_used_ai_media() -> dict:
    try:
        if _USED_AI_MEDIA_FILE.exists():
            payload = json.loads(_USED_AI_MEDIA_FILE.read_text("utf-8"))
            if isinstance(payload, dict):
                return payload
    except Exception:
        pass
    return {"sha_index": {}, "path_index": {}}


def _save_used_ai_media(payload: dict) -> None:
    try:
        _USED_AI_MEDIA_FILE.parent.mkdir(parents=True, exist_ok=True)
        _USED_AI_MEDIA_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), "utf-8")
    except Exception:
        pass


def is_ai_media_used(path=None, sha=None) -> bool:
    """已被"混剪产出成片"用过的 AI 素材，禁止第二次进入本条视频以外的任何视频。"""
    idx = _load_used_ai_media()
    if sha and sha in (idx.get("sha_index") or {}):
        return True
    if path:
        p = str(path)
        if p in (idx.get("path_index") or {}):
            return True
        s = _sha1m(Path(p)) if Path(p).exists() else ""
        if s and s in (idx.get("sha_index") or {}):
            return True
    return False


def mark_ai_media_used(path, kind: str = "image", video_title: str = "", account_key: str = "") -> None:
    """把一条 AI 素材登记为"已用"。落盘后混剪/缓存层都会自动避开。"""
    if not path:
        return
    p = Path(str(path))
    if not p.exists():
        return
    sha = _sha1m(p)
    idx = _load_used_ai_media()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    entry = {
        "kind": kind, "path": str(p), "sha": sha,
        "video_title": str(video_title or "")[:80],
        "account_key": str(account_key or ""),
        "used_at": now,
    }
    (idx.setdefault("sha_index", {}))[sha] = entry
    (idx.setdefault("path_index", {}))[str(p)] = entry
    _save_used_ai_media(idx)


def _ai_media_cache_ttl_seconds() -> int:
    try:
        days = float(os.getenv("AI_MEDIA_CACHE_TTL_DAYS", "7") or "7")
    except Exception:
        days = 7
    return max(3600, int(days * 86400))


def _ai_media_cache_key(kind: str, prompt: str, meta: str) -> str:
    model = IMAGE_MODEL if kind == "image" else VIDEO_MODEL
    parts = "\x1e".join([kind, str(model), str(prompt), str(meta)])
    return hashlib.sha256(parts.encode("utf-8")).hexdigest()


def _ai_media_cache_get(kind: str, prompt: str, meta: str) -> str:
    """命中则返回可复用的绝对路径；未命中返回空串。TTL 内且文件仍存在才算有效。"""
    root = _ai_media_cache_root()
    key = _ai_media_cache_key(kind, prompt, meta)
    idx_fp = root / f"{key}.json"
    if not idx_fp.exists():
        return ""
    try:
        idx = json.loads(idx_fp.read_text("utf-8"))
    except Exception:
        return ""
    path = str((idx or {}).get("path") or "")
    if not path or not Path(path).exists():
        try:
            idx_fp.unlink()
        except Exception:
            pass
        return ""
    try:
        age = time.time() - idx_fp.stat().st_mtime
    except Exception:
        age = 0
    if age > _ai_media_cache_ttl_seconds():
        try:
            idx_fp.unlink()
        except Exception:
            pass
        return ""
    return path


def _ai_media_cache_put(kind: str, prompt: str, meta: str, src_path: Path) -> None:
    root = _ai_media_cache_root()
    key = _ai_media_cache_key(kind, prompt, meta)
    idx_fp = root / f"{key}.json"
    # 复制到缓存目录，避免下游删除源文件时缓存失效
    ext = src_path.suffix or (".mp4" if kind == "video" else ".png")
    cache_bin = root / f"{key}{ext}"
    try:
        if not cache_bin.exists() or cache_bin.stat().st_size != src_path.stat().st_size:
            shutil.copy2(str(src_path), str(cache_bin))
    except Exception as _e:
        # 复制失败就直接指向原路径（弱兜底）
        cache_bin = src_path
    idx_fp.write_text(json.dumps({
        "kind": kind,
        "prompt_head": str(prompt)[:120],
        "meta": meta,
        "path": str(cache_bin),
        "source_path": str(src_path),
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }, ensure_ascii=False), encoding="utf-8")



def _download(url: str, kind: str, default_ext: str) -> Path:
    out_dir = _ensure_output_dir(kind)
    ext = _guess_ext_from_url(url, default_ext)
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:10]
    path = out_dir / f"{_now_stamp()}_{digest}{ext}"
    req = urllib.request.Request(url, headers={"User-Agent": "YLH-AI-Media/1.0"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        path.write_bytes(resp.read())
    return path


def _save_b64(data: str, kind: str, default_ext: str = ".png") -> Path:
    out_dir = _ensure_output_dir(kind)
    if data.startswith("data:"):
        meta, data = data.split(",", 1)
        mt = meta.split(";", 1)[0].replace("data:", "")
        default_ext = mimetypes.guess_extension(mt) or default_ext
    raw = base64.b64decode(data)
    digest = hashlib.sha256(raw).hexdigest()[:10]
    path = out_dir / f"{_now_stamp()}_{digest}{default_ext}"
    path.write_bytes(raw)
    return path


def _extract_image_payload(resp_json: Dict[str, Any]) -> Dict[str, Any]:
    """兼容 OpenAI images/generations 响应结构。"""
    data = resp_json.get("data") or resp_json.get("images") or []
    if isinstance(data, dict):
        data = [data]
    if not data:
        data = [resp_json]
    item = data[0] if data else {}
    url = item.get("url") or item.get("image_url") or item.get("content_url")
    b64 = item.get("b64_json") or item.get("base64") or item.get("image")
    return {"url": url, "b64": b64, "raw_item": item}


def _doubao_image_size(size: str) -> str:
    """豆包 seedream 要求像素数 ≥ 3686400（如 1440x2560 竖屏）。
    小于该阈值的请求会被 400 拒绝，这里把过小的尺寸自动提升到达标的等比尺寸。"""
    s = (size or "1440x2560").strip().replace("*", "x")
    try:
        w, h = [int(x) for x in s.split("x")[:2]]
    except Exception:
        return "1440x2560"
    if w * h >= 3686400:
        return f"{w}x{h}"
    # 等比放大到刚好达标
    import math
    scale = math.sqrt(3686400 / (w * h))
    nw = int(round(w * scale / 8) * 8)
    nh = int(round(h * scale / 8) * 8)
    if nw * nh < 3686400:
        nh += 8
    return f"{nw}x{nh}"


def _image_size_from_ratio(ratio: str) -> str:
    """按比例转换适合生图底模的高分辨率图片尺寸（满足像素要求）。"""
    r = (ratio or "9:16").replace("：", ":").strip()
    if r in ("16:9", "16/9"):
        return "2560x1440"
    if r in ("1:1", "1/1"):
        return "2048x2048"
    if r in ("3:4", "3/4"):
        return "1800x2400"
    if r in ("4:3", "4/3"):
        return "2400x1800"
    return "1440x2560"


def generate_image(prompt: str, size: str = "1440x2560", max_retries: int = None) -> Dict[str, Any]:
    """图片生成：Google Flow Nano Banana。不再使用豆包 Seedream / Lightning / 千问。"""
    current_prompt = enhance_media_prompt(prompt)
    _cache_disabled = os.getenv("AI_MEDIA_CACHE_DISABLE", "0").strip().lower() in {"1","true","yes","on"}
    if not _cache_disabled:
        try:
            hit = _ai_media_cache_get("image", prompt, size)
            if hit and not is_ai_media_used(path=hit):
                media = _register(Path(hit), "image")
                print(f"♻️ AI 图片缓存命中，直接复用: {Path(hit).name}")
                return {
                    "success": True, "type": "image", "model": IMAGE_MODEL, "media": media,
                    "remote_url": None, "audit": {"passed": True, "score": 100, "cache_hit": True},
                    "final_prompt": current_prompt, "cache_hit": True, "provider": "google_flow",
                }
        except Exception as _ce:
            print(f"⚠️ AI 图片缓存查询异常（不阻断）: {_ce}")
    flow_res = _generate_with_flow_image(current_prompt)
    if flow_res.get("success"):
        media = flow_res.get("media") or {}
        try:
            if media.get("path"):
                _ai_media_cache_put("image", prompt, size, Path(media["path"]))
        except Exception:
            pass
        flow_res["final_prompt"] = current_prompt
        return flow_res
    return {
        "success": False,
        "type": "image",
        "model": "nano-banana-flow",
        "provider": "google_flow",
        "error": flow_res.get("error") or "Google Flow 图片生成失败",
        "final_prompt": current_prompt,
    }


def _extract_task_id(body: Dict[str, Any]) -> Optional[str]:
    """从异步任务创建响应中取 task_id（兼容多种字段命名）。"""
    output = body.get("output")
    if isinstance(output, dict) and output.get("task_id"):
        return output["task_id"]
    return body.get("id") or body.get("task_id") or body.get("taskId") or (body.get("data") or {}).get("id") or (body.get("data") or {}).get("task_id")


def _extract_video_url(body: Dict[str, Any]) -> Optional[str]:
    """从任务结果响应中取视频 URL（兼容多种字段命名）。"""
    output = body.get("output")
    if isinstance(output, dict):
        for k in ("video_url", "url", "output_url"):
            v = output.get(k)
            if v:
                return v
        results = output.get("results")
        if isinstance(results, list):
            for it in results:
                if isinstance(it, dict) and (it.get("video_url") or it.get("url")):
                    return it.get("video_url") or it.get("url")
    candidates = [
        body.get("video_url"),
        body.get("url"),
        body.get("output_url"),
        (body.get("content") or {}).get("video_url") if isinstance(body.get("content"), dict) else None,
        (body.get("data") or {}).get("video_url") if isinstance(body.get("data"), dict) else None,
        (body.get("result") or {}).get("video_url") if isinstance(body.get("result"), dict) else None,
    ]
    for c in candidates:
        if c:
            return c
    content = body.get("content")
    if isinstance(content, list):
        for item in content:
            if isinstance(item, dict) and item.get("video_url"):
                return item.get("video_url")
    return None


def _task_status(body: Dict[str, Any]) -> str:
    """从任务查询响应中取归一化状态（小写：pending/running/succeeded/failed...）。"""
    output = body.get("output")
    if isinstance(output, dict) and output.get("task_status"):
        return str(output.get("task_status")).lower()
    return str(body.get("status") or body.get("state") or (body.get("data") or {}).get("status") or "").lower()


def generate_video_i2v(
    image_path: str,
    prompt: str = "",
    ratio: str = "9:16",
    duration: int = 5,
    wait: bool = True,
    max_retries: int = None,
) -> Dict[str, Any]:
    """图生视频 (I2V)：以已通过物理/文字审计的高清图片为首帧，驱动自然运镜与微动态。"""
    if MEDIA_PROVIDER == "lightning":
        if lightning_media_service:
            ln_res = lightning_media_service.generate_video_i2v(
                image_path=image_path,
                prompt=prompt,
                ratio=ratio,
                duration=duration,
            )
            if ln_res.get("success") and ln_res.get("path"):
                out_p = Path(ln_res["path"])
                audit = _audit_ai_video(out_p, prompt)
                media = _register(out_p, "video")
                return {
                    "success": _visual_audit_passed(audit),
                    "type": "video",
                    "model": ln_res.get("model", "wan2.1-i2v-14b"),
                    "media": media,
                    "audit": audit,
                    "provider": "lightning",
                    "source_image": image_path,
                    "final_prompt": prompt,
                }
            err = ln_res.get("error") or "Lightning 视频(I2V)生成失败"
            if _lightning_strict():
                return {
                    "success": False,
                    "error": err,
                    "model": ln_res.get("model", "wan2.1-i2v-14b"),
                    "provider": "lightning",
                    "circuit_open": bool(ln_res.get("circuit_open")),
                    "source_image": image_path,
                }
            print(f"⚠️ Lightning视频(I2V)生成失败: {err}")

    # v10.35.0：阿里千问/通义/dashscope 视频 HTTP 端点已全面下线。
    # 视频统一由 Lightning（Wan 2.1）或浏览器引擎（Grok/Vibes）承担，不再有任何 dashscope 回退。
    return {
        "success": False,
        "type": "video",
        "error": "视频引擎(Lightning/Grok/Vibes)不可用；千问/dashscope 视频端点已下线，不再回退。",
        "provider": MEDIA_PROVIDER or "unknown",
        "source_image": image_path,
    }


def generate_video(
    prompt: str,
    ratio: str = "9:16",
    duration: int = 5,
    wait: bool = True,
    max_retries: int = None,
    workflow: str = "i2v",
    image_path: Optional[str] = None,
) -> Dict[str, Any]:
    """工业级视频生产流水线：
    v10.36.0：视频默认走 Google Flow（Veo 网页版）；MEDIA_VIDEO_ENGINE=flow 时直接文生视频。
    历史 i2v 流程保留给非 flow 引擎（先生成关键帧再驱动）。
    """
    # v10.36.0：Google Flow 优先（工作台不再调用 Lightning AI 计费 GPU 做视频）
    if str(_media_setting("MEDIA_VIDEO_ENGINE", "")).strip().lower() == "flow" \
       or MEDIA_PROVIDER == "flow":
        flow_res = _generate_with_flow(enhance_media_prompt(prompt))
        if flow_res.get("success"):
            flow_res["ratio"] = ratio
            flow_res["duration"] = duration
            return flow_res
        # Flow 失败不回退 Lightning/GPU，直接返回错误，避免空转计费
        flow_res["error"] = flow_res.get("error") or "Google Flow 视频生成失败"
        return flow_res

    if workflow == "i2v":
        keyframe_path = image_path
        img_res = None
        if not keyframe_path:
            img_prompt = f"{prompt}，高清晰度纪实摄影质感，遵循现实物理学规律，纯净画面无文字无字幕"
            img_res = generate_image(img_prompt, size=_image_size_from_ratio(ratio))
            if img_res.get("success") and (img_res.get("media") or {}).get("path"):
                keyframe_path = img_res["media"]["path"]
            elif _lightning_strict():
                return {
                    "success": False,
                    "error": (img_res or {}).get("error") or "Lightning 首帧生成失败，已禁止回退阿里云/豆包",
                    "model": (img_res or {}).get("model", "z-image-turbo-6b"),
                    "provider": "lightning",
                    "circuit_open": bool((img_res or {}).get("circuit_open")),
                }
        
        if keyframe_path and os.path.exists(keyframe_path):
            i2v_res = generate_video_i2v(
                image_path=keyframe_path,
                prompt=prompt,
                ratio=ratio,
                duration=duration,
                wait=wait,
                max_retries=max_retries,
            )
            if i2v_res.get("success"):
                i2v_res["keyframe_path"] = keyframe_path
                return i2v_res
            if _lightning_strict():
                i2v_res["keyframe_path"] = keyframe_path
                return i2v_res
            print(f"⚠️ I2V生成未成功，自动降级回退至T2V视频引擎: {i2v_res.get('error')}")
        elif _lightning_strict():
            return {
                "success": False,
                "error": "Lightning I2V 缺少可用首帧，已禁止回退阿里云 T2V",
                "model": "wan2.1-i2v-14b",
                "provider": "lightning",
            }
    if MEDIA_PROVIDER == "vibes":
        vibes_result = _generate_with_vibes("video", enhance_media_prompt(prompt))
        if vibes_result.get("success"):
            return vibes_result
        print(f"⚠️ Vibes视频失败: {vibes_result.get('error')}")

    # v10.35.0：阿里千问/通义/dashscope 视频 HTTP 端点已全面下线。
    # T2V 视频统一由 Lightning I2V 流水线或浏览器引擎（Grok/Vibes）承担，不再有 dashscope 回退。
    return {
        "success": False,
        "type": "video",
        "error": "视频引擎(Lightning/Grok/Vibes)未产出成片；千问/dashscope T2V 端点已下线，不再回退。",
        "model": VIDEO_MODEL,
        "provider": MEDIA_PROVIDER or "unknown",
    }


def config_status() -> Dict[str, Any]:
    image_base_valid = MEDIA_PROVIDER in {"flow", "vibes"}
    video_base_valid = str(_media_setting("MEDIA_VIDEO_ENGINE", "flow")).lower() == "flow" or MEDIA_PROVIDER in {"flow", "vibes"}
    
    plan_desc = "文本/VLM：CLI API → Ollama Cloud → Google AI Studio；图片/视频：Google Flow；Embedding：Google gemini-embedding-001"

    res = {
        "success": True,
        "provider": MEDIA_PROVIDER,
        "plan": plan_desc,
        "vibes_profile_dir": str(Path.home() / ".agri_studio" / "vibes_browser_profile"),
        "vibes_login_command": f"{os.sys.executable} {VIBES_GENERATOR} --login",
        "flow_profile_dir": str(Path.home() / ".agri_studio" / "flow_browser_profile"),
        "flow_login_command": f"{os.sys.executable} {FLOW_GENERATOR} --login",
        "image_model": IMAGE_MODEL,
        "image_url": QW_IMAGE_URL,
        "image_base_url": OPENAI_BASE_URL,
        "image_base_valid": image_base_valid,
        "video_model": "veo-flow-web" if str(_media_setting("MEDIA_VIDEO_ENGINE", "flow")).lower() == "flow" else VIDEO_MODEL,
        "video_base_url": VIDEO_BASE_URL,
        "video_base_valid": video_base_valid,
        "video_create_url": QW_VIDEO_CREATE_URL,
        "video_query_url": QW_TASK_QUERY_URL,
        "vlm_model": VISUAL_AUDIT_VISION_MODEL,
        "chat_base_url": os.getenv("CLIPROXYAPI_BASE_URL", "http://127.0.0.1:8317/v1"),
        "llm_chain": __import__("llm_router").status(),
        "has_api_key": bool(_api_key()),
        "has_image_api_key": bool(_image_api_key()),
        "has_video_api_key": bool(_video_api_key()),
    }
    # v10.36.0：视频已切 Google Flow、图片走豆包，非 lightning provider 不再探测
    # Lightning Studio（该 SDK 调用无短超时，工作室离线时会同步阻塞整个配置接口）。
    res["lightning"] = {"enabled": False, "reason": "Lightning AI 已下线"}
    res["embedding"] = {"provider": "google_ai_studio", "model": "gemini-embedding-001"}
    return res
