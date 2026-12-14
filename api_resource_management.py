#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import storage_paths
import base64
import csv
import hashlib
import html as _html_mod
import json
import os
import re
import subprocess
import copy
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from typing import Any, Dict, List, Optional

import requests
from PIL import Image

import api_agri
from api_feishu import LarkAPI


def _load_feishu_credential(env_name: str, default: str = "") -> str:
    """动态读取飞书凭证与配置，优先环境变量，次选 ~/.agri_studio/keys.json (P1-16/17)"""
    val = os.getenv(env_name, "").strip()
    if val:
        return val
    keys_file = Path.home() / ".agri_studio" / "keys.json"
    if keys_file.exists():
        try:
            data = json.loads(keys_file.read_text(encoding="utf-8"))
            candidate = str(data.get(env_name.lower()) or data.get(env_name) or "").strip()
            if candidate:
                return candidate
        except Exception:
            pass
    return default

BITABLE_URL = _load_feishu_credential(
    "FEISHU_RESOURCE_BITABLE_URL",
    "https://oi4774c8u5.feishu.cn/base/FhfkbzExYam7xJsl3a9cTabtnAf?from=from_copylink"
)
# 环境变量指向买家 CRM（买家CRM / 过程记忆），不是下面六类资源表。资源读写不要用它。
DEFAULT_APP_TOKEN = _load_feishu_credential("FEISHU_BITABLE_APP_TOKEN", "")
DEFAULT_MEDIA_ROOT_FOLDER_TOKEN = _load_feishu_credential("FEISHU_MEDIA_ROOT_FOLDER_TOKEN", "")
FALLBACK_MEDIA_ROOT_FOLDER_TOKENS = [
    t.strip() for t in _load_feishu_credential("FEISHU_MEDIA_FALLBACK_FOLDER_TOKENS", "").split(",") if t.strip()
]
DEFAULT_FEISHU_DRIVE_DOMAIN = _load_feishu_credential("FEISHU_DRIVE_DOMAIN", "https://oi4774c8u5.feishu.cn")
DATA_DIR = Path.home() / ".openclaw" / "workspace" / "resource_management"
UPLOAD_DIR = DATA_DIR / "uploads"
PROFILE_FILE = DATA_DIR / "customer_profiles.jsonl"
LOG_FILE = DATA_DIR / "sync_logs.jsonl"
RESOURCE_MEDIA_BITABLE_FIELD_NAME = "资源影像资料"
LEGACY_MEDIA_BITABLE_FIELD_NAME = "图片视频"

TYPE_PREFIX = {
    "land": "TD",
    "water": "SY",
    "farmhouse": "NF",
    "farm": "TN",
    "facility": "SS",
    "demand": "XQ",
}

TYPE_LABEL = {
    "land": "土地信息",
    "water": "水域信息",
    "farmhouse": "农房信息",
    "farm": "田园农场",
    "facility": "农业设施",
    "demand": "需求信息",
}

TYPE_TABLE_NAME = {
    "land": "土地信息表",
    "water": "水域信息表",
    "farmhouse": "农房信息表",
    "farm": "田园农场信息表",
    "facility": "农业设施信息表",
    "demand": "需求信息表",
}

AGRI_RESOURCE_ROOT = storage_paths.RESOURCE_ROOT
AGRI_ASSET_ROOT = AGRI_RESOURCE_ROOT / "01_产业资源资产库"

def _secure_sensitive_dir(asset_dir):
    """Keep sensitive files out of the Drive-synced tree: the folder is a symlink to ~/.agri_secure."""
    link = Path(asset_dir) / "02_安全隔离凭证"
    if link.exists() and not link.is_symlink():
        return link
    real = Path.home() / ".agri_secure" / "AR" / "资源隔离" / Path(asset_dir).name / "02_安全隔离凭证"
    real.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not link.is_symlink():
        link.symlink_to(real)
    return link

AGRI_LEDGER_XLSX = AGRI_ASSET_ROOT / "农业产业资源全景管理台账.xlsx"


def resource_bitable_app_token() -> str:
    """产业资源六类表所在的多维表格。

    FEISHU_BITABLE_APP_TOKEN 是买家 CRM，两边 token 不同。资源列表和同步固定走 BITABLE_URL。
    """
    match = re.search(r"/base/([A-Za-z0-9]+)", BITABLE_URL or "")
    if match:
        return match.group(1)
    return os.environ.get("FEISHU_BITABLE_APP_TOKEN", "").strip()


def resolve_asset_open_path(open_type, ylh_id=""):
    """解析「打开台账 / 打开资产目录」的真实路径。只返回路径，不调用 open。"""
    kind = str(open_type or "").strip()
    if kind == "ledger":
        if AGRI_LEDGER_XLSX.is_file():
            return {"success": True, "path": str(AGRI_LEDGER_XLSX)}
        return {"success": False, "error": "全景管理台账尚未创建"}
    if kind == "asset":
        ylh = str(ylh_id or "").strip()
        if not re.fullmatch(r"YLH[A-Z0-9]+", ylh):
            return {"success": False, "error": "缺少有效的资源编号"}
        if not AGRI_ASSET_ROOT.is_dir():
            return {"success": False, "error": "资产库目录尚未创建"}
        matches = [
            path for path in AGRI_ASSET_ROOT.rglob(ylh + "*")
            if path.is_dir() and path.name.startswith(ylh + "_")
        ]
        if len(matches) == 1:
            return {"success": True, "path": str(matches[0])}
        if len(matches) > 1:
            return {"success": False, "error": "资产目录不唯一，未打开"}
        return {"success": False, "error": "目标文件或目录尚未创建"}
    return {"success": False, "error": "未知打开类型"}

BITABLE_FIELD_ALIASES = {
    "wechat_id": "微信",
    "customer_name": "业主姓名",
    "phone": "电话",
    "id_card": "身份证号",
    "ylh_id": "编号",
    "area": "面积（亩）",
    "price": "租金（元/年/亩）",
    # 价格三档：飞书表里通常只有一列"转让费（万元）"和一列"租金（元/年/亩）"，
    # 转让费最低/最高合并写入"转让费（万元）"（拼成"最低-最高"字符串）；
    # 土地租金若表里没独立列则并入"租金（元/年/亩）"（由 _add_bitable_field 合并处理）。
    "转让费（最低）": "转让费（万元）",
    "转让费（最高）": "转让费（万元）",
    "土地租金": "租金（元/年/亩）",
    "address": "详细地址",
    "transaction_method": "流转/交易方式",
    "平均每个鱼塘面积": "平均每个鱼塘面积（亩）",
    "平均水深": "平均水深（米）",
    "建筑面积": "建筑面积（㎡）",
    "可种土地面积": "可种土地面积（亩）",
    "可用鱼塘面积": "可用鱼塘面积（亩）",
    "种植区面积": "种植区面积（亩）",
    "娱乐区面积": "娱乐区面积（平方米）",
    "建筑区面积": "建筑区面积（平方米）",
    "温室/大棚顶高": "温室/大棚顶高（米）",
    "温室/大棚肩高": "温室/大棚肩高（米）",
    "温室/大棚跨度": "温室/大棚跨度（米）",
    "温室/大棚已使用年限": "温室/大棚已使用年限（年）",
    "标准化圈舍数量": "标准化圈舍数量（栋）",
    "需求主题": "标题",
    "需求资源类型": "类型",
    "需求面积": "面积需求（亩）",
    "需使用年限": "需使用年限（年）",
    "预算范围": "预算范围",
}


def _ensure_dirs():
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _read_jsonl(path):
    if not path.exists():
        return []
    rows = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except Exception:
                continue
    return rows


_JSONL_LOCK = threading.RLock()


def _write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    # 🔥 P1 修复(2026-07-15): 临时文件 + 原子替换，避免并发读到半截 JSONL。
    # 增加线程锁保护并发写入
    with _JSONL_LOCK:
        tmp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
        with tmp.open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(path)


def _append_log(item):
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with _JSONL_LOCK:
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"time": _now(), **item}, ensure_ascii=False) + "\n")


def _clean_rich_text(value):
    """剔除小程序等第三方提交的 HTML 标签，转为干净纯文本"""
    if not value or not isinstance(value, str):
        return ""
    text = value
    # 替换常见块级标签为换行或空格
    text = re.sub(r"<(?:br|p|div|tr)[\s/]*>", "\n", text, flags=re.IGNORECASE)
    # 去除其他 html 标签
    text = re.sub(r"<[^>]+>", "", text)
    # 反转义 html entities
    text = _html_mod.unescape(text)
    # 归一化空格与连续换行
    lines = [line.strip() for line in text.splitlines()]
    text = "\n".join([line for line in lines if line])
    return text.strip()


def _safe_text(value):
    val = str(value or "").strip()
    if "<" in val and ">" in val:
        val = _clean_rich_text(val)
    return val


def _extract_address_text(text):
    text = _safe_text(text)
    if not text:
        return ""
    patterns = [
        r"([\u4e00-\u9fa5]{2,}(?:省|市|区|县|镇|乡|街道)[\u4e00-\u9fa5A-Za-z0-9·\-\s]{1,40}(?:村|社区|路|街|坝|组|号|附近)?)",
        r"([\u4e00-\u9fa5]{2,}(?:路|街|大道|巷|村|社区|坝|组|号|附近))",
    ]
    candidates = []
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            value = re.sub(r"\s+", "", match.group(1))
            if 4 <= len(value) <= 60 and not any(bad in value for bad in ["星期", "客户", "截图", "图片", "微信"]):
                candidates.append(value)
    if not candidates:
        return ""
    candidates.sort(key=len, reverse=True)
    return candidates[0]


def _extract_json(text):
    if not text:
        return {}
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?|```$", "", cleaned, flags=re.I | re.M).strip()
    try:
        return json.loads(cleaned)
    except Exception:
        pass
    match = re.search(r"\{.*\}", cleaned, flags=re.S)
    if match:
        try:
            return json.loads(match.group(0))
        except Exception:
            return {}
    return {}


def _fallback_parse(text):
    phone = ""
    phone_match = re.search(r"(?<!\d)(1[3-9]\d{9})(?!\d)", text or "")
    if phone_match:
        phone = phone_match.group(1)

    id_card = ""
    id_match = re.search(r"(?<!\d)(\d{17}[\dXx])(?!\d)", text or "")
    if id_match:
        id_card = id_match.group(1).upper()

    wechat_id = ""
    wechat_match = re.search(r"(?:微信号|微信ID|wx|WX)[:：\s]*([A-Za-z][A-Za-z0-9_-]{5,19})", text or "")
    if wechat_match:
        wechat_id = wechat_match.group(1)

    address = _extract_address_text(text)

    category = "demand"
    for key, kws in {
        "land": ["土地", "地块", "耕地", "流转", "承包", "出租"],
        "water": ["鱼塘", "水库", "水域", "养殖塘", "虾塘"],
        "farmhouse": ["农房", "宅基地", "院子", "民宿"],
        "farm": ["农场", "田园", "采摘", "农家乐"],
        "facility": ["大棚", "温室", "冷库", "圈舍", "设施"],
    }.items():
        if any(kw in (text or "") for kw in kws):
            category = key
            break

    name = ""
    name_match = re.search(r"([\u4e00-\u9fa5A-Za-z]{1,8})(?:总|老板|哥|姐|叔|阿姨)", text or "")
    if name_match:
        name = name_match.group(0)

    return {
        "customer_name": name or "待核验客户",
        "phone": phone,
        "wechat_id": wechat_id,
        "id_card": id_card,
        "category": category,
        "title": "微信截图客户需求",
        "address": address,
        "intent": (text or "")[:260],
        "raw_chat_text": text or "",
        "confidence": 0.45,
        "missing_fields": ["客户姓名待核验"] if not name else [],
    }


def _media_to_image_b64(media_path):
    p = Path(media_path)
    suffix = p.suffix.lower()
    tmp = DATA_DIR / f"_ocr_{uuid4().hex}.jpg"
    tmp.parent.mkdir(parents=True, exist_ok=True)

    if suffix in [".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"]:
        try:
            duration = api_agri.get_video_duration(str(p))
        except Exception:
            duration = 0
        time_offset = duration / 2.0 if duration and duration > 2 else 1.0
        ok = api_agri.extract_video_frame(str(p), time_offset, str(tmp))
        if not ok or not tmp.exists() or tmp.stat().st_size == 0:
            return None, "视频关键帧提取失败"
        img_path = tmp
    elif suffix == ".pdf":
        # ═══ 智能渲染 PDF 首页用于 OCR / 视觉大模型建档 ═══
        out_prefix = tmp.parent / f"_pdf_{uuid4().hex[:6]}"
        cmd = ["pdftoppm", "-png", "-f", "1", "-l", "1", "-r", "150", str(p), str(out_prefix)]
        res = subprocess.run(cmd, capture_output=True, text=True)
        rendered_pages = list(tmp.parent.glob(f"{out_prefix.name}-*.png"))
        if rendered_pages and rendered_pages[0].exists():
            img_path = rendered_pages[0]
        else:
            return None, f"PDF 页面渲染失败: {res.stderr or '未知错误'}"
    else:
        img_path = p

    img = Image.open(img_path)
    if img.mode != "RGB":
        img = img.convert("RGB")
    img.thumbnail((1400, 1400))
    img.save(tmp, format="JPEG", quality=88)
    img_b64 = base64.b64encode(tmp.read_bytes()).decode("utf-8")
    try:
        tmp.unlink(missing_ok=True)
    except Exception:
        pass
    return img_b64, ""


def _call_vision_structuring(media_path):
    img_b64, media_error = _media_to_image_b64(media_path)
    if not img_b64:
        return {"success": False, "error": media_error or "媒体文件无法解析为视觉帧。"}

    prompt = """
你是 OpenClaw 的 wechat-data-entry-automation + agri-resource-entry 联合解析器。
请从微信聊天截图或微信聊天录屏关键帧中 OCR 出聊天记录，并建立农业客户档案。
只返回 JSON，不要 Markdown。字段如下：
{
  "customer_name": "客户姓名或昵称，无法确认填待核验客户",
  "phone": "11位手机号，没有则空字符串",
  "wechat_id": "微信号或微信ID，没有则空字符串",
  "id_card": "18位身份证号，没有则空字符串",
  "category": "land|water|farmhouse|farm|facility|demand 六选一",
  "title": "资源或需求标题",
  "area": "面积规模，带单位，没有则空字符串",
  "price": "价格，没有则空字符串",
  "address": "省市区镇和详细地址，没有则空字符串",
  "transaction_method": "流转/出租/转让/求购/求租等，没有则空字符串",
  "intent": "客户意向摘要",
  "raw_chat_text": "识别出的聊天原文，按时间顺序",
  "resource_fields": {"土质类型":"","道路情况":"","水源保障":"","设施要求":"","紧急程度":""},
  "missing_fields": ["仍需人工补充的关键字段"],
  "confidence": 0.0
}
分类必须对齐 agri-resource-entry：土地 land、水域 water、农房 farmhouse、田园农场 farm、农业设施 facility、需求 demand。
如果截图里出现微信位置卡片、地图卡片或地址气泡，例如“某区某街道某村/坝/路”，必须把位置卡片标题和副标题合并识别到 address；不要只截取省市区简称。
手机号、身份证号必须严格校验；不确定的字段留空并写入 missing_fields。
""".strip()

    try:
        import llm_router
        result = llm_router.complete_vision(prompt, [img_b64], max_tokens=2000, json_mode=True, timeout=45)
        content = str((result or {}).get("text") or "")
        data = _extract_json(content)
        if data:
            return {"success": True, "data": data, "raw": content, "model": (result or {}).get("model")}
        if content:
            return {"success": False, "error": "模型返回内容无法解析为 JSON。", "raw": content}
        return {"success": False, "error": (result or {}).get("error") or "视觉模型无输出"}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


_ID_CARD_RE = re.compile(
    r"\b[1-9]\d{5}(?:18|19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx]\b"
)


def _detect_sensitive_document(media_path):
    """Vision second-check so a user-tagged business asset cannot hide ID/contract."""
    img_b64, media_error = _media_to_image_b64(media_path)
    if not img_b64:
        return {"kind": "none", "error": media_error or "unreadable"}
    prompt = """判断这张图是否是中国居民身份证、户口本、护照、驾驶证、房产证、土地承包经营权证、租赁/转让合同等证件或合同原件/复印件。
风景、农田、厂房、农具、聊天截图、带水印的宣传图不算。
只返回 JSON：
{"kind":"sensitive_id"|"sensitive_contract"|"none","id_card":"","reason":""}
kind=sensitive_id 仅当能看到证件版式；sensitive_contract 仅当能看到合同/权证条款或标题。
若能读到 18 位身份证号则填 id_card。""".strip()
    try:
        import llm_router
        result = llm_router.complete_vision(prompt, [img_b64], max_tokens=400, json_mode=True, timeout=20)
        content = str((result or {}).get("text") or "")
        data = _extract_json(content) or {}
        kind = _safe_text(data.get("kind")).lower()
        if kind not in {"sensitive_id", "sensitive_contract", "none"}:
            kind = "none"
        id_card = _safe_text(data.get("id_card"))
        if kind == "none" and (_ID_CARD_RE.search(content) or _ID_CARD_RE.search(id_card)):
            kind = "sensitive_id"
        return {
            "kind": kind,
            "id_card": id_card,
            "reason": _safe_text(data.get("reason")),
            "raw": content,
        }
    except Exception as exc:
        return {"kind": "none", "error": str(exc)}


def _reclassify_business_if_sensitive(media_info):
    """User `business` must not override a filename or vision hit on ID/contract."""
    if not isinstance(media_info, dict):
        return media_info
    classification = _safe_text(media_info.get("classification"))
    if classification != "business":
        return media_info
    inferred = _infer_media_classification(media_info.get("original_filename", ""))
    if inferred in {"sensitive_id", "sensitive_contract"}:
        media_info["classification_overridden"] = True
        media_info["classification_override_reason"] = "filename"
        return _apply_media_classification(media_info, inferred)
    detected = _detect_sensitive_document(media_info.get("path"))
    kind = _safe_text((detected or {}).get("kind"))
    if kind in {"sensitive_id", "sensitive_contract"}:
        media_info["classification_overridden"] = True
        media_info["classification_override_reason"] = (detected or {}).get("reason") or "vision"
        if detected.get("id_card"):
            media_info["detected_id_card"] = detected.get("id_card")
        return _apply_media_classification(media_info, kind)
    return media_info


def _next_ylh_id(category):
    category = category if category in TYPE_PREFIX else "demand"
    prefix = TYPE_PREFIX[category]
    today = datetime.now().strftime("%Y%m%d")
    base = f"YLH{prefix}{today}"
    max_seq = 0
    for row in _read_jsonl(PROFILE_FILE):
        ylh_id = str(row.get("ylh_id") or "")
        if ylh_id.startswith(base):
            try:
                max_seq = max(max_seq, int(ylh_id[-2:]))
            except Exception:
                continue
    return f"{base}{(max_seq % 99) + 1:02d}"


def _save_uploaded_media(file_storage):
    original_name = file_storage.filename or "wechat_media"
    suffix = Path(original_name).suffix.lower()
    allowed_image = [".png", ".jpg", ".jpeg", ".webp", ".bmp"]
    allowed_video = [".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"]
    allowed_doc = [".pdf"]
    if suffix not in allowed_image + allowed_video + allowed_doc:
        suffix = ".png"
    media_path = UPLOAD_DIR / f"wechat_media_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:6]}{suffix}"
    file_storage.save(media_path)
    media_type = "pdf" if suffix == ".pdf" else ("video" if suffix in allowed_video else "image")
    return {
        "path": str(media_path),
        "original_filename": original_name,
        "media_type": media_type,
        "suffix": suffix,
    }


MEDIA_CLASSIFICATION_LABELS = {
    "business": "对外展示图",
    "sensitive_chat": "聊天记录（敏感）",
    "sensitive_id": "身份证/证件（敏感）",
    "sensitive_contract": "合同/权证（敏感）",
}

SENSITIVE_MEDIA_CLASSIFICATIONS = {"sensitive_chat", "sensitive_id", "sensitive_contract"}


def _infer_media_classification(file_name=""):
    """Backend second check: infer sensitive media from filename when user classification is absent."""
    text = _safe_text(file_name).lower()
    if any(kw in text for kw in ["contract", "hetong", "he_tong", "合同", "权证", "租赁", "协议"]):
        return "sensitive_contract"
    if any(kw in text for kw in ["idcard", "id_card", "card", "shenfen", "身份证", "证件"]):
        return "sensitive_id"
    if any(kw in text for kw in ["chat", "screen", "screenshot", "聊天", "微信截图", "截屏"]):
        return "sensitive_chat"
    return "business"


def _normalize_media_classification(value="", file_name=""):
    classification = _safe_text(value)
    inferred = _infer_media_classification(file_name)
    if classification not in MEDIA_CLASSIFICATION_LABELS:
        classification = inferred
    elif classification == "business" and inferred in {"sensitive_id", "sensitive_contract"}:
        classification = inferred
    return classification if classification in MEDIA_CLASSIFICATION_LABELS else "business"


def _classification_sequence(file_classifications):
    """Normalize frontend fileClassifications preserving order for duplicate filenames."""
    if not file_classifications:
        return []
    if isinstance(file_classifications, str):
        try:
            file_classifications = json.loads(file_classifications)
        except Exception:
            return []
    if isinstance(file_classifications, dict):
        file_classifications = [file_classifications]
    result = []
    if isinstance(file_classifications, list):
        for item in file_classifications:
            if not isinstance(item, dict):
                continue
            file_name = _safe_text(item.get("fileName") or item.get("filename") or item.get("name"))
            if not file_name:
                continue
            result.append({"file_name": file_name, "classification": _safe_text(item.get("category") or item.get("classification"))})
    return result


def _pop_classification_for_file(classification_items, file_name=""):
    """Consume the next matching classification, so duplicate filenames do not overwrite each other."""
    if not classification_items:
        return ""
    for idx, item in enumerate(classification_items):
        if item.get("file_name") == file_name:
            return classification_items.pop(idx).get("classification", "")
    return classification_items.pop(0).get("classification", "") if classification_items else ""


def _apply_media_classification(media_info, classification=""):
    """Persist publication/sync policy on every uploaded media item."""
    if not isinstance(media_info, dict):
        return media_info
    classification = _normalize_media_classification(classification, media_info.get("original_filename", ""))
    is_sensitive = classification in SENSITIVE_MEDIA_CLASSIFICATIONS
    media_info["classification"] = classification
    media_info["classification_label"] = MEDIA_CLASSIFICATION_LABELS.get(classification, "对外展示图")
    media_info["is_sensitive"] = is_sensitive
    media_info["sensitive_type"] = classification if is_sensitive else ""
    media_info["public_visible"] = not is_sensitive
    media_info["sync_to_public_bitable"] = not is_sensitive
    media_info["internal_archive"] = is_sensitive
    return media_info


def _file_sha256(path):
    """按内容计算 sha256（分块读，避免大视频占内存）；文件不存在或读失败时返回空串。"""
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return ""


def _ensure_media_sha256(media):
    """给 media_files 里的单个 dict 补 sha256 字段（幂等，已有则直接返回）。"""
    if not isinstance(media, dict):
        return ""
    existing = _safe_text(media.get("sha256"))
    if existing:
        return existing
    digest = _file_sha256(media.get("path", ""))
    if digest:
        media["sha256"] = digest
    return digest


def _is_media_duplicate(candidate_path, candidate_sha, existing_media_list):
    """判断 candidate_path 或 candidate_sha 是否已存在于 existing_media_list 中。
    返回 (is_duplicate: bool, matched_item: dict or None)。
    """
    if not candidate_sha and candidate_path:
        candidate_sha = _file_sha256(candidate_path)
    cand_path_str = _safe_text(candidate_path)
    for m in (existing_media_list or []):
        if not isinstance(m, dict):
            continue
        p = _safe_text(m.get("path"))
        if cand_path_str and p and cand_path_str == p:
            return True, m
        s = _safe_text(m.get("sha256"))
        if not s and p:
            s = _file_sha256(p)
            if s:
                m["sha256"] = s
        if candidate_sha and s and candidate_sha == s:
            return True, m
    return False, None


def _refresh_profile_media_security_counts(profile):
    media_files = profile.get("media_files") if isinstance(profile.get("media_files"), list) else []
    public_count = 0
    sensitive_count = 0
    for media in media_files:
        if not isinstance(media, dict):
            continue
        _apply_media_classification(media, media.get("classification", "business"))
        if media.get("is_sensitive"):
            sensitive_count += 1
        else:
            public_count += 1
    profile["public_media_count"] = public_count
    profile["sensitive_media_count"] = sensitive_count
    profile["has_sensitive_media"] = sensitive_count > 0
    return profile


def is_sensitive_media_path(path: str) -> bool:
    """Return True when a local media path belongs to sensitive resource media."""
    target = _safe_text(path)
    if not target:
        return False
    try:
        target_resolved = str(Path(target).resolve())
    except Exception:
        target_resolved = target
    for profile in _read_jsonl(PROFILE_FILE):
        for media in profile.get("media_files") or []:
            if not isinstance(media, dict):
                continue
            media_path = _safe_text(media.get("path"))
            if not media_path:
                continue
            try:
                media_resolved = str(Path(media_path).resolve())
            except Exception:
                media_resolved = media_path
            if media_path == target or media_resolved == target_resolved:
                _apply_media_classification(media, media.get("classification", ""))
                return bool(media.get("is_sensitive") or media.get("sync_to_public_bitable") is False)
    return False


def _parse_saved_media(media_info, notes=""):
    media_info = _reclassify_business_if_sensitive(media_info)
    classification = _safe_text((media_info or {}).get("classification"))
    if classification == "business":
        data = {
            "customer_name": "",
            "phone": "",
            "wechat_id": "",
            "id_card": "",
            "category": "",
            "title": "",
            "area": "",
            "price": "",
            "address": "",
            "transaction_method": "",
            "intent": "",
            "raw_chat_text": "",
            "resource_fields": {},
            "missing_fields": [],
            "confidence": 0.0,
            "_media_info": media_info,
            "_parse_result": {"success": True, "skipped": True, "reason": "对外展示图不解析"},
        }
        return data

    parse_result = _call_vision_structuring(media_info["path"])
    if parse_result.get("success"):
        data = parse_result["data"]
    else:
        data = _fallback_parse(parse_result.get("raw", "") or notes)
        data.setdefault("missing_fields", []).append(f"OCR待复核: {parse_result.get('error', '')}")
    data["_media_info"] = media_info
    data["_parse_result"] = parse_result
    return data


def _pick_first_nonempty(items, key):
    for item in items:
        val = _safe_text(item.get(key))
        if val:
            return val
    return ""


def _merge_batch_data(parsed_items, category_override=""):
    if not parsed_items:
        return {}

    if category_override in TYPE_PREFIX:
        category = category_override
    else:
        category_counts = {}
        for item in parsed_items:
            category = _safe_text(item.get("category"))
            if category in TYPE_PREFIX:
                category_counts[category] = category_counts.get(category, 0) + 1
        category = "demand"
        if category_counts:
            category = sorted(category_counts.items(), key=lambda pair: (pair[1], pair[0] != "demand"), reverse=True)[0][0]

    raw_parts = []
    intent_parts = []
    missing_fields = []
    resource_fields = {}
    confidences = []
    media_infos = []

    for idx, item in enumerate(parsed_items, start=1):
        media = item.get("_media_info") or {}
        media_infos.append(media)
        label = media.get("original_filename") or f"素材{idx}"
        raw_text = _safe_text(item.get("raw_chat_text"))
        intent = _safe_text(item.get("intent"))
        if raw_text:
            raw_parts.append(f"【{label}】\n{raw_text}")
        if intent:
            intent_parts.append(f"{label}: {intent}")
        for field in item.get("missing_fields") or []:
            if field and field not in missing_fields:
                missing_fields.append(field)
        for key, value in (item.get("resource_fields") or {}).items():
            if value and not resource_fields.get(key):
                resource_fields[key] = value
        try:
            confidences.append(float(item.get("confidence", 0)))
        except Exception:
            pass

    merged = {
        "customer_name": _pick_first_nonempty(parsed_items, "customer_name") or "待核验客户",
        "phone": _pick_first_nonempty(parsed_items, "phone"),
        "wechat_id": _pick_first_nonempty(parsed_items, "wechat_id"),
        "id_card": _pick_first_nonempty(parsed_items, "id_card"),
        "category": category,
        "title": _pick_first_nonempty(parsed_items, "title") or "微信多素材客户需求",
        "area": _pick_first_nonempty(parsed_items, "area"),
        "price": _pick_first_nonempty(parsed_items, "price"),
        "address": _pick_first_nonempty(parsed_items, "address"),
        "transaction_method": _pick_first_nonempty(parsed_items, "transaction_method"),
        "intent": "\n".join(intent_parts)[:1500],
        "raw_chat_text": "\n\n".join(raw_parts),
        "resource_fields": resource_fields,
        "missing_fields": missing_fields,
        "confidence": max(confidences) if confidences else 0.45,
        "_media_infos": media_infos,
    }
    return merged


def _insert_profile(profile):
    rows = _read_jsonl(PROFILE_FILE)
    rows.insert(0, profile)
    _write_jsonl(PROFILE_FILE, rows)
    _append_log({"event": "profile_created", "profile_id": profile["id"], "ylh_id": profile["ylh_id"]})


def _identity_matches(row, phone="", wechat_id="", id_card="", category=""):
    """判断某个 profile 是否与传入客户身份一致。

    命中规则（任意一个精确匹配即算命中）：
    - 身份证号完全一致
    - 手机号完全一致 且 category 相同（不同类别下同手机号视为不同资源，允许并存）
    - 微信号完全一致 且 category 相同

    - 手机号 / 微信号 / 身份证均为空时不算命中，避免误合并到"待核验客户"上。
    """
    row_id_card = _safe_text(row.get("id_card"))
    if id_card and row_id_card == id_card:
        return True
    row_category = _safe_text(row.get("category"))
    if category and row_category != category:
        return False
    row_phone = _safe_text(row.get("phone"))
    if phone and row_phone == phone:
        return True
    row_wechat = _safe_text(row.get("wechat_id"))
    if wechat_id and row_wechat == wechat_id:
        return True
    return False


def find_existing_profile_by_identity(phone="", wechat_id="", id_card="", category=""):
    """按客户身份查找本地已有档案；返回 (profile, index) 或 (None, -1)。

    调用方在建档前应先调用此函数：命中则走合并；未命中才走 normalize_profile。
    """
    if not (phone or wechat_id or id_card):
        return None, -1
    rows = _read_jsonl(PROFILE_FILE)
    for idx, row in enumerate(rows):
        if _identity_matches(row, phone=phone, wechat_id=wechat_id, id_card=id_card, category=category):
            return row, idx
    return None, -1


def normalize_profile(data, image_path="", source="wechat_media", override_ylh_id=""):
    category = _safe_text(data.get("category")) or "demand"
    if category not in TYPE_PREFIX:
        category = "demand"
    confidence = data.get("confidence", 0.0)
    try:
        confidence = float(confidence)
    except Exception:
        confidence = 0.0

    phone = _safe_text(data.get("phone"))
    if phone and not re.fullmatch(r"1[3-9]\d{9}", phone):
        phone = ""
    id_card = _safe_text(data.get("id_card")).upper()
    if id_card and not re.fullmatch(r"\d{17}[\dX]", id_card):
        id_card = ""

    # 允许外部数据源（如微信小程序 CloudBase）沿用既有 YLH 业务号，
    # 保证同一客户在小程序与本地档案里的主键完全一致；未传时仍走本地自增。
    ylh_id = _safe_text(override_ylh_id) or _next_ylh_id(category)

    profile = {
        "id": uuid4().hex[:12],
        "ylh_id": ylh_id,
        "created_at": _now(),
        "updated_at": _now(),
        "source": source,
        "screenshot_path": image_path,
        "bitable_url": BITABLE_URL,
        "feishu_status": "待同步",
        "feishu_record_id": "",
        "customer_name": _safe_text(data.get("customer_name")) or "待核验客户",
        "phone": phone,
        "wechat_id": _safe_text(data.get("wechat_id")),
        "id_card": id_card,
        "category": category,
        "category_label": TYPE_LABEL.get(category, "需求信息"),
        "title": _safe_text(data.get("title")) or "微信截图客户需求",
        "area": _safe_text(data.get("area")),
        "price": _safe_text(data.get("price")),
        "address": _safe_text(data.get("address")),
        "transaction_method": _safe_text(data.get("transaction_method")),
        "intent": _safe_text(data.get("intent")),
        "raw_chat_text": _safe_text(data.get("raw_chat_text")),
        "resource_fields": data.get("resource_fields") if isinstance(data.get("resource_fields"), dict) else {},
        "missing_fields": data.get("missing_fields") if isinstance(data.get("missing_fields"), list) else [],
        "confidence": round(max(0.0, min(confidence, 1.0)), 2),
        "data_completeness": 0,
    }
    _recalculate_profile_completeness(profile)
    return profile


def upload_screenshot(file_storage, notes="", category_override="", file_classification=None):
    _ensure_dirs()
    media_info = _save_uploaded_media(file_storage)
    classification = ""
    if isinstance(file_classification, dict):
        classification = file_classification.get("category") or file_classification.get("classification") or ""
    else:
        classification = file_classification or ""
    _apply_media_classification(media_info, classification)
    data = _parse_saved_media(media_info, notes)
    if category_override in TYPE_PREFIX:
        data["category"] = category_override
    source = "wechat_video" if media_info["media_type"] == "video" else "wechat_screenshot"
    profile = normalize_profile(data, media_info["path"], source=source)
    if notes:
        profile["operator_notes"] = notes
    profile["original_filename"] = media_info["original_filename"]
    profile["media_type"] = media_info["media_type"]
    profile["media_paths"] = [media_info["path"]]
    profile["media_files"] = [media_info]
    _refresh_profile_media_security_counts(profile)
    _insert_profile(profile)
    feishu_result = _auto_sync_to_feishu(profile.get("id"))
    profile = feishu_result.get("profile", profile)
    return {"success": True, "profile": profile, "parse_status": data.get("_parse_result"), "feishu_sync": feishu_result}


def upload_media_batch(file_storages, notes="", category_override="", file_classifications=None):
    _ensure_dirs()
    # 允许 category_override 为空：直接上传微信聊天记录等素材时，由视觉 OCR 智能识别分类，若为求租/求购或仅有聊天则自动回落为 demand 需求建档
    if category_override and category_override not in TYPE_PREFIX:
        category_override = ""
    classification_items = _classification_sequence(file_classifications)
    parsed_items = []
    errors = []
    for file_storage in file_storages:
        try:
            media_info = _save_uploaded_media(file_storage)
            original_name = media_info.get("original_filename") or getattr(file_storage, "filename", "") or ""
            _apply_media_classification(media_info, _pop_classification_for_file(classification_items, original_name))
            parsed_items.append(_parse_saved_media(media_info, notes))
        except Exception as exc:
            errors.append({"filename": getattr(file_storage, "filename", ""), "error": str(exc)})

    if not parsed_items:
        return {
            "success": False,
            "profiles": [],
            "profile": None,
            "errors": errors,
            "message": f"批量导入失败：成功 0 个，失败 {len(errors)} 个。",
        }

    merged = _merge_batch_data(parsed_items, category_override)
    if category_override in TYPE_PREFIX:
        merged["category"] = category_override
    media_infos = merged.pop("_media_infos", [])
    source = "wechat_media_batch"
    primary_media_path = media_infos[0]["path"] if media_infos else ""

    # === 去重合并：按 phone/wechat_id/id_card 查找已有档案 ===
    # 命中则走 merge_profile_updates 空位补齐 + 追加媒体，避免同一客户重复建档
    existing, existing_idx = find_existing_profile_by_identity(
        phone=_safe_text(merged.get("phone")),
        wechat_id=_safe_text(merged.get("wechat_id")),
        id_card=_safe_text(merged.get("id_card")),
        category=_safe_text(merged.get("category")),
    )
    if existing:
        merge_res = merge_profile_updates(existing["id"], merged, notes=notes)
        if merge_res.get("success"):
            profile = merge_res["profile"]
            # 追加新上传的媒体，避免同一路径或内容(SHA-256)重复
            existing_media = profile.get("media_files") or []
            new_media = []
            for m in media_infos:
                if not isinstance(m, dict) or not m.get("path"):
                    continue
                m_sha = _ensure_media_sha256(m)
                is_dup, _ = _is_media_duplicate(m.get("path"), m_sha, existing_media)
                if not is_dup:
                    new_media.append(m)
                    existing_media.append(m)
                else:
                    try:
                        Path(m.get("path")).unlink(missing_ok=True)
                    except Exception:
                        pass
            if new_media:
                profile["media_files"] = existing_media
                profile.setdefault("media_paths", []).extend(m.get("path", "") for m in new_media)
                _refresh_profile_media_security_counts(profile)
            # 写回
            rows = _read_jsonl(PROFILE_FILE)
            for i, row in enumerate(rows):
                if row.get("id") == profile.get("id"):
                    rows[i] = profile
                    break
            _write_jsonl(PROFILE_FILE, rows)
            _append_log({
                "event": "profile_merged_by_identity",
                "profile_id": profile.get("id"),
                "ylh_id": profile.get("ylh_id"),
                "new_media_count": len(new_media),
            })
            feishu_result = _auto_sync_to_feishu(profile.get("id"))
            profile = feishu_result.get("profile", profile)
            return {
                "success": True,
                "profiles": [profile],
                "profile": profile,
                "errors": errors,
                "merged_existing": True,
                "feishu_sync": feishu_result,
                "message": (
                    f"识别到同客户已有档案 {profile.get('ylh_id')}，已合并（新增素材 {len(new_media)}，失败 {len(errors)}）；"
                    + _describe_feishu_sync(feishu_result)
                ),
            }
        # merge 失败则退化为新建，保证不丢数据

    profile = normalize_profile(merged, primary_media_path, source=source)
    if notes:
        profile["operator_notes"] = notes
    profile["media_type"] = "batch"
    profile["media_paths"] = [m.get("path", "") for m in media_infos if m.get("path")]
    profile["media_files"] = media_infos
    _refresh_profile_media_security_counts(profile)
    profile["original_filename"] = "；".join([m.get("original_filename", "") for m in media_infos if m.get("original_filename")])
    if len(media_infos) > 1:
        profile["batch_note"] = f"同一客户批量素材：{len(media_infos)} 个文件"
    _insert_profile(profile)

    feishu_result = _auto_sync_to_feishu(profile.get("id"))
    profile = feishu_result.get("profile", profile)
    return {
        "success": True,
        "profiles": [profile],
        "profile": profile,
        "errors": errors,
        "feishu_sync": feishu_result,
        "message": (
            f"批量导入完成：已合并为 1 个客户档案，素材 {len(media_infos)} 个，失败 {len(errors)} 个；"
            + _describe_feishu_sync(feishu_result)
        ),
    }


def _auto_sync_to_feishu(profile_id):
    """建档 / 合并完成后自动把 profile + 媒体 push 到飞书多维表。失败不抛异常。"""
    if not profile_id:
        return {"success": False, "skipped": True, "error": "无 profile_id"}
    try:
        return sync_profile(profile_id)
    except Exception as exc:
        return {"success": False, "error": f"飞书同步异常：{exc}"}


def _describe_feishu_sync(res):
    """把 sync_profile 结果压缩成一句人话，用于回传前端 toast。"""
    if not isinstance(res, dict):
        return "飞书同步：未知状态"
    if res.get("success"):
        parts = []
        action = res.get("action") or "更新"
        parts.append(f"飞书多维表：{action}成功")
        media = res.get("media") or {}
        bit_cnt = media.get("bitable_uploaded_count")
        drive_cnt = media.get("uploaded_count")
        if bit_cnt:
            parts.append(f"附件 {bit_cnt} 个")
        if drive_cnt:
            parts.append(f"云盘 {drive_cnt} 个")
        return "，".join(parts)
    if res.get("skipped"):
        return "飞书同步：已跳过"
    return f"飞书同步失败：{res.get('error', '未知')}"


def _mask_phone(value):
    text = _safe_text(value)
    if not text:
        return ""
    if "*" in text:
        return text
    return f"{text[:3]}****{text[-4:]}" if len(text) >= 7 else f"{text[:2]}***"


def _mask_wechat(value):
    text = _safe_text(value)
    if not text:
        return ""
    if "*" in text:
        return text
    return f"{text[:2]}****{text[-2:]}" if len(text) > 4 else f"{text[:1]}***"


def _mask_id_card(value):
    text = _safe_text(value)
    if not text:
        return ""
    if "*" in text:
        return text
    return ("*" * max(0, len(text) - 4)) + text[-4:]


def _sanitize_outbound_profile(profile, *, mask_contact=True, drop_id_card=True, truncate_address=True):
    """Shared outbound sanitizer for list/CSV/Feishu/push: no id_card, address stops at town."""
    item = dict(profile or {})
    if mask_contact:
        item["phone"] = _mask_phone(item.get("phone"))
        item["wechat_id"] = _mask_wechat(item.get("wechat_id"))
    if drop_id_card:
        item["id_card"] = ""
        item.pop("idCard", None)
    if truncate_address:
        item["address"] = _truncate_address_to_town(item.get("address"))
        rf = item.get("resource_fields")
        if isinstance(rf, dict):
            rf = dict(rf)
            for key, value in list(rf.items()):
                key_text = str(key)
                if any(token in key_text for token in ("地址", "定位", "门牌", "address", "location", "GPS", "gps")):
                    rf[key] = _truncate_address_to_town(value)
            item["resource_fields"] = rf
        for coord_key in ("latitude", "longitude", "lat", "lng", "gps"):
            item.pop(coord_key, None)
    item["raw_chat_text"] = ""
    return item


def public_profile(profile):
    """生成前端列表 DTO；原始联系方式、证件、聊天和敏感媒体不得出接口。"""
    item = _sanitize_outbound_profile(profile, mask_contact=True, drop_id_card=True, truncate_address=True)
    item["media_files"] = [
        dict(media) for media in (item.get("media_files") or [])
        if isinstance(media, dict)
        and not media.get("is_sensitive")
        and media.get("classification", "business") == "business"
        and media.get("public_visible", True) is not False
    ]
    item["media_paths"] = [media.get("path", "") for media in item["media_files"] if media.get("path")]
    item["screenshot_path"] = ""
    item["private_fields_masked"] = True
    return item


def get_profile(profile_id, public=False):
    for row in list_profiles(public=False):
        if row.get("id") == profile_id or row.get("ylh_id") == profile_id:
            return public_profile(row) if public else row
    return None


def list_profiles(public=False):
    rows = _read_jsonl(PROFILE_FILE)
    for row in rows:
        _refresh_profile_media_security_counts(row)
    return [public_profile(row) for row in rows] if public else rows


def calculate_asset_health_score(profile: dict, tasks: list = None, reviews: list = None, inquiries: list = None) -> dict:
    """
    【五维资产健康度雷达计算引擎】
    将产业资源从五个核心业务维度进行量化评分（0-100分）及S/A/B/C分级评定：
    1. 基础数据完备度 (25%): 核心地块/客户流转参数齐全性
    2. 实景素材丰富度 (20%): 现场视频、航拍、图片与权属证明
    3. 矩阵渗透覆盖度 (25%): 抖音/视频号等多账号分发渗透深度
    4. 运营复盘与热度 (15%): 24h/72h 复盘评分与爆款反馈
    5. 客户询盘撮合度 (15%): 留资转化、意向线索与成交闭环
    """
    if not isinstance(profile, dict):
        return {
            "total_score": 0.0,
            "tier": "C",
            "tier_label": "C级（冷启待补资产）",
            "radar": {
                "data_completeness": 0.0,
                "media_richness": 0.0,
                "matrix_penetration": 0.0,
                "operational_review": 0.0,
                "inquiry_conversion": 0.0,
            },
            "diagnosis": ["档案数据格式异常"],
        }

    # 1. 数据完备度 (25%)
    comp_score = float(profile.get("data_completeness") or 0.0)
    if comp_score <= 0:
        comp_score = 30.0

    # 2. 实景素材丰富度 (20%)
    m_files = profile.get("media_files") or []
    m_paths = profile.get("media_paths") or []
    pub_count = int(profile.get("public_media_count") or 0)
    all_media = list(set([str(x) for x in (m_files + m_paths) if x]))
    total_m_count = max(len(all_media), pub_count)
    has_video = any(str(x).lower().endswith((".mp4", ".mov", ".avi", ".mkv", ".webm")) for x in all_media)

    if total_m_count == 0 and not profile.get("screenshot_path"):
        media_score = 15.0
    elif total_m_count == 0 and profile.get("screenshot_path"):
        media_score = 35.0
    elif total_m_count >= 1 and not has_video:
        media_score = min(80.0, 40.0 + total_m_count * 10.0)
    else:
        media_score = 100.0 if total_m_count >= 3 else 85.0

    # 3. 矩阵渗透覆盖度 (25%)
    if tasks is not None:
        p_count = len(tasks)
    else:
        rf = profile.get("resource_fields") or {}
        has_dy = bool(rf.get("抖音发布账号/链接/播放"))
        has_sph = bool(rf.get("视频号发布账号/链接/播放"))
        p_count = (1 if has_dy else 0) + (1 if has_sph else 0)

    if p_count >= 3:
        matrix_score = 100.0
    elif p_count == 2:
        matrix_score = 80.0
    elif p_count == 1:
        matrix_score = 60.0
    else:
        matrix_score = 20.0

    # 4. 运营复盘与热度 (15%)
    growth_score = float(profile.get("growth_score") or 0.0)
    growth_status = str(profile.get("growth_status") or "").strip()
    rev_count = len(reviews) if reviews is not None else 0
    if growth_status == "boost" or growth_score >= 80:
        review_score = 100.0
    elif growth_score >= 60:
        review_score = 80.0
    elif rev_count > 0 or growth_score > 0:
        review_score = 65.0
    elif profile.get("last_reviewed_at"):
        review_score = 50.0
    else:
        review_score = 30.0

    # 5. 客户询盘与撮合度 (15%)
    deal_status = str(profile.get("deal_status") or (profile.get("resource_fields") or {}).get("成交状态") or "").strip()
    inq_count = len(inquiries) if inquiries is not None else 0
    if deal_status in ("已成交", "已下架"):
        conv_score = 100.0
    elif inq_count >= 2:
        conv_score = 95.0
    elif inq_count == 1:
        conv_score = 80.0
    elif (profile.get("resource_fields") or {}).get("撮合进展"):
        conv_score = 60.0
    else:
        conv_score = 25.0

    total_score = round(
        comp_score * 0.25 +
        media_score * 0.20 +
        matrix_score * 0.25 +
        review_score * 0.15 +
        conv_score * 0.15,
        1
    )

    if total_score >= 85.0:
        tier = "S"
        tier_label = "S级（金牌核心资产）"
    elif total_score >= 70.0:
        tier = "A"
        tier_label = "A级（优质主推资产）"
    elif total_score >= 50.0:
        tier = "B"
        tier_label = "B级（成长潜能资产）"
    else:
        tier = "C"
        tier_label = "C级（冷启待补资产）"

    diagnosis = []
    if comp_score < 70:
        diagnosis.append("档案关键流转/适种参数不全，建议补齐")
    if media_score < 60:
        diagnosis.append("缺少实景视频或航拍素材，建议补充现场影像")
    if matrix_score < 60:
        diagnosis.append("矩阵分发账号单一，建议扩大发布频次")
    if review_score < 60:
        diagnosis.append("尚未产生有效复盘数据，建议加入跟踪排程")
    if conv_score < 60:
        diagnosis.append("商机留资较少，建议优化前3秒钩子增强吸睛度")

    return {
        "total_score": total_score,
        "tier": tier,
        "tier_label": tier_label,
        "radar": {
            "data_completeness": round(comp_score, 1),
            "media_richness": round(media_score, 1),
            "matrix_penetration": round(matrix_score, 1),
            "operational_review": round(review_score, 1),
            "inquiry_conversion": round(conv_score, 1),
        },
        "diagnosis": diagnosis,
    }


def _recalculate_profile_completeness(profile):
    required = ["customer_name", "phone", "category", "title", "intent"]
    optional = [
        "wechat_id", "area", "price", "address", "transaction_method", "id_card",
        "建议适种模型", "基础工程成本测算", "合规备案状态"
    ]
    fields = required + optional
    filled = len([
        key for key in fields
        if (_safe_text(profile.get(key)) and _safe_text(profile.get(key)) != "待核验客户")
        or (_safe_text(profile.get("resource_fields", {}).get(key)))
    ])
    resource_fields = profile.get("resource_fields") if isinstance(profile.get("resource_fields"), dict) else {}
    filled += min(10, len([value for value in resource_fields.values() if _safe_text(value)]))
    total = len(fields) + 10
    profile["data_completeness"] = round(filled / total * 100)
    # 同步更新五维健康度评分
    try:
        health = calculate_asset_health_score(profile)
        profile["asset_health"] = health
        profile["asset_health_score"] = health["total_score"]
        profile["asset_tier"] = health["tier"]
    except Exception:
        pass


def update_profile(profile_id, updates):
    rows = _read_jsonl(PROFILE_FILE)
    for row in rows:
        if row.get("id") == profile_id:
            # 🔥 P0 修复(2026-07-15): 使用系统字段黑名单，新增业务字段不再被静默丢弃。
            immutable = {
                "id", "ylh_id", "created_at", "source", "source_channel",
                "media_files", "media_paths", "screenshot_path", "original_filename",
                "feishu_record_id", "feishu_table_id", "feishu_table_name", "bitable_url",
                "miniprogram_ref", "public_media_count", "sensitive_media_count",
            }
            for key, val in (updates or {}).items():
                if key not in immutable and not str(key).startswith("_"):
                    # 仅跳过未提交字段；空字符串/null/空数组均代表明确清空。
                    row[key] = val
            row["updated_at"] = _now()
            if row.get("category") in TYPE_LABEL:
                row["category_label"] = TYPE_LABEL[row["category"]]
            _recalculate_profile_completeness(row)
            _write_jsonl(PROFILE_FILE, rows)
            return {"success": True, "profile": row}
    return {"success": False, "error": "未找到客户档案"}


def merge_profile_updates(profile_id, parsed_data, notes=""):
    rows = _read_jsonl(PROFILE_FILE)
    for row in rows:
        if row.get("id") != profile_id:
            continue
        simple_fields = ["customer_name", "phone", "wechat_id", "id_card", "title", "area", "price", "address", "transaction_method", "intent"]
        for key in simple_fields:
            value = _safe_text(parsed_data.get(key))
            if value and (not _safe_text(row.get(key)) or _safe_text(row.get(key)) in ["待核验客户", "微信截图客户需求"]):
                row[key] = value
        if _safe_text(parsed_data.get("address")):
            row["address"] = _safe_text(parsed_data.get("address"))
        if parsed_data.get("resource_fields") and isinstance(parsed_data.get("resource_fields"), dict):
            resource_fields = row.get("resource_fields") if isinstance(row.get("resource_fields"), dict) else {}
            for key, value in parsed_data["resource_fields"].items():
                if _safe_text(value):
                    resource_fields[key] = value
            row["resource_fields"] = resource_fields
        raw = _safe_text(parsed_data.get("raw_chat_text"))
        if raw and raw not in _safe_text(row.get("raw_chat_text")):
            row["raw_chat_text"] = (_safe_text(row.get("raw_chat_text")) + "\n\n【补充素材】\n" + raw).strip()
        if notes:
            row["operator_notes"] = (_safe_text(row.get("operator_notes")) + "\n" + notes).strip()
        row["feishu_status"] = "待同步：本地已补充"
        row["updated_at"] = _now()
        _recalculate_profile_completeness(row)
        _write_jsonl(PROFILE_FILE, rows)
        return {"success": True, "profile": row}
    return {"success": False, "error": "未找到客户档案"}


def upload_profile_supplement(profile_id, file_storage, notes="", file_classification=None):
    media_info = _save_uploaded_media(file_storage)
    classification = ""
    if isinstance(file_classification, dict):
        classification = file_classification.get("category") or file_classification.get("classification") or ""
    else:
        classification = file_classification or ""
    _apply_media_classification(media_info, classification)
    new_sha = _ensure_media_sha256(media_info)

    # 查档案并进行内容级别去重判断（按 SHA-256）
    rows = _read_jsonl(PROFILE_FILE)
    target_row = next((r for r in rows if r.get("id") == profile_id), None)
    if not target_row:
        try:
            Path(media_info.get("path", "")).unlink(missing_ok=True)
        except Exception:
            pass
        return {"success": False, "error": "未找到客户档案"}

    existing_mf = target_row.get("media_files") or []
    is_dup, dup_item = _is_media_duplicate(media_info.get("path"), new_sha, existing_mf)
    if is_dup:
        # 重复素材：物理删除新存的冗余文件，避免占用磁盘与生成重复卡片
        try:
            p_obj = Path(media_info.get("path", ""))
            if p_obj.exists() and p_obj.is_file():
                p_obj.unlink()
        except Exception:
            pass
        # 若新上传指定了分类且原有记录未完善，同步更新
        if classification and dup_item and dup_item.get("classification") != classification:
            _apply_media_classification(dup_item, classification)
            _refresh_profile_media_security_counts(target_row)
            for idx, r in enumerate(rows):
                if r.get("id") == profile_id:
                    rows[idx] = target_row
                    break
            _write_jsonl(PROFILE_FILE, rows)
        orig_name = media_info.get("original_filename") or "该素材"
        return {
            "success": True,
            "duplicate": True,
            "profile": target_row,
            "message": f"素材「{orig_name}」与已有素材内容完全一致，已自动去重避免重复入库。"
        }

    # 门禁 1：系统开发与管理工作台截屏拦截（防误选本地软件截图污染客户档案）
    if media_info.get("media_type") == "image":
        try:
            import pytesseract
            from PIL import Image
            txt = pytesseract.image_to_string(Image.open(media_info["path"]), lang="chi_sim+eng")
            clean_txt = re.sub(r"[^a-zA-Z0-9\u4e00-\u9fa5]", "", txt.lower())
            wb_kws = ["8899", "3080", "agritech", "localhost", "deepseekharness", "安全水闸", "仅刷新当前页签", "业务统筹", "视频工作台", "resourcemedia"]
            hit = [kw for kw in wb_kws if kw in clean_txt]
            if hit:
                Path(media_info["path"]).unlink(missing_ok=True)
                return {
                    "success": False,
                    "error": f"【误传拦截】检测到图片包含本地系统工作台界面特征（{hit[0]}），非农业产业资产素材，已自动拦截并丢弃。"
                }
        except Exception:
            pass

    # 非重复素材，正常进行 OCR/解析与数据合并
    data = _parse_saved_media(media_info, notes)
    result = merge_profile_updates(profile_id, data, notes)
    if result.get("success"):
        profile = result["profile"]

        # 门禁 2：规范资产归档迁移（由 ~/.openclaw 临时池搬迁到 Documents 专属资产目录）
        ylh_id = str(profile.get("ylh_id") or "").strip()
        if ylh_id:
            asset_open = resolve_asset_open_path("asset", ylh_id)
            if asset_open.get("success") and asset_open.get("path"):
                asset_dir = Path(asset_open["path"])
                is_sensitive = bool(media_info.get("is_sensitive"))
                m_type = str(media_info.get("media_type") or "")
                if is_sensitive:
                    target_folder = _secure_sensitive_dir(asset_dir)
                elif m_type == "video":
                    target_folder = asset_dir / "01_公开多媒体素材" / "videos"
                else:
                    target_folder = asset_dir / "01_公开多媒体素材" / "images"

                target_folder.mkdir(parents=True, exist_ok=True)
                orig_name = Path(media_info.get("original_filename") or Path(media_info["path"]).name).name
                clean_name = f"{ylh_id}_补充_{orig_name}" if not orig_name.startswith(ylh_id) else orig_name
                dest_path = target_folder / clean_name
                if dest_path.exists():
                    dest_path = target_folder / f"{dest_path.stem}_{datetime.now().strftime('%H%M%S')}{dest_path.suffix}"
                try:
                    import shutil
                    shutil.move(media_info["path"], dest_path)
                    media_info["path"] = str(dest_path)
                    media_info["name"] = dest_path.name
                    media_info["original_filename"] = dest_path.name
                except Exception:
                    pass
                else:
                    if not is_sensitive:
                        # 对外素材进了 videos/images 后自动分进四个制作批次（后台跑，连传多个只跑一次）
                        try:
                            import resource_batches
                            resource_batches.schedule_sync(ylh_id)
                        except Exception as exc:
                            print(f"[resource_batches] {ylh_id} 自动分批未启动: {exc}")

        profile.setdefault("media_paths", [])
        profile.setdefault("media_files", [])
        if media_info.get("path") not in profile["media_paths"]:
            profile["media_paths"].append(media_info.get("path"))
        profile["media_files"].append(media_info)
        _refresh_profile_media_security_counts(profile)
        rows = _read_jsonl(PROFILE_FILE)
        for idx, row in enumerate(rows):
            if row.get("id") == profile_id:
                rows[idx] = profile
                break
        _write_jsonl(PROFILE_FILE, rows)
        # 补充完成后自动同步到飞书多维表
        feishu_result = _auto_sync_to_feishu(profile_id)
        result["feishu_sync"] = feishu_result
        if feishu_result.get("profile"):
            result["profile"] = feishu_result["profile"]
    return result


def delete_profile(profile_id):
    rows = _read_jsonl(PROFILE_FILE)
    kept = [row for row in rows if row.get("id") != profile_id]
    if len(kept) == len(rows):
        return {"success": False, "error": "未找到客户档案"}
    _write_jsonl(PROFILE_FILE, kept)
    _append_log({"event": "profile_deleted", "profile_id": profile_id})
    return {"success": True, "deleted": True, "id": profile_id}


def delete_profile_media_file(path):
    """从所有档案中删除指定的媒体文件路径，并删除物理文件（如果存在）。"""
    if not path:
        return {"success": False, "error": "路径为空"}
    clean_p = _safe_text(path)
    rows = _read_jsonl(PROFILE_FILE)
    modified = False
    for row in rows:
        mf = row.get("media_files")
        if isinstance(mf, list):
            orig_len = len(mf)
            new_mf = [m for m in mf if _safe_text(m.get("path") if isinstance(m, dict) else m) != clean_p]
            if len(new_mf) != orig_len:
                row["media_files"] = new_mf
                modified = True
                _refresh_profile_media_security_counts(row)
        mp = row.get("media_paths")
        if isinstance(mp, list):
            orig_len = len(mp)
            new_mp = [p for p in mp if _safe_text(p) != clean_p]
            if len(new_mp) != orig_len:
                row["media_paths"] = new_mp
                modified = True
    if modified:
        _write_jsonl(PROFILE_FILE, rows)
    # 尝试删除物理文件
    try:
        p_obj = Path(clean_p)
        if p_obj.exists() and p_obj.is_file():
            p_obj.unlink()
    except Exception:
        pass
    # 删的是对外素材：重新同步分批，清单和批次文件夹跟着去掉这一条
    if "01_公开多媒体素材" in clean_p:
        m = re.search(r"YLH[A-Z]*\d+", clean_p)
        if m:
            try:
                import resource_batches
                resource_batches.schedule_sync(m.group(0))
            except Exception as exc:
                print(f"[resource_batches] 删除后分批同步未启动: {exc}")
    return {"success": True, "path": clean_p, "modified": modified}


def _bitable_headers(client):
    token = client._get_tenant_access_token()
    if not token:
        return None
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"}


def get_bitable_tables(app_token=None):
    app_token = (app_token or resource_bitable_app_token() or "").strip()
    if not app_token:
        return {"success": False, "error": "未配置产业资源多维表格。", "tables": []}
    if not os.environ.get("FEISHU_APP_ID") or not os.environ.get("FEISHU_APP_SECRET"):
        return {"success": False, "error": "缺少 FEISHU_APP_ID/FEISHU_APP_SECRET，无法读取飞书多维表格。", "tables": []}
    client = LarkAPI()
    headers = _bitable_headers(client)
    if not headers:
        return {"success": False, "error": "飞书授权失败。", "tables": []}
    url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables"
    try:
        resp = requests.get(url, headers=headers, timeout=20)
        data = resp.json()
        if data.get("code") == 0:
            return {"success": True, "tables": data.get("data", {}).get("items", [])}
        return {"success": False, "error": data.get("msg", "读取表列表失败"), "tables": []}
    except Exception as exc:
        return {"success": False, "error": str(exc), "tables": []}


def get_bitable_fields(app_token, table_id):
    client = LarkAPI()
    headers = _bitable_headers(client)
    if not headers:
        return {"success": False, "error": "飞书授权失败。", "fields": []}
    url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/fields"
    fields = []
    page_token = ""
    try:
        # 飞书默认每页最多返回 100 列，超过时必须翻页，否则后面的列会被当成不存在
        while True:
            params = {"page_size": 100}
            if page_token:
                params["page_token"] = page_token
            resp = requests.get(url, headers=headers, params=params, timeout=20)
            data = resp.json()
            if data.get("code") != 0:
                return {"success": False, "error": data.get("msg", "读取字段失败"), "fields": []}
            payload = data.get("data", {}) or {}
            fields.extend(payload.get("items", []) or [])
            page_token = payload.get("page_token") or ""
            if not payload.get("has_more") or not page_token:
                return {"success": True, "fields": fields}
    except Exception as exc:
        return {"success": False, "error": str(exc), "fields": []}


def dump_bitable_schema(app_token=None):
    """一次性拉取指定多维表 app 里所有表 + 每张表所有列名/类型的调试接口。

    返回结构化 JSON，供调试对齐字段命名。不做任何写入。
    """
    app_token = (app_token or resource_bitable_app_token() or "").strip()
    tables_res = get_bitable_tables(app_token)
    if not tables_res.get("success"):
        return {"success": False, "error": tables_res.get("error", "读取表列表失败"), "tables": []}
    tables = tables_res.get("tables") or []
    # 飞书 field type 枚举（常用值 → 人类可读名）
    type_labels = {
        1: "文本", 2: "数字", 3: "单选", 4: "多选", 5: "日期",
        7: "复选框", 11: "人员", 13: "电话号码", 15: "超链接", 17: "附件",
        18: "关联", 19: "查找引用", 20: "公式", 21: "双向关联", 22: "地理位置",
        23: "群组", 1001: "创建时间", 1002: "最后更新时间", 1003: "创建人", 1004: "修改人",
        1005: "自动编号",
    }
    out = []
    for t in tables:
        tid = t.get("table_id")
        name = t.get("name")
        fields_res = get_bitable_fields(app_token, tid)
        fields = fields_res.get("fields") or []
        clean_fields = []
        for f in fields:
            ftype = f.get("type")
            entry = {
                "field_name": f.get("field_name"),
                "type": ftype,
                "type_label": type_labels.get(ftype, str(ftype)),
            }
            # 单选/多选把选项列出来
            options = ((f.get("property") or {}).get("options") or [])
            if options:
                entry["options"] = [o.get("name") for o in options if isinstance(o, dict)]
            clean_fields.append(entry)
        out.append({
            "table_id": tid,
            "table_name": name,
            "field_count": len(clean_fields),
            "fields": clean_fields,
        })
    return {
        "success": True,
        "app_token": app_token,
        "table_count": len(out),
        "tables": out,
    }


# 已知有效的飞书列名白名单（每张表的"本来就该有"的列）
# 用于识别哪些是被自动建列逻辑污染的孤儿列
_ORPHAN_CLEANUP_KEEP_HINTS = (
    # 通用系统列
    "标题", "编号", "业主姓名", "电话", "身份证号", "微信", "详细地址",
    "所在省份", "所在城市", "所在区县", "所在乡镇",
    "面积（亩）", "租金（元/年/亩）", "转让费（万元）", "流转主体", "流转/交易方式", "流转意向",
    "产业类型", "产业用途", "状态", "来源",
    "权证起始年月", "权证终止年月", "信息有效期限", "录入日期",
    "交通条件描述", "周边环境描述", "信息备注",
    "资源影像资料", "资源 Record ID",
    "基本情况", "基本信息",
    # 土地专属
    "土质类型", "地块形状", "平整度", "土质肥力", "道路情况", "主干道距离", "通行条件",
    "水源保障", "电力保障", "排灌情况", "管理设施", "市场优势", "交通优势",
    "地块分布", "地形特点", "政策支持", "纯大棚面积（亩）",
    # 水域专属
    "水域类型", "水体质量", "水深范围", "水源来源", "养殖品种", "配套设施",
    "鱼塘/池塘个数", "平均每个鱼塘面积（亩）", "平均水深（米）", "基础设施", "适合用途",
    "当前经营状况", "当前用途", "周边可利用土地面积", "是否允许投喂饲料", "是否有养殖许可证",
    # 农房专属
    "建筑面积（㎡）", "占地面积（㎡）", "房屋结构", "楼层", "房屋用途", "装修程度", "产权类型",
    "周边环境", "权属情况", "房屋类型", "建造年代", "房间数量", "房屋朝向", "装修情况",
    "家具家电", "环境特点", "用途限制", "是否可改建", "可种土地面积（亩）", "可用鱼塘面积（亩）",
    # 田园农场专属
    "农场类型", "土地性质", "流转方式", "整体规划", "现有业态", "土地类型",
    "种植区面积（亩）", "娱乐区面积（平方米）", "建筑区面积（平方米）", "设施设备",
    "农场配套", "客户群体", "目标用途", "转让内容",
    # 农业设施专属
    "设施类型", "设施结构", "设施材质", "设施状态", "建设年份", "规格尺寸",
    "环境条件", "当前使用状态", "适合产业类型", "可改造性",
    "温室/大棚类型", "温室/大棚骨架材料", "温室/大棚覆盖材料",
    "温室/大棚顶高（米）", "温室/大棚肩高（米）", "温室/大棚个数",
    "温室/大棚跨度（米）", "温室/大棚配置", "温室/大棚既往种植作物",
    "温室/大棚适合种植类型", "温室/大棚已使用年限（年）",
    "冷库类型", "冷库容量", "冷库温度范围", "冷库制冷方式",
    "标准化圈舍数量（栋）", "可一次养殖数量", "自动化水平", "父记录", "图片视频",
    # 需求专属
    "类型", "面积需求（亩）", "预算范围", "意向区域", "紧急程度",
    "需求描述", "需土地类型", "期望区域", "需使用年限（年）", "保证金金额（元）",
    "计划用途", "设施要求", "设施要求其他", "环境条件要求", "政策/环保要求", "合作模式",
)


def _looks_like_orphan_column(field_name, table_fields_snapshot):
    """启发式判定：这个列名是不是被自动建列逻辑污染出来的孤儿列。

    - 列名与白名单里某列语义上重复（比如"使用状态" vs "当前使用状态"）
    - 列名是英文 key（endYear/startYear/validUntil）本该是文本列被建成单选
    - 列名带（万元）（元/亩/年）等单位但同表另有更简洁的合并列
    """
    if not field_name:
        return False
    n = _normalize_field_name(field_name)
    # 英文小驼峰 key 直接判定孤儿
    if re.match(r"^[a-z][a-zA-Z]{2,}$", field_name):
        return True
    # 与已知保留列前缀重合但更长（如"使用状态"是"当前使用状态"的截断）
    for keep in _ORPHAN_CLEANUP_KEEP_HINTS:
        k_norm = _normalize_field_name(keep)
        if not k_norm:
            continue
        if n == k_norm:
            return False  # 完全同名 = 正规列
    # 特殊：转让费（最低/最高）（万元）—— 表里应该只有合并的"转让费（万元）"
    if "转让费" in field_name and ("最低" in field_name or "最高" in field_name):
        # 检查同表是否已有"转让费（万元）"
        for other in table_fields_snapshot:
            if _normalize_field_name(other) == _normalize_field_name("转让费（万元）"):
                return True
    # 特殊：土地租金（元/亩/年）—— 表里应该只有"租金（元/年/亩）"
    if _normalize_field_name(field_name) == _normalize_field_name("土地租金（元/亩/年）"):
        for other in table_fields_snapshot:
            if _normalize_field_name(other) in (
                _normalize_field_name("租金（元/年/亩）"),
                _normalize_field_name("租金（元/亩/年）"),
            ):
                return True
    # 特殊：单纯"使用状态"是英文 currentUsageStatus 的错译
    if field_name in ("使用状态", "环境状况"):
        return True
    return False


def scan_orphan_columns(app_token=None):
    """扫描 7 张表，识别每张表里可能的孤儿列。dry-run，不删除任何东西。"""
    app_token = (app_token or resource_bitable_app_token() or "").strip()
    schema = dump_bitable_schema(app_token)
    if not schema.get("success"):
        return schema
    report = []
    for t in schema.get("tables") or []:
        names_in_table = [f.get("field_name") for f in t.get("fields") or []]
        orphans = []
        for f in t.get("fields") or []:
            name = f.get("field_name")
            if _looks_like_orphan_column(name, names_in_table):
                orphans.append({
                    "field_name": name,
                    "type": f.get("type"),
                    "type_label": f.get("type_label"),
                })
        report.append({
            "table_id": t.get("table_id"),
            "table_name": t.get("table_name"),
            "orphan_count": len(orphans),
            "orphans": orphans,
        })
    return {"success": True, "app_token": app_token, "report": report}


def delete_bitable_columns(table_id, field_names, app_token=None):
    """真的从飞书表里删除指定列（不可逆）。field_names 是列名字符串列表。"""
    if not table_id or not field_names:
        return {"success": False, "error": "table_id 与 field_names 必填"}
    app_token = (app_token or resource_bitable_app_token() or "").strip()
    client = LarkAPI()
    headers = _bitable_headers(client)
    if not headers:
        return {"success": False, "error": "飞书授权失败"}
    # 需要先拿 field_id 才能删
    fields_res = get_bitable_fields(app_token, table_id)
    if not fields_res.get("success"):
        return {"success": False, "error": fields_res.get("error", "读取字段失败")}
    field_map = {f.get("field_name"): f.get("field_id") for f in fields_res.get("fields") or [] if f.get("field_id")}
    deleted, errors = [], []
    for name in field_names:
        fid = field_map.get(name)
        if not fid:
            errors.append({"name": name, "error": "未找到 field_id"})
            continue
        url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/fields/{fid}"
        try:
            resp = requests.delete(url, headers=headers, timeout=15)
            data = resp.json()
            if data.get("code") == 0:
                deleted.append(name)
            else:
                errors.append({"name": name, "error": data.get("msg", "删除失败"), "raw": data})
        except Exception as exc:
            errors.append({"name": name, "error": str(exc)})
    return {"success": True, "deleted": deleted, "errors": errors, "deleted_count": len(deleted)}


def _pick_table_for_profile(app_token, profile, preferred_table_id=""):
    """按显式表或建档类型选表。对不上就返回 None，不把档案写进列表里的第一张表。"""
    tables_res = get_bitable_tables(app_token)
    tables = tables_res.get("tables") or []
    preferred_table_id = str(preferred_table_id or "").strip()
    if preferred_table_id:
        table = next((t for t in tables if t.get("table_id") == preferred_table_id), None)
        if table:
            return table
    target_name = TYPE_TABLE_NAME.get((profile or {}).get("category"))
    if not target_name:
        return None
    return next((t for t in tables if t.get("name") == target_name), None)


def _safe_feishu_name(value, fallback="未命名"):
    text = _safe_text(value) or fallback
    text = re.sub(r"[\\/:*?\"<>|\r\n\t]+", "_", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    return text[:120] or fallback


def _feishu_drive_folder_url(folder_token):
    domain = os.environ.get("FEISHU_DRIVE_DOMAIN", DEFAULT_FEISHU_DRIVE_DOMAIN).rstrip("/")
    return f"{domain}/drive/folder/{folder_token}"


def _ensure_bitable_media_field(app_token, table_id, headers, field_schema_map, field_name=RESOURCE_MEDIA_BITABLE_FIELD_NAME):
    if field_name in field_schema_map:
        return {"success": True, "created": False, "field": field_schema_map[field_name], "field_schema_map": field_schema_map}
    url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/fields"
    try:
        resp = requests.post(url, headers=headers, json={"field_name": field_name, "type": 17}, timeout=20)
        data = resp.json()
        if data.get("code") != 0:
            return {"success": False, "error": data.get("msg", f"创建{field_name}字段失败"), "raw": data, "field_schema_map": field_schema_map}
        fields_res = get_bitable_fields(app_token, table_id)
        refreshed = {item.get("field_name"): item for item in fields_res.get("fields", []) if item.get("field_name")}
        return {"success": True, "created": True, "field": refreshed.get(field_name), "field_schema_map": refreshed or field_schema_map}
    except Exception as exc:
        return {"success": False, "error": str(exc), "field_schema_map": field_schema_map}


def _ensure_bitable_url_field(app_token, table_id, headers, field_schema_map, field_name=LEGACY_MEDIA_BITABLE_FIELD_NAME):
    if field_name in field_schema_map:
        return {"success": True, "created": False, "field": field_schema_map[field_name], "field_schema_map": field_schema_map}
    url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/fields"
    try:
        resp = requests.post(url, headers=headers, json={"field_name": field_name, "type": 15}, timeout=20)
        data = resp.json()
        if data.get("code") != 0:
            return {"success": False, "error": data.get("msg", f"创建{field_name}字段失败"), "raw": data, "field_schema_map": field_schema_map}
        fields_res = get_bitable_fields(app_token, table_id)
        refreshed = {item.get("field_name"): item for item in fields_res.get("fields", []) if item.get("field_name")}
        return {"success": True, "created": True, "field": refreshed.get(field_name), "field_schema_map": refreshed or field_schema_map}
    except Exception as exc:
        return {"success": False, "error": str(exc), "field_schema_map": field_schema_map}


# 自动建列所需：字段中文名 → 类型推断规则
# 参考飞书多维表格字段类型枚举：1=多行文本 2=数字 3=单选 4=多选 5=日期 7=复选 11=人员 15=超链接 17=附件
# 见 https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/bitable-v1/app-table-field/field-type
_BITABLE_NUMBER_KEY_HINTS = (
    "面积", "顶高", "肩高", "跨度", "水深", "已使用年限", "年限", "圈舍数量",
    "转让费", "土地租金", "使用年限", "需求面积", "预算", "个数", "数量",
    "冷库容量", "温度", "养殖数量",
)
_BITABLE_MULTI_KEY_HINTS = (
    "产业类型", "产业用途", "水源保障", "电力保障", "排灌情况", "管理设施",
    "市场优势", "交通优势", "地块分布", "地形特点", "政策支持",
    "水源来源", "基础设施", "配套设施", "适合用途",
    "家具家电", "房屋类型", "房屋现状", "用途限制", "环境特点", "周边设施",
    "现有业态", "土地类型", "设施设备", "农场配套", "客户群体", "目标用途",
    "目前经营状况", "转让内容",
    "适合产业类型", "温室/大棚配置", "温室/大棚适合种植类型", "冷库制冷方式", "自动化水平",
    "需土地类型", "计划用途", "设施要求", "政策/环保要求", "合作模式",
)


def _infer_bitable_field_type(field_name: str, value) -> int:
    """按字段名/值类型推断飞书列的合适类型。默认多行文本(1)。"""
    name = _safe_text(field_name)
    # 值是列表 → 大概率多选
    if isinstance(value, (list, tuple)):
        return 4
    # 名称含数字关键字 → 数字列
    for hint in _BITABLE_NUMBER_KEY_HINTS:
        if hint in name:
            return 2
    # 特殊：附件字段（与 _ensure_bitable_media_field 保持一致）
    if name == RESOURCE_MEDIA_BITABLE_FIELD_NAME:
        return 17
    if name == LEGACY_MEDIA_BITABLE_FIELD_NAME:
        return 15
    # 多选特征
    for hint in _BITABLE_MULTI_KEY_HINTS:
        if hint in name:
            return 4
    # 单值枚举短词（长度 <= 12）
    text_value = _safe_text(value)
    if text_value and len(text_value) <= 12 and "，" not in text_value and "、" not in text_value:
        return 3
    return 1


def _normalize_field_name(name: str) -> str:
    """字段名归一化：忽略全/半角括号、忽略空格、忽略末尾常见单位后缀。

    用于建列前判断"表头里是否已存在等价列"，避免"面积（亩）"和"面积(亩)"、
    "转让费（万元）"和"转让费（最低）（万元）"这类差异导致重复建列。
    """
    if not name:
        return ""
    text = str(name).strip()
    # 全角括号 → 半角
    text = text.replace("（", "(").replace("）", ")").replace("／", "/")
    # 全角空格 & 各类空白 → 无
    text = re.sub(r"\s+", "", text)
    text = text.lower()
    return text


def _find_existing_field(field_schema_map, wanted_name):
    """在飞书表头里找一个与 wanted_name 等价的列名（考虑归一化）。找到返回真实列名，否则返回空。"""
    if wanted_name in field_schema_map:
        return wanted_name
    normalized = _normalize_field_name(wanted_name)
    if not normalized:
        return ""
    # 精确归一化命中
    for existing in field_schema_map:
        if _normalize_field_name(existing) == normalized:
            return existing
    # 前缀命中：alias 是"转让费(最低)(万元)" 而飞书里叫"转让费(万元)" —— 视为已存在，避免重复建
    for existing in field_schema_map:
        e_norm = _normalize_field_name(existing)
        # 只要归一化后的一个是另一个的前缀，就认为是同一列（比如"转让费(最低)"是"转让费"的扩展；
        # 或"面积(亩)"就是"面积"）
        if e_norm and (normalized.startswith(e_norm) or e_norm.startswith(normalized)):
            # 但要避免把"面积"匹配到"平均每个鱼塘面积"这种情况：两者互不为前缀，只有长度接近才算
            if abs(len(e_norm) - len(normalized)) <= 8:
                return existing
    return ""


def _ensure_bitable_scalar_field(app_token, table_id, headers, field_schema_map, field_name, sample_value=None):
    """确保飞书多维表格里存在指定列名；缺失就自动建，成功后刷新 field_schema_map。

    幂等策略：建列前用 _find_existing_field 做归一化比对，避免因括号全/半角、空格、
    单位后缀差异导致同一含义列被重复建。
    """
    if not field_name:
        return {"success": True, "created": False, "field_schema_map": field_schema_map}
    hit = _find_existing_field(field_schema_map, field_name)
    if hit:
        return {"success": True, "created": False, "hit_existing": hit, "field_schema_map": field_schema_map}
    field_type = _infer_bitable_field_type(field_name, sample_value)
    url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/fields"
    payload = {"field_name": field_name, "type": field_type}
    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=20)
        data = resp.json()
        if data.get("code") != 0:
            return {"success": False, "error": data.get("msg", f"创建列 {field_name} 失败"), "raw": data, "field_schema_map": field_schema_map}
        fields_res = get_bitable_fields(app_token, table_id)
        refreshed = {item.get("field_name"): item for item in fields_res.get("fields", []) if item.get("field_name")}
        return {"success": True, "created": True, "type": field_type, "field_schema_map": refreshed or field_schema_map}
    except Exception as exc:
        return {"success": False, "error": str(exc), "field_schema_map": field_schema_map}


_BITABLE_PRIVATE_FIELD_WORDS = ("电话", "手机", "微信号", "身份证")


def _is_private_bitable_field(name):
    """resource_fields 里的联系方式不走脱敏，一律不同步到飞书多维表。"""
    return any(word in str(name or "") for word in _BITABLE_PRIVATE_FIELD_WORDS)


def _collect_bitable_target_columns(profile):
    """列出 profile 需要写入飞书多维表格的所有列名（应用 BITABLE_FIELD_ALIASES 转换），并附一个样值用于类型推断。"""
    targets = []
    def push(name, value):
        aliased = BITABLE_FIELD_ALIASES.get(name, name)
        if aliased and value not in (None, "", []):
            targets.append((aliased, value))
    # 基础字段
    push("ylh_id", profile.get("ylh_id"))
    push("customer_name", profile.get("customer_name"))
    push("phone", profile.get("phone"))
    push("wechat_id", profile.get("wechat_id"))
    push("id_card", profile.get("id_card"))
    push("area", profile.get("area"))
    push("price", profile.get("price"))
    push("address", profile.get("address"))
    push("transaction_method", profile.get("transaction_method"))
    targets.append(("标题", _safe_text(profile.get("title"))))
    targets.append(("来源", "微信"))
    targets.append(("信息备注", profile.get("intent") or ""))
    # resource_fields passthrough
    for key, value in (profile.get("resource_fields") or {}).items():
        if _is_private_bitable_field(key):
            continue
        push(key, value)
    return targets


def _ensure_bitable_columns_for_profile(profile, headers, app_token, table_id, field_schema_map):
    """对齐 profile 需要写的所有列：缺失的自动建列。返回刷新后的 field_schema_map + 建列日志。"""
    created = []
    errors = []
    for name, value in _collect_bitable_target_columns(profile):
        if name in field_schema_map:
            continue
        res = _ensure_bitable_scalar_field(app_token, table_id, headers, field_schema_map, name, sample_value=value)
        field_schema_map = res.get("field_schema_map") or field_schema_map
        if res.get("created"):
            created.append({"name": name, "type": res.get("type")})
        elif not res.get("success"):
            errors.append({"name": name, "error": res.get("error", "")})
    return {
        "field_schema_map": field_schema_map,
        "created": created,
        "errors": errors,
    }


def _create_feishu_folder(headers, name, parent_folder_token):
    """在飞书云盘指定父目录下创建一个子文件夹，用于承载单个客户的可发布素材。"""
    url = "https://open.feishu.cn/open-apis/drive/v1/files/create_folder"
    try:
        resp = requests.post(url, headers=headers, json={"name": name, "folder_token": parent_folder_token}, timeout=20)
        data = resp.json()
        if data.get("code") == 0:
            token = data.get("data", {}).get("token", "")
            url = data.get("data", {}).get("url") or _feishu_drive_folder_url(token)
            return {"success": True, "folder_token": token, "url": url, "raw": data}
        return {"success": False, "error": data.get("msg", "创建飞书云盘文件夹失败"), "raw": data}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def _upload_file_to_feishu_drive(headers, file_path, folder_token, file_name=""):
    p = Path(file_path)
    if not p.exists() or not p.is_file():
        return {"success": False, "error": f"本地文件不存在: {file_path}"}
    upload_headers = {k: v for k, v in headers.items() if k.lower() != "content-type"}
    target_name = _safe_feishu_name(file_name or p.name, fallback=p.name)
    try:
        with p.open("rb") as f:
            files = {"file": (target_name, f, "application/octet-stream")}
            data = {
                "file_name": target_name,
                "parent_type": "explorer",
                "parent_node": folder_token,
                "size": str(p.stat().st_size),
            }
            resp = requests.post(
                "https://open.feishu.cn/open-apis/drive/v1/files/upload_all",
                headers=upload_headers,
                data=data,
                files=files,
                timeout=180,
            )
        result = resp.json()
        if result.get("code") == 0:
            payload = result.get("data", {})
            return {
                "success": True,
                "file_token": payload.get("file_token", ""),
                "url": payload.get("url", ""),
                "name": target_name,
            }
        return {"success": False, "error": result.get("msg", "上传飞书云盘失败"), "raw": result, "name": target_name}
    except Exception as exc:
        return {"success": False, "error": str(exc), "name": target_name}


def _upload_file_to_feishu_bitable(headers, file_path, app_token, file_name=""):
    p = Path(file_path)
    if not p.exists() or not p.is_file():
        return {"success": False, "error": f"本地文件不存在: {file_path}"}
    upload_headers = {k: v for k, v in headers.items() if k.lower() != "content-type"}
    target_name = _safe_feishu_name(file_name or p.name, fallback=p.name)
    suffix = p.suffix.lower()
    is_image = suffix in {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".heic"}
    parent_type = "bitable_image" if is_image else "bitable_file"
    try:
        with p.open("rb") as f:
            files = {"file": (target_name, f, "application/octet-stream")}
            data = {
                "file_name": target_name,
                "parent_type": parent_type,
                "parent_node": app_token,
                "size": str(p.stat().st_size),
            }
            resp = requests.post(
                "https://open.feishu.cn/open-apis/drive/v1/medias/upload_all",
                headers=upload_headers,
                data=data,
                files=files,
                timeout=180,
            )
        result = resp.json()
        if result.get("code") == 0:
            payload = result.get("data", {})
            return {
                "success": True,
                "file_token": payload.get("file_token", ""),
                "url": payload.get("url", ""),
                "name": target_name,
                "parent_type": parent_type,
            }
        return {"success": False, "error": result.get("msg", "上传飞书多维表格附件素材失败"), "raw": result, "name": target_name, "parent_type": parent_type}
    except Exception as exc:
        return {"success": False, "error": str(exc), "name": target_name, "parent_type": parent_type}


def _profile_media_items(profile, public_only=False):
    items = []
    seen = set()
    media_files = profile.get("media_files") if isinstance(profile.get("media_files"), list) else []
    for media in media_files:
        path = _safe_text(media.get("path") if isinstance(media, dict) else "")
        if not path or path in seen:
            continue
        # 🔥 P0 物理存在性校验：物理文件已删除时绝不返回死链
        try:
            if not Path(path).exists():
                continue
        except Exception:
            continue
        if isinstance(media, dict):
            classification = _normalize_media_classification(media.get("classification", "business"), media.get("original_filename", ""))
            _apply_media_classification(media, classification)
            if public_only and not media.get("sync_to_public_bitable", True):
                continue
            items.append({
                "path": path,
                "original_filename": _safe_text(media.get("original_filename")) or Path(path).name,
                "media_type": _safe_text(media.get("media_type")),
                "classification": media.get("classification", "business"),
                "classification_label": media.get("classification_label", "对外展示图"),
                "is_sensitive": bool(media.get("is_sensitive")),
                "public_visible": bool(media.get("public_visible", True)),
                "sync_to_public_bitable": bool(media.get("sync_to_public_bitable", True)),
            })
        else:
            # Unknown legacy media object shape: never expose to public sync by default.
            if public_only:
                continue
            classification = _infer_media_classification(Path(path).name)
            is_sensitive = classification in SENSITIVE_MEDIA_CLASSIFICATIONS or True
            items.append({"path": path, "original_filename": Path(path).name, "media_type": "", "classification": classification, "is_sensitive": is_sensitive, "public_visible": False, "sync_to_public_bitable": False})
        seen.add(path)
    if not public_only:
        for path in profile.get("media_paths") or []:
            path = _safe_text(path)
            if path and path not in seen:
                classification = _infer_media_classification(Path(path).name)
                items.append({"path": path, "original_filename": Path(path).name, "media_type": "", "classification": classification, "is_sensitive": True, "public_visible": False, "sync_to_public_bitable": False})
                seen.add(path)
        screenshot_path = _safe_text(profile.get("screenshot_path"))
        if screenshot_path and screenshot_path not in seen:
            classification = _infer_media_classification(Path(screenshot_path).name)
            items.append({"path": screenshot_path, "original_filename": Path(screenshot_path).name, "media_type": "", "classification": classification, "is_sensitive": True, "public_visible": False, "sync_to_public_bitable": False})
    return items


def _sync_profile_media_to_feishu(profile, headers, app_token=""):
    media_items = _profile_media_items(profile, public_only=False)
    public_media_items = _profile_media_items(profile, public_only=True)
    profile["public_media_count"] = len(public_media_items)
    profile["sensitive_media_count"] = max(0, len(media_items) - len(public_media_items))
    profile["has_sensitive_media"] = profile["sensitive_media_count"] > 0
    if not public_media_items:
        profile["feishu_media_files"] = []
        profile["feishu_bitable_media_files"] = []
        profile["feishu_media_uploaded_count"] = 0
        profile["feishu_bitable_media_uploaded_count"] = 0
        return {
            "success": True,
            "skipped": True,
            "sensitive_skipped_count": profile["sensitive_media_count"],
            "message": "没有可上传的公开图片视频素材（敏感材料已本地物理隔离，不上传飞书）。",
        }

    # 给 profile.media_files 补 sha256，并建立 path→sha256 索引，_profile_media_items 只返回精简副本
    path_to_sha = {}
    for mm in (profile.get("media_files") or []):
        if isinstance(mm, dict) and mm.get("path"):
            sha = _ensure_media_sha256(mm)
            if sha:
                path_to_sha[mm["path"]] = sha

    # 已上传到多维表附件的记录：既按 path 又按 sha256 建索引
    prev_bitable = profile.get("feishu_bitable_media_files") or []
    if not isinstance(prev_bitable, list):
        prev_bitable = []
    bitable_sha_index = {}  # sha256 -> {file_token, name, path}
    bitable_path_index = {}
    for item in prev_bitable:
        if not isinstance(item, dict) or not item.get("file_token"):
            continue
        if item.get("path"):
            bitable_path_index[item["path"]] = item
        if item.get("sha256"):
            bitable_sha_index[item["sha256"]] = item

    public_paths = {item.get("path") for item in public_media_items if item.get("path")}
    bitable_uploaded = []  # 本轮同步后完整的多维表附件清单
    bitable_errors = []
    if app_token:
        for idx, media in enumerate(public_media_items, start=1):
            path = media.get("path", "")
            if not path:
                continue
            sha = path_to_sha.get(path, "")
            # 复用条件：同 path 或同 sha256 之前已经上传过
            reused = bitable_path_index.get(path) or (bitable_sha_index.get(sha) if sha else None)
            if reused:
                # 挪一份带上当前 path/sha 的记录
                bitable_uploaded.append({
                    "path": path,
                    "sha256": sha or reused.get("sha256", ""),
                    "name": reused.get("name", Path(path).name),
                    "file_token": reused.get("file_token", ""),
                    "url": reused.get("url", ""),
                    "parent_type": reused.get("parent_type", ""),
                    "uploaded_at": reused.get("uploaded_at", _now()),
                    "reused": True,
                })
                continue
            suffix = Path(path).suffix or Path(media.get("original_filename", "")).suffix
            file_name = f"{idx:02d}_{media.get('original_filename') or Path(path).name}"
            if suffix and not file_name.lower().endswith(suffix.lower()):
                file_name += suffix
            upload_res = _upload_file_to_feishu_bitable(headers, path, app_token, file_name)
            if upload_res.get("success") and upload_res.get("file_token"):
                new_item = {
                    "path": path,
                    "sha256": sha,
                    "name": upload_res.get("name", file_name),
                    "file_token": upload_res.get("file_token", ""),
                    "url": upload_res.get("url", ""),
                    "parent_type": upload_res.get("parent_type", ""),
                    "uploaded_at": _now(),
                }
                bitable_uploaded.append(new_item)
                # 立刻加进索引，防止同一批里同 sha 再上传
                if sha:
                    bitable_sha_index[sha] = new_item
                bitable_path_index[path] = new_item
            else:
                bitable_errors.append({"path": path, "error": upload_res.get("error", "上传飞书多维表格附件失败"), "raw": upload_res.get("raw")})
        profile["feishu_bitable_media_files"] = bitable_uploaded

    folder_token = _safe_text(profile.get("feishu_media_folder_token"))
    folder_url = _safe_text(profile.get("feishu_media_folder_url"))
    folder_name = _safe_text(profile.get("feishu_media_folder_name"))
    if not folder_token:
        root_candidates = [
            os.environ.get("FEISHU_RESOURCE_MEDIA_ROOT_FOLDER_TOKEN"),
            os.environ.get("FEISHU_DRIVE_ROOT_FOLDER_TOKEN"),
            DEFAULT_MEDIA_ROOT_FOLDER_TOKEN,
            *FALLBACK_MEDIA_ROOT_FOLDER_TOKENS,
            "",
        ]
        root_candidates = _unique_keep_order([str(token).strip() for token in root_candidates if token is not None])
        folder_name = _safe_feishu_name(f"{profile.get('ylh_id', '')}_{profile.get('title', '')}", fallback=profile.get("ylh_id", "产业资源素材"))
        folder_res = {}
        tried_tokens = []
        for root_token in root_candidates:
            tried_tokens.append(root_token)
            folder_res = _create_feishu_folder(headers, folder_name, root_token)
            if folder_res.get("success"):
                break
        if not folder_res.get("success"):
            folder_res["tried_root_tokens"] = tried_tokens
            return folder_res
        folder_token = folder_res.get("folder_token", "")
        folder_url = folder_res.get("url", "")
        profile["feishu_media_folder_token"] = folder_token
        profile["feishu_media_folder_url"] = folder_url
        profile["feishu_media_folder_name"] = folder_name

    prev_drive = profile.get("feishu_media_files") or []
    if not isinstance(prev_drive, list):
        prev_drive = []
    drive_sha_index = {}
    drive_path_index = {}
    for item in prev_drive:
        if not isinstance(item, dict):
            continue
        if item.get("path"):
            drive_path_index[item["path"]] = item
        if item.get("sha256"):
            drive_sha_index[item["sha256"]] = item

    uploaded = []
    errors = []
    for idx, media in enumerate(public_media_items, start=1):
        path = media.get("path", "")
        if not path:
            continue
        sha = path_to_sha.get(path, "")
        reused = drive_path_index.get(path) or (drive_sha_index.get(sha) if sha else None)
        if reused:
            uploaded.append({
                "path": path,
                "sha256": sha or reused.get("sha256", ""),
                "name": reused.get("name", Path(path).name),
                "file_token": reused.get("file_token", ""),
                "url": reused.get("url", ""),
                "uploaded_at": reused.get("uploaded_at", _now()),
                "reused": True,
            })
            continue
        suffix = Path(path).suffix or Path(media.get("original_filename", "")).suffix
        file_name = f"{idx:02d}_{media.get('original_filename') or Path(path).name}"
        if suffix and not file_name.lower().endswith(suffix.lower()):
            file_name += suffix
        upload_res = _upload_file_to_feishu_drive(headers, path, folder_token, file_name)
        if upload_res.get("success"):
            new_item = {
                "path": path,
                "sha256": sha,
                "name": upload_res.get("name", file_name),
                "file_token": upload_res.get("file_token", ""),
                "url": upload_res.get("url", ""),
                "uploaded_at": _now(),
            }
            uploaded.append(new_item)
            if sha:
                drive_sha_index[sha] = new_item
            drive_path_index[path] = new_item
        else:
            errors.append({"path": path, "error": upload_res.get("error", "上传失败"), "raw": upload_res.get("raw")})

    profile["feishu_media_files"] = uploaded
    profile["feishu_media_folder_token"] = folder_token
    profile["feishu_media_folder_url"] = folder_url or _feishu_drive_folder_url(folder_token)
    profile["feishu_media_folder_name"] = folder_name or _safe_feishu_name(f"{profile.get('ylh_id', '')}_{profile.get('title', '')}")
    profile["feishu_media_upload_status"] = "已上传" if not errors and not bitable_errors else f"部分失败：云盘{len(errors)}个/多维表格附件{len(bitable_errors)}个"
    profile["feishu_media_uploaded_count"] = len(uploaded)
    profile["feishu_bitable_media_uploaded_count"] = len(bitable_uploaded)
    profile["updated_at"] = _now()
    return {
        "success": not errors and not bitable_errors,
        "folder_token": profile["feishu_media_folder_token"],
        "folder_url": profile["feishu_media_folder_url"],
        "folder_name": profile["feishu_media_folder_name"],
        "uploaded_count": len(uploaded),
        "bitable_uploaded_count": len(bitable_uploaded),
        "sensitive_skipped_count": profile.get("sensitive_media_count", 0),
        "errors": errors,
        "bitable_errors": bitable_errors,
    }


def _bitable_field_options(field_schema):
    options = ((field_schema or {}).get("property") or {}).get("options") or []
    names = []
    for option in options:
        name = _safe_text(option.get("name") if isinstance(option, dict) else option)
        if name:
            names.append(name)
    return names


def _extract_number(value):
    text = _safe_text(value).replace(",", "")
    if not text:
        return None
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        return None
    number = float(match.group(0))
    return int(number) if number.is_integer() else number


def _split_select_text(value):
    text = _safe_text(value)
    if not text:
        return []
    parts = re.split(r"[、,，/／;；\n\r\t\s]+|和|及|与", text)
    return [part.strip("：:（）()[]【】") for part in parts if part.strip("：:（）()[]【】")]


def _unique_keep_order(items):
    result = []
    seen = set()
    for item in items:
        if item and item not in seen:
            result.append(item)
            seen.add(item)
    return result


def _option_keyword_candidates(field_name, text):
    candidates = []
    if field_name == "设施类型" and any(kw in text for kw in ["大棚", "温室", "棚"]):
        candidates.append("温室大棚")
    if field_name == "来源" and "微信" in text:
        candidates.append("微信")
    if field_name == "状态" and any(kw in text for kw in ["待核验", "待同步", "待转", "转让", "出租"]):
        candidates.append("待转")
    if field_name == "温室/大棚骨架材料" and any(kw in text for kw in ["钢", "管", "镀锌"]):
        candidates.append("钢架")
    if field_name == "温室/大棚覆盖材料":
        if "膜" in text:
            candidates.append("塑料薄膜")
        if "阳光" in text or "pc" in text.lower():
            candidates.append("阳光板（PC板）")
        if "玻璃" in text:
            candidates.append("玻璃温室")
    if field_name == "通行条件":
        if any(kw in text for kw in ["挂车", "半挂"]):
            candidates.append("挂车可达")
        if any(kw in text for kw in ["农用", "农业车", "货车", "车可达", "道路"]):
            candidates.append("农用货车可达")
        if "三轮" in text:
            candidates.append("三轮车可达")
        if "人行" in text:
            candidates.append("人行山路")
        if "修路" in text:
            candidates.append("需要修路")
    if field_name == "配套设施":
        if "电" in text:
            candidates.append("电力")
        if "水" in text:
            candidates.append("水源")
        if any(kw in text for kw in ["路", "通行", "道路"]):
            candidates.append("道路")
        if "冷库" in text:
            candidates.append("冷库")
        if "仓储" in text or "库房" in text:
            candidates.append("仓储")
        if "监控" in text:
            candidates.append("监控")
    if field_name == "适合产业类型":
        if any(kw in text for kw in ["种植", "瓜菜", "蔬菜", "果蔬", "叶菜", "花卉", "育苗"]):
            candidates.append("种植")
        if "养殖" in text:
            candidates.append("养殖")
        if "加工" in text:
            candidates.append("加工")
        if any(kw in text for kw in ["仓储", "物流"]):
            candidates.append("仓储物流")
        if any(kw in text for kw in ["观光", "采摘"]):
            candidates.append("观光农业")
    if field_name == "温室/大棚配置":
        if any(kw in text for kw in ["喷", "灌", "滴灌", "挂喷"]):
            candidates.append("灌溉系统")
        if "通风" in text:
            candidates.append("通风系统")
        if "温控" in text:
            candidates.append("温控系统")
        if "遮阳" in text:
            candidates.append("遮阳系统")
        if "加热" in text:
            candidates.append("加热系统")
        if "补光" in text:
            candidates.append("补光系统")
        if "苗床" in text:
            candidates.append("苗床")
        if "种植槽" in text:
            candidates.append("种植槽")
    if field_name == "温室/大棚适合种植类型":
        if any(kw in text for kw in ["高档果蔬", "果蔬", "瓜菜", "蔬菜", "叶菜"]):
            candidates.append("高档果蔬")
        if "育苗" in text:
            candidates.append("育苗")
        if "花卉" in text:
            candidates.append("花卉")
        if "食用菌" in text or "菌" in text:
            candidates.append("食用菌")
        if any(kw in text for kw in ["观光", "采摘"]):
            candidates.append("观光采摘")
    return candidates


def _coerce_select_value(field_name, value, options, multiple=False):
    text = _safe_text(value)
    if not text:
        return [] if multiple else None

    parts = _split_select_text(text)
    if not parts:
        parts = [text]

    # 先匹配枚举选项；没匹配的自定义值也保留（避免"三相电、两相电"往返只剩"三相电"）
    matched = []
    for part in parts:
        hit = None
        for option in (options or []):
            if part == option or option in part or part in option:
                hit = option
                break
        matched.append(hit or part)
    # 再合并关键词命中项（BITABLE_OPTION_KEYWORDS 里的额外别名）
    matched.extend(_option_keyword_candidates(field_name, text))
    valid = _unique_keep_order([item for item in matched if _safe_text(item)])
    # 兜底：仍然只是空的但原文含"其他"选项，落到"其他"
    if not valid and options and "其他" in options and "其他" in text:
        valid = ["其他"]
    if multiple:
        return valid
    return valid[0] if valid else None


def _coerce_bitable_value(field_name, value, field_schema):
    field_type = (field_schema or {}).get("type")
    if field_type == 15:
        if isinstance(value, dict):
            link = _safe_text(value.get("link"))
            text = _safe_text(value.get("text")) or link
            return {"link": link, "text": text} if link else None
        text = _safe_text(value)
        return {"link": text, "text": text} if text.startswith("http") else None
    if field_type == 17:
        if isinstance(value, list):
            tokens = []
            for item in value:
                if isinstance(item, dict):
                    token = _safe_text(item.get("file_token"))
                else:
                    token = _safe_text(item)
                if token:
                    tokens.append({"file_token": token})
            return tokens or None
        if isinstance(value, dict):
            token = _safe_text(value.get("file_token"))
            return [{"file_token": token}] if token else None
        token = _safe_text(value)
        return [{"file_token": token}] if token else None
    if field_type == 2:
        return _extract_number(value)
    if field_type == 3:
        return _coerce_select_value(field_name, value, _bitable_field_options(field_schema), multiple=False)
    if field_type == 4:
        return _coerce_select_value(field_name, value, _bitable_field_options(field_schema), multiple=True)
    return _safe_text(value)


def _add_bitable_field(fields, field_schema_map, name, value, overwrite=False):
    """把 (name, value) 写入 fields dict：
    - 先按 BITABLE_FIELD_ALIASES 转换列名
    - 未命中飞书表头时回落到原始 name
    - 再未命中就用归一化匹配（忽略括号全/半角、空格、单位后缀差异）
    - 特殊：同一目标列被多次写入（如转让费最低/最高都指向"转让费（万元）"）时合并为一个字符串
    """
    aliased = BITABLE_FIELD_ALIASES.get(name, name)
    target = aliased if aliased in field_schema_map else name
    if target not in field_schema_map:
        # 归一化兜底（例如本地写"面积（亩）"但飞书列叫"面积(亩)" 半角括号）
        hit = _find_existing_field(field_schema_map, target)
        if hit:
            target = hit
    field_schema = field_schema_map.get(target)
    if not field_schema:
        return
    coerced = _coerce_bitable_value(target, value, field_schema)
    if coerced in [None, "", []]:
        return
    # 已存在同 target 值 & 类型是数字 —— 说明多个 alias 都指到同一列（转让费最低/最高）
    if target in fields and fields[target] not in [None, "", []] and not overwrite:
        old = fields[target]
        # 数字类合并成 "min-max"
        if field_schema.get("type") == 2 and isinstance(old, (int, float)) and isinstance(coerced, (int, float)):
            lo, hi = sorted([old, coerced])
            merged_text = f"{lo}-{hi}"
            # 飞书数字列写不下字符串；退化为取上限
            fields[target] = hi
            fields.setdefault("_bitable_range_hint", {})[target] = merged_text
            return
        # 文本类：追加拼接
        if isinstance(old, str) and isinstance(coerced, str) and coerced not in old:
            fields[target] = f"{old} / {coerced}"
            return
    if overwrite or target not in fields or fields.get(target) in [None, "", []]:
        fields[target] = coerced


def _bitable_attachment_values(profile):
    attachments = []
    seen = set()
    for item in profile.get("feishu_bitable_media_files") or profile.get("feishu_media_files") or []:
        if not isinstance(item, dict):
            continue
        token = _safe_text(item.get("file_token"))
        if token and token not in seen:
            attachments.append({"file_token": token})
            seen.add(token)
    return attachments


def _profile_to_bitable_fields(profile, field_schema_map):
    fields = {}
    safe = _sanitize_outbound_profile(profile, mask_contact=True, drop_id_card=True, truncate_address=True)
    _add_bitable_field(fields, field_schema_map, "ylh_id", safe.get("ylh_id", ""), overwrite=True)
    _add_bitable_field(fields, field_schema_map, "customer_name", safe.get("customer_name", ""), overwrite=True)
    _add_bitable_field(fields, field_schema_map, "phone", safe.get("phone", ""), overwrite=True)
    _add_bitable_field(fields, field_schema_map, "wechat_id", safe.get("wechat_id", ""), overwrite=True)
    _add_bitable_field(fields, field_schema_map, "标题", safe.get("title", ""), overwrite=True)
    _add_bitable_field(fields, field_schema_map, "area", safe.get("area", ""), overwrite=True)
    _add_bitable_field(fields, field_schema_map, "price", safe.get("price", ""), overwrite=True)
    _add_bitable_field(fields, field_schema_map, "address", safe.get("address", ""), overwrite=True)
    _add_bitable_field(fields, field_schema_map, "transaction_method", safe.get("transaction_method", ""), overwrite=True)
    _add_bitable_field(fields, field_schema_map, "来源", "微信", overwrite=True)
    _add_bitable_field(fields, field_schema_map, "状态", "待转", overwrite=False)
    _add_bitable_field(fields, field_schema_map, "信息备注", safe.get("generated_detail", "") or safe.get("intent", ""), overwrite=True)
    attachment_values = _bitable_attachment_values(profile)
    if attachment_values:
        _add_bitable_field(
            fields,
            field_schema_map,
            RESOURCE_MEDIA_BITABLE_FIELD_NAME,
            attachment_values,
            overwrite=True,
        )
    elif profile.get("feishu_media_folder_url"):
        _add_bitable_field(
            fields,
            field_schema_map,
            RESOURCE_MEDIA_BITABLE_FIELD_NAME,
            {"link": profile.get("feishu_media_folder_url", ""), "text": profile.get("feishu_media_folder_name", "") or RESOURCE_MEDIA_BITABLE_FIELD_NAME},
            overwrite=True,
        )

    resource_fields = safe.get("resource_fields") if isinstance(safe.get("resource_fields"), dict) else {}
    for key, value in resource_fields.items():
        if _is_private_bitable_field(key):
            continue
        if any(token in str(key) for token in ("身份证", "证件号", "id_card", "idCard")):
            continue
        _add_bitable_field(fields, field_schema_map, str(key), value, overwrite=True)
    return fields


def _find_bitable_record_by_ylh(app_token, table_id, headers, ylh_id):
    if not ylh_id:
        return ""
    # 多维表可能用不同列名承载业务编号，全部尝试匹配
    # （BITABLE_FIELD_ALIASES 里 ylh_id -> "编号"，但个别表可能命名为"YLH编号"/"业务编号"等）
    id_field_candidates = ("编号", "YLH编号", "业务编号", "资源编号", "YLH ID", "业务 ID", "ID")
    page_token = ""
    for _ in range(20):
        url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/records?page_size=100"
        if page_token:
            url += f"&page_token={page_token}"
        resp = requests.get(url, headers=headers, timeout=25)
        data = resp.json()
        if data.get("code") != 0:
            return ""
        payload = data.get("data", {})
        for item in payload.get("items", []):
            fields = item.get("fields") or {}
            for key in id_field_candidates:
                val = fields.get(key)
                # 飞书文本类字段可能返回 str 也可能返回 [{'text': '...'}]，都归一化
                if isinstance(val, list) and val:
                    val = val[0].get("text") if isinstance(val[0], dict) else val[0]
                if _safe_text(val) == ylh_id:
                    return item.get("record_id", "")
        if not payload.get("has_more"):
            break
        page_token = payload.get("page_token", "")
    return ""


def _call_text_model(prompt, temperature=0.35, timeout=45):
    try:
        import llm_router
        result = llm_router.complete(prompt, temperature=temperature, timeout=timeout)
        text = _safe_text((result or {}).get("text"))
        if text:
            return {"success": True, "text": text, "model": (result or {}).get("model")}
        return {"success": False, "error": (result or {}).get("error") or "三级模型链无输出"}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def _strip_markdown_decorations(text):
    """清洗 LLM 输出常见的 Markdown 装饰符（**加粗**/*斜体*/__/~~/``code``/首行 # 标题）。"""
    if not text:
        return ""
    s = str(text)
    s = re.sub(r"(?m)^\s{0,3}#{1,6}\s+", "", s)
    s = re.sub(r"```[\w+\-]*\s*\n?", "", s)
    s = s.replace("```", "")
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s, flags=re.S)
    s = re.sub(r"__(.+?)__", r"\1", s, flags=re.S)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", s, flags=re.S)
    s = re.sub(r"(?<!\w)_(?!\s)(.+?)(?<!\s)_(?!\w)", r"\1", s, flags=re.S)
    s = re.sub(r"~~(.+?)~~", r"\1", s, flags=re.S)
    s = re.sub(r"`([^`\n]+)`", r"\1", s)
    s = re.sub(r"\*{2,}", "", s)
    s = re.sub(r"(?<![\w])\*(?![\w])", "", s)
    s = re.sub(r"[ \t]+\n", "\n", s)
    return s.strip()


def _truncate_address_to_town(address: str) -> str:
    """把详细地址截断到镇/乡/街道一级，去掉村/组/坝/号/门牌等更细粒度。

    例如"四川省成都市双流区彭镇天民村九组" -> "四川省成都市双流区彭镇"
    "成都市新都区新繁街道叶家坝" -> "成都市新都区新繁街道"
    找不到镇/乡/街道时保留原文（防止误伤）。
    """
    text = _safe_text(address)
    if not text:
        return ""
    # 依次找镇/乡/街道的最后一次出现位置，截到那个字为止
    m = re.search(r"^(.*?(?:镇|乡|街道))", text)
    if m:
        return m.group(1)
    # 找不到镇级但至少到区/县
    m = re.search(r"^(.*?(?:区|县))", text)
    if m:
        return m.group(1)
    return text


def _extract_price_number(value) -> float:
    """从字符串价格中抠出数字，返回 float（0 或负数视为无值）。"""
    if value in (None, "", 0):
        return 0.0
    try:
        if isinstance(value, (int, float)):
            return float(value)
        m = re.search(r"(\d+(?:\.\d+)?)", str(value))
        return float(m.group(1)) if m else 0.0
    except Exception:
        return 0.0


def generate_profile_detail(profile_id, collected_fields=None):
    rows = _read_jsonl(PROFILE_FILE)
    profile = next((row for row in rows if row.get("id") == profile_id), None)
    if not profile:
        return {"success": False, "error": "未找到客户档案"}

    public_fields = []
    private_keys = {"customer_name", "phone", "wechat_id", "id_card", "raw_chat_text", "intent", "missing_fields"}
    # 内部管理字段，不进对外文案（权证起止/信息有效期 属于内部台账，不对外展示）
    excluded_keys = {"startYear", "endYear", "validUntil"}
    excluded_labels = {
        "权证起始年月", "权证终止年月", "权证起止年月",
        "信息有效期限", "有效期", "信息有效期",
    }
    for key in ["category_label", "title", "area", "price", "address", "transaction_method"]:
        value = _safe_text(profile.get(key))
        if not value:
            continue
        if key == "address":
            value = _truncate_address_to_town(value)
        public_fields.append({"field": key, "value": value})
    for item in collected_fields or []:
        key = _safe_text(item.get("key"))
        label = _safe_text(item.get("label"))
        value = _safe_text(item.get("value"))
        if not value or key in private_keys or label in ["姓名", "电话", "联系电话", "微信号", "身份证号"]:
            continue
        if key in excluded_keys or label in excluded_labels:
            continue
        # 从 collected_fields 里过来的地址类字段也统一脱敏
        if key == "address" or label in ("完整地址", "详细地址", "资源/需求地址"):
            value = _truncate_address_to_town(value)
        public_fields.append({"field": label or key, "value": value})

    seen = set()
    clean_fields = []
    for item in public_fields:
        sig = (item["field"], item["value"])
        if sig in seen:
            continue
        seen.add(sig)
        clean_fields.append(item)

    # === 交易方式智能推断：根据价格/转让费金额，向 LLM 明示可承接的交易类型 ===
    price_num = _extract_price_number(profile.get("price"))
    resource_fields = profile.get("resource_fields") if isinstance(profile.get("resource_fields"), dict) else {}
    min_transfer = _extract_price_number(resource_fields.get("转让费（最低）"))
    max_transfer = _extract_price_number(resource_fields.get("转让费（最高）"))
    land_rent = _extract_price_number(resource_fields.get("土地租金"))

    transaction_hints = []
    if price_num > 0 or land_rent > 0:
        transaction_hints.append("有出租租金金额 → 可对外出租")
    if min_transfer > 0 or max_transfer > 0:
        transaction_hints.append("有转让费金额 → 可对外转让")
    if not transaction_hints:
        transaction_hints.append("暂无明确金额 → 交易方式待协商，不要在正文中承诺可租/可转让")

    prompt = f"""
你是一名资深农业产业资源收集发布策划师，长期负责土地、水域、农房、田园农场、农业设施和农业需求信息的采集、核验、包装与发布。

请根据下方“已收集结构化信息”，整理成一段适合对外发布、转发给潜在承接方或合作方阅读的书面化产业信息介绍。

硬性要求：
1. 只使用已收集结构化信息，不要引用、暗示或出现“截图、OCR、聊天记录、识别结果、客户说”等来源表述。
2. 不要写联系人姓名、电话、微信号、身份证等隐私信息。
3. 地址只写到镇/乡/街道一级（省+市+区/县+镇/乡/街道），绝对不要出现村、社、组、坝、门牌号、具体路号等更细信息。
4. 绝对不要提及权证起止年月、信息有效期限、有效期至等内部台账字段。
5. 不是字段堆砌，要进行适度加工，语言专业、真实、克制，有产业资源发布口吻。
6. 信息不足的字段不要编造，也不要写“待确认、待核实、需进一步核实、以核实为准”等提示；缺失信息完全不体现在正文中。
7. 输出 1 段为主，可包含 3-5 个简短要点；不要 Markdown 标题，不要表格。
8. 如果是需求信息，写成需求介绍；如果是资源信息，写成资源介绍。

交易方式判定规则（严格按此写正文，不要凭空推断）：
{chr(10).join('- ' + h for h in transaction_hints)}
—— 有出租租金金额时正文可写"可对外出租"并列出租金；有转让费金额时正文可写"可对外转让"并给出转让费或区间；两者都无时只描述资源本身，不写交易方式；两者都有时都可写。

资源/需求类别：{profile.get("category_label", "")}
已收集结构化信息：
{json.dumps(clean_fields, ensure_ascii=False, indent=2)}
""".strip()
    result = _call_text_model(prompt)
    if not result.get("success"):
        return result

    detail = _strip_markdown_decorations(result.get("text", ""))
    detail = re.sub(r"(截图|OCR|聊天记录|识别结果|客户说|微信聊天)", "", detail).strip()
    detail = re.sub(r"[^。！？\n]*?(?:待确认|待核实|需进一步核实|进一步核实|以核实为准|以进一步核实为准|具体以.*?为准)[^。！？\n]*?[。！?]?", "", detail).strip()
    # 价格合规上下文
    _can_rent = (price_num > 0 or land_rent > 0)
    _can_transfer = (min_transfer > 0 or max_transfer > 0)
    _kw_transfer = r"(?:转让|一口价|一次性拿下|接手价|接手价格|转手)"
    _kw_rent = r"(?:租金|年租|月租|出租价|租[钱费]|包年)"
    # 兜底：去掉权证/有效期 + 价格违规子句。
    _priv_pat = r"(?:权证(?:起始|终止|起止)?(?:年月)?|信息有效期(?:限)?|有效期(?:至|到|限)?)"
    def _strip_priv(text: str) -> str:
        sentences = re.split(r"([。！？\n])", text)
        out = []
        for i in range(0, len(sentences), 2):
            seg = sentences[i]
            sep = sentences[i + 1] if i + 1 < len(sentences) else ""
            subs = re.split(r"([，、；])", seg)
            keep_subs = []
            j = 0
            while j < len(subs):
                sub = subs[j]
                sub_sep = subs[j + 1] if j + 1 < len(subs) else ""
                drop = False
                if not sub:
                    keep_subs.append(sub + sub_sep)
                    j += 2
                    continue
                if re.search(_priv_pat, sub):
                    drop = True
                if not _can_transfer and re.search(_kw_transfer, sub) and re.search(r"\d", sub):
                    drop = True
                if not _can_rent and re.search(_kw_rent, sub) and re.search(r"\d", sub):
                    drop = True
                if drop:
                    j += 2
                    continue
                keep_subs.append(sub + sub_sep)
                j += 2
            new_seg = "".join(keep_subs)
            # 收尾：去掉句首多余分隔符
            new_seg = re.sub(r"^[，、；\s]+", "", new_seg)
            new_seg = re.sub(r"[，、；]{2,}", "，", new_seg)
            new_seg = re.sub(r"[，、；]+$", "", new_seg)
            if new_seg.strip():
                out.append(new_seg + sep)
            elif sep and out:
                # 空句但存在句读，跳过避免连续标点
                pass
        return "".join(out)
    detail = _strip_priv(detail)
    # 兜底：LLM 万一漏了，还是把村/组/坝/门牌号后缀去掉
    detail = re.sub(
        r"([一-龥]{1,6}(?:镇|乡|街道))[一-龥A-Za-z0-9·\-]{1,20}(?:村|社区|坝|组|号|附近|路|街|巷)",
        r"\1",
        detail,
    )
    profile["generated_detail"] = detail
    profile["generated_detail_at"] = _now()
    profile["updated_at"] = _now()
    _write_jsonl(PROFILE_FILE, rows)
    return {"success": True, "detail": detail, "profile": profile}


def generate_resource_plans(profile_id, plan_count=6):
    """给一份产业资源档案生成多条对外发布用的视频全案 [{title, content, hashtags[]}]。

    参考 api_agri.generate_policy_plans 的结构。素材来自 profile 已收集的字段（地址脱敏到镇；
    权证起止/信息有效期不进正文）。价格模型智能：有租金 → 可对外出租；有转让费 → 可对外转让。
    结果只挂在返回里，不落地 profile（用户可能改完再触发导入到混剪，不适合覆盖 profile）。
    """
    rows = _read_jsonl(PROFILE_FILE)
    profile = next((row for row in rows if row.get("id") == profile_id), None)
    if not profile:
        return {"success": False, "error": "未找到客户档案"}
    plan_count = max(1, min(int(plan_count or 6), 20))

    # 收集对外可用字段（复用 generate_profile_detail 的过滤策略）
    excluded_labels = {
        "权证起始年月", "权证终止年月", "权证起止年月",
        "信息有效期限", "有效期", "信息有效期",
    }
    excluded_keys = {"startYear", "endYear", "validUntil"}
    private_keys = {"customer_name", "phone", "wechat_id", "id_card", "raw_chat_text", "intent", "missing_fields"}

    public_fields = []
    for key in ["category_label", "title", "area", "price", "address", "transaction_method"]:
        value = _safe_text(profile.get(key))
        if not value:
            continue
        if key == "address":
            value = _truncate_address_to_town(value)
        public_fields.append({"field": key, "value": value})

    resource_fields = profile.get("resource_fields") if isinstance(profile.get("resource_fields"), dict) else {}
    for key, value in resource_fields.items():
        key_text = _safe_text(key)
        val = _safe_text(value)
        if not val or key_text in excluded_labels or key_text in excluded_keys:
            continue
        if key_text in private_keys:
            continue
        public_fields.append({"field": key_text, "value": val})

    # 价格智能提示
    price_num = _extract_price_number(profile.get("price"))
    min_transfer = _extract_price_number(resource_fields.get("转让费（最低）"))
    max_transfer = _extract_price_number(resource_fields.get("转让费（最高）"))
    land_rent = _extract_price_number(resource_fields.get("土地租金"))
    can_rent = (price_num > 0 or land_rent > 0)
    can_transfer = (min_transfer > 0 or max_transfer > 0)

    # 交易方式提示：只判定"能不能对外租/转"，不把具体金额写进短视频口播（防平台限流）
    transaction_hints = []
    if can_rent and can_transfer:
        transaction_hints.append("该资源同时支持出租与转让/合作，口播中可自然提及“可租可转/可股权合作”，严禁报出具体金额数字。")
    elif can_rent:
        transaction_hints.append("该资源支持对外出租，口播中可自然提及“对外招租/承租”，严禁报出具体租金数字，也不要提转让。")
    elif can_transfer:
        transaction_hints.append("该资源支持对外转让/合作，口播中可自然提及“整盘转让/股权合作”，严禁报出具体转让费数字，也不要提出租。")
    else:
        transaction_hints.append("暂未明确标注租转方式，口播聚焦资产本身价值与合作模式探讨，不要编造价格或承诺交易方式。")

    # ═══ 按真实资源业态动态路由人设与切入点（彻底告别一刀切“冬季大棚”幻觉模板） ═══
    category_label = _safe_text(profile.get("category_label")) or "产业资源"
    ylh_id = _safe_text(profile.get("ylh_id"))
    _profile_blob = " ".join([
        category_label,
        _safe_text(profile.get("title")),
        _safe_text(profile.get("transaction_method")),
        " ".join(str(v) for v in resource_fields.values() if v),
    ])

    if any(k in _profile_blob for k in ("建设用地", "集体经营性", "商业服务", "文旅", "康养", "民宿", "会所", "露营", "酒店", "现房", "景区", "商服", "研学", "农房", "宅基地")):
        asset_domain = "文旅与集体建设用地资产"
        persona = "深耕乡村文旅资产、集体经营性建设用地并购与存量盘活的一线实战操盘手"
        angles_block = """1. 稀缺指标与合规护城河（为什么懂行资本宁可等红本建地，也绝不碰农地违建红线）
2. 景区/区位客流底盘（借势成熟景区或近郊核心区位，省掉最烧钱的冷启动引流周期）
3. 现房与存量接盘效率（现成建筑/成熟配套如何帮你省掉 2-3 年报建审批与土建时间）
4. 交易结构与并购避坑（股权转让、历史抵押/债务清理、红本内外用地边界怎么在协议里锁死）
5. 业态定位与承接画像（民宿康养、企业会所、研学餐饮、露营营地，哪种老板接手最容易跑通）
6. 整盘运作与拆分策略（核心地块独立开发 vs 整盘联动招商，不同资金体量怎么落地）"""
        tone_hint = "像懂行的文旅投资顾问在现场给老板拆解盘子：沉稳、犀利、有商业洞察，绝不说农民种地、大棚、收割机等无关词汇。"
    elif any(k in _profile_blob for k in ("大棚", "温室", "连栋", "育苗", "设施农业")):
        asset_domain = "设施农业与大棚园区"
        persona = "扎根一线设施农业园区评估与流转的实战行家"
        angles_block = """1. 现成棚体与硬件折旧（结合档案真实设施讲清接手省下的建棚工期与隐性成本）
2. 水电路与排灌实勘要点（看懂基础设施配套，避免接手后二次改造花冤枉钱）
3. 适种品类与产销匹配（什么高附加值作物适合这类园区，周边物流与客群怎么接）
4. 合同与交接避坑（设施归属、免租期、交地标准与到期退出条款怎么写才踏实）
5. 园区规模与管理效率（连片设施如何降本增效，适合个人大户还是合作社/企业）
6. 政策与合规边界（设施农用地备案与红线提醒，合规经营才稳妥）"""
        tone_hint = "像跑遍一线园区的行家给种植老板做实勘分析：接地气、讲实话、直指硬件和合同核心。"
    elif any(k in _profile_blob for k in ("鱼塘", "水库", "水域", "水产", "养殖", "猪场", "牛场", "鸡场")):
        asset_domain = "水域水产与养殖园区"
        persona = "专注水产养殖与合规养殖场流转的一线产业顾问"
        angles_block = """1. 水源水质与进排水条件（养殖成败的第一道硬指标，现场必须怎么验）
2. 现成塘口/栏舍的接手优势（省去环评审批与基建周期，如何快速投产）
3. 环保与禁养区合规核查（接手前必查的环保手续与红线边界）
4. 合同交接关键条款（清塘/消杀标准、电费水费、设备移交怎么写进补充协议）
5. 适养品种与周边销路（结合区位与规模判断最稳妥的养殖模式）
6. 合作与承租方式对比（独立承租 vs 联合托管，怎么控制前期资金风险）"""
        tone_hint = "像懂养殖实操的圈内老手聊门道：务实、重合规、直击水质环保和回本周期。"
    else:
        asset_domain = "规模化农地与田园产业资源"
        persona = "深耕农业规模化土地流转与产业对接的一线实战顾问"
        angles_block = """1. 连片规模与路网机耕条件（农机进出、转运效率如何直接决定亩均成本）
2. 水源排灌与土壤基础（高标准配套和普通散地到底差在哪，现场怎么看）
3. 权属核验与正规流转（怎么核对确权边界与委托手续，避免口头协议扯皮）
4. 合同必写避坑条款（租期、免租期、交地标准和到期收地怎么约定）
5. 产业适配与托管合作（适合哪些作物或农文旅结合，大户/企业怎么对接）
6. 耕地保护与合规底线（避开非农化/非粮化红线，稳稳拿捏长期经营权）"""
        tone_hint = "像常年跑田间地头的产业行家给老板算明白账：实在、干脆、不说废话。"

    prompt = f"""
【角色定位】
你是一位{persona}，擅长用 40 秒左右的短视频口播，向真正想拿地/接盘/投项目的老板和操盘手，讲透一个真实产业资产的核心价值与实战避坑点。

【当前资源业态】{asset_domain}（{category_label}）
【表达风格】{tone_hint}

【本期任务】
基于下方「真实档案要素」，生成 {plan_count} 条高质量、可直接拿去录口播的短视频全案。
每条必须从以下 6 个切入点中【分别选择不同】的视角，做到一镜一主题、条条有干货：
{angles_block}

【绝对不可突破的事实与合规铁律】
1. 【严禁胡编乱造】只能使用下方真实档案中明确存在的区位、面积、用地性质、业态、配套、交易结构与风险点！档案里没有的设施（例如没提大棚、鱼塘、冷库等）绝对禁止凭空编造！
2. 【严禁官僚套话与公文腔】
   - 绝对不要写“以当地农业农村部门或合同原文为准”、“去当地产权所或正规平台核验”、“在这个快节奏的时代”、“毫无疑问”、“总而言之”等机械免责或 AI 腔套话！
   - 标题绝对不要加【合同与备案】、【流转方向】这类生硬的方括号分类前缀！
3. 【隐私与脱敏】绝不出现联系人姓名、电话、微信号、身份证号；地址只写到区/县或镇/乡/街道一级，严禁出现村、社、组、门牌号。
4. 【防限流防封号】
   - 严禁出现任何具体金额数字（如 2600万、1494万、120万/亩、350万、800万、租金X元等都绝不能写进标题或正文！面积如 32.56亩、4A级景区等非金额数字可以正常写）。
   - 严禁出现“私信我”、“私聊”、“加微信”、“进群”、“点主页”、“留联系方式”等站外导流词。
   - 严禁承诺收益或使用“躺赚”、“稳赚不赔”、“包回收”、“年入百万”等违规词。
5. 【交易方式边界】
{chr(10).join('   - ' + h for h in transaction_hints)}

【高转化口播结构（160-220字，约40-50秒，短句口语化，读起来顺口有节奏）】
- 黄金3秒开场：直接抛一个目标老板最关心的反差、痛点或稀缺事实（不喊口号，不说“今天给大家介绍一块地”）。
- 核心价值拆解：挑 2~3 个档案里最硬核的真实卖点讲透（比如景区核心+红本建地+现房/配套），让听众瞬间明白这资产为什么值钱、省了什么大麻烦。
- 行家实战提醒：结合档案里的真实交易/用地细节，给出一句内行人才懂的实操提醒（比如红本内外边界、解押过户顺序、业态定位取舍等），立住专业人设。
- 自然互动收尾：结合本条具体话题，用一句像朋友聊生意一样的自然提问收尾（绝不生硬套“你最怕哪种坑？评论区聊聊”）。

【输出格式】
严格返回纯 JSON 数组，不要输出任何额外解释或 Markdown 标记：
[
  {{
    "title": "14-22字自然短视频爆款标题（无方括号前缀、无具体金额、有吸引力）",
    "content": "160-220字高质量真人感口播正文（短句有节奏、全基于真实档案、无具体金额、无官僚套话）",
    "hashtags": ["#精准话题1", "#精准话题2", "#精准话题3", "#精准话题4"]
  }}
]

资源编号：{ylh_id}
资源类别：{category_label}
真实档案要素（注意：其中的价格/租金/转让费/债务金额仅供你理解交易背景，严禁把任何金额数字写进标题或正文）：
{json.dumps(public_fields, ensure_ascii=False, indent=2)}
""".strip()

    res = _call_text_model(prompt, temperature=0.6, timeout=60)
    if not res.get("success"):
        return res
    raw = res.get("text", "")
    # 剥 Markdown 装饰
    raw = _strip_markdown_decorations(raw)
    # 尝试从中抽出 JSON 数组
    plans = []
    try:
        match = re.search(r"\[[\s\S]*\]", raw)
        if match:
            plans = json.loads(match.group(0), strict=False)
    except Exception:
        plans = []
    if not plans:
        return {"success": False, "error": "AI 返回格式解析失败", "raw": raw}

    # 后处理：清洗 markdown / 补 # 前缀 / 兜底地址脱敏 / 剔除权证有效期整句
    # 关键词：转让/租金相关
    _kw_transfer = r"(?:转让|一口价|一次性拿下|接手价|接手价格|转手)"
    _kw_rent = r"(?:租金|年租|月租|出租价|租[钱费]|包年)"

    def _clean_content(text):
        if not text:
            return ""
        s = _strip_markdown_decorations(text)
        # 权证 / 有效期 子句清洗
        _priv_pat = r"(?:权证(?:起始|终止|起止)?(?:年月)?|信息有效期(?:限)?|有效期(?:至|到|限)?)"
        sentences = re.split(r"([。！？\n])", s)
        keep = []
        for i in range(0, len(sentences), 2):
            seg = sentences[i]
            sep = sentences[i + 1] if i + 1 < len(sentences) else ""
            subs = re.split(r"([，、；])", seg)
            kept_subs = []
            j = 0
            while j < len(subs):
                sub = subs[j]
                sub_sep = subs[j + 1] if j + 1 < len(subs) else ""
                drop = False
                if not sub:
                    kept_subs.append(sub + sub_sep)
                    j += 2
                    continue
                # 权证/有效期
                if re.search(_priv_pat, sub):
                    drop = True
                # 金额合规（短视频限流）：任何带"具体金额数字 + 价格词"的子句一律删除。
                # 例：租金3800元/亩/年、转让费50万、一口价35万、1650元/年/亩
                if re.search(r"\d", sub) and re.search(r"(元|万|块|价|租金|费)", sub):
                    drop = True
                # 纯粹带"转让/一口价 + 数字"的也删
                if re.search(_kw_transfer, sub) and re.search(r"\d", sub):
                    drop = True
                if re.search(_kw_rent, sub) and re.search(r"\d", sub):
                    drop = True
                if drop:
                    j += 2
                    continue
                kept_subs.append(sub + sub_sep)
                j += 2
            new_seg = re.sub(r"^[，、；\s]+", "", "".join(kept_subs))
            new_seg = re.sub(r"[，、；]{2,}", "，", new_seg)
            new_seg = re.sub(r"[，、；]+$", "", new_seg)
            if new_seg.strip():
                keep.append(new_seg + sep)
        s = "".join(keep)
        # 兜底：镇后村组吃掉
        s = re.sub(
            r"([一-龥]{1,6}(?:镇|乡|街道))[一-龥A-Za-z0-9·\-]{1,20}(?:村|社区|坝|组|号|附近|路|街|巷)",
            r"\1",
            s,
        )
        return s.strip()

    cleaned = []
    for p in plans[:plan_count]:
        if not isinstance(p, dict):
            continue
        title = _clean_content(p.get("title") or "")
        content = _clean_content(p.get("content") or p.get("copywriting") or p.get("文案") or "")
        tags = p.get("hashtags") or p.get("tags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in re.split(r"[,\s，、]+", tags) if t.strip()]
        tags = [str(t).strip() for t in tags if str(t).strip()]
        tags = [t if t.startswith("#") else f"#{t}" for t in tags]
        cleaned.append({"title": title, "content": content, "hashtags": tags})

    return {
        "success": True,
        "ylh_id": ylh_id,
        "profile_id": profile.get("id"),
        "category": profile.get("category"),
        "category_label": category_label,
        "plans": cleaned,
    }


def send_resource_plans_to_fast_mix(profile_id, rows):
    """把前端核实过的资源全案 rows 打包送到矩阵发布的混剪任务（复用 create_fast_mix_job）。

    rows: [{title, content(=copywriting), hashtags[]}, ...]
    """
    if not profile_id:
        return {"success": False, "error": "缺少 profile_id"}
    if not rows or not isinstance(rows, list):
        return {"success": False, "error": "rows 为空"}
    profiles = _read_jsonl(PROFILE_FILE)
    profile = next((row for row in profiles if row.get("id") == profile_id), None)
    if not profile:
        return {"success": False, "error": "未找到本地档案"}

    import api_matrix_publish

    category = _safe_text(profile.get("category"))
    category_label = _safe_text(profile.get("category_label")) or "产业资源"
    # 优先使用对外展示实拍图/视频做素材；若未上传实拍素材，则自动回退拉取三大素材库
    material_items = []
    for media in (profile.get("media_files") or []):
        if not isinstance(media, dict):
            continue
        if media.get("classification") != "business":
            continue
        if media.get("public_visible") is False:
            continue
        path = media.get("path")
        if path:
            material_items.append({
                "path": path,
                "type": media.get("media_type") or "image",
                "tag": category,
            })

    has_real_media = bool(material_items)
    mix_rows = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        title = _strip_markdown_decorations(_safe_text(row.get("title")))
        copy = _strip_markdown_decorations(_safe_text(row.get("content") or row.get("copywriting")))
        tags = row.get("hashtags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in re.split(r"[,\s，、]+", tags) if t.strip()]
        tags = [t if t.startswith("#") else f"#{t}" for t in tags if t]
        topic = " ".join(tags) if tags else f"#{category_label}"
        if not title and not copy:
            continue
        mix_rows.append({
            "title": title or profile.get("title", "产业资源信息"),
            "hook": (copy.split("。")[0] if "。" in copy else copy[:30]) if copy else "",
            "copywriting": copy,
            "topic": topic,
            "content_goal": "曝光",
            "material_tag": category,
            "platform": "douyin",
            "ylh_id": profile.get("ylh_id", ""),  # [注入资源溯源基因] 保留资源编号传给混剪引擎
            "cover_number": profile.get("ylh_id", ""),
            "raw": {
                "resource_id": profile.get("ylh_id", ""),
                "cover_number": profile.get("ylh_id", ""),
                "category": category,
                "address": _safe_text(profile.get("address")),
                "description": _safe_text(profile.get("description")),
                "material_paths": [m["path"] for m in material_items if m.get("path")],
                "material_source": "real_profile_primary" if has_real_media else "stock_library_pure",
                "requires_real_material": has_real_media,
                "material_source_mode": "real" if has_real_media else "stock_library",
                "path_lane": "real" if has_real_media else "stock",
            }
        })
    if not mix_rows:
        return {"success": False, "error": "没有有效的行可以创建混剪任务"}

    if not material_items:
        try:
            import stock_materials
            stock_materials.pull_six_video_stock_assets(
                rows=mix_rows,
                image_count=2,
                image_ratio=0.30,
                video_count=4,
                target_duration_margin=8.0,
                min_video_count=4,
                match_copywriting_duration=True,
            )
            seen_stock_paths = set()
            for r in mix_rows:
                for p in ((r.get("raw") or {}).get("material_paths") or []):
                    if p and p not in seen_stock_paths:
                        seen_stock_paths.add(p)
                        ext = Path(p).suffix.lower()
                        m_type = "video" if ext in {".mp4", ".mov", ".mkv", ".flv", ".avi", ".webm"} else "image"
                        material_items.append({"path": p, "type": m_type, "tag": category})
        except Exception as _se:
            print(f"[resource_management] 未上传实拍素材回退拉取三大素材库异常: {_se}", flush=True)

    job_res = api_matrix_publish.create_fast_mix_job(
        rows=mix_rows,
        material_items=material_items,
        schedule=False,
    )
    return {
        "success": bool(job_res.get("success")),
        "job_id": job_res.get("job_id"),
        "job": job_res.get("job") or job_res,
        "row_count": len(mix_rows),
        "material_count": len(material_items),
        "ylh_id": profile.get("ylh_id", ""),
    }
_PUBLISH_WRITEBACK_SYNC_LOCK = threading.Lock()


def _persist_sync_changes(profile_id, before, profile):
    """只把本次同步改动的字段合并进最新档案。

    同步要走网络和素材上传，耗时较长；期间发布回写可能已更新档案，不能用同步开始时的旧快照整表覆盖。
    """
    with _JSONL_LOCK:
        latest_rows = _read_jsonl(PROFILE_FILE)
        for row in latest_rows:
            if row.get("id") == profile_id:
                for key, value in profile.items():
                    if key not in before or before[key] != value:
                        row[key] = value
                break
        _write_jsonl(PROFILE_FILE, latest_rows)


def sync_publish_writeback_async(profile_id):
    """发布回写后只把这一份档案推到飞书。串行执行，后到的线程总能带上最新链接。"""
    def _run():
        with _PUBLISH_WRITEBACK_SYNC_LOCK:
            _auto_sync_to_feishu(profile_id)
    t = threading.Thread(target=_run, daemon=True, name=f"feishu-writeback-{profile_id}")
    t.start()
    return t


def sync_profile(profile_id, table_id=""):
    rows = _read_jsonl(PROFILE_FILE)
    profile = next((row for row in rows if row.get("id") == profile_id), None)
    if not profile:
        return {"success": False, "error": "未找到客户档案"}
    before_sync = copy.deepcopy(profile)
    if not os.environ.get("FEISHU_APP_ID") or not os.environ.get("FEISHU_APP_SECRET"):
        profile["feishu_status"] = "待同步：缺少飞书凭证"
        _write_jsonl(PROFILE_FILE, rows)
        return {"success": False, "error": "缺少 FEISHU_APP_ID/FEISHU_APP_SECRET，已保存在本地待同步队列。", "profile": profile}

    app_token = resource_bitable_app_token()
    table = _pick_table_for_profile(app_token, profile, table_id or os.environ.get("FEISHU_BITABLE_TABLE_ID", ""))
    table_id = table.get("table_id", "") if table else ""
    if not table_id:
        profile["feishu_status"] = "待同步：未找到 table_id"
        _write_jsonl(PROFILE_FILE, rows)
        return {"success": False, "error": "未配置或未能自动获取飞书多维表 table_id。", "profile": profile}

    client = LarkAPI()
    headers = _bitable_headers(client)
    if not headers:
        return {"success": False, "error": "飞书授权失败。", "profile": profile}
    fields_res = get_bitable_fields(app_token, table_id)
    field_schema_map = {item.get("field_name"): item for item in fields_res.get("fields", []) if item.get("field_name")}
    if not field_schema_map:
        return {"success": False, "error": fields_res.get("error", "未读取到飞书表头字段"), "profile": profile}
    media_field_res = _ensure_bitable_media_field(app_token, table_id, headers, field_schema_map, RESOURCE_MEDIA_BITABLE_FIELD_NAME)
    field_schema_map = media_field_res.get("field_schema_map") or field_schema_map
    if not media_field_res.get("success"):
        profile["feishu_media_upload_status"] = f"{RESOURCE_MEDIA_BITABLE_FIELD_NAME}列创建失败：{media_field_res.get('error', '')}"

    # 自动建列：把 profile 需要写入但表头不存在的列名一次性建好
    ensure_cols_res = _ensure_bitable_columns_for_profile(profile, headers, app_token, table_id, field_schema_map)
    field_schema_map = ensure_cols_res.get("field_schema_map") or field_schema_map
    if ensure_cols_res.get("created"):
        profile["feishu_columns_auto_created"] = ensure_cols_res["created"]
    if ensure_cols_res.get("errors"):
        profile["feishu_columns_auto_create_errors"] = ensure_cols_res["errors"]

    media_res = _sync_profile_media_to_feishu(profile, headers, app_token)
    if not media_res.get("success"):
        profile["feishu_media_upload_status"] = f"素材上传失败：{media_res.get('error') or media_res.get('errors')}"
    record_id = profile.get("feishu_record_id", "") or _find_bitable_record_by_ylh(app_token, table_id, headers, profile.get("ylh_id", ""))
    fields = _profile_to_bitable_fields(profile, field_schema_map)
    if not fields:
        return {"success": False, "error": "没有可写入飞书表头的字段，请检查表字段配置。", "profile": profile}
    # 剔除临时元数据字段（如 _bitable_range_hint），避免作为飞书列写入触发错误
    fields = {k: v for k, v in fields.items() if not str(k).startswith("_")}
    payload = {"fields": fields}
    try:
        if record_id:
            url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/records/{record_id}"
            resp = requests.put(url, headers=headers, json=payload, timeout=25)
            action = "updated"
        else:
            url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/records"
            resp = requests.post(url, headers=headers, json=payload, timeout=25)
            action = "created"
        data = resp.json()
        if data.get("code") == 0:
            record = data.get("data", {}).get("record", {})
            profile["feishu_status"] = "已同步"
            profile["feishu_record_id"] = record.get("record_id", record_id)
            profile["feishu_table_id"] = table_id
            profile["feishu_table_name"] = table.get("name", "")
            profile["updated_at"] = _now()
            _persist_sync_changes(profile_id, before_sync, profile)
            _append_log({
                "event": f"feishu_{action}",
                "profile_id": profile_id,
                "table_id": table_id,
                "record_id": profile["feishu_record_id"],
                "media_folder_url": profile.get("feishu_media_folder_url", ""),
                "media_uploaded_count": profile.get("feishu_media_uploaded_count", 0),
            })
            return {
                "success": True,
                "profile": profile,
                "record": record,
                "action": action,
                "table": table.get("name", ""),
                "media": media_res,
                "media_field": media_field_res,
            }
        err_msg = data.get("msg", "飞书写入失败")
        if data.get("code") == 91403 or err_msg == "Forbidden":
            err_msg = "Forbidden：飞书应用缺少该多维表格的记录写入/编辑权限，请在多维表格中添加文档应用并授予可编辑权限"
        profile["feishu_status"] = f"同步失败：{err_msg}"
        _persist_sync_changes(profile_id, before_sync, profile)
        return {"success": False, "error": err_msg, "profile": profile, "raw": data}
    except Exception as exc:
        profile["feishu_status"] = f"同步失败：{exc}"
        _persist_sync_changes(profile_id, before_sync, profile)
        return {"success": False, "error": str(exc), "profile": profile}


def export_profiles_csv():
    rows = _read_jsonl(PROFILE_FILE)
    out = DATA_DIR / f"customer_profiles_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    fields = ["ylh_id", "customer_name", "phone", "wechat_id", "category_label", "title", "area", "price", "address", "intent", "feishu_status", "updated_at"]
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            safe = _sanitize_outbound_profile(row, mask_contact=True, drop_id_card=True, truncate_address=True)
            writer.writerow({k: safe.get(k, "") for k in fields})
    return {"success": True, "file_path": str(out)}


import threading

_sync_thread_started = False
_sync_thread_lock = threading.Lock()

def start_auto_sync_daemon():
    global _sync_thread_started
    with _sync_thread_lock:
        if _sync_thread_started:
            return
        _sync_thread_started = True

    def run_daemon():
        print("[Auto Sync Daemon] Starting auto sync daemon...")
        while True:
            try:
                # Check environment credentials
                if os.environ.get("FEISHU_APP_ID") and os.environ.get("FEISHU_APP_SECRET"):
                    rows = _read_jsonl(PROFILE_FILE)
                    pending_ids = [
                        row["id"] for row in rows
                        if row.get("id") and str(row.get("feishu_status", "")).startswith("待同步")
                    ]
                    if pending_ids:
                        print(f"[Auto Sync Daemon] Found {len(pending_ids)} pending records to sync: {pending_ids}")
                        for pid in pending_ids:
                            try:
                                res = sync_profile(pid)
                                print(f"[Auto Sync Daemon] Synced profile {pid}: {res.get('success')}, error: {res.get('error')}")
                            except Exception as ex:
                                print(f"[Auto Sync Daemon] Error syncing profile {pid}: {ex}")
            except Exception as e:
                print(f"[Auto Sync Daemon] Thread exception: {e}")
            time.sleep(60)

    t = threading.Thread(target=run_daemon, daemon=True)
    t.start()
    print("[Auto Sync Daemon] Daemon thread started successfully.")


def profile_has_public_media(profile) -> bool:
    """对外可混剪的素材：业务分类、允许公开、且有本地路径。"""
    if not isinstance(profile, dict):
        return False
    for media in profile.get("media_files") or []:
        if not isinstance(media, dict):
            continue
        if media.get("classification") != "business":
            continue
        if media.get("public_visible") is False:
            continue
        if media.get("path"):
            return True
    return False


def growth_from_business_signals(signals) -> dict:
    """用这条视频自己的咨询数打分，不用账号总分。

    0 条咨询保持普通；1 条说明有人问；2 条及以上才标爆款，供次日排期加权。
    """
    signals = signals if isinstance(signals, dict) else {}
    comments = int(signals.get("comment_hits") or 0)
    dms = int(signals.get("dm_hits") or 0)
    mini = int(signals.get("miniprogram_leads") or 0)
    inquiries = comments + dms + mini or int(signals.get("inquiry_count") or 0)
    if inquiries >= 2:
        score = max(82, min(100, 64 + inquiries * 9))
        band = "boost"
    elif inquiries == 1:
        score = 64
        band = "normal"
    else:
        score = 46
        band = "normal"
    verdict = f"本条咨询{inquiries}（评论{comments}/私信{dms}/小程序{mini}）"
    return {"score": score, "band": band, "verdict": verdict, "is_boost": band == "boost"}


def review_schedule_file():
    """复盘台账的真实路径。全景接口曾经读错过目录。"""
    try:
        import api_creator_assistant as _ca
        return _ca.ASSISTANT_DIR / "review_schedule.jsonl"
    except Exception:
        return Path.home() / ".openclaw" / "skills" / "douyin-creator-cn" / "output" / "assistant" / "review_schedule.jsonl"


def find_profile_by_ylh_id(ylh_id):
    """根据YLH编号查找客户资料"""
    DATA_DIR = Path.home() / ".openclaw" / "workspace" / "resource_management"
    PROFILE_FILE = DATA_DIR / "customer_profiles.jsonl"

    if not PROFILE_FILE.exists():
        return None

    with open(PROFILE_FILE, 'r', encoding='utf-8') as f:
        for line in f:
            try:
                row = json.loads(line)
                if row.get('ylh_id') == ylh_id:
                    return row
            except Exception:
                continue
    return None


def record_resource_review_feedback(ylh_id: str, review_label: str, growth: dict, diag: dict = None, entry: dict = None) -> dict:
    """
    【增长飞轮闭环】接收短视频运营助手 24h/72h 复盘数据，反哺更新产业资源档案。
    标记爆款高热状态，沉淀运营评分与诊断结论。
    """
    ylh_id = str(ylh_id or "").strip()
    if not ylh_id:
        return {"success": False, "error": "缺少 ylh_id"}
    prof = find_profile_by_ylh_id(ylh_id)
    if not prof:
        return {"success": False, "error": f"未找到资源档案 {ylh_id}"}

    biz = {}
    if isinstance(entry, dict) and isinstance(entry.get("business_signals"), dict) and entry.get("business_signals"):
        biz = entry.get("business_signals") or {}
    if biz:
        derived = growth_from_business_signals(biz)
        score = int(derived["score"])
        band = str(derived["band"])
        verdict = str(derived["verdict"])
        is_boost = bool(derived["is_boost"])
    else:
        score = int((growth or {}).get("score") or 0)
        band = str((growth or {}).get("band") or "normal")
        verdict = str((((diag or {}).get("primary_verdict") or {}).get("rule") or {}).get("label") or "稳健运营")
        # 兼容旧单测/无 business_signals 调用：score >= 80 判定为 boost
        is_boost = (score >= 80 or band == "boost")
        if is_boost:
            band = "boost"
    rating_tag = "🔥爆款高热" if is_boost else "稳健获客" if (band == "normal" or score >= 50) else "需优化"

    res_fields = dict(prof.get("resource_fields") or {})
    res_fields["最新复盘窗口"] = str(review_label)
    res_fields["最新复盘评级"] = f"{rating_tag}（{score}分 · {verdict}）"
    res_fields["矩阵推广状态"] = "🔥爆款高热资产" if is_boost else "已复盘推广中"

    updates = {
        "resource_fields": res_fields,
        "growth_status": "boost" if is_boost else "normal",
        "growth_score": score,
        "growth_band": band,
        "growth_verdict": verdict,
        "last_reviewed_at": datetime.now().isoformat(timespec="seconds"),
    }
    res = update_profile(prof["id"], updates)

    # 同步记录转化闭环审计事件
    try:
        from api_client_conversion import append_event
        append_event("resource_review_feedback", {
            "ylh_id": ylh_id,
            "resource_id": prof["id"],
            "review_window": review_label,
            "growth_score": score,
            "growth_band": band,
            "verdict": verdict,
            "is_boost": is_boost,
        })
    except Exception:
        pass

    return {
        "success": True,
        "profile_id": prof["id"],
        "ylh_id": ylh_id,
        "growth_status": updates["growth_status"],
        "growth_score": score,
        "is_hot_asset": is_boost,
    }


def sync_profile_deal_status(identifier, deal_status, off_shelf=None, note=""):
    """回写成交/下架状态至产业资源底账（闭环 J 边）。"""
    identifier = str(identifier or "").strip()
    if not identifier:
        return {"success": False, "error": "缺少档案标识"}
    rows = _read_jsonl(PROFILE_FILE)
    target = None
    for row in rows:
        if row.get("id") == identifier or row.get("ylh_id") == identifier or identifier in str(row.get("phone") or "") or identifier in str(row.get("title") or ""):
            target = row
            break
    if not target:
        return {"success": False, "error": f"未找到对应资源档案: {identifier}"}

    if off_shelf is None:
        off_shelf = deal_status in ("已成交", "已下架")

    rf = dict(target.get("resource_fields") or {})
    rf["成交状态"] = deal_status
    rf["矩阵推广状态"] = "已下架停更" if off_shelf else "在售推广中"
    if note:
        rf["成交备注"] = str(note)[:200]

    updates = {
        "resource_fields": rf,
        "deal_status": deal_status,
        "public_visible": not off_shelf,
        "deal_updated_at": datetime.now().isoformat(timespec="seconds"),
    }
    return update_profile(target["id"], updates)


def ingest_sourcing_lead_as_profile(lead_data: dict) -> dict:
    """
    【闭环加固：反向寻源报地 -> AR 产业资源档案入库】
    当反向寻源短视频吸引到本地地块业主报地留言/意向时：
    将 CC 沉淀的线索一键或自动转换为 AR 产业资源档案（初始状态：待核验实勘），
    生成标准 YLH 编号，打上 C2B 反向寻源标签，实现供需完整闭环。
    """
    if not isinstance(lead_data, dict):
        return {"success": False, "error": "Invalid lead data"}

    msg = str(lead_data.get("message") or "").strip()
    speaker = str(lead_data.get("speaker") or "报地农户").strip()
    phone = str(lead_data.get("phone") or "").strip()
    wechat_id = str(lead_data.get("wechat_id") or "").strip()
    lead_id = str(lead_data.get("id") or "").strip()

    # 提取面积
    m_area = re.search(r"(\d+(?:\s*[-~至到]\s*\d+)?\s*[余多]?亩)", msg)
    scale = m_area.group(1).replace(" ", "") if m_area else "面积待实勘"

    # 提取位置
    loc = "成都及周边"
    loc_dict = ["新津", "崇州", "大邑", "邛崃", "蒲江", "金堂", "青白江", "温江", "郫都", "新都", "双流", "彭州", "都江堰", "简阳"]
    for l_name in loc_dict:
        if l_name in msg:
            loc = f"成都市{l_name}"
            break

    # 决定品类 (land, facility, water, demand)
    category = "land"
    if any(k in msg for k in ["大棚", "温室", "冷库", "厂房", "烘干"]):
        category = "facility"
    elif any(k in msg for k in ["水塘", "水库", "养殖", "鱼塘"]):
        category = "water"

    ylh_id = _next_ylh_id(category)
    new_profile = {
        "id": uuid4().hex[:12],
        "ylh_id": ylh_id,
        "title": f"{loc}{scale}优质农业资源流转（{speaker}报地）",
        "category": category,
        "customer_name": speaker,
        "phone": phone,
        "wechat_id": wechat_id,
        "location": loc,
        "address": loc,
        "scale": scale,
        "area": scale,
        "intent": msg,
        "transaction_method": "流转出租",
        "status": "待核验实勘",
        "verification_stage": "pending_survey",
        "survey_status": "pending",
        "filmable": False,
        "public_media_count": 0,
        "sensitive_media_count": 0,
        "description": f"【C2B反向寻源入库】来源线索: {lead_id} | 农户留言: {msg}",
        "source": "c2b_sourcing_lead",
        "lead_id": lead_id,
        "tags": ["C2B反向寻源", "评论报地", "待实勘"],
        "confidence": 0.85,
        "created_at": _now(),
        "updated_at": _now(),
    }
    # 自动生成五维外业实勘与权属核验指引任务卡（JSON + Markdown）
    task_card = generate_survey_task_card(new_profile)
    new_profile["survey_task_id"] = task_card.get("task_id")
    new_profile["survey_task_path"] = task_card.get("md_path")
    new_profile["survey_task_json_path"] = task_card.get("json_path")

    _insert_profile(new_profile)
    return {
        "success": True,
        "profile": new_profile,
        "ylh_id": ylh_id,
        "survey_task": task_card,
        "message": f"成功将报地线索转化为产业资源档案 {ylh_id} 并已生成外业实勘指引任务卡"
    }


def _validate_safe_ylh_id(ylh_id: Any) -> str:
    """严格校验与净化 YLH 资源编号，防御路径穿越与特殊字符注入 (P1-19)"""
    val = str(ylh_id or "").strip()
    if not val or not re.fullmatch(r"^[A-Za-z0-9_\-]{3,64}$", val) or ".." in val:
        raise ValueError(f"非法的 YLH 资源编号: {ylh_id}")
    return val


SURVEY_TASKS_DIR = Path(__file__).parent / "data" / "survey_tasks"


def generate_survey_task_card(profile: dict) -> dict:
    """
    【AR 待勘地块自动化任务卡生成引擎】
    针对 C2B 反向寻源或报地新增的地块，自动生成五维外业实勘与权属核验指引任务卡：
    1. RTK 高精度边界打点与地形坡度复核
    2. 无人机正射影像航测与路网水网实拍（公开素材 >= 3 份）
    3. 权属物证四件套核验（承包经营权证、二轮延包备案、村集体表决决议、流转合同范本）
    4. 土壤墒情与环境合规检测（水源、重金属、避让永久基本农田硬化禁区红线）
    5. 业主与村集体访谈记录（真实流转年限、预期租金、付款周期、青苗补偿）
    落盘输出 JSON 与 Markdown 两种文件标准。
    """
    raw_ylh = str(profile.get("ylh_id") or profile.get("id") or "UNKNOWN").strip()
    try:
        ylh_id = _validate_safe_ylh_id(raw_ylh)
    except ValueError:
        ylh_id = re.sub(r"[^A-Za-z0-9_\-]", "", raw_ylh)[:64] or "UNKNOWN"

    title = str(profile.get("title") or f"{profile.get('customer_name', '农户')}报地资源").strip()
    loc = str(profile.get("location") or profile.get("address") or "成都及周边").strip()
    scale = str(profile.get("scale") or profile.get("area") or "待实勘").strip()
    category = str(profile.get("category") or "land").strip()
    contact = f"{profile.get('customer_name', '')} (电话: {profile.get('phone', '未留')}, 微信: {profile.get('wechat_id', '未留')})"

    task_id = f"survey_{ylh_id}_{datetime.now().strftime('%Y%m%d%H%M')}"
    created_at = _now()

    checklist = [
        {
            "dimension": "RTK测绘与边界打点",
            "required": True,
            "items": [
                "地块四至拐点 RTK 差分定位坐标打点（误差<=5cm）",
                "地形坡度复核（平原平整度 / 丘陵坡度测算）",
                "实测有效可用面积核准（扣除道路、沟渠、坟茔、硬化占地）",
            ],
            "evidence_target": "RTK坐标点集与shp/kml矢量轮廓图"
        },
        {
            "dimension": "无人机正射航测与现场影像",
            "required": True,
            "items": [
                "无人机正射俯瞰全景照片与 4K 环绕巡检航拍视频",
                "田间进出机耕道路面宽与重载车辆通达性实拍（水泥路/碎石路/泥路）",
                "变压器/农网主线接入点及距离实测拍照（通电条件）",
                "主排灌干渠、泵站水源接入点及出水量实拍（通水条件）",
            ],
            "evidence_target": "至少 3 份高质量公开航拍/实景视频或照片（用于 AM 短视频真实排产）"
        },
        {
            "dimension": "权属物证四件套核验",
            "required": True,
            "items": [
                "农村土地承包经营权证 / 不动产权证书原件核对拍照",
                "第二轮土地承包延包备案清册与台账核实",
                "村民代表大会或村民小组 2/3 以上决议签字表决页核对",
                "农村土地流转合同文本或转让意向委托授权书",
            ],
            "evidence_target": "权属四件套高清扫描物证（归档至 sensitive_media 私密合规库）"
        },
        {
            "dimension": "土壤与环境红线合规",
            "required": True,
            "items": [
                "土壤质地、土层厚度及墒情快速检测（砂壤/黏壤/酸碱度pH）",
                "农业灌溉水质达标确认（周围5公里内无重污染企业/排污口）",
                "自然资源三调空间底图套合：严禁在永久基本农田搞硬化设施，严守'非粮化''非农化'红线",
            ],
            "evidence_target": "土壤速测报告及三调规划红线图层比对记录"
        },
        {
            "dimension": "业主与村集体实地访谈",
            "required": True,
            "items": [
                "业主真实心理底价、租金递增机制（如每5年递增5%）与支付周期（年付/半年付）",
                "可流转剩余有效年限确认（对应二轮延包到期时间）",
                "地上青苗及已有设施设备（大棚/看护房/喷滴灌）作价补偿意向",
                "村委会对土地流转支持态度及协调难度评估",
            ],
            "evidence_target": "《外业实地勘察与访谈记录表》（带业主或村干部签字确认）"
        }
    ]

    card_data = {
        "task_id": task_id,
        "ylh_id": ylh_id,
        "status": "pending",
        "created_at": created_at,
        "resource_info": {
            "title": title,
            "category": category,
            "scale": scale,
            "location": loc,
            "contact": contact,
            "source_lead_id": profile.get("lead_id", ""),
            "description": profile.get("description", ""),
        },
        "minimum_public_media_required": 3,
        "minimum_sensitive_docs_required": 4,
        "survey_checklist": checklist,
        "acceptance_criteria": "公开实拍影像>=3份，权属四件套完成核验，红线合规无冲突，方可转入在售并解锁 AM 排产",
    }

    SURVEY_TASKS_DIR.mkdir(parents=True, exist_ok=True)
    json_path = (SURVEY_TASKS_DIR / f"{ylh_id}_survey_task.json").resolve()
    md_path = (SURVEY_TASKS_DIR / f"{ylh_id}_survey_task.md").resolve()

    # P1-19: 路径穿越门禁拦截
    if not json_path.is_relative_to(SURVEY_TASKS_DIR.resolve()) or not md_path.is_relative_to(SURVEY_TASKS_DIR.resolve()):
        raise ValueError(f"安全拦截：任务卡路径逃逸: {ylh_id}")

    # 写 JSON
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(card_data, f, ensure_ascii=False, indent=2)

    # 写 Markdown
    md_lines = [
        f"# 《外业实勘与权属核验指引任务卡》- {ylh_id}",
        f"",
        f"- **任务编号**：`{task_id}`",
        f"- **生成时间**：{created_at}",
        f"- **地块标识**：{ylh_id} | {title}",
        f"- **地块规模**：{scale}",
        f"- **所在区域**：{loc}",
        f"- **联系业主**：{contact}",
        f"- **任务状态**：🔴 待外业实勘核验 (Pending Survey)",
        f"- **生产门禁要求**：本宗地块处于待实勘阶段，**严禁使用 AI 画面冒充实地进行 AM 矩阵排产**。需现场回传至少 3 份实景素材解锁门禁。",
        f"",
        f"---",
        f"",
        f"## 📋 外业实勘五维作业任务清单",
        f"",
    ]
    for idx, sec in enumerate(checklist, 1):
        md_lines.append(f"### {idx}. {sec['dimension']}")
        md_lines.append(f"**核心物证目标**：{sec['evidence_target']}")
        md_lines.append(f"**作业必查项**：")
        for item in sec["items"]:
            md_lines.append(f"- [ ] {item}")
        md_lines.append("")

    md_lines.extend([
        f"---",
        f"",
        f"## 🛡️ 验收与闭环流转标准",
        f"1. **公开影像物证**：必须采集现场航拍视频、地块全景、机耕路与水渠不少于 3 份有效文件（存入 `public_media`），用于 AM 制作真实资产透视短视频；",
        f"2. **敏感权属合规**：确权证件、村集体决议、延包底账必须归档至 `sensitive_media`，严格加水印保护，不可对外泄露；",
        f"3. **门禁解锁**：实勘验收合格后，系统自动将 `verification_stage` 变更为 `verified`，状态更新为 `在售/待对接`，并激活 `filmable: True`。",
    ])

    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines))

    card_data["json_path"] = str(json_path)
    card_data["md_path"] = str(md_path)
    return card_data


def complete_survey_task(
    ylh_id: str,
    public_media_files: list = None,
    sensitive_media_files: list = None,
    surveyor_notes: str = "",
    effective_scale: str = "",
) -> dict:
    """
    【AR 实勘完成与生产门禁解锁】
    外业勘察人员现场核验并回传影像与合规物证后：
    1. 校验公开物证文件数量（要求 >= 3 份，确保有据可查）；
    2. 更新 profile 的 media_files，打上 public/sensitive 标签；
    3. 将 verification_stage 提升为 'verified'，survey_status 变更为 'completed'；
    4. 将 status 更新为 '在售/待对接'，并将 filmable 设置为 True；
    5. 更新 survey task 卡片状态为 'completed'；
    6. 解锁短视频矩阵 AM 排产门禁。
    """
    try:
        ylh_clean = _validate_safe_ylh_id(ylh_id)
    except ValueError as e:
        return {"success": False, "error": str(e)}

    profile = find_profile_by_ylh_id(ylh_clean) or get_profile(ylh_clean)
    if not profile:
        return {"success": False, "error": f"未找到地块档案: {ylh_clean}"}

    public_media_files = public_media_files or []
    sensitive_media_files = sensitive_media_files or []

    # 门禁前置校验
    if len(public_media_files) < 3:
        return {
            "success": False,
            "error": f"外业实勘公开实景素材不足 3 份（当前提供 {len(public_media_files)} 份），不满足真实资产排产合规门禁！"
        }

    media_list = list(profile.get("media_files") or [])
    for p_path in public_media_files:
        media_list.append({
            "path": str(p_path),
            "original_filename": Path(p_path).name,
            "media_type": "video" if str(p_path).lower().endswith((".mp4", ".mov")) else "image",
            "classification": "business",
            "classification_label": "现场实景公开素材",
            "is_sensitive": False,
            "public_visible": True,
            "sync_to_public_bitable": True,
        })
    for s_path in sensitive_media_files:
        media_list.append({
            "path": str(s_path),
            "original_filename": Path(s_path).name,
            "media_type": "image",
            "classification": "contract",
            "classification_label": "权属合规核验证件",
            "is_sensitive": True,
            "public_visible": False,
            "sync_to_public_bitable": False,
        })

    updates = {
        "verification_stage": "verified",
        "survey_status": "completed",
        "status": "在售/待对接",
        "filmable": True,
        "public_media_count": len(public_media_files),
        "sensitive_media_count": len(sensitive_media_files),
        "media_files": media_list,
        "survey_completed_at": _now(),
        "surveyor_notes": surveyor_notes,
    }
    if effective_scale:
        updates["scale"] = effective_scale

    res = update_profile(profile["id"], updates)

    # 同步更新任务卡 (P1-19: 路径穿越门禁拦截)
    task_json = (SURVEY_TASKS_DIR / f"{ylh_clean}_survey_task.json").resolve()
    if not task_json.is_relative_to(SURVEY_TASKS_DIR.resolve()):
        return {"success": False, "error": "安全拦截：任务卡路径逃逸"}
    if task_json.exists():
        try:
            with open(task_json, "r", encoding="utf-8") as f:
                t_data = json.load(f)
            t_data["status"] = "completed"
            t_data["completed_at"] = _now()
            t_data["public_media_count"] = len(public_media_files)
            t_data["sensitive_media_count"] = len(sensitive_media_files)
            t_data["surveyor_notes"] = surveyor_notes
            with open(task_json, "w", encoding="utf-8") as f:
                json.dump(t_data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"Failed to update task json: {e}")

    return {
        "success": True,
        "ylh_id": ylh_clean,
        "message": f"地块 {ylh_clean} 外业实勘与权属核验完成，已成功解锁 AM 真实排产门禁！",
        "profile": updates,
    }


def get_resource_growth_summary(ylh_id: str = "") -> dict:
    """
    【三页签联合审计全景数据】汇总产业资源在矩阵发布、运营复盘与客户商机中的全链路表现。
    支持按单个 YLH 查询或全量汇总。
    """
    raw_profiles = list_profiles(public=False) or []
    # 按 ylh_id 去重，保留最新更新的档案，避免历史副本重复统计
    deduped_profiles = {}
    for p in raw_profiles:
        yid = str(p.get("ylh_id") or p.get("id") or "").strip()
        if not yid or yid not in deduped_profiles or str(p.get("updated_at") or "") > str(deduped_profiles[yid].get("updated_at") or ""):
            deduped_profiles[yid] = p
    profiles = list(deduped_profiles.values())
    if ylh_id:
        profiles = [p for p in profiles if str(p.get("ylh_id") or "").strip() == str(ylh_id).strip()]

    # 1. 读取矩阵发布台账
    tasks_file = Path.home() / ".openclaw" / "skills" / "find-agri-info-workflow" / "data" / "matrix_publish" / "publish_tasks.json"
    tasks_by_ylh = {}
    if tasks_file.exists():
        try:
            with tasks_file.open("r", encoding="utf-8") as f:
                for t in json.load(f) or []:
                    t_ylh = str(t.get("ylh_id") or "").strip()
                    if t_ylh:
                        tasks_by_ylh.setdefault(t_ylh, []).append(t)
        except Exception:
            pass

    # 2. 读取复盘排程（助手目录，不是旧的 workspace/creator_assistant）
    schedule_file = review_schedule_file()
    reviews_by_ylh = {}
    if schedule_file.exists():
        try:
            with schedule_file.open("r", encoding="utf-8") as f:
                for line in f:
                    try:
                        e = json.loads(line)
                        e_ylh = str(e.get("ylh_id") or "").strip()
                        if e_ylh:
                            reviews_by_ylh.setdefault(e_ylh, []).append(e)
                    except Exception:
                        continue
        except Exception:
            pass

    # 3. 读取商机：本地线索表 + 历史评论命中事件，按时间+原话去重
    inquiries_by_ylh = {}

    def _note_inquiry(ylh, row):
        ylh = str(ylh or "").strip()
        if not ylh or not isinstance(row, dict):
            return
        key = (str(row.get("ts") or ""), str(row.get("message") or row.get("speaker") or ""))
        bucket = inquiries_by_ylh.setdefault(ylh, {})
        bucket[key] = row

    events_file = Path.home() / ".openclaw" / "workspace" / "client_conversion_events.jsonl"
    if events_file.exists():
        try:
            with events_file.open("r", encoding="utf-8") as f:
                for line in f:
                    try:
                        ev = json.loads(line)
                        if ev.get("stage") != "comment_matched":
                            continue
                        _note_inquiry(ev.get("ylh_id"), ev)
                    except Exception:
                        continue
        except Exception:
            pass
    try:
        import api_client_conversion as _cc
        for lead in _cc.list_leads(limit=500):
            _note_inquiry(lead.get("ylh_id"), lead)
    except Exception:
        pass

    summary_list = []
    hot_count = 0
    total_published = 0
    total_inquiries = 0

    for p in profiles:
        cur_ylh = str(p.get("ylh_id") or "").strip()
        p_tasks = tasks_by_ylh.get(cur_ylh, [])
        p_reviews = reviews_by_ylh.get(cur_ylh, [])
        p_inquiries = inquiries_by_ylh.get(cur_ylh) or {}

        pub_count = len(p_tasks)
        rev_count = len(p_reviews)
        inq_count = len(p_inquiries) if isinstance(p_inquiries, dict) else len(p_inquiries)

        total_published += pub_count
        total_inquiries += inq_count

        # 评分与表现
        latest_score = p.get("growth_score") or 0
        latest_band = p.get("growth_status") or "normal"
        if p_reviews:
            last_rev = p_reviews[-1]
            r24 = (last_rev.get("reviews") or {}).get("24h") or {}
            r72 = (last_rev.get("reviews") or {}).get("72h") or {}
            target_r = r72 or r24
            if target_r and target_r.get("growth_score") is not None:
                latest_score = target_r.get("growth_score")
                latest_band = target_r.get("growth_band") or latest_band

        # 爆款判断：遵循业务铁律，以真实商业咨询为准，无咨询不得标爆款
        is_hot = (inq_count >= 1 or (pub_count >= 1 and latest_score >= 80 and inq_count > 0))
        if is_hot:
            hot_count += 1

        rf = p.get("resource_fields") or {}
        has_links = bool(rf.get("抖音发布账号/链接/播放") or rf.get("视频号发布账号/链接/播放"))
        effective_pub_count = max(pub_count, 1 if has_links else 0)

        # 飞轮阶段判断（逐条档案只能落在一档）
        deal_st = str(p.get("deal_status") or rf.get("成交状态") or "").strip()
        if deal_st in ("已成交", "已下架"):
            stage = "成交/已下架"
            next_action = "🏁 资产已成交归档下架"
        elif inq_count > 0:
            stage = "商机转化期"
            next_action = "💬 收到客咨询盘：优先跟进意向带看"
        elif effective_pub_count > 0 and rev_count > 0:
            stage = "矩阵复盘期"
            next_action = "🔥 爆款资产：一键裂变新选题扩量" if is_hot else "📊 继续观察 72h 曝光趋势"
        elif effective_pub_count > 0:
            stage = "已发待复盘"
            next_action = "⏱️ 等待 2h/24h 自动回访复盘"
        elif rf.get("视频脚本") or rf.get("混剪计划"):
            stage = "已出案待制"
            next_action = "🚀 一键送入 AI 矩阵混剪出片"
        else:
            stage = "待生成方案"
            next_action = "✨ 生成 3 方案短视频文案与分镜"

        health = calculate_asset_health_score(p, tasks=p_tasks, reviews=p_reviews, inquiries=p_inquiries)
        item = {
            "id": p.get("id"),
            "ylh_id": cur_ylh,
            "title": p.get("title") or "未命名资产",
            "category": p.get("category"),
            "category_label": p.get("category_label") or TYPE_LABEL.get(p.get("category"), "产业资源"),
            "address": p.get("address") or "",
            "area": p.get("area") or "",
            "price": p.get("price") or "",
            "publish_count": pub_count,
            "review_count": rev_count,
            "inquiry_count": inq_count,
            "growth_score": latest_score,
            "growth_band": latest_band,
            "is_hot_asset": is_hot,
            "flywheel_stage": stage,
            "next_flywheel_action": next_action,
            "published_accounts": list(set(filter(None, [t.get("account_name") or (str(t.get("platform") or "") + str(t.get("slot") or "")) for t in p_tasks]))),
            "asset_health": health,
            "asset_health_score": health.get("total_score", 0.0),
            "asset_tier": health.get("tier", "C"),
        }
        summary_list.append(item)

    s_tier_count = sum(1 for it in summary_list if it.get("asset_tier") == "S")
    a_tier_count = sum(1 for it in summary_list if it.get("asset_tier") == "A")
    b_tier_count = sum(1 for it in summary_list if it.get("asset_tier") == "B")
    c_tier_count = sum(1 for it in summary_list if it.get("asset_tier") == "C")
    avg_health_score = round(sum(float(it.get("asset_health_score") or 0.0) for it in summary_list) / max(1, len(summary_list)), 1)

    return {
        "success": True,
        "count": len(summary_list),
        "hot_assets_count": hot_count,
        "total_published": total_published,
        "total_inquiries": total_inquiries,
        "health_distribution": {
            "S": s_tier_count,
            "A": a_tier_count,
            "B": b_tier_count,
            "C": c_tier_count,
            "avg_score": avg_health_score,
        },
        "items": summary_list,
    }

